import json
import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.api.main import create_app
from src.core import accounts
from src.core.accounts import hash_password, verify_password

PASSWORD = "correct horse 42"


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def users_file(tmp_path: Path) -> Path:
    path = tmp_path / "users.json"
    path.write_text(json.dumps({"users": [
        {"user_id": "cmorel", "display_name": "Claire Morel", "role": "interne", "password_hash": hash_password(PASSWORD)},
        {"user_id": "demo", "display_name": "Démo", "role": "public", "api_key": "demo-public-key"},
    ]}), encoding="utf-8")
    return path


@pytest.fixture
def auth_client(users_file: Path, clock: Clock) -> TestClient:
    return TestClient(create_app(users_path=users_file, now=clock), follow_redirects=False)


def _login(client: TestClient, user_id: str, password: str):
    return client.post("/connexion", content=f"user_id={user_id}&password={password.replace(' ', '+')}",
                       headers={"Content-Type": "application/x-www-form-urlencoded"})


def _set_disabled(users_file: Path, user_id: str) -> None:
    data = json.loads(users_file.read_text(encoding="utf-8"))
    for user in data["users"]:
        if user["user_id"] == user_id:
            user["disabled"] = True
    users_file.write_text(json.dumps(data), encoding="utf-8")


def test_password_hash_is_salted_and_verifies() -> None:
    a, b = hash_password(PASSWORD), hash_password(PASSWORD)
    assert a != b and a.startswith("scrypt$16384$8$1$")
    assert verify_password(PASSWORD, a) and not verify_password("autre", a)
    assert not verify_password(PASSWORD, "n'importe quoi")


def test_login_sets_strict_httponly_cookie(auth_client: TestClient) -> None:
    response = _login(auth_client, "cmorel", PASSWORD)
    assert response.status_code == 303 and response.headers["location"] == "/recherche"
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "secure" not in cookie
    assert auth_client.get("/v1/me").json() == {"user_id": "cmorel", "display_name": "Claire Morel", "role": "interne",
                                                 "depot": False}


def test_unknown_user_and_wrong_password_look_the_same(auth_client: TestClient) -> None:
    unknown, wrong = _login(auth_client, "personne", "x"), _login(auth_client, "cmorel", "x")
    assert unknown.status_code == wrong.status_code == 303
    assert unknown.headers["location"] == wrong.headers["location"] == "/connexion?erreur=1"
    assert "set-cookie" not in wrong.headers


def test_five_failures_lock_even_the_right_password(auth_client: TestClient, clock: Clock) -> None:
    for _ in range(5):
        _login(auth_client, "cmorel", "mauvais")
    assert _login(auth_client, "cmorel", PASSWORD).headers["location"] == "/connexion?erreur=1"
    clock.t += 901
    assert _login(auth_client, "cmorel", PASSWORD).headers["location"] == "/recherche"


def test_session_expires_after_eight_idle_hours(auth_client: TestClient, clock: Clock) -> None:
    _login(auth_client, "cmorel", PASSWORD)
    clock.t += 7 * 3600
    assert auth_client.get("/v1/me").status_code == 200  # activity extends the session
    clock.t += 8 * 3600 - 1
    assert auth_client.get("/v1/me").status_code == 200
    clock.t += 8 * 3600 + 1
    assert auth_client.get("/v1/me").status_code == 401


def test_logout_invalidates_session(auth_client: TestClient) -> None:
    token = _login(auth_client, "cmorel", PASSWORD).cookies["session"]
    response = auth_client.post("/deconnexion")
    assert response.status_code == 303 and response.headers["location"] == "/connexion"
    assert TestClient(auth_client.app, cookies={"session": token}).get("/v1/me").status_code == 401


def test_search_page_redirects_to_login_without_session(auth_client: TestClient) -> None:
    response = auth_client.get("/recherche")
    assert response.status_code == 303 and response.headers["location"] == "/connexion"
    assert auth_client.get("/connexion").status_code == 200
    _login(auth_client, "cmorel", PASSWORD)
    assert auth_client.get("/recherche").status_code == 200


def test_api_key_still_works_for_tests_and_eval(auth_client: TestClient) -> None:
    response = auth_client.get("/v1/me", headers={"X-API-Key": "demo-public-key"})
    assert response.json()["role"] == "public"
    assert auth_client.get("/v1/me", headers={"X-API-Key": "faux"}).status_code == 401


def test_disabled_account_loses_open_session(auth_client: TestClient, users_file: Path) -> None:
    _login(auth_client, "cmorel", PASSWORD)
    assert auth_client.get("/v1/me").status_code == 200
    _set_disabled(users_file, "cmorel")
    assert auth_client.get("/v1/me").status_code == 401
    assert _login(auth_client, "cmorel", PASSWORD).headers["location"] == "/connexion?erreur=1"


def test_cli_add_stores_no_plaintext(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "users.json"
    monkeypatch.setenv("USERS_PATH", str(path))
    monkeypatch.setattr(accounts.getpass, "getpass", lambda prompt="": "mot de passe solide")
    assert accounts.main(["add", "jdupont", "--role", "admin", "--name", "Jean Dupont"]) == 0
    text = path.read_text(encoding="utf-8")
    assert "mot de passe solide" not in text
    user = accounts.UserStore(path).get("jdupont")
    assert user.role.value == "admin" and verify_password("mot de passe solide", user.password_hash)
    assert accounts.main(["add", "jdupont", "--role", "admin", "--name", "Jean"]) == 2  # already exists
    assert accounts.main(["disable", "jdupont"]) == 0 and accounts.UserStore(path).get("jdupont").disabled


def test_cli_refuses_short_password(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("USERS_PATH", str(tmp_path / "users.json"))
    monkeypatch.setattr(accounts.getpass, "getpass", lambda prompt="": "court")
    assert accounts.main(["add", "x", "--role", "public", "--name", "X"]) == 2
    assert not (tmp_path / "users.json").exists()


def test_password_never_logged(auth_client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG):
        _login(auth_client, "cmorel", PASSWORD)
        _login(auth_client, "cmorel", "secret-faux-123")
    assert "correct horse" not in caplog.text and "secret-faux" not in caplog.text
