"""The value registry (valeurs.jsonl, changements.jsonl published by the pipeline), filtered by role.

``ValueInfo`` mirrors ``ValueRecord`` and ``ChangeInfo`` mirrors ``ChangeRecord`` in
doc-ingestion-pipeline/src/ingest/contract.py; ``fold_name`` and ``parse_number`` mirror the pipeline's:
keep the field names, limits and rules identical.

Every answer is computed from the values the role may see only: a disagreement, a change count or a
source never reveals that a value of a higher level exists.
"""

import os
import re
import unicodedata
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.core.security import Role, can_access

ValueSource = Literal["EMA", "FDA", "SC", "TGA", "ANSES", "EFSA"]
_ISO_DAY = r"^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$"
STALE_AFTER_DAYS = 60
_ACRONYM = re.compile(r"\s*\(([A-Z0-9-]{2,12})\)\s*$")
_DECIMAL_COMMA = {"ANSES"}
_LEADING_NUMBER = re.compile(r"^\d+(?:[.,]\d+)*")
_PER_DAY = re.compile(r"^(ng|µg|ug|mg|g)/(day|jour|j)$")
_FACTOR = {"ng": 1.0, "µg": 1e3, "ug": 1e3, "mg": 1e6, "g": 1e9}


class ValueInfo(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    substance: str = Field(min_length=1, max_length=200)
    cle: str = Field(min_length=1, max_length=120)
    type: Literal["AI", "DJA"]
    valeur: str = Field(min_length=1, max_length=40)
    unite: str = Field(default="", max_length=40)
    precision: str = Field(default="", max_length=300)
    source: ValueSource
    version: str = Field(pattern=_ISO_DAY)
    fichier: str = Field(min_length=1, max_length=200)
    pages: list[int] = Field(default_factory=list)
    lien: str = Field(default="", max_length=500)
    classification: Role
    citee: bool = False
    etat: Literal["tableau_officiel", "lue_deux_fois", "a_verifier"]
    raison: str = Field(default="", max_length=200)
    extrait: str = Field(min_length=1, max_length=2000)
    cas: str = Field(default="", max_length=20)
    autres_noms: list[str] = Field(default_factory=list)
    origine: str = Field(default="", max_length=200)


class ChangeInfo(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    cle: str = Field(min_length=1, max_length=120)
    substance: str = Field(min_length=1, max_length=200)
    source: ValueSource
    version: str = Field(pattern=_ISO_DAY)
    version_avant: str = Field(pattern=_ISO_DAY)
    genre: Literal["ajout", "retrait", "valeur", "precision", "origine"]
    avant: str = Field(default="", max_length=300)
    apres: str = Field(default="", max_length=300)
    classification: Role
    fichier: str = Field(min_length=1, max_length=200)
    nouveau: bool
    note: str = Field(default="", max_length=200)  # « peut-être renommée en … : vérifier »; never a merge


class SubstanceSummary(BaseModel):
    cle: str
    substance: str
    origine: str
    sources: list[str]


class CurrentValue(BaseModel):
    source: str
    origine: str = ""
    version: str
    valeur: str = ""
    unite: str = ""
    precision: str = ""
    etat: str = ""
    raison: str = ""
    lien: str = ""
    fichier: str = ""
    pages: list[int] = Field(default_factory=list)
    extrait: str = ""
    citee: bool = False
    absente: bool = False
    ecart: bool = False


class SourceAge(BaseModel):
    source: str
    version: str
    age_jours: int
    ancienne: bool


class SubstanceFiche(BaseModel):
    cle: str
    substance: str
    origine: str
    cas: str
    autres_noms: list[str]
    desaccord: bool
    en_vigueur: list[CurrentValue]
    provisoires: list[CurrentValue]
    historique: list[ChangeInfo]
    sources: list[SourceAge]


def fold_name(text: str) -> str:
    match = _ACRONYM.search(text)
    name = text[: match.start()] if match else text
    ascii_text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    ascii_text = re.sub(r"(?<=\d)[^a-z0-9](?=\d)", ",", ascii_text)
    return re.sub(r"[^a-z0-9,]", "", ascii_text)


def parse_number(valeur: str, source: str) -> float | None:
    text = re.sub(r"[\s\u00a0\u202f]", "", valeur)
    match = _LEADING_NUMBER.match(text)
    if not match:
        return None
    decimal, thousands = (",", ".") if source in _DECIMAL_COMMA else (".", ",")
    return float(match.group().replace(thousands, "").replace(decimal, "."))


def to_ng_per_day(valeur: str, unite: str, source: str) -> float | None:
    """The figure in ng/day, for comparisons only (never shown); None when the unit is not a daily mass."""
    unit = _PER_DAY.match("".join(unite.lower().replace("\u03bc", "µ").split()))
    number = parse_number(valeur, source)
    if unit is None or number is None:
        return None
    return number * _FACTOR[unit.group(1)]


def _provisional(value: ValueInfo) -> bool:
    return "provisoire" in value.precision.lower()


def _same(number: float) -> float:
    return float(f"{number:.9g}")  # equal to 1e-9 relative: 1500 and 1.5 µg/day are one value


def _env_path(name: str) -> Path | None:
    value = (os.getenv(name) or "").strip()
    return Path(value) if value else None


def resolve_values_path() -> Path | None:
    return _env_path("VALEURS_PATH")


def resolve_changes_path() -> Path | None:
    return _env_path("CHANGEMENTS_PATH")


def _read_jsonl(path: Path, model: type[BaseModel]) -> list:
    items = []
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                items.append(model.model_validate_json(line))
            except ValidationError as exc:
                raise ValueError(f"invalid {path.name} line {line_number}: {exc}") from exc
    return items


class Registry:
    def __init__(self, values: list[ValueInfo], changes: list[ChangeInfo]) -> None:
        self._values = values
        self._changes = changes

    @classmethod
    def from_jsonl(cls, values_path: Path, changes_path: Path | None) -> "Registry":
        changes = _read_jsonl(changes_path, ChangeInfo) if changes_path and changes_path.exists() else []
        return cls(_read_jsonl(values_path, ValueInfo), changes)

    def available(self) -> bool:
        return bool(self._values)

    def _visible(self, role: Role) -> list[ValueInfo]:
        return [v for v in self._values if can_access(role, v.classification)]

    def search(self, query: str, role: Role) -> list[SubstanceSummary]:
        wanted = fold_name(query)
        if not wanted:
            return []
        by_key: dict[str, list[ValueInfo]] = {}
        for value in self._visible(role):
            by_key.setdefault(value.cle, []).append(value)
        names = {cle: {fold_name(n) for v in rows for n in [v.substance, *v.autres_noms, v.cas] if n}
                 for cle, rows in by_key.items()}
        exact = [cle for cle, folded in names.items() if wanted in folded]
        found = exact or [cle for cle, folded in names.items() if any(wanted in name for name in folded)]
        summaries = []
        for cle in found:
            latest = max(by_key[cle], key=lambda v: v.version)
            summaries.append(SubstanceSummary(cle=cle, substance=latest.substance, origine=latest.origine,
                                              sources=sorted({v.source for v in by_key[cle]})))
        return sorted(summaries, key=lambda s: fold_name(s.substance))[:50]

    def fiche(self, cle: str, role: Role, today: date) -> SubstanceFiche | None:
        visible = self._visible(role)
        rows = [v for v in visible if v.cle == cle]
        if not rows:
            return None
        latest: dict[str, str] = {}
        for value in visible:
            latest[value.source] = max(latest.get(value.source, ""), value.version)
        current: list[CurrentValue] = []
        provisional: list[CurrentValue] = []
        for source in sorted(latest):
            here = [v for v in rows if v.source == source and v.version == latest[source]]
            shown = [CurrentValue(**v.model_dump(include=set(CurrentValue.model_fields))) for v in here]
            provisional += [c for c, v in zip(shown, here) if _provisional(v)]
            final = [c for c, v in zip(shown, here) if not _provisional(v)]
            if final:
                current += final
            elif not here:
                current.append(CurrentValue(source=source, version=latest[source], absente=True))
        numbers = [(c, to_ng_per_day(c.valeur, c.unite, c.source)) for c in current if not c.absente]
        comparable = [(c, _same(n)) for c, n in numbers if n is not None]
        counts = Counter(n for _, n in {(c.source, n) for c, n in comparable})  # one vote per source and value
        desaccord = len(counts) > 1
        if desaccord:
            top = counts.most_common(2)
            majority = top[0][0] if top[0][1] > top[1][1] else None  # a tie highlights every value
            for c, n in comparable:
                c.ecart = majority is None or n != majority
        by_age = sorted(rows, key=lambda v: v.version, reverse=True)  # a list may omit the CAS or origin another gives
        return SubstanceFiche(
            cle=cle, substance=by_age[0].substance, origine=next((v.origine for v in by_age if v.origine), ""),
            cas=next((v.cas for v in by_age if v.cas), ""),
            autres_noms=sorted({n for v in rows for n in v.autres_noms}), desaccord=desaccord,
            en_vigueur=current, provisoires=provisional,
            historique=sorted((c for c in self._changes if c.cle == cle and can_access(role, c.classification)),
                              key=lambda c: c.version, reverse=True),
            sources=[SourceAge(source=s, version=v, age_jours=(today - date.fromisoformat(v)).days,
                               ancienne=(today - date.fromisoformat(v)).days > STALE_AFTER_DAYS)
                     for s, v in sorted(latest.items())],
        )

    def new_changes(self, role: Role) -> list[ChangeInfo]:
        return [c for c in self._changes if c.nouveau and can_access(role, c.classification)]
