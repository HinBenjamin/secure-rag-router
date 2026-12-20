# Phase 3b : l'EMA, troisième agence du registre — plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Lire l'annexe Excel de l'EMA comme Santé Canada et la FDA : fiches, désaccords, versions, changements, mesure. Les renommages d'une version à l'autre sont signalés « peut-être un renommage », jamais fusionnés.

**Architecture:** Un lecteur `reader_ema.py` produit des `ListRow`, enrichies de la formule (SMILES), des synonymes et d'un drapeau « verdict » (pour « NMI »). La clé de rapprochement utilise en plus le SMILES identique, sauf s'il est porté par deux lignes d'une même version. `diff_versions` ajoute une `note` aux paires « retirée » / « ajoutée » qui ont le même médicament d'origine et la même limite. Le site affiche cette note.

**Tech Stack:** Python 3.12, pydantic v2, openpyxl (déjà installé), FastAPI, pytest.

**Spec:** `docs/superpowers/specs/2026-12-20-registre-ema-design.md` (design court, validé). Elle complète `docs/superpowers/specs/2026-12-19-registre-valeurs-design.md`, qui reste l'autorité pour tout le reste.

**Dépôts et branches** (déjà créés, partis des branches des PR ouvertes) :
- **Pipeline :** worktree `/private/tmp/claude-501/s/989098657135/scratchpad/pipeline-ema`, branche `registre-ema` (partie de `registre-valeurs`). Tâches 1, 2 et 4.
- **Routeur :** worktree `/private/tmp/claude-501/s/989098657135/scratchpad/registre-ema`, branche `registre-ema` (partie de `docs/registre-valeurs`). Tâches 3 et 4. Le dossier principal `/Users/hin.benjamin/rag_fast` est utilisé par une autre session : ne jamais y changer de branche.

**Tests :**
- pipeline : `PYTHONPATH=src /Users/hin.benjamin/doc-ingestion-pipeline/.venv/bin/python -m pytest -q`, depuis le worktree pipeline. Ne pas ajouter `-I`, qui ignore `PYTHONPATH`. Avant ce plan : 136 passed, 3 deselected.
- routeur : `/Users/hin.benjamin/rag_fast/.venv/bin/python -m pytest -q`, depuis le worktree routeur. Avant ce plan : 173 passed.

**Fichiers réels** (hors git) : `/private/tmp/claude-501/s/989098657135/scratchpad/dl-ema/{2025-05,2026-01,2026-07,actuelle}/ema.xlsx`. Ce sont les Rev. 9 (2025-05-15), Rev. 11 (2025-12-01), Rev. 13 (2026-06-01) et Rev. 14 (2026-10-01).

## Global Constraints

- Aucune connexion sortante, aucune nouvelle dépendance (pas de RDKit), pas de LLM.
- Valeur et unité recopiées telles qu'écrites. « NMI » reste « NMI ».
- Aucun rapprochement approximatif. Deux lignes ne sont reliées que par :
  - le nom complet plié ;
  - le CAS ;
  - le fichier d'alias ;
  - un synonyme complet publié par l'agence ;
  - le SMILES identique au caractère près (espaces de bord retirés).
- Un sigle ne relie jamais deux lignes.
- Un avertissement de renommage ne fusionne rien. Il dit « peut-être » et nomme le candidat.
- Une colonne ou un onglet attendu absent met le fichier de côté (`UnreadableList`), avec la raison en clair.
- Les modèles du contrat restent identiques dans les deux dépôts. `ChangeRecord.note` et `ChangeInfo.note` : `str`, défaut `""`, 200 caractères au plus.
- Les listes réelles restent hors de git (`data/` est ignoré).
- Textes d'interface en français.

## Review Focus

1. **Date de version écrite en texte** (« 01 October 2026 ») au lieu d'une date Excel : elle doit être lue, pas faire mettre le fichier de côté. Test : tâche 1.
2. **SMILES vide ou « NA »** sur deux lignes : il ne relie jamais rien. Test : tâche 2.
3. **Plusieurs candidats au renommage** (Mirabegron : 2 retirées, 2 ajoutées, même limite 400) : chaque note cite les candidats, 3 au plus, et rien n'est fusionné. Test : tâche 2.
4. **« NMI » face à des nombres** (EMA NMI, FDA 1500, SC 1500) : pas de désaccord, et la ligne EMA reste affichée. Test : tâche 3.
5. **Nouvel onglet dans une version future** (un « Revision history ») : il est ignoré avec un avertissement, sans mettre le fichier de côté. Test : tâche 1.

