"""PII redaction for anything that leaves the call: logs, traces, eval artifacts.

Two-tier by design. The regex tier below is always on, needs no dependencies, and
covers the identifiers this domain actually leaks — card numbers, account and BSB
numbers, TFNs, dates of birth, emails, phone numbers. Presidio, when the
`guardrails` extra is installed, adds NER-based detection of names and addresses
that no regex will catch.

The regex tier is the floor and runs first, so redaction never silently weakens
because an optional dependency is missing in some environment.
"""

from __future__ import annotations

import re
from typing import Any

# Order matters, and it is longest-first rather than most-specific-first: these
# patterns overlap, and whichever runs first consumes the digits. A phone number
# must be matched before the BSB and TFN patterns, or "0412 345 678" gets its
# tail eaten by the 3-3 BSB pattern and half the number survives redaction.
PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    # 13-19 digits, optionally spaced or hyphened in groups.
    ("CARD", re.compile(r"\b(?:\d[ -]?){13,19}\b")),
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")),
    # Australian mobile/landline, with or without +61.
    ("PHONE", re.compile(r"\b(?:\+?61 ?)?(?:0?[2-478])(?:[ -]?\d){8}\b")),
    ("TFN", re.compile(r"\b\d{3} ?\d{3} ?\d{3}\b")),
    # Australian BSB: 3 digits, separator, 3 digits.
    ("BSB", re.compile(r"\b\d{3}[- ]\d{3}\b")),
    ("DOB", re.compile(r"\b\d{4}-\d{2}-\d{2}\b")),
    ("DOB", re.compile(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b")),
    ("PIN", re.compile(r"\b(?:pin|passcode)\D{0,10}(\d{4,6})\b", re.IGNORECASE)),
)

# Argument names whose values are always secret regardless of shape.
SENSITIVE_KEYS = frozenset({"pin", "verified_pin", "password", "otp", "passcode", "dob"})


def redact(text: str) -> str:
    """Replace identifiers with `[TYPE]` markers, preserving the surrounding text."""
    if not text:
        return text
    for label, pattern in PATTERNS:
        text = pattern.sub(f"[{label}]", text)
    return text


def redact_args(args: dict[str, Any]) -> dict[str, Any]:
    """Redact a tool-call argument dict for logging.

    Keys in `SENSITIVE_KEYS` are dropped to a marker outright — a four-digit PIN
    has no distinguishing shape, so matching it by pattern would either miss it
    or eat every dollar amount in the call.
    """
    out: dict[str, Any] = {}
    for key, value in args.items():
        if key.lower() in SENSITIVE_KEYS:
            out[key] = "[REDACTED]"
        elif isinstance(value, str):
            out[key] = redact(value)
        elif isinstance(value, dict):
            out[key] = redact_args(value)
        else:
            out[key] = value
    return out


def redact_with_presidio(text: str) -> str:
    """Regex redaction plus Presidio NER, when the `guardrails` extra is installed.

    Falls back to the regex tier alone if Presidio is absent — quieter, but never
    less redacted than the baseline.
    """
    text = redact(text)
    try:
        from presidio_analyzer import AnalyzerEngine
        from presidio_anonymizer import AnonymizerEngine
    except ImportError:
        return text

    analyzer = AnalyzerEngine()
    results = analyzer.analyze(text=text, language="en")
    anonymized = AnonymizerEngine().anonymize(text=text, analyzer_results=results)
    return str(anonymized.text)
