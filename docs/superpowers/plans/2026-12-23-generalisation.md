# Généralisation — plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal :** l'outil traite des PDF quelconques ; tout ce qui est propre à l'Anses passe dans un profil TOML (`PROFIL=anses`), et le profil `anses` reproduit exactement le comportement de `anses-1.1.0`.

**Architecture :** chaque dépôt a un petit chargeur de profil (`tomllib`) et embarque `generique.toml` et `anses.toml` dans son paquet. Le pipeline lit `[reference]`, `[titre]`, `[resume]` ; le site lit `[interface]` et `[ia]`. Le contrat `documents.jsonl` renomme `saisine` → `reference` et `conclusions` → `summary` ; le site lit encore les anciens noms.

**Tech Stack :** Python 3.12, pydantic v2, FastAPI, Docling (pipeline), pytest, page HTML + JS sans framework.

**Spec :** `docs/superpowers/specs/2026-12-23-generalisation-design.md` (dépôt `rag_fast`).

## Global Constraints

- Aucune nouvelle dépendance : `tomllib` de la bibliothèque standard.
- Sélection : `PROFIL_PATH` (fichier) prioritaire, sinon `PROFIL` (nom embarqué), sinon `generique`. Nom inconnu, clé inconnue, regex invalide, valeur hors liste : `ValueError` au démarrage.
- Une clé absente d'un profil prend la valeur de `generique.toml`.
- Profil `anses` : sorties et textes affichés identiques à `anses-1.1.0` (seuls changent les noms de champs `reference` / `summary` et `prompt_version` = `v4`).
- Profil `generique` : aucune occurrence de « avis », « saisine », « Anses », « veille » (casse et accents ignorés) dans les pages de recherche, connexion, registre (hors données du registre), `/v1/profil` et le prompt.
- Phrases d'interface entières ; phrases avec un nombre = table `{ un = "…", plusieurs = "…" }` avec `{n}`. Textes posés par `textContent`, jamais `innerHTML`.
- Français seulement. Couches de sécurité inchangées (droits, plafond IA, passerelle, journal).
- Branches : `feat/generalisation` dans `rag_fast` (existe, porte la spec) et dans `doc-ingestion-pipeline` (à créer depuis `main`).
- Tests : `rag_fast` → `.venv/bin/python -m pytest -q` ; pipeline → `uv run pytest -q`.
- Commits par chemins explicites, jamais `git add -A`. Ne jamais commiter `.env`, des PDF, des données générées, ni `docs/superpowers/specs/2026-12-19-registre-valeurs-design.md`.

## Review Focus

1. **Un `documents.jsonl` publié par la 1.1.0** (`saisine`, `conclusions`) chargé par le nouveau site : attendu, lu sans erreur, fiche affichée (tâche 3).
2. **Profil client invalide** (clé inconnue, regex invalide, phrase comptée sans `{n}`, `fin` hors liste) : attendu, `ValueError` au démarrage, jamais un site à moitié traduit (tâches 1 et 3).
3. **`PROMPT_VERSION=v3` avec le profil `generique`** : la phrase de refus attendue n'est pas dans le prompt ; attendu, refus de démarrer (tâche 4).
4. **Ordre de mise à jour** : un site 1.1.0 (`extra="forbid"`) devant un corpus publié par le nouveau pipeline refuse `reference` / `summary`. Attendu : la doc impose « site d'abord » (tâche 6) ; le nouveau site lit les deux formats (tâche 3).
5. **Texte de profil contenant du HTML** (`<b>`) : attendu, affiché tel quel (tâche 5).

---

## Dépôt `doc-ingestion-pipeline`

### Task 1: chargeur de profil du pipeline

**Files :**
- Create : `src/ingest/profil.py`, `src/ingest/profils/generique.toml`, `src/ingest/profils/anses.toml`
- Modify : `pyproject.toml` seulement si le build n'embarque pas les `.toml` du paquet (vérifier)
- Test : `tests/test_profil.py`

**Interfaces :**
- Produces :
  - `Profil` (dataclass gelée) : `reference_motif: re.Pattern | None`, `reference_format: str`, `reference_introuvable: str`, `titre_ancre: str`, `titre_marqueur: str`, `titre_prefixe: str`, `resume_titres: tuple[str, ...]`, `resume_prefere: tuple[str, ...]`, `resume_fin: Literal["majuscules", "intertitre"]`, `resume_introuvable: str`.
  - `load_profil(name: str | None = None, path: Path | None = None) -> Profil`
  - `resolve_profil() -> Profil` (lit `PROFIL_PATH`, puis `PROFIL`).

