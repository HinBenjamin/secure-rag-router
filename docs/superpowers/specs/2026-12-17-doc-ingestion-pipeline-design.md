# Conception : pipeline d'ingestion de documents (brique 2)

Date : 2026-12-17 · Statut : approuvé

## 1. Intention

S'exercer au métier de Forward Deployed Engineer (FDE) sur un cas réaliste : transformer des rapports scientifiques PDF réels, denses en tableaux, en une base de connaissances traçable et interrogeable, branchée sur le routeur existant `secure-rag-router` (ce dépôt).

Le projet entraîne les deux moitiés du métier :
- **la technique** : extraction robuste, découpage, indexation, mesure ;
- **la relation client** : découverte du besoin, cadrage écrit, démos, gestion d'un changement d'exigence, passation.

Il se déroule comme une mission client en deux phases : une preuve de concept rapide, puis une mise en production.

## 2. Simulation client

- **Client fictif** : « Institut Agro-Santé ». Sa cellule de veille réglementaire cherche à la main des valeurs (toxicologie, limites de résidus) dans des avis scientifiques publics. Un premier essai « chatbot sur nos PDF » a donné des réponses fausses et sans source : l'interlocutrice est sceptique.
- **Données** : de vrais avis publics (ANSES en priorité, en français). Le client est inventé : on n'imite aucun organisme réel.
- **Rôle de Claude** : jouer la responsable de la veille (experte métier, non technique).
- **Volontairement absent de ce document** : le brief détaillé, les exigences que le client ne révèle que si on lui pose la question, et le changement d'exigence de la phase 2. Claude les garde pour la simulation.

Rituels :
1. **Réunion de lancement** : le développeur interroge le client, puis envoie un cadrage écrit (périmètre, critères de réussite). Le cadrage doit trancher **« construire ou utiliser un outil existant ? »**. Un pipeline sur mesure ne se justifie que si le client a au moins un de ces besoins : documents confidentiels, droits différents selon les utilisateurs, milliers de documents ou mises à jour fréquentes, intégration par API, audit de la provenance des chiffres. Sinon, la bonne recommandation est un outil existant (par exemple NotebookLM). Le cadrage validé complète ce document pour la suite.
2. **Démo de fin de phase 1** : le client pose des questions pièges (une valeur dans un tableau, la page exacte de la source).
3. **Changement d'exigence** pendant la phase 2, non annoncé.
4. **Démo finale et passation** : un document qui permet à un autre ingénieur de relancer et maintenir le pipeline seul.

## 3. Objectifs, non-objectifs, anti-objectifs

**Objectifs**
- Chaque réponse du routeur cite son document **et sa page**.
- Prouver l'amélioration par des chiffres : recall@5 et MRR, version « avant » contre version « après », avec un résultat séparé pour les questions dont la réponse est dans un tableau.
- Une ingestion reproductible et relançable sans doublons.
- Un contrôle qualité automatique à chaque exécution.

