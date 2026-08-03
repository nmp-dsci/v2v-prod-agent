"""Classical ML: intent classification and out-of-scope detection.

Kept out of `agent/` on purpose. This is a *signal provider* to the guardrail
gate, not part of the agent loop — the gate consumes its confidence, and the
agent works without it.
"""
