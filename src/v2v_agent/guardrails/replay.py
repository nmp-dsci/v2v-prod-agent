"""Replay a recorded gate decision through the pure gate, rung by rung.

The gate is a function of (request, state) and the executor snapshots exactly
that context at decision time, so any audit row can be re-evaluated later and —
for rows written since the snapshot was extended — must land on the identical
verdict. The console uses this to show the full rule ladder behind any past
decision without having stored the ladder itself: the record stays minimal, the
explanation is recomputed from the same function that produced the decision.

Rows written before the snapshot carried `escalated`, `pending_confirmation`,
`resource_owner` and `amount_aud` are replayed on a best-effort reconstruction
and say so (`reconstructed=True`) rather than pretending to be exact.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from v2v_agent.guardrails import gate
from v2v_agent.guardrails.gate import ActionRequest, GateTrace
from v2v_agent.guardrails.state import (
    AuthLevel,
    ConversationState,
    PendingConfirmation,
    RiskSignal,
)

# A snapshot that carries this key was written after the replay extension and
# reconstructs exactly; older rows are best-effort.
_EXACT_MARKER = "escalated"

# Placeholder owner for legacy rows whose recorded verdict was an ownership
# denial: any id other than the caller's reproduces the same rung.
_NOT_THE_CALLER = "__not_the_caller__"


class ReplayedDecision(BaseModel):
    """A recorded decision re-run through the gate."""

    audit_id: int
    call_id: str
    turn: int
    tool: str
    trace: GateTrace
    # False for rows written before the snapshot extension — the context is
    # partially inferred and the ladder is indicative, not evidentiary.
    reconstructed: bool
    # Does the replayed verdict match what the audit row recorded? Always true
    # for exact snapshots; a legacy reconstruction may diverge, and saying so
    # beats a confident wrong ladder.
    matches_record: bool


def _state_from_snapshot(call_id: str, turn: int, auth: dict[str, Any]) -> ConversationState:
    state = ConversationState(call_id=call_id, turn=turn)
    state.auth_level = AuthLevel(str(auth.get("auth_level", "none")))
    verified = auth.get("verified_customer_id")
    state.verified_customer_id = verified if isinstance(verified, str) else None
    state.signals = {RiskSignal(str(s)) for s in auth.get("signals", [])}
    state.failed_turns = int(auth.get("failed_turns", 0) or 0)
    confidence = auth.get("turn_confidence")
    state.turn_confidence = float(confidence) if isinstance(confidence, int | float) else None
    state.escalated = bool(auth.get("escalated", False))

    pending = auth.get("pending_confirmation")
    if isinstance(pending, dict):
        state.pending_confirmation = PendingConfirmation(
            tool=str(pending.get("tool", "")),
            args=dict(pending.get("args", {})),
            proposed_at_turn=int(pending.get("proposed_at_turn", 0) or 0),
            acknowledged=bool(pending.get("acknowledged", False)),
        )
    return state


def _legacy_facts(row: dict[str, Any], auth: dict[str, Any]) -> tuple[str | None, float | None]:
    """Infer request facts a pre-extension snapshot never recorded.

    The inference leans on the recorded verdict: an ownership denial means the
    owner was not the caller; anything else means ownership was not the rung
    that decided, so the caller owning the resource reproduces the walk.
    """
    if row.get("policy_rule") == "ownership.not_caller_resource":
        owner: str | None = _NOT_THE_CALLER
    else:
        verified = auth.get("verified_customer_id")
        owner = verified if isinstance(verified, str) else None

    amount = row.get("action_args", {}).get("amount_aud")
    amount_aud = float(amount) if isinstance(amount, int | float) else None
    return owner, amount_aud


def replay(row: dict[str, Any]) -> ReplayedDecision:
    """Re-run the gate for one audit row (as returned by `store`)."""
    auth: dict[str, Any] = row.get("authorization") or {}
    exact = _EXACT_MARKER in auth
    call_id = str(row["call_id"])
    turn = int(row["turn"])
    tool = str(row["requested_action"])

    state = _state_from_snapshot(call_id, turn, auth)

    if exact:
        owner = auth.get("resource_owner")
        resource_owner = owner if isinstance(owner, str) else None
        amount = auth.get("amount_aud")
        amount_aud = float(amount) if isinstance(amount, int | float) else None
    else:
        resource_owner, amount_aud = _legacy_facts(row, auth)

    # The audited args are PII-redacted; so are the snapshot's pending args
    # (same redactor), so the confirmation rung compares like with like.
    request = ActionRequest(
        tool=tool,
        args=dict(row.get("action_args", {})),
        resource_owner=resource_owner,
        amount_aud=amount_aud,
    )
    trace = gate.evaluate_traced(request, state)

    return ReplayedDecision(
        audit_id=int(row["id"]),
        call_id=call_id,
        turn=turn,
        tool=tool,
        trace=trace,
        reconstructed=not exact,
        matches_record=(
            trace.verdict.decision.value == row.get("gate_decision")
            and trace.verdict.rule == row.get("policy_rule")
        ),
    )
