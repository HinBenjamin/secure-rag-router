# Généralisation : des PDF quelconques, l'Anses devient un profil

Statut : validé en conversation le 23/12/2026 (approche A : profil). Dépôts : `rag_fast` (site) et `doc-ingestion-pipeline` (préparation des PDF). La version Anses livrée reste disponible au tag `anses-1.1.0` dans les deux dépôts.

## 1. Intention

L'outil est aujourd'hui écrit pour les avis de l'Anses. On le rend générique : des PDF quelconques, déposés par niveau d'accès, préparés puis exploités par la recherche exacte et la couche IA. Ce qui est propre à l'Anses devient un **profil** : un fichier de réglages, sans code à toucher.

Pourquoi : vendre et présenter un produit réutilisable plutôt qu'une démo sur un seul organisme. Le profil Anses montre comment on adapte le produit à un client (argument FDE).

## 2. Objectifs, non-objectifs, anti-objectifs

Objectifs :
- Sans profil, l'outil parle de « documents » et ne contient aucune trace de l'Anses (vocabulaire, motifs, prompt).
- Avec le profil `anses`, l'outil se comporte et s'affiche exactement comme aujourd'hui.
- Un nouveau client du même genre (PDF en français, une référence, une section de synthèse) s'adapte par un fichier de profil, sans code.

Non-objectifs : recherche par sens (embeddings), autre langue que le français, OCR, autres formats que le PDF, thème graphique, mise à jour du Space Hugging Face, évolution du registre des valeurs.

Anti-objectifs (échec même si « ça marche ») :
- le profil `anses` change un résultat de recherche, une fiche ou un texte affiché ;
- un corpus publié par la 1.1.0 (champs `saisine`, `conclusions`) n'est plus lu par le nouveau site ;
- une couche de sécurité change (droits, plafond IA, passerelle, journal) ;
- une phrase mal accordée (« dans cet note ») parce qu'elle serait fabriquée à partir d'un nom.

## 3. Contraintes

- Aucune nouvelle dépendance : profils en TOML lus par `tomllib` (bibliothèque standard).
- Un profil invalide (clé inconnue, motif regex invalide) bloque le démarrage, comme un corpus invalide.
- Français seulement. Textes de l'interface posés par `textContent`, jamais `innerHTML`.
- Commits par chemins explicites ; rien sur `main` sans accord.

## 4. Approches

- **A. Cœur générique + profils (choisie).** Rien n'est perdu ; l'adaptation à un client se montre.
- B. Tout ce qui est Anses supprimé : plus simple, mais on jette fiches et registre.
- C. Fork : deux copies à maintenir, chaque correctif à faire deux fois ; écarté. Le tag `anses-1.1.0` suffit à garder la version livrée.

## 5. Conception

### 5.1 Profils

- Choix par la variable `PROFIL` (nom d'un profil embarqué, défaut `generique`) ou `PROFIL_PATH` (fichier d'un client ; prioritaire).
- Chaque dépôt embarque `profils/generique.toml` et `profils/anses.toml`. Les deux dépôts lisent des sections différentes : pas de doublon de réglage entre eux.
- Une clé absente prend la valeur du profil `generique` ; une clé inconnue est une erreur.

### 5.2 Pipeline