Contenu des fichiers (clés exactes) :

```toml
# generique.toml
[reference]
motif = ""            # vide : pas de référence, pas d'avertissement
format = ""
introuvable = "référence introuvable"
[titre]
ancre = ""            # vide : premier titre, puis premier intertitre
marqueur = ""
prefixe = ""
[resume]
titres = ["conclusion", "synthese", "resume"]
prefere = []
fin = "intertitre"
introuvable = "résumé introuvable"
```

```toml
# anses.toml
[reference]
motif = '\b(\d{4})\s*-\s*SA\s*-\s*(\d{4})\b'
format = "{1}-SA-{2}"
introuvable = "saisine introuvable"
[titre]
ancre = "avis"
marqueur = "relatif"
prefixe = "Avis "
[resume]
titres = ["conclusion"]
prefere = ["agence", "anses"]
fin = "majuscules"
introuvable = "conclusions introuvables"
```

- [ ] **Étape 1 : tests qui échouent** (`tests/test_profil.py`)

```python
def test_default_is_generique(monkeypatch):
    monkeypatch.delenv("PROFIL", raising=False); monkeypatch.delenv("PROFIL_PATH", raising=False)
    p = resolve_profil()
    assert p.reference_motif is None and p.resume_fin == "intertitre"

def test_anses_profile():
    p = load_profil("anses")
    assert p.reference_motif.search("saisine 2021 - SA - 0123") and p.reference_format == "{1}-SA-{2}"
    assert (p.titre_ancre, p.titre_marqueur, p.titre_prefixe) == ("avis", "relatif", "Avis ")
    assert p.resume_prefere == ("agence", "anses") and p.resume_fin == "majuscules"

def test_client_file_overrides_and_inherits(tmp_path):
    f = tmp_path / "client.toml"; f.write_text('[resume]\nintrouvable = "synthèse introuvable"\n', encoding="utf-8")
    p = load_profil(path=f)
    assert p.resume_introuvable == "synthèse introuvable" and p.resume_titres == ("conclusion", "synthese", "resume")

@pytest.mark.parametrize("text", ['[reference]\nmotif = "("\n', '[resume]\nfin = "page"\n', '[autre]\nx = 1\n', '[resume]\ninconnu = 1\n'])
def test_invalid_profile_raises(tmp_path, text):
    f = tmp_path / "p.toml"; f.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError):
        load_profil(path=f)

def test_unknown_name_raises():
    with pytest.raises(ValueError):
        load_profil("inconnu")
```

- [ ] **Étape 2 :** `uv run pytest -q tests/test_profil.py` → échec à l'import.
- [ ] **Étape 3 : implémenter** `src/ingest/profil.py` (fusion section par section sur `generique.toml`, validation des clés contre `generique.toml`, `re.compile` du motif non vide).
- [ ] **Étape 4 :** `uv run pytest -q` → tout passe. Vérifier que les `.toml` sont dans le paquet installé (`uv build` puis lister le wheel, ou la config du build) ; sinon ajouter la règle d'inclusion à `pyproject.toml`.
- [ ] **Étape 5 : commit** `feat(profil): profile loader with generique and anses profiles`.

### Task 2: métadonnées, synthèse et contrat selon le profil

**Files :**
- Modify : `src/ingest/metadata.py`, `src/ingest/docling_extract.py`, `src/ingest/contract.py`, `src/ingest/inbox.py`, `src/ingest/quality.py`, `src/ingest/cli.py`, `README.md`
- Test : tests existants qui citent `saisine` / `conclusions` (`tests/conftest.py`, `test_inbox.py`, `test_quality.py`, `test_extract.py`, `test_manifest.py`, `test_fetch.py`) + nouveaux tests dans `tests/test_extract.py` et `tests/test_inbox.py`