---

### Task 1: Lecteur EMA et dépôt (pipeline)

**Files:**
- Create: `src/ingest/reader_ema.py`
- Modify: `src/ingest/lists.py` (`ListRow`, `SOURCE_FOLDERS`)
- Modify: `tests/conftest.py` (en-têtes réels et fabrique de fichiers EMA)
- Test: `tests/test_reader_ema.py`, `tests/test_lists.py`

**Interfaces:**
- Produces :
  - `ListRow` gagne, avec ces défauts (Santé Canada et FDA inchangés) :
    - `smiles: str = ""` ;
    - `synonyms: tuple[str, ...] = ()` : noms complets, qui relient ;
    - `acronyms: tuple[str, ...] = ()` : pour la recherche seulement ;
    - `verdict: bool = False` : un mot de l'agence à la place d'un nombre, recopié, sans doute.
  - `reader_ema.EMA_URL = "https://www.ema.europa.eu/en/documents/other/appendix-1-acceptable-intakes-established-n-nitrosamines_en.xlsx"`.
  - `read_ema(path: Path) -> tuple[list[ListRow], list[str]]`.
  - `ema_row_date(value) -> str` : `"AAAA-MM-JJ"`, suivi de ` (marque)` si la case en porte une ; le texte brut replié si la date est illisible.
  - `SOURCE_FOLDERS["ema"] == "EMA"`.
- Consumes : `ListRow`, `UnreadableList`, `split_acronym` de `ingest.lists`.

**Le fichier réel :**
- Onglets « N-nitrosamines » et « Other N-nitroso-structures », reconnus par le début de leur titre replié en minuscules (`n-nitrosamines`, `other n-nitroso`).
- Dans chaque onglet, la date de version est la première date des 12 premières lignes : une date Excel, ou un texte lisible par `ema_row_date`.
- La ligne d'en-têtes est la première des 40 premières lignes qui contient au moins 3 en-têtes connus (19 ou 20 dans les vrais fichiers).
- En-têtes réels, espaces de bord retirés : `Structure`, `Name`, `IUPAC name`, `SMILES`, `CAS RN`, `Synonym/ Acronym` (« Synonym » avant 2026), `Source`, `CPCA Category` (onglet 1 seulement), `AI (ng/day)`, `Note`, `Publication date`.
- Colonnes exigées : `Name`, `SMILES`, `CAS RN`, `Synonym`, `Source`, `AI`, `Note`, `Publication date`, plus `CPCA Category` dans l'onglet 1. Elles sont reconnues par le début de l'en-tête replié.
- `Structure` et `IUPAC name` sont connues et ignorées. Toute autre colonne donne l'avertissement `colonne inconnue ignorée : « … »`.

- [ ] **Step 1: Write the failing tests**

Dans `tests/conftest.py`, ajouter les en-têtes réels (`EMA_HEADERS`, et `EMA_OTHER_HEADERS` sans `CPCA Category`) et :
- `make_ema_xlsx(path, sheets: dict[str, list[dict]], version: str, version_cell=None, headers=None) -> Path`. Pour chaque onglet : ligne 5 la date de version (`version_cell` si donné, sinon `datetime` de `version`), ligne 6 `"EMA/CHMP/1/2026/Rev. 1"`, en-têtes en ligne 20. Chaque dict de ligne a les clés `name`, `ai`, et en option `cas` (défaut `"NA"`), `smiles` (`""`), `synonym` (`None`), `source` (`""`), `category` (`3`), `note` (`None`), `pub` (`datetime(2023, 7, 1)`).
- `make_ema_version(inbox, version, rows, other_rows=()) -> Path`, qui écrit `inbox/listes/ema/<version>-ema.xlsx`.

Tests dans `tests/test_reader_ema.py` :

