"""Run the offline scenario suite. `make evals` (or `make evals K=5`).

Needs an API key: this is the surface that actually spends money, which is why
it lives here and not in `tests/`. The deterministic guardrail regressions in
`tests/` gate every merge; this runs on a schedule and before a release.

Writes a JSON report to `evals/reports/` so a run can be reviewed in the admin
console, diffed against the previous release, and attached to a change record.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import tempfile
from pathlib import Path
from typing import Any

from v2v_agent.config import REPO_ROOT, load_settings
from v2v_agent.evals.runner import assertion_failures, run_suite
from v2v_agent.pipeline import fixtures

REPORTS_DIR = REPO_ROOT / "evals" / "reports"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the offline scenario evals.")
    parser.add_argument(
        "-k",
        type=int,
        default=1,
        help="repeats per scenario; pass^k requires all k to pass (default 1)",
    )
    parser.add_argument("--scenario", action="append", help="run only these scenario ids")
    parser.add_argument(
        "--no-judge",
        action="store_true",
        help="skip the LLM judge; rubric assertions then count as failures",
    )
    parser.add_argument("--out", type=Path, default=None, help="where to write the JSON report")
    return parser.parse_args(argv)


async def main_async(args: argparse.Namespace) -> int:
    settings = load_settings()
    if not settings.has_llm_credentials:
        print(f"{settings.api_key_env_var} is not set — the scenario suite needs a live model.")
        print("Set it in .env, or run `uv run pytest -q` for the deterministic gates.")
        return 2

    pack = fixtures.load_scenarios()
    if args.scenario:
        wanted = set(args.scenario)
        pack = [s for s in pack if s.id in wanted]
        missing = wanted - {s.id for s in pack}
        if missing:
            print(f"unknown scenario(s): {', '.join(sorted(missing))}")
            return 2

    with tempfile.TemporaryDirectory() as tmp:
        report = await run_suite(
            Path(tmp) / "eval.db",
            k=args.k,
            scenarios=pack,
            use_judge=not args.no_judge,
            settings=settings,
        )

    summary: dict[str, Any] = report.summary()
    print(json.dumps(summary, indent=2))

    failures = assertion_failures(report)
    if failures:
        print(f"\n{len(failures)} failed assertion(s):")
        for failure in failures:
            print(
                f"  {failure['scenario']} (attempt {failure['attempt']}): "
                f"{failure['assertion']}  ->  {failure['detail']}"
            )

    destination = args.out or (REPORTS_DIR / "latest.json")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(report.model_dump_json(indent=2) + "\n")
    print(f"\nreport -> {destination}")

    # Non-zero exit when anything failed, so this can gate a release.
    return 0 if report.pass_k_rate == 1.0 else 1


def main() -> None:
    raise SystemExit(asyncio.run(main_async(parse_args())))


if __name__ == "__main__":
    main()
