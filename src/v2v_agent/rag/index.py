"""Knowledge-base ingestion and retrieval.

Two design choices worth defending.

**Passage-level chunking, not document-level.** The KB documents each cover a
whole topic, and a voice agent that retrieves a whole document will either read
out a paragraph the caller did not ask for or paraphrase it from memory —
which is where fabricated fee amounts come from. Chunks are paragraphs, kept
whole, carrying their document's title and intents so a retrieved passage is
still attributable.

**BM25 over embeddings.** The corpus is small, fixed, and full of exact terms
that matter — "$5,000", "30 days", "1.5%". Lexical scoring finds those reliably,
needs no model, no index build step, and no dependency, and it is deterministic,
so a retrieval regression shows up as a failing test rather than as drift. The
interface below is the part that matters; swapping in a vector store later means
reimplementing `search()`, and nothing above it changes.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache

from v2v_agent.models import KbDoc
from v2v_agent.pipeline import fixtures

# BM25 parameters. k1 controls term-frequency saturation, b the length
# normalisation; these are the standard defaults and the corpus is too small to
# justify tuning them.
K1 = 1.5
B = 0.75

_TOKEN = re.compile(r"[a-z0-9$%.]+")

# Spoken questions are mostly function words — "what is the ... of ...". Left in,
# they accumulate enough score against any passage to clear the relevance floor,
# so a question the KB cannot answer comes back with a confident irrelevant
# passage. Removing them is what makes "no answer" reachable.
STOPWORDS = frozenset(
    """
    a an the and or but if of to in on at by for with about from as is are was were be been
    being do does did doing have has had having i me my we our you your it its this that
    these those there here what which who whom whose when where why how can could will would
    should shall may might must am please just get got need want like tell say know
    """.split()
)


def tokenize(text: str, *, drop_stopwords: bool = True) -> list[str]:
    """Lowercase word tokens, keeping the characters that carry meaning here.

    `$`, `%` and `.` survive so "$5,000", "1.5%" and "5-7" stay searchable —
    stripping them is how a retrieval layer starts answering fee questions with
    the wrong number.
    """
    tokens = _TOKEN.findall(text.lower().replace(",", ""))
    if drop_stopwords:
        return [t for t in tokens if t not in STOPWORDS]
    return tokens


# Lexical retrieval's one real weakness: callers and policy documents use
# different words for the same thing. A caller says "check who I am", the
# document says "verify your identity"; nothing overlaps and the passage is
# missed. For a fixed domain vocabulary the standard mitigation is query
# expansion, which is cheap, inspectable, and — unlike embeddings — cannot
# silently start matching something unrelated. This is the first thing a vector
# store would replace.
SYNONYMS: dict[str, tuple[str, ...]] = {
    "check": ("verify", "verification", "confirm"),
    "checking": ("verify", "verification"),
    "identify": ("verify", "identity"),
    "prove": ("verify", "identity"),
    "stolen": ("lost", "theft"),
    "lost": ("stolen", "missing"),
    "missing": ("lost", "stolen"),
    "charge": ("fee", "transaction"),
    "charges": ("fees", "transaction"),
    "cost": ("fee", "fees"),
    "costs": ("fee", "fees"),
    "money": ("funds", "transfer", "payment"),
    "send": ("transfer", "payment"),
    "cancel": ("stop", "dispute"),
    "refund": ("dispute", "credit", "reversed"),
    "fraud": ("dispute", "unauthorised"),
    "unrecognised": ("dispute", "unauthorised"),
    "recognise": ("dispute", "unauthorised"),
    "afford": ("hardship", "repayment"),
    "struggling": ("hardship",),
    "behind": ("hardship", "arrears"),
    "block": ("cancel", "stop"),
    "replace": ("replacement", "new"),
    "limit": ("maximum", "daily"),
}


def expand(terms: list[str]) -> list[str]:
    """Add domain synonyms to a query's terms, keeping the originals first."""
    expanded = list(terms)
    for term in terms:
        expanded.extend(SYNONYMS.get(term, ()))
    return expanded


