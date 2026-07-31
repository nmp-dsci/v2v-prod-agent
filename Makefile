.PHONY: install seed api web up lint typecheck test check

install:
	uv sync
	cd frontend && npm install

# Create data/bank.db and load the committed seed fixture.
seed:
	uv run python -m v2v_agent.pipeline.seed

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
