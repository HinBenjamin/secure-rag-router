from datetime import date
from pathlib import Path

import pytest

from src.core.security import Role
from src.domain.registry import ChangeInfo, Registry, ValueInfo, parse_number, to_ng_per_day
from src.domain.retriever import Retriever


def _value(source: str, version: str, cle: str, substance: str, valeur: str, **extra) -> ValueInfo:
    fields = dict(substance=substance, cle=cle, type="AI", valeur=valeur, unite="ng/day", source=source,
                  version=version, fichier=f"{version}-{source.lower()}.html", classification="public",
                  etat="tableau_officiel", extrait=f"{substance} | {valeur} ng/day")
    return ValueInfo(**{**fields, **extra})


def _change(source: str, version: str, cle: str, substance: str, genre: str, classification: str = "public") -> ChangeInfo:
    return ChangeInfo(cle=cle, substance=substance, source=source, version=version, version_avant="2026-01-10",
                      genre=genre, classification=classification, fichier=f"{version}-{source.lower()}.html", nouveau=True)


NDMA = dict(cle="cas:62-75-9", substance="N-nitrosodimethylamine", cas="62-75-9", autres_noms=["NDMA"])


@pytest.fixture
def registry() -> Registry:
    ndma = {k: v for k, v in NDMA.items() if k not in ("cle", "substance")}
    return Registry([
        _value("FDA", "2026-01-10", NDMA["cle"], NDMA["substance"], "96", **ndma),
        _value("FDA", "2026-01-10", "nom:nnitrosofoo", "N-nitroso-foo", "1500"),
        _value("FDA", "2026-09-24", NDMA["cle"], NDMA["substance"], "96", **ndma),
        _value("FDA", "2026-09-24", "nom:nnitrosobar", "N-nitroso-bar", "178", precision="provisoire"),
        _value("SC", "2026-03-11", NDMA["cle"], NDMA["substance"], "96", **ndma),
        _value("EMA", "2026-11-04", NDMA["cle"], NDMA["substance"], "26.5", classification="interne", **ndma),
        _value("EMA", "2026-11-04", "nom:nnitrososecret", "N-nitroso-secret", "18", classification="interne"),
    ], [
        _change("FDA", "2026-09-24", "nom:nnitrosofoo", "N-nitroso-foo", "retrait"),
        _change("EMA", "2026-11-04", "nom:nnitrososecret", "N-nitroso-secret", "ajout", "interne"),
    ])


def _ecarts(numbers: list[str]) -> list[bool]:
    sources = ["EMA", "FDA", "SC", "TGA"][: len(numbers)]
    registry = Registry([_value(s, "2026-01-10", "nom:x", "X", n) for s, n in zip(sources, numbers)], [])
    return [v.ecart for v in registry.fiche("nom:x", Role.ADMIN, date(2026, 1, 11)).en_vigueur]


def test_search_exact_ignores_case_and_accents_and_finds_acronym_and_cas(registry: Registry) -> None:
    for query in ("N-NITROSODIMÉTHYLAMINE", "ndma", "62-75-9"):
        assert [s.cle for s in registry.search(query, Role.ADMIN)] == ["cas:62-75-9"]


def test_search_partial_lists_candidates(registry: Registry) -> None:
    assert {s.cle for s in registry.search("nitroso", Role.ADMIN)} >= {"cas:62-75-9", "nom:nnitrosofoo"}


def test_current_is_latest_version_per_source_and_absent_when_dropped(registry: Registry) -> None:
    fiche = registry.fiche("nom:nnitrosofoo", Role.ADMIN, date(2026, 10, 1))
    fda = next(v for v in fiche.en_vigueur if v.source == "FDA")
    assert (fda.version, fda.absente) == ("2026-09-24", True)
    assert [(c.genre, c.version) for c in fiche.historique] == [("retrait", "2026-09-24")]


def test_disagreement_ignores_provisional_and_unconvertible(registry: Registry) -> None:
    fiche = registry.fiche("nom:nnitrosobar", Role.ADMIN, date(2026, 10, 1))
    assert fiche.desaccord is False
    assert [v.precision for v in fiche.provisoires] == ["provisoire"]
    assert all(v.source != "FDA" for v in fiche.en_vigueur)  # only provisional there: not « absente »


def test_minority_value_highlighted_tie_highlights_all() -> None:
    assert _ecarts(["96", "96", "26.5"]) == [False, False, True]
    assert _ecarts(["96", "26.5"]) == [True, True]
    assert _ecarts(["96", "96"]) == [False, False]


def test_number_parsing_follows_source_locale() -> None:
    assert parse_number("1,500", "FDA") == 1500
    assert parse_number("0,003", "ANSES") == 0.003
    assert to_ng_per_day("1.5", "µg/day", "FDA") == 1500
    assert to_ng_per_day("1 500", "ng/jour", "FDA") == 1500
    assert to_ng_per_day("3", "mg/kg pc/j", "ANSES") is None


