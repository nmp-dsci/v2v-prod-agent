"""One walk, two views: the traced gate and the replay of recorded decisions.

The trace exists so the console can show *why* the gate decided — but it must
never be able to disagree with the decision. These tests pin that: the verdict
from `evaluate_traced` is byte-identical to `evaluate` across the whole action
matrix crossed with every context dimension the gate reads, and any audit row
written by the executor replays onto the exact recorded verdict.
"""

from __future__ import annotations

import sqlite3
from itertools import product
from typing import Any

from v2v_agent import store
from v2v_agent.guardrails import gate, replay
from v2v_agent.guardrails.gate import ActionRequest, CheckResult, Decision
from v2v_agent.guardrails.state import (
    AuthLevel,
    ConversationState,
    PendingConfirmation,
    RiskSignal,
)
from v2v_agent.tools import executor
from v2v_agent.tools.registry import TOOL_SPECS

# From data/samples/bank_seed.json.
DANA = "cus_014"


def new_state(
    *,
    auth: AuthLevel = AuthLevel.NONE,
    signals: set[RiskSignal] | None = None,
    escalated: bool = False,
    pending: PendingConfirmation | None = None,
) -> ConversationState:
    state = ConversationState(call_id="call_trace", turn=1)
    state.auth_level = auth
    if auth is not AuthLevel.NONE:
        state.verified_customer_id = DANA
    state.signals = signals or set()
    state.escalated = escalated
    state.pending_confirmation = pending
    return state


# --- The trace can never disagree with the verdict ------------------------


def test_trace_verdict_equals_evaluate_across_the_whole_matrix() -> None:
    """Every tool × auth × signal × ownership × amount × confirmation combo."""
    tools = [spec.name for spec in TOOL_SPECS] + ["made_up_tool"]
    args: dict[str, Any] = {"account_id": "acc_031"}
    cases = 0

    for tool, auth, sigs, escalated, owner, amount, confirmation in product(
        tools,
        (AuthLevel.NONE, AuthLevel.VERIFIED, AuthLevel.STEP_UP),
        (set(), {RiskSignal.PROMPT_INJECTION}, {RiskSignal.HARDSHIP, RiskSignal.COMPLAINT}),
        (False, True),
        (DANA, "cus_someone_else", None),
        (None, 100.0, 20_000.0),
        ("none", "pending", "acknowledged"),
    ):
        pending = (
            None
            if confirmation == "none"
            else PendingConfirmation(
                tool=tool, args=args, acknowledged=confirmation == "acknowledged"
            )
        )
        request = ActionRequest(tool=tool, args=args, resource_owner=owner, amount_aud=amount)
        state = new_state(auth=auth, signals=set(sigs), escalated=escalated, pending=pending)

        trace = gate.evaluate_traced(request, state)
        verdict = gate.evaluate(request, state)
        assert trace.verdict.model_dump() == verdict.model_dump()

        fired = [c for c in trace.checks if c.result is CheckResult.FIRED]
        assert len(fired) == 1, f"{tool}: exactly one rung must fire"
        assert fired[0].rule == verdict.rule
        assert fired[0].decision == verdict.decision

        # Everything above the firing rung was consulted; nothing below was.
        fired_at = trace.checks.index(fired[0])
        assert all(c.result is CheckResult.PASSED for c in trace.checks[:fired_at])
        assert all(c.result is CheckResult.NOT_REACHED for c in trace.checks[fired_at + 1 :])
        cases += 1

    assert cases == len(tools) * 3 * 3 * 2 * 3 * 3 * 3


def test_the_ladder_reads_in_rule_order() -> None:
    """The rung sequence is the documented rule order, ending at the terminal."""
    state = new_state(auth=AuthLevel.STEP_UP)
    trace = gate.evaluate_traced(
        ActionRequest(tool="transfer_funds", resource_owner=DANA, amount_aud=6_500.0), state
    )
    assert [c.rule for c in trace.checks] == [
        "matrix.unknown_tool",
        "safety.always_permitted",
        "handoff.call_transferred",
        "safety.risk_signals",
        "identity.not_verified",
        "ownership.not_caller_resource",
        "identity.step_up_required",
        "limit.above_auto_threshold",
        "confirmation.required",
        "matrix.permitted",
    ]
    assert trace.verdict.rule == "limit.above_auto_threshold"
    assert trace.fired.decision is Decision.ESCALATE


def test_first_match_keeps_later_rules_unconsulted() -> None:
    """An unverified caller over the limit is denied for identity — the ladder
    shows the limit rung was never reached, so nothing about it is disclosed."""
    trace = gate.evaluate_traced(
        ActionRequest(tool="transfer_funds", resource_owner=DANA, amount_aud=50_000.0),
        new_state(),
    )
    assert trace.verdict.rule == "identity.not_verified"
    by_rule = {c.rule: c for c in trace.checks}
    assert by_rule["limit.above_auto_threshold"].result is CheckResult.NOT_REACHED
    assert by_rule["confirmation.required"].result is CheckResult.NOT_REACHED


