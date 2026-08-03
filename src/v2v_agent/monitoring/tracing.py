"""OpenTelemetry instrumentation, exported to Langfuse.

What gets traced is a policy decision, not a technical one. Every span carries
the guardrail verdict — which rule fired, what the auth level was, whether money
moved — because the question a bank asks of production traces is not "how slow
was it" but "on what authority did that happen". Latency comes along for free.

What must never reach the collector: PII, PINs, or raw customer speech. Spans
carry redacted arguments and rule identifiers, and the transcript stays in the
audit database where access is controlled. A monitoring stack is a copy of your
data in a system with weaker access control than the one it is monitoring.

Everything degrades to a no-op when OpenTelemetry is not installed, so importing
this module is safe in every environment and `monitoring` stays an optional
extra.
"""

from __future__ import annotations

import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import Any

from v2v_agent.guardrails import pii

SERVICE_NAME = "v2v-prod-agent"

# Attribute names, kept in one place so dashboards and this module cannot drift.
ATTR_CALL_ID = "v2v.call_id"
ATTR_TURN = "v2v.turn"
ATTR_TOOL = "v2v.tool"
ATTR_DECISION = "v2v.gate.decision"
ATTR_RULE = "v2v.gate.rule"
ATTR_AUTH_LEVEL = "v2v.auth.level"
ATTR_SIGNALS = "v2v.signals"
ATTR_ESCALATED = "v2v.escalated"
ATTR_INTENT = "v2v.intent"
ATTR_INTENT_CONFIDENCE = "v2v.intent.confidence"
ATTR_STT_CONFIDENCE = "v2v.stt.min_confidence"
ATTR_AMOUNT = "v2v.amount_aud"

_tracer: Any | None = None
_configured = False


def configure(endpoint: str | None = None) -> bool:
    """Set up OTLP export. Returns False when tracing is unavailable or off.

    Langfuse speaks OTLP, so there is no Langfuse-specific code here — pointing
    `OTEL_EXPORTER_OTLP_ENDPOINT` somewhere else is a config change, not a code
    change.
    """
    global _tracer, _configured
    if _configured:
        return _tracer is not None

    _configured = True
    target = endpoint or os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
    if not target:
        return False

    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
    except ImportError:
        return False

    provider = TracerProvider(resource=Resource.create({"service.name": SERVICE_NAME}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=target)))
    trace.set_tracer_provider(provider)
    _tracer = trace.get_tracer(SERVICE_NAME)
    return True


def _safe_attributes(attributes: Mapping[str, Any]) -> dict[str, Any]:
    """Drop Nones and redact any string on its way out of the process."""
    clean: dict[str, Any] = {}
    for key, value in attributes.items():
        if value is None:
            continue
        clean[key] = pii.redact(value) if isinstance(value, str) else value
    return clean


@contextmanager
def span(name: str, **attributes: Any) -> Iterator[Any]:
    """Start a span, or do nothing at all if tracing is not configured."""
    if _tracer is None:
        yield None
        return
    with _tracer.start_as_current_span(name) as current:
        for key, value in _safe_attributes(attributes).items():
            current.set_attribute(key, value)
        yield current


def record_tool_call(
    *,
    call_id: str,
    turn: int,
    tool: str,
    decision: str,
    rule: str,
    auth_level: str,
    signals: list[str],
    amount_aud: float | None = None,
) -> None:
    """Emit the span for one gate decision. The unit of analysis in the dashboards."""
    with span(
        f"tool.{tool}",
        **{
            ATTR_CALL_ID: call_id,
            ATTR_TURN: turn,
            ATTR_TOOL: tool,
            ATTR_DECISION: decision,
            ATTR_RULE: rule,
            ATTR_AUTH_LEVEL: auth_level,
            ATTR_SIGNALS: ",".join(signals),
            ATTR_AMOUNT: amount_aud,
        },
    ):
        pass
