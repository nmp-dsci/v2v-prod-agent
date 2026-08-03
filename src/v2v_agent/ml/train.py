"""Train and evaluate the intent classifier from the committed sample.

Run with `make train-intent`. Prints the coverage/accuracy trade-off at several
confidence thresholds, which is how `CONFIDENCE_FLOOR` was chosen — the point is
to make that number a decision with evidence behind it rather than a guess.
"""

from __future__ import annotations

import json

from v2v_agent.ml import intent
from v2v_agent.pipeline import datasets


def main() -> None:
    train_rows = datasets.load_split("train")
    test_rows = datasets.load_split("test")
    if not train_rows:
        raise SystemExit("no training data — run `make datasets` first")

    model = intent.train([e.text for e in train_rows], [e.intent for e in train_rows])
    path = intent.save(model)

    report = intent.evaluate(model, [e.text for e in test_rows], [e.intent for e in test_rows])
    print(json.dumps(report, indent=2))
    print(f"model -> {path} ({path.stat().st_size / 1_000_000:.1f} MB)")


if __name__ == "__main__":
    main()
