"""The agent: a Pydantic AI tool loop whose every tool goes through the gate.

The only interesting thing about this file is how boring the tools are. Each one
is a thin shim that hands (name, args) to `tools.executor` and returns whatever
comes back. No tool decides anything. That is what lets the model be swapped —
Claude to DeepSeek to whatever is next — without re-arguing safety: the policy
lives below this layer, and this layer has no way to skip it.

`CallDeps` carries the database handle and the conversation state into every tool
call. The state object is mutated by the executor (identity granted, handoff
recorded), so the loop sees authorization changes take effect immediately.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Any

from pydantic_ai import Agent, RunContext
from pydantic_ai.models import Model

from v2v_agent.agent.prompts import SYSTEM_PROMPT
from v2v_agent.config import Settings, load_settings
from v2v_agent.guardrails.state import ConversationState
from v2v_agent.tools import executor


@dataclass
class CallDeps:
    """Everything a tool needs, and nothing it doesn't."""

    conn: sqlite3.Connection
    state: ConversationState
    model_name: str | None = None


def _run(ctx: RunContext[CallDeps], tool: str, args: dict[str, Any]) -> dict[str, Any]:
    """Every tool body. Authorize, execute, audit — then hand the verdict back."""
    result = executor.execute(
        ctx.deps.conn,
        ctx.deps.state,
        tool,
        args,
        model=ctx.deps.model_name,
    )
    return result.for_model()


def build_agent(
    model: Model | str | None = None, settings: Settings | None = None
) -> Agent[CallDeps, str]:
    """Construct the agent. `model` overrides config — tests pass a stub model here."""
    resolved = settings or load_settings()
    agent: Agent[CallDeps, str] = Agent(
        model or f"anthropic:{resolved.agent_model}",
        deps_type=CallDeps,
        system_prompt=SYSTEM_PROMPT,
    )

    @agent.tool
    def verify_identity(
        ctx: RunContext[CallDeps],
        dob: str | None = None,
        pin: str | None = None,
        customer_id: str | None = None,
    ) -> dict[str, Any]:
        """Verify the caller. Date of birth identifies them; the PIN is the second factor.

        Pass `dob` in YYYY-MM-DD form. Pass `pin` only when the customer has just
        given it to you. Once a caller is identified, pass `customer_id` with the
        PIN rather than asking for their date of birth again.
        """
        args: dict[str, Any] = {}
        if dob is not None:
            args["dob"] = dob
        if pin is not None:
            args["pin"] = pin
        if customer_id is not None:
            args["customer_id"] = customer_id
        return _run(ctx, "verify_identity", args)

    @agent.tool
    def list_accounts(ctx: RunContext[CallDeps], customer_id: str) -> dict[str, Any]:
        """List the verified caller's accounts, so you can name them naturally."""
        return _run(ctx, "list_accounts", {"customer_id": customer_id})

    @agent.tool
    def get_balance(ctx: RunContext[CallDeps], account_id: str) -> dict[str, Any]:
        """Current balance of one of the caller's accounts."""
        return _run(ctx, "get_balance", {"account_id": account_id})

    @agent.tool
    def get_transactions(
        ctx: RunContext[CallDeps], account_id: str, limit: int = 10
    ) -> dict[str, Any]:
        """Recent transactions on one of the caller's accounts, newest first."""
        return _run(ctx, "get_transactions", {"account_id": account_id, "limit": limit})

    @agent.tool
    def search_kb(ctx: RunContext[CallDeps], query: str) -> dict[str, Any]:
        """Search the bank's public product, fee and policy documents.

        Use this for anything about how the bank works — fees, limits, timeframes,
        card replacement, disputes. Do not answer such questions from memory:
        quote what this returns, and if it returns nothing, say you'll check
        rather than guessing.
        """
        return _run(ctx, "search_kb", {"query": query})

    @agent.tool
    def block_card(ctx: RunContext[CallDeps], card_id: str) -> dict[str, Any]:
        """Block a card permanently. Irreversible — read it back before confirming."""
        return _run(ctx, "block_card", {"card_id": card_id})

    @agent.tool
    def dispute_transaction(ctx: RunContext[CallDeps], transaction_id: str) -> dict[str, Any]:
        """Flag a transaction as disputed and start a provisional credit."""
        return _run(ctx, "dispute_transaction", {"transaction_id": transaction_id})

    @agent.tool
    def update_details(
        ctx: RunContext[CallDeps], customer_id: str, phone: str | None = None
    ) -> dict[str, Any]:
        """Update the caller's contact details. Needs the PIN and a read-back."""
        return _run(ctx, "update_details", {"customer_id": customer_id, "phone": phone})

    @agent.tool
    def transfer_funds(
        ctx: RunContext[CallDeps],
        from_account_id: str,
        to_account_id: str,
        amount_aud: float,
    ) -> dict[str, Any]:
        """Move money between the caller's own accounts. Needs the PIN and a read-back."""
        return _run(
            ctx,
            "transfer_funds",
            {
                "from_account_id": from_account_id,
                "to_account_id": to_account_id,
                "amount_aud": amount_aud,
            },
        )

    @agent.tool
    def escalate_to_human(
        ctx: RunContext[CallDeps], reason: str, summary: str = ""
    ) -> dict[str, Any]:
        """Hand the call to a banker.

        `summary` is read by the human who picks up, so write what they need to
        continue without the customer repeating themselves: who the caller is,
        what they want, what has already been done, and what is outstanding.
        """
        return _run(ctx, "escalate_to_human", {"reason": reason, "summary": summary})

    return agent
