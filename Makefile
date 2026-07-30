.PHONY: install lint typecheck test check

install:
	uv sync

lint:
	uv run ruff format . && uv run ruff check . --fix

typecheck:
	uv run mypy src

test:
	uv run pytest -q

check: lint typecheck test
