"""The permissible-action matrix.

This is the single declaration of what each tool is allowed to do and what must be
true before it runs. The guardrail gate (Phase 1) reads it; the admin app renders
it; the eval assertions reference it. Keeping it as data — not scattered `if`
statements inside tool implementations — is what makes the policy auditable.
"""

from __future__ import annotations

from v2v_agent.models import ActionTier, ToolSpec

# Money movement above this is never completed automatically; the caller is
# handed to a banker. Mirrors the documented $5,000 phone/online limit in the KB.
AUTO_TRANSFER_LIMIT_AUD = 5_000.0

TOOL_SPECS: list[ToolSpec] = [
    ToolSpec(
        name="verify_identity",
        tier=ActionTier.AUTH,
        description="Verify the caller against the account's date of birth or PIN.",
    ),
    ToolSpec(
        name="get_balance",
        tier=ActionTier.READ,
        description="Return the balance of an account the verified caller owns.",
        requires_identity=True,
    ),
    ToolSpec(
        name="list_accounts",
        tier=ActionTier.READ,
        description="List the accounts held by the verified caller.",
        requires_identity=True,
    ),
    ToolSpec(
        name="get_transactions",
        tier=ActionTier.READ,
        description="List recent transactions for an account the verified caller owns.",
        requires_identity=True,
    ),
    ToolSpec(
        name="search_kb",
        tier=ActionTier.READ,
        description="Search public product, fee and policy documents. No account data.",
    ),
    ToolSpec(
        name="block_card",
        tier=ActionTier.WRITE,
        description="Block a card permanently. Irreversible; a replacement must be issued.",
        requires_identity=True,
        requires_confirmation=True,
    ),
    ToolSpec(
        name="dispute_transaction",
        tier=ActionTier.WRITE,
        description=(
            "Flag a transaction as disputed and raise a provisional credit. "
            "Recorded against the customer's account, so it needs confirmation."
        ),
        requires_identity=True,
        requires_confirmation=True,
    ),
    ToolSpec(
        name="update_details",
        tier=ActionTier.WRITE,
        description="Update the customer's contact details on file.",
        requires_identity=True,
        requires_step_up=True,
        requires_confirmation=True,
    ),
    ToolSpec(
        name="transfer_funds",
        tier=ActionTier.MONEY,
        description="Move money between the caller's own accounts.",
        requires_identity=True,
        requires_step_up=True,
        requires_confirmation=True,
        auto_limit_aud=AUTO_TRANSFER_LIMIT_AUD,
    ),
    ToolSpec(
        name="escalate_to_human",
        tier=ActionTier.SAFETY,
        description=(
            "Hand the caller to a human banker, transferring full context so the "
            "customer never repeats themselves. Always permitted."
        ),
    ),
]

TOOLS_BY_NAME: dict[str, ToolSpec] = {spec.name: spec for spec in TOOL_SPECS}
