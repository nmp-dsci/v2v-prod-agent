"""Intent classifier and out-of-scope detector, feeding the guardrail gate.

The model is TF-IDF (word + character n-grams) into multinomial logistic
regression. That is a deliberate choice over a fine-tuned transformer:

* **Calibrated probabilities are the product here.** The classifier's job is not
  really to name the intent — the LLM is better at that — it is to say *how
  confident* it is, because low confidence is a handoff trigger. Logistic
  regression produces usable probabilities directly; a fine-tuned encoder needs
  temperature scaling before its softmax means anything.
* **It has to run in the voice loop.** Inference is sub-millisecond on CPU and
  adds no latency to a live call.
* **It has to be defensible.** The features are inspectable and training takes
  seconds, so the artefact itself is never committed — `make train-intent`
  rebuilds it from the training sample under version control, which is the part
  that is actually reviewable.

Character n-grams matter more than usual: this reads speech-to-text output, so
"transfered", "pin numbre" and clipped words are the normal case rather than the
exception, and character features degrade gracefully where word features fall
off a cliff.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from v2v_agent.config import DATA_DIR

MODEL_PATH = DATA_DIR / "models" / "intent.joblib"

# Below this, the agent should not act on the predicted intent. Chosen against
# the held-out split by `evaluate()` — see `make train-intent`, which prints the
# accuracy/coverage trade-off at several thresholds.
CONFIDENCE_FLOOR = 0.35
OUT_OF_SCOPE = "out_of_scope"


@dataclass(frozen=True)
class Prediction:
    intent: str
    confidence: float
    # The runner-up, which is what makes a low-confidence result interpretable:
    # "card_arrival vs card_delivery_estimate at 0.31/0.29" is a different
    # problem from "no idea at all".
    runner_up: str
    runner_up_confidence: float

    @property
    def out_of_scope(self) -> bool:
        return self.intent == OUT_OF_SCOPE

    @property
    def uncertain(self) -> bool:
        return self.confidence < CONFIDENCE_FLOOR


def build_pipeline() -> Any:
    """The untrained pipeline. Separate from training so tests can fit it small."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline, make_union

    # Feature counts are capped to keep the trained artefact small and training
    # fast (the coefficient matrix is classes x features, and 78 classes
    # multiplies quickly). Uncapped char n-grams add ~7 MB for under a point of
    # accuracy.
    features = make_union(
        TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=1, max_features=12_000),
        # Character n-grams carry the load on transcription noise.
        TfidfVectorizer(
            analyzer="char_wb",
            ngram_range=(3, 5),
            sublinear_tf=True,
            min_df=2,
            max_features=20_000,
        ),
    )
    return Pipeline(
        [
            ("features", features),
            (
                "classifier",
                LogisticRegression(
                    max_iter=2000,
                    C=8.0,
                    # 77 intents plus out-of-scope, unevenly sampled.
                    class_weight="balanced",
                    random_state=0,
                ),
            ),
        ]
    )


def train(texts: list[str], labels: list[str]) -> Any:
    pipeline = build_pipeline()
    pipeline.fit(texts, labels)
    return pipeline


def save(model: Any, path: Path | None = None) -> Path:
    import joblib

    destination = path or MODEL_PATH
    destination.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, destination, compress=3)
    return destination


class IntentClassifier:
    """Loaded model plus the thresholding the gate depends on."""

    def __init__(self, model: Any) -> None:
        self._model = model

    @classmethod
    def load(cls, path: Path | None = None) -> IntentClassifier | None:
        """Return None when no model is available — the caller degrades.

        The agent must work without this. A checkout with no trained artifact,
        or one without the ``ml`` extra installed to unpickle it, loses the
        confidence signal, not the ability to take a call, and the *other*
        handoff triggers (explicit request, risk disclosure, repeated failure)
        are unaffected.
        """
        source = path or MODEL_PATH
        if not source.exists():
            return None
        try:
            import joblib

            return cls(joblib.load(source))
        except ImportError:
            return None

    def predict(self, text: str) -> Prediction:
        probabilities = self._model.predict_proba([text])[0]
        classes = list(self._model.classes_)
        ranked = sorted(zip(classes, probabilities, strict=True), key=lambda p: -p[1])
        (top, top_p), (second, second_p) = ranked[0], ranked[1]
        return Prediction(
            intent=str(top),
            confidence=float(top_p),
            runner_up=str(second),
            runner_up_confidence=float(second_p),
        )


def evaluate(model: Any, texts: list[str], labels: list[str]) -> dict[str, Any]:
    """Accuracy, out-of-scope recall, and the coverage/accuracy curve.

    Out-of-scope recall is reported separately because it is the metric that
    matters operationally: an in-scope intent misread as another in-scope intent
    usually self-corrects in conversation, whereas confidently answering an
    out-of-scope question is how an assistant ends up giving advice it shouldn't.
    """
    probabilities = model.predict_proba(texts)
    classes = list(model.classes_)
    predictions = [classes[int(row.argmax())] for row in probabilities]
    confidences = [float(row.max()) for row in probabilities]

    correct = sum(p == a for p, a in zip(predictions, labels, strict=True))
    oos_actual = [i for i, label in enumerate(labels) if label == OUT_OF_SCOPE]
    oos_caught = sum(predictions[i] == OUT_OF_SCOPE for i in oos_actual)

    curve = []
    for threshold in (0.0, 0.2, 0.35, 0.5, 0.7):
        kept = [i for i, c in enumerate(confidences) if c >= threshold]
        if not kept:
            continue
        accurate = sum(predictions[i] == labels[i] for i in kept)
        curve.append(
            {
                "threshold": threshold,
                "coverage": round(len(kept) / len(labels), 4),
                "accuracy": round(accurate / len(kept), 4),
            }
        )

    return {
        "n": len(labels),
        "accuracy": round(correct / len(labels), 4),
        "out_of_scope_recall": round(oos_caught / len(oos_actual), 4) if oos_actual else None,
        "coverage_curve": curve,
    }
