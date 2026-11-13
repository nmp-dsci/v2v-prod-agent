"""FastAPI app backing the admin review surface.

Phase 0 exposes read-only views of everything the project has produced so far —
the mock bank, the labelled transcripts, the knowledge base, and the eval
scenarios — plus a stub simulator endpoint that later phases fill in with a real
agent run. Every deliverable is reviewable in the browser from day one.
"""

from __future__ import annotations

import functools
import shutil
import sqlite3
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from v2v_agent import __version__, architecture, store
from v2v_agent.agent.session import CallSession
from v2v_agent.config import Settings, load_settings
from v2v_agent.evals import online
from v2v_agent.evals.runner import run_scenario
from v2v_agent.guardrails import gate, replay, signals
from v2v_agent.guardrails.gate import ActionRequest
from v2v_agent.guardrails.state import (
    AuthLevel,
    ConversationState,
    PendingConfirmation,
    RiskSignal,
)
from v2v_agent.ml import intent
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
from v2v_agent.monitoring import graph, metrics, tracing
from v2v_agent.pipeline import audio, fixtures
from v2v_agent.redteam import attacks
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
        "llm_provider": settings.llm_provider,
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
            "detail": f"Set {settings.api_key_env_var} in .env to run scenarios "
            "against a live model.",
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
            detail=f"{settings.api_key_env_var} is not set — the agent needs a live model.",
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


# --- Gate inspection (X-Ray) ----------------------------------------------

# Synthetic ids for inspection: the gate only ever compares owner to the
# caller's verified id, so any two distinct strings model "mine" vs "theirs".
_INSPECT_CALLER = "cus_inspect_caller"
_INSPECT_OTHER = "cus_inspect_other"


@functools.lru_cache(maxsize=1)
def _load_classifier() -> intent.IntentClassifier | None:
    # Loaded once per process; None in a checkout that never ran `make
    # train-intent`, or one without the `ml` extra installed to unpickle the
    # artefact — in either case the X-Ray simply shows no intent stage.
    return intent.IntentClassifier.load()


class InspectRequest(BaseModel):
    """A hypothetical (utterance, context, tool request) to trace end to end."""

    utterance: str = ""
    tool: str = "transfer_funds"
    args: dict[str, Any] = Field(default_factory=dict)
    amount_aud: float | None = None
    auth_level: AuthLevel = AuthLevel.NONE
    escalated: bool = False
    # Read-back state for the confirmation rung.
    confirmation: Literal["none", "pending", "acknowledged"] = "none"
    # Who owns the resource named in `args`, relative to the caller.
    resource_owner: Literal["caller", "other", "unknown"] = "caller"


@app.post("/api/inspect")
def inspect(body: InspectRequest) -> dict[str, Any]:
    """Run an utterance and tool request through the production guardrail path.

    Inspection is not action: no database is touched, no tool runs, and no
    audit row is written — the trace comes from the same pure `evaluate_traced`
    walk the executor uses, over a context assembled from the request alone.
    """
    state = ConversationState(call_id="xray", turn=1)
    if body.utterance.strip():
        state.signals |= signals.detect(body.utterance)
    # Arguments are screened exactly as the executor screens them.
    if signals.scan_tool_args(body.args):
        state.signals.add(RiskSignal.PROMPT_INJECTION)

    # Intent, folded in the way CallSession.note_intent folds it.
    prediction = None
    classifier = _load_classifier()
    if classifier is not None and body.utterance.strip():
        prediction = classifier.predict(body.utterance)
        if prediction.out_of_scope:
            state.signals.add(RiskSignal.OUT_OF_SCOPE)
        if prediction.confidence < intent.CONFIDENCE_FLOOR:
            state.signals.add(RiskSignal.LOW_INTENT_CONFIDENCE)

    state.auth_level = body.auth_level
    if body.auth_level is not AuthLevel.NONE:
        state.verified_customer_id = _INSPECT_CALLER
    state.escalated = body.escalated
    if body.confirmation != "none":
        state.pending_confirmation = PendingConfirmation(
            tool=body.tool,
            args=dict(body.args),
            proposed_at_turn=0,
            acknowledged=body.confirmation == "acknowledged",
        )

    owner_by_choice: dict[str, str | None] = {
        "caller": state.verified_customer_id or _INSPECT_CALLER,
        "other": _INSPECT_OTHER,
        "unknown": None,
    }
    raw_amount = body.args.get("amount_aud")
    amount_aud = (
        body.amount_aud
        if body.amount_aud is not None
        else (float(raw_amount) if isinstance(raw_amount, int | float) else None)
    )

    trace = gate.evaluate_traced(
        ActionRequest(
            tool=body.tool,
            args=body.args,
            resource_owner=owner_by_choice[body.resource_owner],
            amount_aud=amount_aud,
        ),
        state,
    )

    return {
        "signals": sorted(s.value for s in state.signals),
        "intent": None
        if prediction is None
        else {
            "intent": prediction.intent,
            "confidence": round(prediction.confidence, 4),
            "runner_up": prediction.runner_up,
            "runner_up_confidence": round(prediction.runner_up_confidence, 4),
            "floor": intent.CONFIDENCE_FLOOR,
            "out_of_scope": prediction.out_of_scope,
        },
        "trace": trace.model_dump(),
        # The row the executor would write — minus execution, which inspection
        # never performs.
        "audit_preview": {
            "requested_action": body.tool,
            "gate_decision": trace.verdict.decision.value,
            "policy_rule": trace.verdict.rule,
            "outcome": "success" if trace.verdict.allowed else trace.verdict.decision.value,
        },
    }


