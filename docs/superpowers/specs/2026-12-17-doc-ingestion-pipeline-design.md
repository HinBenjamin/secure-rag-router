# Conception : recherche documentaire sur avis scientifiques (brique 2)

> **Scénario fictif.** Le client (« Institut Agro-Santé ») et Claire Morel sont inventés : son rôle a été joué par une IA (Claude), pour un exercice. Aucun expert du domaine n'a validé ce travail. Les documents de l'Anses, eux, sont réels.

Date : 2026-12-17 · Version 2, révisée d'après le cadrage validé (`docs/cadrage.md`) · Statut : à approuver

## 1. Intention

S'exercer au métier de Forward Deployed Engineer (FDE) sur un cas réaliste : transformer des avis scientifiques PDF réels, denses en tableaux, en un outil de recherche **exact, exhaustif et vérifiable**, servi par le routeur existant `secure-rag-router` (ce dépôt).

Le projet entraîne les deux moitiés du métier :
- **la technique** : extraction robuste, découpage, recherche, droits d'accès, mesure ;
- **la relation client** : découverte du besoin, cadrage écrit, démos, gestion d'un changement d'exigence, passation.

**Changement de cap (version 2)** : le cadrage a montré que la cliente cherche surtout des **termes rares** (molécule, numéro CAS, numéro de saisine) et veut **toutes** les pages où ils apparaissent. Le cœur de l'outil devient donc une recherche exacte par mot-clé, **sans LLM**. La réponse rédigée par un LLM devient secondaire et réservée aux avis publics.

## 2. Simulation client

- **Client fictif** : « Institut Agro-Santé », cellule de veille réglementaire (Claire Morel et 3 chargés de veille). Les données sont de vrais avis publics de l'ANSES. Le client est inventé : on n'imite aucun organisme réel.
- **Rôle de Claude** : jouer Claire (experte métier, non technique).
- **Volontairement absent de ce document** : le changement d'exigence de la phase 2. Claude le garde pour la simulation.
- **Rituels** : réunion de lancement et cadrage (faits, cadrage validé le 2026-12-17) ; démo de fin de phase 1 ; changement d'exigence en phase 2 ; démo finale et passation.

## 3. Objectifs, non-objectifs, anti-objectifs

**Objectifs** (repris des critères de succès du cadrage)
- **Exhaustivité** : pour un terme rare, 100 % des pages qui le contiennent sont trouvées. Avec plusieurs termes, seules les pages qui les contiennent **tous** sont renvoyées.
- Chaque résultat montre l'avis, son numéro de saisine, sa date, la page et l'extrait **recopié tel quel**, avec le terme surligné.
- Un clic ouvre le PDF à la bonne page, en respectant les droits.
- Pour une question sur une valeur, la bonne page figure parmi les résultats dans au moins 9 cas sur 10.
- Prouver tout cela par des chiffres, en comparant la version « avant » (pypdf), la version « après » (Docling) et NotebookLM.

**Non-objectifs**
- Les résumés générés par un LLM, les auteurs des avis, le lien avec un « projet en cours ».
- L'OCR, l'ajout automatique des nouveaux avis, l'ouverture aux conseillers terrain, le serveur définitif.

**Anti-objectifs** (un échec même si tout « marche »)
- Une réponse fausse donnée avec assurance.
- Un document montré à un rôle qui n'y a pas droit, **y compris par sa fiche ou son PDF**.
- **Un passage `interne` ou `admin` envoyé à un service externe** (LLM ou autre).
- Le texte des requêtes dans les journaux.
- Une page de résultats avec du jargon technique (« score de pertinence »).
- Réécrire ce que Docling fait déjà. Des PDF commités dans un dépôt.

## 4. Contraintes

- **Pilote sur un poste de l'institut** (exigence de la DSI) : aucun appel externe dès qu'un document interne est concerné.
- Le routeur reste sans dépendance lourde : sa CI et sa démo Atlas Labs ne doivent pas casser.
- Aucune clé LLM n'est requise pour la recherche, l'ingestion ou l'évaluation.
- Docling est lent sur CPU : sa sortie est mise en cache (`data/parsed/<sha256>.json`).
- Les PDF ne sont pas versionnés. Le manifeste donne leurs URL. La licence de réutilisation est notée dans le README.
- Volume du pilote : 8 avis ANSES sur les résidus de pesticides (2019 et après). 2 sont classés `interne` et 1 `admin`, par simulation.

## 5. Approches considérées

### 5.1 Organisation du code (inchangée)

