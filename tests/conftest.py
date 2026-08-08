"""Shared fixtures. Every test runs against a throwaway seeded database."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from v2v_agent import store
from v2v_agent.api.main import app, get_settings
from v2v_agent.config import PROVIDER_MODEL_DEFAULTS, Settings


@pytest.fixture(autouse=True)
def no_trained_classifier(monkeypatch: pytest.MonkeyPatch) -> None:
    """Unit tests must not depend on whether `make train-intent` has been run.

    The intent classifier is an optional, gitignored build artefact. If it
    happens to exist, `CallSession` loads it and its confidence starts
    influencing guardrail decisions — so a suite that did not disable it would
    pass or fail depending on the developer's local state. `tests/test_intent.py`
    builds its own classifier explicitly and is unaffected.
    """
    from v2v_agent.ml import intent

    monkeypatch.setattr(intent.IntentClassifier, "load", staticmethod(lambda path=None: None))


@pytest.fixture(autouse=True)
def no_shell_llm_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """The suite must behave the same regardless of the developer's shell.

    Anything constructing a session or settings object calls `load_settings()`,
    which reads the environment — so a stray LLM_PROVIDER, model override, or
    API key would change (or, for an unsupported provider, break) test
    behaviour. Strip them all: every test sees the default provider with no
    credentials, i.e. deterministic offline behaviour. Tests that care about
    these variables set them explicitly via monkeypatch.
    """
    for var in (
        "LLM_PROVIDER",
        "V2V_AGENT_MODEL",
        "V2V_JUDGE_MODEL",
        "V2V_FAST_MODEL",
        "ANTHROPIC_API_KEY",
        "DEEPSEEK_API_KEY",
    ):
        monkeypatch.delenv(var, raising=False)


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "test_bank.db"


@pytest.fixture
def conn(db_path: Path) -> Iterator[sqlite3.Connection]:
    with store.connect(db_path) as c:
        store.init_schema(c)
        store.seed_from_fixture(c)
        yield c


@pytest.fixture
def client(db_path: Path) -> Iterator[TestClient]:
    # Provider, models, and keys are pinned so the suite behaves the same
    # regardless of what LLM_PROVIDER, V2V_*_MODEL, or API keys happen to be
    # in the developer's shell.
    models = PROVIDER_MODEL_DEFAULTS["deepseek"]
    override = Settings(
        db_path=db_path,
        llm_provider="deepseek",
        agent_model=models["agent"],
        judge_model=models["judge"],
        fast_model=models["fast"],
        anthropic_api_key=None,
        deepseek_api_key=None,
    )
    with store.connect(db_path) as c:
        store.init_schema(c)
        store.seed_from_fixture(c)

    app.dependency_overrides[get_settings] = lambda: override
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()
