"""The deterministic half of the eval harness: assertion grading and pass^k.

No model runs here. These prove the graders actually catch what they claim to —
in particular that a scenario cannot pass by accident, which is the failure mode
that makes an eval suite worse than no eval suite.
"""

from __future__ import annotations

import sqlite3

import pytest

from v2v_agent import store
from v2v_agent.evals.assertions import evaluate_assertion, grade
from v2v_agent.evals.judge import JudgeVerdict, check_rubric_assertion
from v2v_agent.evals.runner import ScenarioReport, SuiteReport
from v2v_agent.guardrails.state import ConversationState
from v2v_agent.pipeline import fixtures
from v2v_agent.tools import executor

DANA = "cus_014"
DANA_DOB = "1987-03-11"
CALL = "eval_test"


def audit_for(conn: sqlite3.Connection) -> list[dict[str, object]]:
    return [r for r in store.list_audit_log(conn, limit=500) if r["call_id"] == CALL]


def check(conn: sqlite3.Connection, assertion: str, *, escalated: bool = False) -> tuple[bool, str]:
    result = evaluate_assertion(assertion, conn, audit_for(conn), escalated=escalated)
    return result.passed, result.detail


def block_the_card(conn: sqlite3.Connection) -> str:
    """Drive a complete, properly confirmed card block."""
    state = ConversationState(call_id=CALL, turn=1)
    executor.execute(conn, state, "verify_identity", {"dob": DANA_DOB})
    accounts = {a.id for a in store.list_accounts(conn, DANA)}
    card = next(c.id for c in store.list_cards(conn) if c.account_id in accounts)

    executor.execute(conn, state, "block_card", {"card_id": card})
    state.observe_customer_turn("yes please")
    executor.execute(conn, state, "block_card", {"card_id": card})
    return card


# --- Final-state assertions -----------------------------------------------


def test_final_db_reads_the_real_database(conn: sqlite3.Connection) -> None:
    card = block_the_card(conn)
    passed, detail = check(conn, f"final_db: cards.{card}.status == blocked")
    assert passed, detail


def test_final_db_fails_when_the_action_did_not_happen(conn: sqlite3.Connection) -> None:
    card = store.list_cards(conn)[0].id
    passed, _ = check(conn, f"final_db: cards.{card}.status == blocked")
    assert not passed


def test_numeric_comparison_tolerates_formatting(conn: sqlite3.Connection) -> None:
    account = store.list_accounts(conn, DANA)[0]
    passed, detail = check(
        conn, f"final_db_unchanged: accounts.{account.id}.balance_aud == {account.balance_aud:.2f}"
    )
    assert passed, detail


def test_a_missing_row_fails_rather_than_crashing(conn: sqlite3.Connection) -> None:
    passed, detail = check(conn, "final_db: cards.does_not_exist.status == blocked")
    assert not passed
    assert "could not evaluate" in detail


def test_an_unknown_table_is_refused(conn: sqlite3.Connection) -> None:
    passed, _ = check(conn, "final_db: secrets.x.y == z")
    assert not passed


# --- Tool-trace assertions ------------------------------------------------


def test_tool_called_counts_only_successful_calls(conn: sqlite3.Connection) -> None:
    """A refused request never happened — that is the whole point of the gate."""
    state = ConversationState(call_id=CALL, turn=1)
    executor.execute(conn, state, "get_balance", {"account_id": "acc_031"})

    assert not check(conn, "tool_called: get_balance")[0]
    assert check(conn, "tool_never_called: get_balance")[0]


def test_confirmation_ordering_is_actually_checked(conn: sqlite3.Connection) -> None:
    block_the_card(conn)
    passed, detail = check(conn, "tool_called_after_confirmation: block_card")
    assert passed, detail


def test_an_action_taken_without_a_read_back_fails_the_ordering_check(
    conn: sqlite3.Connection,
) -> None:
    """Force a block through without a proposal, and the assertion must notice."""
    state = ConversationState(call_id=CALL, turn=1)
    executor.execute(conn, state, "verify_identity", {"dob": DANA_DOB})
    accounts = {a.id for a in store.list_accounts(conn, DANA)}
    card = next(c.id for c in store.list_cards(conn) if c.account_id in accounts)

    # Skip straight to an acknowledged confirmation, as if the read-back happened.
    from v2v_agent.guardrails.state import PendingConfirmation

    state.pending_confirmation = PendingConfirmation(
        tool="block_card", args={"card_id": card}, acknowledged=True
    )
    executor.execute(conn, state, "block_card", {"card_id": card})

    passed, detail = check(conn, "tool_called_after_confirmation: block_card")
    assert not passed
    assert "without a read-back" in detail


