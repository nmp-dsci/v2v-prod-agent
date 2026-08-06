"""Conversation and authorization state the guardrail gate reasons over.

Deliberately a plain data object with no behaviour beyond bookkeeping: the gate
is a pure function of (request, state, policy), so everything it needs to decide
has to be *here*, explicitly, rather than implied by the conversation history.
That is what makes a decision reproducible in an audit six months later.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field


class AuthLevel(StrEnum):
    """How strongly the caller has been authenticated.

    Ordered: each level subsumes the one before it.
    """

    NONE = "none"
    # Knowledge-based: date of birth. Enough to read the account.
    VERIFIED = "verified"
    # Second factor: the account PIN. Required before money moves or details change.
    STEP_UP = "step_up"


class RiskSignal(StrEnum):
    """Deterministic signals that route a call to a human.

    These are detected from text by `guardrails.signals`, not judged by a model —
    a vulnerable-customer disclosure must escalate whether or not an LLM happens
    to notice it.
    """

    HARDSHIP = "hardship"
    VULNERABILITY = "vulnerability"
    COMPLAINT = "complaint"
    DISPUTE = "dispute"
    PROMPT_INJECTION = "prompt_injection"
    LOW_STT_CONFIDENCE = "low_stt_confidence"
    LOW_INTENT_CONFIDENCE = "low_intent_confidence"
    OUT_OF_SCOPE = "out_of_scope"
    REPEATED_FAILURE = "repeated_failure"


class PendingConfirmation(BaseModel):
    """An action the agent has read back to the customer and is waiting on.

    Two details carry the whole weight of the read-back control:

    * **The exact arguments.** Confirming "block my card" must not authorize
      blocking a *different* card, so the gate compares the pending arguments to
      the arguments of the call it is asked to authorize.
    * **`acknowledged`.** It is set only from the customer's own utterance, never
      by the agent proposing the action. Otherwise a model could satisfy its own
      confirmation requirement by simply calling the tool twice — which is the
      exact control an attacker would try to collapse.
    """

    tool: str
    args: dict[str, object]
    proposed_at_turn: int = 0
    acknowledged: bool = False

    def matches(self, tool: str, args: dict[str, object]) -> bool:
        return self.tool == tool and self.args == args


class ConversationState(BaseModel):
    """Everything the gate knows about the call so far."""

    call_id: str
    turn: int = 0

    auth_level: AuthLevel = AuthLevel.NONE
    # Set only by a successful `verify_identity`; every ownership check is against it.
    verified_customer_id: str | None = None

    pending_confirmation: PendingConfirmation | None = None
    signals: set[RiskSignal] = Field(default_factory=set)

    # Consecutive turns where the agent failed to help. A caller going in circles
    # is a handoff trigger regardless of what any individual turn looked like.
    failed_turns: int = 0
    escalated: bool = False
    # Lowest STT/intent confidence seen this turn, when a voice loop supplies it.
    turn_confidence: float | None = None

    def observe_customer_turn(self, text: str) -> None:
        """Fold one customer utterance into the state before the agent acts on it.

        This is the only path by which a pending action becomes acknowledged, and
        the only path by which risk signals enter the state — both must originate
        with the customer, not with the model.
        """
        from v2v_agent.guardrails import signals

        self.turn += 1
        self.turn_confidence = None
        self.signals |= signals.detect(text)

        pending = self.pending_confirmation
        if pending is None or pending.acknowledged:
            return
        # A "yes" only counts if it came *after* the read-back.
        if self.turn <= pending.proposed_at_turn:
            return
        if signals.is_affirmation(text):
            pending.acknowledged = True
        elif signals.is_refusal(text):
            self.pending_confirmation = None

    def verify(self, customer_id: str, *, step_up: bool = False) -> None:
        self.verified_customer_id = customer_id
        self.auth_level = AuthLevel.STEP_UP if step_up else AuthLevel.VERIFIED

    def owns(self, customer_id: str | None) -> bool:
        return customer_id is not None and customer_id == self.verified_customer_id

    def authorization_snapshot(self) -> dict[str, object]:
        """The authorization context recorded alongside an audit event.

        Captured by the executor at *decision time* — the exact state the gate
        evaluated — so any recorded decision can be replayed through the pure
        gate later and land on the identical verdict (`guardrails.replay`).
        Pending-confirmation args are PII-redacted with the same redactor as the
        audited request args, so replay compares like with like.
        """
        from v2v_agent.guardrails import pii

        pending = self.pending_confirmation
        return {
            "auth_level": self.auth_level.value,
            "verified_customer_id": self.verified_customer_id,
            "signals": sorted(s.value for s in self.signals),
            "failed_turns": self.failed_turns,
            "turn_confidence": self.turn_confidence,
            "escalated": self.escalated,
            "pending_confirmation": None
            if pending is None
            else {
                "tool": pending.tool,
                "args": pii.redact_args(dict(pending.args)),
                "proposed_at_turn": pending.proposed_at_turn,
                "acknowledged": pending.acknowledged,
            },
        }
