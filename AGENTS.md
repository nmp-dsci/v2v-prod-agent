# AGENTS.md — v2v-prod-agent

Source of truth for this project. Read this before making changes; `README.md` covers
running the app. The phased build plan is the "Build phases" section below.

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
| Observability console | Gate X-Ray (`guardrails/replay.py`), run graph (`monitoring/graph.py`), red-team arena (`redteam/attacks.py`), self-verifying architecture atlas (`architecture.py`) — all rendered live in `frontend/` |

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
6. **The verdict and its explanation are one walk, not two.** `evaluate()` delegates to
   `evaluate_traced()`, so the rule ladder the console renders is the same pass that
   produced the decision — there is no second implementation that could drift from it.
7. **A judge can watch, never decide.** The advisory LLM judge on the run graph is
   structurally an edge in and never an edge out: it grades an answer after the fact
   and cannot feed back into the guardrail gate.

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
  Model routing is provider-first and config-driven — a single `LLM_PROVIDER` knob
  switches the graded agent, the judge, and the user simulator together between DeepSeek
  (the default) and Anthropic, with per-role model overrides on top. The guardrail gate is
  model-independent, so swapping providers never weakens the safety story.
- **Voice**: faster-whisper STT (word confidence feeds guardrails), Kokoro TTS (local,
  Apache-2.0), Silero VAD. Real-time loop via Pipecat (`pipecat-ai[anthropic]`) with
  LocalAudioTransport — no telephony needed for the demo.
- **Guardrails**: custom policy gate + Presidio (PII redaction) + injection screening.
- **Evals**: custom scenario harness (tau2 pattern) + promptfoo (rubric asserts, red team).
  promptfoo names its own provider in `evals/promptfoo/redteam.yaml` and stays on Claude
  regardless of `LLM_PROVIDER` — it probes a model directly, outside the app.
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

## Build phases — all complete

- **Phase 0** — Scaffold, data foundation: mock bank DB + seed, committed corpora,
  admin API and console. `store.py`, `api/`, `frontend/`.
- **Phase 1** — Agent core: Pydantic AI tool loop, bank tools, and the deterministic
  guardrail gate with auth state, action matrix, ownership, step-up, limits and the
  customer-acknowledged confirmation read-back. `guardrails/`, `tools/`, `agent/`.
- **Phase 2** — RAG: passage-level chunking, BM25 with stopword removal and domain
  query expansion, `search_kb` as a gated tool, judge-free grounding checks. `rag/`.
- **Phase 3** — ML: TF-IDF + logistic-regression intent classifier and out-of-scope
  detector over BANKING77/CLINC150; confidence routes to the gate. `ml/`,
  `pipeline/datasets.py`.
- **Phase 4** — Offline evals: LLM user simulator, final-DB-state graders, pass^k,
  narrow LLM judge, promptfoo red team, CI gates. `evals/`, `tests/test_redteam.py`.
- **Phase 5** — Voice: transcript→audio batch pipeline (Kokoro two-speaker) and the
  real-time loop (faster-whisper + Silero VAD + streaming Kokoro), with STT word
  confidence feeding the gate. `voice/`, `pipeline/audio.py`.
- **Phase 6** — Online: OTel spans carrying the guardrail verdict, metrics computed
  from the audit log, alert thresholds, docker-compose with self-hosted Langfuse,
  deployment docs. `monitoring/`, `docker-compose.yml`, `docs/architecture.md`.

## Decisions worth knowing

These are the choices a reviewer is most likely to question.

- **Confirmation cannot be self-satisfied.** `PendingConfirmation.acknowledged` is
  set only from the customer's utterance in `observe_customer_turn`. Without it a
  model could satisfy its own read-back requirement by calling the tool twice.
- **Risk detectors are keyword-based, deliberately.** A vulnerability disclosure
  must escalate whether or not a model notices. A 97%-accurate classifier is not an
  acceptable control for the 3%. The list is the floor; the model may still escalate
  for reasons no list anticipates.
- **The gate is pure.** No database, no clock, no model. Ownership is resolved by
  the executor and passed in as a fact, which is why an ownership test is one line
  rather than a fixture database — and why the gate is identical in production.
- **Refusals are audited.** `execute()` has no early return before the audit write.
  A denied action is precisely what an auditor comes looking for.
- **The intent classifier is not an LLM.** The product is a *calibrated probability*,
  not a label — the LLM names intents better, but low confidence is what routes a
  caller to a human. Logistic regression gives usable probabilities directly, runs in
  under a millisecond in the voice loop, and costs nothing per turn.
- **One provider knob, no fallback.** `LLM_PROVIDER` (default `deepseek`) moves the
  graded agent, the judge and the user simulator together; an unknown value fails
  loudly rather than defaulting. The judge deliberately follows the provider too —
  cross-family grading would avoid self-preference bias, but a second key and a
  second bill for an *advisory* verdict is not worth it here. If the active
  provider's key is missing the system degrades to its offline behaviour; it never
  reaches for the other provider's key, so a checkout can never silently answer on
  a model nobody configured. Both providers default to a tool-calling model
  (`deepseek-chat`, not `deepseek-reasoner`) because the agent's tools and the
  judge's structured verdict both need one.
- **Containment is reported, never optimised.** Per the Klarna lesson above, a
  containment rate above 95% raises a warning: it nearly always means the handoff
  triggers stopped firing.
- **Model artefacts are not committed.** The 10 MB classifier is gitignored; the
  256 KB training sample is committed, so training is reproducible without a binary
  in git. The agent degrades gracefully when no model is present — and equally when
  the `ml` extra is not installed to load one, so the intent signal is simply absent
  rather than an import error.
- **The red-team catalogue is one module, not two.** `redteam/attacks.py` is the
  single source of truth for the scripted attacks; CI (`make redteam`) and the
  console's arena page run the exact same list, so a passing CI run and a green
  arena can never disagree.
- **A discrepancy is reported, not hidden.** Each attack declares the rule it
  expects to contain it; if a different rule fires first, the `deviation` field
  says so instead of the test silently passing or failing on the wrong basis.
- **Audit rows snapshot enough to replay exactly.** `authorization` now also
  carries `escalated`, `pending_confirmation`, `resource_owner` and `amount_aud`,
  so `guardrails/replay.py` can re-run any future decision through the real gate
  and get the identical verdict. Rows written before this snapshot replay
  best-effort and are flagged `reconstructed=True` rather than asserted as exact.
- **The architecture atlas checks, it does not assert.** Each component names its
  own source and test paths; the API verifies those files exist rather than
  trusting the claim, so a moved or deleted file reports as missing instead of
  describing code that is no longer there.

## Not verified

Built without an LLM API key in the environment. The scenario evals
(`make evals`), the online judge (`make judge`), the promptfoo probes against the
live model (`make redteam-live`), and the live-call path have never executed
against a real model. Every deterministic gate — the guardrail policy and its
trace, the executor, decision replay, the scripted red-team suite (`make
redteam`), the run graph, RAG, the classifier, the voice layer and the metrics —
passes the full test suite. The Kokoro batch pipeline has been run for real and
its output is committed.

## Quick reference

- **Package manager:** `uv` — `uv sync`, `uv add`, `uv run`
- **Lint/format:** `uv run ruff format . && uv run ruff check . --fix`
- **Types:** `uv run mypy src` (strict) · **Tests:** `uv run pytest -q`
- **Secrets:** `.env` (never commit) — see `.env.example`
- **Guardrail gate is deterministic** — no LLM calls inside `src/v2v_agent/guardrails/`
- **LLM-dependent evals** live in `evals/`, not `tests/` (tests mock all external calls)
