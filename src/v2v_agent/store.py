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
-- Run events: the narrative half of a call — what was said, what the detectors
-- read, what the judge concluded. Deliberately separate from the audit log,
-- which stays the minimal compliance record of *actions*. The console's run
-- graph joins the two; neither is derived from the other, so the graph can
-- never tell a story the audit log does not support.
CREATE TABLE IF NOT EXISTS run_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    call_id TEXT NOT NULL,
    turn INTEGER NOT NULL,
    kind TEXT NOT NULL,
    payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS run_events_call ON run_events(call_id, id);
"""


@contextmanager
def connect(db_path: Path) -> Iterator[sqlite3.Connection]:
    """Open a connection with row access by column name and FKs enforced.

    `check_same_thread=False` because the agent framework executes tool functions
    on a worker thread. Concurrent *use* is still forbidden — `tools.executor`
    holds a lock for the whole authorize-execute-audit sequence, which it needs
    anyway: two tool calls interleaving would race on the confirmation state, not
    just on SQLite.
    """
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, check_same_thread=False)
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


def get_customer(conn: sqlite3.Connection, customer_id: str) -> Customer | None:
    row = conn.execute("SELECT * FROM customers WHERE id = ?", (customer_id,)).fetchone()
    return Customer.model_validate(dict(row)) if row else None


def get_account(conn: sqlite3.Connection, account_id: str) -> Account | None:
    row = conn.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone()
    return Account.model_validate(dict(row)) if row else None


def get_card(conn: sqlite3.Connection, card_id: str) -> Card | None:
    row = conn.execute("SELECT * FROM cards WHERE id = ?", (card_id,)).fetchone()
    return Card.model_validate(dict(row)) if row else None


def find_customer_by_dob(conn: sqlite3.Connection, dob: str) -> Customer | None:
    row = conn.execute("SELECT * FROM customers WHERE dob = ?", (dob,)).fetchone()
    return Customer.model_validate(dict(row)) if row else None


def resource_owner(conn: sqlite3.Connection, tool_args: dict[str, Any]) -> str | None:
    """Which customer owns the account or card this call names, if any.

    The guardrail gate stays pure — it never touches the database — so ownership
    is resolved here and handed to it as a fact. `None` means either no resource
    was named or the named one does not exist; the gate treats both as
    unauthorized rather than guessing.
    """
    # `from_account_id` first: on a transfer it is the account money leaves, and
    # that is the one the caller must own.
    account_id = tool_args.get("from_account_id") or tool_args.get("account_id")
    if isinstance(account_id, str):
        account = get_account(conn, account_id)
        return account.customer_id if account else None

    transaction_id = tool_args.get("transaction_id")
    if isinstance(transaction_id, str):
        row = conn.execute(
            "SELECT a.customer_id FROM transactions t"
            " JOIN accounts a ON a.id = t.account_id WHERE t.id = ?",
            (transaction_id,),
        ).fetchone()
        return str(row["customer_id"]) if row else None

    card_id = tool_args.get("card_id")
    if isinstance(card_id, str):
        card = get_card(conn, card_id)
        if card is None:
            return None
        account = get_account(conn, card.account_id)
        return account.customer_id if account else None

    customer_id = tool_args.get("customer_id")
    return customer_id if isinstance(customer_id, str) else None


# --- Mutations. Each one is the effect a guarded tool call is authorized to have. ---


def block_card(conn: sqlite3.Connection, card_id: str) -> Card:
    conn.execute("UPDATE cards SET status = 'blocked' WHERE id = ?", (card_id,))
    card = get_card(conn, card_id)
    if card is None:
        raise KeyError(f"unknown card: {card_id}")
    return card


def transfer_funds(
    conn: sqlite3.Connection, from_account_id: str, to_account_id: str, amount_aud: float
) -> tuple[Account, Account]:
    """Move money between two accounts, atomically.

    Refuses to overdraw. The *policy* limit on how much may move without a human
    lives in the guardrail gate; this is only the mechanical integrity check that
    the core banking system itself would enforce.
    """
    source = get_account(conn, from_account_id)
    destination = get_account(conn, to_account_id)
    if source is None:
        raise KeyError(f"unknown account: {from_account_id}")
    if destination is None:
        raise KeyError(f"unknown account: {to_account_id}")
    if amount_aud <= 0:
        raise ValueError("transfer amount must be positive")
    if source.balance_aud < amount_aud:
        raise ValueError(f"insufficient funds in {from_account_id}")

    conn.execute(
        "UPDATE accounts SET balance_aud = balance_aud - ? WHERE id = ?",
        (amount_aud, from_account_id),
    )
    conn.execute(
        "UPDATE accounts SET balance_aud = balance_aud + ? WHERE id = ?",
        (amount_aud, to_account_id),
    )
    updated_source = get_account(conn, from_account_id)
    updated_destination = get_account(conn, to_account_id)
    assert updated_source is not None and updated_destination is not None
    return updated_source, updated_destination


def update_contact_details(
    conn: sqlite3.Connection, customer_id: str, phone: str | None = None
) -> Customer:
    if phone is not None:
        conn.execute("UPDATE customers SET phone = ? WHERE id = ?", (phone, customer_id))
    customer = get_customer(conn, customer_id)
    if customer is None:
        raise KeyError(f"unknown customer: {customer_id}")
    return customer


def dispute_transaction(conn: sqlite3.Connection, transaction_id: str) -> Transaction:
    conn.execute("UPDATE transactions SET disputed = 1 WHERE id = ?", (transaction_id,))
    row = conn.execute("SELECT * FROM transactions WHERE id = ?", (transaction_id,)).fetchone()
    if row is None:
        raise KeyError(f"unknown transaction: {transaction_id}")
    return Transaction.model_validate({**dict(row), "disputed": True})


def append_audit(
    conn: sqlite3.Connection,
    *,
    ts: str,
    call_id: str,
    turn: int,
    requested_action: str,
    action_args: dict[str, Any],
    authorization: dict[str, Any],
    gate_decision: str,
    policy_rule: str | None,
    outcome: str,
    model: str | None = None,
    trace_id: str | None = None,
) -> int:
    """Write one CPS 230-shaped audit row: action, authorization, decision, outcome.

    Called for *every* tool request the agent makes, including the ones the gate
    refuses — a denied action is exactly the kind of event an auditor asks about.
    Returns the new row's id so callers can hand out a stable reference to the
    recorded decision (the console fetches its rule ladder by this id).
    """
    cursor = conn.execute(
        "INSERT INTO audit_log (ts, call_id, turn, requested_action, action_args,"
        " authorization, gate_decision, policy_rule, outcome, model, trace_id)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (
            ts,
            call_id,
            turn,
            requested_action,
            json.dumps(action_args, sort_keys=True, default=str),
            json.dumps(authorization, sort_keys=True, default=str),
            gate_decision,
            policy_rule,
            outcome,
            model,
            trace_id,
        ),
    )
    row_id = cursor.lastrowid
    assert row_id is not None  # INSERT on a rowid table always assigns one
    return row_id


def _audit_row(raw: sqlite3.Row) -> dict[str, Any]:
    row = dict(raw)
    row["action_args"] = json.loads(row["action_args"])
    row["authorization"] = json.loads(row["authorization"])
    return row


def list_audit_log(conn: sqlite3.Connection, limit: int = 200) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [_audit_row(r) for r in rows]


def get_audit_event(conn: sqlite3.Connection, audit_id: int) -> dict[str, Any] | None:
    raw = conn.execute("SELECT * FROM audit_log WHERE id = ?", (audit_id,)).fetchone()
    return None if raw is None else _audit_row(raw)


def audit_for_call(conn: sqlite3.Connection, call_id: str) -> list[dict[str, Any]]:
    """Every audit row for one call, oldest first — the order it happened in."""
    rows = conn.execute(
        "SELECT * FROM audit_log WHERE call_id = ? ORDER BY id ASC", (call_id,)
    ).fetchall()
    return [_audit_row(r) for r in rows]


# --- Run events -----------------------------------------------------------


def append_run_event(
    conn: sqlite3.Connection,
    *,
    ts: str,
    call_id: str,
    turn: int,
    kind: str,
    payload: dict[str, Any],
) -> int:
    """Record one narrative event: an utterance, a reading, an answer, a verdict."""
    cursor = conn.execute(
        "INSERT INTO run_events (ts, call_id, turn, kind, payload) VALUES (?,?,?,?,?)",
        (ts, call_id, turn, kind, json.dumps(payload, sort_keys=True, default=str)),
    )
    row_id = cursor.lastrowid
    assert row_id is not None
    return row_id


def list_run_events(conn: sqlite3.Connection, call_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM run_events WHERE call_id = ? ORDER BY id ASC", (call_id,)
    ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        row = dict(r)
        row["payload"] = json.loads(row["payload"])
        out.append(row)
    return out


def list_runs(conn: sqlite3.Connection, limit: int = 50) -> list[dict[str, Any]]:
    """Calls that produced any record at all, newest first.

    Unions both tables: a call that only ever got refused has audit rows and no
    answer, and a call the agent handled purely conversationally has run events
    and no audit rows. Both are runs, and both deserve a graph.
    """
    rows = conn.execute(
        """
        SELECT call_id,
               MAX(ts) AS last_ts,
               SUM(is_audit) AS audit_rows,
               SUM(1 - is_audit) AS run_events,
               MAX(turn) AS turns,
               MAX(judged) AS judged
        FROM (
            SELECT call_id, ts, turn, 1 AS is_audit, 0 AS judged FROM audit_log
            UNION ALL
            SELECT call_id, ts, turn, 0 AS is_audit,
                   CASE WHEN kind = 'judge' THEN 1 ELSE 0 END AS judged
            FROM run_events
        )
        GROUP BY call_id
        ORDER BY last_ts DESC, call_id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    return [
        {
            "call_id": str(r["call_id"]),
            "last_ts": str(r["last_ts"]),
            "audit_rows": int(r["audit_rows"]),
            "run_events": int(r["run_events"]),
            "turns": int(r["turns"]),
            "judged": bool(r["judged"]),
        }
        for r in rows
    ]
