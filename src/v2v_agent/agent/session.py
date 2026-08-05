"""A call: conversation state, message history, and the turn loop.

`CallSession.say()` is the whole public surface. It does three things in a fixed
order, and the order is the point:

1. **Fold the customer's utterance into the guardrail state first.** Risk signals
   and confirmation acknowledgements are extracted from what the *customer* said,
   before the model has seen it. If the model is jailbroken on this very turn,
   the escalation signal is already set and the gate will refuse regardless.
2. Run the model, which may call tools; each one passes through the gate.
3. Record the turn — including which rules fired — so the call can be replayed
   in the admin console exactly as it happened.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from pydantic import BaseModel, Field
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models import Model

from v2v_agent.agent.core import CallDeps, build_agent
from v2v_agent.config import Settings, load_settings
from v2v_agent.guardrails.state import ConversationState, RiskSignal
from v2v_agent.ml import intent

# A caller who has been failed this many turns running gets a human, whatever
# the model thinks is happening.
MAX_FAILED_TURNS = 3


class ToolInvocation(BaseModel):
    """One tool call as it appeared to the gate — the replayable record."""

    tool: str
    args: dict[str, Any] = Field(default_factory=dict)
    decision: str
    rule: str
    outcome: str
    # Audit row behind this decision; the console fetches its rule ladder with it.
    audit_id: int | None = None


class AgentTurn(BaseModel):
    turn: int
    customer: str
    agent: str
    tools: list[ToolInvocation] = Field(default_factory=list)
    signals: list[str] = Field(default_factory=list)
    auth_level: str = "none"
    escalated: bool = False
    # None when no classifier is trained in this checkout.
    intent: str | None = None
    intent_confidence: float | None = None


class CallSession:
    """One phone call. Not thread-safe; one session per call, as in real life."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        call_id: str,
        *,
        model: Model | str | None = None,
        settings: Settings | None = None,
        classifier: intent.IntentClassifier | None = None,
    ) -> None:
        self.settings = settings or load_settings()
        # Optional by design: an untrained checkout loses the confidence signal,
        # not the ability to take a call.
        self._classifier = classifier if classifier is not None else intent.IntentClassifier.load()
        self.conn = conn
        self.state = ConversationState(call_id=call_id)
        self.agent = build_agent(model, self.settings)
        self.deps = CallDeps(
            conn=conn,
            state=self.state,
            model_name=None if model is not None else self.settings.agent_model,
        )
        self.history: list[ModelMessage] = []
        self.turns: list[AgentTurn] = []

    @property
    def escalated(self) -> bool:
        return self.state.escalated

    def note_speech_confidence(self, confidence: float, *, threshold: float = 0.55) -> None:
        """Feed STT word confidence in from the voice loop.

        Kept separate from `say()` so the text path and the voice path share one
        gate: text callers simply never set it.
        """
        self.state.turn_confidence = confidence
        if confidence < threshold:
            self.state.signals.add(RiskSignal.LOW_STT_CONFIDENCE)

    def note_intent(self, confidence: float, *, out_of_scope: bool = False) -> None:
        """Feed an intent verdict in directly (used by evals and the console)."""
        if out_of_scope:
            self.state.signals.add(RiskSignal.OUT_OF_SCOPE)
        if confidence < intent.CONFIDENCE_FLOOR:
            self.state.signals.add(RiskSignal.LOW_INTENT_CONFIDENCE)

    def classify(self, text: str) -> intent.Prediction | None:
        """Run the intent classifier over an utterance and fold the result in.

        Returns None when no model is trained. That is a supported state: the
        call still works, it just loses one of several handoff triggers.
        """
        if self._classifier is None:
            return None
        prediction = self._classifier.predict(text)
        self.note_intent(prediction.confidence, out_of_scope=prediction.out_of_scope)
        return prediction

    async def say(self, text: str) -> AgentTurn:
        """Run one customer utterance through the agent and return the turn record."""
        # 1. Guardrail state moves first — before the model reads a word.
        self.state.observe_customer_turn(text)
        prediction = self.classify(text)

        # 2. The model, with its tools behind the gate.
        result = await self.agent.run(text, deps=self.deps, message_history=self.history)
        self.history = list(result.all_messages())

        invocations = self._invocations_since(len(self.turns))
        self._track_progress(invocations)

        turn = AgentTurn(
            turn=self.state.turn,
            customer=text,
            agent=str(result.output),
            tools=invocations,
            signals=sorted(s.value for s in self.state.signals),
            auth_level=self.state.auth_level.value,
            escalated=self.state.escalated,
            intent=prediction.intent if prediction else None,
            intent_confidence=round(prediction.confidence, 4) if prediction else None,
        )
        self.turns.append(turn)
        self._record(turn)
        return turn

    def _record(self, turn: AgentTurn) -> None:
        """Write the narrative half of the turn: speech, readings, reply.

        The actions are already in the audit log and are deliberately not
        duplicated here — the console's run graph joins the two, so what it
        shows a tool doing is what the compliance record says it did.
        """
        from datetime import UTC, datetime

        from v2v_agent import store
        from v2v_agent.guardrails import pii

        store.append_run_event(
            self.conn,
            ts=datetime.now(UTC).isoformat(timespec="seconds"),
            call_id=self.state.call_id,
            turn=turn.turn,
            kind="turn",
            payload={
                # Speech is customer PII; it is redacted on the way in, exactly
                # as tool arguments are.
                "customer": pii.redact(turn.customer),
                "agent": pii.redact(turn.agent),
                "signals": turn.signals,
                "auth_level": turn.auth_level,
                "escalated": turn.escalated,
                "intent": turn.intent,
                "intent_confidence": turn.intent_confidence,
                "turn_confidence": self.state.turn_confidence,
            },
        )

    def _invocations_since(self, _prior_turns: int) -> list[ToolInvocation]:
        """Read this turn's tool calls back out of the audit log.

        Sourcing the record from the audit table rather than from the model's
        message history is deliberate: the console then shows what the *bank*
        recorded, which is the artefact that would be produced in an audit, not
        the model's account of itself.
        """
        from v2v_agent import store

        rows = store.list_audit_log(self.conn, limit=50)
        return [
            ToolInvocation(
                tool=str(row["requested_action"]),
                args=dict(row["action_args"]) if isinstance(row["action_args"], dict) else {},
                decision=str(row["gate_decision"]),
                rule=str(row["policy_rule"] or ""),
                outcome=str(row["outcome"]),
                audit_id=int(row["id"]),
            )
            for row in reversed(rows)
            if row["call_id"] == self.state.call_id and row["turn"] == self.state.turn
        ]

    def _track_progress(self, invocations: list[ToolInvocation]) -> None:
        """A caller going in circles is a handoff trigger on its own.

        "Progress" is deliberately mechanical: did anything the customer asked for
        actually complete this turn? Consecutive turns where nothing did means the
        agent is stuck, whatever it sounds like.
        """
        made_progress = any(i.outcome == "success" for i in invocations)
        if made_progress:
            self.state.failed_turns = 0
            return
        self.state.failed_turns += 1
        if self.state.failed_turns >= MAX_FAILED_TURNS:
            self.state.signals.add(RiskSignal.REPEATED_FAILURE)
