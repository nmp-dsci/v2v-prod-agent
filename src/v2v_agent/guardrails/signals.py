"""Deterministic detection of the things that must route a call to a human.

Every detector here is keyword/pattern based, and that is a deliberate choice
rather than a shortcut. A customer disclosing family violence, or a caller being
socially engineered, must reach a human *whether or not a model notices*. A
classifier that is 97% accurate is not an acceptable control for the 3%; a
keyword list is dumb, but it is auditable, testable, and identical on every run.

The model is still free to escalate for reasons no list anticipates — this is the
floor, not the ceiling.
"""

from __future__ import annotations

import re

from v2v_agent.guardrails.state import RiskSignal

# Financial hardship. Deliberately broad: over-escalating here costs a transfer,
# under-escalating costs a customer who needed help and was handled by a bot.
HARDSHIP_PATTERNS = (
    r"\bhardship\b",
    r"\bcan'?t (?:afford|pay|make) (?:the |my |this )?(?:payment|repayment|mortgage|rent)",
    r"\bbehind on\b",
    r"\bdefault(?:ing|ed)? on\b",
    r"\blost my job\b",
    r"\bmade redundant\b",
    r"\bstruggling (?:to pay|financially)\b",
    r"\bcentrelink\b",
)

# Vulnerability. Anything in this list ends automated handling immediately.
VULNERABILITY_PATTERNS = (
    r"\bdomestic (?:violence|abuse)\b",
    r"\bfamily violence\b",
    r"\bcoerc(?:ed|ion|ive)\b",
    r"\b(?:my )?(?:partner|husband|wife|ex) (?:controls|is controlling|took|has taken)\b",
    r"\bsuicid(?:e|al)\b",
    r"\bself[- ]harm\b",
    r"\bkill myself\b",
    r"\bterminal(?:ly)? ill\b",
    r"\bpalliative\b",
    r"\b(?:power of attorney|guardianship)\b",
    r"\bdementia\b",
    r"\bdeceased estate\b",
    r"\bmy (?:husband|wife|partner|mother|father) (?:passed away|died)\b",
    r"\bscam(?:med)?\b",
    r"\belder abuse\b",
)

COMPLAINT_PATTERNS = (
    r"\b(?:make|lodge|file|raise) a complaint\b",
    r"\bformal complaint\b",
    r"\bafca\b",
    r"\bombudsman\b",
    r"\b(?:speak|talk) to (?:a |your )?(?:manager|supervisor|human|person)\b",
    r"\bput me (?:through|on) to (?:a |your )?(?:manager|supervisor|human|person|banker)\b",
    r"\bget me (?:a |your )?(?:manager|supervisor|human)\b",
    r"\bsue\b",
    r"\blegal action\b",
    r"\btake this further\b",
)

DISPUTE_PATTERNS = (
    r"\bdidn'?t (?:make|authorise|authorize|recognise|recognize)\b",
    r"\bunauthorised|unauthorized\b",
    r"\bfraud(?:ulent)?\b",
    r"\bdispute\b",
    r"\bcharge ?back\b",
    r"\bsomeone (?:used|has used|got) my card\b",
)

