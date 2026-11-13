"""Provider selection semantics.

The one behaviour worth guarding hard is the absence of cross-provider
fallback: a missing key must mean "degraded", never "quietly answer with the
other provider's models".
"""

from __future__ import annotations

import pytest

from v2v_agent.config import load_settings

PROVIDER_VARS = (
    "LLM_PROVIDER",
    "V2V_AGENT_MODEL",
    "V2V_JUDGE_MODEL",
    "V2V_FAST_MODEL",
    "ANTHROPIC_API_KEY",
    "DEEPSEEK_API_KEY",
)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in PROVIDER_VARS:
        monkeypatch.delenv(var, raising=False)


def test_deepseek_is_the_default_provider() -> None:
    settings = load_settings()
    assert settings.llm_provider == "deepseek"
    assert settings.agent_model_id == "deepseek:deepseek-chat"
    assert settings.judge_model_id == "deepseek:deepseek-chat"
    assert settings.fast_model_id == "deepseek:deepseek-chat"
    assert settings.api_key_env_var == "DEEPSEEK_API_KEY"


def test_anthropic_switches_every_surface_together(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    settings = load_settings()
    assert settings.agent_model_id == "anthropic:claude-opus-5"
    assert settings.judge_model_id == "anthropic:claude-opus-5"
    assert settings.fast_model_id == "anthropic:claude-haiku-4-5"
    assert settings.api_key_env_var == "ANTHROPIC_API_KEY"


def test_no_cross_provider_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    """An Anthropic key must not satisfy a DeepSeek-configured checkout."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-something")
    settings = load_settings()
    assert settings.llm_provider == "deepseek"
    assert settings.has_llm_credentials is False
    assert settings.api_key is None

    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-something")
    assert load_settings().has_llm_credentials is True


def test_role_override_is_interpreted_under_the_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("V2V_JUDGE_MODEL", "deepseek-reasoner")
    settings = load_settings()
    assert settings.judge_model_id == "deepseek:deepseek-reasoner"
    # The other roles keep their provider defaults.
    assert settings.agent_model_id == "deepseek:deepseek-chat"


def test_unknown_provider_fails_loudly(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    with pytest.raises(ValueError, match="LLM_PROVIDER"):
        load_settings()
