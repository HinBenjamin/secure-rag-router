import json
from pathlib import Path

from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from src.api.main import create_app
from src.domain.documents import DocumentInfo

PUBLIC = {"X-API-Key": "demo-public-key"}
INTERNE = {"X-API-Key": "demo-interne-key"}
ADMIN = {"X-API-Key": "demo-admin-key"}

DOCUMENTS = [
    ("pub.pdf", "public", "2021-SA-0001", "Conclusion publique."),
    ("int.pdf", "interne", "2022-SA-0002", "Conclusion interne."),
    ("adm.pdf", "admin", "2023-SA-0003", "Conclusion direction."),
]
SPACED = "Avis Anses Été 2023 (copie).pdf"


def _jsonl(path: Path, rows: list[dict]) -> Path:
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return path


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    corpus = _jsonl(
        tmp_path / "corpus.jsonl",
        [
            {
                "doc_id": f"{file[:3]}-p1-c1",
                "title": "Avis test",
                "classification": classification,
                "content": "Résidus de glyphosate.",
                "source": f"{file}#page=1",
                "updated_at": "2023-01-01",
            }
            for file, classification, _, _ in DOCUMENTS
        ],
    )
    documents_rows = [(SPACED, "public", "2023-SA-0004", "Conclusion.")]
    documents = _jsonl(
        tmp_path / "documents.jsonl",
        [
            {
                "file": file,
                "title": f"Avis {reference}",
                "reference": reference,
                "published_at": "2023-01-01",
                "classification": classification,
                "summary": summary,
            }
            for file, classification, reference, summary in DOCUMENTS + documents_rows
        ],
    )
    pdf_dir = tmp_path / "pdf"
    pdf_dir.mkdir()
    for file, _, _, _ in DOCUMENTS + documents_rows:
        (pdf_dir / file).write_bytes(b"%PDF-1.4 test " + file.encode())
    (tmp_path / "secret.txt").write_text("secret", encoding="utf-8")
    monkeypatch.setenv("CORPUS_PATH", str(corpus))
    monkeypatch.setenv("DOCUMENTS_PATH", str(documents))
    monkeypatch.setenv("PDF_DIR", str(pdf_dir))
    return TestClient(create_app())


def test_interne_user_gets_interne_fiche_with_summary(setup: TestClient) -> None:
    response = setup.get("/v1/documents/int.pdf", headers=INTERNE)
    assert response.status_code == 200
    body = response.json()
    assert body["reference"] == "2022-SA-0002"
    assert body["summary"] == "Conclusion interne."


def test_public_user_gets_404_on_interne_fiche_and_pdf(setup: TestClient) -> None:
    assert setup.get("/v1/documents/int.pdf", headers=PUBLIC).status_code == 404
    assert setup.get("/v1/documents/int.pdf/pdf", headers=PUBLIC).status_code == 404
    assert setup.get("/v1/documents/adm.pdf/pdf", headers=INTERNE).status_code == 404


@pytest.mark.parametrize(
    "file", ["nope.pdf", "..%2Fsecret.txt", "..%2F..%2Fdata%2Fusers.json", "..", "secret.txt"]
)
def test_unknown_or_traversal_file_is_404(setup: TestClient, file: str) -> None:
    assert setup.get(f"/v1/documents/{file}", headers=ADMIN).status_code == 404
    response = setup.get(f"/v1/documents/{file}/pdf", headers=ADMIN)
    assert response.status_code == 404
    assert b"secret" not in response.content


def test_admin_gets_pdf_bytes(setup: TestClient) -> None:
    response = setup.get("/v1/documents/adm.pdf/pdf", headers=ADMIN)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.content.startswith(b"%PDF")


def test_document_endpoints_require_api_key(setup: TestClient) -> None:
    assert setup.get("/v1/documents/pub.pdf").status_code == 401
    assert setup.get("/v1/documents/pub.pdf/pdf").status_code == 401


def test_documents_not_configured_is_404(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DOCUMENTS_PATH", raising=False)
    monkeypatch.delenv("PDF_DIR", raising=False)
    client = TestClient(create_app())
    assert client.get("/v1/documents/pub.pdf", headers=ADMIN).status_code == 404
    assert client.get("/v1/documents/pub.pdf/pdf", headers=ADMIN).status_code == 404


def test_search_hit_has_reference_and_date(setup: TestClient) -> None:
    hit = setup.post(
        "/v1/search", json={"query": "glyphosate"}, headers=PUBLIC
    ).json()["hits"][0]
    assert (hit["file"], hit["reference"], hit["published_at"]) == (
        "pub.pdf", "2021-SA-0001", "2023-01-01"
    )


@pytest.mark.parametrize("file", ["a/b.pdf", "a\\b.pdf", "..", "."])
def test_document_info_rejects_path_in_file(file: str) -> None:
    with pytest.raises(ValidationError):
        DocumentInfo(
            file=file, title="t", reference="s", published_at="2023", classification="public"
        )


def test_fiche_and_pdf_are_never_cached(setup: TestClient) -> None:
    for path in ("/v1/documents/adm.pdf", "/v1/documents/adm.pdf/pdf"):
        assert setup.get(path, headers=ADMIN).headers.get("cache-control") == "private, no-store"


def test_pdf_with_spaced_accented_name_opens(setup: TestClient) -> None:
    response = setup.get("/v1/documents/" + quote(SPACED) + "/pdf", headers=ADMIN)
    assert response.status_code == 200 and response.content.startswith(b"%PDF")


def test_pdf_comes_from_the_release_loaded_at_start(
    setup: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Levels are loaded at start-up: PDFs must not follow `current` to a newer release before a restart.
    for name in ("A", "B"):
        folder = tmp_path / "releases" / name / "pdf"
        folder.mkdir(parents=True)
        (folder / "pub.pdf").write_bytes(b"%PDF-1.4 " + name.encode())
    (tmp_path / "current").symlink_to(Path("releases") / "A")
    monkeypatch.setenv("PDF_DIR", str(tmp_path / "current" / "pdf"))
    client = TestClient(create_app())
    (tmp_path / "current.tmp").symlink_to(Path("releases") / "B")
    (tmp_path / "current.tmp").replace(tmp_path / "current")
    assert client.get("/v1/documents/pub.pdf/pdf", headers=PUBLIC).content == b"%PDF-1.4 A"


def test_recent_documents_newest_first_undated_last_and_limited() -> None:
    from src.core.security import Role
    from src.domain.documents import DocumentIndex

    def doc(file: str, published_at: str, classification: str = "public") -> DocumentInfo:
        return DocumentInfo(file=file, title=file, published_at=published_at, classification=classification)

    index = DocumentIndex([doc("a.pdf", "2021-01-01"), doc("b.pdf", "s.d."), doc("c.pdf", "2024-05-02"),
                           doc("d.pdf", "2025-01-01", "interne")])
    assert [d.file for d in index.recent(Role.PUBLIC, 5)] == ["c.pdf", "a.pdf", "b.pdf"]
    assert [d.file for d in index.recent(Role.INTERNE, 2)] == ["d.pdf", "c.pdf"]


def test_recent_documents_endpoint_hides_what_the_role_cannot_read(setup: TestClient) -> None:
    response = setup.get("/v1/documents?limite=10", headers=PUBLIC)
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "private, no-store"
    files = {d["file"] for d in response.json()["documents"]}
    assert files == {"pub.pdf", SPACED}
    assert "summary" not in response.json()["documents"][0]
    assert setup.get("/v1/documents").status_code == 401
    assert setup.get("/v1/documents?limite=0", headers=PUBLIC).status_code == 422
