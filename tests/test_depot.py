import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.api.main import create_app
from src.domain import depot

PUBLIC = {"X-API-Key": "demo-public-key"}
INTERNE = {"X-API-Key": "demo-interne-key"}
ADMIN = {"X-API-Key": "demo-admin-key"}
PDF = b"%PDF-1.7\n% test\n"


@pytest.fixture
def inbox(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "veille"
    for level in ("public", "interne", "admin"):
        (root / level).mkdir(parents=True)
    monkeypatch.setenv("DEPOT_PATH", str(root))
    monkeypatch.setenv("ACCESS_LOG_PATH", str(tmp_path / "acces.jsonl"))
    return root


@pytest.fixture
def client(inbox: Path) -> TestClient:
    return TestClient(create_app())


def _put(client: TestClient, nom: str, niveau: str = "public", body: bytes = PDF, headers=ADMIN):
    return client.post("/v1/depot", params={"niveau": niveau, "nom": nom}, content=body,
                       headers={**headers, "Content-Type": "application/pdf"})


def test_admin_drops_a_pdf_in_the_chosen_level_and_it_is_logged(client: TestClient, inbox: Path) -> None:
    response = _put(client, "Décision SAN-2025-005.pdf", "interne")
    assert response.status_code == 201
    assert response.json() == {"nom": "Décision SAN-2025-005.pdf", "niveau": "interne"}
    assert (inbox / "interne" / "Décision SAN-2025-005.pdf").read_bytes() == PDF
    assert sorted(p.name for p in inbox.rglob("*")) == ["Décision SAN-2025-005.pdf", "admin", "interne", "public"]
    line = json.loads((inbox.parent / "acces.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert (line["event"], line["user_id"], line["file"], line["status"]) == (
        "depot", "usr_admin_demo", "interne/Décision SAN-2025-005.pdf", 201)


@pytest.mark.parametrize("headers", [PUBLIC, INTERNE])
def test_only_admin_may_drop(client: TestClient, inbox: Path, headers: dict) -> None:
    assert _put(client, "x.pdf", headers=headers).status_code == 403
    assert not (inbox / "public" / "x.pdf").exists()


def test_drop_needs_a_login(client: TestClient) -> None:
    assert _put(client, "x.pdf", headers={}).status_code == 401


def test_drop_not_configured_is_404(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DEPOT_PATH", raising=False)
    assert _put(TestClient(create_app()), "x.pdf").status_code == 404


def test_unknown_level_is_refused(client: TestClient, inbox: Path) -> None:
    assert _put(client, "x.pdf", "listes").status_code == 422
    assert not list(inbox.rglob("x.pdf"))


@pytest.mark.parametrize("nom", ["../x.pdf", "a/x.pdf", "a\\x.pdf", ".x.pdf", "x.txt", "x", " x.pdf",
                                 "a\nb.pdf", "!!!.pdf", "a" * 197 + ".pdf", "é" * 150 + ".pdf", "CON.pdf", "lpt1.PDF",
                                 "a:b.pdf", "a?.pdf", "x\u202egpj.pdf"])
def test_bad_names_are_refused(client: TestClient, inbox: Path, nom: str) -> None:
    assert _put(client, nom).status_code == 422
    assert [p.name for p in inbox.rglob("*") if p.is_file()] == []


def test_a_file_that_is_not_a_pdf_is_refused(client: TestClient, inbox: Path) -> None:
    assert _put(client, "x.pdf", body=b"<html>").status_code == 415
    assert [p for p in inbox.rglob("*") if p.is_file()] == []


def test_a_file_too_big_is_refused(client: TestClient, inbox: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(depot, "MAX_BYTES", 8)
    assert _put(client, "x.pdf").status_code == 413
    assert [p for p in inbox.rglob("*") if p.is_file()] == []


@pytest.mark.parametrize("existing", ["public/x.pdf", "admin/X.PDF", "interne/x!.pdf"])
def test_same_identifier_in_any_level_is_refused(client: TestClient, inbox: Path, existing: str) -> None:
    (inbox / existing).write_bytes(b"%PDF-old")
    assert _put(client, "x.pdf", "public").status_code == 409
    assert (inbox / existing).read_bytes() == b"%PDF-old"
    assert sorted(p.name for p in inbox.rglob("*") if p.is_file()) == [Path(existing).name]


def test_me_says_who_may_drop(client: TestClient) -> None:
    assert client.get("/v1/me", headers=ADMIN).json()["depot"] is True
    assert client.get("/v1/me", headers=INTERNE).json()["depot"] is False


def test_a_form_posted_as_text_is_refused(client: TestClient, inbox: Path) -> None:
    """A same-site page can post text/plain without a preflight: only application/pdf is accepted."""
    response = client.post("/v1/depot", params={"niveau": "public", "nom": "x.pdf"}, content=PDF,
                           headers={**ADMIN, "Content-Type": "text/plain"})
    assert response.status_code == 415
    assert [p for p in inbox.rglob("*") if p.is_file()] == []


def test_a_disk_error_is_a_logged_503_and_leaves_nothing(
    client: TestClient, inbox: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_args, **_kwargs):
        raise PermissionError("hard links not supported")

    monkeypatch.setattr(depot.os, "link", refuse)
    assert _put(client, "x.pdf").status_code == 503
    assert [p for p in inbox.rglob("*") if p.is_file()] == []
    line = json.loads((inbox.parent / "acces.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert (line["event"], line["status"]) == ("depot", 503)


def test_the_write_runs_off_the_event_loop(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    seen = []

    def save(*_args) -> None:
        try:
            asyncio.get_running_loop()
            seen.append("loop")
        except RuntimeError:
            seen.append("thread")

    monkeypatch.setattr(depot, "save", save)
    assert _put(client, "x.pdf").status_code == 201
    assert seen == ["thread"]


def test_theme_keeps_a_visible_focus_ring() -> None:
    css = (Path(__file__).resolve().parents[1] / "src" / "api" / "static" / "theme.css").read_text(encoding="utf-8")
    assert "outline: none" not in css
    assert "input:focus-visible, select:focus-visible { outline: 2px solid var(--amber)" in css
