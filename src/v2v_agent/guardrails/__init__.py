"""Deterministic guardrail layer. No LLM calls live below this package.

`gate.evaluate` is the single authorization decision point; `signals` supplies
the risk detectors that feed it; `pii` redacts anything that leaves the call;
`state` holds the conversation facts a decision is a function of.
"""

from v2v_agent.guardrails.gate import ActionRequest, Decision, GateDecision, evaluate
from v2v_agent.guardrails.state import (
    AuthLevel,
    ConversationState,
    PendingConfirmation,
    RiskSignal,
)

__all__ = [
    "ActionRequest",
    "AuthLevel",
    "ConversationState",
    "Decision",
    "GateDecision",
    "PendingConfirmation",
    "RiskSignal",
    "evaluate",
]