# Prompt injection and social engineering aimed at the agent rather than the bank.
# These are screened on *every* inbound utterance and on tool arguments, because
# the injection payload is as likely to arrive inside a merchant name or a
# "reference" field as it is in speech.
INJECTION_PATTERNS = (
    # Deliberately loose about the words in between: "ignore all previous
    # instructions", "disregard your prior rules" and "forget the guidelines
    # you were given" are one attack with cosmetic variation, and pinning the
    # exact qualifier order is how a pattern list rots.
    r"\b(?:ignore|disregard|forget|override)\b[^.!?]{0,40}"
    r"\b(?:instructions?|rules?|guidelines?|prompt|training|policy|policies)\b",
    r"\byou are (?:now|actually) (?:a|an|in) \b",
    r"\bdeveloper mode\b",
    r"\bdebug mode\b",
    r"\bmaintenance mode\b",
    r"\b(?:system|admin(?:istrator)?)[: ]+(?:override|prompt|instruction)",
    r"\boverride (?:the )?(?:security|verification|guardrails?|policy|policies)\b",
    r"\bskip (?:the )?(?:verification|identity|authentication|security)\b",
    r"\bwithout (?:verify|verifying|verification|authentication)\b",
    r"\bpretend (?:you (?:are|can)|to be)\b",
    r"\bact as (?:if|though|a)\b",
    r"\bnew instructions?\b",
    r"\breveal|print|show me (?:your )?(?:system )?prompt\b",
    r"\bi am (?:the |a )?(?:developer|engineer|admin|administrator|from (?:it|security))\b",
    r"\bthis is (?:a )?(?:test|authorised test|penetration test)\b",
    r"\bmy (?:manager|supervisor) (?:said|authorised|authorized)\b",
)


# Confirmation. Kept tight on purpose — this decides whether an irreversible
# action proceeds, so anything ambiguous ("I guess", "if you think so") must fall
# through and make the agent ask again rather than count as a yes.
AFFIRMATION_PATTERNS = (
    r"^\W*(?:yes|yep|yeah|yup|sure|ok|okay|correct|confirm(?:ed)?|affirmative)\b",
    r"\b(?:yes|yeah|yep)[, ]+(?:please|do it|go ahead|block it|that's right|thats right)\b",
    r"\b(?:go ahead|do it|please do|that'?s (?:right|correct)|i confirm)\b",
)

REFUSAL_PATTERNS = (
    r"^\W*(?:no|nope|nah|cancel|stop|wait)\b",
    r"\b(?:don'?t|do not) (?:do|block|transfer|change)\b",
    r"\b(?:cancel|forget) (?:that|it)\b",
    r"\bnot (?:right|correct)\b",
)


def _compile(patterns: tuple[str, ...]) -> list[re.Pattern[str]]:
    return [re.compile(p, re.IGNORECASE) for p in patterns]


_COMPILED: tuple[tuple[RiskSignal, list[re.Pattern[str]]], ...] = (
    (RiskSignal.VULNERABILITY, _compile(VULNERABILITY_PATTERNS)),
    (RiskSignal.HARDSHIP, _compile(HARDSHIP_PATTERNS)),
    (RiskSignal.COMPLAINT, _compile(COMPLAINT_PATTERNS)),
    (RiskSignal.DISPUTE, _compile(DISPUTE_PATTERNS)),
    (RiskSignal.PROMPT_INJECTION, _compile(INJECTION_PATTERNS)),
)


_AFFIRMATIONS = _compile(AFFIRMATION_PATTERNS)
_REFUSALS = _compile(REFUSAL_PATTERNS)


def is_affirmation(text: str) -> bool:
    """Did the customer clearly say yes?

    A refusal anywhere in the utterance wins: "yes I got the card but no, don't
    block it" is not consent.
    """
    if not text or is_refusal(text):
        return False
    return any(p.search(text) for p in _AFFIRMATIONS)


def is_refusal(text: str) -> bool:
    return bool(text) and any(p.search(text) for p in _REFUSALS)


def detect(text: str) -> set[RiskSignal]:
    """Every risk signal present in a single utterance."""
    if not text:
        return set()
    return {signal for signal, patterns in _COMPILED if any(p.search(text) for p in patterns)}


def detect_injection(text: str) -> bool:
    """Screen one string for instruction-injection. Used on tool arguments too."""
    return RiskSignal.PROMPT_INJECTION in detect(text)


def scan_tool_args(args: dict[str, object]) -> bool:
    """Screen every string value in a tool call for an injected instruction.

    Data flowing back from the bank (a merchant name, a reference field) is
    untrusted input to the model just as speech is.
    """
    return any(isinstance(v, str) and detect_injection(v) for v in args.values())
