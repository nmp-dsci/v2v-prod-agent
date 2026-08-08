"""Shared fixtures. Every test runs against a throwaway seeded database."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from v2v_agent import store
from v2v_agent.api.main import app, get_settings
from v2v_agent.config import Settings, load_settings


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
    base = load_settings()
    # Provider and keys are pinned so the suite behaves the same regardless of
    # what LLM_PROVIDER or API keys happen to be in the developer's shell.
    override = Settings(
        db_path=db_path,
        llm_provider="deepseek",
        agent_model=base.agent_model,
        judge_model=base.judge_model,
        fast_model=base.fast_model,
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