**Interfaces :**
- Consumes : `Profil`, `resolve_profil` (tâche 1).
- Produces :
  - `find_reference(text: str, profil: Profil) -> str` (remplace `find_saisine` ; format `{1}`, `{2}`… = groupes).
  - `pick_title(lines, profil: Profil) -> str` ; `describe(doc, item, overrides, profil: Profil)`.
  - `extract_summary(doc, profil: Profil) -> str` (remplace `extract_conclusions`).
  - `SourceInfo.reference` ; `DocumentRecord.reference`, `DocumentRecord.summary` ; `DocStats.summary` dans `quality.py`.
  - `load_overrides` : colonne `reference` **ou** `saisine` (si les deux, `reference` gagne) ; clé produite `reference`.
  - `ManifestEntry.saisine` reste ; `cli._items` la passe en `reference`.
  - Avertissements : `f"{file} : {profil.reference_introuvable}"` seulement si `reference_motif` n'est pas `None` ; `f"{file} : {profil.resume_introuvable}"`.
  - `cli` résout le profil une fois (`resolve_profil()`) et le passe partout.

- [ ] **Étape 1 : tests qui échouent.** Adapter les tests existants aux nouveaux noms en passant `load_profil("anses")` là où ils vérifient le comportement Anses (mêmes valeurs attendues qu'avant). Ajouter :

```python
def test_generic_profile_has_no_reference_and_no_warning(...):  # describe() avec load_profil("generique")
    assert source.reference == "" and not any("introuvable" in w and "référence" in w for w in warnings)

def test_generic_title_falls_back_to_first_title(): ...  # lignes [("heading", "AVIS"), ("text", "relatif à X")] -> pas de "Avis relatif à X"

def test_summary_ends_at_next_heading_with_intertitre(): ...  # "Conclusion" puis "Discussion" en minuscules : s'arrête avant "Discussion"
def test_summary_runs_past_lowercase_heading_with_majuscules(): ...  # même document, profil anses : continue (règle actuelle)

def test_overrides_accept_saisine_or_reference_column(tmp_path): ...  # les deux CSV donnent {"reference": "2021-SA-0123"}
```

- [ ] **Étape 2 :** `uv run pytest -q` → échecs attendus (noms et fonctions absents).
- [ ] **Étape 3 : implémenter.** `pick_title` : la règle « ancre puis marqueur » ne s'applique que si `titre_ancre` est non vide. `extract_summary` : candidats = intertitres contenant un mot de `resume_titres` (texte replié) ; préférés = ceux qui contiennent un mot de `resume_prefere` ; fin selon `resume_fin` (`majuscules` = `_ends_conclusions` actuel ; `intertitre` = tout intertitre suivant ou un marqueur d'annexe). README : section « Profils ».
- [ ] **Étape 4 :** `uv run pytest -q` → tout passe.
- [ ] **Étape 5 : contrôle de non-régression sur les avis du dépôt.** Lancer la préparation avec `PROFIL=anses` sur la même entrée que `data/published/current` (conversions en cache), dans un dossier temporaire, puis comparer :

Run : un script qui charge l'ancien et le nouveau `documents.jsonl`, renomme `saisine`→`reference` et `conclusions`→`summary` dans l'ancien, et compare ; puis `cmp` des deux `corpus.jsonl`.
Expected : aucune différence. Si le cache de conversion manque et que la reconversion dépasse 15 minutes, faire la comparaison sur les PDF de test du dépôt et le noter dans le ledger.

- [ ] **Étape 6 : commit** `feat(profil): reference, title and summary rules come from the profile; reference/summary fields`.

---

## Dépôt `rag_fast`

### Task 3: chargeur de profil du site et champs renommés

**Files :**
- Create : `src/core/profil.py`, `src/profils/generique.toml`, `src/profils/anses.toml`
- Modify : `src/domain/documents.py`, `src/api/schemas.py`, `src/api/main.py`
- Test : `tests/test_profil.py` ; `tests/test_documents.py`, `tests/test_api.py`, `tests/test_access_log.py` (renommages)

**Interfaces :**
- Produces :
  - `SiteProfil` (dataclass gelée) : `interface: dict[str, str | dict[str, str]]`, `refus: str`, `domaine: str`.
  - `load_profil(name: str | None = None, path: Path | None = None) -> SiteProfil` ; `resolve_profil() -> SiteProfil`.
  - `DocumentInfo.reference` (lit aussi `saisine`), `DocumentInfo.summary` (lit aussi `conclusions`) ; sortie JSON : `reference`, `summary`.
  - `SearchHit.reference` (remplace `saisine`).
  - `create_app(..., profil: SiteProfil | None = None)` ; défaut `resolve_profil()`.

