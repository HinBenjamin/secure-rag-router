import json
import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.api.main import create_app
from src.core.security import Role
from src.domain.extract import make_extract
from src.domain.retriever import Document, Retriever, _tokenize


def _doc(
    doc_id: str, classification: str, content: str, source: str = "a.pdf#page=1"
) -> Document:
    return Document(
        doc_id=doc_id,
        title="Avis test",
        classification=classification,
        content=content,
        source=source,
        updated_at="2023-01-01",
    )


def test_tokenize_keeps_compound_terms() -> None:
    assert _tokenize("Le 2,4-D (CAS 94-75-7) : LMR 0,05 mg/kg.") == [
        "2,4-d", "cas", "94-75-7", "lmr", "0,05", "mg", "kg"
    ]


def test_tokenize_with_parts_adds_parts() -> None:
    assert _tokenize("anti-fongique", with_parts=True) == [
        "anti-fongique", "anti", "fongique"
    ]


def test_search_finds_part_of_compound_and_word_before_dot() -> None:
    retriever = Retriever([_doc("d1", "public", "Traitement anti-fongique du glyphosate.")])
    assert [p.doc_id for p in retriever.search("fongique", Role.PUBLIC)] == ["d1"]
    assert [p.doc_id for p in retriever.search("glyphosate", Role.PUBLIC)] == ["d1"]


# --- /v1/search -------------------------------------------------------------

PUBLIC = {"X-API-Key": "demo-public-key"}
INTERNE = {"X-API-Key": "demo-interne-key"}


def _search_corpus(path: Path) -> Path:
    rows = [
        {
            "doc_id": f"a-p{page}-c1",
            "source": f"a.pdf#page={page}",
            "classification": "public",
            "content": f"Glyphosate : page {page}."
            + (" LMR 0,05 mg/kg." if page == 3 else ""),
            **({"warning": "tableau_a_verifier"} if page == 3 else {}),
        }
        for page in range(12, 0, -1)  # written out of order on purpose
    ] + [
        {
            "doc_id": "i-p1-c1",
            "source": "i.pdf#page=1",
            "classification": "interne",
            "content": "Note interne sur le glyphosate.",
        }
    ]
    path.write_text(
        "".join(
            json.dumps({**row, "title": "Avis test", "updated_at": "2023-01-01"})
            + "\n"
            for row in rows
        ),
        encoding="utf-8",
    )
    return path


@pytest.fixture
def search_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("CORPUS_PATH", str(_search_corpus(tmp_path / "corpus.jsonl")))
    return TestClient(create_app())


def _search(client: TestClient, query: str, headers=PUBLIC, **extra):
    return client.post("/v1/search", json={"query": query, **extra}, headers=headers)


def test_search_within_one_avis(search_client: TestClient) -> None:
    body = _search(search_client, "glyphosate", INTERNE, file="i.pdf").json()
    assert body["total"] == 1 and {hit["file"] for hit in body["hits"]} == {"i.pdf"}
    assert _search(search_client, "glyphosate", INTERNE, file="a.pdf").json()["total"] == 12


def test_search_within_forbidden_avis_looks_like_unknown(search_client: TestClient) -> None:
    forbidden = _search(search_client, "glyphosate", PUBLIC, file="i.pdf")
    unknown = _search(search_client, "glyphosate", PUBLIC, file="inconnu.pdf")
    assert forbidden.status_code == unknown.status_code == 200
    assert forbidden.json()["total"] == unknown.json()["total"] == 0


def test_search_requires_all_terms(search_client: TestClient) -> None:
    body = _search(search_client, "glyphosate LMR").json()
    assert body["total"] == 1
    assert (body["hits"][0]["file"], body["hits"][0]["page"]) == ("a.pdf", 3)


def test_search_returns_every_page_not_top_k(search_client: TestClient) -> None:
    body = _search(search_client, "glyphosate").json()
    assert body["total"] == 12
    assert len(body["hits"]) == 12


def test_search_paginates(search_client: TestClient) -> None:
    body = _search(search_client, "glyphosate", offset=10, limit=5).json()
    assert body["total"] == 12
    assert body["offset"] == 10
    assert [hit["page"] for hit in body["hits"]] == [11, 12]


def test_search_orders_by_file_then_page(search_client: TestClient) -> None:
    pages = [hit["page"] for hit in _search(search_client, "glyphosate").json()["hits"]]
    assert pages == list(range(1, 13))


def test_search_never_returns_forbidden_pages(search_client: TestClient) -> None:
    public = _search(search_client, "glyphosate").json()
    assert all(hit["classification"] == "public" for hit in public["hits"])
    interne = _search(search_client, "glyphosate", headers=INTERNE).json()
    assert interne["total"] == 13


