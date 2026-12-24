# Recherche dans les avis — guide de la cellule de veille

> **Scénario fictif.** Le client (« Institut Agro-Santé ») et Claire Morel sont inventés : son rôle a été joué par une IA (Claude), pour un exercice. Les documents de l'Anses, eux, sont réels.

> Guide du profil Anses (`PROFIL=anses`) : les textes cités ici sont ceux de ce profil.

## Se connecter

Ouvrir l'adresse donnée par la DSI, puis saisir son identifiant et son mot de passe. La session se ferme après 8 h sans activité. Après 5 erreurs, le compte est bloqué 15 minutes. En cas d'oubli ou de blocage : voir avec la DSI.

## Déposer un avis

Copier le PDF dans le dossier partagé, dans le sous-dossier qui correspond à qui peut le lire :

| Sous-dossier | Qui le voit |
|---|---|
| `public/` | tout le monde (conseillers terrain compris) |
| `interne/` | cellule de veille et direction |
| `admin/` | direction seulement |

- L'avis apparaît dans la recherche le lendemain matin (mise à jour chaque nuit à 2 h).
- Directement dans le sous-dossier, pas dans un dossier en dessous (`public/2024/` n'est pas lu) : un tel PDF compte comme « avis non intégré ».
- Un même fichier ne doit être que dans un seul sous-dossier. Deux noms qui ne diffèrent que par les majuscules, les accents ou la ponctuation (`Avis 2023.pdf` et `avis_2023.pdf`) bloquent la mise à jour : en renommer un.
- Déplacer un PDF d'un sous-dossier à l'autre change qui le voit, dès la nuit suivante.
- Supprimer un PDF le retire de la recherche, dès la nuit suivante.
- Depuis le site, la direction peut aussi glisser les PDF sur la page d'accueil (zone « Ajouter des PDF ») en choisissant qui pourra les lire ; ils arrivent dans le même sous-dossier et suivent les mêmes règles. Le niveau proposé d'office est « Direction » : un oubli cache un avis, il ne l'expose jamais.
- Si le numéro de saisine, le titre ou la date ne sont pas lus correctement, les écrire dans `metadonnees.csv` (colonnes `fichier,titre,saisine,date`, date au format AAAA-MM-JJ).

## Chercher

Taper des mots-clés : `glyphosate LMR`, un numéro CAS (`94-75-7`), un numéro de saisine (`2021-SA-0123`). Une page est trouvée si **tous** les mots sont sur la même page. Majuscules et accents ne comptent pas. Toutes les pages trouvées sont listées, par avis puis par page : aucune n'est cachée par un tri « par pertinence ».

## Lire un résultat

- Chaque résultat montre l'extrait exact de la page, mots cherchés surlignés.
- **Page N** ouvre le PDF à cette page. Le PDF fait foi.
- **Fiche de l'avis** : titre, saisine, date et conclusions.
- **Tableau à vérifier sur le PDF** : l'outil a lu un tableau dont la structure semble douteuse (colonnes fusionnées, lignes à moitié vides). L'extrait peut décaler des valeurs : lire la valeur sur le PDF avant de la citer.

## Poser une question

Si la DSI a activé les réponses générées, taper une question en phrase puis cliquer **Poser la question** (pendant l'attente : « Réponse en cours… »).

- La réponse est écrite à partir des **avis publics** seulement : « Réponse générée à partir des avis publics — vérifiez les pages citées ». Pour un chargé de veille ou la direction, la page rappelle : « Les avis internes ne sont pas utilisés pour les réponses générées. »
- Chaque phrase porte des numéros **[1]**, **[2]** : cliquer ouvre le PDF à la page citée. **Vérifier la page avant de reprendre une valeur** : le PDF fait foi, la réponse est un résumé.
- « Les avis fournis ne permettent pas de répondre. » : les avis publics ne contiennent pas la réponse. Chercher par mots-clés, ou dans les avis internes.
- **Ne jamais écrire d'information interne dans une question** : la question part chez le fournisseur du modèle.
- Le bouton est grisé pendant une recherche limitée à un avis (« Chercher dans cet avis ») : revenir à tous les avis pour poser une question.
- « Les questions sont indisponibles pour le moment ; la recherche fonctionne. » : service non activé ou en panne. La recherche par mots-clés marche toujours.

## Ligne de mise à jour

Sous le titre : « Mise à jour du 19/12 à 02:00 · 41 avis ».

- **« 1 avis non intégré : nom-du-fichier.pdf »** : un PDF déposé n'a pas pu être lu (fichier abîmé, protégé, scanné sans texte, ou mal rangé). Les autres avis sont à jour. Chacun voit le nom des fichiers des dossiers qu'il a le droit de lire ; pour les autres, et pour un fichier posé hors des trois dossiers, la ligne dit « voir avec la DSI ».
- **« Dernière mise à jour en échec »** : la mise à jour de la nuit n'a rien publié ; la recherche montre la version de la veille. Prévenir la DSI.

## Ce que l'outil ne fait pas

- Il ne lit pas les PDF scannés (images sans texte).
- Sans activation par la DSI, il ne répond pas à des questions en phrases : il trouve des pages.
- Il ne connaît que les avis déposés dans le dossier partagé.
- Il ne lit pas les en-têtes et pieds de page, et ne devine pas les abréviations : une page qui écrit « X. fastidiosa » n'est pas trouvée par `Xylella`. Chercher aussi la forme abrégée (`fastidiosa Corse`).
