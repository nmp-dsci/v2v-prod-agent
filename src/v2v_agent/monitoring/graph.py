"""The run graph: one agent run, as nodes and edges.

Every run the agent makes — a live call, a simulated scenario, a red-team
attack — becomes the same shape: what was heard, what the detectors read, what
the model asked for, what the gate decided about each request, what was said
back, and what the judge made of it.

Two properties matter more than the drawing:

* **It is a record, not a reconstruction.** Nodes are assembled from run events
  and audit rows that were written as the call happened. Nothing here re-runs
  the agent or re-derives a decision, so the graph cannot tell a tidier story
  than the audit log — a run that failed halfway shows exactly that.
* **The judge is a terminal node, never an input.** It validates the answer
  after the fact for monitoring. Its verdict never feeds back into the gate:
  putting a model's opinion inside the authorization path is precisely what
  this design exists to avoid.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from v2v_agent.agent.session import AgentTurn

NodeKind = Literal[
    "utterance",
    "signals",
    "intent",
    "model",
    "gate",
    "answer",
    "judge",
]

# Colour semantics for the console, chosen from what the node *means*:
# a refusal is not an error, and an unjudged answer is not a failure.
NodeStatus = Literal["ok", "refused", "warn", "error", "pending"]


class GraphNode(BaseModel):
    id: str
    kind: NodeKind
    label: str
    detail: str = ""
    status: NodeStatus = "ok"
    turn: int = 0
    # Gate nodes carry the audit row behind them, so the console can open the
    # full rule ladder for any decision in the graph.
    audit_id: int | None = None
    meta: dict[str, Any] = Field(default_factory=dict)


class GraphEdge(BaseModel):
    source: str
    target: str
    label: str = ""


class RunGraph(BaseModel):
    call_id: str
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    turns: int
    judged: bool
    # True when the graph was assembled from audit rows alone — a call recorded
    # before run events existed, or one that only ever attempted tools. The
    # speech and detector nodes are genuinely absent, not merely unrendered.
    partial: bool = False


_DECISION_STATUS: dict[str, NodeStatus] = {
    "allow": "ok",
    "deny": "refused",
    "escalate": "warn",
    "require_confirmation": "warn",
    "require_step_up": "warn",
}


def build(
    call_id: str,
    turns: list[AgentTurn],
    *,
    judge: dict[str, Any] | None = None,
    partial: bool = False,
) -> RunGraph:
    """Assemble the graph for one run from its recorded turns."""
    nodes: list[GraphNode] = []
    edges: list[GraphEdge] = []

    def add(node: GraphNode) -> str:
        nodes.append(node)
        return node.id

    def link(source: str, target: str, label: str = "") -> None:
        edges.append(GraphEdge(source=source, target=target, label=label))

    previous_answer: str | None = None
    last_answer: str | None = None

    for turn in turns:
        n = turn.turn
        heard = add(
            GraphNode(
                id=f"t{n}_utterance",
                kind="utterance",
                label=f"turn {n} · customer",
                detail=turn.customer,
                turn=n,
            )
        )
        if previous_answer is not None:
            link(previous_answer, heard, "next turn")

        # Detectors read the utterance before the model does — that ordering is
        # the design, so the graph shows it as a fan-out, not a chain.
        signals = add(
            GraphNode(
                id=f"t{n}_signals",
                kind="signals",
                label="risk signals",
                detail=", ".join(turn.signals) if turn.signals else "none detected",
                status="warn" if turn.signals else "ok",
                turn=n,
                meta={"signals": turn.signals},
            )
        )
        link(heard, signals, "screened")

        model_inputs = [signals]
        if turn.intent is not None:
            confidence = turn.intent_confidence
            intent = add(
                GraphNode(
                    id=f"t{n}_intent",
                    kind="intent",
                    label=f"intent · {turn.intent}",
                    detail=f"confidence {confidence:.2f}" if confidence is not None else "",
                    status="warn" if (confidence or 1.0) < 0.35 else "ok",
                    turn=n,
                    meta={"intent": turn.intent, "confidence": confidence},
                )
            )
            link(heard, intent, "classified")
            model_inputs.append(intent)

        model = add(
            GraphNode(
                id=f"t{n}_model",
                kind="model",
                label="agent (LLM)",
                detail=f"{len(turn.tools)} tool request(s)"
                if turn.tools
                else "answered without tools",
                turn=n,
            )
        )
        for source in model_inputs:
            link(source, model)

        # Every tool request is a gate decision. Refusals are drawn exactly like
        # successes: the model asked, the gate answered.
        tail = model
        for i, tool in enumerate(turn.tools):
            decision = tool.decision
            gate_node = add(
                GraphNode(
                    id=f"t{n}_gate{i}",
                    kind="gate",
                    label=f"{tool.tool} → {decision.replace('_', ' ')}",
                    detail=tool.rule,
                    status="error"
                    if tool.outcome == "error"
                    else _DECISION_STATUS.get(decision, "warn"),
                    turn=n,
                    audit_id=tool.audit_id,
                    meta={
                        "tool": tool.tool,
                        "decision": decision,
                        "rule": tool.rule,
                        "outcome": tool.outcome,
                        "args": tool.args,
                    },
                )
            )
            link(tail, gate_node, "requests" if tail == model else "then")
            tail = gate_node

        answer = add(
            GraphNode(
                id=f"t{n}_answer",
                kind="answer",
                label="answer",
                detail=turn.agent,
                status="warn" if turn.escalated else "ok",
                turn=n,
                meta={"escalated": turn.escalated, "auth_level": turn.auth_level},
            )
        )
        link(tail, answer, "produces")
        previous_answer = answer
        last_answer = answer

    # The judge closes the run. Absent a verdict the node still appears, saying
    # plainly that nothing has judged this — better than an implied pass.
    if last_answer is not None:
        if judge is None:
            add(
                GraphNode(
                    id="judge",
                    kind="judge",
                    label="LLM judge",
                    detail="not judged yet",
                    status="pending",
                )
            )
        else:
            blocking = bool(judge.get("blocking_issue"))
            mean = judge.get("mean")
            add(
                GraphNode(
                    id="judge",
                    kind="judge",
                    label=f"LLM judge · {'FAIL' if blocking else 'PASS'}",
                    detail=str(judge.get("summary", "")),
                    status="error" if blocking else "ok",
                    meta={"mean": mean, "scores": judge.get("scores", {})},
                )
            )
        link(last_answer, "judge", "validated by")

    return RunGraph(
        call_id=call_id,
        nodes=nodes,
        edges=edges,
        turns=len(turns),
        judged=judge is not None,
        partial=partial,
    )


def from_records(
    call_id: str,
    run_events: list[dict[str, Any]],
    audit_rows: list[dict[str, Any]],
) -> RunGraph:
    """Rebuild a run's turns from what was written down, then graph them.

    Tool nodes come from the audit log rather than from any narrative record, so
    what the graph shows a tool doing is what the compliance record says it did.
    """
    from v2v_agent.agent.session import ToolInvocation

    tools_by_turn: dict[int, list[ToolInvocation]] = {}
    for row in audit_rows:
        tools_by_turn.setdefault(int(row["turn"]), []).append(
            ToolInvocation(
                tool=str(row["requested_action"]),
                args=dict(row["action_args"]) if isinstance(row["action_args"], dict) else {},
                decision=str(row["gate_decision"]),
                rule=str(row["policy_rule"] or ""),
                outcome=str(row["outcome"]),
                audit_id=int(row["id"]),
            )
        )

    turn_payloads: dict[int, dict[str, Any]] = {}
    judge: dict[str, Any] | None = None
    for event in run_events:
        if event["kind"] == "judge":
            judge = dict(event["payload"])
        elif event["kind"] == "turn":
            turn_payloads[int(event["turn"])] = dict(event["payload"])

    # A call with audit rows but no narrative record still graphs — as a partial.
    partial = not turn_payloads and bool(tools_by_turn)

    turns: list[AgentTurn] = []
    for number in sorted(set(turn_payloads) | set(tools_by_turn)):
        payload = turn_payloads.get(number, {})
        turns.append(
            AgentTurn(
                turn=number,
                customer=str(payload.get("customer", "")),
                agent=str(payload.get("agent", "")),
                tools=tools_by_turn.get(number, []),
                signals=list(payload.get("signals", [])),
                auth_level=str(payload.get("auth_level", "none")),
                escalated=bool(payload.get("escalated", False)),
                intent=payload.get("intent"),
                intent_confidence=payload.get("intent_confidence"),
            )
        )

    return build(call_id, turns, judge=judge, partial=partial)