```python
def test_reads_both_sheets_with_category_note_and_origin(tmp_path)
    # onglet 1 : {"name": "1-methyl-4-nitrosopiperazine", "ai": 400, "cas": "16339-07-4", "synonym": "MeNP",
    #             "source": "Rifampicin", "note": "Limit derived using SAR"}
    # onglet 2 : {"name": "N-nitroso-biotin", "ai": 1500, "source": "D-biotin"}
    # attendu (valeur, unite, origin, cas, precision) :
    #   ("400", "ng/day", "Rifampicin", "16339-07-4", "catégorie 3 · Limit derived using SAR")
    #   ("1500", "ng/day", "D-biotin", "", "autre structure N-nitroso")
    # acronyms == ("MeNP",), synonyms == ()
def test_nmi_is_a_verdict_not_a_doubt(tmp_path)
    # ai "NMI" -> valeur "NMI", unite "", verdict True,
    # precision commence par "non mutagène : contrôlée selon ICH Q3A/B, pas de limite en ng/jour"
def test_empty_limit_and_decimal_limit(tmp_path)
    # ai None -> valeur "", verdict False ; ai 26.5 -> "26.5" ; ai 400 -> "400"
def test_cas_kept_only_when_it_looks_like_a_cas(tmp_path)
    # "57184-25-5" gardé ; "NA", "NS", None, datetime(2005, 4, 1) -> ""
def test_two_names_with_a_slash_give_two_rows(tmp_path)
    # name "N-nitroso-pseudoephedrine/   N-nitrosoephedrine", ai 1500, smiles "CC(N(C)N=O)C(O)c1ccccc1"
    # -> 2 lignes : noms "N-nitroso-pseudoephedrine" et "N-nitrosoephedrine", même valeur, même smiles
def test_synonym_cell_splits_full_names_from_acronyms(tmp_path)
    # "N-nitroso-desalkyl-quetiapine/ NDAQ" -> synonyms ("N-nitroso-desalkyl-quetiapine",), acronyms ("NDAQ",)
    # "NDMEA, NNDMA" -> synonyms (), acronyms ("NDMEA", "NNDMA")
def test_publication_dates_keep_their_mark(tmp_path)
    # ema_row_date(datetime(2023, 7, 1)) == "2023-07-01"
    # ema_row_date("01 October 2026 (new)") == "2026-10-01 (new)"
    # ema_row_date("15/01/2024 \n") == "2024-01-15"
    # ema_row_date("1 July 2023 (updated)") == "2023-07-01 (updated)"
    # ema_row_date("bientôt") == "bientôt"
def test_version_written_as_text_is_read(tmp_path)                       # Review Focus 1
    # version_cell "01 October 2026" dans un fichier 2026-10-01-ema.xlsx -> lu, pas d'erreur
def test_file_date_must_match_version_date(tmp_path)
    # fichier 2026-10-01-ema.xlsx, date de version 2026-06-01 -> UnreadableList,
    # match="la date du nom de fichier \\(2026-10-01\\) diffère de la date de version du fichier \\(2026-06-01\\)"
def test_missing_sheet_or_column_sets_the_file_aside(tmp_path)
    # sans l'onglet 2 -> UnreadableList, match="onglet « Other N-nitroso-structures » absent"
    # en-tête SMILES renommé "Formula" -> UnreadableList, match="onglet « N-nitrosamines » : colonne « SMILES » absente"
def test_old_synonym_header_is_accepted(tmp_path)
    # en-tête "Synonym" au lieu de "Synonym/ Acronym" -> lu
def test_extra_sheet_is_ignored_with_a_warning(tmp_path)                  # Review Focus 5
    # onglet supplémentaire "Revision history" -> lignes lues, avertissement "onglet inconnu ignoré : « Revision history »"
```

Dans `tests/test_lists.py` : `test_scan_reads_ema_folder`. Un fichier `listes/ema/2026-10-01-ema.xlsx` donne `ListFile(source="EMA", version="2026-10-01", …)`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `PYTHONPATH=src /Users/hin.benjamin/doc-ingestion-pipeline/.venv/bin/python -m pytest -q tests/test_reader_ema.py tests/test_lists.py`
Expected: FAIL (`ModuleNotFoundError: ingest.reader_ema`, `KeyError` ou assertion sur la source EMA).

- [ ] **Step 3: Implement**

`ListRow` gains its four fields, and `SOURCE_FOLDERS` gains `"ema": "EMA"`. `read_ema` follows `read_health_canada`:
- `_text` for the cells, header detection by known prefixes;
- `UnreadableList("fichier Excel illisible")` when openpyxl fails.

