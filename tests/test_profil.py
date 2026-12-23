import json
import re
import unicodedata

import pytest

from src.core.profil import load_profil, resolve_profil
from src.core.security import Role
from src.domain.documents import DocumentIndex


def _fold(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


def test_generique_has_no_domain_words():
    p = load_profil("generique")
    blob = json.dumps(p.interface, ensure_ascii=False) + p.refus + p.domaine
    assert not re.search(r"avis|saisine|anses|veille", _fold(blob))


def test_anses_keeps_current_texts():
    i = load_profil("anses").interface
    assert i["fiche"] == "Fiche de l'avis" and i["non_integres_n"]["plusieurs"] == "{n} avis non intégrés"
    assert i["profils"]["interne"] == "Chargé de veille" and i["niveaux"]["admin"] == "Direction"
    assert load_profil("anses").refus == "Les avis fournis ne permettent pas de répondre."


def test_both_profiles_have_the_same_keys():
    a, g = load_profil("anses").interface, load_profil("generique").interface
    assert a.keys() == g.keys()


def test_default_and_env(monkeypatch, tmp_path):
    monkeypatch.delenv("PROFIL", raising=False)
    monkeypatch.delenv("PROFIL_PATH", raising=False)
    assert resolve_profil().interface["fiche"] == "Fiche du document"
    monkeypatch.setenv("PROFIL", "anses")
    assert resolve_profil().interface["fiche"] == "Fiche de l'avis"
    client = tmp_path / "c.toml"
    client.write_text('[interface]\nfiche = "Fiche de la note"\n[resume]\nfin = "intertitre"\n', encoding="utf-8")
    monkeypatch.setenv("PROFIL_PATH", str(client))
    p = resolve_profil()
    assert p.interface["fiche"] == "Fiche de la note" and p.interface["chercher_dans"] == "Chercher dans ce document"


@pytest.mark.parametrize("text", [
    '[interface]\ninconnu = "x"\n',
    '[interface.dans_n]\nun = "dans avis"\nplusieurs = "dans {n} avis"\n',
    '[interface.dans_n]\nun = "dans {n} avis"\n',
    '[interface]\nfiche = 3\n',
    '[interface.niveaux]\nautre = "x"\n',
    '[ia]\nautre = "x"\n',
    '[ia]\nrefus = ""\n',
    '[autre]\nx = 1\n',
])
def test_invalid_site_profile_raises(tmp_path, text):
    f = tmp_path / "p.toml"
    f.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError):
        load_profil(path=f)


def test_unknown_name_raises():
    with pytest.raises(ValueError):
        load_profil("../anses")


def test_documents_jsonl_from_1_1_0_still_loads(tmp_path):
    path = tmp_path / "documents.jsonl"
    path.write_text(json.dumps({"file": "a.pdf", "title": "Avis", "saisine": "2021-SA-0123", "published_at": "2021-03-12",
                                "classification": "public", "conclusions": "L'Agence recommande."}) + "\n", encoding="utf-8")
    info = DocumentIndex.from_jsonl(path).get("a.pdf", Role.PUBLIC)
    assert info.reference == "2021-SA-0123" and info.summary.startswith("L'Agence")
    assert set(info.model_dump()) >= {"reference", "summary"} and "saisine" not in info.model_dump()
