# Dépôt de PDF par glisser-déposer et page d'accueil — conception courte

**Pourquoi.** Un client ajoute aujourd'hui ses PDF en les copiant dans le dossier partagé du serveur (`public/`, `interne/`, `admin/`), ce qui suppose un accès au serveur. On veut qu'une personne habilitée les dépose depuis le site, et que l'arrivée sur le site ressemble à un produit (accueil) plutôt qu'à un formulaire nu.

**Objectifs.**
- Page d'accueil = la page de recherche avant toute recherche : titre du profil, ligne de mise à jour, grand champ de recherche, « Derniers ajouts » (5 documents lisibles par l'utilisateur, cliquables vers la fiche), zone de dépôt.
- Zone de dépôt visible seulement pour le rôle `admin` (Direction) et si le dépôt est configuré. Glisser-déposer ou bouton « choisir des fichiers » (clavier). Choix du niveau : Public / Interne / Direction (libellés du profil).
- Le fichier arrive dans le dossier partagé du niveau choisi ; il devient cherchable après la mise à jour de la nuit, comme un dépôt à la main. Le site ne lance pas la préparation.

**Non-objectifs.** Pas d'indexation immédiate, pas de suppression ni de remplacement depuis le site, pas de liste persistante des dépôts en attente (le résultat s'affiche fichier par fichier pendant la session), pas d'antivirus (à voir avec la DSI du client).

**Anti-objectifs (échec même si ça marche).** Un dépôt qui rend un document lisible par un rôle qui ne devait pas le lire ; un dépôt qui bloque la mise à jour de la nuit ; un fichier à moitié écrit lu par la préparation.

**Règles.**
- `DEPOT_PATH` (racine du dossier partagé) absent = dépôt désactivé (404), zone cachée.
- Seul `admin` dépose (403 sinon). Niveau ∈ `public`, `interne`, `admin` (422 sinon).
- Nom : nom de fichier nu (ni `/`, ni `\`, ne commence pas par `.`), finit par `.pdf`, 200 caractères au plus, sans caractère de contrôle. Refus (409) si un PDF du même identifiant existe déjà dans l'un des trois niveaux : la préparation bloque sur deux noms de même identifiant (même règle `slugify` que le pipeline).
- Contenu : commence par `%PDF-` (415 sinon), 50 Mo au plus (413).
- Écriture sûre : fichier temporaire caché dans le dossier du niveau, puis lien vers le nom final (échoue si le nom existe), puis suppression du temporaire. La préparation ne voit jamais un PDF partiel.
- Journal d'accès : événement `depot`, utilisateur, rôle, `niveau/nom`, code HTTP.
- Production : le service `api` reçoit les trois dossiers de niveau en écriture (pas `listes/`), le reste reste en lecture seule.

**Approches envisagées.**
1. *Retenue* — le site écrit dans le dossier partagé, la nuit fait le reste. Peu de code, aucun changement au pipeline, même chemin qu'un dépôt à la main.
2. Le site écrit puis déclenche la préparation tout de suite : document disponible en minutes, mais le site pilote un traitement lourd (Docling) et redémarre ; rejetée pour l'instant.
3. Pas de dépôt par le site, seulement un guide de copie dans le dossier partagé : zéro risque, mais ne répond pas à la demande.

**API.**
- `GET /v1/documents?limite=5` → `{"documents": [{file, title, reference, published_at, classification}]}` lisibles par le rôle, du plus récent au plus ancien (« s.d. » en dernier).
- `POST /v1/depot?niveau=…&nom=…`, corps = octets du PDF → 201 `{"nom", "niveau"}`.
- `GET /v1/me` gagne `depot: bool` (admin et dépôt configuré).

**Laissé au constructeur.** Textes de la zone (en français, génériques : « PDF », « documents ») ; mise en forme de l'accueil dans le style existant.
