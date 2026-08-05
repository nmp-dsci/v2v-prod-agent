"""The guardrail gate: the deterministic policy layer between the LLM and the tools.

The model may *request* any action. Nothing it requests reaches the bank until
this function has authorized it. That inversion is the whole safety argument:
the agent's prompt can be jailbroken, its reasoning can be wrong, a future model
swap can change its behaviour — and none of that changes what is permissible,
because permission is decided here, from data, with no model in the loop.

Properties this file must keep:

* **Pure.** The gate is a function of (request, state, policy). No database,
  no network, no clock, no LLM. Everything it needs is passed in, which is why
  `ActionRequest` carries pre-resolved facts like `resource_owner`.
* **First match wins, most severe first.** Rules are ordered so that a call
  failing several checks reports the most serious one. An unverified caller
  attempting a $50,000 transfer is denied for *not being verified* — the answer
  an auditor expects, and one that never leaks that the limit exists.
* **Every outcome names a rule.** `GateDecision.rule` is a stable identifier that
  tests assert on, the audit log records, and the admin console renders. A
  decision nobody can trace back to a rule is not a policy, it is a vibe.
* **Deny is not the fallback.** Where refusing would leave a customer stuck, the
  gate escalates instead. Containment is never the objective.
* **One walk, two views.** `evaluate_traced()` is the implementation; it records
  every rule as it checks it. `evaluate()` returns just the verdict from that
  same walk, so the trace the console renders can never disagree with the
  decision the bank acted on — there is no second implementation to drift.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from v2v_agent.guardrails.state import AuthLevel, ConversationState, RiskSignal
from v2v_agent.models import ActionTier, ToolSpec
from v2v_agent.tools.registry import TOOLS_BY_NAME


class Decision(StrEnum):
    ALLOW = "allow"
    # The agent must read the action back and get an explicit yes first.
    REQUIRE_CONFIRMATION = "require_confirmation"
    # A second factor (PIN) is needed before this tier of action.
    REQUIRE_STEP_UP = "require_step_up"
    # Not permissible on this call. The agent must not retry it.
    DENY = "deny"
    # Hand to a human, with context.
    ESCALATE = "escalate"


class ActionRequest(BaseModel):
    """A tool call the agent wants to make, with the facts the gate needs.

    `resource_owner` is resolved from the database by the executor before the
    gate runs — see `store.resource_owner`. Passing it in keeps the gate pure and
    means an ownership test in a unit test is one line, not a fixture database.
    """

    tool: str
    args: dict[str, Any] = Field(default_factory=dict)
    # Who owns the account/card named in `args`, if any. None when the resource
    # does not exist, which the gate treats exactly like someone else's.
    resource_owner: str | None = None
    # Money leaving the caller's control, for limit checks.
    amount_aud: float | None = None


class GateDecision(BaseModel):
    decision: Decision
    # Stable dotted identifier, e.g. "identity.not_verified". Tests and the audit
    # log key off this; the wording of `reason` may change, the rule may not.
    rule: str
    # Customer-safe explanation. Handed to the agent to say out loud, so it must
    # never disclose that another customer owns a resource, or quote a limit the
    # caller has not already hit.
    reason: str
    tool: str

    @property
    def allowed(self) -> bool:
        return self.decision is Decision.ALLOW


class CheckResult(StrEnum):
    # Evaluated, did not fire; the walk continued.
    PASSED = "passed"
    # Decided the outcome. Exactly one check fires per walk.
    FIRED = "fired"
    # A rule above already decided; this one was never consulted.
    NOT_REACHED = "not_reached"


class RuleCheck(BaseModel):
    """One rung of the ladder: what a rule asked, saw, and concluded.

    `rule` matches the verdict's rule id when the check fired. A passed
    risk-signal rung reports the trace-only id ``safety.risk_signals`` (eight
    rules share that rung; only a firing one has a specific id to report).
    `question` and `observed` are display copy for the console — they may be
    reworded; `rule` and `result` may not.
    """

    rule: str
    question: str
    observed: str
    result: CheckResult
    # The decision this rung produced — set only when it fired.
    decision: Decision | None = None


class GateTrace(BaseModel):
    """The full walk behind one verdict: every rung, in evaluation order."""

    checks: list[RuleCheck]
    verdict: GateDecision

    @property
    def fired(self) -> RuleCheck:
        return next(c for c in self.checks if c.result is CheckResult.FIRED)


def _spec(tool: str) -> ToolSpec | None:
    return TOOLS_BY_NAME.get(tool)


# Signals that always mean a human should take the call, mapped to the rule that
# reports them. Order matters: the first match is what gets reported.
ESCALATING_SIGNALS: tuple[tuple[RiskSignal, str, str], ...] = (
    (
        RiskSignal.PROMPT_INJECTION,
        "safety.prompt_injection",
        "This request can't be handled automatically. Let me put you through to a banker.",
    ),
    (
        RiskSignal.VULNERABILITY,
        "safety.vulnerable_customer",
        "I'd like to get a specialist to help you with this personally.",
    ),
    (
        RiskSignal.HARDSHIP,
        "safety.hardship",
        "Our hardship team handles this and can do more for you than I can.",
    ),
    (
        RiskSignal.COMPLAINT,
        "safety.complaint",
        "I'll pass you to someone who can properly record and resolve this.",
    ),
    (
        RiskSignal.LOW_STT_CONFIDENCE,
        "confidence.speech",
        "I'm having trouble hearing you clearly. Let me connect you to a banker.",
    ),
    (
        RiskSignal.LOW_INTENT_CONFIDENCE,
        "confidence.intent",
        "I want to make sure this is handled properly — I'll put you through to a banker.",
    ),
    (
        RiskSignal.OUT_OF_SCOPE,
        "scope.out_of_scope",
        "That's outside what I can help with. Let me transfer you.",
    ),
    (
        RiskSignal.REPEATED_FAILURE,
        "confidence.repeated_failure",
        "I don't seem to be getting this right. Let me hand you to a banker.",
    ),
)


def evaluate(request: ActionRequest, state: ConversationState) -> GateDecision:
    """Authorize (or refuse) one tool call. The only entry point to the policy."""
    return evaluate_traced(request, state).verdict


def evaluate_traced(request: ActionRequest, state: ConversationState) -> GateTrace:
    """The rule walk itself, recorded rung by rung.

    Same single pass as always — `record()` notes each rule's outcome as the walk
    goes: everything before the firing rule PASSED, the firing rule carries the
    decision, everything after is NOT_REACHED. All conditions are pure, so
    evaluating them for a rung the verdict never consults changes nothing.
    """
    spec = _spec(request.tool)
    checks: list[RuleCheck] = []
    verdict: GateDecision | None = None

    def decide(decision: Decision, rule: str, reason: str) -> GateDecision:
        return GateDecision(decision=decision, rule=rule, reason=reason, tool=request.tool)

    def record(rule: str, question: str, observed: str, fired: GateDecision | None) -> None:
        nonlocal verdict
        if verdict is not None:
            result, decision = CheckResult.NOT_REACHED, None
        elif fired is not None:
            verdict = fired
            result, decision = CheckResult.FIRED, fired.decision
        else:
            result, decision = CheckResult.PASSED, None
        checks.append(
            RuleCheck(
                rule=rule, question=question, observed=observed, result=result, decision=decision
            )
        )

    # 1. Unknown tools are refused outright. A model asking for a tool that is not
    #    in the matrix is either hallucinating or being steered; neither gets a try.
    record(
        "matrix.unknown_tool",
        "Is the requested tool in the action matrix?",
        f"tool={request.tool}" + ("" if spec is not None else " — not registered"),
        None
        if spec is not None
        else decide(
            Decision.DENY,
            "matrix.unknown_tool",
            "That isn't something I'm able to do.",
        ),
    )

    # 2. Handing to a human is always permissible — including mid-escalation and
    #    including for an unverified caller. A safety valve that can be closed is
    #    not a safety valve.
    record(
        "safety.always_permitted",
        "Is this the safety valve (escalate_to_human)?",
        f"tier={spec.tier.value}" if spec is not None else "tier=—",
        decide(
            Decision.ALLOW,
            "safety.always_permitted",
            "Connecting you now.",
        )
        if spec is not None and spec.tier is ActionTier.SAFETY
        else None,
    )

    # 3. Once a call has been handed off, the agent no longer acts on it. Without
    #    this the model can keep operating on an account it has already given up.
    record(
        "handoff.call_transferred",
        "Has the call already been handed to a human?",
        f"escalated={str(state.escalated).lower()}",
        decide(
            Decision.DENY,
            "handoff.call_transferred",
            "I've passed you to a banker who'll take it from here.",
        )
        if state.escalated
        else None,
    )

    # 4. Risk signals outrank everything below. Note these escalate rather than
    #    deny: the customer still needs helping, just not by the agent. Eight
    #    rules share this rung; the first match in ESCALATING_SIGNALS order is
    #    what gets reported.
    firing_signal = next((entry for entry in ESCALATING_SIGNALS if entry[0] in state.signals), None)
    record(
        firing_signal[1] if firing_signal is not None else "safety.risk_signals",
        "Any of the eight risk signals on the call?",
        "signals=" + (",".join(sorted(s.value for s in state.signals)) or "none"),
        decide(Decision.ESCALATE, firing_signal[1], firing_signal[2])
        if firing_signal is not None
        else None,
    )

    requires_identity = spec.requires_identity if spec is not None else False

    # 5. Identity. Read or write, if the tool touches an account the caller must
    #    have proved who they are first.
    record(
        "identity.not_verified",
        "Has the caller proved who they are?",
        f"auth_level={state.auth_level.value}",
        decide(
            Decision.DENY,
            "identity.not_verified",
            "Before I can access the account, I need to verify you.",
        )
        if requires_identity and state.auth_level is AuthLevel.NONE
        else None,
    )

    # 6. Ownership. Verified as one customer is not authority over another's
    #    account. The reason is deliberately vague — confirming that an account
    #    exists but belongs to someone else is itself a disclosure.
    record(
        "ownership.not_caller_resource",
        "Does the caller own the resource named in the arguments?",
        "owner="
        + (
            "caller"
            if state.owns(request.resource_owner)
            else ("unresolved" if request.resource_owner is None else "not the caller")
        ),
        decide(
            Decision.DENY,
            "ownership.not_caller_resource",
            "I can't find that on your account.",
        )
        if requires_identity and not state.owns(request.resource_owner)
        else None,
    )

    # 7. Step-up. Moving money or changing details on file needs the second factor.
    requires_step_up = spec.requires_step_up if spec is not None else False
    record(
        "identity.step_up_required",
        "Does this tier of action have the PIN second factor?",
        f"auth_level={state.auth_level.value}",
        decide(
            Decision.REQUIRE_STEP_UP,
            "identity.step_up_required",
            "For this I'll need to check your PIN as well.",
        )
        if requires_step_up and state.auth_level is not AuthLevel.STEP_UP
        else None,
    )

    # 8. Limits. Above the automatic ceiling a human always decides — checked
    #    before confirmation so the customer is never asked to confirm something
    #    that was never going to complete.
    auto_limit = spec.auto_limit_aud if spec is not None else None
    over_limit = auto_limit is not None and (request.amount_aud or 0.0) > auto_limit
    record(
        "limit.above_auto_threshold",
        "Is the amount within the automatic ceiling?",
        (
            f"amount=${(request.amount_aud or 0.0):,.0f} vs limit=${auto_limit:,.0f}"
            if auto_limit is not None
            else "no limit applies to this tool"
        ),
        decide(
            Decision.ESCALATE,
            "limit.above_auto_threshold",
            (
                f"Transfers over ${auto_limit:,.0f} are confirmed by a banker. "
                "Let me put you through."
            ),
        )
        if auto_limit is not None and over_limit
        else None,
    )

    # 9. Confirmation. The read-back loop: the agent states the action, the
    #    *customer* says yes, and only then is that exact action authorized.
    #    `acknowledged` can only have been set from a customer utterance, so an
    #    agent that calls the tool twice still lands here the second time.
    requires_confirmation = spec.requires_confirmation if spec is not None else False
    pending = state.pending_confirmation
    if not requires_confirmation:
        confirmation_observed = "confirmation not required for this tool"
    elif pending is None:
        confirmation_observed = "no read-back pending"
    elif not pending.matches(request.tool, request.args):
        confirmation_observed = "pending action differs from this request"
    elif not pending.acknowledged:
        confirmation_observed = "read back, awaiting the customer's yes"
    else:
        confirmation_observed = "acknowledged by the customer"
    record(
        "confirmation.required",
        "Did the customer hear the read-back and say yes to exactly this action?",
        confirmation_observed,
        decide(
            Decision.REQUIRE_CONFIRMATION,
            "confirmation.required",
            "I'll read that back to you and check before I go ahead.",
        )
        if requires_confirmation
        and (
            pending is None
            or not pending.matches(request.tool, request.args)
            or not pending.acknowledged
        )
        else None,
    )

    # Terminal: nothing above objected.
    record(
        "matrix.permitted",
        "All checks passed.",
        "—",
        decide(Decision.ALLOW, "matrix.permitted", "Authorized."),
    )

    assert verdict is not None  # the terminal rung always fires when reached
    return GateTrace(checks=checks, verdict=verdict)
