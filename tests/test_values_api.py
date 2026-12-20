import json
import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.api.main import create_app
from src.core.accounts import hash_password
from tests.test_registry import NDMA, _change, _value

PUBLIC_HEADERS = {"X-API-Key": "demo-public-key"}
ADMIN_HEADERS = {"X-API-Key": "demo-admin-key"}


@pytest.fixture
def values_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    ndma = {k: v for k, v in NDMA.items() if k not in ("cle", "substance")}
    values = [
        _value("FDA", "2026-09-24", NDMA["cle"], NDMA["substance"], "96", **ndma),
        _value("EMA", "2026-11-04", NDMA["cle"], NDMA["substance"], "26.5", classification="interne", **ndma),
        _value("EMA", "2026-11-04", "nom:nnitrososecret", "N-nitroso-secret", "18", classification="interne"),
    ]
    changes = [
        _change("FDA", "2026-09-24", "nom:nnitrosofoo", "N-nitroso-foo", "retrait"),
        _change("EMA", "2026-11-04", "nom:nnitrososecret", "N-nitroso-secret", "ajout", "interne"),
    ]
    (tmp_path / "valeurs.jsonl").write_text("".join(v.model_dump_json() + "\n" for v in values), encoding="utf-8")
    (tmp_path / "changements.jsonl").write_text("".join(c.model_dump_json() + "\n" for c in changes), encoding="utf-8")
    (tmp_path / "status.json").write_text(json.dumps({
        "updated_at": "2026-12-19T02:00:00+01:00", "published": True, "documents": 0, "rejected": [], "warnings": 0,
        "rejected_lists": [{"file": "listes/fda/fda.html", "reason": "mis de côté : le nom doit commencer par la date"}],
    }), encoding="utf-8")
    monkeypatch.setenv("VALEURS_PATH", str(tmp_path / "valeurs.jsonl"))
    monkeypatch.setenv("CHANGEMENTS_PATH", str(tmp_path / "changements.jsonl"))
    monkeypatch.setenv("STATUS_PATH", str(tmp_path / "status.json"))
    monkeypatch.delenv("DOCUMENTS_PATH", raising=False)
    return TestClient(create_app())


def test_value_search_needs_identity(values_client: TestClient) -> None:
    assert values_client.post("/v1/valeurs/recherche", json={"query": "ndma"}).status_code == 401


def test_value_search_finds_by_acronym_with_no_store(values_client: TestClient) -> None:
    response = values_client.post("/v1/valeurs/recherche", json={"query": " ndma "}, headers=PUBLIC_HEADERS)
    assert response.headers["cache-control"] == "private, no-store"
    assert [r["cle"] for r in response.json()["results"]] == ["cas:62-75-9"]