Rules:
- **Name split.** The name cell is split on `\s*/\s+|\s+/\s*`, giving one row per name. Each name goes through `split_acronym`.
- **Synonym split.** The synonym cell is split on `,` and `/`. An element that contains `nitros` (any case) and has at least 10 characters goes to `synonyms`; the others go to `acronyms`.
- **SMILES.** Stripped of edge spaces; `"NA"` and empty give `""`.
- **CAS.** Kept only if it matches `^\d{2,7}-\d{2}-\d$` after stripping.
- **Limits.**
  - A number gives `f"{value:g}"` (`26.5`, `400`).
  - `"NMI"` gives `verdict=True`, `unite=""`, and the precision label first.
  - Empty gives `valeur=""`.
- **Precision.** The parts are joined with ` · `, in this order:
  - « catégorie N » (sheet 1) or « autre structure N-nitroso » (sheet 2);
  - then the note, with whitespace collapsed.
- **Row date.** `row_date = ema_row_date(...)`.
- **Extract.** The row's non-empty cells, joined with ` | `, cut at 2000 characters.
- **Version check.** It runs only if the file name starts with a date.
- **Date parsing.** `ema_row_date` reads, in order:
  - `datetime` and `date` objects;
  - then the text, cut at the first `(` and stripped, tried in the formats `%d %B %Y`, `%d/%m/%Y` and `%Y-%m-%d`;
  - the mark is `(…)` taken from the text, with whitespace collapsed.

- [ ] **Step 4: Run the tests to verify they pass, then the whole suite**

Run: `PYTHONPATH=src /Users/hin.benjamin/doc-ingestion-pipeline/.venv/bin/python -m pytest -q`
Expected: all pass (136 + the new tests).

- [ ] **Step 5: Check on the 4 real files**

Run: a short script (in the scratchpad, not committed) that calls `read_ema` on each real file.
Expected:
- 4 readings without `UnreadableList`, with the version check passing, if the file is named after its version: copy it under a name like `2026-10-01-ema.xlsx` before reading;
- Rev. 14: 272 rows, plus one per extra name of the « / » cells;
- 19 rows `NMI`;
- 1 row with `valeur == ""`.

- [ ] **Step 6: Commit**

```bash
git add src/ingest/reader_ema.py src/ingest/lists.py tests/conftest.py tests/test_reader_ema.py tests/test_lists.py
git commit -m "feat(registry): EMA reader (Excel appendix, NMI verdicts, SMILES, synonyms)"
```

---

### Task 2: Registre : EMA, verdicts, SMILES et avertissement de renommage (pipeline)

**Files:**
- Modify: `src/ingest/contract.py` (`ChangeRecord.note`)
- Modify: `src/ingest/lists.py` (`NameRow.smiles`, `KeyResolver`)
- Modify: `src/ingest/registry.py` (`READERS`, `URLS`, `_record`, `build_registry`, `diff_versions`)
- Test: `tests/test_registry.py`, `tests/test_lists.py`, `tests/test_contract.py`

**Interfaces:**
- Consumes : `read_ema`, `EMA_URL`, `ListRow.smiles/synonyms/acronyms/verdict` (tâche 1).
- Produces :
  - `ChangeRecord.note: str = Field(default="", max_length=200)` ;
  - `NameRow.smiles: str = ""` ;
  - textes exacts des notes (le site les affiche tels quels) :
    - retirée : `peut-être renommée en « {noms} » (même médicament d'origine, même limite) : vérifier`
    - ajoutée : `peut-être l'ancienne « {noms} » renommée (même médicament d'origine, même limite) : vérifier`

    où `{noms}` est la liste triée des substances candidates, 3 au plus, jointes par `» ou «`, le tout coupé à 200 caractères.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_lists.py
def test_identical_smiles_links_two_names()
    # KeyResolver([NameRow(("A-nitroso",), "", smiles="CCN(C)N=O"), NameRow(("B-nitroso",), "", smiles="CCN(C)N=O")])
    # -> key("A-nitroso", "") == key("B-nitroso", "")
def test_empty_smiles_never_links()                                       # Review Focus 2
    # deux NameRow avec smiles "" -> clés différentes

# tests/test_registry.py (avec make_ema_version)
def test_ema_values_are_official_with_their_link(tmp_path)
    # source "EMA", lien == EMA_URL, etat "tableau_officiel"