def test_search_query_text_not_logged(search_client: TestClient) -> None:
    lines: list[str] = []

    class _Collect(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            lines.append(record.getMessage())

    handler = _Collect()
    logger = logging.getLogger("rag.telemetry")
    logger.addHandler(handler)
    try:
        response = _search(search_client, "glyphosate LMR")
    finally:
        logger.removeHandler(handler)
    assert response.status_code == 200
    assert lines, "a telemetry event is expected"
    assert not any("glyphosate" in line.lower() for line in lines)


def test_search_without_terms_is_422(search_client: TestClient) -> None:
    assert _search(search_client, "le de la").status_code == 422


def test_search_requires_api_key(search_client: TestClient) -> None:
    assert search_client.post("/v1/search", json={"query": "glyphosate"}).status_code == 401


def test_search_hit_has_extract_and_highlights(search_client: TestClient) -> None:
    hit = _search(search_client, "glyphosate LMR").json()["hits"][0]
    start, end = hit["highlights"][0]
    assert hit["extract"][start:end] == "Glyphosate"


def test_extract_is_verbatim_and_highlights_accent_insensitive() -> None:
    assert make_extract("Résidus de glyphosate dans le blé", ["residus"]) == (
        "Résidus de glyphosate dans le blé",
        [(0, 7)],
    )


def test_extract_highlights_words_cut_at_line_end() -> None:
    content = "x " * 300 + "avec prostatecto- mie et troubles gastro- intestinaux" + " y" * 300
    extract, spans = make_extract(content, ["prostatectomie", "gastro-intestinaux"])
    assert [extract[a:b] for a, b in spans] == ["prostatecto- mie", "gastro- intestinaux"]


def test_extract_window_is_centered_on_first_match() -> None:
    content = "x" * 1000 + " glyphosate " + "y" * 1000
    extract, highlights = make_extract(content, ["glyphosate"], width=100)
    assert len(extract) == 100
    start, end = highlights[0]
    assert extract[start:end] == "glyphosate"


def _ids(retriever: Retriever, query: str, role: str = "admin") -> list[str]:
    return [hit.doc_id for hit in retriever.match_all(query, role)]


def test_match_all_ignores_terms_only_in_title() -> None:
    doc = Document(doc_id="d1", title="Avis SDHI — Résidus", classification="public",
                   content="Aucune mention ici.", source="a.pdf#page=1", updated_at="2023")
    assert _ids(Retriever([doc]), "SDHI") == []


def test_match_all_finds_terms_split_across_chunks_of_one_page() -> None:
    retriever = Retriever([
        _doc("p1-c1", "public", "Le boscalid est évalué.", "a.pdf#page=1"),
        _doc("p1-c2", "public", "ARfD non nécessaire.", "a.pdf#page=1"),
        _doc("p1-c3", "public", "Sans rapport.", "a.pdf#page=1"),
        _doc("p2-c1", "public", "Le boscalid seul.", "a.pdf#page=2"),
    ])
    assert _ids(retriever, "boscalid ARfD") == ["p1-c1", "p1-c2"]


def test_match_all_finds_words_cut_at_line_end() -> None:
    # Docling rejoins a word cut at a line end as "prostatecto- mie" (table cells).
    retriever = Retriever([
        _doc("d1", "public", "chez des sujets avec prostatecto- mie après un premier cancer"),
        _doc("d2", "public", "symptômes gastro- intestinaux", "a.pdf#page=2"),
    ])
    assert _ids(retriever, "prostatectomie") == ["d1"]
    assert _ids(retriever, "gastro-intestinaux") == ["d2"]


def test_hidden_chunk_never_completes_a_page_match() -> None:
    retriever = Retriever([
        _doc("pub", "public", "Le boscalid est évalué.", "a.pdf#page=1"),
        _doc("int", "interne", "ARfD non nécessaire.", "a.pdf#page=1"),
    ])
    assert _ids(retriever, "boscalid ARfD", "public") == []
    assert _ids(retriever, "boscalid ARfD", "interne") == ["pub", "int"]


def test_match_all_keeps_reading_order_within_a_page() -> None:
    retriever = Retriever([
        _doc(f"a-p1-c{n}", "public", "glyphosate", "a.pdf#page=1") for n in (2, 10)
    ])
    assert _ids(retriever, "glyphosate") == ["a-p1-c2", "a-p1-c10"]


def test_old_corpus_without_warning_still_loads(tmp_path: Path) -> None:
    line = {"doc_id": "a-p1-c1", "title": "A", "classification": "public", "content": "Glyphosate.",
            "source": "a.pdf#page=1", "updated_at": "2023"}
    (tmp_path / "c.jsonl").write_text(json.dumps(line) + "\n", encoding="utf-8")
    assert Retriever.from_jsonl(tmp_path / "c.jsonl").match_all("glyphosate", Role.PUBLIC)[0].warning is None


def test_hit_carries_table_warning(search_client: TestClient) -> None:
    hits = _search(search_client, "LMR").json()["hits"]
    assert hits[0]["warning"] == "tableau_a_verifier"
    assert _search(search_client, "glyphosate page 12").json()["hits"][0]["warning"] is None
