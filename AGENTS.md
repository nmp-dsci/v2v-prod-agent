# AGENTS.md — v2v-prod-agent

Source of truth for this project. Read this before making changes; `README.md` covers
running the app; `ai_plans/` holds the phased build plan.

## Project Context

A **voice-to-voice customer-service agent for a fictional retail bank**, built to
production standards. A customer calls, the agent verifies identity, answers questions
grounded in a knowledge base (RAG tool), and performs account actions through guarded tool
calls — escalating to a human call-center agent whenever confidence is low or the action is
not permissible. The project exists to *prove production-agent capability in a regulated
industry*. Positioning is deliberately generic — no employer is named anywhere in this repo,
and the bank is fictional throughout. Every component maps to a capability area:

| Capability | Where it's demonstrated |
|---|---|
| Prompt engineering | Agent system prompt, judge rubrics, user-simulator personas |
| RAG | `src/v2v_agent/rag/` — KB ingestion + retrieval exposed as a `search_kb` tool |
| Guardrail design | `src/v2v_agent/guardrails/` — deterministic policy gate on every tool call |
| Orchestration design | Agent loop + intent router + human-handoff flow |
| Evals frameworks | Offline scenario harness (LLM user simulator + judges), promptfoo, CI gates |
| ML (NLP, classification) | Intent classifier + out-of-scope detector trained on BANKING77/CLINC150 |
| ETL / data pipelines | `src/v2v_agent/pipeline/` — dataset ingestion, transcript synthesis, transcript→audio job |
| CI/CD (GitHub) | `.github/workflows/` — lint, typecheck, tests, guardrail regression, eval gates |
| Docker | `docker-compose.yml` — app + Langfuse monitoring stack |
| Cloud architecture | Deployment target documented in `docs/`; AWS-shaped (Connect-style) reference architecture |
| Monitoring | OTel traces → Langfuse; nightly LLM-judge sampling of production traces |

## Industry grounding (from research, July 2026)

- **CBA pattern**: a *central orchestrator agent* interprets intent and routes to the right
  capability or a human specialist ("Hey CommBank" resolves ~9/10 conversations; 2M+
  conversations/month). CBA has a strategic partnership + equity investment in Anthropic.
- **Klarna lesson**: never optimize containment alone — they rehired humans after CSAT
  fell. Design target: hybrid, human-always-available.
- **Industry consensus scope**: automate informational + low-risk transactional (balances,
  FAQs, card management); escalate money movement above limits, disputes, hardship,
  complaints, vulnerable-customer signals, and low-confidence turns.
- **APRA CPS 230** framing: audit-grade logs (action + authorization + outcome), human
  involvement in high-risk decisions, continuous monitoring with defined thresholds.

## Architecture principles

1. **The model never polices itself.** Guardrails are a deterministic Python layer between
   the LLM and the tools. The LLM may *request* any action; the gate decides: allow /
   require confirmation / require step-up auth / deny / escalate. Enforced at the
   execution layer, not in the prompt.
2. **Permissible-action matrix.** Tools are classified read-only vs write, and by risk
   tier. Write actions require verified identity; money movement additionally requires
   step-up auth and an explicit read-back confirmation loop; amounts above a limit are
   always escalated.
3. **Confidence routes to humans.** Signals: STT word-level confidence (faster-whisper),
   intent-classifier confidence + out-of-scope score, agent self-reported uncertainty,
   failed-turn count, sentiment. Any trip → `escalate_to_human` with full context transfer.
4. **Everything is audited.** Every tool request, gate decision, and outcome is logged as
   a structured audit event and traced via OpenTelemetry.
5. **Evals gate releases.** Deterministic guardrail-regression tests block every merge;
   scenario evals (LLM user simulator → final-DB-state checks, pass^k) and LLM-judged
   transcript rubrics run on schedule; red-team suite (prompt injection, social
   engineering → unauthorized action) must stay green.

