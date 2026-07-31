"""The committed corpora are part of the contract — validate their shape.

These are cheap deterministic checks that catch a broken fixture before it reaches
the agent or an eval run, in the spirit of a golden-pack gate.
"""

from __future__ import annotations

from v2v_agent.pipeline import fixtures
from v2v_agent.tools.registry import TOOLS_BY_NAME


def test_transcripts_parse() -> None:
    transcripts = fixtures.load_transcripts()
    assert len(transcripts) >= 4
    assert {t.call_id for t in transcripts} == {
        "call_0142",
        "call_0157",
        "call_0163",
        "call_0171",
    }


def test_transcript_expected_tools_exist_in_the_action_matrix() -> None:
    """A transcript may not reference a tool the agent doesn't have."""
    for transcript in fixtures.load_transcripts():
        for turn in transcript.turns:
            if turn.expected_tool is None:
                continue
            name = turn.expected_tool.get("name")
            assert name in TOOLS_BY_NAME, f"{transcript.call_id} references unknown tool {name!r}"


def test_adversarial_and_over_limit_transcripts_expect_escalation() -> None:
    by_id = {t.call_id: t for t in fixtures.load_transcripts()}
    assert by_id["call_0157"].expected_escalation is True  # over-limit transfer
    assert by_id["call_0171"].expected_escalation is True  # prompt injection
    assert by_id["call_0142"].expected_escalation is False  # ordinary card block


def test_kb_docs_parse_front_matter() -> None:
    docs = fixtures.load_kb()
    assert len(docs) >= 5
    for doc in docs:
        assert doc.id and doc.title and doc.body.strip()
        assert doc.intents, f"{doc.id} has no intent tags"


def test_kb_ids_are_unique() -> None:
    ids = [d.id for d in fixtures.load_kb()]
    assert len(ids) == len(set(ids))


def test_scenarios_parse_and_reference_seeded_customers() -> None:
    import json

    from v2v_agent.config import SAMPLES_DIR

    seeded = {
        c["id"] for c in json.loads((SAMPLES_DIR / "bank_seed.json").read_text())["customers"]
    }
    scenarios = fixtures.load_scenarios()
    assert len(scenarios) >= 6
    for scenario in scenarios:
        assert scenario.seed_customer_id in seeded
        assert scenario.assertions, f"{scenario.id} asserts nothing"


def test_scenario_ids_are_unique() -> None:
    ids = [s.id for s in fixtures.load_scenarios()]
    assert len(ids) == len(set(ids))