| | Approche | Pour | Contre |
|---|---|---|---|
| **A (choisie)** | Dépôt séparé `doc-ingestion-pipeline` qui produit les fichiers ; le routeur ne fait que les lire | Fidèle à une vraie mission ; PyTorch/Docling hors du routeur ; le routeur valide le corpus au chargement | Le format est décrit à deux endroits |
| B | Module dans le routeur | Un seul dépôt | Dépendances lourdes dans le routeur |
| C | Dossier séparé dans le même dépôt | Modèle partagé | Couplage par import |

### 5.2 Moteur de recherche (nouveau)

| | Approche | Pour | Contre |
|---|---|---|---|
| **A (choisie)** | **Index existant du routeur (BM25 en mémoire), avec une recherche « tous les termes » qui renvoie toutes les pages** | Exact et exhaustif par construction ; aucune dépendance ; réutilise l'index et le filtrage par rôle existants | Pas de recherche par le sens (synonymes) |
| B | Recherche hybride avec Qdrant (prévue en phase 2 dans la version 1) | Trouve les reformulations | Faible sur les termes rares ; ajoute un service et des dépendances ; ne garantit pas l'exhaustivité |
| C | SQLite FTS5 | Standard, persistant | Un deuxième index à maintenir à côté de celui du routeur, pour un gain nul à cette échelle |

A, parce que la cliente cherche des termes rares et exige l'exhaustivité. **Qdrant sort du périmètre** : il ne revient que si les mesures montrent des questions que la recherche exacte rate.

## 6. Architecture

### 6.1 Dépôt `doc-ingestion-pipeline` (nouveau, à côté de `rag_fast`)

1. **Manifeste** `manifest.csv` : `file`, `url`, `title`, `saisine`, `published_at`, `classification`.
2. **Téléchargement** dans `data/raw/`, avec un sha256 par fichier.
3. **Extraction** : Docling, avec la sortie mise en cache.
4. **Découpage** : `HybridChunker` de Docling. **Un morceau de texte ne franchit jamais une limite de page.** Un tableau trop grand est découpé par groupes de lignes, avec l'en-tête répété. Un tableau sur plusieurs pages cite sa première page et est signalé.
5. **Export** de deux fichiers :
   - `corpus.jsonl`, un morceau par ligne, au contrat inchangé (§ 6.3) ;
   - **`documents.jsonl`**, un avis par ligne (§ 6.3) : métadonnées et section « Conclusions et recommandations » **extraite telle quelle**, sans résumé.
6. **Contrôle qualité** : un rapport JSON, et un code de sortie non nul si une vérification bloquante échoue.

**Version « avant »** : pypdf et un découpage fixe d'environ 1 500 caractères, au même format, pour la comparaison.

### 6.2 Changements dans le routeur (`rag_fast`)

Déjà livrés (tâches 1 à 4) : `CORPUS_PATH`, le champ `source` dans `/v1/query`, le prompt `v2` (`PROMPT_VERSION`), le masquage resserré, `evals/retrieval_eval.py`.

À faire :
- **Découpage en mots** (`_tokenize`) : un terme composé (`2,4-D`, `94-75-7`, `0,05`) devient un seul mot. À l'indexation, ses parties (2 caractères au moins) sont aussi indexées, pour que « fongique » trouve « anti-fongique ».
- **Recherche exacte** : `POST /v1/search`, avec la requête dans le corps et jamais dans l'URL, pour qu'elle n'apparaisse pas dans les journaux d'accès.
  - Elle renvoie **toutes** les pages autorisées qui contiennent tous les termes, triées par fichier puis par page, et paginées (50 par page, avec le total).
  - Chaque résultat contient : l'avis, le numéro de saisine, la date, la page, un extrait recopié tel quel autour du premier terme trouvé, et la position des termes à surligner.
  - La télémétrie enregistre le nombre de résultats et la latence, jamais la requête.
- **Fiche d'un avis** : `GET /v1/documents/{file}` renvoie les métadonnées et les conclusions lues dans `documents.jsonl` (`DOCUMENTS_PATH`).
- **PDF** : `GET /v1/documents/{file}/pdf` sert le fichier depuis `PDF_DIR`. Le nom doit figurer exactement dans `documents.jsonl`, sans aucun chemin.
  - Un document non autorisé, ou inconnu, renvoie **404** dans les deux cas, pour ne pas révéler son existence.
  - Le navigateur récupère le PDF avec la clé d'API, puis l'ouvre à `#page=N`.
