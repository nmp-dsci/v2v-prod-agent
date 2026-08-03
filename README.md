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
 caller audio ──► STT ──►│                 AGENT CORE (Claude)            │──► TTS ──► agent audio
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
cp .env.example .env         # add ANTHROPIC_API_KEY
make api                     # seeds data/bank.db, serves the admin API on :8000
make web                     # admin UI on :5240 (second terminal)
make check                   # lint + typecheck + tests
```

Then open <http://localhost:5240>. If port 8000 is taken, run the API elsewhere
and point the dev proxy at it: `V2V_API_PORT=8011 make web`.

The call recordings are committed, so playback works on a fresh clone. To
re-render them after editing a transcript: `make audio` — that one needs the
voice extra (`uv sync --extra voice`, ~2 GB of torch and model weights).

The admin console is the review surface for every Phase 0 deliverable — the
mock core-banking database, the synthetic transcripts, the knowledge base, the
permissible-action matrix, the eval scenarios, and the audit log.

## Project structure

```text
src/v2v_agent/
  agent/        # Claude orchestration loop, conversation state, prompts
  tools/        # bank tools (mock core-banking API over SQLite)
  guardrails/   # policy gate: auth, action matrix, confirmation, confidence, PII
  rag/          # knowledge-base ingestion, retrieval, search_kb tool
  voice/        # STT (faster-whisper), TTS (Kokoro), VAD, realtime loop
  pipeline/     # ETL: dataset download, transcript synthesis, transcript→audio job
  evals/        # user simulator, LLM judges, scenario runner
  monitoring/   # OTel instrumentation, Langfuse export
evals/          # scenario packs, rubrics, promptfoo configs, red-team suite
data/           # datasets (gitignored) + committed small samples
tests/          # deterministic unit + guardrail regression tests
```

## Status

🚧 Phase 0 complete — mock core-banking store, committed corpora, admin API and
admin console. Phase 5's batch half has been pulled forward: transcripts render
to two-speaker call audio, playable turn by turn in the console. The scenario
runner is a deliberate stub until the agent loop lands in Phase 1. See
`AGENTS.md` for the build plan.
