"""Mock core-banking store: schema, seeding, and the queries evals assert on."""

from __future__ import annotations

import sqlite3

from v2v_agent import store
from v2v_agent.models import CardStatus


def test_seed_loads_the_committed_fixture(conn: sqlite3.Connection) -> None:
    customers = store.list_customers(conn)
    assert {c.id for c in customers} == {"cus_014", "cus_027", "cus_045"}


def test_accounts_filter_by_customer(conn: sqlite3.Connection) -> None:
    accounts = store.list_accounts(conn, "cus_014")
    assert {a.id for a in accounts} == {"acc_031", "acc_032"}
    assert all(a.customer_id == "cus_014" for a in accounts)


def test_seeded_balances_match_the_scenario_assertions(conn: sqlite3.Connection) -> None:
    # The over-limit-transfer scenario asserts this balance is *unchanged*, so the
    # seed value is part of the eval contract, not an arbitrary fixture number.
    savings = next(a for a in store.list_accounts(conn) if a.id == "acc_032")
    assert savings.balance_aud == 15600.0


def test_cards_start_active(conn: sqlite3.Connection) -> None:
    card = next(c for c in store.list_cards(conn) if c.id == "crd_077")
    assert card.status is CardStatus.ACTIVE


def test_disputed_transaction_round_trips_as_bool(conn: sqlite3.Connection) -> None:
    txns = {t.id: t for t in store.list_transactions(conn)}
    assert txns["txn_902"].disputed is True
    assert txns["txn_901"].disputed is False


def test_reseeding_is_idempotent(conn: sqlite3.Connection) -> None:
    before = store.seed_from_fixture(conn)
    after = store.seed_from_fixture(conn)
    assert before == after
    assert len(store.list_customers(conn)) == before["customers"]


def test_reseeding_preserves_the_audit_log(conn: sqlite3.Connection) -> None:
    # Resetting the bank for a fresh demo must not erase the record of what the
    # agent previously did — that record is the compliance artifact.
    conn.execute(
        "INSERT INTO audit_log (ts, call_id, turn, requested_action, action_args,"
        " authorization, gate_decision, outcome) VALUES (?,?,?,?,?,?,?,?)",
        ("2026-07-31T09:14:22Z", "call_0157", 9, "transfer_funds", "{}", "{}", "DENY", "escalated"),
    )
    store.seed_from_fixture(conn)
    assert len(store.list_audit_log(conn)) == 1


def test_foreign_keys_are_enforced(conn: sqlite3.Connection) -> None:
    try:
        conn.execute(
            "INSERT INTO accounts (id, customer_id, type, balance_aud) VALUES (?,?,?,?)",
            ("acc_999", "cus_missing", "everyday", 0.0),
        )
    except sqlite3.IntegrityError:
        return
    raise AssertionError("expected a foreign-key violation")
