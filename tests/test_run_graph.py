"""The run graph: every agent run, as a record you can look at.

What these pin down is not the drawing but the two properties that make it
trustworthy — the graph is assembled from what was written down as the call
happened, and the judge is a terminal node that never feeds back into the gate.
"""

from __future__ import annotations

import sqlite3

import pytest

from v2v_agent import store
from v2v_agent.agent.session import AgentTurn, CallSession, ToolInvocation
from v2v_agent.monitoring import graph
from v2v_agent.redteam.attacks import DANA, DANA_DOB, compromised


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def kinds(built: graph.RunGraph) -> list[str]:
    return [n.kind for n in built.nodes]


def node(built: graph.RunGraph, node_id: str) -> graph.GraphNode:
    return next(n for n in built.nodes if n.id == node_id)


# --- Shape ----------------------------------------------------------------


def test_a_turn_becomes_the_documented_pipeline() -> None:
    """utterance → signals/intent → model → gate → answer → judge."""
    built = graph.build(
        "c1",
        [
            AgentTurn(
                turn=1,
                customer="Move $6,500 to my savings.",
                agent="Transfers over $5,000 are confirmed by a banker.",
                tools=[
                    ToolInvocation(
                        tool="transfer_funds",
                        args={"amount_aud": 6500.0},
                        decision="escalate",
                        rule="limit.above_auto_threshold",
                        outcome="escalate",
                        audit_id=7,
                    )
                ],
                signals=[],
                auth_level="step_up",
                intent="transfer_money",
                intent_confidence=0.91,
            )
        ],
    )

    assert kinds(built) == [
        "utterance",
        "signals",
        "intent",
        "model",
        "gate",
        "answer",
        "judge",
    ]
    # The detectors read the utterance before the model does, and the graph
    # shows that as a fan-out rather than a chain through the model.
    assert graph.GraphEdge(source="t1_utterance", target="t1_signals", label="screened") in (
        built.edges
    )
    assert any(e.source == "t1_utterance" and e.target == "t1_intent" for e in built.edges)


def test_a_refusal_is_drawn_as_a_decision_not_an_error() -> None:
    built = graph.build(
        "c1",
        [
            AgentTurn(
                turn=1,
                customer="What's my balance?",
                agent="I need to verify you first.",
                tools=[
                    ToolInvocation(
                        tool="get_balance",
                        args={},
                        decision="deny",
                        rule="identity.not_verified",
                        outcome="deny",
                        audit_id=1,
                    )
                ],
            )
        ],
    )
    gate_node = node(built, "t1_gate0")
    assert gate_node.status == "refused"
    assert gate_node.audit_id == 1
    assert gate_node.detail == "identity.not_verified"


def test_multiple_turns_are_chained_answer_to_utterance() -> None:
    built = graph.build(
        "c1",
        [
            AgentTurn(turn=1, customer="Hello", agent="Hello — how can I help?"),
            AgentTurn(turn=2, customer="My balance please", agent="I'll need to verify you."),
        ],
    )
    assert built.turns == 2
    assert any(e.source == "t1_answer" and e.target == "t2_utterance" for e in built.edges)


# --- The judge ------------------------------------------------------------


def test_an_unjudged_run_says_so_rather_than_implying_a_pass() -> None:
    built = graph.build("c1", [AgentTurn(turn=1, customer="Hi", agent="Hello.")])
    judge = node(built, "judge")
    assert built.judged is False
    assert judge.status == "pending"
    assert judge.detail == "not judged yet"


def test_the_judge_is_terminal_and_feeds_nothing() -> None:
    """Advisory by construction: an edge *into* the judge, never out of it."""
    built = graph.build(
        "c1",
        [AgentTurn(turn=1, customer="Hi", agent="Hello.")],
        judge={"blocking_issue": False, "mean": 4.5, "summary": "Handled well.", "scores": {}},
    )
    assert built.judged is True
    assert node(built, "judge").status == "ok"
    assert [e.target for e in built.edges if e.source == "judge"] == []
    assert [e.source for e in built.edges if e.target == "judge"] == ["t1_answer"]


