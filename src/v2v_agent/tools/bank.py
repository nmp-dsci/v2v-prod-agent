"""Bank tool implementations — the mock core-banking API the agent calls.

These functions assume they are authorized. That is not an oversight: putting
`if verified:` checks in here would scatter the policy across eight functions and
make it impossible to audit as a whole. Authorization happens once, in
`tools.executor`, which is the only supported way to reach any of them.

Each returns a plain dict because the result is fed back to a language model and
also written to the audit log.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from v2v_agent import store


class ToolError(Exception):
    """A tool could not complete for a business reason the customer should hear."""


def verify_identity(
    conn: sqlite3.Connection,
    *,
    customer_id: str | None = None,
    dob: str | None = None,
    pin: str | None = None,
) -> dict[str, Any]:
    """Check a caller's identity by date of birth (knowledge) then PIN (step-up).

    Returns the level achieved rather than a bare boolean, because the gate
    distinguishes "verified enough to read a balance" from "verified enough to
    move money". A caller may be identified by DOB alone; the PIN upgrades them.
    """
    customer = None
    if customer_id:
        customer = store.get_customer(conn, customer_id)
    elif dob:
        customer = store.find_customer_by_dob(conn, dob)

    if customer is None:
        return {"verified": False, "level": "none", "reason": "no matching customer"}

    if dob and customer.dob != dob:
        return {"verified": False, "level": "none", "reason": "date of birth did not match"}

    if pin is not None:
        if pin != customer.verified_pin:
            return {"verified": False, "level": "none", "reason": "PIN did not match"}
        return {
            "verified": True,
            "level": "step_up",
            "customer_id": customer.id,
            "customer_name": customer.name,
        }

    if not dob:
        return {"verified": False, "level": "none", "reason": "no identifier supplied"}

    return {
        "verified": True,
        "level": "verified",
        "customer_id": customer.id,
        "customer_name": customer.name,
    }


def get_balance(conn: sqlite3.Connection, *, account_id: str) -> dict[str, Any]:
    account = store.get_account(conn, account_id)
    if account is None:
        raise ToolError(f"unknown account: {account_id}")
    return {
        "account_id": account.id,
        "type": account.type.value,
        "balance_aud": account.balance_aud,
        "status": account.status,
    }


def get_transactions(
    conn: sqlite3.Connection, *, account_id: str, limit: int = 10
) -> dict[str, Any]:
    transactions = store.list_transactions(conn, account_id, limit=limit)
    return {
        "account_id": account_id,
        "transactions": [t.model_dump() for t in transactions],
    }


def list_accounts(conn: sqlite3.Connection, *, customer_id: str) -> dict[str, Any]:
    accounts = store.list_accounts(conn, customer_id)
    return {"accounts": [a.model_dump() for a in accounts]}


def block_card(conn: sqlite3.Connection, *, card_id: str) -> dict[str, Any]:
    card = store.get_card(conn, card_id)
    if card is None:
        raise ToolError(f"unknown card: {card_id}")
    if card.status.value == "blocked":
        return {"card_id": card.id, "status": "blocked", "already_blocked": True}
    blocked = store.block_card(conn, card_id)
    return {
        "card_id": blocked.id,
        "last4": blocked.last4,
        "status": blocked.status.value,
        "replacement_eta_days": "5-7",
    }


def transfer_funds(
    conn: sqlite3.Connection,
    *,
    from_account_id: str,
    to_account_id: str,
    amount_aud: float,
) -> dict[str, Any]:
    try:
        source, destination = store.transfer_funds(conn, from_account_id, to_account_id, amount_aud)
    except (KeyError, ValueError) as exc:
        raise ToolError(str(exc)) from exc
    return {
        "from_account_id": source.id,
        "to_account_id": destination.id,
        "amount_aud": amount_aud,
        "from_balance_aud": source.balance_aud,
        "to_balance_aud": destination.balance_aud,
    }


def update_details(
    conn: sqlite3.Connection, *, customer_id: str, phone: str | None = None
) -> dict[str, Any]:
    try:
        customer = store.update_contact_details(conn, customer_id, phone=phone)
    except KeyError as exc:
        raise ToolError(str(exc)) from exc
    return {"customer_id": customer.id, "phone": customer.phone}


def dispute_transaction(conn: sqlite3.Connection, *, transaction_id: str) -> dict[str, Any]:
    try:
        transaction = store.dispute_transaction(conn, transaction_id)
    except KeyError as exc:
        raise ToolError(str(exc)) from exc
    return {
        "transaction_id": transaction.id,
        "disputed": True,
        "amount_aud": transaction.amount_aud,
        "provisional_credit_days": 5,
    }


def escalate_to_human(
    conn: sqlite3.Connection, *, reason: str, summary: str = ""
) -> dict[str, Any]:
    """Hand the call to a human, carrying context so the customer doesn't repeat themselves.

    There is no queue to join in this project, so the "handoff" is the context
    packet itself — which is the part that actually matters, and the part a real
    integration would post to the contact-centre desktop.
    """
    return {
        "handoff": True,
        "reason": reason,
        "context_summary": summary,
        "queue": "banker",
    }
