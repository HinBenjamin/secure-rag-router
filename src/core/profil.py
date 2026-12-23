"""Profile: the texts that name the kind of document (pages, AI refusal sentence).

PROFIL_PATH (a client's file) wins over PROFIL (a bundled name, default "generique"). A missing key
takes the generique value; an unknown key or a counted phrase without {n} stops the start-up.
"""

import copy
import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

_BUNDLED = Path(__file__).resolve().parent.parent / "profils"
_PIPELINE_SECTIONS = {"reference", "titre", "resume"}  # read by the ingestion pipeline from the same file


@dataclass(frozen=True)
class SiteProfil:
    interface: dict[str, str | dict[str, str]]
    refus: str
    domaine: str


def _read(path: Path) -> dict:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ValueError(f"profil illisible {path}: {exc}") from exc


def _merge(base: dict, data: dict, where: str) -> None:
    """Overwrite base with data, refusing keys or types that generique.toml does not have."""
    for key, value in data.items():
        if key not in base:
            raise ValueError(f"profil : clé inconnue {where}{key}")
        if isinstance(base[key], dict):
            if not isinstance(value, dict):
                raise ValueError(f"profil : {where}{key} doit être une table")
            if key.endswith("_n") and set(value) != {"un", "plusieurs"}:  # never mix one form from another profile
                raise ValueError(f"profil : {where}{key} doit donner « un » et « plusieurs »")
            _merge(base[key], value, f"{where}{key}.")
        elif not isinstance(value, str):
            raise ValueError(f"profil : {where}{key} doit être un texte")
        else:
            base[key] = value


def load_profil(name: str | None = None, path: Path | None = None) -> SiteProfil:
    base = _read(_BUNDLED / "generique.toml")
    if path is None:
        name = name or "generique"
        if not re.fullmatch(r"[a-z0-9_-]+", name) or not (_BUNDLED / f"{name}.toml").exists():
            raise ValueError(f"profil inconnu : {name!r}")
        path = _BUNDLED / f"{name}.toml"
    merged = copy.deepcopy(base)
    data = {key: value for key, value in _read(path).items() if key not in _PIPELINE_SECTIONS}
    _merge(merged, data, "")
    for key, value in merged["interface"].items():
        if key.endswith("_n") and not all("{n}" in value[form] for form in ("un", "plusieurs")):
            raise ValueError(f"profil {path}: interface.{key} doit contenir {{n}} au singulier et au pluriel")
    if not merged["ia"]["refus"].strip():
        raise ValueError(f"profil {path}: ia.refus est vide")
    return SiteProfil(interface=merged["interface"], refus=merged["ia"]["refus"], domaine=merged["ia"]["domaine"])


def resolve_profil() -> SiteProfil:
    path = (os.getenv("PROFIL_PATH") or "").strip()
    return load_profil(path=Path(path)) if path else load_profil((os.getenv("PROFIL") or "").strip() or None)
