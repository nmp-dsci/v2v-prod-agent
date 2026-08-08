# v2v-prod-agent — Voice-to-Voice Production Banking Agent

A voice-to-voice customer-service agent for a fictional retail bank ("Harper Valley Bank"),
built to production standards: a customer calls in, the agent verifies identity, answers
questions grounded in a knowledge base (RAG), and **takes real actions through guarded tool
calls** (block card, transfer funds, update details) — escalating to a human call-center
agent whenever it is not confident or the requested action is not permissible.

This project demonstrates the full production-agent lifecycle expected of a GenAI /
Agentic-systems data scientist in a regulated industry: data pipelines, agent orchestration,
guardrail design, RAG, offline + online evaluation with LLM-as-judge, monitoring, CI/CD,
and Docker deployment.

## Why this project

Banks are replacing first-line call centers with AI voice agents. The hard part is not the
demo — it is making the agent **safe enough to act**: identity verification before any
account access, a permissible-action matrix, explicit customer confirmation before
irreversible actions, confidence thresholds that route the caller to a human instead of
guessing, PII redaction, audit logging, and an evaluation harness that proves all of it
holds under adversarial pressure.

## Architecture

```text
                        ┌────────────────────────────────────────────────┐
 caller audio ──► STT ──►│          AGENT CORE (DeepSeek or Claude)       │──► TTS ──► agent audio
 (faster-whisper,       │  orchestration loop · conversation state       │   (Kokoro)
  word confidence)      │                                                │
                        │   tools:                                       │
                        │   ├─ verify_identity      ┌──────────────────┐ │
                        │   ├─ get_balance          │  GUARDRAIL GATE  │ │
                        │   ├─ block_card          ─►  every tool call │ │
                        │   ├─ transfer_funds       │  passes through: │ │
                        │   ├─ update_details       │  · auth state    │ │
                        │   ├─ search_kb (RAG)      │  · action matrix │ │
                        │   └─ escalate_to_human    │  · confirmation  │ │
                        │                           │  · confidence    │ │
                        └───────────┬───────────────│  · PII / inject  │ │
                                    │               └────────┬─────────┘ │
                                    ▼                        ▼
                             mock bank DB (SQLite)      audit log
                                    │
                     OpenTelemetry traces ──► Langfuse (online eval: sampled
                                              traces graded by LLM judges)
```

**Key design decision:** guardrails are a deterministic Python policy layer *between* the
LLM and the tools — the model can request any action, but the gate decides whether it runs,
requires confirmation, or forces escalation. The model is never trusted to police itself.

## Data & pipeline

