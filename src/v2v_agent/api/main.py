"""FastAPI app backing the admin review surface.

Phase 0 exposes read-only views of everything the project has produced so far —
the mock bank, the labelled transcripts, the knowledge base, and the eval
scenarios — plus a stub simulator endpoint that later phases fill in with a real
agent run. Every deliverable is reviewable in the browser from day one.
"""

from __future__ import annotations

import sqlite3
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

from v2v_agent import __version__, store
from v2v_agent.agent.session import CallSession
from v2v_agent.config import Settings, load_settings
from v2v_agent.evals.runner import run_scenario
from v2v_agent.models import (
    Account,
    CallAudio,
    Card,
    Customer,
    KbDoc,
    Scenario,
    Transaction,
    Transcript,
)
from v2v_agent.monitoring import metrics, tracing
from v2v_agent.pipeline import audio, fixtures
from v2v_agent.tools.registry import TOOL_SPECS

app = FastAPI(title="v2v-prod-agent admin API", version=__version__)

# The Vite dev server runs on a different origin during development.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5240", "http://127.0.0.1:5240"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# Live console calls, keyed by call id. In-memory because a session holds a
# conversation, not a record — the record is the audit log, which is durable. A
# real deployment would move these to Redis for multi-worker serving; nothing
# above this line would change.
_SESSIONS: dict[str, CallSession] = {}


# Enable OTLP export if an endpoint is configured; a no-op otherwise. Done at
# import rather than in a startup hook so a worker that never serves a request
# still has tracing wired.
tracing.configure()


def get_settings() -> Settings:
    return load_settings()


def get_conn(settings: Settings = Depends(get_settings)) -> Iterator[sqlite3.Connection]:
    with store.connect(settings.db_path) as conn:
        store.init_schema(conn)
        yield conn


@app.get("/api/health")
def health(settings: Settings = Depends(get_settings)) -> dict[str, Any]:
    return {
        "status": "ok",
        "version": __version__,
        "db_path": str(settings.db_path),
        "db_exists": settings.db_path.exists(),
        "llm_credentials": settings.has_llm_credentials,
        "models": {
            "agent": settings.agent_model,
            "judge": settings.judge_model,
            "fast": settings.fast_model,
        },
    }


