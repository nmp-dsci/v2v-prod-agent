"""CLI: create the mock bank database and load the seed fixture.

uv run python -m v2v_agent.pipeline.seed
"""

from __future__ import annotations

from v2v_agent.config import load_settings
from v2v_agent.store import connect, init_schema, seed_from_fixture


def main() -> None:
    settings = load_settings()
    with connect(settings.db_path) as conn:
        init_schema(conn)
        counts = seed_from_fixture(conn)
    summary = ", ".join(f"{n} {table}" for table, n in counts.items())
    print(f"Seeded {settings.db_path}: {summary}")


if __name__ == "__main__":
    main()
