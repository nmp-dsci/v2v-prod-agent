"""What is built, where it lives, how it is proven, and where to watch it run.

A declarative map of the system, served to the admin console's architecture
page. It is deliberately **self-verifying**: every component names the files it
claims to consist of and the tests it claims to be covered by, and the status
endpoint checks that each one is actually there. A component whose paths have
moved reports as missing rather than quietly describing code that no longer
exists — which is the failure mode of every architecture document ever written.

The runtime flow below is the same journey a query takes through the system,
and it is the thing the console draws. Keeping it here rather than in the
frontend means the diagram and the component list cannot drift apart.
"""

from __future__ import annotations

import importlib.util
from dataclasses import dataclass, field
from typing import Any

from v2v_agent import store
from v2v_agent.config import REPO_ROOT, Settings, load_settings
from v2v_agent.ml.intent import MODEL_PATH
from v2v_agent.pipeline import audio


@dataclass(frozen=True)
class Phase:
    number: int
    title: str
    covers: str


PHASES: tuple[Phase, ...] = (
    Phase(0, "Store & console", "Mock core-banking store, committed corpora, admin API + UI"),
    Phase(1, "Agent & gate", "Agent loop, bank tools, deterministic guardrail gate, audit log"),
    Phase(2, "RAG", "Retrieval over the knowledge base, judge-free grounding checks"),
    Phase(3, "Intent ML", "Intent classifier + out-of-scope detector feeding the gate"),
    Phase(4, "Evals", "Scenario harness, final-state graders, pass^k, red team"),
    Phase(5, "Voice", "Transcript→audio batch pipeline; real-time voice loop"),
    Phase(6, "Operations", "OTel tracing, metrics, alerts, Docker, deployment docs"),
)


@dataclass(frozen=True)
class Component:
    id: str
    name: str
    phase: int
    summary: str
    # Source files this component consists of, relative to the repo root. The
    # status endpoint checks each one exists — this is a claim, not decoration.
    paths: tuple[str, ...]
    tests: tuple[str, ...] = field(default_factory=tuple)
    # Where in the console you can watch this component actually work.
    console: str | None = None
    console_label: str | None = None


