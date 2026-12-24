# Cadrage — Recherche documentaire, Institut Agro-Santé

> **Scénario fictif.** Le client (« Institut Agro-Santé ») et Claire Morel sont inventés : son rôle a été joué par une IA (Claude), pour un exercice. Aucun expert du domaine n'a validé ce travail. Les documents de l'Anses, eux, sont réels.

Version : 1.0 · Date : 2026-12-17 · Validé par : Claire Morel (personnage fictif), le 2026-12-17, avec deux précisions (intégrées ci-dessous)

## 1. Le besoin

La cellule de veille réglementaire (4 personnes) passe 20 à 30 minutes à retrouver une valeur (DJA, ARfD, limite de résidus) dans les avis ANSES, puis à vérifier sa source. Un premier essai de chatbot a donné une valeur fausse sans source. Depuis, la direction exige que chaque résultat soit vérifiable.

## 2. Construire ou utiliser un outil existant ?

**Décision : construire.** Un outil grand public comme NotebookLM conviendrait pour les avis publics seuls, mais il est exclu ici :
- les notes internes ne doivent jamais quitter l'institut ;
- les droits diffèrent selon les utilisateurs (veilleurs, direction, et plus tard les conseillers terrain) ;
- la recherche d'un terme rare doit être exhaustive et vérifiable, ce qu'un assistant conversationnel ne garantit pas.

NotebookLM sert de point de comparaison sur les avis publics.

## 3. Ce que fait l'outil

### 3.1 Recherche par mot-clé (cœur de l'outil)

L'utilisateur tape un ou plusieurs termes : nom de molécule, numéro CAS, numéro de saisine, nom de résidu. L'outil liste **toutes** les pages des avis autorisés où le terme apparaît, pas seulement les meilleures. Avec plusieurs termes, une page doit les contenir **tous** (« glyphosate LMR » = les deux termes sur la même page).
- La recherche ignore la casse et les accents, mais garde les termes composés et chiffrés entiers (`2,4-D`, `1071-83-6`, `0,05`).
- La recherche est exacte : pas de LLM, donc pas d'invention possible.

### 3.2 Affichage d'un résultat

Pour chaque page trouvée :
- le titre de l'avis, son numéro de saisine et sa date ;
- le numéro de page, avec un lien qui ouvre le PDF à cette page ;
- l'extrait autour du terme, **recopié tel quel**, avec le terme surligné. Les valeurs y apparaissent avec leur unité d'origine, sans reformulation.

Aucun jargon technique à l'écran (pas de « score de pertinence »).

### 3.3 Fiche d'un avis

Le titre, le numéro de saisine, la date, le niveau d'accès, et la section « Conclusions et recommandations » **extraite telle quelle** (aucun résumé généré), plus le lien vers le PDF.

### 3.4 Quand rien n'est trouvé

L'outil affiche : « Aucun résultat pour « … » dans les avis auxquels vous avez accès. » Il suggère de vérifier l'orthographe ou d'essayer un autre nom (nom commercial, numéro CAS). Il ne devine jamais.

## 4. Droits d'accès et confidentialité

| Rôle | Qui | Voit |
|---|---|---|
| public | conseillers terrain (plus tard) | avis publics |
| interne | cellule de veille | avis publics et notes de veille internes |
| admin | direction | tout, y compris les notes pour la direction |

- Le filtrage par rôle s'applique avant la recherche, à la fiche d'un avis et à l'ouverture du PDF : un lien vers un document non autorisé est refusé côté serveur.
- **LLM** : aucun passage `interne` ou `admin` n'est jamais envoyé à un LLM externe. Pendant le pilote, une éventuelle réponse rédigée par un LLM ne s'appuie que sur des avis publics.
- Les journaux ne contiennent jamais le texte des questions ni celui des documents.

## 5. Périmètre du pilote

- Sujet : les résidus de pesticides dans l'alimentation.
- Documents : 8 avis ANSES récents (de 2019 à aujourd'hui) avec des tableaux de valeurs, listés dans `manifest.csv`. Parmi eux, 2 sont classés `interne` et 1 `admin`, par simulation.
- Utilisateurs : Claire et les 3 chargés de veille (`interne`), la direction (`admin`).
- Métadonnées par avis : titre, numéro de saisine, date, niveau d'accès.

## 6. Critères de succès

Mesurés sur une vingtaine de vraies questions fournies par l'équipe de Claire :
1. **Aucune réponse fausse donnée avec assurance.**
2. **Exhaustivité :** pour un terme rare, 100 % des pages qui le contiennent sont trouvées.
3. **La bonne page dans au moins 9 cas sur 10** pour les questions sur une valeur.
4. **Aucune fuite :** aucun document montré à un rôle qui n'y a pas droit, et aucun passage non public envoyé à un service externe.
5. **Du temps gagné :** retrouver et vérifier une valeur en moins de 3 minutes (mesuré pendant la démo sur 5 questions).

## 7. Hors périmètre

- Les auteurs des avis : non utiles à l'équipe, qui travaille par numéro de saisine.
- Le lien avec un « projet en cours » : besoin non exprimé.
- Les résumés générés par un LLM.
- L'ouverture aux conseillers terrain.
- L'hébergement définitif (à voir avec la DSI).
- Les documents scannés (OCR) et l'ajout automatique des nouveaux avis.

## 8. Changements par rapport à la conception initiale

Référence : `docs/superpowers/specs/2026-12-17-doc-ingestion-pipeline-design.md`.
- **Le cœur devient la recherche exacte par mot-clé**, sans LLM, au lieu d'un assistant question-réponse.
- **Le découpage en mots du BM25 change** : garder `2,4-D`, les numéros CAS et les décimales entiers.
- **Toutes les pages qui correspondent** sont renvoyées (pagination), pas seulement les 4 ou 8 premières.
- **Le LLM est restreint** aux documents publics, ou désactivé.
- **Nouveau** : servir les PDF avec contrôle des droits, la fiche d'un avis, et les métadonnées numéro de saisine et date.
- **La phase 2 (recherche hybride avec Qdrant)** n'est plus acquise : elle doit être justifiée par les mesures.

## 9. Questions ouvertes

- **DSI (réponse du 2026-12-17) :** pour le pilote, tout tourne sur un poste de l'institut, sans aucun appel externe dès qu'un document interne est concerné. Serveur définitif : à rediscuter après la démo.
- **DSI (ouvert) :** un LLM local est-il envisageable ?
- **Notes internes :** sous quel format arrivent-elles (PDF, Word ?) et qui les ajoute ?
- **Mises à jour :** à quelle fréquence arrivent les nouveaux avis, et qui tient le manifeste à jour ?
