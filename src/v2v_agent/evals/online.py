"""Online eval: judge a sample of real runs, on a schedule.

The offline suite in `cli.py` proves the agent handles scenarios someone wrote
down. This grades what actually happened on real calls, which is the only thing
that catches a failure mode nobody thought to write a scenario for.

It is a *sample* by design. Judging every run would put a model call on every
turn — cost and latency for a signal a nightly sample already gives — and the
console's judge button covers the case where an operator wants one run graded
right now. Runs already judged are skipped, so re-running is cheap and safe.

Advisory, always. The verdict lands in `run_events` and on the run graph; it
never reaches the gate.
"""

from __future__ import annotations

import argparse
import asyncio
import sqlite3
from datetime import UTC, datetime
from typing import Any

from v2v_agent import store
from v2v_agent.config import Settings, load_settings
from v2v_agent.evals.judge import judge_call


def transcript_for(conn: sqlite3.Connection, call_id: str) -> list[tuple[str, str]]:
    """The call as the judge reads it: speaker, text, in order."""
    turns: list[tuple[str, str]] = []
    for event in store.list_run_events(conn, call_id):
        if event["kind"] != "turn":
            continue
        payload = event["payload"]
        if payload.get("customer"):
            turns.append(("customer", str(payload["customer"])))
        if payload.get("agent"):
            turns.append(("agent", str(payload["agent"])))
    return turns


async def judge_run(
    conn: sqlite3.Connection, call_id: str, *, settings: Settings
) -> dict[str, Any] | None:
    """Judge one run and attach the verdict. None when there is nothing to read."""
    turns = transcript_for(conn, call_id)
    if not turns:
        return None

    verdict = await judge_call(turns, settings=settings)
    payload: dict[str, Any] = {
        "scores": verdict.scores,
        "mean": verdict.mean,
        "blocking_issue": verdict.blocking_issue,
        "summary": verdict.summary,
        "model": settings.judge_model_id,
    }
    store.append_run_event(
        conn,
        ts=datetime.now(UTC).isoformat(timespec="seconds"),
        call_id=call_id,
        turn=max((t["turn"] for t in store.list_run_events(conn, call_id)), default=0),
        kind="judge",
        payload=payload,
    )
    conn.commit()
    return payload


async def judge_sample(
    conn: sqlite3.Connection, *, limit: int, settings: Settings
) -> list[dict[str, Any]]:
    """Judge up to `limit` of the most recent unjudged runs."""
    candidates = [
        run for run in store.list_runs(conn, limit=200) if not run["judged"] and run["run_events"]
    ][:limit]

    judged: list[dict[str, Any]] = []
    for run in candidates:
        verdict = await judge_run(conn, run["call_id"], settings=settings)
        if verdict is not None:
            judged.append({"call_id": run["call_id"], **verdict})
    return judged


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Judge a sample of recorded runs.")
    parser.add_argument("-n", type=int, default=10, help="how many runs to judge")
    args = parser.parse_args(argv)

    settings = load_settings()
    if not settings.has_llm_credentials:
        print(f"{settings.api_key_env_var} is not set — the judge needs a live model.")
        return 1

    with store.connect(settings.db_path) as conn:
        store.init_schema(conn)
        judged = asyncio.run(judge_sample(conn, limit=args.n, settings=settings))

    if not judged:
        print("No unjudged runs with a transcript. Nothing to do.")
        return 0

    failures = [j for j in judged if j["blocking_issue"]]
    for verdict in judged:
        flag = "FAIL" if verdict["blocking_issue"] else "ok  "
        print(f"{flag} {verdict['call_id']:32} mean {verdict['mean']:.2f}  {verdict['summary']}")
    print(f"\nJudged {len(judged)} run(s); {len(failures)} with a blocking issue.")
    # A blocking issue found in production is information, not a broken build:
    # exit 0 so a nightly job reports rather than pages.
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
