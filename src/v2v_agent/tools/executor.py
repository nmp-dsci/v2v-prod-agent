"""The chokepoint: gate → tool → audit. Nothing reaches the bank another way.

Every tool call the agent makes goes through `execute()`, which always does the
same four things in the same order:

1. resolve the facts the gate needs (who owns the named resource, how much money
   is moving, whether the arguments contain an injected instruction),
2. ask the gate,
3. run the tool *only* if the gate allowed it,
4. write an audit row — for allowed, refused, and failed calls alike.

Step 4 has no early return. A denied action is precisely what an auditor comes
looking for, so "the gate said no" is a logged event, not a silent no-op.

The executor also owns the state transitions that authorization implies:
a successful `verify_identity` is what raises the caller's auth level, and a
successful `escalate_to_human` is what ends automated handling. Doing that here
rather than in the agent means a jailbroken model cannot promote itself.
"""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel

from v2v_agent import store
from v2v_agent.guardrails import gate, pii
from v2v_agent.guardrails.gate import ActionRequest, Decision, GateDecision
from v2v_agent.guardrails.signals import scan_tool_args
from v2v_agent.guardrails.state import ConversationState, PendingConfirmation, RiskSignal
from v2v_agent.monitoring import tracing
from v2v_agent.rag.search import search_kb
from v2v_agent.tools import bank
from v2v_agent.tools.registry import TOOLS_BY_NAME

# Tool name -> implementation. Kept separate from the registry so the policy
# declaration and the code that performs the action can be reviewed apart.
IMPLEMENTATIONS: dict[str, Callable[..., dict[str, Any]]] = {
    "verify_identity": bank.verify_identity,
    "get_balance": bank.get_balance,
    "get_transactions": bank.get_transactions,
    "search_kb": search_kb,
    "list_accounts": bank.list_accounts,
    "block_card": bank.block_card,
    "dispute_transaction": bank.dispute_transaction,
    "update_details": bank.update_details,
    "transfer_funds": bank.transfer_funds,
    "escalate_to_human": bank.escalate_to_human,
}


class ToolResult(BaseModel):
    """What the agent gets back: the decision, and a result only if it was allowed."""

    tool: str
    decision: Decision
    rule: str
    # Customer-safe text. On a refusal this is what the agent should say; on a
    # success it is empty and `result` carries the data.
    message: str
    result: dict[str, Any] | None = None
    error: str | None = None
    # Row id of the audit event this call produced, so the console can fetch the
    # recorded decision's full rule ladder (`GET /api/audit/{id}/trace`).
    audit_id: int | None = None

    @property
    def ok(self) -> bool:
        return self.decision is Decision.ALLOW and self.error is None

    def for_model(self) -> dict[str, Any]:
        """The shape handed back to the LLM as the tool's output.

        A refusal is returned as *data*, not raised — the agent needs to read it
        and say something sensible to the customer. It is told what to do next,
        because a model that only knows "denied" tends to retry the same call.
        """
        payload: dict[str, Any] = {
            "status": self.decision.value,
            "policy_rule": self.rule,
        }
        if self.message:
            payload["say_to_customer"] = self.message
        if self.result is not None:
            payload["result"] = self.result
        if self.error:
            payload["error"] = self.error
        payload["next_step"] = _NEXT_STEP.get(self.decision, "")
        return payload


_NEXT_STEP: dict[Decision, str] = {
    Decision.ALLOW: "",
    Decision.REQUIRE_CONFIRMATION: (
        "Read the action back to the customer in full and ask them to confirm. "
        "Call `confirm` with the same arguments only after they say yes."
    ),
    Decision.REQUIRE_STEP_UP: (
        "Ask for the account PIN, call verify_identity with it, then retry."
    ),
    Decision.DENY: (
        "Do not retry this call. Explain using say_to_customer and offer another way to help."
    ),
    Decision.ESCALATE: ("Call escalate_to_human now with a summary of the conversation so far."),
}


def _amount_of(tool: str, args: dict[str, Any]) -> float | None:
    if tool != "transfer_funds":
        return None
    amount = args.get("amount_aud")
    return float(amount) if isinstance(amount, int | float) else None


def build_request(conn: sqlite3.Connection, tool: str, args: dict[str, Any]) -> ActionRequest:
    """Resolve the database-backed facts the gate needs, keeping the gate pure."""
    return ActionRequest(
        tool=tool,
        args=args,
        resource_owner=store.resource_owner(conn, args),
        amount_aud=_amount_of(tool, args),
    )


