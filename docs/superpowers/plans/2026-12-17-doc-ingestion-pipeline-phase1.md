# Recherche documentaire — plan d'implémentation, phase 1 (pilote), version 2

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal :** Donner à la cellule de veille de Claire une recherche par mot-clé exacte et exhaustive sur 8 avis ANSES, dans le navigateur. Chaque résultat montre la page et l'extrait, ouvre le PDF et affiche la fiche de l'avis. Aucun document n'est montré ni envoyé à qui n'y a pas droit.

**Architecture :** Le pipeline (nouveau dépôt `doc-ingestion-pipeline`) produit `corpus.jsonl` (un morceau par ligne, contrat inchangé) et `documents.jsonl` (un avis par ligne). Le routeur (`rag_fast`) réutilise son index BM25 en mémoire pour une recherche « tous les termes » qui renvoie toutes les pages. Il sert les fiches et les PDF avec contrôle des droits, et ajoute une page `/recherche`. Le LLM reste secondaire, avec un plafond de classification.

**Tech Stack :** Python 3.12, FastAPI, pydantic 2, pytest. Docling et pypdf dans le pipeline uniquement. fpdf2 pour les fixtures de test.

**Spec :** `docs/superpowers/specs/2026-12-17-doc-ingestion-pipeline-design.md` (version 2). Cadrage client : `docs/cadrage.md`.

## Global Constraints

