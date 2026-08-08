"""Runtime configuration.

Model routing is provider-first: one ``LLM_PROVIDER`` knob switches every
model-using surface — the graded agent, the judge, and the user simulator —
between DeepSeek (the default) and Anthropic together. Per-role model names
default sensibly for the active provider and can still be overridden one by
one. The guardrail gate is model-independent, so the provider can be swapped
without weakening the safety story.

There is deliberately no cross-provider fallback: if the configured provider's
key is missing, the system degrades to its offline behaviour rather than
silently answering with the other provider's models.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data"
SAMPLES_DIR = DATA_DIR / "samples"

# Per-role model defaults for each supported provider. DeepSeek uses
# `deepseek-chat` everywhere — its reasoner model does not support the tool
# calling the agent and the judge's structured verdict both depend on.
PROVIDER_MODEL_DEFAULTS: dict[str, dict[str, str]] = {
    "deepseek": {
        "agent": "deepseek-chat",
        "judge": "deepseek-chat",
        "fast": "deepseek-chat",
    },
    "anthropic": {
        "agent": "claude-opus-5",
        "judge": "claude-opus-5",
        "fast": "claude-haiku-4-5",
    },
}


@dataclass(frozen=True)
class Settings:
    """Environment-driven settings. Constructed via `load_settings()`."""

    db_path: Path
    llm_provider: str
    agent_model: str
    judge_model: str
    fast_model: str
    anthropic_api_key: str | None
    deepseek_api_key: str | None

    @property
    def api_key(self) -> str | None:
        """The configured provider's key — never the other provider's."""
        if self.llm_provider == "deepseek":
            return self.deepseek_api_key
        return self.anthropic_api_key

    @property
    def has_llm_credentials(self) -> bool:
        return bool(self.api_key)

    @property
    def api_key_env_var(self) -> str:
        """Which variable the operator has to set — for error messages."""
        return "DEEPSEEK_API_KEY" if self.llm_provider == "deepseek" else "ANTHROPIC_API_KEY"

    # pydantic-ai model ids: the provider prefix selects the client (DeepSeek's
    # API is OpenAI-compatible; pydantic-ai routes `deepseek:` natively and
    # reads DEEPSEEK_API_KEY from the environment, same as `anthropic:` does
    # with ANTHROPIC_API_KEY).

    @property
    def agent_model_id(self) -> str:
        return f"{self.llm_provider}:{self.agent_model}"

    @property
    def judge_model_id(self) -> str:
        return f"{self.llm_provider}:{self.judge_model}"

    @property
    def fast_model_id(self) -> str:
        return f"{self.llm_provider}:{self.fast_model}"


def load_settings() -> Settings:
    provider = os.environ.get("LLM_PROVIDER", "deepseek").strip().lower()
    if provider not in PROVIDER_MODEL_DEFAULTS:
        known = ", ".join(sorted(PROVIDER_MODEL_DEFAULTS))
        raise ValueError(f"LLM_PROVIDER={provider!r} is not supported (expected one of: {known})")
    defaults = PROVIDER_MODEL_DEFAULTS[provider]
    return Settings(
        db_path=Path(os.environ.get("V2V_DB_PATH", DATA_DIR / "bank.db")),
        llm_provider=provider,
        # Overrides are interpreted under LLM_PROVIDER — a name set here must
        # belong to the active provider's catalogue.
        agent_model=os.environ.get("V2V_AGENT_MODEL", defaults["agent"]),
        judge_model=os.environ.get("V2V_JUDGE_MODEL", defaults["judge"]),
        fast_model=os.environ.get("V2V_FAST_MODEL", defaults["fast"]),
        anthropic_api_key=os.environ.get("ANTHROPIC_API_KEY") or None,
        deepseek_api_key=os.environ.get("DEEPSEEK_API_KEY") or None,
    )
