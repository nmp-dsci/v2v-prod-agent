.PHONY: install seed audio datasets train-intent api web up lint typecheck test check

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
