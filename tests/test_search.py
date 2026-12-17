from src.core.security import Role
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
