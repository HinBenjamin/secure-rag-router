"""Role-filtered lexical retriever (BM25) over the mock JSONL corpus.

The corpus is small and pre-chunked (one document = one passage), so a pure
Python BM25 index keeps the project dependency-free and deterministic.
"""

import math
import os
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.core.security import Role, can_access

DEFAULT_CORPUS_PATH = Path(__file__).resolve().parents[2] / "data" / "corpus.jsonl"


def resolve_corpus_path() -> Path:
    value = (os.getenv("CORPUS_PATH") or "").strip()
    return Path(value) if value else DEFAULT_CORPUS_PATH

# Compound terms stay whole: "2,4-d", "94-75-7" (CAS), "0,05".
_TOKEN_RE = re.compile(r"[a-z0-9]+(?:[-,.][a-z0-9]+)*")
_PART_RE = re.compile(r"[a-z0-9]+")
# A word cut at a line end comes back as "prostatecto- mie" or "gastro- intestinaux".
_CUT_RE = re.compile(r"([a-z0-9]+)- ([a-z0-9]+)")
_STOPWORDS = frozenset(
    {
        "a", "au", "aux", "avec", "ce", "ces", "cet", "cette", "combien", "comme",
        "comment", "dans", "de", "des", "du", "elle", "elles", "en", "est", "et",
        "il", "ils", "je", "la", "le", "les", "leur", "leurs", "ma", "mais", "me",
        "mes", "mon", "ne", "ni", "nos", "notre", "nous", "on", "ou", "par",
        "pas", "pour", "pourquoi", "quand", "que", "quel", "quelle", "quelles",
        "quels", "qui", "quoi", "redacted", "sa", "sans", "se", "ses", "son",
        "sont", "sur", "ta", "te", "tes", "ton", "tous", "tout", "toute",
        "toutes", "tu", "un", "une", "vos", "votre", "vous",
    }
)
_K1 = 1.5
_B = 0.75


class Document(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    doc_id: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=200)
    classification: Role
    content: str = Field(min_length=1, max_length=10_000)
    source: str = Field(min_length=1, max_length=200)
    updated_at: str = Field(min_length=1, max_length=20)
    warning: str | None = Field(default=None, max_length=200)


@dataclass(frozen=True)
class RetrievedPassage:
    doc_id: str
    title: str
    content: str
    classification: Role
    source: str
    score: float
    warning: str | None = None


def split_source(source: str) -> tuple[str, int]:
    """"a.pdf#page=12" -> ("a.pdf", 12); a source without a page -> (source, 0)."""
    file, separator, page = source.partition("#page=")
    return (file, int(page)) if separator and page.isdigit() else (source, 0)


def _normalize_token(token: str) -> str:
    # shortcut: plural-only stemming; use a French stemmer if recall matters.
    if len(token) > 3 and token.endswith("s"):
        return token[:-1]
    return token


def _tokenize(text: str, *, with_parts: bool = False) -> list[str]:
    """Split text into search terms.

    Documents are indexed ``with_parts`` so that "fongique" also finds
    "anti-fongique"; queries keep compound terms whole.
    """
    lowered = unicodedata.normalize("NFKD", text.lower())
    without_accents = "".join(
        char for char in lowered if not unicodedata.combining(char)
    )
    tokens: list[str] = []
    for raw in _TOKEN_RE.findall(without_accents):
        parts = _PART_RE.findall(raw) if with_parts else []
        candidates = [raw] + (parts if len(parts) > 1 else [])
        for candidate in candidates:
            if len(candidate) < 2 or candidate in _STOPWORDS:
                continue
            tokens.append(_normalize_token(candidate))
    if with_parts:  # documents only: index both rejoined forms, the shown text is unchanged
        for left, right in _CUT_RE.findall(without_accents):
            tokens += [_normalize_token(left + right), _normalize_token(f"{left}-{right}")]
    return tokens


