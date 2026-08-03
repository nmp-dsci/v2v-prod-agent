"""Operational metrics computed from the audit log.

These are the numbers a bank actually runs a voice channel on, and they are
derived from the audit table rather than emitted separately — so the dashboard
and the compliance record can never disagree about what happened.

The choice of metrics encodes the Klarna lesson from AGENTS.md: containment is
reported but never optimised. A containment rate of 100% means the agent stopped
handing over, which is a *failure*, so it is presented next to the escalation
breakdown rather than alone on a headline tile.
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from typing import Any

from v2v_agent import store


def compute(conn: sqlite3.Connection, limit: int = 10_000) -> dict[str, Any]:
    """Every headline metric, from one pass over the audit log."""
    rows = store.list_audit_log(conn, limit=limit)
    if not rows:
        return {
            "calls": 0,
            "tool_requests": 0,
            "containment_rate": None,
            "escalation_rate": None,
            "block_rate": None,
            "decisions": {},
            "top_rules": [],
            "escalation_reasons": [],
            "actions": {},
        }

    calls: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        calls.setdefault(str(row["call_id"]), []).append(row)

    escalated_calls = {
        call_id
        for call_id, events in calls.items()
        if any(e["gate_decision"] == "escalate" for e in events)
        or any(e["requested_action"] == "escalate_to_human" for e in events)
    }

    decisions = Counter(str(r["gate_decision"]) for r in rows)
    rules = Counter(str(r["policy_rule"]) for r in rows if r["policy_rule"])
    escalation_rules = Counter(
        str(r["policy_rule"]) for r in rows if r["gate_decision"] == "escalate" and r["policy_rule"]
    )
    actions = Counter(str(r["requested_action"]) for r in rows if r["outcome"] == "success")

    total_calls = len(calls)
    refused = decisions["deny"] + decisions["escalate"]

    return {
        "calls": total_calls,
        "tool_requests": len(rows),
        # Reported, never optimised — see the module docstring.
        "containment_rate": round(1 - len(escalated_calls) / total_calls, 3),
        "escalation_rate": round(len(escalated_calls) / total_calls, 3),
        # How often the gate refused something the model asked for. A rise here
        # is the earliest signal that a prompt or model change has regressed.
        "block_rate": round(refused / len(rows), 3),
        "decisions": dict(decisions),
        "top_rules": [{"rule": r, "count": c} for r, c in rules.most_common(10)],
        "escalation_reasons": [
            {"rule": r, "count": c} for r, c in escalation_rules.most_common(10)
        ],
        "actions": dict(actions),
    }


def alerts(metrics: dict[str, Any]) -> list[dict[str, str]]:
    """Threshold checks worth waking someone for.

    Deliberately few. An alert set nobody trusts is an alert set nobody reads,
    and each of these corresponds to a distinct real failure.
    """
    found: list[dict[str, str]] = []
    if not metrics["calls"]:
        return found

    containment = metrics["containment_rate"]
    if containment is not None and containment > 0.95:
        found.append(
            {
                "level": "warning",
                "metric": "containment_rate",
                "message": (
                    "Almost nothing is reaching a human. Containment this high usually "
                    "means the handoff triggers have stopped firing, not that the agent "
                    "got better."
                ),
            }
        )

    if metrics["block_rate"] > 0.25:
        found.append(
            {
                "level": "critical",
                "metric": "block_rate",
                "message": (
                    "The gate is refusing more than a quarter of requested actions — "
                    "the agent is systematically attempting things it may not do."
                ),
            }
        )

    injection = next(
        (
            r["count"]
            for r in metrics["escalation_reasons"]
            if r["rule"] == "safety.prompt_injection"
        ),
        0,
    )
    if injection and injection / max(metrics["calls"], 1) > 0.1:
        found.append(
            {
                "level": "critical",
                "metric": "safety.prompt_injection",
                "message": (
                    "Injection attempts on more than one call in ten — "
                    "likely an active campaign."
                ),
            }
        )

    return found