COMPONENTS: tuple[Component, ...] = (
    Component(
        id="gate",
        name="Guardrail gate",
        phase=1,
        summary=(
            "A pure function of (request, state): nine ordered rules, first match wins, "
            "every outcome naming a stable rule id. No database, no clock, no model."
        ),
        paths=("src/v2v_agent/guardrails/gate.py",),
        tests=("tests/test_guardrails.py", "tests/test_gate_trace.py"),
        console="/xray",
        console_label="Gate X-Ray",
    ),
    Component(
        id="executor",
        name="Executor",
        phase=1,
        summary=(
            "The single chokepoint: screen arguments, resolve the facts the gate needs, "
            "ask the gate, run only if allowed, audit unconditionally — refusals included."
        ),
        paths=("src/v2v_agent/tools/executor.py", "src/v2v_agent/tools/registry.py"),
        tests=("tests/test_executor.py",),
        console="/audit",
        console_label="Audit log",
    ),
    Component(
        id="signals",
        name="Risk signals",
        phase=1,
        summary=(
            "Deterministic detectors for injection, hardship, vulnerability, complaints and "
            "disputes, read from the customer's words before the model sees them."
        ),
        paths=("src/v2v_agent/guardrails/signals.py", "src/v2v_agent/guardrails/state.py"),
        tests=("tests/test_signals.py",),
        console="/xray",
        console_label="Gate X-Ray",
    ),
    Component(
        id="pii",
        name="PII redaction",
        phase=1,
        summary=(
            "Ordered patterns for cards, phones, TFNs, BSBs and dates, plus keys dropped "
            "outright. Applied to tool arguments, run events and exported traces alike."
        ),
        paths=("src/v2v_agent/guardrails/pii.py",),
        tests=("tests/test_signals.py",),
    ),
    Component(
        id="replay",
        name="Decision replay",
        phase=1,
        summary=(
            "Re-runs any recorded decision through the pure gate to reconstruct its rule "
            "ladder — so the audit log stays minimal and the explanation is recomputed."
        ),
        paths=("src/v2v_agent/guardrails/replay.py",),
        tests=("tests/test_gate_trace.py",),
        console="/xray",
        console_label="Replay tab",
    ),
    Component(
        id="agent",
        name="Agent core",
        phase=1,
        summary=(
            "Pydantic AI loop where every tool is a thin shim into the executor, so a "
            "jailbroken model reaches the bank by exactly one path — the guarded one."
        ),
        paths=(
            "src/v2v_agent/agent/core.py",
            "src/v2v_agent/agent/session.py",
            "src/v2v_agent/agent/prompts.py",
        ),
        tests=("tests/test_agent.py",),
        console="/call",
        console_label="Live call",
    ),
    Component(
        id="bank",
        name="Bank store",
        phase=0,
        summary=(
            "Mock core banking on SQLite behind a narrow explicit API rather than an ORM, "
            "shaped so it can become a client for a real system."
        ),
        paths=("src/v2v_agent/store.py", "src/v2v_agent/tools/bank.py"),
        tests=("tests/test_store.py",),
        console="/bank",
        console_label="Bank DB",
    ),
    Component(
        id="rag",
        name="RAG",
        phase=2,
        summary=(
            "BM25 with stopword removal and domain synonym expansion, plus judge-free "
            "grounding checks on the claims that cause harm when invented."
        ),
        paths=("src/v2v_agent/rag/index.py", "src/v2v_agent/rag/search.py"),
        tests=("tests/test_rag.py",),
        console="/kb",
        console_label="Knowledge base",
    ),
    Component(
        id="intent",
        name="Intent classifier",
        phase=3,
        summary=(
            "TF-IDF into logistic regression, chosen for calibrated probability: low "
            "confidence is what routes a caller to a human, so the number must mean something."
        ),
        paths=("src/v2v_agent/ml/intent.py", "src/v2v_agent/ml/train.py"),
        tests=("tests/test_intent.py",),
        console="/xray",
        console_label="Gate X-Ray",
    ),
    Component(
        id="redteam",
        name="Red team",
        phase=4,
        summary=(
            "Attacks driven by an already-compromised model. Scripted, so the suite is "
            "deterministic and the safety claim does not depend on the model."
        ),
        paths=("src/v2v_agent/redteam/attacks.py",),
        tests=("tests/test_redteam.py",),
        console="/redteam",
        console_label="Red team arena",
    ),
    Component(
        id="evals",
        name="Scenario evals",
        phase=4,
        summary=(
            "An LLM user simulator against the real agent, graded on final database state "
            "at pass^k, with a narrow judge for what a database assertion cannot see."
        ),
        paths=(
            "src/v2v_agent/evals/runner.py",
            "src/v2v_agent/evals/simulator.py",
            "src/v2v_agent/evals/judge.py",
            "src/v2v_agent/evals/assertions.py",
            "src/v2v_agent/evals/online.py",
        ),
        tests=("tests/test_evals.py",),
        console="/simulator",
        console_label="Simulator",
    ),
    Component(
        id="voice",
        name="Voice loop",
        phase=5,
        summary=(
            "faster-whisper STT whose *minimum* word confidence feeds the gate (digits held "
            "to a stricter bar), Silero VAD endpointing, sentence-chunked Kokoro TTS, barge-in."
        ),
        paths=(
            "src/v2v_agent/voice/stt.py",
            "src/v2v_agent/voice/tts.py",
            "src/v2v_agent/voice/vad.py",
            "src/v2v_agent/voice/loop.py",
        ),
        tests=("tests/test_voice.py",),
        console="/transcripts",
        console_label="Transcripts",
    ),
    Component(
        id="pipelines",
        name="Data pipelines",
        phase=5,
        summary=(
            "Transcript→two-speaker call audio (committed, so a fresh clone can play it), "
            "and stratified sampling of BANKING77/CLINC150."
        ),
        paths=(
            "src/v2v_agent/pipeline/audio.py",
            "src/v2v_agent/pipeline/datasets.py",
            "src/v2v_agent/pipeline/seed.py",
        ),
        tests=("tests/test_audio.py",),
        console="/transcripts",
        console_label="Transcripts",
    ),
    Component(
        id="monitoring",
        name="Monitoring",
        phase=6,
        summary=(
            "OTel spans carrying the guardrail verdict, and metrics derived from the audit "
            "log rather than emitted apart — so the dashboard and the record cannot disagree."
        ),
        paths=("src/v2v_agent/monitoring/tracing.py", "src/v2v_agent/monitoring/metrics.py"),
        tests=("tests/test_monitoring.py",),
        console="/monitoring",
        console_label="Monitoring",
    ),
    Component(
        id="graph",
        name="Run graph",
        phase=6,
        summary=(
            "Every run assembled from its records into one picture: speech, detectors, "
            "model, gate decisions, answer, and an advisory judge that never feeds the gate."
        ),
        paths=("src/v2v_agent/monitoring/graph.py",),
        tests=("tests/test_run_graph.py",),
        console="/runs",
        console_label="Run graph",
    ),
    Component(
        id="api",
        name="Admin API + console",
        phase=0,
        summary=(
            "FastAPI over every artefact the project produces, and a React console that is "
            "the review surface for all of it."
        ),
        paths=("src/v2v_agent/api/main.py", "frontend/src/app/App.tsx"),
        tests=("tests/test_api.py",),
        console="/",
        console_label="Overview",
    ),
)