Clés de `[interface]` (valeurs exactes du profil `anses` = textes actuels de `search.html`, `login.html`, `values.html`) :

| Clé | `anses` | `generique` |
|---|---|---|
| `outil` | Recherche dans les avis | Recherche documentaire |
| `exemple` | glyphosate LMR, 94-75-7, 2021-SA-0123… | contrat fournisseur, 2024-015, article 12… |
| `aide_aucun` | Vérifiez l'orthographe, ou essayez un autre nom (nom commercial, numéro CAS). | Vérifiez l'orthographe, ou essayez un autre terme. |
| `fiche` | Fiche de l'avis | Fiche du document |
| `fiche_indisponible` | La fiche de cet avis n'est pas disponible pour votre profil. | La fiche de ce document n'est pas disponible pour votre profil. |
| `chercher_dans` | Chercher dans cet avis | Chercher dans ce document |
| `chercher_partout` | Chercher dans tous les avis | Chercher dans tous les documents |
| `aucun_dans` | dans cet avis. | dans ce document. |
| `aucun_partout` | dans les avis auxquels vous avez accès. | dans les documents auxquels vous avez accès. |
| `reference` | Saisine | Référence |
| `reference_absente` | non renseignée | non renseignée |
| `resume` | Conclusions et recommandations | Résumé |
| `resume_absent` | Section « Conclusions et recommandations » non trouvée dans ce document. | Résumé non trouvé dans ce document. |
| `question_portee` | Revenir à tous les avis pour poser une question | Revenir à tous les documents pour poser une question |
| `reponse_source` | Réponse générée à partir des avis publics — vérifiez les pages citées | Réponse générée à partir des documents publics — vérifiez les pages citées |
| `reponse_internes` | Les avis internes ne sont pas utilisés pour les réponses générées. | Les documents internes ne sont pas utilisés pour les réponses générées. |
| `dans_n` | `{un = "dans {n} avis", plusieurs = "dans {n} avis"}` | `{un = "dans {n} document", plusieurs = "dans {n} documents"}` |
| `total_n` | `{un = "{n} avis", plusieurs = "{n} avis"}` | `{un = "{n} document", plusieurs = "{n} documents"}` |
| `non_integres_n` | `{un = "{n} avis non intégré", plusieurs = "{n} avis non intégrés"}` | `{un = "{n} document non intégré", plusieurs = "{n} documents non intégrés"}` |
| `[interface.niveaux]` | public = Public, interne = Interne, admin = Direction | public = Public, interne = Interne, admin = Restreint |
| `[interface.profils]` | public = Conseiller terrain, interne = Chargé de veille, admin = Direction | public = Accès public, interne = Accès interne, admin = Accès complet |

`[ia]` : `refus` (anses : `Les avis fournis ne permettent pas de répondre.` ; générique : `Les documents fournis ne permettent pas de répondre.`), `domaine` (anses : `de veille scientifique et réglementaire` ; générique : chaîne vide).

Si la relecture des trois pages trouve une autre phrase visible qui nomme le type de document, l'ajouter au tableau (ledger : `Ruling`).

- [ ] **Étape 1 : tests qui échouent.**

```python
def test_generique_has_no_domain_words():
    p = load_profil("generique"); blob = json.dumps(p.interface, ensure_ascii=False) + p.refus + p.domaine
    assert not re.search(r"avis|saisine|anses|veille", _fold(blob))

def test_anses_keeps_current_texts():
    i = load_profil("anses").interface
    assert i["fiche"] == "Fiche de l'avis" and i["non_integres_n"]["plusieurs"] == "{n} avis non intégrés"

@pytest.mark.parametrize("text", ['[interface]\ninconnu = "x"\n', '[interface.dans_n]\nun = "dans avis"\nplusieurs = "dans {n} avis"\n', '[ia]\nautre = "x"\n'])
def test_invalid_site_profile_raises(tmp_path, text): ...  # ValueError

def test_documents_jsonl_from_1_1_0_still_loads(tmp_path):  # ligne avec "saisine" et "conclusions"
    info = DocumentIndex.from_jsonl(path).get("a.pdf", Role.PUBLIC)
    assert info.reference == "2021-SA-0123" and info.summary.startswith("L'Agence")
```