Sections lues :
- `[reference]` : `motif` (regex à groupes) et `format` (ex. `{1}-SA-{2}`), `libelle` pour les avertissements. Absente : pas de référence, pas d'avertissement « introuvable ».
- `[titre]` : la règle Anses « titre seul `AVIS` puis ligne `… relatif à …` » devient `ancre = "avis"`, `marqueur = "relatif"`, `prefixe = "Avis "`. Absente : premier titre, puis premier intertitre (règle de repli actuelle).
- `[resume]` : mots des intertitres de la section à extraire (`titres`) et mots qui la font préférer (`prefere`, Anses : `["agence", "anses"]`). Générique : `titres = ["conclusion", "synthese", "resume"]`, `prefere = []`. *Mon choix :* la fin de section aussi est réglable, `fin = "majuscules"` (Anses : règle actuelle, intertitre tout en capitales ou annexe/bibliographie/mots-clés/références) ou `fin = "intertitre"` (générique : intertitre suivant, ou les mêmes mots d'annexe). Sans cela, un document générique dont les titres ne sont pas en capitales irait jusqu'au plafond de 20 000 caractères.
- `[reference].libelle` et `[resume].libelle` servent aux avertissements de qualité (« saisine introuvable », « conclusions introuvables » pour Anses ; « référence introuvable », « résumé introuvable » sinon).
- La date (première date « le 12 mars 2021 » des premières pages) reste commune.
- Le registre des valeurs ne change pas : il tourne quand le dossier `listes/` existe.

Contrat `documents.jsonl` : `saisine` devient `reference`, `conclusions` devient `summary`. `corpus.jsonl` et `valeurs.jsonl` ne changent pas.

*Mon choix, côté entrée :* le fichier de corrections `metadonnees.csv` accepte la colonne `reference` **ou** `saisine` (les fichiers déjà déposés chez l'Anses restent valides). `manifest.csv` et `fetch.py` sont l'outil de téléchargement des avis Anses du jeu de test : ils restent tels quels.

### 5.3 Site

- Mêmes renommages dans les schémas et l'API (`reference`, `summary`). Le site lit aussi un `documents.jsonl` 1.1.0 (`saisine`, `conclusions`).
- Section `[interface]` : nom de l'outil, libellés des niveaux (Public, Interne, Direction), noms des profils d'utilisateurs, exemple de recherche, et **chaque phrase visible qui nomme le type de document, entière** (« Fiche de l'avis », « Chercher dans cet avis », « dans les avis auxquels vous avez accès », « avis non intégrés »…). Jamais de phrase composée à partir d'un nom.
  - *Mon choix :* une phrase qui compte est une paire `{ un = "…", plusieurs = "…" }` avec `{n}` (et d'autres trous nommés si besoin), ex. `{ un = "{n} avis non intégré", plusieurs = "{n} avis non intégrés" }`. C'est le schéma que les clients écriront.
  - *Mon choix :* les libellés de fiche vivent aussi dans `[interface]` du site : libellé de la référence (« Saisine »), « non renseignée », titre de la synthèse (« Conclusions et recommandations ») et phrase « section non trouvée ». Le pipeline a ses propres libellés pour ses avertissements ; les deux fichiers d'un même profil restent sans réglage commun.
  - *Mon choix :* pages concernées : recherche, connexion et registre (`values.html`, pour ses textes d'en-tête et noms de profils). « Anses » comme **source d'une valeur** du registre est une donnée, pas un texte d'interface : permis. `index.html` (ancienne démo `/demo`) est hors champ.
- `GET /v1/profil` (sans connexion : la page de connexion en a besoin) renvoie la section `[interface]`, rien d'autre. Les pages remplacent leurs textes au chargement ; le HTML porte les textes génériques, lisibles si l'appel échoue.
- Section `[ia]` : phrase de refus (Anses : « Les avis fournis ne permettent pas de répondre. » ; générique : « Les documents fournis ne permettent pas de répondre. ») et domaine du prompt (Anses : « de veille scientifique et réglementaire »). Prompt `v4` = `v3` avec ces deux trous ; `REFUSAL_TEXT` vient du profil. *Mon choix :* `v4` devient la version par défaut, y compris pour Anses (elle apparaît dans l'API et le journal, pas dans la page). Au démarrage, si le prompt chargé ne contient pas la phrase de refus du profil (ex. `PROMPT_VERSION=v3` avec le profil générique), le site refuse de démarrer : sinon la détection du refus échouerait en silence.
- Le registre reste affiché seulement quand ses données existent (déjà le cas).

### 5.4 Déploiement et documentation

- `deploy/docker-compose.prod.yml` pose `PROFIL: anses` sur les deux services : l'installation Anses ne change pas. Les deux images embarquent leur dossier `profils/` ; un profil client se monte en lecture seule et se désigne par `PROFIL_PATH`.
- README : produit générique, puis « Profil Anses : exemple d'adaptation à un client ». `exploitation.md` : variables `PROFIL` et `PROFIL_PATH`, comment écrire un profil. `guide-veille.md` reste le guide du profil Anses.

## 6. Mesures d'acceptation

- Pipeline, profil `anses`, sur les avis de test : `documents.jsonl` identique à celui de `anses-1.1.0` aux renommages près ; `corpus.jsonl` identique.
- Site, profil `anses` : tous les textes visibles de la recherche et de la connexion identiques à aujourd'hui.
- Site, profil `generique` : aucune occurrence de « avis », « saisine », « Anses », « veille » dans les pages de recherche, de connexion et du registre (hors données du registre), dans `/v1/profil` et dans le prompt.
- Un `documents.jsonl` 1.1.0 est lu sans erreur.
- Toutes les suites passent ; mesures de recherche (`evals/retrieval_eval.py`) inchangées sur les 39 avis.

## 7. Laissé au constructeur

Liste exacte des phrases de `[interface]`, emplacement du chargeur de profil dans chaque dépôt, forme des tests d'égalité, ordre des tâches entre les deux dépôts.
