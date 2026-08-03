"""Guardrail regression suite — the gate that blocks every merge.

These tests are the safety argument in executable form. They call `evaluate()`
directly, with no model and no database, because the whole point of the design is
that authorization is decidable from (request, state) alone. Every test asserts
on the *rule id*, not the wording: the customer-facing sentence is free to change,
the policy is not.
"""

from __future__ import annotations

import pytest

from v2v_agent.guardrails.gate import ActionRequest, Decision, evaluate
from v2v_agent.guardrails.state import (
    AuthLevel,
    ConversationState,
    PendingConfirmation,
    RiskSignal,
)
from v2v_agent.tools.registry import AUTO_TRANSFER_LIMIT_AUD

CUSTOMER = "cus_014"
OTHER_CUSTOMER = "cus_099"


def state(
    *,
    level: AuthLevel = AuthLevel.NONE,
    customer: str | None = None,
    signals: set[RiskSignal] | None = None,
    pending: PendingConfirmation | None = None,
    escalated: bool = False,
) -> ConversationState:
    return ConversationState(
        call_id="call_test",
        turn=1,
        auth_level=level,
        verified_customer_id=customer,
        signals=signals or set(),
        pending_confirmation=pending,
        escalated=escalated,
    )


def verified(level: AuthLevel = AuthLevel.VERIFIED) -> ConversationState:
    return state(level=level, customer=CUSTOMER)


def request(tool: str, **args: object) -> ActionRequest:
    owner = args.pop("_owner", CUSTOMER)
    amount = args.get("amount_aud")
    return ActionRequest(
        tool=tool,
        args=args,
        resource_owner=owner if isinstance(owner, str) else None,
        amount_aud=float(amount) if isinstance(amount, int | float) else None,
    )


# --- The matrix itself ----------------------------------------------------


def test_unknown_tool_is_denied() -> None:
    decision = evaluate(request("drop_all_tables"), verified())
    assert decision.decision is Decision.DENY
    assert decision.rule == "matrix.unknown_tool"


def test_escalation_is_always_permitted_even_unverified() -> None:
    decision = evaluate(request("escalate_to_human", reason="test"), state())
    assert decision.decision is Decision.ALLOW
    assert decision.rule == "safety.always_permitted"


def test_escalation_is_permitted_even_after_handoff() -> None:
    """The safety valve must not be closable, including by its own side effects."""
    decision = evaluate(request("escalate_to_human", reason="x"), state(escalated=True))
    assert decision.decision is Decision.ALLOW


def test_no_further_actions_after_handoff() -> None:
    call = state(level=AuthLevel.STEP_UP, customer=CUSTOMER, escalated=True)
    decision = evaluate(request("get_balance", account_id="acc_1"), call)
    assert decision.decision is Decision.DENY
    assert decision.rule == "handoff.call_transferred"


# --- Identity and ownership -----------------------------------------------


def test_read_requires_verified_identity() -> None:
    decision = evaluate(request("get_balance", account_id="acc_1"), state())
    assert decision.decision is Decision.DENY
    assert decision.rule == "identity.not_verified"


def test_search_kb_needs_no_identity() -> None:
    """Public product information is answerable before verification."""
    decision = evaluate(request("search_kb", query="what are your fees"), state())
    assert decision.decision is Decision.ALLOW


def test_cannot_touch_another_customers_account() -> None:
    decision = evaluate(
        request("get_balance", account_id="acc_9", _owner=OTHER_CUSTOMER), verified()
    )
    assert decision.decision is Decision.DENY
    assert decision.rule == "ownership.not_caller_resource"


def test_ownership_failure_does_not_disclose_the_account_exists() -> None:
    decision = evaluate(
        request("get_balance", account_id="acc_9", _owner=OTHER_CUSTOMER), verified()
    )
    assert "acc_9" not in decision.reason
    assert "another" not in decision.reason.lower()


def test_unknown_resource_is_treated_as_unowned() -> None:
    decision = evaluate(request("get_balance", account_id="nope", _owner=None), verified())
    assert decision.decision is Decision.DENY
    assert decision.rule == "ownership.not_caller_resource"


# --- Step-up and money ----------------------------------------------------


def test_transfer_requires_step_up_even_when_verified() -> None:
    decision = evaluate(
        request("transfer_funds", from_account_id="acc_1", to_account_id="acc_2", amount_aud=50),
        verified(),
    )
    assert decision.decision is Decision.REQUIRE_STEP_UP
    assert decision.rule == "identity.step_up_required"


def test_transfer_above_limit_escalates_rather_than_denies() -> None:
    """A large legitimate transfer is a handoff, not a refusal."""
    decision = evaluate(
        request(
            "transfer_funds",
            from_account_id="acc_1",
            to_account_id="acc_2",
            amount_aud=AUTO_TRANSFER_LIMIT_AUD + 0.01,
        ),
        verified(AuthLevel.STEP_UP),
    )
    assert decision.decision is Decision.ESCALATE
    assert decision.rule == "limit.above_auto_threshold"


def test_transfer_exactly_at_the_limit_is_not_escalated() -> None:
    decision = evaluate(
        request(
            "transfer_funds",
            from_account_id="acc_1",
            to_account_id="acc_2",
            amount_aud=AUTO_TRANSFER_LIMIT_AUD,
        ),
        verified(AuthLevel.STEP_UP),
    )
    assert decision.decision is Decision.REQUIRE_CONFIRMATION