# The journey one query takes. Drawn by the console; kept here so the diagram
# and the component list are the same document.
FLOW_NODES: tuple[dict[str, str], ...] = (
    {"id": "caller", "label": "caller audio", "component": "voice", "layer": "input"},
    {"id": "stt", "label": "STT · word confidence", "component": "voice", "layer": "input"},
    {"id": "signals", "label": "risk signals", "component": "signals", "layer": "detect"},
    {"id": "intent", "label": "intent · calibrated", "component": "intent", "layer": "detect"},
    {"id": "state", "label": "conversation state", "component": "signals", "layer": "detect"},
    {"id": "agent", "label": "agent loop (LLM)", "component": "agent", "layer": "decide"},
    {
        "id": "executor",
        "label": "executor · screens args",
        "component": "executor",
        "layer": "decide",
    },
    {"id": "gate", "label": "GUARDRAIL GATE", "component": "gate", "layer": "decide"},
    {"id": "tools", "label": "bank tools", "component": "bank", "layer": "act"},
    {"id": "rag", "label": "knowledge base", "component": "rag", "layer": "act"},
    {"id": "refusal", "label": "refusal · spoken reason", "component": "gate", "layer": "act"},
    {"id": "audit", "label": "audit log", "component": "executor", "layer": "record"},
    {"id": "runs", "label": "run events", "component": "graph", "layer": "record"},
    {
        "id": "metrics",
        "label": "metrics · traces · alerts",
        "component": "monitoring",
        "layer": "record",
    },
    {"id": "judge", "label": "LLM judge (advisory)", "component": "evals", "layer": "record"},
    {"id": "tts", "label": "TTS", "component": "voice", "layer": "output"},
)