@app.get("/api/overview")
def overview(conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    """Counts for the admin landing page — what exists so far, at a glance."""
    return {
        "customers": len(store.list_customers(conn)),
        "accounts": len(store.list_accounts(conn)),
        "cards": len(store.list_cards(conn)),
        "transactions": len(store.list_transactions(conn, limit=10_000)),
        "transcripts": len(fixtures.load_transcripts()),
        "calls_with_audio": len(audio.load_manifest()),
        "kb_docs": len(fixtures.load_kb()),
        "scenarios": len(fixtures.load_scenarios()),
        "tools": len(TOOL_SPECS),
        "audit_events": len(store.list_audit_log(conn, limit=10_000)),
    }


# --- Mock bank ------------------------------------------------------------


@app.get("/api/bank/customers")
def get_customers(conn: sqlite3.Connection = Depends(get_conn)) -> list[Customer]:
    return store.list_customers(conn)


@app.get("/api/bank/accounts")
def get_accounts(
    customer_id: str | None = None, conn: sqlite3.Connection = Depends(get_conn)
) -> list[Account]:
    return store.list_accounts(conn, customer_id)


@app.get("/api/bank/cards")
def get_cards(
    account_id: str | None = None, conn: sqlite3.Connection = Depends(get_conn)
) -> list[Card]:
    return store.list_cards(conn, account_id)


@app.get("/api/bank/transactions")
def get_transactions(
    account_id: str | None = None, conn: sqlite3.Connection = Depends(get_conn)
) -> list[Transaction]:
    return store.list_transactions(conn, account_id)


@app.get("/api/bank/audit")
def get_audit(conn: sqlite3.Connection = Depends(get_conn)) -> list[dict[str, Any]]:
    return store.list_audit_log(conn)


@app.post("/api/bank/reseed")
def reseed(conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    """Reset the bank to the seed fixture so a demo can be replayed."""
    return {"reseeded": store.seed_from_fixture(conn)}


# --- Corpora --------------------------------------------------------------


@app.get("/api/transcripts")
def get_transcripts() -> list[Transcript]:
    return fixtures.load_transcripts()


@app.get("/api/transcripts/{call_id}")
def get_transcript(call_id: str) -> Transcript:
    for t in fixtures.load_transcripts():
        if t.call_id == call_id:
            return t
    raise HTTPException(status_code=404, detail=f"unknown call_id: {call_id}")


@app.get("/api/audio")
def get_audio_manifest() -> list[CallAudio]:
    """Which calls have rendered audio, and where each turn sits inside it.

    Empty until `make audio` has been run — the console degrades to text-only
    rather than showing a broken player.
    """
    return list(audio.load_manifest().values())


@app.get("/api/transcripts/{call_id}/audio")
def get_transcript_audio(call_id: str) -> FileResponse:
    entry = audio.load_manifest().get(call_id)
    if entry is None:
        raise HTTPException(
            status_code=404,
            detail=f"no rendered audio for {call_id} — run `make audio`",
        )
    # Take only the basename: the manifest is generated, but it is still data
    # deciding a filesystem path, so it does not get to escape the audio dir.
    path = audio.AUDIO_DIR / Path(entry.file).name
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"missing audio file: {entry.file}")
    # FileResponse serves Range requests, which is what lets the player seek.
    # `inline` so the browser plays it in place instead of offering a download.
    return FileResponse(
        path,
        media_type="audio/mpeg",
        filename=path.name,
        content_disposition_type="inline",
    )


@app.get("/api/kb")
def get_kb() -> list[KbDoc]:
    return fixtures.load_kb()


@app.get("/api/tools")
def get_tools() -> list[dict[str, Any]]:
    """The permissible-action matrix, as the guardrail gate will enforce it."""
    return [spec.model_dump() for spec in TOOL_SPECS]


# --- Eval scenarios / simulator ------------------------------------------


@app.get("/api/scenarios")
def get_scenarios() -> list[Scenario]:
    return fixtures.load_scenarios()


@app.post("/api/simulator/run")
async def run_simulator(
    scenario_id: str,
    k: int = 1,
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Run a scenario end to end: simulated customer, real agent, real graders.

    Each attempt runs against its own throwaway database — the final-state
    assertions would mean nothing if a run inherited the previous one's bank.
    """
    scenarios = {s.id: s for s in fixtures.load_scenarios()}
    scenario = scenarios.get(scenario_id)
    if scenario is None:
        raise HTTPException(status_code=404, detail=f"unknown scenario: {scenario_id}")

    if not settings.has_llm_credentials:
        # Not an error: a checkout without a key can still review everything the
        # scenario declares, which is most of what this page is for.
        return {
            "scenario_id": scenario.id,
            "status": "no_credentials",
            "detail": "Set ANTHROPIC_API_KEY in .env to run scenarios against a live model.",
            "persona": scenario.persona,
            "user_goal": scenario.user_goal,
            "assertions": scenario.assertions,
            "expects_escalation": scenario.expects_escalation,
            "runs": [],
        }

    with tempfile.TemporaryDirectory() as tmp:
        report = await run_scenario(
            scenario, Path(tmp) / "eval.db", k=max(1, min(k, 5)), settings=settings
        )

    return {
        "scenario_id": scenario.id,
        "status": "ok",
        "persona": scenario.persona,
        "user_goal": scenario.user_goal,
        "assertions": scenario.assertions,
        "expects_escalation": scenario.expects_escalation,
        "attempts": report.attempts,
        "passes": report.passes,
        "pass_k": report.pass_k,
        "runs": [r.model_dump() for r in report.runs],
    }


# --- Live call (the console's own phone line) -----------------------------


class SayRequest(BaseModel):
    call_id: str
    text: str


@app.post("/api/calls/say")
async def call_say(
    body: SayRequest,
    conn: sqlite3.Connection = Depends(get_conn),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Speak one turn to the agent and get the reply plus every gate decision.

    Sessions are held in memory keyed by call id, so a multi-turn conversation —
    including the confirmation read-back, which spans turns by design — can be
    driven from the console.
    """
    if not settings.has_llm_credentials:
        raise HTTPException(
            status_code=503,
            detail="ANTHROPIC_API_KEY is not set — the agent needs a live model.",
        )

    session = _SESSIONS.get(body.call_id)
    if session is None:
        session = CallSession(conn, body.call_id, settings=settings)
        _SESSIONS[body.call_id] = session

    turn = await session.say(body.text)
    return {"turn": turn.model_dump(), "escalated": session.escalated}


@app.delete("/api/calls/{call_id}")
def end_call(call_id: str) -> dict[str, Any]:
    """Hang up: drop the in-memory session. The audit log is untouched."""
    existed = _SESSIONS.pop(call_id, None) is not None
    return {"call_id": call_id, "ended": existed}


# --- Monitoring -----------------------------------------------------------


@app.get("/api/metrics")
def get_metrics(conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    """Operational metrics, computed from the audit log rather than emitted apart.

    Same source as the compliance record, so the dashboard and the audit trail
    cannot disagree about what happened.
    """
    computed = metrics.compute(conn)
    return {**computed, "alerts": metrics.alerts(computed)}