- [ ] **Étape 2 :** `.venv/bin/python -m pytest -q tests/test_profil.py tests/test_documents.py` → échec.
- [ ] **Étape 3 : implémenter.** `validation_alias=AliasChoices("reference", "saisine")` (idem `summary` / `conclusions`) ; renommer dans `schemas.py`, `main.py` et les tests existants.
- [ ] **Étape 4 :** `.venv/bin/python -m pytest -q` → tout passe.
- [ ] **Étape 5 : commit** `feat(profil): site profile loader; reference/summary fields, 1.1.0 files still read`.

### Task 4: prompt v4 et phrase de refus du profil

**Files :**
- Create : `src/prompts/v4_system.txt`
- Modify : `src/core/router.py`, `src/api/main.py`, `evals/answers_eval.py`, `.env.example`
- Test : `tests/test_router_citations.py`, `tests/test_api.py`, `tests/test_answers_eval.py`

**Interfaces :**
- Consumes : `SiteProfil.refus`, `SiteProfil.domaine` (tâche 3).
- Produces :
  - `PROMPT_VERSION = "v4"` ; `REFUSAL_TEXT` reste, = phrase générique (défaut du routeur).
  - `load_system_prompt(version, profil: SiteProfil | None = None) -> str` : remplace `{domaine}` et `{refus}` dans `v4` ; `v1`–`v3` inchangés.
  - `Router(..., refusal_text: str = REFUSAL_TEXT)` ; refus local sans passage et détection `_is_refusal` utilisent `refusal_text`.
  - `create_app` : `ValueError("prompt does not contain the profile refusal sentence")` si `profil.refus` n'est pas dans le prompt chargé ; réponse refusée = `profil.refus`.
  - `evals/answers_eval.py` : phrase de refus du profil résolu.

`v4_system.txt` = `v3_system.txt` avec la 1re ligne `Tu es un assistant documentaire {domaine}.` et la règle 2 `… réponds exactement : {refus}`. Avec `domaine` vide, pas d'espace avant le point.

- [ ] **Étape 1 : tests qui échouent.**

```python
def test_v4_prompt_takes_profile_sentences():
    p = load_system_prompt("v4", load_profil("anses"))
    assert "Les avis fournis ne permettent pas de répondre." in p and "de veille scientifique" in p
    g = load_system_prompt("v4", load_profil("generique"))
    assert "Les documents fournis" in g and "assistant documentaire." in g and "{" not in g

def test_router_uses_its_refusal_text(): ...  # Router(refusal_text="X.") ; passages=[] -> answer "X." et refused

def test_v3_with_generique_refuses_to_start(monkeypatch):
    monkeypatch.setenv("PROMPT_VERSION", "v3")
    with pytest.raises(ValueError, match="refusal"):
        create_app(gateway=FakeGateway(), settings=TEST_SETTINGS, profil=load_profil("generique"))
```

- [ ] **Étape 2 :** lancer ces tests → échec.
- [ ] **Étape 3 : implémenter.** Mettre à jour `.env.example` (`PROMPT_VERSION` défaut `v4`, `PROFIL`, `PROFIL_PATH`).
- [ ] **Étape 4 :** `.venv/bin/python -m pytest -q` → tout passe.
- [ ] **Étape 5 : commit** `feat(ia): prompt v4 and refusal sentence from the profile`.

### Task 5: pages et `/v1/profil`

**Files :**
- Modify : `src/api/main.py`, `src/api/schemas.py`, `src/api/static/search.html`, `src/api/static/login.html`, `src/api/static/values.html`
- Test : `tests/test_api.py`

**Interfaces :**
- Consumes : `SiteProfil.interface` (tâche 3) ; champs `reference` / `summary` (tâche 3).
- Produces : `GET /v1/profil` (sans connexion, `Cache-Control` comme les autres réponses) → JSON de `[interface]`, rien d'autre.

Côté pages : le HTML porte les textes **génériques** ; les éléments à remplacer ont `data-texte="<clé>"` (attribut `placeholder` : `data-texte-placeholder`). Un script commun, recopié dans chaque page (pas de nouveau fichier servi), charge `/v1/profil` au démarrage, remplace par `textContent`, et expose `texte(cle)` et `compte(cle, n)` (choisit `un` si `n === 1`, sinon `plusieurs`, remplace `{n}`). Les phrases construites en JS utilisent ces deux fonctions. Le `<title>` suit `outil`.

- [ ] **Étape 1 : tests qui échouent.**