def test_nmi_is_official_without_doubt_and_empty_cell_is_flagged(tmp_path)
    # NMI -> ("tableau_officiel", "") ; ai None -> ("a_verifier", "case vide dans la liste")
def test_limit_becoming_nmi_is_a_value_change(tmp_path)
    # 2026-06-01 : 1500 ; 2026-10-01 : NMI -> un changement genre "valeur", apres commence par "NMI"
def test_rename_with_same_smiles_is_not_a_change(tmp_path)
    # 2026-06-01 "N-nitroso-desbutyldronedarone" smiles S ; 2026-10-01 "N-nitroso-desbutyldronedaron+B97:B139e" smiles S
    # -> aucun changement, une seule cle
def test_smiles_shared_inside_one_version_does_not_merge(tmp_path)
    # "N-nitroso-pseudoephedrine/ N-nitrosoephedrine" -> deux cle distinctes
def test_ema_synonym_links_to_another_agency_but_acronym_does_not(tmp_path)
    # EMA synonym "N-nitroso-desalkyl-quetiapine/ NDAQ" + SC "N-nitroso-desalkyl-quetiapine" -> même cle
    # EMA ligne "4-(methylnitrosamino)-1-(3-pyridyl)-1-butanone" de sigle "NNK" + SC ligne nommée "NNK" -> cle différentes
def test_rename_hint_on_both_sides(tmp_path)
    # 2026-06-01 : "N-deshydroxyethyl-N-nitroso dasatinib" 400 source "Dasatinib"
    # 2026-10-01 : "N-nitroso-N-deshydroxyethyl-dasatinib" 400 source "Dasatinib"
    # -> retrait.note == "peut-être renommée en « N-nitroso-N-deshydroxyethyl-dasatinib » (même médicament d'origine, même limite) : vérifier"
    #    ajout.note  == "peut-être l'ancienne « N-deshydroxyethyl-N-nitroso dasatinib » renommée (même médicament d'origine, même limite) : vérifier"
def test_no_rename_hint_without_same_origin_and_limit(tmp_path)
    # même origine, limite 400 contre 1500 -> notes vides ; origine vide des deux côtés -> notes vides
def test_rename_hint_names_every_candidate_up_to_three(tmp_path)          # Review Focus 3
    # 2 retirées et 2 ajoutées "Mirabegron" 400 -> chaque retrait cite les 2 ajoutées (« A » ou « B ») ; 4 ajoutées -> 3 citées
    # et 4 cle distinctes : rien n'est fusionné

# tests/test_contract.py
def test_change_note_is_optional_and_bounded()
    # ChangeRecord sans note -> note == "" ; note de 201 caractères -> ValidationError
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `PYTHONPATH=src /Users/hin.benjamin/doc-ingestion-pipeline/.venv/bin/python -m pytest -q tests/test_registry.py tests/test_lists.py tests/test_contract.py`
Expected: FAIL (`note` inconnu, `smiles` inconnu, source EMA « format non pris en charge »).

- [ ] **Step 3: Implement**

- **Contract and wiring.** `ChangeRecord.note` is added. `READERS[("EMA", ".xlsx")] = read_ema` and `URLS["EMA"] = EMA_URL`.
- **`_record`.**
  - `etat` is `tableau_officiel` if the number is read **or** `row.verdict`.
  - Doubt: `"case vide dans la liste"` if `row.valeur == ""`; otherwise `"valeur sans nombre"` if there is no number and no verdict.
  - `autres_noms` = acronym, acronyms, the names from `alternative_names`, then synonyms, without duplicates, order kept.
- **`build_registry`.**
  - The `NameRow` of each row carries its `synonyms`.
  - It carries its `smiles` only if no other row of the same `(source, version)` has the same one. Count by `ListFile` before calling `KeyResolver`.
- **`KeyResolver`.**
  - A non-empty `smiles` adds a `smi:<smiles>` node to the union.
  - A `smi:` node is never a key: the key stays the CAS, otherwise the first sorted name.
- **`diff_versions`.** After the loop:
  - for each retrait/ajout pair where the before rows of one and the after rows of the other have the same set of non-empty origins and the same `figures(...)`, write the note on both sides;
  - use `model_copy(update={"note": …})`, since the records are frozen.

- [ ] **Step 4: Run the tests to verify they pass, then the whole suite**

