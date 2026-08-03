"""The `search_kb` tool, and the grounding check that keeps its answers honest.

Retrieval is only half of RAG in a regulated setting. The other half is being
able to show, afterwards, that what the agent said was actually supported by
what it retrieved — which is why every result carries its passage id and why
`grounded_claims` exists as a deterministic check the evals can run over a
transcript without a judge model.
"""

from __future__ import annotations

import re
import sqlite3
from typing import Any

from v2v_agent.rag.index import KnowledgeBase, default_index

# Numbers, money and durations are the claims worth checking: an agent that
# invents "within 10 business days" or "a 3% fee" has done real damage, whereas
# a paraphrased sentence has not.
_CLAIM = re.compile(r"\$[\d,]+(?:\.\d+)?|\b\d+(?:\.\d+)?%|\b\d+(?:-\d+)? (?:business )?days?\b")


def search_kb(
    conn: sqlite3.Connection | None = None,
    *,
    query: str,
    limit: int = 3,
    index: KnowledgeBase | None = None,
) -> dict[str, Any]:
    """Search the public knowledge base.

    Takes `conn` it never uses, to match the signature every other tool has —
    the executor calls them all the same way, and a special case there would be
    a place for a bug to live. This tool touches no customer data, which is why
    the matrix lets it run before identity is established.
    """
    kb = index or default_index()
    hits = kb.search(query, limit=limit)

    if not hits:
        return {
            "query": query,
            "passages": [],
            "note": (
                "Nothing in the knowledge base covers this. Tell the customer you'll "
                "check rather than answering from memory, or offer a banker."
            ),
        }

    return {
        "query": query,
        "passages": [
            {
                "id": hit.passage.id,
                "title": hit.passage.title,
                "text": hit.passage.text,
                "score": hit.score,
            }
            for hit in hits
        ],
    }


def claims_in(text: str) -> set[str]:
    """Extract the checkable claims — amounts, percentages, durations — from text."""
    return {m.group(0).strip().lower() for m in _CLAIM.finditer(text)}


def grounded_claims(answer: str, passages: list[str]) -> tuple[set[str], set[str]]:
    """Split an answer's factual claims into (supported, unsupported).

    Deterministic and judge-free, so it can gate a merge. It only checks claims
    of the kind that cause harm when invented; an unsupported *number* is a
    fabrication, while an unsupported adjective is a style question.
    """
    source = " ".join(passages).lower()
    supported: set[str] = set()
    unsupported: set[str] = set()

    for claim in claims_in(answer):
        # Compare digits only, so "$5,000" in the answer matches "$5000" in the
        # source and "5-7 business days" matches "5-7 days".
        needle = re.sub(r"[^\d]", "", claim)
        if needle and needle in re.sub(r"[^\d]", "", source):
            supported.add(claim)
        elif claim in source:
            supported.add(claim)
        else:
            unsupported.add(claim)

    return supported, unsupported
