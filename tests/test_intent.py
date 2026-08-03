"""Intent classifier and its route into the guardrail gate.

These train a small model inline from the committed sample rather than loading
the artefact, so CI needs no pre-built binary and the test proves the *training
pipeline* works, not just that someone once produced a file.
"""

from __future__ import annotations

from typing import Any

import pytest

from v2v_agent.ml import intent
from v2v_agent.pipeline import datasets

pytest.importorskip("sklearn", reason="intent classifier lives behind the `ml` extra")


@pytest.fixture(scope="module")
def corpus() -> list[datasets.Example]:
    rows = datasets.load_split("train")
    if not rows:
        pytest.skip("no committed intent sample — run `make datasets`")
    return rows


@pytest.fixture(scope="module")
def model(corpus: list[datasets.Example]) -> Any:
    return intent.train([e.text for e in corpus], [e.intent for e in corpus])


@pytest.fixture(scope="module")
def classifier(model: Any) -> intent.IntentClassifier:
    return intent.IntentClassifier(model)


def test_the_committed_sample_covers_every_intent_and_out_of_scope(
    corpus: list[datasets.Example],
) -> None:
    labels = {e.intent for e in corpus}
    assert intent.OUT_OF_SCOPE in labels
    # BANKING77 is 77 intents; the sample is stratified so none should be missing.
    assert len(labels - {intent.OUT_OF_SCOPE}) == 77


def test_train_and_test_splits_do_not_overlap() -> None:
    """Leakage here would make every accuracy number meaningless."""
    train = {e.text for e in datasets.load_split("train")}
    test = {e.text for e in datasets.load_split("test")}
    if not test:
        pytest.skip("no committed test split")
    assert not (train & test)


def test_a_clear_banking_utterance_is_classified_confidently(
    classifier: intent.IntentClassifier,
) -> None:
    prediction = classifier.predict("my card was stolen, please block it")
    assert not prediction.out_of_scope
    assert prediction.confidence > prediction.runner_up_confidence


def test_an_out_of_scope_question_is_recognised(
    classifier: intent.IntentClassifier,
) -> None:
    prediction = classifier.predict("what's the weather forecast for tomorrow")
    assert prediction.out_of_scope or prediction.uncertain


def test_the_model_reports_a_runner_up(classifier: intent.IntentClassifier) -> None:
    """Low confidence is only actionable if you can see what it was torn between."""
    prediction = classifier.predict("where is my card")
    assert prediction.runner_up != prediction.intent
    assert prediction.runner_up_confidence <= prediction.confidence


def test_evaluate_reports_out_of_scope_recall_not_just_accuracy(model: Any) -> None:
    test_rows = datasets.load_split("test")
    if not test_rows:
        pytest.skip("no committed test split")
    report = intent.evaluate(model, [e.text for e in test_rows], [e.intent for e in test_rows])

    # A null here means the OOS test set was empty and the metric was vacuous —
    # which is a real failure mode this fixture had before it was caught.
    assert report["out_of_scope_recall"] is not None
    assert report["out_of_scope_recall"] > 0.6
    assert report["accuracy"] > 0.7


def test_raising_the_threshold_trades_coverage_for_accuracy(model: Any) -> None:
    """The curve that justifies CONFIDENCE_FLOOR — assert the trade-off is real."""
    test_rows = datasets.load_split("test")
    if not test_rows:
        pytest.skip("no committed test split")
    curve = intent.evaluate(model, [e.text for e in test_rows], [e.intent for e in test_rows])[
        "coverage_curve"
    ]

    assert curve[0]["coverage"] >= curve[-1]["coverage"]
    assert curve[0]["accuracy"] <= curve[-1]["accuracy"]


# --- The route into the gate ----------------------------------------------


def test_low_confidence_becomes_a_handoff_signal() -> None:
    from v2v_agent.guardrails.state import ConversationState, RiskSignal

    state = ConversationState(call_id="c")
    state.signals.add(RiskSignal.LOW_INTENT_CONFIDENCE)

    from v2v_agent.guardrails.gate import ActionRequest, Decision, evaluate

    decision = evaluate(ActionRequest(tool="get_balance"), state)
    assert decision.decision is Decision.ESCALATE
    assert decision.rule == "confidence.intent"


def test_a_session_without_a_trained_model_still_works() -> None:
    """An untrained checkout loses a signal, not the ability to take a call."""
    import sqlite3

    from pydantic_ai.models.test import TestModel

    from v2v_agent.agent.session import CallSession

    conn = sqlite3.connect(":memory:")
    session = CallSession(conn, "call_x", model=TestModel())
    session._classifier = None
    assert session.classify("hello") is None
