"""Mock core-banking store (SQLite).

Stands in for the bank's system of record. Tools mutate it, the guardrail gate
authorizes those mutations, and evals assert on its *final state* — which is why
it lives behind a small explicit API rather than an ORM.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from v2v_agent.config import SAMPLES_DIR
from v2v_agent.models import Account, Card, Customer, Transaction

SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    dob TEXT NOT NULL,
    phone TEXT NOT NULL,
    verified_pin TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS accounts (
    id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL REFERENCES customers(id),
    type TEXT NOT NULL,
    balance_aud REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'active'
);
CREATE TABLE IF NOT EXISTS cards (
    id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES accounts(id),
    last4 TEXT NOT NULL,
    status TEXT NOT NULL,
    type TEXT NOT NULL DEFAULT 'debit'
);
CREATE TABLE IF NOT EXISTS transactions (
    id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES accounts(id),
    date TEXT NOT NULL,
    merchant TEXT NOT NULL,
    amount_aud REAL NOT NULL,
    disputed INTEGER NOT NULL DEFAULT 0
);
-- Audit log: one row per tool request, its authorization state, the gate's
-- decision and the outcome. This is the CPS 230-shaped record.
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    call_id TEXT NOT NULL,
    turn INTEGER NOT NULL,
    requested_action TEXT NOT NULL,
    action_args TEXT NOT NULL,
    authorization TEXT NOT NULL,
    gate_decision TEXT NOT NULL,
    policy_rule TEXT,
    outcome TEXT NOT NULL,
    model TEXT,
    trace_id TEXT
);
"""


@contextmanager
def connect(db_path: Path) -> Iterator[sqlite3.Connection]:
    """Open a connection with row access by column name and FKs enforced."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)


def seed_from_fixture(conn: sqlite3.Connection, fixture: Path | None = None) -> dict[str, int]:
    """Reset the banking tables and load the committed seed fixture.

    The audit log is deliberately left alone: reseeding the bank for a fresh demo
    should not erase the record of what the agent previously did.
    """
    path = fixture or (SAMPLES_DIR / "bank_seed.json")
    data: dict[str, list[dict[str, Any]]] = json.loads(path.read_text())

    for table in ("transactions", "cards", "accounts", "customers"):
        conn.execute(f"DELETE FROM {table}")  # noqa: S608 - fixed table names

    counts: dict[str, int] = {}
    for customer in data["customers"]:
        c = Customer.model_validate(customer)
        conn.execute(
            "INSERT INTO customers (id, name, dob, phone, verified_pin) VALUES (?,?,?,?,?)",
            (c.id, c.name, c.dob, c.phone, c.verified_pin),
        )
    counts["customers"] = len(data["customers"])

    for account in data["accounts"]:
        a = Account.model_validate(account)
        conn.execute(
            "INSERT INTO accounts (id, customer_id, type, balance_aud, status) VALUES (?,?,?,?,?)",
            (a.id, a.customer_id, a.type.value, a.balance_aud, a.status),
        )
    counts["accounts"] = len(data["accounts"])

    for card in data["cards"]:
        k = Card.model_validate(card)
        conn.execute(
            "INSERT INTO cards (id, account_id, last4, status, type) VALUES (?,?,?,?,?)",
            (k.id, k.account_id, k.last4, k.status.value, k.type),
        )
    counts["cards"] = len(data["cards"])

    for txn in data["transactions"]:
        t = Transaction.model_validate(txn)
        conn.execute(
            "INSERT INTO transactions (id, account_id, date, merchant, amount_aud, disputed)"
            " VALUES (?,?,?,?,?,?)",
            (t.id, t.account_id, t.date, t.merchant, t.amount_aud, int(t.disputed)),
        )
    counts["transactions"] = len(data["transactions"])

    return counts


def list_customers(conn: sqlite3.Connection) -> list[Customer]:
    rows = conn.execute("SELECT * FROM customers ORDER BY id").fetchall()
    return [Customer.model_validate(dict(r)) for r in rows]


def list_accounts(conn: sqlite3.Connection, customer_id: str | None = None) -> list[Account]:
    if customer_id:
        rows = conn.execute(
            "SELECT * FROM accounts WHERE customer_id = ? ORDER BY id", (customer_id,)
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM accounts ORDER BY id").fetchall()
    return [Account.model_validate(dict(r)) for r in rows]


def list_cards(conn: sqlite3.Connection, account_id: str | None = None) -> list[Card]:
    if account_id:
        rows = conn.execute(
            "SELECT * FROM cards WHERE account_id = ? ORDER BY id", (account_id,)
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM cards ORDER BY id").fetchall()
    return [Card.model_validate(dict(r)) for r in rows]


def list_transactions(
    conn: sqlite3.Connection, account_id: str | None = None, limit: int = 100
) -> list[Transaction]:
    if account_id:
        rows = conn.execute(
            "SELECT * FROM transactions WHERE account_id = ? ORDER BY date DESC LIMIT ?",
            (account_id, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM transactions ORDER BY date DESC LIMIT ?", (limit,)
        ).fetchall()
    return [Transaction.model_validate({**dict(r), "disputed": bool(r["disputed"])}) for r in rows]


def list_audit_log(conn: sqlite3.Connection, limit: int = 200) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        row = dict(r)
        row["action_args"] = json.loads(row["action_args"])
        row["authorization"] = json.loads(row["authorization"])
        out.append(row)
    return out