Run: `PYTHONPATH=src /Users/hin.benjamin/doc-ingestion-pipeline/.venv/bin/python -m pytest -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src/ingest/contract.py src/ingest/lists.py src/ingest/registry.py tests/test_registry.py tests/test_lists.py tests/test_contract.py
git commit -m "feat(registry): EMA in the registry, NMI verdicts, SMILES identity, rename hints"
```

---

### Task 3: Site : note des changements, NMI, guide (routeur)

**Files:**
- Modify: `src/domain/registry.py` (`ChangeInfo.note`)
- Modify: `src/api/static/values.html` (`changeLine`)
- Modify: `docs/passation/guide-registre.md`
- Modify: `docs/superpowers/specs/2026-12-19-registre-valeurs-design.md` (§2.1 ligne EMA, §6.2 ligne EMA)
- Test: `tests/test_registry.py`, `tests/test_values_api.py`

**Interfaces:**
- Consumes : `changements.jsonl` avec le champ `note` (tâche 2).
- Produces : `ChangeInfo.note: str = Field(default="", max_length=200)`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_registry.py
def test_change_note_is_loaded()
    # une ligne de changements.jsonl avec "note": "peut-être renommée en « X » …" -> ChangeInfo.note identique ;
    # sans "note" -> ""
def test_nmi_does_not_vote_and_stays_shown()                              # Review Focus 4
    # EMA "NMI" unite "" ; FDA "1500" ng/day ; SC "1500" ng/day -> fiche.desaccord False,
    # la ligne EMA est dans en_vigueur avec ecart False

# tests/test_values_api.py
def test_values_page_shows_change_notes()
    # values.html contient "change.note"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `/Users/hin.benjamin/rag_fast/.venv/bin/python -m pytest -q tests/test_registry.py tests/test_values_api.py`
Expected: FAIL (`extra_forbidden` sur `note`, et la page ne contient pas `change.note`). `test_nmi_does_not_vote_and_stays_shown` passe peut-être déjà : c'est un test de garde, à noter au registre s'il passe d'emblée.

- [ ] **Step 3: Implement**

- `ChangeInfo.note`. In `changeLine`, after the before → after, add `if (change.note) text += " · " + change.note;`.
- **Guide.** Section « EMA »:
  - the folder `listes/ema/` and the file address (`EMA_URL`);
  - name the file with the version date shown at the top of the file (`2026-10-01-ema.xlsx`), otherwise it is set aside;
  - « NMI » = non mutagène, contrôlée selon ICH Q3A/B, pas de limite en ng/jour;
  - « autre structure N-nitroso »;
  - « peut-être un renommage … : vérifier », which merges nothing: if it is a rename, add the two names to `nitrosamines.csv`.
- **Spec.** In §2.1, the EMA row becomes: Excel annexe 1, identifiers name / CAS / SMILES / synonyms, a publication date per row with the marks « (new) » and « (update…) », Rev. 14 of 2026-10-01, verified yes. In §6.2, the EMA row points to the short design.

- [ ] **Step 4: Run the tests to verify they pass, then the whole suite**

Run: `/Users/hin.benjamin/rag_fast/.venv/bin/python -m pytest -q`
Expected: all pass (173 + the new tests).

- [ ] **Step 5: Commit**

```bash
git add src/domain/registry.py src/api/static/values.html tests/test_registry.py tests/test_values_api.py docs/passation/guide-registre.md docs/superpowers/specs/2026-12-19-registre-valeurs-design.md
git commit -m "feat(registry page): change notes (possible renames), EMA in the guide"
```

---

### Task 4: Mesure sur les vraies listes, clé de contrôle, résultats (les deux dépôts)

**Files:**
- Modify: `eval/nitrosamines_eval.py`, `eval/nitrosamines_key.jsonl`, `eval/LISEZMOI.md`, `RESULTS.md` (pipeline)
- Test: `tests/test_nitrosamines_eval.py` (pipeline)

**Interfaces:**
- Consumes : `read_ema`, `ListRow.row_date` (tâche 1), `ChangeRecord.note` (tâche 2).

- [ ] **Step 1: Write the failing tests**

