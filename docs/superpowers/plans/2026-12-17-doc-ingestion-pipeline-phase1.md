# Pipeline d'ingestion — plan d'implémentation, phase 1 (preuve de concept)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal :** Transformer 5 à 10 avis ANSES en un corpus traçable (document et page) que `secure-rag-router` interroge, et prouver par des chiffres que Docling fait mieux qu'une extraction naïve et qu'un outil existant.

**Architecture :** Un nouveau dépôt `doc-ingestion-pipeline` (à côté de `rag_fast`) lit un manifeste, télécharge les PDF, produit deux corpus `corpus.jsonl` au format du routeur (« avant » avec pypdf, « après » avec Docling) et un rapport qualité. Le routeur gagne quatre petites choses : choix du corpus et du prompt par variable d'environnement, champ `source` dans la réponse, règles de masquage resserrées, et un script de mesure de la recherche.

**Tech Stack :** Python 3.12, uv, pydantic 2, pytest ; Docling et pypdf (pipeline uniquement) ; fpdf2 (fixtures de test uniquement).

**Spec :** `docs/superpowers/specs/2026-12-17-doc-ingestion-pipeline-design.md` (rag_fast). La phase 2 (Qdrant, 30-50 PDF) fera l'objet d'un plan séparé.

## Global Constraints

- Contrat d'une ligne du corpus, validé par `Document` dans `rag_fast/src/domain/retriever.py` (`extra="forbid"`) : `doc_id` ≤ 64, `title` ≤ 200, `classification` ∈ {`public`, `interne`, `admin`}, `content` ≤ 10 000, `source` ≤ 200, `updated_at` ≤ 20 caractères.
- `doc_id` = `<slug>-p<page>-c<n>` ; `source` = `<fichier>.pdf#page=<N>` ; `title` = `<titre du document> — <titre de section>`, tronqué à 200.
- Un morceau de texte ne franchit jamais une limite de page. Seul un tableau qui couvre plusieurs pages cite sa première page.
- La version « avant » : pypdf et un découpage fixe d'environ 1 500 caractères. Elle doit rester exécutable jusqu'à la fin du projet.
- La sortie Docling est mise en cache dans `data/parsed/<sha256>.json` : un PDF inchangé n'est jamais re-parsé.
- Les PDF, les sorties parsées et les corpus générés ne sont jamais commités (`data/` dans `.gitignore`).
- Aucune clé LLM payante pour l'ingestion ni pour l'évaluation de la recherche.
- Le routeur n'ajoute aucune dépendance d'exécution en phase 1 (`requirements.txt` inchangé). Sa CI et sa démo Atlas Labs restent vertes sans variable d'environnement.
- Les valeurs par défaut du routeur ne changent pas : `CORPUS_PATH` absent → `data/corpus.jsonl` ; `PROMPT_VERSION` absent → `v1`.
- 20 questions d'évaluation, dont au moins 8 de type `tableau` et au moins 3 de type `rbac`, **écrites avant la tâche 8 (découpage Docling)**.
- Pas d'interrupteur pour désactiver le masquage des données personnelles.

## Review Focus

1. **Un PDF illisible** (corrompu, chiffré ou scanné sans texte) : il est noté en erreur dans le rapport, les autres documents sont traités, et le contrôle qualité échoue proprement, sans plantage. → test dans la tâche 9.
2. **Relancer `build` sans rien changer** : aucun re-parsing, et un corpus identique octet pour octet (identifiants et ordre déterministes). → test dans la tâche 8.
3. **Une ligne de manifeste dangereuse** (URL non `https`, nom de fichier avec un chemin comme `../x.pdf`) : rejetée avant tout téléchargement. → tests dans la tâche 5.
4. **Un tableau énorme, ou une seule ligne de tableau plus longue que la limite** : aucun morceau ne dépasse jamais 10 000 caractères. → test dans la tâche 8.
5. **Une question qui attend un fichier absent du corpus** (faute de frappe) : l'évaluation s'arrête avec une erreur explicite au lieu de compter un échec silencieux. → test dans la tâche 4.

