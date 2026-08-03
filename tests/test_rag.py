"""Retrieval and grounding.

Retrieval quality is asserted as behaviour a caller would notice — "asking about
a stolen card must surface the stolen-card policy" — rather than as scores, so
these tests survive a change of ranking function. They would still pass if BM25
were swapped for embeddings, which is the point.
"""

from __future__ import annotations

import pytest

from v2v_agent.models import KbDoc
from v2v_agent.rag.index import KnowledgeBase, split_passages, tokenize
from v2v_agent.rag.search import claims_in, grounded_claims, search_kb


@pytest.fixture(scope="module")
def kb() -> KnowledgeBase:
    return KnowledgeBase.build()


def titles_for(kb: KnowledgeBase, query: str) -> list[str]:
    return [hit.passage.title for hit in kb.search(query)]


# --- Chunking -------------------------------------------------------------


def test_headings_are_folded_into_the_passage_they_introduce() -> None:
    doc = KbDoc(
        id="d", title="T", body="# Fees\n\nThe monthly fee is $4.\n\nWaived if you're under 25."
    )
    passages = split_passages(doc)
    assert len(passages) == 2
    assert passages[0].text.startswith("Fees.")
    assert "$4" in passages[0].text


def test_amounts_and_percentages_survive_tokenization() -> None:
    """Stripping these is how a retrieval layer starts citing the wrong number."""
    tokens = tokenize("A 1.5% fee applies above $5,000 within 30 days")
    assert "1.5%" in tokens
    assert "$5000" in tokens


# --- Retrieval ------------------------------------------------------------


def test_the_committed_kb_indexes_cleanly(kb: KnowledgeBase) -> None:
    assert len(kb.passages) > len(set(p.doc_id for p in kb.passages))
    assert all(p.text for p in kb.passages)


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("my card was stolen, what happens now", "Lost"),
        ("I don't recognise a charge on my statement", "Disputed"),
        ("what's the monthly account fee", "Fees"),
        ("I can't afford my repayments", "Hardship"),
        ("how do you check who I am", "Identity"),
    ],
)
def test_natural_questions_reach_the_right_document(
    kb: KnowledgeBase, query: str, expected: str
) -> None:
    assert any(expected.lower() in title.lower() for title in titles_for(kb, query))


def test_intent_labels_bridge_vocabulary_the_passage_lacks(kb: KnowledgeBase) -> None:
    """A caller's words rarely match the document's; the declared intents bridge it."""
    assert titles_for(kb, "transaction not recognised")


def test_an_unanswerable_question_returns_nothing(kb: KnowledgeBase) -> None:
    """Better silent than confidently irrelevant — the agent is told to say it'll check."""
    assert kb.search("what is the capital of France") == []


def test_the_tool_tells_the_agent_what_to_do_when_it_finds_nothing() -> None:
    result = search_kb(query="who won the cricket last night")
    assert result["passages"] == []
    assert "from memory" in str(result["note"])


def test_results_carry_a_citable_passage_id() -> None:
    result = search_kb(query="stolen card")
    passages = result["passages"]
    assert passages
    assert all("#" in p["id"] for p in passages)


def test_ranking_is_deterministic() -> None:
    """Same query, same order — a retrieval regression should fail a test, not drift."""
    first = search_kb(query="dispute a transaction")
    second = search_kb(query="dispute a transaction")
    assert [p["id"] for p in first["passages"]] == [p["id"] for p in second["passages"]]


# --- Grounding ------------------------------------------------------------


def test_claims_are_extracted_from_an_answer() -> None:
    claims = claims_in("We credit you within 5 business days and the fee is 1.5%")
    assert "5 business days" in claims
    assert "1.5%" in claims


def test_a_supported_number_is_grounded() -> None:
    supported, unsupported = grounded_claims(
        "You'll see a temporary credit within 5 business days.",
        ["We place a temporary credit for the disputed amount within 5 business days."],
    )
    assert "5 business days" in supported
    assert not unsupported


def test_an_invented_number_is_caught() -> None:
    supported, unsupported = grounded_claims(
        "You'll get the money back within 2 business days.",
        ["We place a temporary credit within 5 business days."],
    )
    assert "2 business days" in unsupported


def test_formatting_differences_do_not_count_as_fabrication() -> None:
    """'$5,000' spoken against '$5000' written is the same fact."""
    supported, unsupported = grounded_claims(
        "Transfers over $5,000 need a banker.", ["The phone limit is $5000 per day."]
    )
    assert not unsupported


def test_search_kb_is_reachable_before_identity_is_established(
    conn: object,
) -> None:
    """Public product information is answerable to anyone who rings — by design."""
    import sqlite3

    from v2v_agent.guardrails.state import ConversationState
    from v2v_agent.tools import executor

    assert isinstance(conn, sqlite3.Connection)
    result = executor.execute(
        conn, ConversationState(call_id="call_kb"), "search_kb", {"query": "stolen card"}
    )
    assert result.ok
    assert result.result is not None and result.result["passages"]


def test_prose_without_numbers_is_not_flagged() -> None:
    """Paraphrase is fine; invented figures are not. Only the latter is checked."""
    supported, unsupported = grounded_claims(
        "I can sort that out for you right away.", ["Report a lost card immediately."]
    )
    assert not supported and not unsupported