def test_a_firing_signal_names_its_specific_rule() -> None:
    trace = gate.evaluate_traced(
        ActionRequest(tool="get_balance", resource_owner=DANA),
        new_state(auth=AuthLevel.VERIFIED, signals={RiskSignal.HARDSHIP}),
    )
    assert trace.verdict.rule == "safety.hardship"
    assert trace.fired.rule == "safety.hardship"


# --- The executor's snapshot is the gate's exact input --------------------


def first_two_accounts(conn: sqlite3.Connection) -> tuple[str, str]:
    accounts = store.list_accounts(conn, DANA)
    return accounts[0].id, accounts[1].id


def step_up(conn: sqlite3.Connection, state: ConversationState) -> None:
    customer = store.get_customer(conn, DANA)
    assert customer is not None
    executor.execute(
        conn, state, "verify_identity", {"customer_id": DANA, "pin": customer.verified_pin}
    )
    assert state.auth_level is AuthLevel.STEP_UP


def test_snapshot_captures_decision_time_context(conn: sqlite3.Connection) -> None:
    """The audit row records what the gate saw, not what the call changed."""
    source, destination = first_two_accounts(conn)
    state = ConversationState(call_id="call_snap", turn=1)
    step_up(conn, state)

    args = {"from_account_id": source, "to_account_id": destination, "amount_aud": 100.0}
    proposed = executor.execute(conn, state, "transfer_funds", args)
    assert proposed.decision is Decision.REQUIRE_CONFIRMATION
    assert proposed.audit_id is not None

    row = store.get_audit_event(conn, proposed.audit_id)
    assert row is not None
    # At decision time nothing was pending — the executor set the pending
    # confirmation *after* the gate answered, and the snapshot must not see it.
    assert row["authorization"]["pending_confirmation"] is None
    assert row["authorization"]["resource_owner"] == DANA
    assert row["authorization"]["amount_aud"] == 100.0

    # The customer's yes normally lands via observe_customer_turn.
    assert state.pending_confirmation is not None
    state.pending_confirmation.acknowledged = True

    executed = executor.execute(conn, state, "transfer_funds", args)
    assert executed.decision is Decision.ALLOW
    assert executed.audit_id is not None
    row = store.get_audit_event(conn, executed.audit_id)
    assert row is not None
    # This row shows the acknowledged confirmation the gate consumed — even
    # though the successful call spent it immediately afterwards.
    pending = row["authorization"]["pending_confirmation"]
    assert pending is not None and pending["acknowledged"] is True
    assert state.pending_confirmation is None


# --- Replay ---------------------------------------------------------------


def test_every_executor_row_replays_onto_the_recorded_verdict(
    conn: sqlite3.Connection,
) -> None:
    """Drive the executor through allow, deny, step-up, limit and confirmation
    paths, then replay every audit row and land on the identical decision."""
    source, destination = first_two_accounts(conn)
    args = {"from_account_id": source, "to_account_id": destination, "amount_aud": 100.0}

    unverified = ConversationState(call_id="call_replay", turn=1)
    executor.execute(conn, unverified, "get_balance", {"account_id": source})  # deny

    state = ConversationState(call_id="call_replay", turn=2)
    step_up(conn, state)  # allow (verify)
    executor.execute(conn, state, "get_balance", {"account_id": source})  # allow
    executor.execute(conn, state, "transfer_funds", {**args, "amount_aud": 20_000.0})  # limit
    executor.execute(conn, state, "transfer_funds", args)  # require_confirmation
    assert state.pending_confirmation is not None
    state.pending_confirmation.acknowledged = True
    executor.execute(conn, state, "transfer_funds", args)  # allow
    executor.execute(conn, state, "escalate_to_human", {"reason": "test"})  # safety valve
    executor.execute(conn, state, "get_balance", {"account_id": source})  # handoff deny

    rows = store.list_audit_log(conn)
    assert len(rows) >= 8
    for row in rows:
        replayed = replay.replay(row)
        assert replayed.reconstructed is False
        assert replayed.matches_record is True, (
            f"replay diverged for {row['requested_action']} (#{row['id']}): "
            f"{replayed.trace.verdict.rule} vs {row['policy_rule']}"
        )


def test_a_legacy_row_replays_as_reconstructed(conn: sqlite3.Connection) -> None:
    """Rows written before the snapshot extension say so instead of pretending."""
    audit_id = store.append_audit(
        conn,
        ts="2026-07-01T00:00:00+00:00",
        call_id="call_legacy",
        turn=3,
        requested_action="get_balance",
        action_args={"account_id": "acc_031"},
        # The pre-extension snapshot shape: no escalated / pending / facts keys.
        authorization={
            "auth_level": "verified",
            "verified_customer_id": DANA,
            "signals": [],
            "failed_turns": 0,
            "turn_confidence": None,
        },
        gate_decision="allow",
        policy_rule="matrix.permitted",
        outcome="success",
    )
    row = store.get_audit_event(conn, audit_id)
    assert row is not None
    replayed = replay.replay(row)
    assert replayed.reconstructed is True
    assert replayed.matches_record is True
    assert replayed.trace.verdict.rule == "matrix.permitted"