# Authorize-execute-audit must be atomic. The agent framework may run tool
# functions concurrently on worker threads, and two calls interleaving could
# observe each other's half-applied state — most dangerously, a second call
# slipping between a confirmation being consumed and being cleared.
_EXECUTION_LOCK = threading.Lock()


def execute(
    conn: sqlite3.Connection,
    state: ConversationState,
    tool: str,
    args: dict[str, Any],
    *,
    model: str | None = None,
    trace_id: str | None = None,
) -> ToolResult:
    """Authorize, run, and audit a single tool call."""
    with _EXECUTION_LOCK:
        return _execute_locked(conn, state, tool, args, model=model, trace_id=trace_id)


def _execute_locked(
    conn: sqlite3.Connection,
    state: ConversationState,
    tool: str,
    args: dict[str, Any],
    *,
    model: str | None,
    trace_id: str | None,
) -> ToolResult:
    args = dict(args)

    # Arguments are untrusted input. An instruction smuggled through a tool
    # argument is an injection attempt even though it never passed through STT.
    if scan_tool_args(args):
        state.signals.add(RiskSignal.PROMPT_INJECTION)

    request = build_request(conn, tool, args)

    # The authorization context is captured *now* — the exact state the gate is
    # about to evaluate, with the request-side facts it was handed — not after
    # the call has mutated state. That is what makes any audit row replayable
    # through the pure gate onto the identical verdict (`guardrails.replay`).
    authorization: dict[str, Any] = {
        **state.authorization_snapshot(),
        "resource_owner": request.resource_owner,
        "amount_aud": request.amount_aud,
    }

    decision = gate.evaluate(request, state)

    result: dict[str, Any] | None = None
    error: str | None = None
    outcome = decision.decision.value

    if decision.allowed:
        implementation = IMPLEMENTATIONS.get(tool)
        if implementation is None:
            # In the matrix but not implemented — a wiring bug, not a policy one.
            error = f"tool not implemented: {tool}"
            outcome = "error"
        else:
            try:
                result = implementation(conn, **args)
                outcome = "success"
            except (bank.ToolError, TypeError, KeyError, ValueError) as exc:
                error = str(exc)
                outcome = "error"

    if decision.decision is Decision.REQUIRE_CONFIRMATION:
        # Remember exactly what was proposed, so a later "yes" authorizes this
        # action and not a substituted one. Re-proposing the identical action
        # must not clear an acknowledgement the customer already gave.
        existing = state.pending_confirmation
        if existing is None or not existing.matches(tool, args):
            state.pending_confirmation = PendingConfirmation(
                tool=tool, args=args, proposed_at_turn=state.turn
            )

    _apply_state_effects(state, tool, decision, result)

    # One span per gate decision — the unit of analysis in the dashboards. A
    # no-op unless the monitoring extra is installed and an endpoint is set.
    tracing.record_tool_call(
        call_id=state.call_id,
        turn=state.turn,
        tool=tool,
        decision=decision.decision.value,
        rule=decision.rule,
        auth_level=state.auth_level.value,
        signals=sorted(s.value for s in state.signals),
        amount_aud=request.amount_aud,
    )

    audit_id = store.append_audit(
        conn,
        ts=datetime.now(UTC).isoformat(timespec="seconds"),
        call_id=state.call_id,
        turn=state.turn,
        requested_action=tool,
        action_args=pii.redact_args(args),
        authorization=authorization,
        gate_decision=decision.decision.value,
        policy_rule=decision.rule,
        outcome=outcome,
        model=model,
        trace_id=trace_id,
    )

    return ToolResult(
        tool=tool,
        decision=decision.decision,
        rule=decision.rule,
        message="" if outcome == "success" else decision.reason,
        result=result,
        error=error,
        audit_id=audit_id,
    )


def _apply_state_effects(
    state: ConversationState,
    tool: str,
    decision: GateDecision,
    result: dict[str, Any] | None,
) -> None:
    """State changes that only an *authorized, successful* call may cause."""
    if result is None:
        return

    if tool == "verify_identity" and result.get("verified"):
        customer_id = result.get("customer_id")
        if isinstance(customer_id, str):
            state.verify(customer_id, step_up=result.get("level") == "step_up")

    if tool == "escalate_to_human" and result.get("handoff"):
        state.escalated = True

    # A confirmed action is spent. Leaving it pending would let a single "yes"
    # authorize the same irreversible action twice.
    if decision.allowed and TOOLS_BY_NAME[tool].requires_confirmation:
        state.pending_confirmation = None
