# Phase 2 : mise en production — plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Faire tourner la recherche exacte sur les ~40 avis du dossier partagé, mise à jour chaque nuit, avec tableaux signalés, comptes individuels, journal d'accès, livrée hors ligne dans Docker.

**Architecture:** Le pipeline lit une boîte de dépôt `inbox/{public,interne,admin}/`, convertit avec un cache Docling sûr, écarte document par document ce qui échoue, et publie une « version » complète derrière un lien `current` remplacé d'un coup. Le routeur lit `current/`, ajoute connexion par mot de passe, sessions en mémoire et journal JSONL. Deux images Docker ; le pipeline tourne sans réseau.

**Tech Stack:** Python 3.12, FastAPI, pydantic v2, Docling 2.159.1, pypdf, pytest, uv (pipeline), Docker + compose, systemd.

**Spec:** `docs/superpowers/specs/2026-12-18-phase2-production-design.md` (s'appuie sur `2026-12-17-doc-ingestion-pipeline-design.md`).

**Dépôts :** routeur `/Users/hin.benjamin/rag_fast` (branche `docs/phase2-production-design`) ; pipeline `/Users/hin.benjamin/doc-ingestion-pipeline` (créer la branche `phase2-production` avant la première modification). Tâches 1 à 5 : pipeline. Tâches 6 à 8 : routeur. Tâches 9 à 11 : les deux.

**Tests :** pipeline `uv run pytest -q` (rapides) et `uv run pytest -q -m slow` ; routeur `.venv/bin/python -m pytest -q` et `.venv/bin/python evals/run_evals.py`.

## Global Constraints

- Droits partout ; un document refusé et un document inconnu donnent la même 404 « Document introuvable ».
- Le texte d'une recherche n'apparaît jamais dans une adresse ni dans un journal. Un mot de passe non plus.
- Aucune connexion sortante en production. Pipeline : `network_mode: none`. Routeur : sans clé LLM.
- Aucune nouvelle dépendance Python si la bibliothèque standard suffit : mots de passe avec `hashlib.scrypt` ; formulaire de connexion lu avec `urllib.parse.parse_qs` (pas de `python-multipart`).
- Jamais `torch.load(weights_only=False)`. Jamais d'identité de navigateur pour télécharger.
- Ni PDF, ni données générées, ni `users.json` de production dans git. Ne pas lire `.env`.
- Textes d'interface en français, sans jargon. Libellés des niveaux : `public` « Conseiller terrain », `interne` « Chargé de veille », `admin` « Direction ».
- Volume : ~40 avis, 4 utilisateurs, 1 serveur, 1 processus routeur.

## Review Focus

1. **Un PDF déplacé de `interne/` vers `public/` (ou l'inverse) entre deux nuits** : le niveau suit à la publication suivante, aucun morceau ne garde l'ancien niveau. → test `test_moved_pdf_changes_level_without_reconverting` (tâche 3).
2. **Un PDF retiré de la boîte** : sa fiche, son PDF et ses morceaux disparaissent à la publication suivante. → `test_removed_pdf_disappears_from_next_release` (tâche 3).
3. **Un compte désactivé pendant qu'une session est ouverte** : refusé dès la requête suivante, sans redémarrage. → `test_disabled_account_loses_open_session` (tâche 7).
4. **Un nom de fichier avec espaces, accents et majuscules** (« Avis Anses Été 2023 (copie).pdf ») : traverse pipeline et routeur, PDF ouvrable. → `test_inbox_accepts_spaced_accented_name` (tâche 2) et `test_pdf_with_spaced_accented_name_opens` (tâche 6).
5. **Deux mises à jour lancées en même temps** (minuteur + lancement manuel) : la seconde s'arrête sans rien toucher. → `test_second_concurrent_run_exits_without_publishing` (tâche 3).

---

### Task 1: Cache Docling sûr et conversion hors ligne (pipeline)

**Files:**
- Modify: `src/ingest/docling_extract.py`
- Test: `tests/test_extract.py`

**Interfaces:**
- Produces: `parse_cached(pdf: Path, cache_dir: Path) -> DoclingDocument` (même signature) ; `conversion_fingerprint() -> str` ; exception `ConversionFailed(Exception)` ; variables d'environnement lues par `_converter()` : `DOCLING_ARTIFACTS_PATH` (absent = téléchargement normal), `TABLE_MODE` (`fast` | `accurate`, défaut `fast` jusqu'à la tâche 4).

- [ ] **Step 1: Write the failing tests**

```python
def test_cache_key_includes_conversion_options(avis_pdf, tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(docling_extract, "_convert", lambda pdf: calls.append(pdf) or _success(avis_pdf))
    monkeypatch.setattr(docling_extract, "conversion_fingerprint", lambda: "aaaa")
    parse_cached(avis_pdf, tmp_path); parse_cached(avis_pdf, tmp_path)
    monkeypatch.setattr(docling_extract, "conversion_fingerprint", lambda: "bbbb")
    parse_cached(avis_pdf, tmp_path)
    assert len(calls) == 2

def test_partial_conversion_is_not_cached(avis_pdf, tmp_path, monkeypatch):
    monkeypatch.setattr(docling_extract, "_convert", lambda pdf: _result(ConversionStatus.PARTIAL_SUCCESS))
    with pytest.raises(ConversionFailed):
        parse_cached(avis_pdf, tmp_path)
    assert list(tmp_path.iterdir()) == []

def test_interrupted_cache_write_leaves_no_entry(avis_pdf, tmp_path, monkeypatch):
    monkeypatch.setattr(docling_extract, "_convert", lambda pdf: _success(avis_pdf))
    monkeypatch.setattr(DoclingDocument, "save_as_json", lambda self, path: path.write_text("{tronqu") or 1 / 0)
    with pytest.raises(ZeroDivisionError):
        parse_cached(avis_pdf, tmp_path)
    assert not list(tmp_path.glob("*.json"))
```

`_result(status)` / `_success(pdf)` : petits objets de test avec `.status` et `.document` (le document réel converti une fois par la fixture lente, ou un `DoclingDocument(name="t")` vide).

```python
@pytest.mark.slow
def test_converts_offline_with_local_artifacts(avis_pdf, tmp_path, monkeypatch):
    artifacts = os.environ.get("DOCLING_ARTIFACTS_PATH")
    if not artifacts:
        pytest.skip("lancer après `docling-tools models download -o <dossier>`")
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    docling_extract._converter.cache_clear()
    assert docling_chunks(parse_cached(avis_pdf, tmp_path), entry)
```

- [ ] **Step 2: Run, expect FAIL** — `uv run pytest -q tests/test_extract.py -k "cache_key or partial or interrupted"` → FAIL (`ConversionFailed` absent, cache non clé sur les options).

- [ ] **Step 3: Implement**
  - `_convert(pdf) -> ConversionResult` (plus `.document`) ; `parse_cached` lève `ConversionFailed(f"{pdf.name}: {status}")` si `status != ConversionStatus.SUCCESS`.
  - `conversion_fingerprint()` = 12 premiers caractères du sha256 de `f"{version('docling')}|do_ocr=False|table_mode={TABLE_MODE}"`.
  - Fichier de cache `<sha256 du PDF>-<empreinte>.json`, écrit dans `<nom>.tmp` puis `os.replace`.
  - `_converter()` lit `TABLE_MODE` (`TableFormerMode.FAST|ACCURATE` dans `options.table_structure_options.mode`) et `DOCLING_ARTIFACTS_PATH` (`PdfPipelineOptions(artifacts_path=...)`).
  - Les anciens fichiers `<sha256>.json` du pilote deviennent orphelins : laisser, une ligne dans `notes/extraction.md`.

- [ ] **Step 4: Run, expect PASS** — même commande, puis `uv run pytest -q`.

- [ ] **Step 5: Offline check (manuel, avant d'aller plus loin)**

Run: `uv run docling-tools models download layout tableformer -o data/models && DOCLING_ARTIFACTS_PATH=$PWD/data/models uv run pytest -q -m slow -k offline`
Expected: 1 passed. Sinon : arrêter et noter dans le journal ce qui part sur le réseau ; la tâche 9 en dépend.

- [ ] **Step 6: Commit** — `git commit -m "feat: safe Docling cache keyed by options, offline artifacts"`

### Task 2: Boîte de dépôt et métadonnées (pipeline)

**Files:**
- Create: `src/ingest/inbox.py`, `src/ingest/metadata.py`, `tests/test_inbox.py`
- Modify: `src/ingest/contract.py` (ajout `SourceInfo`), `src/ingest/docling_extract.py`, `src/ingest/baseline.py` (annotation `SourceInfo`), `sources-hal.csv` (déjà présent, à commiter), `README.md`

**Interfaces:**
- Produces:
  - `contract.SourceInfo` (dataclass figée) : `file: str, title: str, saisine: str, published_at: str, classification: Classification`. `docling_chunks(doc, source: SourceInfo, ...)` et `baseline_chunks(pdf, source: SourceInfo, ...)` l'acceptent (un `ManifestEntry` passe aussi : mêmes attributs).
  - `inbox.InboxFile` (dataclass) : `file: str, path: Path, classification: Classification`.
  - `inbox.scan_inbox(inbox: Path) -> tuple[list[InboxFile], list[str], list[str]]` → (fichiers, avertissements, bloquants).
  - `inbox.load_overrides(inbox: Path) -> tuple[dict[str, dict[str, str]], list[str]]` → (`fichier` → `{titre?, saisine?, date?}` non vides, avertissements).
  - `metadata.find_saisine(text: str) -> str` ; `metadata.find_signature_date(text: str) -> str` (`AAAA-MM-JJ` ou `""`) ; `metadata.UNDATED = "s.d."`.
  - `metadata.describe(doc: DoclingDocument, item: InboxFile, overrides: dict[str, str]) -> tuple[SourceInfo, list[str]]` → (infos, avertissements).

- [ ] **Step 1: Write the failing tests** (`tests/test_inbox.py`)

```python
def test_scan_reads_three_levels_and_ignores_others(tmp_path):
    for level in ("public", "interne", "admin"):
        (tmp_path / level).mkdir(); (tmp_path / level / f"{level}.pdf").write_bytes(b"%PDF-1.4")
    (tmp_path / "perdu.pdf").write_bytes(b"%PDF"); (tmp_path / "brouillon").mkdir()
    (tmp_path / "brouillon" / "x.pdf").write_bytes(b"%PDF")
    files, warnings, blocking = scan_inbox(tmp_path)
    assert {(f.file, f.classification) for f in files} == {("public.pdf", "public"), ("interne.pdf", "interne"), ("admin.pdf", "admin")}
    assert len(warnings) == 2 and blocking == []

def test_same_name_in_two_levels_is_blocking(tmp_path):
    for level in ("public", "interne"):
        (tmp_path / level).mkdir(); (tmp_path / level / "avis.pdf").write_bytes(b"%PDF")
    assert scan_inbox(tmp_path)[2] == ["avis.pdf : présent dans plusieurs niveaux (interne, public)"]

def test_inbox_accepts_spaced_accented_name(tmp_path):
    (tmp_path / "public").mkdir(); (tmp_path / "public" / "Avis Anses Été 2023 (copie).pdf").write_bytes(b"%PDF")
    assert scan_inbox(tmp_path)[0][0].file == "Avis Anses Été 2023 (copie).pdf"

def test_find_saisine_across_line_break():
    assert find_saisine("Avis de l'Anses\nSaisine n° 2018-SA-\n0214\n") == "2018-SA-0214"
    assert find_saisine("aucun numéro") == ""

def test_find_signature_date():
    assert find_signature_date("Maisons-Alfort, le 17 novembre 2023\nAVIS") == "2023-11-17"
    assert find_signature_date("Maisons-Alfort, le 1er février 2021") == "2021-02-01"
    assert find_signature_date("sans date") == ""

def test_overrides_win_and_bad_date_is_warned(tmp_path):
    (tmp_path / "metadonnees.csv").write_text("fichier,titre,saisine,date\na.pdf,Titre corrigé,,2022-13-01\n", encoding="utf-8")
    overrides, warnings = load_overrides(tmp_path)
    assert overrides == {"a.pdf": {"titre": "Titre corrigé"}}
    assert warnings == ["metadonnees.csv ligne 2 : date invalide « 2022-13-01 » (attendu AAAA-MM-JJ)"]

def test_describe_falls_back_and_warns():
    info, warnings = describe(DoclingDocument(name="vide"), InboxFile("x.pdf", Path("x.pdf"), "public"), {})
    assert (info.title, info.saisine, info.published_at) == ("x", "", "s.d.")
    assert len(warnings) == 2  # saisine et date introuvables
```

- [ ] **Step 2: Run, expect FAIL** — `uv run pytest -q tests/test_inbox.py` → `ModuleNotFoundError`.

- [ ] **Step 3: Implement**
  - `scan_inbox` : seuls `inbox/<niveau>/*.pdf` (insensible à la casse de l'extension) ; tout autre PDF → avertissement `« <chemin relatif> : ignoré (hors public/, interne/, admin/) »` ; nom validé par `bare_file_name` et ≤ 200 caractères, sinon avertissement et ignoré ; doublon de nom → bloquant (message exact du test, niveaux triés).
  - `find_saisine` : `re.search(r"\b(\d{4})\s*-\s*SA\s*-\s*(\d{4})\b", text)` → `f"{a}-SA-{b}"`.
  - `find_signature_date` : `le (1er|\d{1,2}) (janvier|…|décembre) (\d{4})`, mois en minuscules avec ou sans accent (`fevrier`, `aout`, `decembre`).
  - `describe` : texte des pages 1 à 3 (items dont `prov[0].page_no <= 3`) ; titre = premier `TitleItem`, sinon premier `SectionHeaderItem`, sinon nom sans `.pdf` ; tronqué à 200 ; surcharges appliquées en dernier ; date manquante → `UNDATED` + avertissement `« <file> : date introuvable »` ; saisine manquante → `""` + `« <file> : saisine introuvable »`.
  - `README.md` : section « Boîte de dépôt » (arborescence, `metadonnees.csv`, `sources-hal.csv` et sa licence CC BY-NC-ND).

- [ ] **Step 4: Run, expect PASS** — `uv run pytest -q`.

- [ ] **Step 5: Commit** — `git add sources-hal.csv src/ingest tests README.md && git commit -m "feat: inbox by access level, metadata from the PDF with manual overrides"`

### Task 3: Publication par versions, rejet par document, `status.json`, verrou (pipeline)

**Files:**
- Create: `src/ingest/publish.py`, `tests/test_publish.py`
- Modify: `src/ingest/cli.py`, `src/ingest/quality.py`, `tests/test_quality.py`

**Interfaces:**
- Consumes: tâche 2 (`scan_inbox`, `load_overrides`, `describe`, `SourceInfo`) ; tâche 1 (`parse_cached`, `ConversionFailed`).
- Produces:
  - Arborescence publiée sous `--published` (défaut `data/published`) :
    ```
    published/
      current -> releases/20261219-020000     (lien symbolique, remplacé par os.replace)
      releases/<stamp>/corpus.jsonl, documents.jsonl, pdf/<file>
      status.json
      .lock
    ```
  - `publish.release(root: Path, records: list[CorpusRecord], documents: list[DocumentRecord], pdfs: dict[str, Path], keep: int = 3) -> Path` (renvoie le dossier de la version ; les plus anciennes au-delà de `keep` sont supprimées).
  - `publish.write_status(root: Path, status: dict) -> None` (écriture atomique). Forme figée de `status.json` (lue par le routeur, tâche 6) :
    `{"updated_at": "2026-12-19T02:00:00+01:00", "published": true, "documents": 41, "rejected": [{"file": "x.pdf", "reason": "…"}], "warnings": 3}`
  - `publish.run_lock(root: Path)` : gestionnaire de contexte `fcntl.flock(LOCK_EX | LOCK_NB)` sur `.lock` ; lève `AlreadyRunning` si pris.
  - `quality.QualityReport` gagne `rejected: dict[str, list[str]]` ; les erreurs de document et de morceau y vont (clé = fichier) ; `blocking` ne garde que les problèmes globaux.
  - CLI : `ingest build --inbox DIR [--published DIR] [--cache DIR] [--reports DIR] [--variant ...]` ; `--manifest`/`--raw` restent (exclusif avec `--inbox`) et publient aussi via `release`. `--out` disparaît. Codes de sortie : 0 = publié (même avec des rejets) ; 1 = rien publié (bloquant global ou aucun document retenu) ; 2 = erreur de configuration ou `AlreadyRunning`.

- [ ] **Step 1: Write the failing tests** (`tests/test_publish.py`, avec un `_convert` remplacé par un `DoclingDocument` construit en test, sans Docling réel)

```python
def test_release_switches_current_atomically(tmp_path): ...  # 2 releases → current pointe la 2e, la 1re existe encore
def test_keeps_only_three_releases(tmp_path): ...
def test_one_broken_pdf_is_rejected_and_others_published(inbox, tmp_path):
    assert main(["build", "--inbox", str(inbox), "--published", str(tmp_path / "pub"), ...]) == 0
    status = json.loads((tmp_path / "pub" / "status.json").read_text())
    assert status["published"] and status["documents"] == 2
    assert [r["file"] for r in status["rejected"]] == ["casse.pdf"]
    assert not (tmp_path / "pub" / "current" / "pdf" / "casse.pdf").exists()
def test_nothing_published_when_all_rejected_keeps_previous_release(...): ...  # code 1, current inchangé, status.published False
def test_moved_pdf_changes_level_without_reconverting(...):
    # build 1 avec interne/a.pdf ; déplacer vers public/ ; build 2 : 0 conversion de plus,
    # tous les morceaux de a.pdf en "public", documents.jsonl aussi
def test_removed_pdf_disappears_from_next_release(...): ...  # ni morceau, ni fiche, ni pdf/
def test_second_concurrent_run_exits_without_publishing(tmp_path):
    with run_lock(tmp_path / "pub"):
        assert main(["build", "--inbox", ..., "--published", str(tmp_path / "pub")]) == 2
    assert not (tmp_path / "pub" / "current").exists()
```

Chaque test a ses assertions complètes dans le fichier ; ci-dessus, `...` = assertion décrite en commentaire, à écrire telle quelle.

- [ ] **Step 2: Run, expect FAIL** — `uv run pytest -q tests/test_publish.py`.

- [ ] **Step 3: Implement**
  - `release` : écrit dans `releases/<stamp>.tmp/`, renomme en `releases/<stamp>/`, crée `current.tmp` (lien relatif) puis `os.replace(current.tmp, current)`. Les PDF sont copiés (`shutil.copy2`) depuis la boîte.
  - `_build` : `run_lock` autour de tout ; une boucle par fichier (`parse_cached` → `describe` → `docling_chunks`) ; toute exception d'un document (dont `ConversionFailed`) → `rejected[file]` ; `check()` ajoute les rejets de morceaux ; on retire des sorties les fichiers rejetés ; `status.json` est toujours écrit, même quand rien n'est publié.
  - `tests/test_quality.py` : adapter `test_corrupt_pdf_recorded…` à la nouvelle règle (rejet, publication des autres, code 0).

- [ ] **Step 4: Run, expect PASS** — `uv run pytest -q && uv run pytest -q -m slow`.

- [ ] **Step 5: Commit** — `git commit -m "feat: versioned atomic publication, per-document rejection, status.json, run lock"`

- [ ] **Step 6: Lancer en arrière-plan le premier passage complet** (`TABLE_MODE=fast uv run ingest build --inbox data/inbox`, ~2 h). Noter l'heure de début dans le journal. Il remplit le cache pendant la tâche 4.

### Task 4: Jeu de 15 tableaux, mesure, mode précis (pipeline)

**Files:**
- Create: `eval/tables.jsonl`, `eval/tables_eval.py`, `tests/test_tables_eval.py`
- Modify: `src/ingest/docling_extract.py` (défaut `TABLE_MODE`), `notes/extraction.md`

**Interfaces:**
- Produces:
  - `eval/tables.jsonl`, une ligne par tableau : `{"id": "tab-01", "group": "reglage" | "notation", "file": "…pdf", "page": 40, "cells": [{"row": "…", "col": "…", "value": "…"}]}` ; 5 `reglage`, 10 `notation` ; ≥ 5 avis ; contient `indicateurs-risque-residus-2014.pdf` page 40.
  - `tables_eval.parse_markdown_table(md: str) -> list[list[str]]` ; `tables_eval.cell_ok(grid, row, col, value) -> bool` (ligne = première ligne dont la 1re cellule contient `row`, colonne = en-tête qui contient `col`, comparaison après pliage des accents, de la casse et des espaces) ; `tables_eval.main(argv) -> int` : `--tables eval/tables.jsonl --corpus <corpus.jsonl> [--group notation]` → affiche cellules exactes (%), tableaux faux, tableaux faux non signalés (`warning != "tableau_a_verifier"`), et écrit `--json-out`.
  - Un morceau est un tableau si la première ligne de son contenu commence par `|`.

- [ ] **Step 1: Écrire `eval/tables.jsonl`** en lisant les pages sur le rendu du PDF (outil de lecture PDF page par page), jamais sur le texte extrait. Répartir avant toute mesure ; ne plus changer la répartition ensuite.

- [ ] **Step 2: Failing tests** (`tests/test_tables_eval.py`)

```python
MD = "| Substance | DJA (mg/kg pc/j) |\n|---|---|\n| Boscalid | 0,04 |\n| Fluopyram | 0,012 |"
def test_cell_ok_finds_row_and_column():
    assert cell_ok(parse_markdown_table(MD), "boscalid", "DJA", "0,04")
    assert not cell_ok(parse_markdown_table(MD), "fluopyram", "dja", "0,04")
def test_unflagged_wrong_table_is_counted(tmp_path): ...  # corpus de 1 tableau faux sans warning → "faux non signalés: 1"
```

- [ ] **Step 3: Run FAIL, implement, run PASS** — `uv run pytest -q tests/test_tables_eval.py`.

- [ ] **Step 4: Mesurer** `fast` puis `accurate` sur les avis du jeu :
  `TABLE_MODE=fast uv run ingest build --inbox data/inbox --published data/pub-fast` puis `TABLE_MODE=accurate … --published data/pub-accurate` ; `uv run python eval/tables_eval.py --corpus data/pub-<mode>/current/corpus.jsonl --group notation`. Noter les deux résultats et le temps de conversion dans `notes/extraction.md`.
  Expected: deux tableaux de chiffres. Règle : défaut `accurate` si ses cellules exactes ≥ `fast` ; sinon garder `fast` et noter la décision.

- [ ] **Step 5: Commit** — `git commit -m "feat: table answer key and measure; table mode chosen on evidence"`

- [ ] **Step 6:** si `accurate` est retenu, relancer en arrière-plan le passage complet en `accurate` (plusieurs heures) ; il tourne pendant les tâches 5 à 8.

### Task 5: Signalement des tableaux douteux et champ `warning` (pipeline)

**Files:**
- Modify: `src/ingest/contract.py`, `src/ingest/quality.py`, `src/ingest/docling_extract.py`
- Test: `tests/test_quality.py`, `tests/test_contract.py`

**Interfaces:**
- Produces: `quality.table_suspect(markdown: str) -> bool` ; `Chunk.warning: str | None = None` ; `CorpusRecord.warning: str | None = Field(default=None, max_length=200)` ; valeur unique `TABLE_WARNING = "tableau_a_verifier"` dans `contract.py`.

- [ ] **Step 1: Failing tests**

```python
def test_merged_numbers_in_single_value_column_is_suspect():
    md = "| Année | Ventes (t) |\n|---|---|\n| 2019 | 70,1 |\n| 2020 | 75,4 81,2 |\n| 2021 | 80,0 |"
    assert table_suspect(md)
def test_half_empty_row_is_suspect():
    assert table_suspect("| a | b | c | d |\n|---|---|---|---|\n| x |  |  |  |\n| 1 | 2 | 3 | 4 |")
def test_clean_table_is_not_suspect():
    assert not table_suspect("| a | b |\n|---|---|\n| 1 | 2 |\n| 3 | 4 |")
def test_every_part_of_a_suspect_table_carries_the_warning(): ...  # tableau long découpé en 3 parties → 3 warnings
def test_record_without_warning_omits_nothing():
    assert CorpusRecord(..., warning=None).model_dump()["warning"] is None
```

- [ ] **Step 2: Run FAIL, implement, run PASS** — `table_suspect` évalué sur le tableau entier avant `split_table_markdown`, appliqué à toutes ses parties ; `to_record` recopie `warning`.

- [ ] **Step 3: Régler sur le groupe `reglage` seulement**, puis mesurer sur `notation` : `uv run python eval/tables_eval.py --corpus … --group notation`.
  Expected: `faux non signalés: 0`. Sinon ajuster l'heuristique en regardant uniquement les tableaux `reglage`, et noter chaque réglage dans `notes/extraction.md`.

- [ ] **Step 4: Commit** — `git commit -m "feat: flag doubtful tables (warning field)"`

### Task 6: Routeur — `warning`, ligne d'état, noms de fichiers libres (routeur)

**Files:**
- Modify: `src/domain/retriever.py`, `src/api/schemas.py`, `src/api/main.py`, `src/api/static/search.html`
- Test: `tests/test_search.py`, `tests/test_documents.py`, `tests/test_api.py`

**Interfaces:**
- Consumes: `status.json` (forme de la tâche 3) ; champ `warning` (tâche 5).
- Produces: `Document.warning: str | None = Field(default=None, max_length=200)` ; `RetrievedPassage.warning: str | None = None` ; `SearchHit.warning: str | None = None` ; `GET /v1/status` → `StatusResponse {available: bool, updated_at: str | None, documents: int | None, rejected_count: int, rejected_files: list[str]}` (`rejected_files` vide sauf pour `admin`) ; env `STATUS_PATH` (absent → `available: false`), lu à chaque requête.

- [ ] **Step 1: Failing tests**

```python
def test_old_corpus_without_warning_still_loads(tmp_path): ...  # ligne JSONL sans "warning" → Document.warning is None
def test_hit_carries_table_warning(search_client): ...  # hits[0]["warning"] == "tableau_a_verifier"
def test_status_hides_rejected_names_below_admin(status_client):
    assert status_client.get("/v1/status", headers=INTERNE).json() == {"available": True, "updated_at": "2026-12-19T02:00:00+01:00", "documents": 41, "rejected_count": 1, "rejected_files": []}
    assert status_client.get("/v1/status", headers=ADMIN).json()["rejected_files"] == ["casse.pdf"]
def test_status_without_file_is_unavailable(client): ...
def test_pdf_with_spaced_accented_name_opens(setup):
    r = setup.get("/v1/documents/" + quote("Avis Anses Été 2023 (copie).pdf") + "/pdf", headers=ADMIN)
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
```

- [ ] **Step 2: Run FAIL, implement, run PASS** — `.venv/bin/python -m pytest -q`.
  `search.html` : mention « Tableau à vérifier sur le PDF » à côté du lien de page quand `warning` vaut `tableau_a_verifier` ; ligne d'état sous le titre : « Mise à jour du 19/12 à 02:00 · 41 avis » + « · 1 avis non intégré (voir avec la DSI) » si `rejected_count > 0` ; les noms seulement pour `admin`. DOM uniquement, pas d'`innerHTML`. Le lien PDF encode le nom (`encodeURIComponent`).

- [ ] **Step 3: Commit** — `git commit -m "feat: table warnings and update status in search"`

### Task 7: Comptes, connexion, sessions (routeur)

**Files:**
- Create: `src/core/accounts.py`, `src/core/sessions.py`, `src/api/static/login.html`, `tests/test_auth.py`
- Modify: `src/core/security.py`, `src/api/main.py`, `src/api/static/search.html`, `data/users.json` (comptes de démo : ajouter `display_name`, garder `api_key`), `README.md`

**Interfaces:**
- Produces:
  - `accounts.hash_password(password: str) -> str` → `"scrypt$16384$8$1$<sel hex>$<hash hex>"` (sel 16 octets, `dklen=32`) ; `accounts.verify_password(password: str, stored: str) -> bool` (`hmac.compare_digest`).
  - `accounts.UserRecord` (pydantic, `extra="forbid"`) : `user_id: str, display_name: str, role: Role, password_hash: str | None = None, api_key: str | None = None, disabled: bool = False`.
  - `accounts.UserStore(path: Path)` : `get(user_id) -> UserRecord | None` et `by_api_key(key) -> UserRecord | None` ; relit le fichier quand sa date de modification change (un `stat` par appel).
  - CLI : `python -m src.core.accounts add <user_id> --role <role> --name "<nom>"` | `disable <user_id>` | `reset <user_id>` ; mot de passe par `getpass` (deux saisies, ≥ 12 caractères) ; écriture atomique de `USERS_PATH`.
  - `sessions.SessionStore(ttl_seconds: int = 8 * 3600, now=time.monotonic)` : `create(user_id) -> str` (`secrets.token_urlsafe(32)`), `get(token) -> str | None` (prolonge la session), `delete(token) -> None`.
  - `sessions.LoginThrottle(max_failures: int = 5, lock_seconds: int = 900, now=time.monotonic)` : `locked(user_id) -> bool`, `failed(user_id)`, `succeeded(user_id)`.
  - `create_app(..., users_path: Path | None = None, now=time.monotonic)` : `UserStore`, `SessionStore`, `LoginThrottle` dans `app.state`. `USERS_PATH` lu dans l'environnement (défaut `data/users.json`). `get_identity(request, x_api_key)` : cookie `session` d'abord, puis `X-API-Key` ; compte absent ou `disabled` → 401. `Identity` gagne `display_name: str = ""` (les tests existants qui construisent `Identity(user_id=..., role=...)` restent valides).
  - Routes : `GET /connexion` (login.html), `POST /connexion` (corps `application/x-www-form-urlencoded` lu par `parse_qs`, champs `user_id`, `password`) → 303 vers `/recherche` + cookie `session=<token>; HttpOnly; SameSite=Strict; Path=/` + `Secure` si `request.url.scheme == "https"` ; échec, compte inconnu, désactivé ou bloqué → 303 vers `/connexion?erreur=1`, message unique « Identifiant ou mot de passe incorrect. » ; `POST /deconnexion` → 303 `/connexion`, cookie effacé ; `GET /v1/me` → `{user_id, display_name, role}` ; `GET /recherche` sans session → 303 `/connexion`.

- [ ] **Step 1: Failing tests** (`tests/test_auth.py`, horloge factice injectée par `now`)

```python
def test_password_hash_is_salted_and_verifies():
    a, b = hash_password("correct horse 42"), hash_password("correct horse 42")
    assert a != b and verify_password("correct horse 42", a) and not verify_password("autre", a)
def test_login_sets_strict_httponly_cookie(auth_client):
    r = _login(auth_client, "cmorel", "correct horse 42")
    assert r.status_code == 303 and r.headers["location"] == "/recherche"
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
def test_unknown_user_and_wrong_password_look_the_same(auth_client):
    assert _login(auth_client, "personne", "x").headers["location"] == _login(auth_client, "cmorel", "x").headers["location"] == "/connexion?erreur=1"
def test_five_failures_lock_even_the_right_password(auth_client): ...
def test_session_expires_after_eight_idle_hours(auth_client, clock): ...
def test_logout_invalidates_session(auth_client): ...
def test_search_page_redirects_to_login_without_session(auth_client): ...
def test_api_key_still_works_for_tests_and_eval(auth_client): ...
def test_disabled_account_loses_open_session(auth_client, users_file):
    _login(auth_client, "cmorel", "correct horse 42")
    _set_disabled(users_file, "cmorel")
    assert auth_client.get("/v1/me").status_code == 401
def test_cli_add_stores_no_plaintext(tmp_path, monkeypatch): ...  # getpass simulé ; le fichier ne contient pas le mot de passe
def test_password_never_logged(auth_client, caplog): ...
```

- [ ] **Step 2: Run FAIL, implement, run PASS** — `.venv/bin/python -m pytest -q`.
  `search.html` : supprimer les boutons de profil et `KEYS` ; requêtes sans en-tête de clé (cookie envoyé par le navigateur) ; en-tête « Connecté : Claire Morel (Chargé de veille) · Déconnexion » à partir de `/v1/me` ; une réponse 401 renvoie vers `/connexion`. `index.html` (démo Atlas) garde ses clés de démo.
  Supprimer le commentaire `shortcut: plaintext demo keys` : les clés restent, mais la production n'en a pas (dit dans le README).

- [ ] **Step 3: Commit** — `git commit -m "feat: individual accounts, login page, in-memory sessions"`

### Task 8: Journal d'accès (routeur)

**Files:**
- Create: `src/core/access_log.py`, `tests/test_access_log.py`
- Modify: `src/api/main.py`

**Interfaces:**
- Consumes: tâche 7 (`Identity.user_id`, `UserStore`).
- Produces: `AccessLog(path: Path | None)` avec `record(event: str, user_id: str, role: str | None, file: str | None = None, status: int | None = None) -> None` ; une ligne JSON `{"time", "user_id", "role", "event", "file", "status"}` (heure UTC ISO) ; ajout protégé par `threading.Lock` ; `path=None` → rien. Env `ACCESS_LOG_PATH`. Événements : `login_ok`, `login_failed`, `logout`, `fiche`, `pdf`. Pour `login_failed`, `user_id` = l'identifiant s'il existe dans `UserStore`, sinon `"inconnu"` (quelqu'un peut taper son mot de passe dans le champ identifiant).

- [ ] **Step 1: Failing tests**

```python
def test_fiche_and_pdf_access_is_logged(logged_client, log_path): ...  # 2 lignes, event fiche/pdf, status 200
def test_refused_document_is_logged_as_404(logged_client, log_path): ...
def test_search_is_never_logged(logged_client, log_path):
    logged_client.post("/v1/search", json={"query": "glyphosate secret"})
    assert "glyphosate" not in log_path.read_text() and "search" not in log_path.read_text()
def test_failed_login_with_unknown_id_logs_inconnu(logged_client, log_path):
    _login(logged_client, "MonMotDePasse!", "x")
    assert "MonMotDePasse" not in log_path.read_text() and '"inconnu"' in log_path.read_text()
```

- [ ] **Step 2: Run FAIL, implement, run PASS** — `.venv/bin/python -m pytest -q && .venv/bin/python evals/run_evals.py`.

- [ ] **Step 3: Commit** — `git commit -m "feat: access journal (who opened which document)"`

### Task 9: Livraison Docker hors ligne (les deux dépôts)

**Files:**
- Create (pipeline): `Dockerfile`, `.dockerignore`, `deploy/check-offline.sh`
- Create (routeur): `deploy/docker-compose.prod.yml`, `deploy/veille-ingest.service`, `deploy/veille-ingest.timer`, `deploy/users.example.json`
- Test (routeur): `tests/test_api.py`

**Interfaces:**
- Image pipeline `doc-ingestion-pipeline:1.0.0` (`linux/amd64`) : PyTorch CPU (`--index-url https://download.pytorch.org/whl/cpu`) ; `RUN docling-tools models download layout tableformer -o /models` ; `ENV HF_HUB_OFFLINE=1 DOCLING_ARTIFACTS_PATH=/models TABLE_MODE=<retenu tâche 4>` ; `ENTRYPOINT ["ingest", "build", "--inbox", "/inbox", "--cache", "/cache", "--published", "/published", "--reports", "/published/reports"]` ; utilisateur non root.
- `docker-compose.prod.yml` :
  - `api` : image `secure-rag-router:1.0.0` ; env `CORPUS_PATH=/published/current/corpus.jsonl`, `DOCUMENTS_PATH=/published/current/documents.jsonl`, `PDF_DIR=/published/current/pdf`, `STATUS_PATH=/published/status.json`, `USERS_PATH=/config/users.json`, `ACCESS_LOG_PATH=/logs/access.jsonl`, `LLM_MAX_CLASSIFICATION=public`, aucune clé LLM ; volumes `published:/published:ro`, `/etc/veille/users.json:/config/users.json:ro`, `/var/log/veille:/logs`, `/etc/veille/certs:/certs:ro` ; commande uvicorn `--ssl-keyfile /certs/key.pem --ssl-certfile /certs/cert.pem --port 8443` ; ports `"443:8443"`.
  - `ingest` : `profiles: ["ingest"]`, `network_mode: none`, volumes `/srv/veille:/inbox:ro`, `cache:/cache`, `published:/published`.
- En développement, sans certificat : uvicorn reste sur `--host 127.0.0.1` (la configuration de démo actuelle).
- `veille-ingest.service` : `ExecStart=docker compose -f /opt/veille/docker-compose.prod.yml run --rm ingest` puis `ExecStartPost=docker compose -f … restart api` ; `veille-ingest.timer` : `OnCalendar=*-*-* 02:00`, `Persistent=true`.

- [ ] **Step 1: Failing test (routeur)** — preuve qu'aucun appel sortant n'est possible sans clé LLM :

```python
def test_no_outbound_connection_without_llm_key(client, monkeypatch):
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: pytest.fail("connexion sortante"))
    client.post("/v1/query", json={"question": "glyphosate ?"}, headers=INTERNE)
    client.post("/v1/search", json={"query": "glyphosate"}, headers=INTERNE)
```

Expected: PASS sans changement de code si `UnconfiguredGateway` est bien utilisé ; sinon c'est une découverte à traiter avant la suite.

- [ ] **Step 2: Construire les images** — `docker buildx build --platform linux/amd64 -t doc-ingestion-pipeline:1.0.0 --load .` (pipeline) et `docker buildx build --platform linux/amd64 -t secure-rag-router:1.0.0 --load .` (routeur). Expected: deux images.

- [ ] **Step 3: Preuve hors ligne** — `deploy/check-offline.sh` : boîte temporaire avec 2 PDF du pilote (`public/` et `interne/`) ; `docker run --rm --network none -v <boîte>:/inbox:ro -v <tmp>:/published doc-ingestion-pipeline:1.0.0` ; vérifie `current/corpus.jsonl` non vide et `status.json` `published: true`.
  Expected: `OK : corpus produit sans réseau`.

- [ ] **Step 4: Essai de bout en bout** — `docker compose -f deploy/docker-compose.prod.yml` avec un certificat auto-signé de test et un `users.json` créé par la CLI : connexion, recherche, ouverture d'un PDF, une ligne dans `access.jsonl`. Noter le résultat dans le journal.

- [ ] **Step 5: Commit** (dans chaque dépôt) — `git commit -m "build: offline Docker delivery"`

### Task 10: Questions supplémentaires et mesures finales (pipeline + routeur)

**Files:**
- Modify: `eval/questions.jsonl` (pipeline), `RESULTS.md` (pipeline), `notes/extraction.md`

- [ ] **Step 1:** ajouter ~6 questions sur les nouveaux avis (texte, tableau, mot-clé), pages vérifiées sur le PDF.
- [ ] **Step 2:** faire écrire 3 questions pièges par un agent neuf qui ne lit ni le code ni ce plan : il reçoit seulement la liste des avis, la règle « tous les termes sur une même page, texte seul », et doit chercher des cas où un outil naïf se tromperait ; pages attendues vérifiées par lui sur le PDF.
- [ ] **Step 3: Mesurer** — `retrieval_eval.py` sur `data/published/current/corpus.jsonl` ; `tables_eval.py --group notation` ; temps de la mise à jour nocturne depuis le cache (`time ingest build --inbox data/inbox`).
  Expected (cibles de la conception §5.6) : exhaustivité et précision mot-clé 100 % ; 0 fuite ; 0 tableau faux non signalé. Une cible manquée est corrigée avant la tâche 11, ou expliquée dans `RESULTS.md`.
- [ ] **Step 4: Commit** — `git commit -m "docs: phase 2 measurements"`

### Task 11: Passation (routeur)

**Files:**
- Create: `docs/passation/exploitation.md`, `docs/passation/guide-veille.md`

- [ ] **Step 1:** `exploitation.md` (Marc) : charger les images (`docker load`), installer compose, systemd et le certificat, créer, désactiver et réinitialiser un compte, lire `status.json` et `access.jsonl`, archiver le journal, revenir à la version précédente (`ln -sfn releases/<stamp> current` puis `restart api`), mettre à jour Docling (reconstruire l'image, le cache se reconvertit), relancer une mise à jour à la main. Chaque commande essayée pendant la tâche 9.
- [ ] **Step 2:** `guide-veille.md` (une page) : déposer un avis et dans quel sous-dossier, chercher, lire un résultat, « Tableau à vérifier sur le PDF », « avis non intégré ».
- [ ] **Step 3: Commit** — `git commit -m "docs: handover for IT and the monitoring team"`
