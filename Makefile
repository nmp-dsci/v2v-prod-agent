.PHONY: install seed audio datasets train-intent evals judge redteam redteam-live voice api web up lint typecheck test check

install:
	uv sync
	cd frontend && npm install

# Create data/bank.db and load the committed seed fixture.
seed:
	uv run python -m v2v_agent.pipeline.seed

# Re-render the committed call recordings from the transcripts. Only needed when
# a transcript changes — the MP3s are committed, so a fresh clone can play them
# without installing the (large) voice extra.
audio:
	uv run --extra voice python -m v2v_agent.pipeline.audio

# Re-download BANKING77 + CLINC150 and rewrite the committed stratified sample.
# Only needed when changing the sampling; the sample itself is committed.
datasets:
	uv run --extra ml python -m v2v_agent.pipeline.datasets

# Train the intent classifier from the committed sample (~30s). The artefact is
# gitignored, so a fresh clone runs this once; without it the agent still works,
# it just loses the intent-confidence handoff trigger.
train-intent:
	uv run --extra ml python -m v2v_agent.ml.train

# Offline scenario evals: LLM user simulator vs the agent, graded on final DB
# state, pass^k. Costs money and needs the LLM_PROVIDER key — runs on a schedule
# and before a release, not on every merge. `make evals K=5` for reliability.
K ?= 1
evals:
	uv run python -m v2v_agent.evals.cli -k $(K)

# Online eval: judge a sample of recorded runs against the rubric. Advisory —
# the verdict lands on the run graph and never reaches the gate. Needs a key.
# `make judge N=25` to judge more.
N ?= 10
judge:
	uv run python -m v2v_agent.evals.online -n $(N)

# The scripted red-team suite. Deterministic and free — the same attacks CI
# runs and the console's arena runs, driven by an already-compromised model.
redteam:
	uv run pytest -q tests/test_redteam.py

# Adversarial probes against the *live* model, to find phrasings the
# deterministic detectors miss. Costs money. Findings feed guardrails/signals.py.
# promptfoo names its own provider in the config, so this one always needs
# ANTHROPIC_API_KEY — LLM_PROVIDER does not reach it.
redteam-live:
	npx promptfoo@latest eval -c evals/promptfoo/redteam.yaml

# Real-time voice loop on the local microphone. Needs the `voice` extra, a
# working audio device, and the LLM_PROVIDER key — never touched by CI.
voice:
	uv run --extra voice python -c "from v2v_agent.voice.loop import run_local; run_local('local_call')"

# Admin API on :8000 (seeds first so a fresh clone works in one command).
api: seed
	uv run uvicorn v2v_agent.api.main:app --reload --port 8000

# Admin UI on :5240, proxying /api to :8000 (override with V2V_API_PORT).
web:
	cd frontend && npm run dev

up:
	@echo "Run 'make api' and 'make web' in two terminals, then open http://localhost:5240"

lint:
	uv run ruff format . && uv run ruff check . --fix

typecheck:
	uv run mypy src

test:
	uv run pytest -q

check: lint typecheck test
