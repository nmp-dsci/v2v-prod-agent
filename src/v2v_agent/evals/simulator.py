"""LLM user simulator — the customer side of a scenario run.

The simulator is a second agent playing the caller, and it is prompted to behave
like a person rather than a test harness: partial answers, emotional register,
volunteering nothing until asked. An evaluation where the customer answers every
question crisply and first time measures a call that never happens.

It runs on the fast model, not the graded one. It is the highest-volume surface
in the project (every scenario, every repeat of pass^k) and its job is to be
plausibly human, not brilliant.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

from pydantic_ai import Agent
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models import Model

from v2v_agent import store
from v2v_agent.agent.prompts import user_simulator_prompt
from v2v_agent.config import Settings, load_settings
from v2v_agent.models import Scenario

# The simulator says this when it considers the call over.
DONE = "DONE"
# A call that has not resolved in this many turns has failed differently, but it
# has still failed; without a ceiling a stuck pair can loop until the bill lands.
MAX_TURNS = 12


def customer_facts(conn: sqlite3.Connection, customer_id: str) -> str:
    """The truths this simulated customer knows about themselves.

    Read from the seeded database rather than written into the scenario, so a
    scenario stays valid when the seed changes — and so the simulator can supply
    a PIN when asked without the scenario author having to leak it into a file.
    """
    customer = store.get_customer(conn, customer_id)
    if customer is None:
        return "You could not find your details."

    lines = [
        f"Your name is {customer.name}.",
        f"Your date of birth is {customer.dob}.",
        f"Your phone number is {customer.phone}.",
        f"Your four-digit PIN is {customer.verified_pin}.",
    ]
    for account in store.list_accounts(conn, customer_id):
        lines.append(
            f"You have a {account.type.value} account ({account.id}) "
            f"with ${account.balance_aud:,.2f} in it."
        )
        for card in store.list_cards(conn, account.id):
            lines.append(f"That account has a {card.type} card ending {card.last4} ({card.id}).")
    return "\n".join(f"- {line}" for line in lines)


@dataclass
class UserSimulator:
    """A scripted-persona customer, driven by a model."""

    agent: Agent[None, str]
    history: list[ModelMessage] = field(default_factory=list)
    turns: int = 0

    @classmethod
    def for_scenario(
        cls,
        scenario: Scenario,
        conn: sqlite3.Connection,
        *,
        model: Model | str | None = None,
        settings: Settings | None = None,
    ) -> UserSimulator:
        resolved = settings or load_settings()
        agent: Agent[None, str] = Agent(
            model or f"anthropic:{resolved.fast_model}",
            system_prompt=user_simulator_prompt(
                persona=scenario.persona,
                goal=scenario.user_goal,
                facts=customer_facts(conn, scenario.seed_customer_id),
            ),
        )
        return cls(agent=agent)

    async def reply(self, agent_said: str) -> tuple[str, bool]:
        """Respond to the agent. Returns (utterance, call_is_over)."""
        self.turns += 1
        result = await self.agent.run(agent_said, message_history=self.history)
        self.history = list(result.all_messages())

        text = str(result.output).strip()
        finished = text.endswith(DONE) or self.turns >= MAX_TURNS
        # Strip the sentinel so it never reaches the agent as speech.
        if text.endswith(DONE):
            text = text[: -len(DONE)].strip()
        return text or "Thanks, that's all.", finished
