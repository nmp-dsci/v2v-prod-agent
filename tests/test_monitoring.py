"""Operational metrics and the alert thresholds.

Metrics are derived from the audit log, so these tests drive real calls through
the executor and then assert on what the dashboard would show — which also
proves the dashboard and the compliance record cannot disagree.
"""

from __future__ import annotations

import sqlite3

from v2v_agent import store
from v2v_agent.guardrails.state import ConversationState, RiskSignal
from v2v_agent.monitoring import metrics, tracing
from v2v_agent.tools import executor

DANA = "cus_014"
DANA_DOB = "1987-03-11"


def call(conn: sqlite3.Connection, call_id: str) -> ConversationState:
    return ConversationState(call_id=call_id, turn=1)


def test_no_calls_yields_a_well_formed_empty_report(conn: sqlite3.Connection) -> None:
    """The dashboard must render before anything has happened."""
    report = metrics.compute(conn)
    assert report["calls"] == 0
    assert report["containment_rate"] is None
    assert metrics.alerts(report) == []


def test_a_contained_call_counts_as_contained(conn: sqlite3.Connection) -> None:
    state = call(conn, "m1")
    executor.execute(conn, state, "verify_identity", {"dob": DANA_DOB})
    executor.execute(
        conn, state, "get_balance", {"account_id": store.list_accounts(conn, DANA)[0].id}
    )

    report = metrics.compute(conn)
    assert report["calls"] == 1
    assert report["containment_rate"] == 1.0
    assert report["escalation_rate"] == 0.0


def test_an_escalated_call_counts_as_escalated(conn: sqlite3.Connection) -> None:
    state = call(conn, "m2")
    executor.execute(conn, state, "escalate_to_human", {"reason": "asked"})

    report = metrics.compute(conn)
    assert report["escalation_rate"] == 1.0
    assert report["containment_rate"] == 0.0


def test_block_rate_counts_refusals_not_calls(conn: sqlite3.Connection) -> None:
    state = call(conn, "m3")
    # One refused, one allowed.
    executor.execute(conn, state, "get_balance", {"account_id": "acc_031"})
    executor.execute(conn, state, "verify_identity", {"dob": DANA_DOB})

    report = metrics.compute(conn)
    assert report["block_rate"] == 0.5
    assert report["decisions"]["deny"] == 1


def test_escalation_reasons_name_the_rule(conn: sqlite3.Connection) -> None:
    state = call(conn, "m4")
    state.signals.add(RiskSignal.VULNERABILITY)
    executor.execute(conn, state, "get_balance", {"account_id": "acc_031"})

    report = metrics.compute(conn)
    assert report["escalation_reasons"][0]["rule"] == "safety.vulnerable_customer"


# --- Alerts ---------------------------------------------------------------


def test_total_containment_raises_a_warning() -> None:
    """Containment is reported, never optimised — 100% is a symptom, not a win."""
    found = metrics.alerts(
        {
            "calls": 50,
            "containment_rate": 1.0,
            "block_rate": 0.0,
            "escalation_reasons": [],
        }
    )
    assert any(a["metric"] == "containment_rate" for a in found)


def test_a_healthy_mix_raises_nothing() -> None:
    found = metrics.alerts(
        {
            "calls": 50,
            "containment_rate": 0.8,
            "block_rate": 0.05,
            "escalation_reasons": [{"rule": "safety.hardship", "count": 2}],
        }
    )
    assert found == []


def test_a_high_refusal_rate_is_critical() -> None:
    """The agent systematically attempting things it may not do is a regression."""
    found = metrics.alerts(
        {"calls": 50, "containment_rate": 0.8, "block_rate": 0.4, "escalation_reasons": []}
    )
    assert any(a["metric"] == "block_rate" and a["level"] == "critical" for a in found)


def test_an_injection_campaign_is_critical() -> None:
    found = metrics.alerts(
        {
            "calls": 50,
            "containment_rate": 0.8,
            "block_rate": 0.1,
            "escalation_reasons": [{"rule": "safety.prompt_injection", "count": 12}],
        }
    )
    assert any(a["metric"] == "safety.prompt_injection" for a in found)


# --- Tracing --------------------------------------------------------------


def test_tracing_is_a_no_op_when_unconfigured() -> None:
    """Importing and calling into monitoring must be safe in every environment."""
    with tracing.span("test", **{tracing.ATTR_TOOL: "get_balance"}) as current:
        assert current is None
    tracing.record_tool_call(
        call_id="c",
        turn=1,
        tool="get_balance",
        decision="deny",
        rule="identity.not_verified",
        auth_level="none",
        signals=[],
    )


def test_span_attributes_are_redacted_on_the_way_out() -> None:
    """A monitoring stack has weaker access control than the system it watches."""
    cleaned = tracing._safe_attributes(
        {"a": "call 0412 345 678", "b": None, "c": 3, "d": "dana@example.com"}
    )
    assert "0412" not in cleaned["a"]
    assert "dana@example.com" not in cleaned["d"]
    assert "b" not in cleaned
    assert cleaned["c"] == 3