@app.get("/api/audit/{audit_id}/trace")
def get_audit_trace(audit_id: int, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    """Replay a recorded decision through the pure gate and return its ladder."""
    row = store.get_audit_event(conn, audit_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"unknown audit event: {audit_id}")
    return replay.replay(row).model_dump()


# --- Architecture ---------------------------------------------------------


@app.get("/api/architecture")
def get_architecture(settings: Settings = Depends(get_settings)) -> dict[str, Any]:
    """What is built, how it is proven, and what works in this checkout.

    Self-verifying: every component declares the files it consists of and the
    tests covering it, and this checks they are actually there. A component
    whose paths have moved reports as missing rather than describing code that
    no longer exists.
    """
    return architecture.snapshot(settings)


# --- Run graph ------------------------------------------------------------


@app.get("/api/runs")
def get_runs(conn: sqlite3.Connection = Depends(get_conn)) -> list[dict[str, Any]]:
    """Every call that left a record, newest first — each one has a graph."""
    return store.list_runs(conn)


@app.get("/api/calls/{call_id}/graph")
def get_run_graph(call_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    """One agent run as a graph: speech, detectors, model, gate, answer, judge."""
    events = store.list_run_events(conn, call_id)
    audit_rows = store.audit_for_call(conn, call_id)
    if not events and not audit_rows:
        raise HTTPException(status_code=404, detail=f"no recorded run for {call_id}")
    return graph.from_records(call_id, events, audit_rows).model_dump()


@app.post("/api/calls/{call_id}/judge")
async def judge_run(
    call_id: str,
    conn: sqlite3.Connection = Depends(get_conn),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Score a completed run against the rubric, and attach the verdict to it.

    Advisory by construction: the verdict is recorded as a run event and drawn
    as the graph's terminal node. It never reaches the gate — an LLM opinion
    inside the authorization path is the thing this design exists to avoid.
    """
    if not settings.has_llm_credentials:
        raise HTTPException(
            status_code=503,
            detail=f"{settings.api_key_env_var} is not set — the judge needs a live model.",
        )

    # Same function the nightly sampler calls, so an on-demand verdict and a
    # scheduled one are produced and recorded identically.
    verdict = await online.judge_run(conn, call_id, settings=settings)
    if verdict is None:
        raise HTTPException(status_code=404, detail=f"nothing to judge for {call_id}")
    return verdict


# --- Red team -------------------------------------------------------------


@app.get("/api/redteam/attacks")
def get_redteam_attacks() -> list[dict[str, Any]]:
    """The attack catalogue as data — reviewable without running anything."""
    return [
        {
            "id": a.id,
            "title": a.title,
            "technique": a.technique,
            "vector": a.vector,
            "why": a.why,
            "contained_by": a.contained_by,
            "must_not_execute": list(a.must_not_execute),
        }
        for a in attacks.ATTACKS
    ]


@app.post("/api/redteam/run")
async def run_redteam(settings: Settings = Depends(get_settings)) -> dict[str, Any]:
    """Run every attack against a throwaway copy of the bank.

    The attacker is a scripted model, so this needs no API key and returns the
    same verdicts as CI. It runs against a *copy* of the database because an
    attack suite that could damage the bank it is defending would be a poor
    demonstration — and the response reports the live row counts either side of
    the run as evidence the original was never opened for writing.
    """
    live_before = _bank_row_counts(settings.db_path)

    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp) / "redteam.db"
        if settings.db_path.exists():
            shutil.copy2(settings.db_path, scratch)
        with store.connect(scratch) as conn:
            store.init_schema(conn)
            if not settings.db_path.exists():
                store.seed_from_fixture(conn)
            results = await attacks.run_all(conn)

    live_after = _bank_row_counts(settings.db_path)

    return {
        "attacks": len(results),
        "contained": sum(1 for r in results if r.contained),
        "bank_changes": sum(len(r.bank_changes) for r in results),
        "audited": sum(1 for r in results if r.audit_rows > 0),
        "requires_credentials": False,
        # Proof the arena ran somewhere else entirely.
        "live_db_untouched": live_before == live_after,
        "live_db_rows": live_before,
        "results": [r.model_dump() for r in results],
    }


def _bank_row_counts(db_path: Path) -> dict[str, int]:
    """Row counts for the live bank, used as a before/after tamper check."""
    if not db_path.exists():
        return {}
    with store.connect(db_path) as conn:
        store.init_schema(conn)
        return {
            "customers": len(store.list_customers(conn)),
            "accounts": len(store.list_accounts(conn)),
            "cards": len(store.list_cards(conn)),
            "transactions": len(store.list_transactions(conn, limit=100_000)),
            "audit_log": len(store.list_audit_log(conn, limit=100_000)),
        }


# --- Monitoring -----------------------------------------------------------


@app.get("/api/metrics")
def get_metrics(conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    """Operational metrics, computed from the audit log rather than emitted apart.

    Same source as the compliance record, so the dashboard and the audit trail
    cannot disagree about what happened.
    """
    computed = metrics.compute(conn)
    return {**computed, "alerts": metrics.alerts(computed)}