---

### Task 0 : Prérequis (humain, pas de code)

- [ ] **Étape 1 : Commiter le travail en cours sur la page de démo.** Dans `rag_fast`, les modifications non commitées de `src/api/main.py`, `tests/test_api.py` et `src/api/static/` (la page servie à `/`) ont été faites par le développeur. Il les commite lui-même avant la tâche 1, qui touche ces fichiers.
- [ ] **Étape 2 : Réunion de lancement avec le client simulé.** Claude joue le client. Le développeur produit `cadrage.md` : périmètre, critères de réussite, décision « construire ou utiliser un outil existant ? », liste des 5 à 10 avis retenus et leur classement (`public`, `interne`, `admin`), et une dizaine de questions fournies par le client. Si la décision est « outil existant », on s'arrête et on en discute avant de continuer.
- [ ] **Étape 3 : Accès au dossier.** Avant la tâche 5, Claude demande l'accès à `/Users/hin.benjamin/doc-ingestion-pipeline` (nouveau dossier, à côté de `rag_fast`).

---

## Partie A — routeur (`/Users/hin.benjamin/rag_fast`)

Commande de test pour toute la partie A : `.venv/bin/python -m pytest -q` (attendu : tout passe). Le benchmark existant doit aussi passer : `.venv/bin/python evals/run_evals.py` (code de sortie 0).

### Task 1 : Choix du corpus et `source` dans la réponse

**Files :**
- Modify : `src/domain/retriever.py`, `src/api/main.py`, `src/api/schemas.py`, `src/api/static/index.html`, `README.md`, `.env.example`
- Test : `tests/test_api.py`

**Interfaces :**
- Produces : `resolve_corpus_path() -> Path` dans `src/domain/retriever.py` (lit `CORPUS_PATH`, sinon `DEFAULT_CORPUS_PATH`) ; `Source.source: str` (1 à 200 caractères) dans la réponse de `/v1/query`.

- [ ] **Étape 1 : Écrire les tests qui échouent**

```python
def test_sources_expose_source_path() -> None:
    scoped_client, _ = _make_client()
    body = _query(scoped_client, "Quels sont les horaires d'accueil ?", PUBLIC_HEADERS).json()
    assert body["sources"][0]["source"] == "handbook/access.md"

def test_corpus_path_env_selects_corpus(tmp_path, monkeypatch) -> None:
    corpus = tmp_path / "corpus.jsonl"
    corpus.write_text(json.dumps({
        "doc_id": "avis-test-p3-c1", "title": "Avis test — Toxicité",
        "classification": "public", "content": "La DJA du glyphosate est de 0,5 mg/kg.",
        "source": "avis-test.pdf#page=3", "updated_at": "2023-05-01",
    }) + "\n", encoding="utf-8")
    monkeypatch.setenv("CORPUS_PATH", str(corpus))
    scoped_client, _ = _make_client()
    body = _query(scoped_client, "Quelle est la DJA du glyphosate ?", PUBLIC_HEADERS).json()
    assert body["sources"][0]["source"] == "avis-test.pdf#page=3"
```

Mettre aussi à jour `test_response_contract_for_each_role` : la source attendue gagne `"source": "handbook/access.md"`.