def test_public_sees_no_trace_of_interne_values(registry: Registry) -> None:
    today = date(2026, 10, 1)
    fiche = registry.fiche("cas:62-75-9", Role.PUBLIC, today)
    assert fiche.desaccord is False
    assert "EMA" not in {s.source for s in fiche.sources} | {v.source for v in fiche.en_vigueur}
    assert registry.search("n-nitroso-secret", Role.PUBLIC) == []
    assert registry.fiche("nom:nnitrososecret", Role.PUBLIC, today) is None
    assert all(c.source != "EMA" for c in registry.new_changes(Role.PUBLIC))
    assert registry.fiche("cas:62-75-9", Role.ADMIN, today).desaccord is True


def test_source_older_than_60_days_is_flagged(registry: Registry) -> None:
    ages = {s.source: s for s in registry.fiche("cas:62-75-9", Role.ADMIN, date(2026, 11, 23)).sources}
    assert (ages["FDA"].age_jours, ages["FDA"].ancienne) == (60, False)
    later = {s.source: s for s in registry.fiche("cas:62-75-9", Role.ADMIN, date(2026, 11, 24)).sources}
    assert later["FDA"].ancienne is True


def test_invalid_line_names_its_number(tmp_path: Path) -> None:
    (tmp_path / "v.jsonl").write_text('{"substance": "x"}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="line 1"):
        Registry.from_jsonl(tmp_path / "v.jsonl", None)


def test_empty_corpus_finds_nothing() -> None:
    assert Retriever([]).match_all("nitroso", Role.ADMIN) == []
    assert Retriever([]).search("nitroso", Role.ADMIN, 4) == []


def test_fiche_cas_comes_from_any_source_that_gives_it() -> None:
    registry = Registry([_value("SC", "2026-03-11", "cas:62-75-9", "N-nitrosodimethylamine", "96", cas="62-75-9",
                                origine="ranitidine"),
                         _value("FDA", "2026-09-24", "cas:62-75-9", "N-Nitrosodimethylamine", "96")], [])
    fiche = registry.fiche("cas:62-75-9", Role.ADMIN, date(2026, 10, 1))
    assert (fiche.cas, fiche.origine) == ("62-75-9", "ranitidine")


def test_origin_change_is_a_known_kind() -> None:
    assert _change("SC", "2026-03-11", "cas:73486-81-4", "x", "origine").genre == "origine"


def test_two_rows_of_one_source_count_once_in_the_vote() -> None:
    # Health Canada lists N-nitroso-nortriptyline twice (amitriptyline, nortriptyline): two agencies, a tie
    registry = Registry([_value("SC", "2026-03-11", "cas:x", "N", "18", origine="Amitriptyline"),
                         _value("SC", "2026-03-11", "cas:x", "N", "18", origine="Nortriptyline"),
                         _value("FDA", "2026-09-24", "cas:x", "N", "26.5")], [])
    fiche = registry.fiche("cas:x", Role.ADMIN, date(2026, 10, 1))
    assert [(v.source, v.origine, v.ecart) for v in fiche.en_vigueur] == [
        ("FDA", "", True), ("SC", "Amitriptyline", True), ("SC", "Nortriptyline", True)]


def test_change_note_is_loaded(tmp_path: Path) -> None:
    import json

    (tmp_path / "v.jsonl").write_text(_value("EMA", "2026-10-01", "nom:x", "x", "400").model_dump_json() + "\n", encoding="utf-8")
    base = {k: v for k, v in _change("EMA", "2026-10-01", "nom:x", "x", "retrait").model_dump().items() if k != "note"}
    note = "peut-être renommée en « y » (même médicament d'origine, même limite) : vérifier"
    (tmp_path / "c.jsonl").write_text(json.dumps({**base, "note": note}) + "\n" + json.dumps(base) + "\n", encoding="utf-8")
    registry = Registry.from_jsonl(tmp_path / "v.jsonl", tmp_path / "c.jsonl")
    assert [c.note for c in registry.new_changes(Role.ADMIN)] == [note, ""]


def test_nmi_does_not_vote_and_stays_shown() -> None:  # Review Focus 4
    registry = Registry([_value("EMA", "2026-10-01", "cas:y", "N-nitroso-ramipril", "NMI", unite=""),
                         _value("FDA", "2026-09-24", "cas:y", "N-nitroso-ramipril", "1500"),
                         _value("SC", "2026-03-11", "cas:y", "N-nitroso-ramipril", "1500")], [])
    fiche = registry.fiche("cas:y", Role.PUBLIC, date(2026, 12, 20))
    assert fiche.desaccord is False
    assert [(v.valeur, v.ecart) for v in fiche.en_vigueur if v.source == "EMA"] == [("NMI", False)]
