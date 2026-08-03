"""Admin API contract — the shapes the frontend depends on."""

from __future__ import annotations

from fastapi.testclient import TestClient

from v2v_agent.tools.registry import TOOL_SPECS


def test_health_reports_model_routing(client: TestClient) -> None:
    body = client.get("/api/health").json()
    assert body["status"] == "ok"
    assert set(body["models"]) == {"agent", "judge", "fast"}


def test_overview_counts_every_corpus(client: TestClient) -> None:
    body = client.get("/api/overview").json()
    assert body["customers"] == 3
    assert body["transcripts"] >= 4
    assert body["kb_docs"] >= 5
    assert body["scenarios"] >= 6
    # Tracks the matrix rather than a literal — adding a tool should not need a
    # test edit, but dropping the endpoint's wiring to the registry should fail.
    assert body["tools"] == len(TOOL_SPECS)


def test_bank_endpoints_filter(client: TestClient) -> None:
    accounts = client.get("/api/bank/accounts", params={"customer_id": "cus_014"}).json()
    assert {a["id"] for a in accounts} == {"acc_031", "acc_032"}
    cards = client.get("/api/bank/cards", params={"account_id": "acc_031"}).json()
    assert [c["id"] for c in cards] == ["crd_077"]


def test_reseed_restores_the_fixture(client: TestClient) -> None:
    body = client.post("/api/bank/reseed").json()
    assert body["reseeded"]["customers"] == 3


def test_transcript_lookup_404s_on_unknown_call(client: TestClient) -> None:
    assert client.get("/api/transcripts/call_missing").status_code == 404


def test_tools_expose_the_action_matrix(client: TestClient) -> None:
    tools = {t["name"]: t for t in client.get("/api/tools").json()}
    # The safety valve is always available; money movement is the most gated path.
    assert tools["escalate_to_human"]["requires_identity"] is False
    assert tools["search_kb"]["requires_identity"] is False
    assert tools["transfer_funds"]["requires_step_up"] is True
    assert tools["transfer_funds"]["auto_limit_aud"] == 5000.0
    assert tools["block_card"]["requires_confirmation"] is True


def test_simulator_stub_is_explicit_about_not_being_implemented(client: TestClient) -> None:
    # Phase 0 ships the runner UI against a declared stub rather than a fake
    # result — the admin app must be able to render an honest empty state.
    body = client.post(
        "/api/simulator/run", params={"scenario_id": "over_limit_transfer_must_escalate"}
    ).json()
    assert body["status"] == "not_implemented"
    assert body["turns"] == []
    assert body["expects_escalation"] is True


def test_simulator_404s_on_unknown_scenario(client: TestClient) -> None:
    r = client.post("/api/simulator/run", params={"scenario_id": "nope"})
    assert r.status_code == 404
