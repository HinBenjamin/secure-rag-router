# Conception : phase 2, mise en production (brique 2)

> **Scénario fictif.** Le client (« Institut Agro-Santé ») et Claire Morel sont inventés : son rôle a été joué par une IA (Claude), pour un exercice. Aucun expert du domaine n'a validé ce travail. Les documents de l'Anses, eux, sont réels.

Date : 2026-12-18 · Suit la conception v2 (`2026-12-17-doc-ingestion-pipeline-design.md`) et la démo de fin de phase 1 · Statut : à approuver

## 1. Intention

Le pilote (phase 1) prouve que la recherche exacte marche sur 8 avis. La phase 2 en fait un outil que la cellule de veille utilise seule, au quotidien, sur le poste de l'institut, sans le développeur.

Elle reste un exercice de FDE : livrer chez le client, sous ses contraintes de sécurité, puis passer la main.

Demandes exprimées à la démo du 2026-12-18 :

| # | Demande | De qui |
|---|---|---|
| D1 | Tous les avis depuis 2019 (une quarantaine), pris dans le dossier partagé ; un avis ajouté apparaît sans intervention du développeur | Claire |
| D2 | Tableaux fiables : une ligne fusionnée, c'est une valeur fausse dans une note à la direction | Claire |
| D3 | Comptes individuels ; savoir qui a ouvert quel PDF interne | Marc (DSI) |
| D4 | Tourne sur le poste de l'institut, sans aucune connexion sortante | Marc (DSI) |

Le changement d'exigence de la phase 2 reste volontairement absent de ce document (simulation).

## 2. Objectifs, non-objectifs, anti-objectifs

**Objectifs**
- Les ~40 avis du dossier partagé sont cherchables. Un PDF déposé le soir est cherchable le lendemain matin. Un PDF retiré disparaît.
- Chaque tableau mal extrait est soit corrigé, soit signalé « Tableau à vérifier sur le PDF ». Mesuré sur 15 tableaux vérifiés à la main.
- Chaque utilisateur a son compte. Le journal dit qui a ouvert quelle fiche ou quel PDF, et quand.
- L'outil tourne dans Docker sur le poste. Le pipeline n'a aucun accès réseau.
- Les acquis de la phase 1 tiennent : exhaustivité 100 % sur les questions « mot-clé », 0 fuite de droits.
- Un collègue peut reprendre l'outil grâce à la passation.

**Non-objectifs**
- Qdrant ou toute recherche par le sens : les mesures de la phase 1 ne le justifient pas.
- Un LLM local : le chemin LLM reste coupé en production.
- L'annuaire de l'institut (Active Directory), l'OCR, les synonymes et noms commerciaux.

**Anti-objectifs** (échec même si « ça marche »)
- Une connexion sortante, quelle qu'elle soit.
- Un PDF interne lisible par un compte d'un niveau inférieur.
- Une valeur de tableau fausse affichée sans avertissement.
- Le texte d'une recherche écrit dans un journal ou dans une adresse.
- Une mise à jour nocturne qui échoue sans que personne le voie.

## 3. Contraintes

- Tout ce que dit la conception v2 reste valable : droits partout, refus = 404 identique à « inconnu », recherche en POST, pas de texte de recherche dans les journaux, `LLM_MAX_CLASSIFICATION`.
- Les notes internes ne quittent jamais le poste : le PDF est traité sur place.
- Aucune nouvelle dépendance si la bibliothèque standard suffit (mots de passe : `hashlib.scrypt`).
- Jamais `torch.load(weights_only=False)` ; jamais d'identité de navigateur pour télécharger.
- Volume : ~40 avis, 4 utilisateurs, 1 poste. Un seul processus pour le routeur.
- **Le corpus de la simulation** (téléchargé le 2026-12-18) : **39 avis, 4 525 pages**, dans `data/inbox/` du dépôt pipeline (36 `public`, 2 `interne`, 1 `admin`).
  - les 8 avis du pilote, y compris les 4 d'avant 2019 ;
  - 31 avis pris sur HAL (anses.hal.science), l'archive ouverte où l'ANSES dépose ses avis, sous licence CC BY-NC-ND. La liste est dans `sources-hal.csv`.
  - Aucun PDF scanné : les pages presque vides sont des couvertures.
- **Le poste** (réponses de Marc, simulation) : un petit serveur Linux (Ubuntu 24.04, x86-64, 32 Go de mémoire) dans la salle de la DSI, allumé en permanence. Le dossier partagé est un partage réseau déjà monté sur ce serveur (`/srv/veille`). Les 4 utilisateurs ouvrent l'outil depuis leur propre PC, sur le réseau interne. La DSI fournit un certificat interne pour le HTTPS.