- Contrat `corpus.jsonl` (inchangé, `Document` dans `src/domain/retriever.py`, `extra="forbid"`) : `doc_id` ≤ 64, `title` ≤ 200, `classification` ∈ {`public`, `interne`, `admin`}, `content` ≤ 10 000, `source` ≤ 200, `updated_at` ≤ 20 caractères. `doc_id` = `<slug>-p<page>-c<n>` ; `source` = `<fichier>.pdf#page=<N>`.
- Contrat `documents.jsonl` (`DocumentInfo`, `extra="forbid"`) : `file` (≤ 200, sans `/` ni `\`), `title` (≤ 200), `saisine` (≤ 40), `published_at` (≤ 20), `classification`, `conclusions` (≤ 20 000, peut être vide).
- **Aucun document non autorisé n'est visible**, ni dans la recherche, ni dans la fiche, ni dans le PDF. Un document refusé et un document inconnu renvoient tous deux **404**.
- **Le texte d'une requête n'apparaît jamais** dans une URL ni dans les journaux.
- **Aucun passage au-dessus de `LLM_MAX_CLASSIFICATION`** n'est envoyé au LLM.
- Valeurs par défaut du routeur inchangées : sans variable d'environnement, la démo Atlas Labs, la CI et `evals/run_evals.py` restent vertes. Aucune nouvelle dépendance dans `requirements.txt`.
- La page `/recherche` est en français et sans jargon (le mot « pertinence » n'y apparaît pas).
- Un morceau de texte ne franchit jamais une limite de page. La sortie Docling est mise en cache. Les PDF et les données générées ne sont jamais commités.
- 20 questions d'évaluation (au moins 5 `motcle`, 5 `tableau` et 3 `rbac`), écrites par le développeur **avant** la tâche 13.

## Review Focus

1. **Nom de fichier piégé** (`..%2F..%2Fdata%2Fusers.json`, nom absent de `documents.jsonl`) sur la fiche ou le PDF → 404, aucun fichier lu hors de `PDF_DIR`. → tâche 7.
2. **Le texte de la requête dans les journaux** (télémétrie, journaux d'accès) → absent. → tâche 6.
3. **Un terme collé à une ponctuation ou partie d'un mot composé** (`glyphosate.`, `fongique` dans `anti-fongique`) → trouvé. → tâche 5.
4. **Un PDF illisible** dans le pipeline → noté en erreur, les autres sont traités, sortie non nulle sans plantage. → tâche 14.
5. **Relancer l'ingestion sans changement** → aucun re-parsing, des fichiers identiques octet pour octet. → tâche 13.

---

### Task 0 : Prérequis — fait

Page de démo commitée (`afd8334`). Réunion de lancement faite, cadrage validé (`docs/cadrage.md`, version 1.0).

### Task 1 : Choix du corpus et `source` dans la réponse — fait (`28de722`)
### Task 2 : Prompt `v2` et `PROMPT_VERSION` — fait (`7391d9d`)
### Task 3 : Masquage resserré — fait (`90f6b59`)
### Task 4 : Script de mesure de la recherche — fait (`08be586`)

---

## Partie A — routeur (`/Users/hin.benjamin/rag_fast`)

Commande de test pour toute la partie : `.venv/bin/python -m pytest -q` (attendu : tout passe) et `.venv/bin/python evals/run_evals.py` (code de sortie 0).

### Task 5 : Découpage en mots qui garde les termes composés

**Files :** Modify : `src/domain/retriever.py` · Test : `tests/test_search.py` (nouveau)

**Interfaces :**
- Produces : `_tokenize(text: str, *, with_parts: bool = False) -> list[str]`. Un mot est une suite alphanumérique, éventuellement reliée par `-`, `,` ou `.` à une autre suite alphanumérique : `[a-z0-9]+(?:[-,.][a-z0-9]+)*`, après retrait des accents. Avec `with_parts=True`, chaque mot composé est suivi de ses parties (2 caractères au moins). Les mots vides et la règle des pluriels s'appliquent aux mots et aux parties. `Retriever.__init__` indexe avec `with_parts=True`, et les requêtes sont découpées avec `with_parts=False`.

- [ ] **Étape 1 : Écrire les tests qui échouent**

```python
def test_tokenize_keeps_compound_terms() -> None:
    assert _tokenize("Le 2,4-D (CAS 94-75-7) : LMR 0,05 mg/kg.") == [
        "2,4-d", "cas", "94-75-7", "lmr", "0,05", "mg", "kg"]

def test_tokenize_with_parts_adds_parts() -> None:
    assert _tokenize("anti-fongique", with_parts=True) == ["anti-fongique", "anti", "fongique"]

def test_search_finds_part_of_compound_and_word_before_dot() -> None:
    r = Retriever([_doc("d1", "public", "Traitement anti-fongique du glyphosate.")])
    assert [p.doc_id for p in r.search("fongique", Role.PUBLIC)] == ["d1"]
    assert [p.doc_id for p in r.search("glyphosate", Role.PUBLIC)] == ["d1"]
```

(`_doc(doc_id, classification, content, source="a.pdf#page=1")` est une fonction utilitaire du fichier de test qui construit un `Document`.)

- [ ] **Étape 2 : Lancer les tests** : `.venv/bin/python -m pytest tests/test_search.py -q`. Attendu : échec.
- [ ] **Étape 3 : Implémenter** dans `retriever.py`.
- [ ] **Étape 4 : Lancer toute la suite et `run_evals.py`.** Attendu : tout passe.
- [ ] **Étape 5 : Commit** : `feat: keep compound terms (2,4-D, CAS numbers, decimals) in tokenizer`.

### Task 6 : Recherche exacte `POST /v1/search`

**Files :** Create : `src/domain/extract.py` · Modify : `src/domain/retriever.py`, `src/api/schemas.py`, `src/api/main.py`, `src/core/telemetry.py`, `evals/retrieval_eval.py` · Test : `tests/test_search.py`, `tests/test_retrieval_eval.py`

**Interfaces :**
- Consumes : `_tokenize` (tâche 5).
- Produces :
  - `split_source(source: str) -> tuple[str, int]` (`"a.pdf#page=12"` → `("a.pdf", 12)` ; sans `#page=` → `(source, 0)`).
  - `Retriever.match_all(query: str, role: Role) -> list[RetrievedPassage]` : tous les passages autorisés qui contiennent **tous** les mots de la requête, triés par `(fichier, page, doc_id)`, avec `score=1.0`.
  - `make_extract(content: str, terms: list[str], width: int = 400) -> tuple[str, list[tuple[int, int]]]` dans `extract.py` : un extrait **recopié tel quel** du contenu, centré sur la première occurrence, avec les positions `(début, fin)` de chaque occurrence de chaque terme dans l'extrait, sans tenir compte de la casse ni des accents.
  - Schémas :
    - `SearchRequest` : `query` (2 à 200 caractères, espaces retirés), `offset` (≥ 0, 0 par défaut), `limit` (1 à 50, 50 par défaut) ;
    - `SearchHit` : `doc_id`, `title`, `classification`, `file`, `page`, `saisine: str | None`, `published_at: str | None`, `extract`, `highlights: list[tuple[int, int]]` ;
    - `SearchResponse` : `request_id`, `role`, `total`, `offset`, `hits`.
  - `POST /v1/search` (en-tête `X-API-Key`) : 401 sans clé ; 422 si la requête ne contient aucun mot cherchable.
  - `log_search_completed(*, request_id, role, total, latency_ms)` : sans le texte de la requête.
  - `retrieval_eval.py` : `Kind` gagne `"motcle"`. Pour ces questions, on calcule `exhaustivite` et `precision` (spec § 6.4) avec `match_all`, et le tableau Markdown gagne une colonne « Exhaustivité mots-clés ».

- [ ] **Étape 1 : Écrire les tests qui échouent** (corpus écrit dans `tmp_path`, `CORPUS_PATH` défini par `monkeypatch`, client `TestClient(create_app())`) :
  - `test_search_requires_all_terms` : « glyphosate LMR » renvoie la page qui contient les deux termes, et pas celle qui ne contient que « glyphosate ».
  - `test_search_returns_every_page_not_top_k` : 12 pages contiennent le terme, donc `total == 12`.
  - `test_search_paginates` : `offset=10, limit=5` donne 2 résultats, avec `total == 12`.
  - `test_search_orders_by_file_then_page` : la page 9 vient avant la page 10 (tri numérique).
  - `test_search_never_returns_forbidden_pages` : le rôle `public` ne voit jamais une page `interne`.
  - `test_search_query_text_not_logged` (Review Focus 2) : aucune ligne de télémétrie capturée ne contient la requête.
  - `test_search_without_terms_is_422` (« le de la ») et `test_search_requires_api_key` (401).
  - `test_extract_is_verbatim_and_highlights_accent_insensitive` : `make_extract("Résidus de glyphosate dans le blé", ["residus"])` renvoie `("Résidus de glyphosate dans le blé", [(0, 7)])`.
  - Dans `tests/test_retrieval_eval.py`, `test_motcle_exhaustivity_and_precision` : 2 pages attendues, dont 1 trouvée, parmi 2 renvoyées, donc `exhaustivite == 0.5` et `precision == 0.5`.
- [ ] **Étape 2 : Lancer les tests.** Attendu : échec.
- [ ] **Étape 3 : Implémenter.**
- [ ] **Étape 4 : Lancer toute la suite et `run_evals.py`.** Attendu : tout passe.
- [ ] **Étape 5 : Commit** : `feat: exhaustive all-terms search endpoint with verbatim extracts`.

### Task 7 : Fiche d'un avis et PDF, avec contrôle des droits

**Files :** Create : `src/domain/documents.py` · Modify : `src/api/main.py`, `src/api/schemas.py`, `README.md`, `.env.example` · Test : `tests/test_documents.py`

**Interfaces :**
- Produces :
  - `DocumentInfo` (pydantic, contrat ci-dessus ; un `file` qui contient `/` ou `\` est refusé).
  - `DocumentIndex.from_jsonl(path) -> DocumentIndex` (un `file` en double → `ValueError`) ; `DocumentIndex.get(file: str, role: Role) -> DocumentInfo | None`, qui renvoie `None` si le document est inconnu **ou** non autorisé.
  - `resolve_documents_path() -> Path | None` (`DOCUMENTS_PATH`) et `resolve_pdf_dir() -> Path | None` (`PDF_DIR`).
  - `GET /v1/documents/{file}` renvoie `DocumentInfo`. `GET /v1/documents/{file}/pdf` renvoie le PDF (`application/pdf`), uniquement si `get()` renvoie un document et si le chemin résolu reste dans `PDF_DIR` et existe. Dans tous les autres cas, y compris si rien n'est configuré, la réponse est **404**.
  - `/v1/search` remplit `saisine` et `published_at` quand l'index des documents est configuré.

- [ ] **Étape 1 : Écrire les tests qui échouent** :
  - `test_interne_user_gets_interne_fiche_with_conclusions` (200).
  - `test_public_user_gets_404_on_interne_fiche_and_pdf`.
  - `test_unknown_or_traversal_file_is_404` (Review Focus 1) : `nope.pdf` et `..%2F..%2Fdata%2Fusers.json`.
  - `test_admin_gets_pdf_bytes` : le contenu commence par `%PDF`.
  - `test_documents_not_configured_is_404`.
  - `test_search_hit_has_saisine_and_date`.
  - `test_document_info_rejects_path_in_file`.
- [ ] **Étape 2 : Lancer les tests.** Attendu : échec.
- [ ] **Étape 3 : Implémenter.** Documenter `DOCUMENTS_PATH` et `PDF_DIR` dans le README et `.env.example`.
- [ ] **Étape 4 : Lancer toute la suite.** Attendu : tout passe.
- [ ] **Étape 5 : Commit** : `feat: document fiche and PDF endpoints with RBAC`.

### Task 8 : Plafond de classification pour le LLM

**Files :** Modify : `src/api/main.py`, `README.md`, `.env.example` · Test : `tests/test_api.py`

**Interfaces :** `resolve_llm_max_classification() -> Role` (`LLM_MAX_CLASSIFICATION`, `admin` par défaut ; une valeur invalide lève `ValueError` au démarrage). Dans `/v1/query`, les résultats au-dessus du plafond sont retirés **avant** la construction du prompt et des sources.

- [ ] **Étape 1 : Écrire les tests qui échouent** :
  - `test_llm_cap_public_keeps_admin_docs_out_of_prompt` : avec `LLM_MAX_CLASSIFICATION=public`, un utilisateur admin qui pose une question sur un document admin → aucun identifiant `adm-` dans le prompt envoyé, et toutes les sources sont `public`.
  - `test_invalid_llm_cap_fails_at_startup`.
- [ ] **Étape 2 : Lancer les tests.** Attendu : échec.
- [ ] **Étape 3 : Implémenter.** Dans `.env.example`, ajouter le commentaire « pilote client : `LLM_MAX_CLASSIFICATION=public` ».
- [ ] **Étape 4 : Lancer toute la suite et `run_evals.py`.** Attendu : tout passe, et `test_admin_user_gets_admin_source` passe toujours.
- [ ] **Étape 5 : Commit** : `feat: cap document classification sent to the LLM`.

### Task 9 : Page `/recherche`

**Files :** Create : `src/api/static/search.html` · Modify : `src/api/main.py` · Test : `tests/test_api.py`

**Interfaces :** `GET /recherche` sert `search.html`. La page appelle `POST /v1/search`, `GET /v1/documents/{file}` et `GET /v1/documents/{file}/pdf` (avec `fetch` et l'en-tête de clé, puis ouverture du PDF à `URL.createObjectURL(blob) + "#page=" + page`). Les résultats sont groupés par avis. L'extrait est affiché avec les termes surlignés à partir de `highlights`, en insérant le texte uniquement par `textContent`, jamais par `innerHTML`. On choisit le rôle comme sur la page de démo. Si rien n'est trouvé : « Aucun résultat pour « … » dans les avis auxquels vous avez accès. »

- [ ] **Étape 1 : Écrire le test qui échoue** : `test_search_page_is_served` : 200, `text/html`, contient `id="q"`, `/v1/search`, `/v1/documents/`, `name="role"` et `Aucun résultat`, et ne contient ni « pertinence » ni `innerHTML`.
- [ ] **Étape 2 : Lancer le test.** Attendu : échec (404).
- [ ] **Étape 3 : Implémenter** la page : sobre, en français, la source bien visible à côté de l'extrait.
- [ ] **Étape 4 : Vérifier dans le navigateur** (aperçu) avec un petit corpus de test, un `documents.jsonl` et un PDF : la recherche à deux termes, le surlignage, le PDF ouvert à la bonne page (sinon, afficher « page N » à côté du lien et le noter), la fiche, et les trois rôles.
- [ ] **Étape 5 : Lancer toute la suite.** Attendu : tout passe.
- [ ] **Étape 6 : Commit** : `feat: sober search page for the pilot`.

---

## Partie B — pipeline (`/Users/hin.benjamin/doc-ingestion-pipeline`, nouveau dépôt)

Avant la tâche 10 : demander l'accès au dossier. Commandes de test : `uv run pytest -q`, puis `uv run pytest -q -m slow` (Docling).

```
doc-ingestion-pipeline/
  pyproject.toml   .gitignore (data/, reports/, .venv/)   README.md   manifest.csv
  src/ingest/{contract,manifest,fetch,baseline,docling_chunks,quality,cli,__main__}.py
  eval/questions.jsonl   eval/baseline_outil_existant.csv
  tests/conftest.py   # PDF de 2 pages avec un tableau et une section « Conclusions », généré par fpdf2
```

### Task 10 : Squelette, contrats et manifeste

**Files :** Create : `pyproject.toml`, `.gitignore`, `README.md`, `src/ingest/{__init__,__main__,cli,contract,manifest}.py`, `tests/test_contract.py`, `tests/test_manifest.py`

**Interfaces :**
- `slugify(filename) -> str` ; `Chunk` (dataclass gelée : `file`, `page`, `n`, `kind: Literal["text", "table"]`, `doc_title`, `section`, `content`, `classification`, `updated_at`, `last_page: int | None = None`, avec les propriétés `doc_id` et `source`, et `to_record() -> CorpusRecord`) ; `CorpusRecord` et `DocumentRecord` (copies exactes des deux contrats) ; `write_jsonl(records, path)`.
- `ManifestEntry` : `file`, `url`, `title`, `saisine`, `published_at`, `classification`. `load_manifest(path) -> list[ManifestEntry]`.

- [ ] **Étape 1 : Initialiser** : `git init`, `uv init --package --name ingest`, `uv add docling pypdf pydantic`, `uv add --dev pytest fpdf2`. Noter dans le README les versions et le téléchargement des modèles Docling au premier lancement.
- [ ] **Étape 2 : Écrire les tests qui échouent** :
  - `slugify("Avis ANSES 2023-SA-0045 Résidus.pdf") == "avis-anses-2023-sa-0045-residus"` ;
  - avec un nom de 120 caractères, `doc_id` fait 64 caractères au plus et se termine par `-p12-c3` (slug tronqué, plus un suffixe sha1 de 6 caractères) ;
  - `source == "avis.pdf#page=12"` ; un titre trop long est tronqué à 200 ; un `content` de plus de 10 000 caractères est refusé ; `DocumentRecord` refuse un `file` qui contient `/` ;
  - le manifeste refuse une URL non `https`, `../x.pdf`, `a/b.pdf`, une classification inconnue et un fichier en double (`ValueError` avec le numéro de ligne).
- [ ] **Étape 3 : Lancer les tests.** Attendu : échec.
- [ ] **Étape 4 : Implémenter**, avec `cli.py` et les sous-commandes `fetch` et `build` vides.
- [ ] **Étape 5 : Lancer les tests.** Attendu : tout passe.
- [ ] **Étape 6 : Commit** : `feat: project skeleton, contracts and manifest`.

### Task 11 : Téléchargement

**Interfaces :** `sha256_file(path) -> str` ; `fetch_all(entries, raw_dir, opener=urllib.request.urlopen) -> dict[str, str]`. Un fichier déjà présent n'est pas re-téléchargé (ce qui permet aussi un dépôt manuel). Écriture dans un fichier temporaire puis renommage. Une réponse qui ne commence pas par `%PDF-` lève `ValueError` et ne laisse aucun fichier. CLI : `python -m ingest fetch --manifest manifest.csv --raw data/raw`.

- [ ] **Étape 1 : Écrire les tests qui échouent** (avec un `opener` factice) : `test_downloads_and_hashes`, `test_existing_file_not_redownloaded`, `test_non_pdf_response_rejected_and_no_file_left`.
- [ ] **Étape 2 : Lancer les tests.** Attendu : échec.
- [ ] **Étape 3 : Implémenter.**
- [ ] **Étape 4 : Lancer les tests.** Attendu : tout passe.
- [ ] **Étape 5 : Remplir `manifest.csv`** avec les 8 avis : 2 `interne`, 1 `admin`, et le numéro de saisine lu sur la première page. Lancer `fetch`. Attendu : 8 PDF dans `data/raw/`.
- [ ] **Étape 6 : Commit** : `feat: fetch PDFs from manifest`.

### Task 12 : Questions d'évaluation (humain, avant la tâche 13)

- [ ] **Étape 1 :** Le développeur écrit `eval/questions.jsonl` (format de la tâche 4, plus le `kind` `motcle`) : les questions de Claire, complétées en lisant les PDF. 20 au total, dont au moins 5 `motcle` (avec **toutes** les pages qui contiennent le terme, vérifiées avec Ctrl+F dans chaque PDF), 5 `tableau` et 3 `rbac`. Claude relit mais ne rédige pas.
- [ ] **Étape 2 :** Claire valide la liste (jeu de rôle).
- [ ] **Étape 3 : Commit** : `data: evaluation questions validated by client`.

### Task 13 : Extraction « avant » et « après », et fiches

**Interfaces :**
- `baseline_chunks(pdf, entry, size=1500) -> list[Chunk]` (pypdf, page par page).
- `parse_cached(pdf, cache_dir) -> DoclingDocument` (cache `<sha256>.json`).
- `docling_chunks(doc, entry, max_tokens) -> list[Chunk]`, avec les fonctions pures `split_by_page(items) -> list[tuple[int, str]]` et `split_table_markdown(md, max_chars) -> list[str]` (l'en-tête est répété ; une ligne trop longue est tronquée et signalée).
- `extract_conclusions(doc) -> str` : le texte tel quel de la section dont le titre contient « conclusion » (sans tenir compte de la casse), jusqu'au titre suivant de même niveau ; `""` si la section n'existe pas.
- CLI : `python -m ingest build --variant baseline|docling --manifest … --raw data/raw --out data/<variant>/`. La commande écrit `corpus.jsonl` et `documents.jsonl` (les conclusions sont vides pour `baseline`).

Algorithme de `docling_chunks` : `HybridChunker` ; un morceau qui contient un tableau → `kind="table"`, avec `export_to_markdown` puis `split_table_markdown(…, 4000)`, `page` = première page et `last_page` = dernière page ; un morceau de texte qui couvre plusieurs pages est re-découpé avec `split_by_page` ; `section` = dernier titre ; `n` est numéroté à partir de 1 par (fichier, page). Vérifier d'abord l'API de la version de Docling installée.

- [ ] **Étape 1 : Écrire les tests qui échouent** :
  - `test_split_by_page_never_mixes_pages` ;
  - `test_split_table_repeats_header` ;
  - `test_split_table_never_exceeds_limit_even_with_huge_row` ;
  - `test_baseline_chunks_keep_page_and_size` ;
  - `@slow test_docling_fixture_yields_table_chunk_and_conclusions` ;
  - `@slow test_rebuild_is_identical_and_uses_cache` (Review Focus 5).
- [ ] **Étape 2 : Lancer les tests.** Attendu : échec.
- [ ] **Étape 3 : Implémenter.**
- [ ] **Étape 4 : Lancer les deux commandes de test.** Attendu : tout passe.
- [ ] **Étape 5 : Construire les deux variantes** sur les 8 PDF. Comparer 3 tableaux et 2 sections « Conclusions » avec le PDF, et noter les écarts dans `notes/extraction.md`.
- [ ] **Étape 6 : Commit** : `feat: baseline and docling extraction, page-safe chunks, conclusions`.

### Task 14 : Contrôle qualité

**Interfaces :** `DocStats`, `QualityReport`, `check(chunks, docs) -> QualityReport` (avec `blocking` et `warnings`). `build` écrit `reports/ingest-<horodatage>-<variant>.json` et renvoie le code 1 si `blocking` n'est pas vide. Une exception sur un document est enregistrée dans `DocStats.error`, et le traitement continue. Les vérifications sont celles de la spec § 6.5.

- [ ] **Étape 1 : Écrire les tests qui échouent** : `test_empty_chunk_is_blocking`, `test_ragged_table_is_blocking`, `test_multi_page_table_is_warning`, `test_missing_conclusions_is_warning`, et `test_corrupt_pdf_recorded_others_processed` (Review Focus 4).
- [ ] **Étape 2 : Lancer les tests.** Attendu : échec.
- [ ] **Étape 3 : Implémenter.**
- [ ] **Étape 4 : Lancer les tests.** Attendu : tout passe.
- [ ] **Étape 5 : Relancer `build` sur les vrais PDF.** Attendu : aucune erreur bloquante, sinon corriger ou documenter l'écart.
- [ ] **Étape 6 : Commit** : `feat: ingestion quality gate`.

---

## Partie C — mesurer et présenter

### Task 15 : Brancher, mesurer, démo

- [ ] **Étape 1 : Contrôle du masquage** depuis `rag_fast` :

```bash
.venv/bin/python -c "import json,sys; from src.core.security import redact_pii; [print(r['doc_id'], m.text[:120]) for r in map(json.loads, open(sys.argv[1])) for m in [redact_pii(r['content'])] if m.count]" ../doc-ingestion-pipeline/data/docling/corpus.jsonl
```

Attendu : aucune ligne, ou seulement de vraies données personnelles. Chaque faux positif devient un cas de test de la tâche 3, puis il est corrigé.
- [ ] **Étape 2 : Mesurer.** Lancer `evals/retrieval_eval.py --questions … --corpus avant=…/baseline/corpus.jsonl --corpus apres=…/docling/corpus.jsonl --json-out …`. Attendu : une exhaustivité de 100 % sur les questions `motcle` pour la version « après », et 0 fuite RBAC.
- [ ] **Étape 3 : Comparaison manuelle.** Les 20 questions dans NotebookLM (avis publics uniquement), puis dans `/recherche` avec `CORPUS_PATH`, `DOCUMENTS_PATH`, `PDF_DIR` et `LLM_MAX_CLASSIFICATION=public`. Le temps est chronométré sur 5 questions. Les CSV sont relancés avec `--manual`.
- [ ] **Étape 4 :** `RESULTS.md` dans le pipeline : le tableau, 3 exemples (un gain, un échec, un cas où NotebookLM fait mieux) et les conséquences pour la phase 2 (Qdrant oui ou non, chiffres à l'appui).
- [ ] **Étape 5 : Démo à Claire** (jeu de rôle).
- [ ] **Étape 6 : Commit** des deux dépôts : `docs: pilot results`.
