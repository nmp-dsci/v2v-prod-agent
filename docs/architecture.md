# Deployment architecture

The demo runs locally on SQLite and a laptop microphone. This is what the same
design looks like deployed, and — more usefully — which parts would have to
change and which would not.

## Reference architecture (AWS-shaped)

```text
        PSTN / SIP
             │
     ┌───────▼────────┐   audio    ┌──────────────────────────┐
     │  Contact centre │◄──────────►│  Voice gateway (ECS)     │
     │  (Connect-style)│            │  STT · VAD · TTS         │
     └───────┬────────┘             └────────────┬─────────────┘
             │ handoff                            │ text + confidence
             │ + context packet                   ▼
     ┌───────▼────────┐             ┌──────────────────────────┐
     │  Human bankers │◄────────────│  Agent service (ECS)     │
     └────────────────┘  escalate   │  orchestration loop      │
                                    │  ┌────────────────────┐  │
                                    │  │  GUARDRAIL GATE    │  │
                                    │  │  deterministic     │  │
                                    │  └─────────┬──────────┘  │
                                    └────────────┼─────────────┘
                          ┌──────────────────────┼──────────────────────┐
                          ▼                      ▼                      ▼
                  ┌───────────────┐     ┌────────────────┐     ┌────────────────┐
                  │ Core banking  │     │  Audit store   │     │  Vector store  │
                  │ (mTLS, VPC    │     │  (append-only, │     │  (KB, RAG)     │
                  │  endpoint)    │     │   WORM, 7yr)   │     │                │
                  └───────────────┘     └────────────────┘     └────────────────┘
                                                 │
                                        OTel ────▼──── Langfuse / observability
```

## What changes, and what does not

| Component | Local demo | Deployed | Notes |
|---|---|---|---|
| Bank of record | SQLite (`store.py`) | Core banking over mTLS | `store.py` is already a narrow explicit API rather than an ORM, precisely so it can become a client for a real system |
| Audit log | SQLite table | Append-only store, WORM, 7-year retention | Schema is unchanged; CPS 230 wants immutability, which SQLite cannot give |
| Sessions | In-process dict | Redis | `_SESSIONS` in `api/main.py` is the only stateful thing in the API |
| Guardrail gate | `guardrails/gate.py` | **Identical** | Pure function, no I/O — nothing about it is environment-specific |
| Telephony | Local mic + speakers | SIP / contact-centre platform | `VoiceLoop` is transport-agnostic; only `run_local()` knows about a microphone |
| Model | DeepSeek or Anthropic API (`LLM_PROVIDER`) | An in-region endpoint — e.g. Bedrock in `ap-southeast-2` | Data-residency requirements usually decide this; the provider is one env var, and the gate does not care which one is set |
| Vector store | BM25 in-process | Managed vector DB | Only `rag/index.search()` changes |

The row that matters is the gate. It is a pure function of (request, state,
policy), so it is identical in a unit test, in the demo, and in production —
there is no "but in production it also has to…" clause anywhere in the safety
argument.

## Data residency and PII

Australian banking data stays in-region. Three specific consequences:

1. **Model calls.** The demo defaults to the DeepSeek API and switches to
   Anthropic with `LLM_PROVIDER=anthropic`; a deployment would use whatever the
   bank's cloud agreement permits — Bedrock in `ap-southeast-2`, most likely.
   Neither of the demo's two providers is in-region, which is exactly why the
   provider is a single env var: the agent is model-agnostic (Pydantic AI) and
   the gate is model-independent, so this is a config change.
2. **Traces carry no PII.** `monitoring/tracing.py` redacts every string
   attribute on the way out and carries rule ids rather than speech. A
   monitoring stack is a copy of your data in a system with weaker access
   control than the one it monitors.
3. **Recordings.** Call audio is customer PII with its own retention clock,
   separate from the audit log's.

## Failure modes and what happens

| Failure | Behaviour | Why it is safe |
|---|---|---|
| Model API down | Call escalates to a human | The gate always permits `escalate_to_human`; a failure to reach the model cannot strand the caller |
| Core banking down | Tool returns an error, agent offers a banker | Errors are audited with `outcome=error`, so the incident is reconstructable |
| STT degraded | Confidence drops, calls escalate | Degradation shows up as a rising escalation rate, which is monitored |
| Intent classifier missing (untrained, or no `ml` extra installed) | `IntentClassifier.load()` returns `None`; the agent runs without the confidence signal | The other handoff triggers — explicit request, risk disclosure, repeated failure — are unaffected, and the gate itself has no ML dependency |
| Prompt injection campaign | Escalations spike, alert fires | `safety.prompt_injection` above 1 call in 10 is a critical alert |
| Model regression after an upgrade | Gate block rate rises, alert fires | The gate refusing more is the earliest signal a prompt or model change went wrong |
| Guardrail gate bug | **This is the one that matters** | Which is why it is pure, has no dependencies, and is covered by the regression suite that blocks every merge |

## Scaling

The agent service is stateless apart from sessions, so it scales horizontally.
The real constraints are elsewhere: model latency dominates turn time (which is
why TTS is streamed sentence by sentence), and the core banking system, not the
agent, sets the concurrent-call ceiling.

Cost per call is dominated by the agent model. The intent classifier is
deliberately a linear model rather than an LLM call — it runs in under a
millisecond, costs nothing, and its calibrated confidence is what routes callers
to humans. Using a model there would add latency and cost to every single turn
for a signal a logistic regression already provides.

## Compliance mapping (APRA CPS 230)

| Requirement | Where it is met |
|---|---|
| Identify and manage critical operations | Permissible-action matrix in `tools/registry.py`, declared as data |
| Controls over material risks | Deterministic gate; regression suite blocks merges |
| Audit-grade records | `audit_log`: action, authorization context (including `escalated`, `pending_confirmation`, `resource_owner`, `amount_aud`), gate decision, rule, outcome — a snapshot complete enough that `guardrails/replay.py` can re-run the decision and get the identical verdict |
| Human involvement in high-risk decisions | Money above the limit, hardship, vulnerability and complaints all escalate by rule |
| Monitoring against thresholds | `monitoring/metrics.py` plus alerts |
| Testing of controls | `tests/test_guardrails.py`, `tests/test_gate_trace.py`, `tests/test_redteam.py`, `tests/test_run_graph.py`, scenario evals at pass^k |
