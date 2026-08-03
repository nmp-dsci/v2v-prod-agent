"""Dataset ingestion: BANKING77 (intents) and CLINC150 (out-of-scope).

Downloads land in `data/raw/`, which is gitignored — the licences permit
redistribution but a portfolio repository has no business carrying tens of
megabytes of someone else's corpus. What *is* committed is the stratified sample
this module writes to `data/samples/intents/`, which is what CI trains and
evaluates on so the whole pipeline runs offline in a few seconds.

| Dataset | Licence | Used for |
|---|---|---|
| BANKING77 (PolyAI) | CC BY 4.0 | 77 fine-grained banking intents |
| CLINC150 (`clinc/clinc_oos`) | CC BY 3.0 | out-of-scope utterances |

Run with `make datasets`.
"""

from __future__ import annotations

import csv
import json
import random
import urllib.request
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from v2v_agent.config import DATA_DIR, SAMPLES_DIR

RAW_DIR = DATA_DIR / "raw"
INTENTS_DIR = SAMPLES_DIR / "intents"

BANKING77_TRAIN = (
    "https://raw.githubusercontent.com/PolyAI-LDN/task-specific-datasets/"
    "master/banking_data/train.csv"
)
BANKING77_TEST = (
    "https://raw.githubusercontent.com/PolyAI-LDN/task-specific-datasets/"
    "master/banking_data/test.csv"
)
CLINC_OOS_TRAIN = "https://huggingface.co/api/datasets/clinc/clinc_oos/parquet/plus/train/0.parquet"
CLINC_OOS_TEST = "https://huggingface.co/api/datasets/clinc/clinc_oos/parquet/plus/test/0.parquet"

# How many examples per intent to commit. Small enough that the sample stays a
# sample, large enough that a linear model has something to learn from.
PER_INTENT = 24
# Roughly matched to one intent's worth of examples times a few, so out-of-scope
# is well represented without swamping the 77 in-scope classes.
OOS_SAMPLE = 250
OOS_TEST_SAMPLE = 200
SEED = 20260803


@dataclass(frozen=True)
class Example:
    text: str
    intent: str


def _download(url: str, destination: Path) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        return destination
    with urllib.request.urlopen(url, timeout=120) as response:  # noqa: S310 - fixed https URLs
        destination.write_bytes(response.read())
    return destination


def download_banking77() -> tuple[Path, Path]:
    return (
        _download(BANKING77_TRAIN, RAW_DIR / "banking77_train.csv"),
        _download(BANKING77_TEST, RAW_DIR / "banking77_test.csv"),
    )


def read_banking77(path: Path) -> list[Example]:
    with path.open(newline="") as handle:
        return [
            Example(text=row["text"], intent=row["category"])
            for row in csv.DictReader(handle)
            if row.get("text") and row.get("category")
        ]


def download_clinc_oos() -> tuple[Path, Path]:
    """Both splits: CLINC's own train/test division keeps the OOS sets disjoint.

    Slicing one pool would risk an off-by-one leaving the test side empty — which
    is exactly what happened the first time, and silently produced a null
    out-of-scope recall rather than an error.
    """
    return (
        _download(CLINC_OOS_TRAIN, RAW_DIR / "clinc_oos_train.parquet"),
        _download(CLINC_OOS_TEST, RAW_DIR / "clinc_oos_test.parquet"),
    )


def read_clinc_oos(path: Path) -> list[Example]:
    """The out-of-scope split: things a bank assistant should refuse to guess at.

    CLINC150's "plus" config labels out-of-scope as intent 42; everything else is
    an in-scope intent from a *different* domain, which is not what we want here
    — in-scope-but-not-banking is already covered by BANKING77's absence.
    """
    import pandas as pd

    frame = pd.read_parquet(path)
    oos_label = 42
    rows = frame[frame["intent"] == oos_label]
    return [Example(text=str(t), intent="out_of_scope") for t in rows["text"].tolist()]


def stratified_sample(
    examples: list[Example], per_intent: int, rng: random.Random
) -> list[Example]:
    """Even coverage per intent, so a rare intent is not simply absent from CI."""
    grouped: dict[str, list[Example]] = defaultdict(list)
    for example in examples:
        grouped[example.intent].append(example)

    sampled: list[Example] = []
    for intent in sorted(grouped):
        pool = grouped[intent]
        rng.shuffle(pool)
        sampled.extend(pool[:per_intent])
    return sampled


def build_sample() -> dict[str, int]:
    """Download, sample, and write the committed training corpus."""
    rng = random.Random(SEED)

    train_path, test_path = download_banking77()
    banking_train = stratified_sample(read_banking77(train_path), PER_INTENT, rng)
    banking_test = read_banking77(test_path)

    oos_train_path, oos_test_path = download_clinc_oos()
    oos_train = read_clinc_oos(oos_train_path)
    oos_test = read_clinc_oos(oos_test_path)
    rng.shuffle(oos_train)
    rng.shuffle(oos_test)
    oos_train = oos_train[:OOS_SAMPLE]
    oos_test = oos_test[:OOS_TEST_SAMPLE]
    if not oos_test:
        raise RuntimeError("no out-of-scope test examples — the OOS metric would be vacuous")

    # The test split is sampled too — the full BANKING77 test set is 3,080 rows,
    # which is more than a committed fixture should be.
    banking_test_sample = stratified_sample(banking_test, 4, rng)

    INTENTS_DIR.mkdir(parents=True, exist_ok=True)
    counts: dict[str, int] = {}
    for name, rows in (
        ("train", banking_train + oos_train),
        ("test", banking_test_sample + oos_test),
    ):
        rng.shuffle(rows)
        path = INTENTS_DIR / f"{name}.jsonl"
        path.write_text(
            "".join(json.dumps({"text": e.text, "intent": e.intent}) + "\n" for e in rows)
        )
        counts[name] = len(rows)

    counts["intents"] = len({e.intent for e in banking_train})
    return counts


def load_split(split: str) -> list[Example]:
    path = INTENTS_DIR / f"{split}.jsonl"
    if not path.exists():
        return []
    return [
        Example(text=row["text"], intent=row["intent"])
        for row in (json.loads(line) for line in path.read_text().splitlines() if line.strip())
    ]


def main() -> None:
    counts = build_sample()
    print(
        f"wrote {counts['train']} train / {counts['test']} test rows "
        f"across {counts['intents']} banking intents + out_of_scope -> {INTENTS_DIR}"
    )


if __name__ == "__main__":
    main()