**Non-objectifs**
- Une interface utilisateur nouvelle (l'API et la page statique du routeur suffisent).
- L'OCR de documents scannés (on choisit des PDF qui contiennent déjà du texte).
- Un déploiement cloud, ou le multi-client.
- L'évaluation de la qualité des réponses générées par le LLM au-delà de ce que font déjà les évaluations du routeur.

**Anti-objectifs** (un échec même si tout « marche »)
- Un beau pipeline sans aucun chiffre qui prouve son utilité.
- Une réponse sans citation de page, ou une citation qui pointe vers la mauvaise page.
- Un morceau `admin` ou `interne` visible par le rôle `public` (régression RBAC).
- Réécrire ce que Docling fait déjà (analyse de la mise en page, découpage par structure).
- Des PDF commités dans un dépôt.

## 4. Contraintes

- Tout tourne en local sur un Mac. Qdrant tourne dans Docker.
- Le corpus est en français : le modèle d'embeddings doit être multilingue et tourner en local.
- Aucune clé LLM payante n'est requise pour l'ingestion ni pour l'évaluation de la recherche.
- Docling est lent sur CPU : sa sortie est mise en cache pour ne jamais re-parser un PDF inchangé.
- Le routeur reste utilisable sans les dépendances lourdes : sa CI et sa démo actuelles ne doivent pas casser.
- Les PDF ne sont pas versionnés. Un manifeste donne leurs URL et un script les télécharge. La licence de réutilisation est vérifiée et notée dans le README.
- Volume : 5 à 10 PDF en phase 1, 30 à 50 PDF (500 à 1 000 pages) en phase 2.

## 5. Approches considérées

| | Approche | Pour | Contre |
|---|---|---|---|
| **A (choisie)** | Dépôt séparé `doc-ingestion-pipeline` qui produit le corpus (puis remplit Qdrant) ; le routeur ne fait que lire | Fidèle à une vraie mission (traitement par lots, propre au client, livré à part) ; PyTorch/Docling hors de l'image du routeur ; le routeur valide déjà le corpus au chargement | Le format est décrit à deux endroits : un test de contrat est nécessaire en phase 2 |
| B | Module `src/ingestion/` dans le routeur | Un seul dépôt, un seul modèle `Document` | Dépendances lourdes dans le routeur ; service et traitement par lots mélangés |
| C | Dossier `ingestion/` séparé dans le même dépôt | Modèle partagé, dépendances séparées | Couplage par import ; organisation moins courante, plus longue à expliquer |

A a été choisie par le développeur, pour sa fidélité à une vraie mission.

## 6. Architecture

### 6.1 Dépôt `doc-ingestion-pipeline` (nouveau, à côté de `rag_fast`)

Étapes indépendantes, chacune relançable seule :

1. **Téléchargement** : lit `manifest.csv` (`file`, `url`, `title`, `published_at`, `classification`), télécharge dans `data/raw/` et calcule un sha256 par fichier.
2. **Extraction** : Docling convertit chaque PDF. La sortie native (JSON `DoclingDocument`) est mise en cache dans `data/parsed/<sha256>.json`. Si le hash est inchangé, on ne re-parse pas.
3. **Découpage** : `HybridChunker` de Docling (structure du document, limite de tokens, provenance de la page). **Un morceau de texte ne franchit jamais une limite de page**, pour que la page citée soit toujours la bonne *(choix de Claude)*. Traitement spécial des tableaux :
   - un tableau qui tient dans la limite forme un seul morceau ;
   - un tableau trop grand est découpé par groupes de lignes, avec l'en-tête répété dans chaque morceau ;
   - un tableau sur plusieurs pages est repéré : il est fusionné, ou à défaut signalé dans le rapport qualité.
4. **Export** : écrit un `corpus.jsonl` au format exact du routeur (§ 6.3).
5. **Contrôle qualité** : écrit `reports/ingest-<horodatage>.json` et renvoie un code de sortie non nul si un seuil est dépassé (§ 6.5).
6. **Indexation (phase 2)** : vecteurs denses et creux dans Qdrant (recherche hybride). Mise à jour par identifiant de morceau ; les morceaux d'un document modifié ou retiré sont supprimés.

**Version « avant »** (phase 1, pour la comparaison) : `pypdf` et un découpage fixe (environ 1 500 caractères), exportés au même format. Elle doit rester exécutable jusqu'à la fin du projet.

**Identifiants déterministes** : `doc_id` = `<slug-du-fichier>-p<page>-c<n°>`, 64 caractères au plus. La même entrée donne toujours les mêmes identifiants.

### 6.2 Changements dans le routeur (`rag_fast`)

Phase 1 :
- Variable d'environnement `CORPUS_PATH`. Sans elle, le routeur utilise toujours `data/corpus.jsonl` (démo Atlas Labs, inchangée).
- Ajout du champ `source` à la réponse de l'API (`Source` dans `src/api/schemas.py`, rempli dans `src/api/main.py`), pour exposer `fichier.pdf#page=N`. Les tests de l'API sont mis à jour.
- Nouveau script `evals/retrieval_eval.py` (§ 6.4). Il vit dans le routeur parce qu'il mesure la recherche que le routeur sert vraiment.
- Prompt système choisi par variable d'environnement (`PROMPT_VERSION`, `v1` par défaut). Un `v2_system.txt` neutre, sans la marque Atlas Labs, garde les citations `[doc_id]`. Comme le `doc_id` contient la page (`-p12-`), la réponse elle-même cite la page *(choix de Claude)*. Le test qui vérifie le texte du prompt est adapté.
- La page statique (`src/api/static/index.html`) affiche `source` sous forme de lien.
- **Masquage des données personnelles** *(choix de Claude, non contesté)* : on resserre les règles de `redact_pii` (cartes, téléphones, adresses IP) pour qu'elles n'attrapent plus les valeurs chiffrées des tableaux ni les numéros de section (« 3.2.1.4 »). Des tests de non-régression utilisent de vraies lignes de tableaux ANSES, et les tests existants sur les données personnelles doivent toujours passer. Pas d'interrupteur pour désactiver le masquage.

Phase 2 :
- `QdrantRetriever` avec exactement la même méthode `search(query, role, top_k) -> list[RetrievedPassage]`. Le filtre par rôle devient un filtre Qdrant sur `classification`.
- Le routeur doit transformer la question en vecteurs avec le même modèle que le pipeline. Pour éviter PyTorch, **les deux dépôts utilisent FastEmbed** (modèles ONNX, légers) : un modèle dense multilingue et le modèle creux BM25 de Qdrant *(choix de Claude)*. `qdrant-client[fastembed]` est une dépendance optionnelle du routeur.
- Choix par variable d'environnement (`RETRIEVER=bm25|qdrant`), avec BM25 par défaut : la CI et la démo restent sans dépendance lourde. `RETRIEVER=qdrant` doit fonctionner en local. Dans l'image Docker, ce n'est pas exigé.
- Test de contrat : un petit `corpus.sample.jsonl` produit par le pipeline et validé par le modèle `Document` du routeur.

### 6.3 Contrat du corpus (phase 1)

Une ligne par morceau, validée par `Document` (`src/domain/retriever.py`, `extra="forbid"`) :

| Champ | Contenu | Limite |
|---|---|---|
| `doc_id` | `<slug>-p<page>-c<n>` | 64 caractères |
| `title` | titre du document, puis « — », puis titre de la section | 200 caractères (tronqué) |
| `classification` | lu dans le manifeste | `public`, `interne` ou `admin` |
| `content` | texte du morceau (tableau en Markdown) | 10 000 caractères |
| `source` | `<fichier>.pdf#page=<N>` | 200 caractères |
| `updated_at` | `published_at` du manifeste | 20 caractères |

Seul un tableau fusionné sur plusieurs pages peut couvrir plusieurs pages : il cite sa première page.

### 6.4 Évaluation de la recherche

- Les questions vivent dans le dépôt du pipeline (ce sont des données client) : `eval/questions.jsonl`, avec `id`, `question`, `role`, `expected` (liste de `{file, page}`) et `kind` (`texte` ou `tableau`).
- **La bonne réponse est définie par un fichier et une page, pas par un `doc_id`**, car les identifiants de morceaux changent d'un découpage à l'autre. Un résultat compte comme trouvé si son `source` correspond à un couple attendu. Pour une valeur dans un tableau sur plusieurs pages, la page attendue est la première page du tableau.
- **Qui écrit les questions, et quand** *(choix de Claude)* : à la réunion de lancement, le client fournit une dizaine de « vraies » questions. Le développeur complète en lisant les PDF, **avant de construire le découpage**, pour ne pas biaiser la comparaison. Le client valide la liste. Le classement `interne` ou `admin` des documents dans le manifeste vient aussi du client, pendant la réunion de lancement.
- Mesures : recall@5 et MRR, au total et par `kind`, pour chaque corpus (« avant » et « après »), puis pour chaque moteur de recherche (BM25, puis Qdrant hybride).
- **Comparaison aux solutions simples**, sur les mêmes questions :
  - *la recherche plein texte* : c'est la version « avant » (`pypdf` + BM25), déjà mesurée ;
  - *un outil existant* : les PDF publics chargés dans NotebookLM. Pour chaque question, on note à la main si la réponse est juste et si la page citée est la bonne, dans `eval/baseline_outil_existant.csv`. Seulement en phase 1, et seulement avec des documents publics.
  - Le tableau final compare toutes les approches avec le même critère : bonne réponse et bonne page. Si le pipeline ne fait pas mieux qu'un outil existant, c'est un résultat, et on le présente comme tel.
- Commande : `python evals/retrieval_eval.py --corpus <chemin> --questions <chemin>`, qui produit un tableau Markdown et un JSON.
- Taille : 20 questions en phase 1, dont au moins 8 de type `tableau` ; 50 en phase 2. Au moins 3 questions vérifient le RBAC (une réponse qui n'existe que dans un document `interne`, posée par le rôle `public`).

### 6.5 Contrôle qualité de l'ingestion

Le rapport JSON contient, par document puis au total : les pages attendues (lues dans le PDF) et les pages extraites, le nombre de morceaux, le nombre de tableaux, la durée et les erreurs.

Vérifications bloquantes :
- aucun morceau vide ni aucun morceau au-delà de 10 000 caractères ;
- chaque morceau a une page ;
- toutes les lignes d'un tableau ont le même nombre de colonnes que son en-tête ;
- aucun document en échec complet.

Signalements non bloquants : tableaux sur plusieurs pages, pages sans texte, documents dont l'extraction est anormalement courte.

## 7. Phases et critères de fin

**Phase 1 — preuve de concept (un week-end)**
- Réunion de lancement et cadrage écrit envoyé.
- 5 à 10 PDF, versions « avant » et « après », rapport qualité.
- `CORPUS_PATH` et le champ `source` dans le routeur ; le routeur répond sur le nouveau corpus.
- 20 questions et un tableau comparatif des chiffres.
- Démo au client.

**Phase 2 — mise en production (deux à trois semaines)**
- 30 à 50 PDF, ingestion idempotente : une seconde exécution ne change rien et ne re-parse rien.
- Qdrant hybride, `QdrantRetriever`, test de contrat.
- 50 questions, comparaison BM25 contre hybride.
- Le changement d'exigence du client est traité.
- Démo finale et document de passation.

## 8. Répartition du travail

*(Choix de Claude, le développeur ayant dit « lance-toi »)* : Claude écrit le code, étape par étape. Le développeur dirige, relit chaque étape et mène la relation client. Il peut reprendre n'importe quelle étape à la main, de préférence le découpage, l'évaluation ou le contrôle qualité.

## 8 bis. Choix techniques

- Python 3.11+, `uv`, pydantic, pytest : les mêmes conventions que le routeur.
- Docling pour l'extraction et le découpage ; `pypdf` uniquement pour la version « avant ».
- Qdrant en local via Docker Compose, dans le dépôt du pipeline.
- Corpus d'avis ANSES (format régulier, beaucoup de tableaux, en français).

## 9. Risques connus

- La liste de mots sensibles du routeur contient « regle » et « admin » : la plupart des questions réglementaires partiront vers le grand modèle. Cela coûte plus cher mais ne casse rien. À mesurer, et à discuter avec le client si c'est un problème.
- Le découpage en mots du BM25 sépare « 0,05 » en deux : les recherches sur des valeurs chiffrées marchent mal en BM25. C'est un argument attendu en faveur de la recherche hybride ; à montrer dans les chiffres.

## 10. Laissé au développeur

- La limite de tokens des morceaux et le seuil de découpage des tableaux.
- Le modèle d'embeddings dense (multilingue, disponible dans FastEmbed).
- La configuration de Qdrant (nom de collection, méthode de fusion des résultats).
- La forme de la ligne de commande du pipeline et l'organisation interne des modules.
- Le choix précis des PDF, en respectant le volume et le cadrage client.