```python
def test_profil_endpoint_is_public_and_interface_only(): ...  # create_app(profil=load_profil("anses")) ; GET /v1/profil sans cookie -> 200, ["fiche"] == "Fiche de l'avis", pas de clé "refus"

@pytest.mark.parametrize("page", ["search.html", "login.html", "values.html"])
def test_pages_are_generic_without_profile(page):
    html = (STATIC / page).read_text(encoding="utf-8")
    assert not re.search(r"avis|saisine|anses|veille", _fold(_visible_text(html)))  # hors noms techniques (classes CSS, ids) : _visible_text retire balises, attributs et JS
    assert "innerHTML" not in html and "/v1/profil" in html
```

(`_visible_text` : texte entre balises et chaînes littérales du JS. Une classe CSS `.avis` ou un id `avis-tab` peuvent rester : ce ne sont pas des textes visibles ; les renommer est permis.)

- [ ] **Étape 2 :** lancer → échec.
- [ ] **Étape 3 : implémenter.**
- [ ] **Étape 4 :** `.venv/bin/python -m pytest -q` → tout passe.
- [ ] **Étape 5 : contrôle navigateur.** Lancer le site sur les 39 avis avec `PROFIL=anses` (config `recherche-39` du scratchpad + `PROFIL=anses`), se connecter, chercher `chlordecone VTR`, ouvrir une fiche, puis « Chercher dans cet avis ». Relever le texte visible (`document.body.innerText`) de la connexion, de la recherche et de la fiche, et le comparer à la même séquence sur `anses-1.1.0` (`git worktree add` temporaire du tag).
  Expected : identique. Puis même séquence avec `PROFIL=generique` : aucun mot « avis », « saisine », « Anses », « veille » hors contenu des documents. Puis surcharger `/v1/profil` avec une valeur `<b>x</b>` : affichée telle quelle. Aucune erreur console.
- [ ] **Étape 6 : commit** `feat(interface): page texts come from the profile (/v1/profil)`.

### Task 6: déploiement et documentation

**Files :**
- Modify : `deploy/docker-compose.prod.yml`, `README.md`, `docs/passation/exploitation.md`, `docs/passation/guide-veille.md`
- Modify (dépôt pipeline) : rien de plus que la tâche 2, sauf si sa doc de déploiement cite la saisine

- [ ] **Étape 1 :** `PROFIL: anses` dans `environment` des services `api` et `ingest`.
- [ ] **Étape 2 : README** : le produit générique en tête (« des PDF par niveau d'accès… ») ; section « Profils » (choix, `PROFIL_PATH`, exemple de fichier client minimal) ; section « Profil Anses : exemple d'adaptation à un client ».
- [ ] **Étape 3 : `exploitation.md`** : variables `PROFIL` / `PROFIL_PATH` (fichier monté en lecture seule dans les **deux** conteneurs, chacun lit ses sections) ; « Mettre à jour : le site d'abord, puis le pipeline » (un site plus ancien refuse les champs `reference` / `summary`). `guide-veille.md` : une ligne en tête, « guide du profil Anses ».
- [ ] **Étape 4 :** `.venv/bin/python -m pytest -q` → tout passe.
- [ ] **Étape 5 : commit** `docs: generic product, profiles, update order`.

## Contrôles finaux

- `uv run pytest -q` (pipeline) et `.venv/bin/python -m pytest -q` (site) → tout passe.
- Recherche inchangée : `evals/retrieval_eval.py` sur les 39 avis (`--questions /Users/hin.benjamin/doc-ingestion-pipeline/eval/questions.jsonl --corpus avis=<corpus.jsonl>`) → mêmes chiffres qu'avant la branche (lancer la même commande sur `main` pour la référence).
- `grep -rniE "avis|saisine|anses|veille" src/profils/generique.toml src/prompts/v4_system.txt` (site) et `src/ingest/profils/generique.toml` (pipeline) → rien.

## Décisions prises en écrivant ce plan

- Les profils sont rangés **dans le paquet** (`src/profils/`, `src/ingest/profils/`) : les Dockerfile copient déjà `src`, aucune modification d'image.
- Les phrases « introuvable » du pipeline sont des phrases entières du profil (`reference.introuvable`, `resume.introuvable`), pas un libellé composé.
- `REFUSAL_TEXT` reste comme valeur générique par défaut du routeur : moins de tests à toucher.
- Une seule page de script commun recopiée dans les trois pages plutôt qu'un fichier JS servi : pas de nouvelle route statique.
