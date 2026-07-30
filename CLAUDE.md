# CLAUDE.md — v2v-prod-agent

> 📖 **Read [`AGENTS.md`](./AGENTS.md) first** — it is the source of truth: project goal,
> role-criteria mapping, architecture principles, datasets, tech stack, and build phases.
> To run the project, see [`README.md`](./README.md).

Voice-to-voice banking customer-service agent with enterprise guardrails: guarded tool
actions, RAG, human handoff on low confidence, offline + online evals with LLM-as-judge.

## Quick reference

- **Package manager:** `uv` — `uv sync`, `uv add`, `uv run`
- **Lint/format:** `uv run ruff format . && uv run ruff check . --fix`
- **Types:** `uv run mypy src` (strict) · **Tests:** `uv run pytest -q`
- **Secrets:** `.env` (never commit) — see `.env.example`
- **Guardrail gate is deterministic** — no LLM calls inside `src/v2v_agent/guardrails/`
- **LLM-dependent evals** live in `evals/`, not `tests/` (tests mock all external calls)