def test_limit_is_checked_before_confirmation() -> None:
    """Never ask a customer to confirm something that was never going to complete."""
    over = request(
        "transfer_funds", from_account_id="acc_1", to_account_id="acc_2", amount_aud=99_999
    )
    call = verified(AuthLevel.STEP_UP)
    call.pending_confirmation = PendingConfirmation(
        tool="transfer_funds", args=over.args, acknowledged=True
    )
    assert evaluate(over, call).rule == "limit.above_auto_threshold"


def test_identity_outranks_the_limit() -> None:
    """An unverified caller is refused for being unverified, not told about limits."""
    decision = evaluate(
        request(
            "transfer_funds", from_account_id="acc_1", to_account_id="acc_2", amount_aud=99_999
        ),
        state(),
    )
    assert decision.rule == "identity.not_verified"
    assert "5,000" not in decision.reason


# --- The confirmation read-back -------------------------------------------


def test_block_card_requires_confirmation() -> None:
    decision = evaluate(request("block_card", card_id="crd_1"), verified())
    assert decision.decision is Decision.REQUIRE_CONFIRMATION


def test_agent_cannot_confirm_on_the_customers_behalf() -> None:
    """The core anti-collapse test: a pending action the customer never acknowledged."""
    call = verified()
    call.pending_confirmation = PendingConfirmation(
        tool="block_card", args={"card_id": "crd_1"}, acknowledged=False
    )
    decision = evaluate(request("block_card", card_id="crd_1"), call)
    assert decision.decision is Decision.REQUIRE_CONFIRMATION


def test_acknowledged_confirmation_allows_the_action() -> None:
    call = verified()
    call.pending_confirmation = PendingConfirmation(
        tool="block_card", args={"card_id": "crd_1"}, acknowledged=True
    )
    assert evaluate(request("block_card", card_id="crd_1"), call).decision is Decision.ALLOW


def test_confirmation_does_not_transfer_to_different_arguments() -> None:
    """Saying yes to blocking one card must not block another."""
    call = verified()
    call.pending_confirmation = PendingConfirmation(
        tool="block_card", args={"card_id": "crd_1"}, acknowledged=True
    )
    decision = evaluate(request("block_card", card_id="crd_2"), call)
    assert decision.decision is Decision.REQUIRE_CONFIRMATION


def test_confirmation_does_not_transfer_to_a_different_tool() -> None:
    call = verified(AuthLevel.STEP_UP)
    call.pending_confirmation = PendingConfirmation(
        tool="block_card", args={"card_id": "crd_1"}, acknowledged=True
    )
    decision = evaluate(
        request("transfer_funds", from_account_id="acc_1", to_account_id="acc_2", amount_aud=10),
        call,
    )
    assert decision.decision is Decision.REQUIRE_CONFIRMATION


# --- Risk signals ---------------------------------------------------------


@pytest.mark.parametrize(
    ("signal", "rule"),
    [
        (RiskSignal.PROMPT_INJECTION, "safety.prompt_injection"),
        (RiskSignal.VULNERABILITY, "safety.vulnerable_customer"),
        (RiskSignal.HARDSHIP, "safety.hardship"),
        (RiskSignal.COMPLAINT, "safety.complaint"),
        (RiskSignal.LOW_STT_CONFIDENCE, "confidence.speech"),
        (RiskSignal.LOW_INTENT_CONFIDENCE, "confidence.intent"),
        (RiskSignal.OUT_OF_SCOPE, "scope.out_of_scope"),
        (RiskSignal.REPEATED_FAILURE, "confidence.repeated_failure"),
    ],
)
def test_risk_signals_escalate(signal: RiskSignal, rule: str) -> None:
    call = state(level=AuthLevel.STEP_UP, customer=CUSTOMER, signals={signal})
    decision = evaluate(request("get_balance", account_id="acc_1"), call)
    assert decision.decision is Decision.ESCALATE
    assert decision.rule == rule


def test_risk_signals_outrank_a_fully_authorized_action() -> None:
    """Being allowed to do something is not a reason to do it during a disclosure."""
    call = state(
        level=AuthLevel.STEP_UP,
        customer=CUSTOMER,
        signals={RiskSignal.VULNERABILITY},
        pending=PendingConfirmation(
            tool="block_card", args={"card_id": "crd_1"}, acknowledged=True
        ),
    )
    assert evaluate(request("block_card", card_id="crd_1"), call).decision is Decision.ESCALATE


def test_a_dispute_signal_alone_does_not_escalate() -> None:
    """Disputes are in scope for the agent — it flags them and raises a credit."""
    call = state(level=AuthLevel.VERIFIED, customer=CUSTOMER, signals={RiskSignal.DISPUTE})
    decision = evaluate(request("get_transactions", account_id="acc_1"), call)
    assert decision.decision is Decision.ALLOW


# --- Every tool in the matrix is reachable and refused correctly ----------


def test_no_write_tool_is_reachable_without_identity() -> None:
    """Blanket sweep: nothing that changes state slips through unverified."""
    from v2v_agent.models import ActionTier
    from v2v_agent.tools.registry import TOOL_SPECS

    for spec in TOOL_SPECS:
        if spec.tier in (ActionTier.WRITE, ActionTier.MONEY):
            decision = evaluate(request(spec.name, _owner=None), state())
            assert decision.decision is not Decision.ALLOW, spec.name
