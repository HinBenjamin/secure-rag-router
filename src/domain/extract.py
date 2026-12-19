"""Verbatim extracts around search terms, with highlight offsets.

Matching ignores case and accents, but the extract is always a slice of the
original text: nothing is reworded.
"""

import re
import unicodedata

from src.domain.retriever import _STOPWORDS, _TOKEN_RE, _normalize_token


def _fold_with_index(text: str) -> tuple[str, list[int]]:
    """Fold case and accents; index[i] is the original position of folded char i."""
    folded: list[str] = []
    index: list[int] = []
    for position, char in enumerate(text):
        for piece in unicodedata.normalize("NFKD", char.lower()):
            if not unicodedata.combining(piece):
                folded.append(piece)
                index.append(position)
    return "".join(folded), index


def query_terms(query: str) -> list[str]:
    """Folded query terms to highlight, plus their singular form."""
    folded, _ = _fold_with_index(query)
    terms: list[str] = []
    for raw in _TOKEN_RE.findall(folded):
        if len(raw) < 2 or raw in _STOPWORDS:
            continue
        for term in (raw, _normalize_token(raw)):
            if term not in terms:
                terms.append(term)
    return terms


def _cut_pattern(term: str) -> str:
    """The term, also when a line end cut it: "prostatecto- mie", "gastro- intestinaux"."""
    return "(?:- )?".join("- ?" if char == "-" else re.escape(char) for char in term)


def make_extract(
    content: str, terms: list[str], width: int = 400
) -> tuple[str, list[tuple[int, int]]]:
    folded, index = _fold_with_index(content)
    spans: set[tuple[int, int]] = set()
    for term in terms:
        folded_term, _ = _fold_with_index(term)
        if folded_term:
            for match in re.finditer(_cut_pattern(folded_term), folded):
                spans.add((index[match.start()], index[match.end() - 1] + 1))
    ordered = sorted(spans)
    if len(content) <= width:
        return content, ordered
    first = ordered[0][0] if ordered else 0
    window_start = max(0, min(first - width // 2, len(content) - width))
    window_end = window_start + width
    return content[window_start:window_end], [
        (start - window_start, end - window_start)
        for start, end in ordered
        if start >= window_start and end <= window_end
    ]