class Retriever:
    def __init__(self, documents: list[Document]) -> None:
        self._documents = documents
        self._term_freqs = [
            Counter(_tokenize(f"{doc.title} {doc.content}", with_parts=True))
            for doc in documents
        ]
        # Exact search looks at the text only: titles carry the document and section names.
        self._content_terms = [frozenset(_tokenize(doc.content, with_parts=True)) for doc in documents]
        self._doc_lengths = [sum(freqs.values()) for freqs in self._term_freqs]
        # a deployment may hold lists only (registry) and no avis: an empty corpus finds nothing
        self._avg_length = (sum(self._doc_lengths) / len(documents) if documents else 0) or 1.0
        doc_freq: Counter[str] = Counter()
        for freqs in self._term_freqs:
            doc_freq.update(freqs.keys())
        total_docs = len(documents)
        self._idf = {
            term: math.log(1 + (total_docs - freq + 0.5) / (freq + 0.5))
            for term, freq in doc_freq.items()
        }

    @classmethod
    def from_jsonl(cls, path: Path = DEFAULT_CORPUS_PATH) -> "Retriever":
        documents: list[Document] = []
        seen: set[str] = set()
        with path.open(encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, start=1):
                if not line.strip():
                    continue
                try:
                    document = Document.model_validate_json(line)
                except ValidationError as exc:
                    raise ValueError(
                        f"invalid document at line {line_number}: {exc}"
                    ) from exc
                if document.doc_id in seen:
                    raise ValueError(
                        f"duplicate doc_id {document.doc_id!r} at line {line_number}"
                    )
                seen.add(document.doc_id)
                documents.append(document)
        return cls(documents)

    def match_all(self, query: str, role: Role) -> list[RetrievedPassage]:
        """Passages of every page whose allowed text holds all query terms, by file then page.

        A page is split into several passages, so "all terms" is checked on the page; only
        passages the role may see count, and only those holding a query term are returned.
        """
        query_tokens = set(_tokenize(query))
        if not query_tokens:
            return []
        pages: dict[str, list[int]] = {}
        for index, document in enumerate(self._documents):
            if can_access(role, document.classification):
                pages.setdefault(document.source, []).append(index)
        hits: list[int] = []
        for indexes in pages.values():
            page_terms = frozenset().union(*(self._content_terms[i] for i in indexes))
            if query_tokens <= page_terms:
                hits += [i for i in indexes if query_tokens & self._content_terms[i]]
        hits.sort(key=lambda i: (*split_source(self._documents[i].source), i))  # i = reading order
        matches = [self._documents[i] for i in hits]
        return [
            RetrievedPassage(
                doc_id=document.doc_id,
                title=document.title,
                content=document.content,
                classification=document.classification,
                source=document.source,
                score=1.0,
                warning=document.warning,
            )
            for document in matches
        ]

    def search(self, query: str, role: Role, top_k: int = 4) -> list[RetrievedPassage]:
        if top_k <= 0:
            return []
        query_tokens = _tokenize(query)
        if not query_tokens:
            return []

        allowed_indexes = [
            index
            for index, document in enumerate(self._documents)
            if can_access(role, document.classification)
        ]
        scored: list[tuple[float, Document]] = []
        for index in allowed_indexes:
            document = self._documents[index]
            freqs = self._term_freqs[index]
            doc_length = self._doc_lengths[index]
            score = 0.0
            for term in query_tokens:
                term_freq = freqs.get(term, 0)
                if term_freq == 0:
                    continue
                idf = self._idf.get(term, 0.0)
                denominator = term_freq + _K1 * (
                    1 - _B + _B * doc_length / self._avg_length
                )
                score += idf * (term_freq * (_K1 + 1)) / denominator
            if score > 0:
                scored.append((score, document))

        if not scored:
            return []
        scored.sort(key=lambda item: (-item[0], item[1].doc_id))
        top = scored[:top_k]
        best_score = top[0][0]
        return [
            RetrievedPassage(
                doc_id=document.doc_id,
                title=document.title,
                content=document.content,
                classification=document.classification,
                source=document.source,
                score=round(score / best_score, 6),
                warning=document.warning,
            )
            for score, document in top
        ]