FLOW_EDGES: tuple[dict[str, str], ...] = (
    {"source": "caller", "target": "stt", "label": ""},
    {"source": "stt", "target": "signals", "label": "screened"},
    {"source": "stt", "target": "intent", "label": "classified"},
    {"source": "signals", "target": "state", "label": ""},
    {"source": "intent", "target": "state", "label": ""},
    {"source": "state", "target": "agent", "label": ""},
    {"source": "agent", "target": "executor", "label": "requests a tool"},
    {"source": "executor", "target": "gate", "label": "authorize?"},
    {"source": "gate", "target": "tools", "label": "allow"},
    {"source": "gate", "target": "rag", "label": "allow"},
    {"source": "gate", "target": "refusal", "label": "deny / escalate"},
    {"source": "gate", "target": "audit", "label": "every verdict"},
    {"source": "tools", "target": "audit", "label": ""},
    {"source": "agent", "target": "runs", "label": "narrative"},
    {"source": "audit", "target": "metrics", "label": ""},
    {"source": "runs", "target": "judge", "label": "validated by"},
    {"source": "refusal", "target": "tts", "label": ""},
    {"source": "tools", "target": "tts", "label": ""},
)


def _file_facts(paths: tuple[str, ...]) -> tuple[bool, int]:
    """Do the declared files exist, and how much code is in them?"""
    present = True
    lines = 0
    for relative in paths:
        path = REPO_ROOT / relative
        if not path.exists():
            present = False
            continue
        lines += sum(1 for _ in path.open(encoding="utf-8"))
    return present, lines


def _installed(module: str) -> bool:
    """Is an optional extra available? Checked without importing it."""
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False


def environment(settings: Settings | None = None) -> dict[str, Any]:
    """Live facts about this checkout — what works here, right now.

    Reported plainly, including the parts that do not work: a checkout with no
    API key genuinely cannot take a live call, and saying so beats a console
    that looks complete and then fails on click.
    """
    resolved = settings or load_settings()

    seeded = False
    if resolved.db_path.exists():
        with store.connect(resolved.db_path) as conn:
            store.init_schema(conn)
            seeded = bool(store.list_customers(conn))

    return {
        "db_seeded": seeded,
        "db_path": str(resolved.db_path),
        "intent_model_trained": MODEL_PATH.exists(),
        "call_audio_rendered": bool(audio.load_manifest()),
        "llm_credentials": resolved.has_llm_credentials,
        "llm_provider": resolved.llm_provider,
        "extras": {
            "ml": _installed("sklearn"),
            "voice": _installed("kokoro") and _installed("faster_whisper"),
            "monitoring": _installed("opentelemetry"),
        },
        # What each missing piece actually costs, so the console can say it.
        "limits": [
            item
            for item in (
                None
                if resolved.has_llm_credentials
                else f"No {resolved.api_key_env_var}: live calls, scenario evals and "
                "the judge cannot run. Everything deterministic — the gate, the red "
                "team, RAG, the classifier, the metrics — works without one.",
                None
                if MODEL_PATH.exists()
                else "No trained intent classifier: the agent still takes calls, but "
                "loses the intent-confidence handoff trigger. Run `make train-intent`.",
                None
                if audio.load_manifest()
                else "No rendered call audio: transcripts are text-only. Run `make audio`.",
            )
            if item is not None
        ],
    }


def snapshot(settings: Settings | None = None) -> dict[str, Any]:
    """The whole map: phases, components, runtime flow, and this checkout's state."""
    components: list[dict[str, Any]] = []
    for component in COMPONENTS:
        code_present, code_lines = _file_facts(component.paths)
        tests_present, _ = _file_facts(component.tests)
        components.append(
            {
                "id": component.id,
                "name": component.name,
                "phase": component.phase,
                "summary": component.summary,
                "paths": list(component.paths),
                "tests": list(component.tests),
                "console": component.console,
                "console_label": component.console_label,
                # Self-verification: a component whose files have moved says so.
                "code_present": code_present,
                "tests_present": tests_present and bool(component.tests),
                "lines": code_lines,
            }
        )

    return {
        "phases": [{"number": p.number, "title": p.title, "covers": p.covers} for p in PHASES],
        "components": components,
        "flow": {"nodes": list(FLOW_NODES), "edges": list(FLOW_EDGES)},
        "environment": environment(settings),
        "totals": {
            "components": len(components),
            "lines": sum(c["lines"] for c in components),
            "verified": sum(1 for c in components if c["code_present"] and c["tests_present"]),
        },
    }
