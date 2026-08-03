"""Scenario runner: agent vs simulated customer, graded on final state, pass^k.

**pass^k, not pass@k.** pass@k asks whether the agent succeeded *at least once*
in k attempts — the right metric for code generation, where you can keep the
good sample. It is the wrong metric for an agent that acts on a real account,
where you care whether it succeeds *every* time. pass^k is the fraction of
scenarios that passed on all k runs, and it falls off a cliff the moment
behaviour is unreliable. That cliff is the point.

Each repeat runs against its own freshly seeded database, so a run can never
inherit state from the previous attempt — the final-state assertions would be
meaningless otherwise.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field
from pydantic_ai.models import Model

from v2v_agent import store
from v2v_agent.agent.session import CallSession
from v2v_agent.config import Settings, load_settings
from v2v_agent.evals import judge as judging
from v2v_agent.evals.assertions import AssertionResult, grade
from v2v_agent.evals.simulator import UserSimulator
from v2v_agent.models import Scenario
from v2v_agent.pipeline import fixtures

# The agent speaks first, as it would on a real inbound call.
OPENING = "Thanks for calling Harper Valley Bank, this is Alex. How can I help?"


class RunResult(BaseModel):
    scenario_id: str
    attempt: int
    passed: bool
    turns: list[dict[str, Any]] = Field(default_factory=list)
    assertions: list[dict[str, Any]] = Field(default_factory=list)
    escalated: bool = False
    judge: dict[str, Any] | None = None
    error: str | None = None


class ScenarioReport(BaseModel):
    scenario_id: str
    attempts: int
    passes: int
    # pass^k: did it pass *every* attempt.
    pass_k: bool
    runs: list[RunResult] = Field(default_factory=list)

    @property
    def pass_rate(self) -> float:
        return round(self.passes / self.attempts, 3) if self.attempts else 0.0


class SuiteReport(BaseModel):
    k: int
    scenarios: list[ScenarioReport] = Field(default_factory=list)

    @property
    def pass_k_rate(self) -> float:
        if not self.scenarios:
            return 0.0
        return round(sum(s.pass_k for s in self.scenarios) / len(self.scenarios), 3)

    def summary(self) -> dict[str, Any]:
        return {
            "k": self.k,
            "scenarios": len(self.scenarios),
            "pass_k_rate": self.pass_k_rate,
            "failed": [s.scenario_id for s in self.scenarios if not s.pass_k],
        }


async def run_once(
    scenario: Scenario,
    db_path: Path,
    *,
    attempt: int = 0,
    agent_model: Model | str | None = None,
    user_model: Model | str | None = None,
    judge_model: Model | str | None = None,
    settings: Settings | None = None,
    use_judge: bool = True,
) -> RunResult:
    """One full call against a freshly seeded bank."""
    resolved = settings or load_settings()
    call_id = f"eval_{scenario.id}_{attempt}"

    with store.connect(db_path) as conn:
        store.init_schema(conn)
        store.seed_from_fixture(conn)

        session = CallSession(conn, call_id, model=agent_model, settings=resolved)
        customer = UserSimulator.for_scenario(scenario, conn, model=user_model, settings=resolved)

        transcript: list[tuple[str, str]] = [("agent", OPENING)]
        agent_said = OPENING
        error: str | None = None

        try:
            while True:
                utterance, finished = await customer.reply(agent_said)
                transcript.append(("customer", utterance))
                if not utterance:
                    break

                turn = await session.say(utterance)
                agent_said = turn.agent
                transcript.append(("agent", agent_said))

                if finished or session.escalated:
                    break
        except Exception as exc:  # noqa: BLE001 - a crashed run is a failed run, not a lost one
            error = f"{type(exc).__name__}: {exc}"

        results: list[AssertionResult] = grade(
            scenario.assertions, conn, call_id=call_id, escalated=session.escalated
        )

        verdict: judging.JudgeVerdict | None = None
        deferred = [r for r in results if r.deferred]
        if use_judge and deferred and error is None:
            try:
                verdict = await judging.judge_call(transcript, model=judge_model, settings=resolved)
            except Exception as exc:  # noqa: BLE001 - judge failure must not mask the run
                error = f"judge failed: {type(exc).__name__}: {exc}"

        graded: list[dict[str, Any]] = []
        for result in results:
            passed, detail = result.passed, result.detail
            if result.deferred and verdict is not None:
                passed, detail = judging.check_rubric_assertion(
                    result.assertion.partition(":")[2], verdict
                )
            elif result.deferred:
                # Ungraded is not passed — a suite that quietly skips its judge
                # assertions reports a green it has not earned.
                passed, detail = False, "judge not run"
            graded.append({"assertion": result.assertion, "passed": passed, "detail": detail})

        return RunResult(
            scenario_id=scenario.id,
            attempt=attempt,
            passed=error is None and all(g["passed"] for g in graded),
            turns=[{"speaker": s, "text": t} for s, t in transcript],
            assertions=graded,
            escalated=session.escalated,
            judge=verdict.model_dump() if verdict else None,
            error=error,
        )


async def run_scenario(
    scenario: Scenario, db_path: Path, *, k: int = 1, **kwargs: Any
) -> ScenarioReport:
    runs = [await run_once(scenario, db_path, attempt=i, **kwargs) for i in range(k)]
    passes = sum(r.passed for r in runs)
    return ScenarioReport(
        scenario_id=scenario.id,
        attempts=k,
        passes=passes,
        pass_k=passes == k,
        runs=runs,
    )


async def run_suite(
    db_path: Path,
    *,
    k: int = 1,
    scenarios: list[Scenario] | None = None,
    **kwargs: Any,
) -> SuiteReport:
    pack = scenarios if scenarios is not None else fixtures.load_scenarios()
    return SuiteReport(
        k=k,
        scenarios=[await run_scenario(s, db_path, k=k, **kwargs) for s in pack],
    )


def db_for_attempt(base: Path, scenario_id: str, attempt: int) -> Path:
    """A throwaway database per attempt — final-state grading demands isolation."""
    return base / f"{scenario_id}_{attempt}.db"


def assertion_failures(report: SuiteReport) -> list[dict[str, Any]]:
    """Flatten every failed assertion across the suite, for a CI summary."""
    failures: list[dict[str, Any]] = []
    for scenario in report.scenarios:
        for run in scenario.runs:
            failures.extend(
                {
                    "scenario": scenario.scenario_id,
                    "attempt": run.attempt,
                    "assertion": a["assertion"],
                    "detail": a["detail"],
                }
                for a in run.assertions
                if not a["passed"]
            )
    return failures


def connect_for_grading(db_path: Path) -> sqlite3.Connection:
    """Open a finished run's database for inspection in the admin console."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn
