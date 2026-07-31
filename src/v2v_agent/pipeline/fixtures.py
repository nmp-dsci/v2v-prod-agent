"""Load the committed sample corpora: transcripts, knowledge base, eval scenarios.

Phase 0 reads these from `data/samples/`. Later phases replace the loader's source
with generated output from the synthesis pipeline; the return types stay the same,
so the admin app and evals don't change.
"""

from __future__ import annotations

import json
from pathlib import Path

from v2v_agent.config import SAMPLES_DIR
from v2v_agent.models import KbDoc, Scenario, Transcript


def _parse_front_matter(text: str) -> tuple[dict[str, str], str]:
    """Split a leading `---` YAML-ish front-matter block from the body.

    Deliberately a 10-line parser rather than a YAML dependency: the KB docs only
    ever carry flat `key: value` pairs and one bracketed list.
    """
    if not text.startswith("---"):
        return {}, text
    _, _, rest = text.partition("---\n")
    block, _, body = rest.partition("---\n")
    meta: dict[str, str] = {}
    for line in block.splitlines():
        key, sep, value = line.partition(":")
        if sep:
            meta[key.strip()] = value.strip()
    return meta, body.lstrip("\n")


def load_transcripts(directory: Path | None = None) -> list[Transcript]:
    path = directory or (SAMPLES_DIR / "transcripts")
    return [
        Transcript.model_validate(json.loads(f.read_text())) for f in sorted(path.glob("*.json"))
    ]


def load_kb(directory: Path | None = None) -> list[KbDoc]:
    path = directory or (SAMPLES_DIR / "kb")
    docs: list[KbDoc] = []
    for f in sorted(path.glob("*.md")):
        meta, body = _parse_front_matter(f.read_text())
        raw_intents = meta.get("intents", "").strip("[]")
        intents = [i.strip() for i in raw_intents.split(",") if i.strip()]
        docs.append(
            KbDoc(
                id=meta.get("id", f.stem),
                title=meta.get("title", f.stem.replace("_", " ").title()),
                body=body,
                intents=intents,
            )
        )
    return docs


def load_scenarios(path: Path | None = None) -> list[Scenario]:
    source = path or (SAMPLES_DIR / "scenarios" / "scenarios.json")
    return [Scenario.model_validate(s) for s in json.loads(source.read_text())]
