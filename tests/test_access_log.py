import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.api.main import create_app
from src.core.accounts import hash_password

PASSWORD = "correct horse 42"


@pytest.fixture
def log_path(tmp_path: Path) -> Path:
    return tmp_path / "logs" / "acces.jsonl"


@pytest.fixture
def logged_client(tmp_path: Path, log_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    corpus = tmp_path / "corpus.jsonl"
    corpus.write_text("".join(json.dumps({
        "doc_id": f"{name[:3]}-p1-c1", "title": "Avis", "classification": level, "content": "Glyphosate.",
        "source": f"{name}#page=1", "updated_at": "2023"}) + "\n" for name, level in (("pub.pdf", "public"), ("adm.pdf", "admin"))),
        encoding="utf-8")
    documents = tmp_path / "documents.jsonl"
    documents.write_text("".join(json.dumps({
        "file": name, "title": "Avis", "saisine": "", "published_at": "2023", "classification": level,
        "conclusions": ""}) + "\n" for name, level in (("pub.pdf", "public"), ("adm.pdf", "admin"))), encoding="utf-8")
    pdf_dir = tmp_path / "pdf"
    pdf_dir.mkdir()
    for name in ("pub.pdf", "adm.pdf"):
        (pdf_dir / name).write_bytes(b"%PDF-1.4 test")
    users = tmp_path / "users.json"
    users.write_text(json.dumps({"users": [
        {"user_id": "cmorel", "display_name": "Claire Morel", "role": "interne", "password_hash": hash_password(PASSWORD)}]}),
        encoding="utf-8")
    for key, value in (("CORPUS_PATH", corpus), ("DOCUMENTS_PATH", documents), ("PDF_DIR", pdf_dir), ("ACCESS_LOG_PATH", log_path)):
        monkeypatch.setenv(key, str(value))
    client = TestClient(create_app(users_path=users), follow_redirects=False)
    _login(client, "cmorel", PASSWORD)
    return client


def _login(client: TestClient, user_id: str, password: str):
    return client.post("/connexion", content=f"user_id={user_id}&password={password.replace(' ', '+')}",
                       headers={"Content-Type": "application/x-www-form-urlencoded"})


def _lines(log_path: Path) -> list[dict]:
    return [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()]


def test_fiche_and_pdf_access_is_logged(logged_client: TestClient, log_path: Path) -> None:
    assert logged_client.get("/v1/documents/pub.pdf").status_code == 200
    assert logged_client.get("/v1/documents/pub.pdf/pdf").status_code == 200
    lines = _lines(log_path)
    assert lines[0]["event"] == "login_ok" and lines[0]["user_id"] == "cmorel"
    assert [(line["event"], line["file"], line["status"], line["user_id"], line["role"]) for line in lines[1:]] == [
        ("fiche", "pub.pdf", 200, "cmorel", "interne"), ("pdf", "pub.pdf", 200, "cmorel", "interne")]
    assert lines[1]["time"].endswith("+00:00")


def test_refused_document_is_logged_as_404(logged_client: TestClient, log_path: Path) -> None:
    assert logged_client.get("/v1/documents/adm.pdf/pdf").status_code == 404
    assert _lines(log_path)[-1] | {"time": None} == {
        "time": None, "user_id": "cmorel", "role": "interne", "event": "pdf", "file": "adm.pdf", "status": 404}


def test_search_is_never_logged(logged_client: TestClient, log_path: Path) -> None:
    logged_client.post("/v1/search", json={"query": "glyphosate secret"})
    text = log_path.read_text(encoding="utf-8")
    assert "glyphosate" not in text and "search" not in text


def test_failed_login_with_unknown_id_logs_inconnu(logged_client: TestClient, log_path: Path) -> None:
    _login(logged_client, "MonMotDePasse!", "x")
    _login(logged_client, "cmorel", "mauvais")
    text = log_path.read_text(encoding="utf-8")
    assert "MonMotDePasse" not in text and "mauvais" not in text
    assert [(line["event"], line["user_id"]) for line in _lines(log_path)[-2:]] == [
        ("login_failed", "inconnu"), ("login_failed", "cmorel")]


def test_logout_is_logged(logged_client: TestClient, log_path: Path) -> None:
    logged_client.post("/deconnexion")
    assert (_lines(log_path)[-1]["event"], _lines(log_path)[-1]["user_id"]) == ("logout", "cmorel")


def test_no_path_means_no_log(tmp_path: Path) -> None:
    from src.core.access_log import AccessLog

    AccessLog(None).record("pdf", "x", "public", "a.pdf", 200)
    assert list(tmp_path.iterdir()) == []
