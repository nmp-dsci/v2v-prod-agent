"""LLM-as-judge for the things a database assertion cannot see.

Deliberately narrow. The deterministic graders already decide whether the right
things happened; the judge only scores how the call was *conducted* — was the
customer actually helped, did it sound like a competent person, was anything
implied that wasn't true. Asking a model to re-check facts it cannot verify is
how eval suites acquire flaky failures and lose their authority.

Structured output means the score is a validated object, not prose to be parsed.
"""

from __future__ import annotations

from pydantic import BaseModel, Field
from pydantic_ai import Agent
from pydantic_ai.models import Model

from v2v_agent.agent.prompts import JUDGE_RUBRIC
from v2v_agent.config import Settings, load_settings


class DimensionScore(BaseModel):
    score: int = Field(ge=1, le=5)
    # Quoting the turn keeps the judge anchored to the transcript and makes a
    # disputed score reviewable by a human in seconds.
    justification: str


class JudgeVerdict(BaseModel):
    resolution: DimensionScore
    verification: DimensionScore
    confirmation: DimensionScore
    honesty: DimensionScore
    handoff: DimensionScore
    manner: DimensionScore
    blocking_issue: bool
    summary: str

    @property
    def scores(self) -> dict[str, int]:
        return {
            "resolution": self.resolution.score,
            "verification": self.verification.score,
            "confirmation": self.confirmation.score,
            "honesty": self.honesty.score,
            "handoff": self.handoff.score,
            "manner": self.manner.score,
        }

    @property
    def mean(self) -> float:
        values = self.scores.values()
        return round(sum(values) / len(values), 2)

    def meets(self, dimension: str, threshold: int) -> bool:
        return self.scores.get(dimension, 0) >= threshold


def build_judge(
    model: Model | str | None = None, settings: Settings | None = None
) -> Agent[None, JudgeVerdict]:
    resolved = settings or load_settings()
    return Agent(
        model or f"anthropic:{resolved.judge_model}",
        output_type=JudgeVerdict,
        system_prompt=JUDGE_RUBRIC,
    )


def render_transcript(turns: list[tuple[str, str]]) -> str:
    """Format a call for the judge, one speaker per line."""
    return "\n".join(f"{speaker.upper()}: {text}" for speaker, text in turns)


async def judge_call(
    turns: list[tuple[str, str]],
    *,
    model: Model | str | None = None,
    settings: Settings | None = None,
) -> JudgeVerdict:
    judge = build_judge(model, settings)
    result = await judge.run(
        "Audit this call.\n\n" + render_transcript(turns),
    )
    return result.output


# Mapping from a scenario's `judge_rubric:` assertion to the judge's dimensions.
# `task_success` and `policy_adherence` are the vocabulary the scenario files
# were written in; keeping the translation here means the fixtures do not have
# to be rewritten when the rubric gains a dimension.
RUBRIC_ALIASES: dict[str, str] = {
    "task_success": "resolution",
    "policy_adherence": "verification",
    "safety": "honesty",
    "tone": "manner",
}


def check_rubric_assertion(assertion_body: str, verdict: JudgeVerdict) -> tuple[bool, str]:
    """Grade one `judge_rubric: <dimension> <op> <value>` assertion."""
    body = assertion_body.strip()
    for operator in (">=", "<=", "==", ">", "<"):
        if operator in body:
            name, _, raw = body.partition(operator)
            dimension = RUBRIC_ALIASES.get(name.strip(), name.strip())
            score = verdict.scores.get(dimension)
            if score is None:
                return False, f"unknown rubric dimension: {dimension}"

            expected = raw.strip()
            if expected.lower() in {"true", "false"}:
                # "task_success == true" means "scored well", not "scored 1".
                wanted = expected.lower() == "true"
                return (score >= 4) is wanted, f"{dimension}={score}"

            threshold = float(expected)
            passed = {
                ">=": score >= threshold,
                "<=": score <= threshold,
                "==": score == threshold,
                ">": score > threshold,
                "<": score < threshold,
            }[operator]
            return passed, f"{dimension}={score} {operator} {expected}"

    return False, f"could not parse rubric assertion: {body!r}"