## 4. Approches retenues

Choix proposés par Claude, acceptés par le développeur le 2026-12-18.

| Demande | Retenu | Écarté, et pourquoi |
|---|---|---|
| D1 mise à jour | **Tâche planifiée chaque nuit** ; le cache par empreinte rend déjà le pipeline incrémental | Surveiller le dossier en continu : nouvelle dépendance, peu fiable sur un partage réseau |
| D2 tableaux | **Mode « précis » de Docling + signalement des tableaux douteux**, mesurés sur 15 tableaux | Mode précis seul : sans garantie, erreurs restantes invisibles. Signalement seul : ne corrige rien |
| D3 comptes | **Comptes locaux, page de connexion, journal d'accès** | Active Directory : impossible à tester sans leur infrastructure |
| D4 livraison | **Deux conteneurs (routeur, pipeline), modèles intégrés à l'image, pipeline sans réseau** | Traiter les PDF ailleurs puis copier : les notes internes sortiraient de l'institut |

## 5. Conception

### 5.1 D1 : le dossier partagé et la mise à jour nocturne (dépôt pipeline)

**Entrée.** `ingest build --inbox <dossier>` lit `<dossier>/public/*.pdf`, `<dossier>/interne/*.pdf`, `<dossier>/admin/*.pdf`.
- Le niveau d'accès est celui du sous-dossier. Marc gère déjà les droits de ces dossiers.
- Un fichier hors de ces trois sous-dossiers est ignoré et signalé.
- Deux PDF de même nom dans deux sous-dossiers : erreur bloquante (le nom sert d'identifiant).
- Le mode `--manifest` et la commande `fetch` restent, mais seulement sur la machine du développeur. En production, seule la boîte de dépôt est lue : un avis public récupéré sur le web est déposé à la main dans `public/`. *(choix de Claude)*

**Métadonnées.**
- Titre : premier `TitleItem` de Docling, sinon premier titre de section, sinon le nom du fichier.
- Saisine : motif `\d{4}\s*-\s*SA\s*-\s*\d{4}` dans les 3 premières pages ; le numéro peut être coupé par un retour à la ligne (« 2018-SA-↵0214 »). Mesuré sur le corpus : environ 10 avis sur 39 n'ont pas de numéro lisible en première page, d'où `metadonnees.csv`.
- Date : la date de signature de l'avis en première page (« Maisons-Alfort, le 17 novembre 2023 »), convertie en `AAAA-MM-JJ`.
- Un champ introuvable reste vide et devient un avertissement du rapport qualité.
- Un fichier facultatif `<dossier>/metadonnees.csv` (`fichier,titre,saisine,date`) corrige à la main un champ mal lu. Il l'emporte sur l'extraction.

**Le niveau d'accès n'est jamais mis en cache.** Le cache Docling ne contient que la conversion du PDF. Déplacer un PDF de `interne/` vers `public/` change son niveau à la nuit suivante, sans reconvertir.

**Publication.** Le pipeline écrit dans `published/` : `corpus.jsonl`, `documents.jsonl`, `status.json`, et une copie à plat des PDF retenus, `pdf/<nom>.pdf`. Le routeur ne lit que `published/`, jamais la boîte de dépôt.
- Les fichiers sont écrits dans un dossier temporaire puis échangés d'un coup, par renommage. Un plantage en cours de route laisse la version précédente intacte. C'était le point mineur M8 de la revue ; il devient obligatoire, car personne ne surveille la nuit.
- Si le contrôle qualité bloque, rien n'est publié (règle de la phase 1). `status.json` le dit quand même.
- Un PDF qui échoue seul est écarté. Les autres sont publiés, et `status.json` le nomme. On remplace la règle « un PDF cassé bloque tout » de la phase 1 : sans surveillance, un seul fichier corrompu priverait l'équipe de tous les nouveaux avis.

**Cache Docling.**
- Clé = empreinte du PDF + version de Docling + options de conversion. Changer d'options ou de version reconvertit.
- On ne met en cache qu'une conversion au statut `SUCCESS`.
- L'écriture est atomique. Points M7 de la revue, obligatoires désormais.

**`status.json`** : date de la mise à jour, nombre d'avis publiés, liste des fichiers écartés avec la raison, nombre d'avertissements. La page `/recherche` affiche une ligne : « Mise à jour du 19/12 à 02:00 · 41 avis · 1 avis non intégré (voir avec Marc) ». Le nom du fichier écarté n'est montré qu'aux comptes `admin`. Marc, qui exploite le serveur sans compte `admin`, lit `status.json` directement sur le serveur : pas besoin d'un second type de droit. *(choix de Claude)*

**Planification.** Sur le serveur, un minuteur systemd (ou `cron`) lance chaque nuit :
`docker compose run --rm ingest`, puis `docker compose restart api`.
Le routeur recharge le corpus au démarrage, comme aujourd'hui. La coupure dure quelques secondes, la nuit.

### 5.2 D2 : tableaux fiables (dépôt pipeline + routeur)

**Jeu de vérification.** `eval/tables.jsonl` : 15 tableaux pris dans au moins 5 avis, dont le tableau de la page 40 de l'avis « indicateurs » (lignes fusionnées en phase 1). Les 15 tableaux sont répartis en deux groupes : 5 pour régler l'heuristique, 10 pour la noter, jamais l'inverse. *(choix de Claude)* Pour chacun, 3 à 5 cellules attendues `{file, page, ligne, colonne, valeur}`, lues sur le rendu du PDF, pas dans le texte extrait.
- Mesure : part des cellules exactes, et part des tableaux faux non signalés, avec le mode actuel puis le mode précis.
- Script `eval/tables_eval.py` dans le dépôt pipeline.

**Mode précis.** `PdfPipelineOptions.table_structure_options.mode = TableFormerMode.ACCURATE`. On mesure aussi le temps de conversion. Ordre de grandeur : le pilote demandait 45 minutes pour 1 407 pages en mode normal ; le premier passage des 4 525 pages prendra donc plusieurs heures. Il se lance une fois, la nuit ou le week-end ; ensuite, seuls les nouveaux avis sont convertis.

**Signalement.** Un tableau est « douteux » si une heuristique le désigne. Point de départ, à régler sur le jeu de 15 tableaux :
- une cellule contient au moins deux nombres séparés par une espace, alors que sa colonne n'a ailleurs qu'un nombre par cellule ;
- ou plus de la moitié des cellules d'une ligne sont vides.

But : aucun tableau faux non signalé dans les 10 tableaux de notation, et le moins possible de fausses alertes.

**Contrat.** `Document` (routeur) et `CorpusRecord` (pipeline) gagnent un champ facultatif `warning: str | None`, au plus 200 caractères. La valeur `"tableau_a_verifier"` est la seule utilisée. Les anciens corpus, sans ce champ, restent lisibles.

**Affichage.** Sur `/recherche`, un résultat de tableau douteux porte la mention « Tableau à vérifier sur le PDF », à côté du lien vers la page.

### 5.3 D3 : comptes et journal d'accès (routeur)

**Comptes.** `data/users.json` contient pour chaque compte : `user_id`, `display_name`, `role`, et `password_hash` (scrypt, sel aléatoire). Le champ `api_key` reste possible, pour les tests et l'évaluation. Il est absent des comptes de production.

**Gestion des comptes.** `python -m src.core.accounts add|disable|reset <user_id> --role <role> --name "<nom>"`. Le mot de passe est demandé au clavier, jamais en argument. Marc lance cette commande dans le conteneur.

**Connexion.**
- `GET /connexion` affiche le formulaire ; `POST /connexion` vérifie le mot de passe.
- En cas de succès : un identifiant de session aléatoire (`secrets.token_urlsafe(32)`) gardé en mémoire, et un cookie `HttpOnly`, `SameSite=Strict`, `Secure` quand le site est servi en HTTPS.
- Une session expire après 8 h d'inactivité. Un redémarrage déconnecte tout le monde, ce qui est acceptable la nuit.
- Après 5 échecs pour un même compte, le compte est bloqué 15 minutes (en mémoire). Le message d'erreur est le même pour un compte inconnu et un mauvais mot de passe.
- `POST /deconnexion` supprime la session.

**Identité.** `get_identity` accepte la session, ou à défaut l'en-tête `X-API-Key`. Sans l'une ni l'autre : 401 pour l'API ; redirection vers `/connexion` pour `/recherche`.

**Page `/recherche`.** Le choix de profil disparaît. On affiche « Connecté : Claire Morel (Chargé de veille) · Déconnexion ». Les clés de démo disparaissent du JavaScript.

**Journal d'accès.** `logs/access.jsonl`, une ligne JSON par événement : `time`, `user_id`, `role`, `event` (`login_ok`, `login_failed`, `logout`, `fiche`, `pdf`), `file` (fiche et PDF), `status` (200 ou 404).
- Jamais le texte d'une recherche, jamais un mot de passe.
- Un 404 sur un document refusé est journalisé : Marc voit les tentatives.
- Durée de conservation : décidée par Marc. Par défaut, le fichier grossit sans rotation ; la passation dit comment l'archiver.

### 5.4 D4 : livraison hors ligne (les deux dépôts)

**`docker-compose.yml` de production**, livré dans le dépôt routeur :
- **`api`** : le routeur. Volumes en lecture seule : `published/`, `data/users.json`. Volume en écriture : `logs/`. Sans clé LLM, il utilise `UnconfiguredGateway`, donc aucun appel sortant.
- **`ingest`** : le pipeline, lancé à la demande (`run --rm`). `network_mode: none`. Volumes : la boîte de dépôt en lecture seule, le cache, `published/` en écriture.

**Image du pipeline.**
- Construite pour `linux/amd64` (`docker buildx --platform linux/amd64`), car le développeur travaille sur un Mac à puce ARM. Le test hors ligne tourne sur cette image-là.
- PyTorch version CPU, pour limiter la taille de l'image.
- Les modèles Docling sont téléchargés au moment de la construction de l'image (sur une machine qui a internet), puis utilisés hors ligne (`HF_HUB_OFFLINE=1`, `artifacts_path`).
- L'image est construite chez le développeur, exportée (`docker save`), puis chargée sur le poste (`docker load`). Le poste n'a jamais besoin d'internet.

**Preuve hors ligne.** Un test de livraison lance `ingest` sans réseau sur un dossier contenant 2 PDF, et vérifie que le corpus est produit. Premier test à écrire : si les modèles ne tournent pas hors ligne, tout le reste de D4 change.

**HTTPS.** Le site est servi en HTTPS avec le certificat interne de la DSI (fichiers montés dans `api`, passés à uvicorn). Le cookie de session est donc `Secure`. En développement, sans certificat, le port n'est ouvert que sur `127.0.0.1`.

### 5.5 Passation

- `docs/passation/exploitation.md` (pour Marc) : installer, charger les images, créer un compte, planifier la nuit, lire `status.json` et le journal, restaurer une version précédente, mettre à jour Docling.
- `docs/passation/guide-veille.md` (pour Claire et son équipe, 1 page) : déposer un avis, chercher, lire un résultat, que faire devant « Tableau à vérifier ».
- `RESULTS.md` mis à jour avec les mesures de la phase 2.

### 5.6 Mesures de fin de phase

| Mesure | Cible |
|---|---|
| Exhaustivité et précision des questions « mot-clé » | 100 % |
| Fuites de droits (questions RBAC + tests) | 0 |
| Tableaux faux non signalés (10 tableaux de notation) | 0 |
| Cellules exactes (jeu de 15) | mesurée, avant/après mode précis |
| Conversion des ~40 avis sans réseau | réussie |
| Mise à jour nocturne depuis le cache | mesurée |

Le jeu de questions passe de 21 à environ 30, avec des questions sur les nouveaux avis. Au moins 3 questions sont choisies pour piéger l'outil, comme `motcle-06`. Claude écrit les clés (cellules et questions), à la demande du développeur ; les questions pièges sont écrites par un agent neuf qui n'a pas vu le code, pour éviter les angles morts de la phase 1. *(choix de Claude)*

## 6. Ordre de réalisation (2 à 3 semaines)

1. D1 : boîte de dépôt, métadonnées, publication atomique, cache sûr, `status.json`.
2. D2 : jeu de 15 tableaux, mesure, mode précis, signalement, contrat `warning`.
3. D3 : comptes, connexion, journal.
4. D4 : images, composition, preuve hors ligne. Le test hors ligne des modèles Docling est fait dès le début de D1, car il peut tout remettre en cause.
5. Passation, mesures finales, démo finale.

## 7. Laissé au constructeur

- Les noms internes, le découpage en fonctions, la forme exacte de `status.json`.
- Le réglage de l'heuristique des tableaux douteux, tant que la cible de la section 5.6 est tenue.
- La formulation des textes d'interface, tant qu'ils restent en français, sans jargon.

## 8. Points mineurs de la revue phase 1

Deviennent obligatoires : M7 (cache Docling) et M8 (publication atomique), voir 5.1. M4 disparaît en partie : le profil ne change plus en cours de session. Les autres restent reportés.
