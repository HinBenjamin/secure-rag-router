"""Individual accounts: scrypt password hashes in a JSON file, plus an admin CLI.

python -m src.core.accounts add <user_id> --role <public|interne|admin> --name "<nom>"
python -m src.core.accounts disable <user_id>
python -m src.core.accounts reset <user_id>
"""

import argparse
import getpass
import hashlib
import hmac
import json
import os
import secrets
import sys
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from src.core.security import Role

DEFAULT_USERS_PATH = Path(__file__).resolve().parents[2] / "data" / "users.json"
_N, _R, _P = 16384, 8, 1
MIN_PASSWORD = 12


def resolve_users_path() -> Path:
    return Path(os.environ.get("USERS_PATH") or DEFAULT_USERS_PATH)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${_N}${_R}${_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = bytes.fromhex(digest)
        got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p),
                             dklen=len(expected))
    except ValueError:
        return False
    return hmac.compare_digest(got, expected)


class UserRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: str = Field(min_length=1, max_length=64)
    display_name: str = Field(min_length=1, max_length=100)
    role: Role
    password_hash: str | None = None
    api_key: str | None = None  # demo and evaluation accounts only; production accounts have none
    disabled: bool = False


class UserStore:
    """Reads the users file again whenever it changes, so a disabled account is refused at once."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._stamp: tuple[int, int] | None = None
        self._users: dict[str, UserRecord] = {}

    def _fresh(self) -> dict[str, UserRecord]:
        try:
            stat = self.path.stat()
        except FileNotFoundError:
            self._stamp, self._users = None, {}
            return self._users
        stamp = (stat.st_mtime_ns, stat.st_size)
        if stamp != self._stamp:
            users = [UserRecord.model_validate(item) for item in _read(self.path)["users"]]
            self._users, self._stamp = {user.user_id: user for user in users}, stamp
        return self._users

    def get(self, user_id: str) -> UserRecord | None:
        return self._fresh().get(user_id)

    def by_api_key(self, key: str) -> UserRecord | None:
        found = None
        for user in self._fresh().values():
            if user.api_key is not None and secrets.compare_digest(user.api_key.encode(), key.encode()):
                found = user
        return found


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, data: dict) -> None:
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(tmp, path)


def _ask_password() -> str | None:
    first = getpass.getpass("Mot de passe (12 caractères minimum) : ")
    if len(first) < MIN_PASSWORD:
        print(f"Refusé : moins de {MIN_PASSWORD} caractères.", file=sys.stderr)
        return None
    if getpass.getpass("Encore une fois : ") != first:
        print("Refusé : les deux saisies diffèrent.", file=sys.stderr)
        return None
    return first


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Gérer les comptes de la recherche documentaire.")
    sub = parser.add_subparsers(dest="command", required=True)
    add = sub.add_parser("add", help="créer un compte")
    add.add_argument("user_id")
    add.add_argument("--role", required=True, choices=[role.value for role in Role])
    add.add_argument("--name", required=True)
    for name, text in (("disable", "désactiver un compte"), ("reset", "changer le mot de passe")):
        sub.add_parser(name, help=text).add_argument("user_id")
    args = parser.parse_args(argv)

    path = resolve_users_path()
    data = _read(path) if path.exists() else {"users": []}
    users = {item["user_id"]: item for item in data["users"]}
    if args.command == "add" and args.user_id in users:
        print(f"Refusé : le compte {args.user_id} existe déjà.", file=sys.stderr)
        return 2
    if args.command != "add" and args.user_id not in users:
        print(f"Refusé : pas de compte {args.user_id}.", file=sys.stderr)
        return 2
    if args.command == "disable":
        users[args.user_id]["disabled"] = True
    else:
        password = _ask_password()
        if password is None:
            return 2
        if args.command == "add":
            record = UserRecord(user_id=args.user_id, display_name=args.name, role=Role(args.role),
                                password_hash=hash_password(password))
            data["users"].append(record.model_dump(mode="json", exclude_none=True))
        else:
            users[args.user_id]["password_hash"] = hash_password(password)
    _write(path, data)
    print(f"Compte {args.user_id} : {args.command} fait.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
