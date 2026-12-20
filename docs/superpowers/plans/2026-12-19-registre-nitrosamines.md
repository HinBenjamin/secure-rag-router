# Phase 3a : registre des valeurs, nitrosamines (Santé Canada, FDA) — plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Afficher, pour chaque nitrosamine, la limite en vigueur dans les listes de Santé Canada et de la FDA, avec sa source, son historique, les désaccords et les changements de la nuit, dans le routeur, sans connexion sortante et sans LLM.

**Architecture:** Le pipeline lit les listes déposées dans `<inbox>/listes/<source>/<AAAA-MM-JJ>-*.<ext>`, une version par fichier. Un lecteur par agence produit des lignes. Une clé de rapprochement par nom plié et CAS relie les lignes. Le pipeline écrit `valeurs.jsonl` (toutes les versions) et `changements.jsonl` (l'historique, avec un drapeau `nouveau`) dans la release, publiée d'un coup. Le routeur charge ces deux fichiers au démarrage, filtre par droits et sert `/valeurs`.

**Tech Stack:** Python 3.12, pydantic v2, openpyxl 3.1.5 (déjà installé avec Docling), `html.parser` (bibliothèque standard), FastAPI, pytest, uv (pipeline).

**Spec:** `docs/superpowers/specs/2026-12-19-registre-valeurs-design.md`

**Hors de ce plan** (plans suivants, une fois celui-ci mesuré) :
- les lecteurs EMA et TGA : leurs formats ne sont pas vérifiés, il faut d'abord ouvrir les vrais fichiers ;
- le domaine DJA (spec §7) ;
- la conversion des unités par kg de poids corporel.

**Dépôts :**
- **Pipeline :** `/Users/hin.benjamin/doc-ingestion-pipeline`. Créer la branche `registre-valeurs` depuis `main` avant la première modification. Tâches 1 à 5.
- **Routeur :** `/Users/hin.benjamin/rag_fast`, branche `docs/registre-valeurs`, qui porte la spec et ce plan. **Le dossier principal `rag_fast` est utilisé par une autre session** : travailler dans une copie de travail séparée (`git worktree add <dossier> docs/registre-valeurs`), jamais en changeant la branche du dossier principal. Tâches 6 à 8.
- **Les deux :** tâche 9.

**Tests :**
- pipeline : `uv run pytest -q` ;
- routeur : `.venv/bin/python -m pytest -q` (le `.venv` du dossier principal sert aussi depuis la copie de travail : lancer `/Users/hin.benjamin/rag_fast/.venv/bin/python -m pytest -q` depuis la copie).

**Écarts assumés par rapport à la spec** (décisions de ce plan) :
- **Un seul fichier d'historique.** `changements.jsonl` contient tout l'historique, avec un champ `nouveau`, au lieu de `nouveautes.jsonl` seul. Le routeur en tire l'historique d'une fiche et les nouveautés sans recalculer les écarts entre versions. La variable d'environnement est `CHANGEMENTS_PATH`.
- **Trois champs ajoutés au contrat** (spec §5.2) : `cas`, `autres_noms` et `origine` (substance d'origine). La recherche (§5.6) et la maquette en ont besoin.
- **Les sigles (« NNV ») servent seulement à la recherche.** Ils ne relient jamais deux lignes entre elles : deux listes pourraient donner le même sigle à deux molécules différentes.

## Global Constraints

- Aucune connexion sortante. Le serveur ne télécharge rien : les listes sont déposées à la main.
- Aucune nouvelle installation. Déclarer `openpyxl>=3.1.5` dans le `pyproject.toml` du pipeline (version déjà verrouillée par Docling). Pages HTML lues avec `html.parser`.
- Pas de LLM pour relever les chiffres.
- Valeur et unité affichées telles qu'écrites. Les comparaisons passent par une conversion interne, jamais par le texte affiché.
- La substance cherchée part en POST, jamais dans l'adresse ni dans un journal. Une fiche est aussi demandée en POST : la clé contient le nom.
- Écarts, nouveautés, sources et suggestions sont calculés **par compte, sur les seules valeurs qu'il voit**. Une substance invisible et une substance inconnue donnent la même 404 « Substance introuvable ».
- Aucun rapprochement approximatif : deux nitrosamines ne sont jamais fusionnées par ressemblance de nom.
- Une limite dont la précision contient « provisoire » n'entre jamais dans le calcul d'un désaccord.
- Âge d'une source : avertissement au-delà de **60 jours** sans nouvelle version. Version suspecte : une version qui a **plus de 10 %** de lignes en moins que la précédente.
- Textes d'interface en français, sans « score » ni « clé ».
- Les listes réelles restent hors de git (dossier `data/` déjà ignoré). Seuls de petits extraits de test sont commités.
- Les modèles du contrat sont identiques dans les deux dépôts : mêmes noms de champs, mêmes limites.

## Review Focus

1. **Deux fichiers d'une même source avec la même date** (un dépôt en double sous deux noms) : le second est mis de côté avec une raison. Les changements ne sont pas comptés deux fois. → `test_two_versions_same_date_second_set_aside` (tâche 1).
2. **La FDA renomme le titre de son tableau 1** dans une nouvelle version de la page : le fichier est mis de côté de façon visible, rien n'est publié comme « 230 nitrosamines retirées ». → `test_page_without_table_1_is_unreadable` (tâche 3) et `test_suspect_version_losing_over_10_percent_is_set_aside` (tâche 4).
3. **Un même nombre écrit autrement d'une version à l'autre** (`1500`, `1,500`, `1 500`, cellule Excel `1500.0`) : aucun faux changement, aucun faux désaccord. → `test_value_change_detected_numerically_not_textually` (tâche 4) et `test_number_parsing_follows_source_locale` (tâche 6).
4. **Une nitrosamine avec CAS chez Santé Canada et sans CAS à la FDA** : même clé. Un nom relié à deux CAS différents : aucun rapprochement par ce nom, avec un avertissement. → `test_cas_links_same_name_across_lists`, `test_name_with_two_cas_is_not_merged` (tâche 1).
5. **Un compte `public` et une valeur `interne`** (fictive, pour le domaine DJA à venir) : aucune trace de cette valeur dans la recherche, la fiche, les sources, les désaccords ni le nombre de nouveautés. → `test_public_sees_no_trace_of_interne_values` (tâche 6) et `test_status_counts_only_visible_new_changes` (tâche 7).

---

### Task 1: Contrat, dépôt des listes et clé de rapprochement (pipeline)

**Files:**
- Modify: `src/ingest/contract.py`, `src/ingest/inbox.py`, `pyproject.toml`
- Create: `src/ingest/lists.py`
- Test: `tests/test_lists.py`, `tests/test_contract.py`, `tests/test_inbox.py`

**Interfaces:**
- Produces (dans `contract.py`) :
  - `ValueSource = Literal["EMA", "FDA", "SC", "TGA", "ANSES", "EFSA"]`
  - `ValueState = Literal["tableau_officiel", "lue_deux_fois", "a_verifier"]`
  - `ValueRecord(BaseModel)`, `extra="forbid"`, `frozen=True`. Champs : `substance: str` (1–200), `cle: str` (1–120), `type: Literal["AI", "DJA"]`, `valeur: str` (1–40), `unite: str` (0–40), `precision: str = ""` (≤300), `source: ValueSource`, `version: str` (date `AAAA-MM-JJ`, validée), `fichier: str` (nom nu, `bare_file_name`), `pages: list[int] = []`, `lien: str = ""` (≤500), `classification: Classification`, `citee: bool = False`, `etat: ValueState`, `raison: str = ""` (≤200), `extrait: str` (1–2000), `cas: str = ""` (≤20), `autres_noms: list[str] = []`, `origine: str = ""` (≤200).
  - `ChangeRecord(BaseModel)`, mêmes réglages. Champs : `cle`, `substance`, `source`, `version` (nouvelle version), `version_avant` (ancienne), `genre: Literal["ajout", "retrait", "valeur", "precision"]`, `avant: str = ""`, `apres: str = ""` (≤300 chacun), `classification`, `fichier` (fichier de la nouvelle version), `nouveau: bool`.
  - `parse_number(valeur: str, source: str) -> float | None`
- Produces (dans `lists.py`) :
  - `SOURCE_FOLDERS = {"sc": "SC", "fda": "FDA"}` (EMA et TGA viendront avec leurs lecteurs)
  - `ListFile(source: ValueSource, version: str, path: Path, relative: str)` (dataclass figée)
  - `scan_lists(inbox: Path) -> tuple[list[ListFile], dict[str, str]]` : (fichiers triés par source puis version, mis de côté : chemin relatif → raison)
  - `fold_name(text: str) -> str` ; `split_acronym(name: str) -> tuple[str, str]` (nom sans sigle, sigle ou `""`)
  - `NameRow(names: tuple[str, ...], cas: str)` (dataclass figée)
  - `load_aliases(inbox: Path) -> tuple[list[NameRow], list[str]]` : lit `nitrosamines.csv` (`nom,cas,autres_noms`, `autres_noms` séparés par `;`)
  - `KeyResolver(rows: list[NameRow])`, avec `.key(name: str, cas: str) -> str` et `.warnings: list[str]`

- [ ] **Step 1: Write the failing tests**

```python
def test_fold_name_ignores_case_accents_spaces_hyphens_and_acronym():
    assert fold_name("N-nitroso-varenicline (NNV)") == fold_name("N-Nitroso Varénicline") == "nnitrosovarenicline"

def test_fold_name_keeps_digit_separators():
    assert fold_name("N-nitroso-1,2-dimethyl") == fold_name("N-nitroso-1-2-dimethyl") == "nnitroso1,2dimethyl"
    assert fold_name("N-nitroso-12-dimethyl") == "nnitroso12dimethyl"

def test_split_acronym():
    assert split_acronym("N-nitrosodimethylamine (NDMA)") == ("N-nitrosodimethylamine", "NDMA")
    assert split_acronym("N-nitroso-foo") == ("N-nitroso-foo", "")

def test_cas_links_same_name_across_lists():
    keys = KeyResolver([NameRow(("N-nitrosodimethylamine",), "62-75-9"), NameRow(("N-Nitrosodimethylamine",), "")])
    assert keys.key("N-Nitrosodimethylamine", "") == keys.key("N-nitrosodimethylamine", "62-75-9") == "cas:62-75-9"

def test_acronym_never_links_two_rows():
    keys = KeyResolver([NameRow(("N-nitroso-a",), ""), NameRow(("N-nitroso-b",), "")])
    assert keys.key("N-nitroso-a", "") != keys.key("N-nitroso-b", "")

def test_name_with_two_cas_is_not_merged():
    keys = KeyResolver([NameRow(("X-nitroso",), "1-1-1"), NameRow(("X nitroso",), "2-2-2"), NameRow(("X-Nitroso",), "")])
    assert keys.key("X-nitroso", "1-1-1") == "cas:1-1-1"
    assert keys.key("X nitroso", "2-2-2") == "cas:2-2-2"
    assert keys.key("X-Nitroso", "") == "nom:xnitroso"
    assert keys.warnings == ["« xnitroso » : deux numéros CAS (1-1-1, 2-2-2), rapprochement par le nom seul"]

def test_alias_file_links_names(tmp_path):
    (tmp_path / "nitrosamines.csv").write_text("nom,cas,autres_noms\nN-nitroso-foo,,N-nitroso foo acid;NFA-x\n", encoding="utf-8")
    rows, warnings = load_aliases(tmp_path)
    keys = KeyResolver(rows)
    assert keys.key("N-nitroso foo acid", "") == keys.key("N-nitroso-foo", "") and warnings == []

def test_scan_lists_reads_source_and_version(tmp_path):
    for rel in ("listes/fda/2026-09-24-fda.html", "listes/sc/2026-03-11-appendix-1.xlsx"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True); (tmp_path / rel).write_text("x")
    files, ignored = scan_lists(tmp_path)
    assert [(f.source, f.version, f.relative) for f in files] == [
        ("FDA", "2026-09-24", "listes/fda/2026-09-24-fda.html"), ("SC", "2026-03-11", "listes/sc/2026-03-11-appendix-1.xlsx")]
    assert ignored == {}

def test_scan_lists_sets_aside_undated_and_unknown_source(tmp_path):
    for rel in ("listes/fda/fda.html", "listes/swissmedic/2026-01-01-x.pdf"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True); (tmp_path / rel).write_text("x")
    _, ignored = scan_lists(tmp_path)
    assert ignored == {"listes/fda/fda.html": "mis de côté : le nom doit commencer par la date de la version (AAAA-MM-JJ)",
                       "listes/swissmedic/2026-01-01-x.pdf": "mis de côté : source inconnue « swissmedic »"}

def test_two_versions_same_date_second_set_aside(tmp_path):
    for rel in ("listes/fda/2026-09-24-a.html", "listes/fda/2026-09-24-b.html"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True); (tmp_path / rel).write_text("x")
    files, ignored = scan_lists(tmp_path)
    assert [f.relative for f in files] == ["listes/fda/2026-09-24-a.html"]
    assert ignored == {"listes/fda/2026-09-24-b.html": "mis de côté : une autre version de fda porte la même date"}

def test_parse_number_follows_source_locale():
    assert parse_number("1,500", "FDA") == 1500 and parse_number("26.5", "SC") == 26.5
    assert parse_number("1 500", "FDA") == 1500 and parse_number("0,003", "ANSES") == 0.003
    assert parse_number("voir note", "FDA") is None
```

Dans `tests/test_inbox.py` :

```python
def test_pdf_under_listes_is_not_a_misplaced_avis(tmp_path):
    (tmp_path / "public").mkdir()
    (tmp_path / "listes" / "ema").mkdir(parents=True)
    (tmp_path / "listes" / "ema" / "2026-11-04-annexe.pdf").write_bytes(b"%PDF-1.4")
    files, blocking, ignored = scan_inbox(tmp_path)
    assert (files, blocking, ignored) == ([], [], {})
```

Dans `tests/test_contract.py` : `test_value_record_rejects_unknown_state_and_bad_version`. Un `etat` « peut-etre » et une version « 24/09/2026 » lèvent `ValidationError`.

- [ ] **Step 2: Run them and check they fail**

Run: `uv run pytest -q tests/test_lists.py tests/test_contract.py tests/test_inbox.py`
Expected: FAIL (`ImportError` on `ingest.lists`, `ValueRecord`, `parse_number`).

- [ ] **Step 3: Implement in `contract.py`, `lists.py` and `inbox.py`**

- **`fold_name` :**
  1. retirer un sigle final entre parenthèses (`\(([A-Z0-9-]{2,12})\)\s*$`) ;
  2. NFKD vers ASCII, minuscules ;
  3. remplacer un séparateur entre deux chiffres (`(?<=\d)[^a-z0-9](?=\d)`) par `,` ;
  4. retirer tout ce qui n'est pas `[a-z0-9,]`.
- **`parse_number` :**
  - retirer les espaces, y compris l'espace insécable ;
  - séparateur décimal `,` pour `ANSES`, `.` pour les autres sources ; l'autre signe sert de séparateur de milliers et est retiré ;
  - le texte doit commencer par le nombre (`^\d+(?:[.,]\d+)*`), sinon `None`.
- **`scan_lists` :**
  - parcourir `inbox/listes/*/*` (fichiers directs seulement) ;
  - la date est le préfixe `^\d{4}-\d{2}-\d{2}` du nom, validée comme date ;
  - en cas de doublon de date, garder le premier dans l'ordre alphabétique.
- **`scan_inbox` :** ignorer tout chemin dont la première partie est `listes`.
- **`KeyResolver` :** l'algorithme n'est pas déterminé par la signature, le voici :

```python
# nœuds : "nom:<fold>" et "cas:<cas>" ; arêtes : les noms d'une NameRow entre eux et avec son CAS
# union-find ; un groupe avec exactement un CAS -> clé "cas:<cas>" ; sans CAS -> "nom:<plus petit fold du groupe>"
# un groupe avec 2 CAS ou plus est en conflit : on recalcule sans les arêtes nom-nom ni nom-CAS de ce groupe,
# et un avertissement par nom plié en conflit :
#   « <fold> » : deux numéros CAS (<cas triés, séparés par ", ">), rapprochement par le nom seul
# key(name, cas) : si cas est donné -> "cas:<cas>" ; sinon la clé du groupe de "nom:<fold_name(name)>" ;
# un nom en conflit sans CAS -> "nom:<fold>"
```

- [ ] **Step 4: Run the tests and check they pass**

Run: `uv run pytest -q`
Expected: tout passe.

- [ ] **Step 5: Commit**

```bash
git add pyproject.toml uv.lock src/ingest/contract.py src/ingest/lists.py src/ingest/inbox.py tests/test_lists.py tests/test_contract.py tests/test_inbox.py
git commit -m "feat(registry): value contract, list deposit scan and matching key"
```

---

### Task 2: Lecteur Santé Canada (pipeline)

**Files:**
- Create: `src/ingest/reader_sc.py`
- Modify: `src/ingest/lists.py` (`ListRow`, `UnreadableList`), `tests/conftest.py` (fabriques `make_sc_xlsx` et `make_sc_version`)
- Test: `tests/test_reader_sc.py`

**Interfaces:**
- Consumes: `split_acronym`, `contract.parse_number`
- Produces (dans `src/ingest/lists.py`, pour que tous les lecteurs partagent les mêmes types) :
  - `ListRow(name: str, acronym: str, origin: str, cas: str, valeur: str, unite: str, precision: str, extrait: str, row_date: str = "")` (dataclass figée)
  - `UnreadableList(Exception)` : le message est la raison affichée
- Produces (dans `reader_sc.py`) : `read_health_canada(path: Path) -> tuple[list[ListRow], list[str]]` (lignes, avertissements), même forme que le lecteur FDA ; `SC_URL` (adresse de la page de Santé Canada, celle de la spec §2.1)

- [ ] **Step 1: Look at the real file (the user downloads it)**

Demander à l'utilisateur de télécharger `appendix-1.xlsx` (environ 1,3 Mo) depuis la page « Established acceptable intake limits » de Santé Canada. Le lien est dans la spec §2.1. Le fichier va dans `data/inbox/listes/sc/2026-03-11-appendix-1.xlsx`. Demander aussi deux ou trois versions plus anciennes, prises sur la Wayback Machine et nommées avec leur date. L'agent ne télécharge rien lui-même.

Avec openpyxl, relever :
- la ligne des en-têtes et leurs textes exacts ;
- la forme des appels de note dans « AI limit (ng/day) » ;
- les cellules numériques et les cellules texte.

Si les en-têtes diffèrent de ceux ci-dessous, mettre les vrais dans `SC_HEADERS` et dans le test.

- [ ] **Step 2: Write the failing tests**

```python
SC_HEADERS = ["Date most recently published (YYYY-MM-DD)", "Related drug substance",
              "N-nitrosamine (and acronym, if available)", "Chemical structure", "CAS RN", "CPCA category", "AI limit (ng/day)"]

def test_reads_rows_verbatim(tmp_path):
    path = make_sc_xlsx(tmp_path / "sc.xlsx", SC_HEADERS, [
        ["2026-03-11", "varenicline", "N-nitroso-varenicline (NNV)", None, None, "1", "37*"],
        ["2024-05-02", None, "N-nitrosodimethylamine (NDMA)", None, "62-75-9", None, 96.0]], title_rows=2)
    rows, warnings = read_health_canada(path)
    assert warnings == []
    assert [(r.name, r.acronym, r.origin, r.cas, r.valeur, r.unite, r.precision, r.row_date) for r in rows] == [
        ("N-nitroso-varenicline", "NNV", "varenicline", "", "37", "ng/day", "catégorie 1 · note *", "2026-03-11"),
        ("N-nitrosodimethylamine", "NDMA", "", "62-75-9", "96", "ng/day", "", "2024-05-02")]

def test_columns_found_by_header_not_position(tmp_path):
    headers = list(reversed(SC_HEADERS))
    path = make_sc_xlsx(tmp_path / "sc.xlsx", headers, [list(reversed(["2026-03-11", "x", "N-nitroso-x", None, None, "2", "100"]))])
    assert read_health_canada(path)[0][0].valeur == "100"

def test_unknown_column_is_reported(tmp_path):
    path = make_sc_xlsx(tmp_path / "sc.xlsx", SC_HEADERS + ["New column"], [["2026-03-11", "", "N-nitroso-x", None, None, "", "100", "y"]])
    assert read_health_canada(path)[1] == ["colonne inconnue ignorée : « New column »"]

def test_missing_column_makes_file_unreadable(tmp_path):
    path = make_sc_xlsx(tmp_path / "sc.xlsx", [h for h in SC_HEADERS if h != "AI limit (ng/day)"], [["2026-03-11"]])
    with pytest.raises(UnreadableList, match="colonne « AI limit \\(ng/day\\) » absente"):
        read_health_canada(path)

def test_value_without_number_is_kept_for_review(tmp_path):
    path = make_sc_xlsx(tmp_path / "sc.xlsx", SC_HEADERS, [["2026-03-11", "", "N-nitroso-y", None, None, "", "See footnote"]])
    row = read_health_canada(path)[0][0]
    assert (row.valeur, row.unite) == ("See footnote", "ng/day")
```

- [ ] **Step 3: Run them and check they fail**

Run: `uv run pytest -q tests/test_reader_sc.py`
Expected: FAIL (`ModuleNotFoundError: ingest.reader_sc`).

- [ ] **Step 4: Implement `read_health_canada(path: Path) -> tuple[list[ListRow], list[str]]`**

- **Lecture :** `load_workbook(path, read_only=True, data_only=True)`, première feuille.
- **En-têtes :** la ligne des en-têtes est la première des 10 premières lignes qui contient « AI limit (ng/day) ». Les en-têtes sont comparés après suppression des espaces en trop.
- **Valeur :** un nombre Excel est écrit avec `f"{v:g}"`. Un appel de note final (le motif relevé à l'étape 1) est retiré de `valeur` et ajouté à `precision` sous la forme `note <marque>`.
- **Précision :** les parties sont jointes par ` · `, avec `catégorie <n>` d'abord.
- **Extrait :** les cellules non vides, jointes par ` | `.
- **Lignes ignorées :** une ligne sans nom de nitrosamine.
- **Colonne inconnue :** un en-tête absent de `SC_HEADERS` donne l'avertissement « colonne inconnue ignorée : « <en-tête> » ».
- **Fichier illisible :** une erreur d'openpyxl devient `UnreadableList("fichier Excel illisible")`.

- [ ] **Step 5: Run the tests and check they pass**

Run: `uv run pytest -q tests/test_reader_sc.py`, puis le contrôle sur le vrai fichier : `uv run python -c "from pathlib import Path; from ingest.reader_sc import read_health_canada as r; rows, w=r(Path('data/inbox/listes/sc/2026-03-11-appendix-1.xlsx')); print(len(rows), rows[0], w)"`
Expected: PASS. Le vrai fichier donne plus de 100 lignes, et la première correspond à la première ligne du tableau de la page.

- [ ] **Step 6: Commit**

```bash
git add src/ingest/reader_sc.py src/ingest/lists.py tests/conftest.py tests/test_reader_sc.py
git commit -m "feat(registry): Health Canada list reader"
```

---

### Task 3: Lecteur FDA (pipeline)

**Files:**
- Create: `src/ingest/reader_fda.py`
- Test: `tests/test_reader_fda.py`, `tests/fixtures/fda-extrait.html`

**Interfaces:**
- Consumes: `ListRow`, `UnreadableList`, `split_acronym`
- Produces :
  - `read_fda(path: Path) -> tuple[list[ListRow], list[str]]` : (lignes, avertissements)
  - `FDA_TABLES: dict[str, str]` : début du titre du tableau → étiquette de précision (`"Table 1"` : `""`, tableau des valeurs propres à une substance : `"valeur propre à la substance"`, tableau des limites provisoires : `"provisoire"`)
  - `read_fda_revisions(path: Path) -> list[FdaRevision]`, avec `FdaRevision(revision: str, name: str, change: str, date: str)` (date en `AAAA-MM-JJ`), pour la mesure (tâche 9)
  - `FDA_URL` (adresse de la page « CDER Nitrosamine Impurity Acceptable Intake Limits », spec §2.1)

- [ ] **Step 1: Look at the real page (the user saves it)**

Demander à l'utilisateur d'enregistrer la page de la FDA depuis son navigateur (« Enregistrer sous… », HTML seul) dans `data/inbox/listes/fda/<date de mise à jour>-fda.html`. Demander aussi deux ou trois versions archivées (Wayback Machine) qui encadrent des révisions de la table des révisions.

Relever :
- les titres exacts des tableaux et la balise qui les porte (`h2`, `h3`, `caption`, `p strong`…) ;
- les en-têtes de colonnes ;
- la forme des marques `#` et `**`.

Fixer les clés de `FDA_TABLES` sur ces titres. Créer `tests/fixtures/fda-extrait.html` à partir de la vraie page (contenu du gouvernement fédéral américain, réutilisable) en gardant seulement :
- 3 lignes du tableau 1, dont une avec une marque ;
- 2 lignes du tableau des limites provisoires ;
- 2 lignes du tableau des valeurs propres à une substance ;
- les 3 dernières lignes de la table des révisions ;
- le balisage autour de chaque titre, tel qu'il est.

Si la vraie structure diffère du HTML synthétique ci-dessous, adapter le HTML synthétique pour qu'il la reproduise.

- [ ] **Step 2: Write the failing tests**

```python
SYNTH = """<h2>Table 1. Recommended AI Limits</h2><table><thead><tr><th>Nitrosamine Name</th><th>Source*</th>
<th>Potency Category</th><th>Recommended AI Limit</th></tr></thead><tbody>
<tr><td>N-nitroso-varenicline (NNV)</td><td>Varenicline</td><td>1</td><td>37 ng/day</td></tr>
<tr><td>N-nitroso-foo</td><td>Foo#</td><td>4</td><td>1500 ng/day**</td></tr></tbody></table>
<h2>Table 3. Interim AI Limits</h2><table><tr><th>Nitrosamine Name</th><th>Interim AI Limit</th><th>Estimated Duration</th></tr>
<tr><td>N-nitroso-bar</td><td>178 ng/day</td><td>Until 2027</td></tr></table>
<h2>Table 9. Something new</h2><table><tr><th>A</th></tr><tr><td>b</td></tr></table>
<h2>Revision Table</h2><table><tr><th>Revision</th><th>Nitrosamine Name</th><th>Change</th><th>Date Posted</th></tr>
<tr><td>30</td><td>N-nitroso-foo</td><td>Added</td><td>9/24/2026</td></tr></table>"""

def test_reads_table_1_and_marks(tmp_path):
    rows, _ = read_fda(_page(tmp_path, SYNTH))
    assert [(r.name, r.acronym, r.origin, r.valeur, r.unite, r.precision) for r in rows[:2]] == [
        ("N-nitroso-varenicline", "NNV", "Varenicline", "37", "ng/day", "catégorie 1"),
        ("N-nitroso-foo", "", "Foo", "1500", "ng/day", "catégorie 4 · marque # · note **")]

def test_interim_rows_are_provisional(tmp_path):
    rows, _ = read_fda(_page(tmp_path, SYNTH))
    assert [(r.name, r.precision) for r in rows if r.name == "N-nitroso-bar"] == [("N-nitroso-bar", "provisoire")]

def test_unknown_table_is_reported_not_read(tmp_path):
    rows, warnings = read_fda(_page(tmp_path, SYNTH))
    assert warnings == ["tableau inconnu ignoré : « Table 9. Something new »"] and all(r.name != "b" for r in rows)

def test_page_without_table_1_is_unreadable(tmp_path):
    with pytest.raises(UnreadableList, match="tableau 1 introuvable"):
        read_fda(_page(tmp_path, SYNTH.replace("Table 1.", "Table One.")))

def test_revision_table(tmp_path):
    assert read_fda_revisions(_page(tmp_path, SYNTH)) == [FdaRevision("30", "N-nitroso-foo", "Added", "2026-09-24")]

def test_real_extract_reads_every_kept_row():
    rows, warnings = read_fda(FIXTURES / "fda-extrait.html")
    assert len(rows) == 7 and all(parse_number(r.valeur, "FDA") for r in rows) and warnings == []
```

(`_page` écrit le HTML dans un fichier et renvoie son chemin. Le compte de `test_real_extract_reads_every_kept_row` suit l'extrait de l'étape 1.)

- [ ] **Step 3: Run them and check they fail**

Run: `uv run pytest -q tests/test_reader_fda.py`
Expected: FAIL (`ModuleNotFoundError: ingest.reader_fda`).

- [ ] **Step 4: Implement `read_fda` and `read_fda_revisions` in `reader_fda.py`**

- **Analyse de la page :** une sous-classe de `HTMLParser` collecte chaque `<table>` (lignes de textes de cellules, `th` et `td`) avec le dernier titre vu avant elle (texte de la balise relevée à l'étape 1).
- **Colonnes :** reconnues par contenu d'en-tête. Nom : « Nitrosamine Name ». Origine : « Source ». Catégorie : « Potency Category ». Valeur : l'en-tête qui contient « AI Limit ».
- **Valeur :** le nombre et l'unité sont séparés par `^\s*([\d.,\s]+?)\s*([nµu]?g/day)\b(.*)$`. Le reste (`**`, …) devient `note <reste>`. Un `#` dans l'origine est retiré et devient `marque #`.
- **Tableaux :** la table des révisions est lue à part par `read_fda_revisions`. Un tableau dont le titre n'est pas dans `FDA_TABLES` et n'est pas la table des révisions donne un avertissement.

- [ ] **Step 5: Run the tests and check they pass**

Run: `uv run pytest -q tests/test_reader_fda.py`, puis le contrôle sur la vraie page : `uv run python -c "from pathlib import Path; from ingest.reader_fda import read_fda; rows, w = read_fda(next(Path('data/inbox/listes/fda').glob('*.html'))); print(len(rows), w)"`
Expected: PASS. La vraie page donne environ 230 lignes ou plus pour le tableau 1, plus les autres tableaux, et des avertissements seulement pour des tableaux réellement inconnus.

- [ ] **Step 6: Commit**

```bash
git add src/ingest/reader_fda.py tests/test_reader_fda.py tests/fixtures/fda-extrait.html
git commit -m "feat(registry): FDA page reader and revision table"
```

---

### Task 4: Construction du registre, versions et changements (pipeline)

**Files:**
- Create: `src/ingest/registry.py`
- Test: `tests/test_registry.py`

**Interfaces:**
- Consumes: `scan_lists`, `load_aliases`, `KeyResolver`, `NameRow`, `ListRow`, `UnreadableList`, `read_health_canada`, `read_fda`, `SC_URL`, `FDA_URL`, `ValueRecord`, `ChangeRecord`, `parse_number`
- Produces :
  - `RegistryBuild(values: list[ValueRecord], changes: list[ChangeRecord], rejected: dict[str, str], warnings: list[str])` (dataclass)
  - `build_registry(inbox: Path, previous: list[ValueRecord] | None) -> RegistryBuild`
  - `diff_versions(old: list[ValueRecord], new: list[ValueRecord], nouveau: bool) -> list[ChangeRecord]`

- [ ] **Step 1: Write the failing tests** (les versions sont fabriquées avec `make_sc_xlsx`, déposées dans `tmp_path / "listes/sc/<date>-x.xlsx"`)

```python
def test_first_run_has_history_but_nothing_new(tmp_path):
    _sc(tmp_path, "2026-01-10", [("N-nitroso-a", "100")]); _sc(tmp_path, "2026-03-11", [("N-nitroso-a", "400")])
    build = build_registry(tmp_path, previous=None)
    assert [(c.genre, c.avant, c.apres, c.nouveau) for c in build.changes] == [("valeur", "100 ng/day", "400 ng/day", False)]
    assert {v.version for v in build.values} == {"2026-01-10", "2026-03-11"} and build.values[0].etat == "tableau_officiel"

def test_version_deposited_since_last_release_is_new(tmp_path):
    _sc(tmp_path, "2026-01-10", [("N-nitroso-a", "100")])
    first = build_registry(tmp_path, previous=None)
    _sc(tmp_path, "2026-03-11", [("N-nitroso-a", "100"), ("N-nitroso-b", "26.5")])
    build = build_registry(tmp_path, previous=first.values)
    assert [(c.genre, c.substance, c.nouveau) for c in build.changes] == [("ajout", "N-nitroso-b", True)]

def test_value_change_detected_numerically_not_textually(tmp_path):
    _sc(tmp_path, "2026-01-10", [("N-nitroso-a", "1500")]); _sc(tmp_path, "2026-03-11", [("N-nitroso-a", "1,500")])
    assert build_registry(tmp_path, previous=None).changes == []

def test_precision_change_is_its_own_kind(tmp_path):
    _sc(tmp_path, "2026-01-10", [("N-nitroso-a", "100*")]); _sc(tmp_path, "2026-03-11", [("N-nitroso-a", "100")])
    assert [c.genre for c in build_registry(tmp_path, previous=None).changes] == ["precision"]

def test_removal_is_a_change(tmp_path):
    _sc(tmp_path, "2026-01-10", [("N-nitroso-a", "100")] + _filler(19)); _sc(tmp_path, "2026-03-11", _filler(19))
    assert [(c.genre, c.substance) for c in build_registry(tmp_path, previous=None).changes] == [("retrait", "N-nitroso-a")]

def test_suspect_version_losing_over_10_percent_is_set_aside(tmp_path):
    _sc(tmp_path, "2026-01-10", _filler(20)); _sc(tmp_path, "2026-03-11", _filler(17))
    build = build_registry(tmp_path, previous=None)
    assert build.rejected == {"listes/sc/2026-03-11-x.xlsx": "version suspecte : 17 lignes contre 20 dans la version du 2026-01-10"}
    assert build.changes == [] and {v.version for v in build.values} == {"2026-01-10"}

def test_exactly_10_percent_loss_is_accepted(tmp_path):
    _sc(tmp_path, "2026-01-10", _filler(20)); _sc(tmp_path, "2026-03-11", _filler(18))
    assert build_registry(tmp_path, previous=None).rejected == {}

def test_unreadable_file_set_aside_previous_version_kept(tmp_path):
    _sc(tmp_path, "2026-01-10", [("N-nitroso-a", "100")])
    (tmp_path / "listes/sc/2026-03-11-x.xlsx").write_bytes(b"pas un xlsx")
    build = build_registry(tmp_path, previous=None)
    assert build.rejected == {"listes/sc/2026-03-11-x.xlsx": "fichier Excel illisible"} and len(build.values) == 1

def test_same_nitrosamine_in_two_sources_shares_key(tmp_path):
    _sc(tmp_path, "2026-03-11", [("N-nitrosodimethylamine (NDMA)", "96", "62-75-9")])
    _fda(tmp_path, "2026-09-24", [("N-Nitrosodimethylamine", "96 ng/day")])
    keys = {v.source: v.cle for v in build_registry(tmp_path, previous=None).values}
    assert keys == {"SC": "cas:62-75-9", "FDA": "cas:62-75-9"}
```

(`_sc(inbox, date, rows)` est `make_sc_version` de `conftest.py` : il écrit `inbox/listes/sc/<date>-x.xlsx`, chaque ligne étant `(nom, valeur[, cas])` ; la tâche 5 le réutilise. `_filler(n)` donne `n` lignes `("N-nitroso-f<i>", "100")`. `_fda` écrit une page au format du HTML synthétique de la tâche 3.)

- [ ] **Step 2: Run them and check they fail**

Run: `uv run pytest -q tests/test_registry.py`
Expected: FAIL (`ModuleNotFoundError: ingest.registry`).

- [ ] **Step 3: Implement `build_registry` and `diff_versions`**

- **Lecture :**
  - `READERS = {("SC", ".xlsx"): read_health_canada, ("FDA", ".html"): read_fda, ("FDA", ".htm"): read_fda}` ; chaque lecteur renvoie `(rows, warnings)` ;
  - `rejected` contient aussi les fichiers mis de côté par `scan_lists` ;
  - un couple absent de `READERS` donne `UnreadableList("format non pris en charge pour cette source")` ;
  - toute autre exception d'un lecteur donne `"<NomException> : <message>"` tronqué à 300 caractères.
- **Clés :** un `KeyResolver` construit sur toutes les lignes lues (nom sans sigle + CAS) et les `NameRow` de `nitrosamines.csv`.
- **Champs de chaque `ValueRecord` :**
  - `type="AI"`, `classification="public"` ;
  - `lien` : `SC_URL` ou `FDA_URL` ;
  - `autres_noms` : le sigle, s'il existe ;
  - `etat="tableau_officiel"`, ou `a_verifier` avec `raison="valeur sans nombre"` si `parse_number` renvoie `None`.
- **Versions :** pour chaque source, dans l'ordre des dates, chaque version est comparée à la dernière version **acceptée**. Une version qui a plus de 10 % de lignes en moins est mise de côté.
- **Comparaison (`diff_versions`) :**
  - par `cle`, on compare les ensembles de `(nombre ou texte, unité normalisée, précision)` ; l'unité est normalisée en minuscules, sans espaces ;
  - les quatre genres : présent puis absent = `retrait` ; absent puis présent = `ajout` ; nombres ou unités différents = `valeur` ; seulement la précision différente = `precision` ;
  - `avant` et `apres` : `"<valeur> <unite>"`, suivi de ` (<precision>)` s'il y a une précision ; plusieurs lignes sont jointes par `; ` dans l'ordre alphabétique.
- **Nouveautés :** `nouveau=True` seulement si `previous` n'est pas `None`, contient au moins une valeur, et ne contient aucune valeur dont `fichier` est celui de la nouvelle version.

- [ ] **Step 4: Run the tests and check they pass**

Run: `uv run pytest -q`
Expected: tout passe.

- [ ] **Step 5: Commit**

```bash
git add src/ingest/registry.py tests/test_registry.py tests/conftest.py
git commit -m "feat(registry): versions, suspect versions and change history"
```

---

### Task 5: Publication et commande `build` (pipeline)

**Files:**
- Modify: `src/ingest/publish.py`, `src/ingest/cli.py`
- Test: `tests/test_publish.py`

**Interfaces:**
- Consumes: `build_registry`, `RegistryBuild`, `ValueRecord`, `ChangeRecord`
- Produces :
  - `release(root, records, documents, pdfs, values: Sequence[ValueRecord] = (), changes: Sequence[ChangeRecord] = (), keep=3, stamp=None) -> Path` : écrit toujours `valeurs.jsonl` et `changements.jsonl`, même vides
  - `previous_values(root: Path) -> list[ValueRecord] | None` : lit `root/current/valeurs.jsonl`, `None` si absent
  - `status.json` gagne `"rejected_lists": [{"file": <chemin relatif>, "reason": <raison>}]`

- [ ] **Step 1: Write the failing tests**

```python
def test_inbox_with_only_lists_publishes_values_and_empty_corpus(tmp_path, conversions):
    inbox = tmp_path / "inbox"; _sc(inbox, "2026-03-11", [("N-nitroso-a", "100")])
    assert _build(inbox, tmp_path / "pub", tmp_path) == 0
    current = tmp_path / "pub" / "current"
    assert _jsonl(current / "corpus.jsonl") == [] and len(_jsonl(current / "valeurs.jsonl")) == 1
    assert _jsonl(current / "changements.jsonl") == []

def test_all_pdfs_rejected_still_blocks_even_with_lists(tmp_path, conversions):
    inbox = tmp_path / "inbox"; _put(inbox, "public", "casse.pdf"); _sc(inbox, "2026-03-11", [("N-nitroso-a", "100")])
    assert _build(inbox, tmp_path / "pub", tmp_path) == 1 and not (tmp_path / "pub" / "current").exists()

def test_unreadable_list_is_reported_in_status(tmp_path, conversions):
    inbox = tmp_path / "inbox"; _put(inbox, "public", "a.pdf")
    (inbox / "listes/fda").mkdir(parents=True); (inbox / "listes/fda/fda.html").write_text("x")
    _build(inbox, tmp_path / "pub", tmp_path)
    status = json.loads((tmp_path / "pub" / "status.json").read_text())
    assert status["rejected_lists"] == [{"file": "listes/fda/fda.html",
        "reason": "mis de côté : le nom doit commencer par la date de la version (AAAA-MM-JJ)"}]

def test_second_night_marks_newly_deposited_version_as_new(tmp_path, conversions):
    inbox, pub = tmp_path / "inbox", tmp_path / "pub"
    _sc(inbox, "2026-01-10", [("N-nitroso-a", "100")]); _build(inbox, pub, tmp_path)
    _sc(inbox, "2026-03-11", [("N-nitroso-a", "400")]); _build(inbox, pub, tmp_path)
    assert [(c["genre"], c["nouveau"]) for c in _jsonl(pub / "current" / "changements.jsonl")] == [("valeur", True)]
```

- [ ] **Step 2: Run them and check they fail**

Run: `uv run pytest -q tests/test_publish.py`
Expected: FAIL (pas de `valeurs.jsonl` ; « aucun document publiable » pour l'inbox avec des listes seules).

- [ ] **Step 3: Implement**

- **`_build_locked` :**
  - avec `--inbox`, appeler `build_registry(args.inbox, previous_values(args.published))` ;
  - ajouter les avertissements du registre à ceux du rapport ;
  - passer `values` et `changes` à `release` ;
  - écrire `rejected_lists` dans le statut, publié ou non ;
  - en mode `--manifest`, le registre est vide.
- **Règle « aucun document publiable »** : elle devient `if not kept and (items or not registry.values)`. Des PDF existaient et aucun n'est publiable, ou il n'y a ni PDF ni valeur.
- **En-tête de `publish.py`** : y ajouter les deux nouveaux fichiers.

- [ ] **Step 4: Run the tests and check they pass**

Run: `uv run pytest -q`
Expected: tout passe, y compris les tests de publication existants.

- [ ] **Step 5: Commit**

```bash
git add src/ingest/publish.py src/ingest/cli.py tests/test_publish.py
git commit -m "feat(registry): publish values and change history with each release"
```

---

### Task 6: Registre côté routeur (routeur)

**Files:**
- Create: `src/domain/registry.py`
- Modify: `src/domain/retriever.py` (corpus vide accepté), `src/domain/documents.py` (`__len__`)
- Test: `tests/test_registry.py`

**Interfaces:**
- Consumes: le contrat de la tâche 1, recopié à l'identique : `ValueInfo` est le miroir de `ValueRecord`, `ChangeInfo` celui de `ChangeRecord`, avec `classification: Role`. Le docstring du module dit de garder les champs identiques au pipeline.
- Produces (dans `src/domain/registry.py`) :
  - `fold_name(text: str) -> str` et `parse_number(valeur: str, source: str) -> float | None`, identiques à la tâche 1
  - `to_ng_per_day(valeur: str, unite: str, source: str) -> float | None` : facteurs `ng` 1, `µg`/`ug` 1e3, `mg` 1e6, `g` 1e9 ; unité de temps `day`, `jour` ou `j` ; sinon `None`
  - `SubstanceSummary(cle, substance, origine, sources: list[str])`
  - `CurrentValue(source, version, valeur, unite, precision, etat, raison, lien, fichier, pages, extrait, citee, absente: bool, ecart: bool)`
  - `SourceAge(source, version, age_jours: int, ancienne: bool)`
  - `SubstanceFiche(cle, substance, origine, cas, autres_noms, desaccord: bool, en_vigueur: list[CurrentValue], provisoires: list[CurrentValue], historique: list[ChangeInfo], sources: list[SourceAge])` (tous des `BaseModel`)
  - `Registry(values, changes)` : `.from_jsonl(values_path: Path, changes_path: Path | None)`, `.available() -> bool`, `.search(query: str, role: Role) -> list[SubstanceSummary]`, `.fiche(cle: str, role: Role, today: date) -> SubstanceFiche | None`, `.new_changes(role: Role) -> list[ChangeInfo]`
  - `resolve_values_path() -> Path | None` (`VALEURS_PATH`) ; `resolve_changes_path() -> Path | None` (`CHANGEMENTS_PATH`)

- [ ] **Step 1: Write the failing tests**

Le fixture `registry` construit ces valeurs (unité `ng/day`, `public` sauf mention contraire) :

| Source, version | Clé | Valeur, précision |
|---|---|---|
| FDA 2026-01-10 | `cas:62-75-9` (« N-nitrosodimethylamine », sigle NDMA, CAS 62-75-9) | 96 |
| FDA 2026-01-10 | `nom:nnitrosofoo` | 1500 |
| FDA 2026-09-24 | `cas:62-75-9` | 96 |
| FDA 2026-09-24 | `nom:nnitrosobar` | 178, « provisoire » |
| SC 2026-03-11 | `cas:62-75-9` | 96 |
| EMA 2026-11-04, **`interne`** (fictive) | `cas:62-75-9` | 26.5 |
| EMA 2026-11-04, **`interne`** | `nom:nnitrososecret` (« N-nitroso-secret ») | 18 |

Les changements : un `retrait` de `nom:nnitrosofoo` à la FDA (2026-09-24, `nouveau`, `public`) et un `ajout` de `nom:nnitrososecret` à l'EMA (`nouveau`, `interne`). Les sources sont triées par nom.

```python
def test_search_exact_ignores_case_and_accents_and_finds_acronym_and_cas(registry):
    for query in ("N-NITROSODIMÉTHYLAMINE", "ndma", "62-75-9"):
        assert [s.cle for s in registry.search(query, Role.ADMIN)] == ["cas:62-75-9"]

def test_search_partial_lists_candidates(registry):
    assert {s.cle for s in registry.search("nitroso", Role.ADMIN)} >= {"cas:62-75-9", "nom:nnitrosofoo"}

def test_current_is_latest_version_per_source_and_absent_when_dropped(registry):
    fiche = registry.fiche("nom:nnitrosofoo", Role.ADMIN, date(2026, 10, 1))
    fda = next(v for v in fiche.en_vigueur if v.source == "FDA")
    assert (fda.version, fda.absente) == ("2026-09-24", True)

def test_disagreement_ignores_provisional_and_unconvertible(registry):
    fiche = registry.fiche("nom:nnitrosobar", Role.ADMIN, date(2026, 10, 1))
    assert fiche.desaccord is False and [v.precision for v in fiche.provisoires] == ["provisoire"]

def test_minority_value_highlighted_tie_highlights_all():
    assert _ecarts(["96", "96", "26.5"]) == [False, False, True]
    assert _ecarts(["96", "26.5"]) == [True, True]

def test_number_parsing_follows_source_locale():
    assert parse_number("1,500", "FDA") == 1500 and parse_number("0,003", "ANSES") == 0.003
    assert to_ng_per_day("1.5", "µg/day", "FDA") == 1500 and to_ng_per_day("3", "mg/kg pc/j", "ANSES") is None

def test_public_sees_no_trace_of_interne_values(registry):
    fiche = registry.fiche("cas:62-75-9", Role.PUBLIC, date(2026, 10, 1))
    assert fiche.desaccord is False and "EMA" not in {s.source for s in fiche.sources}
    assert registry.search("n-nitroso-secret", Role.PUBLIC) == [] and registry.fiche("nom:nnitrososecret", Role.PUBLIC, date(2026, 10, 1)) is None
    assert all(c.source != "EMA" for c in registry.new_changes(Role.PUBLIC))
    assert registry.fiche("cas:62-75-9", Role.ADMIN, date(2026, 10, 1)).desaccord is True

def test_source_older_than_60_days_is_flagged(registry):
    ages = {s.source: s for s in registry.fiche("cas:62-75-9", Role.ADMIN, date(2026, 11, 23)).sources}
    assert (ages["FDA"].age_jours, ages["FDA"].ancienne) == (60, False)
    later = {s.source: s for s in registry.fiche("cas:62-75-9", Role.ADMIN, date(2026, 11, 24)).sources}
    assert later["FDA"].ancienne is True

def test_invalid_line_names_its_number(tmp_path):
    (tmp_path / "v.jsonl").write_text('{"substance": "x"}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="line 1"):
        Registry.from_jsonl(tmp_path / "v.jsonl", None)

def test_empty_corpus_finds_nothing():
    assert Retriever([]).match_all("nitroso", Role.ADMIN) == [] and Retriever([]).search("nitroso", Role.ADMIN, 4) == []
```

(`_ecarts` est une aide du test : elle construit des valeurs en vigueur de sources différentes et renvoie leurs `ecart`.)

- [ ] **Step 2: Run them and check they fail**

Run: `.venv/bin/python -m pytest -q tests/test_registry.py`
Expected: FAIL (`ModuleNotFoundError: src.domain.registry` ; `ValueError: corpus must not be empty`).

- [ ] **Step 3: Implement**

- **Visibilité :** toutes les méthodes partent des valeurs et changements filtrés par `can_access(role, item.classification)`.
- **Recherche :**
  - la saisie, pliée par `fold_name`, est comparée à `fold_name(substance)`, à chaque `fold_name(autre_nom)` et au CAS ;
  - s'il y a des égalités, seules celles-ci sont renvoyées ; sinon, les substances dont un nom plié contient la saisie ;
  - au plus 50 résultats, triés par nom.
- **Valeurs en vigueur :** les sources sont celles qui ont au moins une valeur visible. Pour chacune, sa dernière version visible donne la valeur, ou `absente=True` si la substance n'y figure pas.
- **Limites provisoires :** une précision qui contient « provisoire » va dans `provisoires`.
- **Désaccord :** plus d'un nombre distinct parmi les valeurs en vigueur convertibles (égalité à 1e-9 près en relatif).
- **Écart :** une valeur est en écart si elle diffère de la valeur la plus fréquente. En cas d'égalité de fréquence, toutes les valeurs convertibles sont en écart.
- **Historique :** les changements visibles de la clé, du plus récent au plus ancien.
- **`Retriever` :** retirer le refus du corpus vide. `_avg_length` vaut `1.0` sans document.
- **`DocumentIndex.__len__` :** renvoie le nombre de documents.

- [ ] **Step 4: Run the tests and check they pass**

Run: `.venv/bin/python -m pytest -q`
Expected: tout passe.

- [ ] **Step 5: Commit**

```bash
git add src/domain/registry.py src/domain/retriever.py src/domain/documents.py tests/test_registry.py
git commit -m "feat(registry): router-side registry with per-role disagreements and ages"
```

---

### Task 7: API du registre et ligne d'état (routeur)

**Files:**
- Modify: `src/api/main.py`, `src/api/schemas.py`
- Test: `tests/test_values_api.py`, `tests/test_api.py` (tests de statut existants)

**Interfaces:**
- Consumes: `Registry`, `resolve_values_path`, `resolve_changes_path`, `SubstanceSummary`, `SubstanceFiche`, `ChangeInfo`
- Produces :
  - **Schémas :** `ValueSearchRequest(query: str, 2–200, espaces retirés, extra="forbid")`, `ValueFicheRequest(cle: str, 1–120)`, `ValueSearchResponse(results: list[SubstanceSummary])`, `ChangesResponse(changes: list[ChangeInfo])`.
  - **`StatusResponse` :** + `changes: int | None = None` (`None` = registre indisponible), + `rejected_lists: list[str] = []`.
  - **`POST /v1/valeurs/recherche`** → `ValueSearchResponse`.
  - **`POST /v1/valeurs/fiche`** → `SubstanceFiche` ; 404 « Substance introuvable ».
  - **`GET /v1/valeurs/changements`** → `ChangesResponse`.
  - **Registre indisponible :** les trois routes répondent 404 « Registre indisponible ».
  - **Toutes les routes :** `Cache-Control: private, no-store` et `get_identity`.

- [ ] **Step 1: Write the failing tests**

Le fixture `values_client` :
- écrit dans `tmp_path` les valeurs et changements du fixture de la tâche 6 (deux changements nouveaux, dont un `interne`) ;
- écrit un `status.json` publié avec `"rejected_lists": [{"file": "listes/fda/fda.html", "reason": "…"}]` ;
- définit `VALEURS_PATH`, `CHANGEMENTS_PATH` et `STATUS_PATH`, retire `DOCUMENTS_PATH` ;
- renvoie `TestClient(create_app())`.

```python
def test_value_search_needs_identity(values_client):
    assert values_client.post("/v1/valeurs/recherche", json={"query": "ndma"}).status_code == 401

def test_value_search_text_is_not_logged(values_client, capsys, caplog):
    values_client.post("/v1/valeurs/recherche", json={"query": "nitrosodimethylamine"}, headers=PUBLIC_HEADERS)
    assert "nitrosodimethylamine" not in capsys.readouterr().err + caplog.text

def test_invisible_substance_is_the_same_404_as_unknown(values_client):
    hidden = values_client.post("/v1/valeurs/fiche", json={"cle": "nom:nnitrososecret"}, headers=PUBLIC_HEADERS)
    unknown = values_client.post("/v1/valeurs/fiche", json={"cle": "nom:inconnue"}, headers=PUBLIC_HEADERS)
    assert hidden.status_code == unknown.status_code == 404 and hidden.json() == unknown.json() == {"detail": "Substance introuvable"}

def test_status_counts_only_visible_new_changes(values_client):
    assert values_client.get("/v1/status", headers=PUBLIC_HEADERS).json()["changes"] == 1
    assert values_client.get("/v1/status", headers=ADMIN_HEADERS).json()["changes"] == 2

def test_status_lists_rejected_list_files(values_client):
    assert values_client.get("/v1/status", headers=PUBLIC_HEADERS).json()["rejected_lists"] == ["listes/fda/fda.html"]

def test_registry_routes_404_when_unavailable(monkeypatch):
    monkeypatch.delenv("VALEURS_PATH", raising=False)
    client = TestClient(create_app())
    response = client.post("/v1/valeurs/recherche", json={"query": "ndma"}, headers=PUBLIC_HEADERS)
    assert response.status_code == 404 and response.json() == {"detail": "Registre indisponible"}
    assert client.get("/v1/status", headers=PUBLIC_HEADERS).json()["changes"] is None

def test_home_goes_to_registry_when_there_is_no_avis(values_client):
    assert values_client.get("/", follow_redirects=False).headers["location"] == "/valeurs"
```

Mettre à jour `test_status_without_file_is_unavailable` et `test_status_hides_rejected_names_below_admin` dans `tests/test_api.py` pour les deux nouveaux champs (`"changes": None, "rejected_lists": []`).

- [ ] **Step 2: Run them and check they fail**

Run: `.venv/bin/python -m pytest -q tests/test_values_api.py`
Expected: FAIL (404 sur les routes absentes, champ `changes` inconnu).

- [ ] **Step 3: Implement in `main.py` and `schemas.py`**

- **Chargement :** `create_app` charge `Registry.from_jsonl(values_path, changes_path)` si `VALEURS_PATH` est défini et que le fichier existe, sinon `Registry([], [])`. Un fichier invalide fait échouer le démarrage, comme le corpus.
- **Page d'accueil :** `home_path()` vaut `"/valeurs"` si `registry.available()` et `len(documents) == 0`, sinon `"/recherche"`. Elle sert pour `/` et pour la redirection après connexion.
- **`/v1/status` :** `changes = len(registry.new_changes(role))` si le registre est disponible, sinon `None`. `rejected_lists` vient des `file` de `status.json` (les listes sont publiques).
- **Fiche :** `fiche(..., today=date.today())`.

- [ ] **Step 4: Run the tests and check they pass**

Run: `.venv/bin/python -m pytest -q` puis `.venv/bin/python evals/run_evals.py`
Expected: tout passe ; le benchmark garde 0 fuite.

- [ ] **Step 5: Commit**

```bash
git add src/api/main.py src/api/schemas.py tests/test_values_api.py tests/test_api.py
git commit -m "feat(registry): registry API, per-role change count in the status line"
```

---

### Task 8: Page `/valeurs` (routeur)

**Files:**
- Create: `src/api/static/values.html`
- Modify: `src/api/main.py` (route `GET /valeurs`), `src/api/static/search.html` (onglet et ligne d'état)
- Test: `tests/test_values_api.py`

**Interfaces:**
- Consumes: les routes de la tâche 7, `/v1/me`, `/v1/status`

- [ ] **Step 1: Write the failing tests**

```python
def test_values_page_requires_login(values_client):
    assert values_client.get("/valeurs", follow_redirects=False).headers["location"] == "/connexion"

def test_values_page_is_served_without_cache(logged_values_client):
    response = logged_values_client.get("/valeurs")
    assert response.status_code == 200 and response.headers["cache-control"] == "private, no-store"
    assert "Registre" in response.text and "score" not in response.text.lower()
```

(`logged_values_client` se connecte par `/connexion`, comme les tests existants de `/recherche` dans `tests/test_auth.py`.)

- [ ] **Step 2: Run them and check they fail**

Run: `.venv/bin/python -m pytest -q tests/test_values_api.py -k page`
Expected: FAIL (404).

- [ ] **Step 3: Implement the page and the links**

`values.html` reprend les styles de `search.html`. Elle suit la maquette de la spec §5.6 :
- **Recherche :** formulaire, `POST /v1/valeurs/recherche`. Un seul résultat exact ouvre la fiche (`POST /v1/valeurs/fiche`). Sinon, la liste des substances.
- **Fiche :**
  - le tableau « En vigueur » (source, limite, précision, version, état), avec la marque « sources en désaccord » ;
  - les lignes en écart en évidence ;
  - « absente de la liste » pour une substance absente de la dernière version ;
  - le bloc des limites provisoires à part ;
  - l'historique, replié au-delà de 3 lignes ;
  - l'extrait recopié tel quel ;
  - chaque source ouvre son `lien` dans un nouvel onglet.
- **Libellés d'état :** `tableau_officiel` → « lu dans la liste officielle », `lue_deux_fois` → « lu deux fois », `a_verifier` → « à vérifier sur la source » suivi de la raison.
- **Âge :** pour chaque source `ancienne`, « Liste <source> déposée il y a <n> jours : vérifier s'il existe une version plus récente. »
- **Changements :** sous le titre, la ligne d'état (même code que `search.html`). « · <n> changement(s) » mène à la liste `GET /v1/valeurs/changements`, groupée par source.
- **Aucun résultat :** « Aucune valeur relevée pour « … » dans les sources auxquelles vous avez accès. Cela ne veut pas dire qu'il n'y en a pas. »
- **Registre indisponible** (`changes` vaut `null`) : « Registre indisponible ».
- **Noms des sources :** `SC` → « Santé Canada ».

Dans `search.html` :
- un onglet « Registre » vers `/valeurs`, visible seulement si `changes` n'est pas `null` ;
- la ligne d'état ajoute « · <n> liste(s) non intégrée(s) : <noms> (voir avec la DSI) ».

- [ ] **Step 4: Run the tests and look at the page**

Run: `.venv/bin/python -m pytest -q`. Puis lancer le routeur avec les fichiers d'une vraie release du pipeline (tâche 5, sur les listes réelles) et ouvrir `/valeurs` dans le navigateur intégré, connecté en `interne` (compte de démonstration de `data/users.json`).
Expected: les tests passent. NDMA affiche ses deux sources avec leurs liens, une substance retirée affiche « absente de la liste », et la ligne d'état compte les changements.

- [ ] **Step 5: Commit**

```bash
git add src/api/static/values.html src/api/static/search.html src/api/main.py tests/test_values_api.py
git commit -m "feat(registry): /valeurs page, registry tab and status line"
```

---

### Task 9: Mesure, livraison et passation (les deux dépôts)

**Files:**
- Create (pipeline) : `eval/nitrosamines_eval.py`, `eval/nitrosamines_key.jsonl`, `tests/test_nitrosamines_eval.py`
- Modify (pipeline) : `RESULTS.md`, `eval/LISEZMOI.md`
- Modify (routeur) : `deploy/docker-compose.prod.yml` (variables `VALEURS_PATH`, `CHANGEMENTS_PATH` du service `api`), `docs/passation/exploitation.md`
- Create (routeur) : `docs/passation/guide-registre.md`

**Interfaces:**
- Consumes: `build_registry`, `read_fda_revisions`, `read_health_canada` (champ `row_date`), `fold_name`
- Produces : `uv run python eval/nitrosamines_eval.py --inbox data/inbox --key eval/nitrosamines_key.jsonl`, avec le code de sortie 1 si une cible est manquée

- [ ] **Step 1: Write the failing test of the measure** (données synthétiques)

```python
def test_revision_found_only_if_change_on_same_name_between_versions():
    found, missed = revisions_found([FdaRevision("30", "N-nitroso-foo", "Added", "2026-09-24")],
                                    changes=[("FDA", "nnitrosofoo", "2026-09-24")], first="2026-03-19", last="2026-09-24")
    assert (found, missed) == (1, [])

def test_revision_outside_deposited_range_is_not_counted():
    assert revisions_found([FdaRevision("3", "N-nitroso-x", "Added", "2024-01-01")], [], "2026-03-19", "2026-09-24") == (0, [])
```

- [ ] **Step 2: Run it and check it fails**, puis implémenter `revisions_found(revisions, changes, first, last) -> tuple[int, list[FdaRevision]]` et le script.

Une révision compte si sa date est après `first` et au plus `last`. Elle est retrouvée s'il existe un changement FDA sur le même nom plié, dans la première version déposée datée du jour de la révision ou après.

Le script calcule et affiche les cibles de la spec §6.4 :
  - révisions FDA, et lignes de Santé Canada dont la date tombe après la version précédente, retrouvées en changements : **100 %** ;
  - changements non expliqués par une révision ou une date : listés un par un pour relecture, cible **0** signalé à tort ;
  - clé de contrôle : chiffre faux sans « à vérifier » **0** ; paires « même nitrosamine » réunies **≥ 90 %** ; paires « différentes » fusionnées **0**.

  Run: `uv run pytest -q tests/test_nitrosamines_eval.py`
  Expected: PASS.

- [ ] **Step 3: Write the control key**

`eval/nitrosamines_key.jsonl` contient 30 nitrosamines relevées à la main dans les listes réelles de Santé Canada et de la FDA, par quelqu'un qui n'a lu ni le code ni la spec. C'est soit le développeur, soit un agent neuf si l'utilisateur le demande. Une ligne par valeur :

```json
{"source": "FDA", "version": "2026-09-24", "substance": "…", "valeur": "…", "unite": "ng/day"}
```

Plus des paires :

```json
{"meme": ["<nom chez SC>", "<nom à la FDA>"]}
{"differentes": ["…", "…"]}
```

Les cas difficiles sont choisis exprès :
- un nom écrit autrement d'une liste à l'autre ;
- un sigle partagé ;
- deux molécules aux noms proches ;
- une limite provisoire ;
- une valeur avec une note.

La provenance des listes et de la clé est décrite dans `eval/LISEZMOI.md`.

- [ ] **Step 4: Run the measure on the real lists and record it**

Run: `uv run python eval/nitrosamines_eval.py --inbox data/inbox --key eval/nitrosamines_key.jsonl`
Expected: les cibles de la spec §6.4 sont atteintes, sinon corriger puis relancer. Écrire les chiffres et les cas notables dans une section « Phase 3a : registre nitrosamines » de `RESULTS.md`, avec la date et les versions déposées.

- [ ] **Step 5: Delivery and handover**

- **`docker-compose.prod.yml`, service `api` :** `VALEURS_PATH=/data/current/valeurs.jsonl` et `CHANGEMENTS_PATH=/data/current/changements.jsonl`, au même format que `DOCUMENTS_PATH`.
- **`exploitation.md` :** les deux variables, et le dossier `listes/` du partage.
- **`guide-registre.md`**, pour l'équipe réglementaire, dans le ton de `guide-veille.md` :
  - où et comment déposer une liste (dossier, nom daté, une version par fichier) ;
  - lire une fiche (états, désaccord, limite provisoire, âge des sources) ;
  - « liste non intégrée » ;
  - ce que le registre ne fait pas : il ne télécharge rien, ne couvre pas encore l'EMA et la TGA, et ne fait aucun rapprochement par ressemblance.

Contrôle sans réseau : `deploy/check-offline.sh` du pipeline, sur une boîte qui contient des listes.
Expected: `OK : corpus produit sans réseau`.

- [ ] **Step 6: Commit (in each repository)**

```bash
# pipeline
git add eval/nitrosamines_eval.py eval/nitrosamines_key.jsonl eval/LISEZMOI.md tests/test_nitrosamines_eval.py RESULTS.md
git commit -m "eval(registry): nitrosamine measure against FDA revisions, Health Canada dates and a hand key"
# routeur (copie de travail)
git add deploy/docker-compose.prod.yml docs/passation/exploitation.md docs/passation/guide-registre.md
git commit -m "docs(registry): delivery settings and the regulatory team's guide"
```
