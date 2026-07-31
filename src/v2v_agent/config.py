"""Runtime configuration.

Model routing is per-surface (see AGENTS.md): the graded agent, judges, and data
synthesis use the quality model; the live voice loop and the high-volume user
simulator use a fast/low-cost model. The guardrail gate is model-independent, so
these can be swapped without weakening the safety story.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data"
SAMPLES_DIR = DATA_DIR / "samples"


@dataclass(frozen=True)
class Settings:
    """Environment-driven settings. Constructed via `load_settings()`."""

    db_path: Path
    agent_model: str
    judge_model: str
    fast_model: str
    anthropic_api_key: str | None

    @property
    def has_llm_credentials(self) -> bool:
        return bool(self.anthropic_api_key)


def load_settings() -> Settings:
    return Settings(
        db_path=Path(os.environ.get("V2V_DB_PATH", DATA_DIR / "bank.db")),
        agent_model=os.environ.get("V2V_AGENT_MODEL", "claude-opus-5"),
        judge_model=os.environ.get("V2V_JUDGE_MODEL", "claude-opus-5"),
        fast_model=os.environ.get("V2V_FAST_MODEL", "claude-haiku-4-5"),
        anthropic_api_key=os.environ.get("ANTHROPIC_API_KEY") or None,
    )