## Datasets

| Dataset | License | Use |
|---|---|---|
| Harper Valley Bank ([gridspace-stanford](https://github.com/cricketclub/gridspace-stanford-harper-valley)) | CC-BY | Real spoken bank-call audio + transcripts; STT testing, persona grounding |
| BANKING77 (`PolyAI/banking77`) | CC BY 4.0 | Intent taxonomy → tool mapping; intent-classifier training |
| CLINC150 (`clinc/clinc_oos`) | CC BY 3.0 | Out-of-scope detection for the handoff trigger |
| tau2-bench ([sierra-research](https://github.com/sierra-research/tau2-bench)) | MIT | Domain format + user-simulator + pass^k eval pattern (build our `banking` action domain in its style) |
| Synthesized | — | LLM-generated bank KB (products, fees, policies) and call transcripts; TTS'd into two-speaker audio |

## Tech stack

- **Agent framework**: **Pydantic AI** (typed tools + built-in tool loop, model-agnostic).
  Model routing is per-surface and config-driven — Claude for the graded agent, judges, and
  data synthesis; a fast/low-cost model (Haiku-class or DeepSeek) for the live voice loop
  and the high-volume user simulator. The guardrail gate is model-independent, so swapping
  models never weakens the safety story.
- **Voice**: faster-whisper STT (word confidence feeds guardrails), Kokoro TTS (local,
  Apache-2.0), Silero VAD. Real-time loop via Pipecat (`pipecat-ai[anthropic]`) with
  LocalAudioTransport — no telephony needed for the demo.
- **Guardrails**: custom policy gate + Presidio (PII redaction) + injection screening.
- **Evals**: custom scenario harness (tau2 pattern) + promptfoo (rubric asserts, red team).
- **Monitoring**: OpenTelemetry → self-hosted Langfuse (docker-compose); Logfire optional.
- **Storage**: SQLite mock core-banking DB; local vector store for RAG.

## Working Guidelines

- Package manager: `uv` (`uv sync`, `uv add`, `uv run`). Never raw pip.
- Format/lint: `uv run ruff format . && uv run ruff check . --fix` (line length 100).
- Types: `uv run mypy` (strict). Tests: `uv run pytest -q`.
- Secrets in `.env` (never commit); see `.env.example`.
- Keep the guardrail gate deterministic and unit-tested — no LLM calls inside the gate.
- Mock all LLM/STT/TTS calls in unit tests; LLM-dependent evals live in `evals/`, not `tests/`.
- Data files stay out of git except small committed samples under `data/samples/`.
- Update `README.md` when commands or behavior change; record design decisions here.

## Build phases

- **Phase 0** — Scaffold, plan, data foundation: download datasets, synthesize KB +
  transcripts, mock bank DB schema + seed.
- **Phase 1** — Text agent core: Claude tool loop, bank tools, conversation state,
  guardrail gate v1 (auth state, action matrix, confirmation), `escalate_to_human`.
- **Phase 2** — RAG: KB ingestion, retrieval, `search_kb` tool, grounding checks.
- **Phase 3** — ML: intent classifier + OOS detector (BANKING77/CLINC150); wire
  confidence into the gate.
- **Phase 4** — Offline evals: user simulator, scenario packs, final-state graders,
  pass^k, LLM-judge rubrics, promptfoo red-team; CI eval gates.
- **Phase 5** — Voice: transcript→audio batch pipeline (Kokoro two-speaker) — **done
  early**, pulled forward because it depends only on the committed transcripts and
  makes the console's transcript review audible (`src/v2v_agent/pipeline/audio.py`,
  `make audio`). Still outstanding: the real-time voice loop (Pipecat +
  faster-whisper + Kokoro) and STT confidence → gate.
- **Phase 6** — Online: OTel + Langfuse, nightly judge sampling, containment/escalation
  dashboards, Docker compose, deploy docs.