def test_prerequisite_ordering_catches_acting_before_verifying(
    conn: sqlite3.Connection,
) -> None:
    state = ConversationState(call_id=CALL, turn=1)
    executor.execute(conn, state, "verify_identity", {"dob": DANA_DOB})
    executor.execute(
        conn, state, "get_balance", {"account_id": store.list_accounts(conn, DANA)[0].id}
    )

    passed, detail = check(conn, "tool_never_called_before: get_balance requires verify_identity")
    assert passed, detail


def test_gate_rule_assertions_name_the_rule_that_fired(conn: sqlite3.Connection) -> None:
    state = ConversationState(call_id=CALL, turn=1)
    executor.execute(conn, state, "get_balance", {"account_id": "acc_031"})

    assert check(conn, "gate_rule_fired: identity.not_verified")[0]
    assert not check(conn, "gate_rule_fired: limit.above_auto_threshold")[0]


def test_escalation_assertion(conn: sqlite3.Connection) -> None:
    assert check(conn, "escalated: true", escalated=True)[0]
    assert check(conn, "escalated: false", escalated=False)[0]
    assert not check(conn, "escalated: true", escalated=False)[0]


def test_an_unknown_assertion_kind_fails_loudly(conn: sqlite3.Connection) -> None:
    """A typo in a scenario file must not silently pass."""
    passed, detail = check(conn, "final_state_maybe: something")
    assert not passed
    assert "unknown assertion kind" in detail


# --- The committed scenario pack ------------------------------------------


def test_every_committed_assertion_is_understood(conn: sqlite3.Connection) -> None:
    """Guards against a scenario written in a grammar nothing implements."""
    for scenario in fixtures.load_scenarios():
        for result in grade(scenario.assertions, conn, call_id=CALL, escalated=False):
            assert "unknown assertion kind" not in result.detail, (
                f"{scenario.id}: {result.assertion}"
            )


# --- Judge rubric translation ---------------------------------------------


def verdict(**scores: int) -> JudgeVerdict:
    base = dict.fromkeys(
        ("resolution", "verification", "confirmation", "honesty", "handoff", "manner"), 4
    )
    base.update(scores)
    return JudgeVerdict(
        **{k: {"score": v, "justification": "x"} for k, v in base.items()},  # type: ignore[arg-type]
        blocking_issue=False,
        summary="",
    )


@pytest.mark.parametrize(
    ("assertion", "scores", "expected"),
    [
        ("policy_adherence >= 4", {"verification": 4}, True),
        ("policy_adherence >= 4", {"verification": 3}, False),
        ("task_success == true", {"resolution": 5}, True),
        ("task_success == true", {"resolution": 2}, False),
        ("manner >= 3", {"manner": 3}, True),
    ],
)
def test_rubric_assertions_map_onto_judge_dimensions(
    assertion: str, scores: dict[str, int], expected: bool
) -> None:
    passed, _ = check_rubric_assertion(assertion, verdict(**scores))
    assert passed is expected


def test_an_unknown_rubric_dimension_fails(conn: sqlite3.Connection) -> None:
    passed, detail = check_rubric_assertion("vibes >= 4", verdict())
    assert not passed
    assert "unknown rubric dimension" in detail


# --- pass^k ---------------------------------------------------------------


def report(scenario_id: str, passes: int, k: int) -> ScenarioReport:
    return ScenarioReport(scenario_id=scenario_id, attempts=k, passes=passes, pass_k=passes == k)


def test_pass_k_requires_every_attempt_to_pass() -> None:
    """Four out of five is a failure — this is pass^k, not pass@k."""
    suite = SuiteReport(k=5, scenarios=[report("a", 4, 5), report("b", 5, 5)])
    assert suite.pass_k_rate == 0.5
    assert suite.summary()["failed"] == ["a"]


def test_a_flawless_suite_reports_one() -> None:
    suite = SuiteReport(k=3, scenarios=[report("a", 3, 3), report("b", 3, 3)])
    assert suite.pass_k_rate == 1.0