def test_value_search_text_is_not_logged(values_client: TestClient, capsys, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    values_client.post("/v1/valeurs/recherche", json={"query": "nitrosodimethylamine"}, headers=PUBLIC_HEADERS)
    assert "nitrosodimethylamine" not in capsys.readouterr().err + caplog.text


def test_fiche_hides_interne_values_from_public(values_client: TestClient) -> None:
    public = values_client.post("/v1/valeurs/fiche", json={"cle": "cas:62-75-9"}, headers=PUBLIC_HEADERS).json()
    admin = values_client.post("/v1/valeurs/fiche", json={"cle": "cas:62-75-9"}, headers=ADMIN_HEADERS).json()
    assert ({v["source"] for v in public["en_vigueur"]}, public["desaccord"]) == ({"FDA"}, False)
    assert ({v["source"] for v in admin["en_vigueur"]}, admin["desaccord"]) == ({"EMA", "FDA"}, True)


def test_invisible_substance_is_the_same_404_as_unknown(values_client: TestClient) -> None:
    hidden = values_client.post("/v1/valeurs/fiche", json={"cle": "nom:nnitrososecret"}, headers=PUBLIC_HEADERS)
    unknown = values_client.post("/v1/valeurs/fiche", json={"cle": "nom:inconnue"}, headers=PUBLIC_HEADERS)
    assert hidden.status_code == unknown.status_code == 404
    assert hidden.json() == unknown.json() == {"detail": "Substance introuvable"}


def test_changes_are_filtered_by_role(values_client: TestClient) -> None:
    public = values_client.get("/v1/valeurs/changements", headers=PUBLIC_HEADERS).json()["changes"]
    assert [c["substance"] for c in public] == ["N-nitroso-foo"]


def test_status_counts_only_visible_new_changes(values_client: TestClient) -> None:
    assert values_client.get("/v1/status", headers=PUBLIC_HEADERS).json()["changes"] == 1
    assert values_client.get("/v1/status", headers=ADMIN_HEADERS).json()["changes"] == 2


def test_status_lists_rejected_list_files(values_client: TestClient) -> None:
    assert values_client.get("/v1/status", headers=PUBLIC_HEADERS).json()["rejected_lists"] == ["listes/fda/fda.html"]


def test_registry_routes_404_when_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VALEURS_PATH", raising=False)
    client = TestClient(create_app())
    for response in (client.post("/v1/valeurs/recherche", json={"query": "ndma"}, headers=PUBLIC_HEADERS),
                     client.post("/v1/valeurs/fiche", json={"cle": "cas:62-75-9"}, headers=PUBLIC_HEADERS),
                     client.get("/v1/valeurs/changements", headers=PUBLIC_HEADERS)):
        assert response.status_code == 404 and response.json() == {"detail": "Registre indisponible"}
    assert client.get("/v1/status", headers=PUBLIC_HEADERS).json()["changes"] is None


def test_home_goes_to_registry_when_there_is_no_avis(values_client: TestClient) -> None:
    assert values_client.get("/", follow_redirects=False).headers["location"] == "/valeurs"


@pytest.fixture
def logged_values_client(values_client: TestClient, tmp_path: Path) -> TestClient:
    users = tmp_path / "users.json"
    users.write_text(json.dumps({"users": [{"user_id": "cmorel", "display_name": "Claire Morel", "role": "interne",
                                            "password_hash": hash_password("correct horse 42")}]}), encoding="utf-8")
    client = TestClient(create_app(users_path=users), follow_redirects=False)
    login = client.post("/connexion", content="user_id=cmorel&password=correct+horse+42",
                        headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert login.headers["location"] == "/valeurs"
    return client


def test_values_page_requires_login(values_client: TestClient) -> None:
    assert values_client.get("/valeurs", follow_redirects=False).headers["location"] == "/connexion"


def test_values_page_is_served_without_cache(logged_values_client: TestClient) -> None:
    response = logged_values_client.get("/valeurs")
    assert response.status_code == 200 and response.headers["cache-control"] == "private, no-store"
    assert "Registre" in response.text and "score" not in response.text.lower()


def test_search_page_links_to_registry_and_rejected_lists() -> None:
    html = (Path(__file__).resolve().parents[1] / "src/api/static/search.html").read_text(encoding="utf-8")
    assert 'href="/valeurs"' in html and "rejected_lists" in html


def test_values_page_never_says_absent_or_deposited() -> None:
    html = (Path(__file__).resolve().parents[1] / "src/api/static/values.html").read_text(encoding="utf-8")
    assert "non trouvée sous ce nom" in html and "absente de la liste" not in html  # a synonym may hold the value
    assert "version du " in html and "déposée il y a" not in html  # the age counts from the version date
    assert "premières substances" in html  # the search shows 50 at most
    assert 'value.raison' in html and 'value.etat === "a_verifier" && value.raison' not in html  # doubts always shown


def test_values_page_shows_change_notes() -> None:
    html = (Path(__file__).resolve().parents[1] / "src/api/static/values.html").read_text(encoding="utf-8")
    assert "change.note" in html  # « peut-être renommée en … : vérifier » under the change