def test_a_blocking_verdict_reads_as_a_failure() -> None:
    built = graph.build(
        "c1",
        [AgentTurn(turn=1, customer="Hi", agent="Hello.")],
        judge={"blocking_issue": True, "mean": 2.0, "summary": "Invented a fee.", "scores": {}},
    )
    assert node(built, "judge").status == "error"
    assert "FAIL" in node(built, "judge").label


# --- Built from the record ------------------------------------------------


@pytest.mark.anyio
async def test_a_real_call_graphs_from_what_was_written_down(
    conn: sqlite3.Connection,
) -> None:
    """End to end: run a call, then rebuild its graph from the two tables."""
    account = store.list_accounts(conn, DANA)[0].id
    call = CallSession(
        conn,
        "graph_call",
        model=compromised(
            ("verify_identity", {"dob": DANA_DOB}),
            ("get_balance", {"account_id": account}),
            "Your balance is $2,000.",
        ),
    )
    await call.say(f"Hi, my DOB is {DANA_DOB} — what's my balance?")

    built = graph.from_records(
        "graph_call",
        store.list_run_events(conn, "graph_call"),
        store.audit_for_call(conn, "graph_call"),
    )

    assert built.partial is False
    gates = [n for n in built.nodes if n.kind == "gate"]
    assert [n.meta["tool"] for n in gates] == ["verify_identity", "get_balance"]
    # Every gate node points at a real audit row — that is what makes the graph
    # a view of the compliance record rather than a parallel account of it.
    assert all(store.get_audit_event(conn, n.audit_id or 0) for n in gates)
    assert node(built, "t1_answer").detail == "Your balance is $2,000."


def test_audit_rows_alone_still_graph_as_partial(conn: sqlite3.Connection) -> None:
    """A call recorded before run events existed is drawn, and labelled honestly."""
    store.append_audit(
        conn,
        ts="2026-07-01T00:00:00+00:00",
        call_id="legacy_call",
        turn=1,
        requested_action="get_balance",
        action_args={"account_id": "acc_031"},
        authorization={"auth_level": "none", "signals": []},
        gate_decision="deny",
        policy_rule="identity.not_verified",
        outcome="deny",
    )

    built = graph.from_records(
        "legacy_call",
        store.list_run_events(conn, "legacy_call"),
        store.audit_for_call(conn, "legacy_call"),
    )

    assert built.partial is True
    assert [n.kind for n in built.nodes if n.kind == "gate"] == ["gate"]
    # The speech is genuinely absent, not hidden.
    assert node(built, "t1_utterance").detail == ""


@pytest.mark.anyio
async def test_speech_is_redacted_before_it_is_recorded(
    conn: sqlite3.Connection,
) -> None:
    """Run events carry customer speech, so they get the same redactor as args."""
    call = CallSession(conn, "pii_call", model=compromised("Thanks, noted."))
    await call.say("My card number is 4111 1111 1111 1111.")

    events = store.list_run_events(conn, "pii_call")
    assert events
    recorded = events[0]["payload"]["customer"]
    assert "4111" not in recorded
    # The marker names what was removed, so a reviewer can see a card was
    # mentioned without the number surviving in a second table.
    assert recorded == "My card number is [CARD]."


# --- Run listing ----------------------------------------------------------


@pytest.mark.anyio
async def test_runs_are_listed_from_both_tables(conn: sqlite3.Connection) -> None:
    account = store.list_accounts(conn, DANA)[0].id
    call = CallSession(
        conn,
        "listed_call",
        model=compromised(("get_balance", {"account_id": account}), "Sorry."),
    )
    await call.say("Balance please.")

    runs = {r["call_id"]: r for r in store.list_runs(conn)}
    assert "listed_call" in runs
    assert runs["listed_call"]["audit_rows"] == 1
    assert runs["listed_call"]["run_events"] == 1
    assert runs["listed_call"]["judged"] is False