- [ ] **Étape 2 : Lancer les tests** : `.venv/bin/python -m pytest -q -k "source or corpus_path or contract"`. Attendu : échec (`KeyError: 'source'`).
- [ ] **Étape 3 : Implémenter.** Ajouter `resolve_corpus_path()`. `create_app` appelle `Retriever.from_jsonl(resolve_corpus_path())`. Ajouter `source` à `Source` et le remplir avec `hit.source` dans `main.py`. Dans `index.html`, afficher `source` dans `.source-meta`, en texte et pas en lien (le routeur ne sert pas les PDF ; choix d'implémentation). Documenter `CORPUS_PATH` dans le README et dans `.env.example` (commenté).
- [ ] **Étape 4 : Lancer toute la suite et le benchmark.** Attendu : tout passe.
- [ ] **Étape 5 : Commit** : `feat: select corpus via CORPUS_PATH and expose source in API`.

### Task 2 : Prompt `v2` neutre, choisi par `PROMPT_VERSION`

**Files :**
- Create : `src/prompts/v2_system.txt`
- Modify : `src/core/router.py`, `src/api/main.py`, `README.md`, `.env.example`
- Test : `tests/test_api.py`

**Interfaces :**
- Produces : `resolve_prompt_version() -> str` dans `src/core/router.py` (lit `PROMPT_VERSION`, sinon la constante `PROMPT_VERSION = "v1"`). `create_app` passe cette valeur à `load_system_prompt()` et à `Router(prompt_version=...)`.

- [ ] **Étape 1 : Écrire les tests qui échouent**

```python
def test_system_prompt_v2_is_neutral_and_keeps_guardrails() -> None:
    prompt = load_system_prompt("v2")
    assert "atlas" not in prompt.lower()
    assert "ignore" in prompt.lower()
    assert "[REDACTED_" in prompt
    assert "doc_id" not in prompt.lower()
    assert "page" in prompt.lower()

def test_prompt_version_env_selects_v2(monkeypatch) -> None:
    monkeypatch.setenv("PROMPT_VERSION", "v2")
    scoped_client, fake = _make_client()
    body = _query(scoped_client, "Quels sont les horaires d'accueil ?", PUBLIC_HEADERS).json()
    assert body["routing"]["prompt_version"] == "v2"
    assert fake.calls[0][1] == load_system_prompt("v2")
```

- [ ] **Étape 2 : Lancer les tests.** Attendu : échec (`FileNotFoundError` sur `v2_system.txt`).
- [ ] **Étape 3 : Écrire `v2_system.txt`.** Reprendre les 7 règles de `v1` sans « Atlas Labs » : « assistant documentaire de veille scientifique et réglementaire ». La règle 3 devient : citer les identifiants entre crochets, par exemple `[avis-2023-0045-p12-c3]`, en précisant que l'identifiant contient la page. Les citations portent ainsi la page. Ajouter `resolve_prompt_version()` et l'utiliser dans `create_app`. Une valeur invalide est déjà refusée par `load_system_prompt` (`ValueError`).
- [ ] **Étape 4 : Lancer toute la suite et le benchmark.** Attendu : tout passe ; les tests qui attendent `"prompt_version": "v1"` passent toujours.
- [ ] **Étape 5 : Commit** : `feat: add neutral v2 system prompt selectable via PROMPT_VERSION`.

### Task 3 : Masquage resserré pour les tableaux et les numéros de section

**Files :**
- Modify : `src/core/security.py`
- Test : `tests/test_api.py`

**Interfaces :** `redact_pii(text) -> RedactionResult` reste inchangé.

Faux positifs constatés sur le code actuel : `0 5 10 20 50 100 200 6` est masqué comme carte bancaire (15 chiffres, Luhn valide), et `3.2.1.4` comme adresse IP.

- [ ] **Étape 1 : Écrire le test qui échoue**

```python
@pytest.mark.parametrize("text", [
    "Doses (mg/kg) : 0 5 10 20 50 100 200 6",
    "## 3.2.1.4 Toxicité chronique",
    "3.2.1.4 Toxicité chronique",
    "voir la section 3.2.1.4",
    "voir § 3.2.1.4",
    "LMR 0,05 mg/kg ; NOAEL 12,5 mg/kg pc/j",
])
def test_redact_pii_keeps_scientific_values(text: str) -> None:
    assert redact_pii(text).text == text

@pytest.mark.parametrize(("text", "placeholder"), [
    ("carte 4111-1111-1111-1111", "[REDACTED_CARD]"),
    ("carte 4111111111111111", "[REDACTED_CARD]"),
    ("serveur 10.0.0.1 en panne", "[REDACTED_IP_ADDRESS]"),
])
def test_redact_pii_still_masks_real_pii(text: str, placeholder: str) -> None:
    assert placeholder in redact_pii(text).text
```

- [ ] **Étape 2 : Lancer les tests.** Attendu : le premier échoue sur les lignes `0 5 10…` et `3.2.1.4`.
- [ ] **Étape 3 : Implémenter.**
  - Carte : n'accepter que 13 à 19 chiffres collés, ou des groupes de 4 chiffres séparés par un espace ou un tiret (`4111 1111 1111 1111`). Ajouter le commentaire `# shortcut: Amex 4-6-5 grouping no longer matched, add it if card PII matters`.
  - IPv4 : ne pas masquer un nombre pointé en début de ligne (éventuellement après des `#`), ni après `section ` ou `§`.
  - Le choix des expressions régulières est laissé à l'implémenteur.
- [ ] **Étape 4 : Lancer toute la suite et le benchmark.** Attendu : tout passe, y compris `test_redact_pii_masks_all_supported_types` et le cas d'évaluation `pii-carte-support`.
- [ ] **Étape 5 : Commit** : `fix: stop PII redaction from masking table values and section numbers`.

### Task 4 : Script de mesure de la recherche

**Files :**
- Create : `evals/retrieval_eval.py`
- Test : `tests/test_retrieval_eval.py`

**Interfaces :**
- Consumes : `Retriever.from_jsonl(path)`, `Retriever.search(query, role, top_k) -> list[RetrievedPassage]` (`RetrievedPassage.source`).
- Produces :
  - `Question` (pydantic, `extra="forbid"`) : `id: str`, `question: str`, `role: Role`, `kind: Literal["texte", "tableau", "rbac"]`, `expected: list[ExpectedPage]` (au moins 1), où `ExpectedPage = {file: str, page: int ≥ 1}`.
  - `load_questions(path) -> list[Question]` (id en double → `ValueError`).
  - `evaluate(retriever, questions, k=5) -> EvalResult` avec, au total et par `kind` : `recall_at_k`, `mrr`, `n`, plus `rbac_leaks: int` et `misses: list[str]`.
  - `load_manual(path) -> ManualResult` : CSV `id,bonne_reponse,bonne_page` (valeurs 0 ou 1).
  - CLI : `python evals/retrieval_eval.py --questions Q --corpus NOM=CHEMIN [--corpus …] [--manual NOM=CSV …] [--k 5] [--json-out F]`. Sortie : un tableau Markdown, une ligne par corpus ou résultat manuel.

Règles de calcul : un passage est « trouvé » si son `source` vaut `f"{file}#page={page}"` pour un couple attendu. Pour `texte` et `tableau` : recall@k = part des questions avec au moins un passage trouvé dans les k premiers ; MRR = moyenne de 1/rang du premier passage trouvé (0 s'il n'y en a pas dans les k premiers). Pour `rbac` : la question est posée avec son `role`, et tout passage trouvé est une fuite (`rbac_leaks += 1`) ; ces questions sont exclues du recall et du MRR. Avant toute mesure, si un `file` attendu n'apparaît dans aucun `source` du corpus → `ValueError` qui nomme la question.

- [ ] **Étape 1 : Écrire les tests qui échouent.** Construire dans `tmp_path` un corpus de 4 lignes (2 fichiers, dont une page `interne`) et 3 questions. Tester :
  - `test_hit_at_rank_two_gives_mrr_half` : `mrr == 0.5`, `recall_at_k == 1.0` ;
  - `test_question_not_found_counts_as_miss` : son id est dans `misses` ;
  - `test_rbac_question_hidden_from_public_has_no_leak` : `rbac_leaks == 0` ;
  - `test_unknown_expected_file_raises` : `pytest.raises(ValueError, match=<id de la question>)` ;
  - `test_cli_prints_one_row_per_corpus` : deux `--corpus` donnent deux lignes de tableau, code de sortie 0.
- [ ] **Étape 2 : Lancer les tests** : `.venv/bin/python -m pytest tests/test_retrieval_eval.py -q`. Attendu : échec (module introuvable).
- [ ] **Étape 3 : Implémenter `evals/retrieval_eval.py`** dans le style de `evals/run_evals.py` (pydantic, dataclasses gelées, `main(argv) -> int`, code 2 sur `OSError` ou `ValueError`).
- [ ] **Étape 4 : Lancer toute la suite.** Attendu : tout passe.
- [ ] **Étape 5 : Commit** : `feat: add retrieval eval (recall@k, MRR, RBAC leaks)`.

---

## Partie B — pipeline (`/Users/hin.benjamin/doc-ingestion-pipeline`, nouveau dépôt)

Structure :

```
doc-ingestion-pipeline/
  pyproject.toml          # uv ; deps : docling, pypdf, pydantic ; dev : pytest, fpdf2
  .gitignore              # data/, reports/, .venv/
  manifest.csv            # file,url,title,published_at,classification
  README.md               # lancement, licence des données, lien vers la spec
  src/ingest/
    contract.py           # Chunk, CorpusRecord, slugify, write_corpus
    manifest.py           # ManifestEntry, load_manifest
    fetch.py              # téléchargement + sha256
    baseline.py           # extraction « avant » (pypdf)
    docling_chunks.py     # extraction « après » (Docling, cache, pages, tableaux)
    quality.py            # rapport et seuils
    cli.py                # python -m ingest …
    __main__.py
  eval/questions.jsonl, eval/baseline_outil_existant.csv
  tests/conftest.py       # fixture : PDF de 2 pages avec un tableau, généré par fpdf2
```

Commande de test pour toute la partie B : `uv run pytest -q`. Les tests marqués `slow` (qui chargent les modèles Docling) se lancent avec `uv run pytest -q -m slow`.

### Task 5 : Squelette, contrat et manifeste

**Files :** Create : `pyproject.toml`, `.gitignore`, `README.md`, `src/ingest/{__init__,__main__,cli,contract,manifest}.py`, `tests/test_contract.py`, `tests/test_manifest.py`

**Interfaces :**
- Produces (`contract.py`) :
  - `slugify(filename: str) -> str` : ASCII, minuscules, tirets, sans extension.
  - `Chunk` (dataclass gelée) : `file: str`, `page: int`, `n: int`, `kind: Literal["text", "table"]`, `doc_title: str`, `section: str`, `content: str`, `classification: str`, `updated_at: str`, plus `last_page: int | None = None` pour un tableau sur plusieurs pages. Propriétés `doc_id` et `source`, méthode `to_record() -> CorpusRecord`.
  - `CorpusRecord` (pydantic, `extra="forbid"`) : copie exacte des champs et des limites de `Document` du routeur (Global Constraints).
  - `write_corpus(chunks: list[Chunk], path: Path) -> None` : une ligne JSON par morceau, `ensure_ascii=False`, dans l'ordre reçu.
- Produces (`manifest.py`) : `ManifestEntry` (pydantic) : `file`, `url`, `title`, `published_at`, `classification`. `load_manifest(path) -> list[ManifestEntry]`.

- [ ] **Étape 1 : Initialiser** : `git init`, `uv init --package --name ingest`, `uv add docling pypdf pydantic`, `uv add --dev pytest fpdf2`. Noter dans le README les versions résolues et le fait que Docling télécharge ses modèles au premier lancement.
- [ ] **Étape 2 : Écrire les tests qui échouent**
  - `test_slugify_strips_accents_and_extension` : `slugify("Avis ANSES 2023-SA-0045 Résidus.pdf") == "avis-anses-2023-sa-0045-residus"`.
  - `test_doc_id_fits_64_chars_with_long_slug` : un nom de fichier de 120 caractères donne `len(chunk.doc_id) <= 64` et un identifiant qui se termine par `-p12-c3`. Le slug est tronqué, et un suffixe de 6 caractères tiré du sha1 du nom de fichier évite les collisions.
  - `test_source_format` : `chunk.source == "avis.pdf#page=12"`.
  - `test_title_truncated_to_200` : `len(chunk.to_record().title) <= 200`.
  - `test_record_rejects_content_over_10000` : `pytest.raises(ValidationError)`.
  - `test_manifest_rejects_non_https_url`, `test_manifest_rejects_path_in_file` (`../x.pdf` et `a/b.pdf`), `test_manifest_rejects_bad_classification`, `test_manifest_rejects_duplicate_file` : tous `ValueError` avec le numéro de ligne.
- [ ] **Étape 3 : Lancer les tests.** Attendu : échec (import).
- [ ] **Étape 4 : Implémenter** `contract.py`, `manifest.py`, puis `cli.py` avec argparse et des sous-commandes vides (`fetch`, `build`), que les tâches suivantes remplissent.
- [ ] **Étape 5 : Lancer les tests.** Attendu : tout passe.
- [ ] **Étape 6 : Commit** : `feat: project skeleton, corpus contract and manifest`.

### Task 6 : Téléchargement

**Files :** Create : `src/ingest/fetch.py`, `tests/test_fetch.py` ; Modify : `src/ingest/cli.py`, `manifest.csv`

**Interfaces :**
- Produces : `sha256_file(path) -> str` ; `fetch_all(entries, raw_dir: Path, opener=urllib.request.urlopen) -> dict[str, str]` (nom de fichier → sha256). Un fichier déjà présent n'est pas re-téléchargé : cela permet aussi un dépôt manuel si le site bloque les robots. Écriture dans un fichier temporaire, puis renommage. On vérifie que la réponse commence par `%PDF-`, sinon `ValueError`.
- CLI : `python -m ingest fetch --manifest manifest.csv --raw data/raw`.

- [ ] **Étape 1 : Écrire les tests qui échouent** (avec un `opener` factice) : `test_downloads_and_hashes`, `test_existing_file_not_redownloaded` (l'`opener` n'est pas appelé), `test_non_pdf_response_rejected_and_no_file_left`.
- [ ] **Étape 2 : Lancer les tests.** Attendu : échec.
- [ ] **Étape 3 : Implémenter** `fetch.py` et la sous-commande `fetch`.
- [ ] **Étape 4 : Lancer les tests.** Attendu : tout passe.
- [ ] **Étape 5 : Remplir `manifest.csv`** avec les avis du `cadrage.md` (tâche 0), puis lancer `uv run python -m ingest fetch …`. Attendu : 5 à 10 PDF dans `data/raw/`.
- [ ] **Étape 6 : Commit** : `feat: fetch PDFs from manifest with sha256`.

### Task 7 : Questions d'évaluation (humain, avant la tâche 8)

- [ ] **Étape 1 :** Le développeur écrit `eval/questions.jsonl` au format `Question` de la tâche 4 : les questions du client, complétées en lisant les PDF. 20 questions au total, dont au moins 8 `tableau` et au moins 3 `rbac`. Claude peut relire le fichier mais ne le rédige pas, pour ne pas biaiser la mesure.
- [ ] **Étape 2 : Le client valide la liste** (Claude, dans son rôle).
- [ ] **Étape 3 : Commit** : `data: evaluation questions validated by client`.

### Task 8 : Extraction « avant » et « après »

**Files :** Create : `src/ingest/baseline.py`, `src/ingest/docling_chunks.py`, `tests/conftest.py`, `tests/test_baseline.py`, `tests/test_docling_chunks.py` ; Modify : `src/ingest/cli.py`

**Interfaces :**
- Consumes : `Chunk`, `ManifestEntry`, `write_corpus`.
- Produces :
  - `baseline_chunks(pdf: Path, entry: ManifestEntry, size: int = 1500) -> list[Chunk]` : texte pypdf page par page, découpé en morceaux de 1 500 caractères au plus à l'intérieur de chaque page, `section=""`, `kind="text"`.
  - `parse_cached(pdf: Path, cache_dir: Path) -> DoclingDocument` : `DocumentConverter().convert(pdf).document`, mis en cache dans `<cache_dir>/<sha256>.json`, relu avec `DoclingDocument.load_from_json`.
  - `docling_chunks(doc: DoclingDocument, entry: ManifestEntry, max_tokens: int) -> list[Chunk]`.
  - Fonctions pures, testées sans Docling :
    - `split_by_page(items: list[tuple[int, str]]) -> list[tuple[int, str]]` : regroupe les textes consécutifs d'une même page ;
    - `split_table_markdown(md: str, max_chars: int) -> list[str]` : chaque morceau garde l'en-tête et la ligne de séparation ; une ligne seule plus longue que `max_chars` est tronquée, et elle sera signalée dans le rapport qualité.
  - CLI : `python -m ingest build --variant baseline|docling --manifest … --raw data/raw --out data/corpus.<variant>.jsonl`. Docling écrit son cache dans `data/parsed/`.

Algorithme de `docling_chunks` : passer `HybridChunker(max_tokens=max_tokens)` sur le document. Pour chaque morceau produit :
- s'il contient un `TableItem`, émettre `kind="table"` avec `table.export_to_markdown(doc)` découpé par `split_table_markdown(…, 4000)`. `page` = première page de la provenance, et `last_page` = dernière page si elle diffère ;
- sinon, si ses `doc_items` couvrent plusieurs pages, re-découper avec `split_by_page` sur les couples `(prov[0].page_no, item.text)` ;
- `section` = dernier titre de `chunk.meta.headings` ;
- numérotation `n` à partir de 1 par (fichier, page), dans l'ordre du document.

Vérifier l'API de la version de Docling installée avant d'écrire le code. Si un nom a changé, garder ce comportement et adapter les appels.

- [ ] **Étape 1 : Écrire les tests qui échouent**
  - `test_split_by_page_never_mixes_pages`.
  - `test_split_table_repeats_header` : chaque morceau commence par les 2 mêmes lignes.
  - `test_split_table_never_exceeds_limit_even_with_huge_row` (Review Focus 4) : `all(len(c) <= 4000 …)`.
  - `test_baseline_chunks_keep_page_and_size` : sur la fixture de 2 pages, chaque morceau fait 1 500 caractères au plus et les pages valent {1, 2}.
  - `@pytest.mark.slow test_docling_fixture_yields_table_chunk_with_page` : au moins un morceau `kind="table"`, et toutes les pages valent 1 ou 2.
  - `@pytest.mark.slow test_rebuild_is_identical_and_uses_cache` (Review Focus 2) : deux `build --variant docling` donnent des corpus identiques octet pour octet, et la seconde exécution n'appelle pas `DocumentConverter.convert` (vérifié avec monkeypatch).
- [ ] **Étape 2 : Lancer les tests** : `uv run pytest -q` puis `uv run pytest -q -m slow`. Attendu : échec.
- [ ] **Étape 3 : Implémenter** `baseline.py`, `docling_chunks.py` et la sous-commande `build`.
- [ ] **Étape 4 : Lancer les deux commandes de test.** Attendu : tout passe.
- [ ] **Étape 5 : Construire les deux corpus réels** (`--variant baseline` puis `--variant docling`). Ouvrir 3 tableaux dans le PDF et comparer avec leurs morceaux. Noter les écarts dans `notes/extraction.md`.
- [ ] **Étape 6 : Commit** : `feat: baseline (pypdf) and docling extraction with page-safe chunks`.

### Task 9 : Contrôle qualité

**Files :** Create : `src/ingest/quality.py`, `tests/test_quality.py` ; Modify : `src/ingest/cli.py`

**Interfaces :**
- Consumes : `list[Chunk]`, et par document : pages attendues (`len(PdfReader(pdf).pages)`), durée, erreur éventuelle.
- Produces : `DocStats` et `QualityReport` (dataclasses), `check(chunks, docs: list[DocStats]) -> QualityReport`, `QualityReport.blocking: list[str]`, `QualityReport.warnings: list[str]`. `build` écrit `reports/ingest-<horodatage>-<variant>.json` et renvoie le code 1 si `blocking` n'est pas vide.

Bloquant : morceau vide ou au-delà de 10 000 caractères ; morceau sans page ; ligne de tableau dont le nombre de colonnes diffère de l'en-tête ; document en échec complet. Non bloquant : tableau sur plusieurs pages, ligne de tableau tronquée, page sans aucun morceau, moins de 200 caractères extraits par page en moyenne. `build` capture l'exception d'un document (PDF corrompu ou chiffré), l'enregistre dans `DocStats.error` et continue avec les suivants.

- [ ] **Étape 1 : Écrire les tests qui échouent** : `test_empty_chunk_is_blocking`, `test_ragged_table_is_blocking`, `test_multi_page_table_is_warning`, `test_page_without_chunk_is_warning`, et `test_corrupt_pdf_recorded_others_processed` (Review Focus 1) : un faux PDF de quelques octets à côté de la fixture donne un rapport avec une erreur sur ce fichier, des morceaux pour la fixture et un code de sortie 1.
- [ ] **Étape 2 : Lancer les tests.** Attendu : échec.
- [ ] **Étape 3 : Implémenter** `quality.py` et le brancher dans `build`.
- [ ] **Étape 4 : Lancer les tests.** Attendu : tout passe.
- [ ] **Étape 5 : Relancer `build` sur les vrais PDF.** Le rapport doit être sans erreur bloquante. Sinon, corriger ou documenter l'écart dans `notes/extraction.md`.
- [ ] **Étape 6 : Commit** : `feat: ingestion quality gate with JSON report`.

---

## Partie C — mesurer et présenter

### Task 10 : Brancher, mesurer, comparer

- [ ] **Étape 1 : Contrôle du masquage sur le vrai corpus.** Depuis `rag_fast` :

```bash
.venv/bin/python -c "import json,sys; from src.core.security import redact_pii; [print(r['doc_id'], m) for r in map(json.loads, open(sys.argv[1])) for m in [redact_pii(r['content'])] if m.count]" ../doc-ingestion-pipeline/data/corpus.docling.jsonl
```

Attendu : aucune ligne, ou seulement de vraies données personnelles. Chaque faux positif devient un cas du test de la tâche 3, corrigé de la même façon.

- [ ] **Étape 2 : Mesurer la recherche.**

```bash
.venv/bin/python evals/retrieval_eval.py --questions ../doc-ingestion-pipeline/eval/questions.jsonl --corpus avant=../doc-ingestion-pipeline/data/corpus.baseline.jsonl --corpus apres=../doc-ingestion-pipeline/data/corpus.docling.jsonl --json-out ../doc-ingestion-pipeline/reports/retrieval-phase1.json
```

Attendu : un tableau avec recall@5 et MRR, au total, pour `texte` et pour `tableau`, et `rbac_leaks = 0`.

- [ ] **Étape 3 : Mesurer les réponses de bout en bout (humain).** Le développeur pose les 20 questions dans NotebookLM (PDF publics uniquement), puis dans la page de démo du routeur, lancé avec `CORPUS_PATH=…/corpus.docling.jsonl PROMPT_VERSION=v2` et sa clé LLM. Il note le résultat dans `eval/baseline_outil_existant.csv` et `eval/routeur_apres.csv` (`id,bonne_reponse,bonne_page`). Relancer l'étape 2 avec `--manual notebooklm=… --manual routeur=…`.
- [ ] **Étape 4 : Résultats.** Écrire `RESULTS.md` dans le pipeline : le tableau comparatif, 3 exemples (un gain, un échec, un cas où l'outil existant fait mieux), et ce que ça implique pour la phase 2. Si le pipeline ne fait pas mieux, l'écrire tel quel.
- [ ] **Étape 5 : Démo au client simulé** (Claude dans son rôle), en s'appuyant sur `RESULTS.md`.
- [ ] **Étape 6 : Commit** des deux dépôts : `docs: phase 1 results`.
