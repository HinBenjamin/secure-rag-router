"""PDF drop from the site into the shared folder (public/, interne/, admin/). The nightly run makes it
searchable, exactly like a file copied there by hand."""

import os
import re
import unicodedata
from pathlib import Path
from uuid import uuid4

LEVELS = ("public", "interne", "admin")
MAX_BYTES = 50 * 1024 * 1024
_NAME_MAX = 200
# the shared folder is often a Windows (SMB) share: names Windows cannot open are refused
_WINDOWS_FORBIDDEN = set('<>:"|?*')
_WINDOWS_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


class DepotError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


def resolve_depot_path() -> Path | None:
    value = (os.getenv("DEPOT_PATH") or "").strip()
    return Path(value) if value else None


def slugify(filename: str) -> str:
    """Same rule as the pipeline (ingest.contract.slugify): two names with one slug block the nightly run."""
    stem = filename.rsplit(".", 1)[0] if "." in filename else filename
    ascii_text = unicodedata.normalize("NFKD", stem).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")


def check(niveau: str, nom: str) -> None:
    if niveau not in LEVELS:
        raise DepotError(422, "Niveau inconnu.")
    if (not nom or nom != nom.strip() or len(nom) > _NAME_MAX or len(nom.encode()) > 255 or nom.startswith(".")
            or "/" in nom or "\\" in nom or any(c in _WINDOWS_FORBIDDEN or unicodedata.category(c) in ("Cc", "Cf") for c in nom)
            or nom.rsplit(".", 1)[0].lower() in _WINDOWS_RESERVED
            or not nom.lower().endswith(".pdf") or not slugify(nom)):
        raise DepotError(422, "Nom de fichier refusé : un nom simple qui finit par .pdf, 200 caractères au plus.")


def save(root: Path, niveau: str, nom: str, data: bytes | bytearray) -> None:
    """Write through a hidden temporary file, then link to the final name: the nightly run never sees a
    partial PDF, and an existing name is never overwritten."""
    check(niveau, nom)
    if not data.startswith(b"%PDF-"):
        raise DepotError(415, "Ce fichier n'est pas un PDF.")
    slug = slugify(nom)
    for level in LEVELS:
        folder = root / level
        if not folder.is_dir():
            raise DepotError(503, "Dossier de dépôt indisponible.")
        if any(p.suffix.lower() == ".pdf" and slugify(p.name) == slug for p in folder.iterdir()):
            raise DepotError(409, "Un document de ce nom (ou d'un nom très proche) existe déjà.")
    temporary = root / niveau / f".depot-{uuid4().hex}.part"
    try:
        temporary.write_bytes(data)
        # shortcut: the name check above and this link are not atomic together; two drops of near names
        # in the same second could both pass. Fine for a few admins; lock if drops become frequent.
        os.link(temporary, root / niveau / nom)
    except FileExistsError:
        raise DepotError(409, "Un document de ce nom existe déjà.") from None
    except OSError:  # disk full, hard links not supported by the share…
        raise DepotError(503, "Écriture impossible dans le dossier de dépôt (voir avec la DSI).") from None
    finally:
        temporary.unlink(missing_ok=True)