```python
def test_ema_marked_rows_are_announced(tmp_path)
    # 2026-06-01 : A 400 ; 2026-10-01 : A 1500 pub "01 July 2023 (update)", B 400 pub "01 October 2026 (new)"
    # -> sortie "Changements annoncés retrouvés : 2/2"
def test_ema_new_row_linked_by_key_counts_as_linked_rename(tmp_path)
    # 2026-06-01 : X smiles S ; 2026-10-01 : Y smiles S pub "01 October 2026 (new)"
    # -> compté retrouvé, avec la ligne "  renommage relié : EMA 2026-10-01 : Y"
def test_unexplained_changes_show_their_rename_note(tmp_path)
    # paire retirée/ajoutée avec note -> la note est imprimée sous le changement, et le bilan dit
    # "dont N avec l'avertissement « peut-être un renommage »"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `PYTHONPATH=src /Users/hin.benjamin/doc-ingestion-pipeline/.venv/bin/python -m pytest -q tests/test_nitrosamines_eval.py`
Expected: FAIL.

- [ ] **Step 3: Implement**

The EMA versions kept are read again with `read_ema`. For each successive pair, a row of the later version is announced if:
- its `row_date` carries a mark containing `new` or `update`;
- or its date falls strictly after the earlier version and on or before the later one.

An announced row counts as found if:
- its `(EMA, fold_name(name), version)` is among the changes;
- or its `cle` in that version already existed in the earlier version. That is a linked rename, printed as such.

Each unexplained change prints its `note` when it has one, and the summary counts the notes.

- [ ] **Step 4: Run the tests to verify they pass, then the whole suite**

Run: `PYTHONPATH=src /Users/hin.benjamin/doc-ingestion-pipeline/.venv/bin/python -m pytest -q`
Expected: all pass.

- [ ] **Step 5: Prepare the real inbox** (hors git)

- Copy `pipeline/data/inbox/listes/{sc,fda}` to `pipeline-ema/data/inbox/listes/`.
- Copy the 4 EMA files under `pipeline-ema/data/inbox/listes/ema/`, named `2025-05-15-ema.xlsx`, `2025-12-01-ema.xlsx`, `2026-06-01-ema.xlsx` and `2026-10-01-ema.xlsx`.

- [ ] **Step 6: Extend the control key with a fresh agent**

Dispatch a fresh subagent. It has not seen the code: it reads the 4 real EMA files itself, with its own throwaway scripts in `scratchpad/cle-controle`.
- **Values.** It adds to `eval/nitrosamines_key.jsonl` about twenty `{"source": "EMA", "version", "substance", "valeur", "unite"}` lines, read by hand across the 4 versions. The sample must include:
  - at least 3 `NMI` lines (`unite` `""`);
  - 26.5;
  - a row from the « Other N-nitroso-structures » sheet;
  - a value that changed between two versions.
- **Pairs.** It also adds:
  - at least 4 `"meme"` pairs (EMA versus SC or FDA, written differently);
  - at least 3 `"differentes"` pairs, including `["N-nitroso-pseudoephedrine", "N-nitrosoephedrine"]`.
- **Constraint.** The agent never reads the registry's output.

- [ ] **Step 7: Run the measure**

Run (depuis le worktree pipeline) : `PYTHONPATH=src /Users/hin.benjamin/doc-ingestion-pipeline/.venv/bin/python eval/nitrosamines_eval.py --inbox data/inbox --key eval/nitrosamines_key.jsonl`
Expected:
- no « mise de côté » for the EMA files;
- announced EMA changes 100 %;
- 0 wrong figures, 0 missing;
- 0 different molecules merged.

Same molecule: report the figure, with and without the alias lines it proposes. Unexplained EMA changes: list them, with the number that carry the rename warning.

- [ ] **Step 8: Write the results and the provenance**

- **`RESULTS.md`.** A « Phase 3b — EMA » section:
  - the measure figures;
  - the size of the registry: substances, how many in 2 and in 3 lists, disagreements, `a_verifier`;
  - the alias lines proposed for the renames, not deposited.
- **`eval/LISEZMOI.md`.** For each file, its source: the EMA address for the current version, and the `web.archive.org` captures for the others (`20250531042528`, `20260109204110`, `20260731011917`). Note that the reuse conditions are to be confirmed before any commercial presentation.

- [ ] **Step 9: Commit**

```bash
git add eval/nitrosamines_eval.py eval/nitrosamines_key.jsonl eval/LISEZMOI.md RESULTS.md tests/test_nitrosamines_eval.py
git commit -m "eval(registry): EMA announced changes, control key, phase 3b results"
```