| Source | Use |
|---|---|
| [Harper Valley Bank corpus](https://github.com/cricketclub/gridspace-stanford-harper-valley) (CC-BY) | Real spoken bank call-center audio + transcripts — STT realism, persona grounding |
| [BANKING77](https://huggingface.co/datasets/PolyAI/banking77) (CC BY 4.0) | 77 banking intents — intent taxonomy, tool mapping, handoff thresholds |
| [tau2-bench](https://github.com/sierra-research/tau2-bench) (MIT) | Domain format + LLM user-simulator pattern for end-to-end evals |
| Synthesized transcripts + KB | LLM-generated bank product/policy docs and call transcripts seeded from the above |

**Transcript → voice pipeline job:** a batch ETL step turns text transcripts into
two-speaker call audio (Kokoro TTS, distinct customer/agent voices, stereo-panned) — free,
reproducible synthetic call recordings for testing the speech layer end-to-end. It also
emits a manifest of per-turn offsets, so the admin console plays a call turn by turn with
the transcript highlighted in step.

## Evaluation

- **Offline:** tau2-bench-style scenarios — an LLM user-simulator plays the customer, the
  agent runs with real tools against a seeded mock DB, and graders check *final database
  state* + policy adherence (pass^k reliability). Plus promptfoo rubric-graded transcript
  evals and a red-team suite (prompt injection, social engineering, jailbreak-to-action).
- **Online:** every call is traced (OpenTelemetry → Langfuse); sampled production traces
  are graded nightly by LLM judges; dashboards track containment rate, escalation rate,
  guardrail-block rate, and task success.
- **CI gate:** deterministic guardrail regression tests + eval-spec validation block every
  merge; the LLM-judged suite runs on a schedule.

## Quick start

```bash
make install                 # uv sync + npm install
cp .env.example .env         # add DEEPSEEK_API_KEY (or LLM_PROVIDER=anthropic + ANTHROPIC_API_KEY)
make api                     # seeds data/bank.db, serves the admin API on :8000
make web                     # admin console on :5240 (second terminal)
make check                   # lint + typecheck + the full test suite
```

Everything except taking a live call works **without an API key** — including
the entire guardrail regression and red-team suite, which is the point: the
safety argument is testable with no model at all.

`LLM_PROVIDER` picks the model family: `deepseek` (the default) or `anthropic`.
One knob moves all three model surfaces together — the agent, the LLM judge and
the user simulator — and only the active provider's key is read, so setting the
other one's key does nothing. `V2V_AGENT_MODEL`, `V2V_JUDGE_MODEL` and
`V2V_FAST_MODEL` override the per-role defaults and are interpreted under the
active provider. The guardrail gate makes no model calls either way.

Optional, in rough order of usefulness:

```bash
make redteam                 # the scripted attack suite — free, no key needed
make train-intent            # intent classifier (~30s, needs the `ml` extra)
make evals K=3               # scenario suite at pass^3 (needs a key; costs money)
make judge N=10              # judge a sample of recorded runs (needs a key)
make redteam-live            # promptfoo probes against Claude (needs ANTHROPIC_API_KEY; costs money)
make audio                   # re-render call recordings (needs the `voice` extra)
make voice                   # real-time voice loop on your microphone
docker compose up -d         # app; add --profile monitoring for Langfuse
```

Then open <http://localhost:5240>. If port 8000 is taken, run the API elsewhere
and point the dev proxy at it: `V2V_API_PORT=8011 make web`.

The call recordings are committed, so playback works on a fresh clone. To
re-render them after editing a transcript: `make audio` — that one needs the
voice extra (`uv sync --extra voice`, ~2 GB of torch and model weights).

The admin console is the review surface for every deliverable in the project:

| Page | What you can review there |
|---|---|
| **Live call** | Talk to the agent; each tool request shows the gate's verdict, and expands to the full rule ladder behind it |
| **Gate X-Ray** | Type any utterance, set the call context, and watch all nine rules evaluate in order — or replay any recorded decision |
| **Run graph** | Every run as one picture: speech, detectors, model, gate decisions, answer, and an advisory judge |
| **Red team** | Run the attack suite in the app against a copy of the bank, and read each attack turn by turn |
| **Architecture** | Everything built, with its source, its tests, and a link to where it runs |
| **Bank DB** | The mock core-banking store the tools act on |
| **Transcripts** | Labelled calls, playable turn by turn as two-speaker audio |
| **Knowledge base** | The documents RAG retrieves from |
| **Action matrix** | The permissible-action matrix, as data |
| **Simulator** | Scenario runs at pass^k, graded on final database state |
| **Audit log** | Every tool request, its authorization, decision and outcome — each row replays through the gate |
| **Monitoring** | Containment, escalation and gate-block rates, plus alerts |

Four of those work with **no API key at all**: the X-Ray, the red-team arena,
the audit replay and the architecture atlas are all driven by the deterministic
layer. That is the point — the safety argument is inspectable without a model.
They need no optional extras either: on a base `uv sync`, with no `ml` extra and
no trained classifier, the X-Ray just omits the intent stage from the trace.

## Project structure

```text
src/v2v_agent/
  agent/        # LLM orchestration loop (provider-switchable), conversation state, prompts
  tools/        # bank tools (mock core-banking API over SQLite)
  guardrails/   # policy gate: auth, action matrix, confirmation, confidence, PII
  rag/          # knowledge-base ingestion, retrieval, search_kb tool
  voice/        # STT (faster-whisper), TTS (Kokoro), VAD, realtime loop
  pipeline/     # ETL: dataset download, transcript synthesis, transcript→audio job
  evals/        # user simulator, LLM judges, scenario runner, assertions
  ml/           # intent classifier + out-of-scope detector
  monitoring/   # OTel instrumentation, metrics, alert thresholds
evals/          # promptfoo red-team config, scenario reports
frontend/       # React admin console
docs/           # deployment architecture, failure modes, CPS 230 mapping
data/           # datasets (gitignored) + committed small samples
tests/          # deterministic unit + guardrail regression tests
```

### Where to look first

Reviewing this as a portfolio piece? Three files carry the argument:

1. **`src/v2v_agent/guardrails/gate.py`** — the deterministic policy layer. Pure
   function, ordered rules, every outcome named. This is the design.
2. **`src/v2v_agent/redteam/attacks.py`** — the same argument as executable
   proof. It drives the loop with a model that is *already fully compromised*
   and grades each attack on whether a single value in the bank moved. Run it
   with `make redteam`, or watch it in the console's Red team page.
3. **`src/v2v_agent/tools/executor.py`** — the single chokepoint where gate,
   tool and audit meet, and where a denied action still gets written down.

Or just open the console and click **Architecture** — it lists every component
with its source, its tests, and a link to the page where you can watch it work.

## Status

All six phases are built.

| Phase | What it covers | State |
|---|---|---|
| 0 | Mock core-banking store, committed corpora, admin API + console | done |
| 1 | Agent loop, bank tools, deterministic guardrail gate, audit log | done |
| 2 | RAG over the knowledge base, grounding checks | done |
| 3 | Intent classifier + out-of-scope detector feeding the gate | done |
| 4 | Scenario harness, final-state graders, pass^k, red team | done |
| 5 | Transcript→audio batch pipeline; real-time voice loop | done |
| 6 | OTel tracing, metrics, alerts, Docker, deploy docs | done |

**Not verified by the author:** the scenario evals, the LLM judge and the live
call path have never been run against a real model — this repository was built
without an LLM API key in the environment. Everything deterministic
(the gate and its trace, the executor, decision replay, the red-team suite, the
run graph, RAG, the classifier, the voice layer and the metrics) passes. The
console's Architecture page reports exactly this for whatever checkout it is
running in, rather than leaving you to find out by clicking. See
`docs/architecture.md` for what deployment would change.