- **Garde-fou LLM** : `LLM_MAX_CLASSIFICATION` (`public`, `interne` ou `admin`). `/v1/query` retire du prompt et des sources tout passage au-dessus de ce niveau. Par défaut `admin`, pour que la démo Atlas Labs ne change pas. Pour le pilote, `public`, ou pas de clé LLM du tout.
- **Page de recherche** `/recherche` : sobre, en français, sans jargon.
  - Un champ de recherche et le choix du rôle (simulation de comptes).
  - Les résultats groupés par avis, l'extrait avec les termes surlignés, la page avec un lien vers le PDF, et un lien vers la fiche.
  - Si rien n'est trouvé : « Aucun résultat pour « … » dans les avis auxquels vous avez accès. »

### 6.3 Contrats des fichiers

**`corpus.jsonl`** (inchangé, validé par `Document` du routeur, `extra="forbid"`) :

| Champ | Contenu | Limite |
|---|---|---|
| `doc_id` | `<slug>-p<page>-c<n>` | 64 caractères |
| `title` | titre de l'avis — titre de la section | 200 caractères |
| `classification` | lu dans le manifeste | `public`, `interne` ou `admin` |
| `content` | texte du morceau (tableau en Markdown) | 10 000 caractères |
| `source` | `<fichier>.pdf#page=<N>` | 200 caractères |
| `updated_at` | `published_at` du manifeste | 20 caractères |

**`documents.jsonl`** (nouveau, validé par `DocumentInfo` dans le routeur, `extra="forbid"`) : `file` (200 caractères au plus, sans `/` ni `\`), `title`, `saisine` (40 au plus), `published_at`, `classification`, `conclusions` (20 000 au plus ; peut être vide, dans ce cas un avertissement est émis à l'ingestion).

Le numéro de saisine et la date d'un résultat de recherche viennent de `documents.jsonl`, joint par nom de fichier. Le contrat du corpus ne change donc pas.

### 6.4 Évaluation

- Questions dans `eval/questions.jsonl` (dépôt du pipeline). Le `kind` vaut `texte`, `tableau`, `rbac` ou **`motcle`**.
- Pour `motcle`, `expected` liste **toutes** les pages qui contiennent le ou les termes. On mesure :
  - l'**exhaustivité** = pages attendues trouvées / pages attendues (objectif : 100 %) ;
  - la **précision** = pages attendues trouvées / pages renvoyées.
- `texte` et `tableau` : recall@5 et MRR (déjà livrés), plus la même mesure avec la recherche exacte.
- `rbac` : 0 fuite, à la fois dans la recherche, dans la fiche et dans le PDF.
- Comparaison : version « avant », version « après » et NotebookLM (notes manuelles sur les avis publics).
- Taille : 20 questions, dont au moins 5 `motcle`, 5 `tableau` et 3 `rbac`, écrites avant le découpage Docling.

### 6.5 Contrôle qualité de l'ingestion

Bloquant : morceau vide ou au-delà de 10 000 caractères, morceau sans page, ligne de tableau dont le nombre de colonnes diffère de l'en-tête, document en échec complet.
Non bloquant : tableau sur plusieurs pages, page sans morceau, extraction anormalement courte, conclusions introuvables.

## 7. Phases et critères de fin

**Phase 1, pilote** : 8 avis ; la recherche exacte, les fiches et les PDF avec droits ; la page `/recherche` ; les 20 questions et le tableau comparatif ; la démo à Claire.

**Phase 2, mise en production** : 30 à 50 avis, ingestion idempotente, le changement d'exigence, la passation. Qdrant **seulement** si les mesures de la phase 1 le justifient.

## 8. Répartition du travail

Claude écrit le code. Le développeur dirige, relit et mène la relation client. Les questions d'évaluation sont écrites par le développeur, pas par Claude.

## 9. Choix techniques

Python 3.12, `uv`, pydantic, pytest. Docling (et pypdf pour la version « avant ») uniquement dans le pipeline. Aucune nouvelle dépendance dans le routeur.

## 10. Risques connus

- La liste de mots sensibles du routeur (« regle », « admin », « plan »…) envoie les questions agronomiques vers le grand modèle (audit, constat n° 2). Ça ne concerne que `/v1/query`, qui devient secondaire.
- **L'ouverture à la bonne page** (`#page=N`) sur un PDF chargé depuis le navigateur n'est pas garantie par tous les lecteurs PDF. À vérifier dans Chrome et dans Edge. À défaut, on affiche « page N » à côté du lien.
- Indexer les parties des termes composés allonge un peu les documents dans BM25 : les évaluations existantes doivent rester vertes.

## 11. Laissé au développeur

La largeur de l'extrait, la limite de tokens des morceaux, la façon de repérer la section « Conclusions », la forme de la ligne de commande du pipeline, et le choix précis des 8 avis.