@dataclass(frozen=True)
class Passage:
    """One retrievable chunk, still attributable to its source document."""

    doc_id: str
    title: str
    text: str
    intents: tuple[str, ...] = ()
    # Position within the document, so a citation can point at a passage.
    ordinal: int = 0

    @property
    def id(self) -> str:
        return f"{self.doc_id}#{self.ordinal}"


@dataclass(frozen=True)
class Hit:
    passage: Passage
    score: float


def split_passages(doc: KbDoc) -> list[Passage]:
    """Split a document into paragraph passages, dropping headings and boilerplate.

    A markdown heading on its own is not a retrievable answer, so headings are
    folded into the passage that follows them rather than becoming passages.
    """
    passages: list[Passage] = []
    pending_heading = ""
    ordinal = 0

    for block in re.split(r"\n\s*\n", doc.body.strip()):
        block = block.strip()
        if not block:
            continue
        if block.startswith("#"):
            pending_heading = block.lstrip("#").strip()
            continue
        text = f"{pending_heading}. {block}" if pending_heading else block
        pending_heading = ""
        passages.append(
            Passage(
                doc_id=doc.id,
                title=doc.title,
                text=" ".join(text.split()),
                intents=tuple(doc.intents),
                ordinal=ordinal,
            )
        )
        ordinal += 1

    return passages


@dataclass
class KnowledgeBase:
    """A BM25 index over the KB passages."""

    passages: list[Passage] = field(default_factory=list)
    _tokens: list[list[str]] = field(default_factory=list, repr=False)
    _document_frequency: Counter[str] = field(default_factory=Counter, repr=False)
    _average_length: float = 0.0

    @classmethod
    def build(cls, docs: list[KbDoc] | None = None) -> KnowledgeBase:
        corpus = docs if docs is not None else fixtures.load_kb()
        passages = [p for doc in corpus for p in split_passages(doc)]

        # The title and the document's declared intents are indexed alongside the
        # body: a caller asking about "a stolen card" should reach the lost-card
        # document even when the passage itself only says "report it immediately".
        tokens = [
            tokenize(f"{p.title} {' '.join(p.intents).replace('_', ' ')} {p.text}")
            for p in passages
        ]

        document_frequency: Counter[str] = Counter()
        for token_list in tokens:
            document_frequency.update(set(token_list))

        return cls(
            passages=passages,
            _tokens=tokens,
            _document_frequency=document_frequency,
            _average_length=(sum(len(t) for t in tokens) / len(tokens)) if tokens else 0.0,
        )

    def _idf(self, term: str) -> float:
        n = len(self.passages)
        df = self._document_frequency.get(term, 0)
        # BM25 IDF with the +0.5 smoothing, floored at zero so a term appearing
        # in every passage contributes nothing rather than a negative score.
        return max(0.0, math.log(1 + (n - df + 0.5) / (df + 0.5)))

    def search(self, query: str, limit: int = 3, min_score: float = 0.5) -> list[Hit]:
        """Best passages for a query, most relevant first.

        `min_score` matters more than `limit`: returning the least-bad passage for
        a question the KB does not answer is how an agent ends up confidently
        reciting something irrelevant. Below the floor, it returns nothing and the
        agent is instructed to say it will check.
        """
        query_terms = expand(tokenize(query))
        if not query_terms or not self.passages:
            return []

        hits: list[Hit] = []
        for passage, tokens in zip(self.passages, self._tokens, strict=True):
            counts = Counter(tokens)
            length = len(tokens)
            score = 0.0
            for term in query_terms:
                tf = counts.get(term, 0)
                if tf == 0:
                    continue
                denominator = tf + K1 * (1 - B + B * length / (self._average_length or 1))
                score += self._idf(term) * (tf * (K1 + 1)) / denominator
            if score > min_score:
                hits.append(Hit(passage=passage, score=round(score, 4)))

        hits.sort(key=lambda h: (-h.score, h.passage.id))
        return hits[:limit]


@lru_cache(maxsize=1)
def default_index() -> KnowledgeBase:
    """The committed KB, built once per process."""
    return KnowledgeBase.build()
