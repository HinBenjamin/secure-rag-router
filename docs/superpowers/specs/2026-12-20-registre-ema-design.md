# Registre des valeurs : l'EMA, troisième agence (design court)

Complète la spec `2026-12-19-registre-valeurs-design.md` (§6.2, ligne EMA). Validé par l'utilisateur le 2026-12-20, option 2 pour les renommages.

## Intention

L'équipe réglementaire d'un laboratoire européen compare d'abord sa limite à celle de l'EMA. Sans l'EMA, le registre compare deux agences qui ne sont pas la référence en Europe. Avec elle, 136 des 272 lignes de l'EMA rejoignent une fiche existante, et la comparaison à trois agences devient courante.

## Ce que montre le vrai fichier (4 versions étudiées)

- **Format : Excel**, et non plus PDF. L'ancienne adresse du PDF redirige vers `https://www.ema.europa.eu/en/documents/other/appendix-1-acceptable-intakes-established-n-nitrosamines_en.xlsx`. Le « lu deux fois » n'est donc pas nécessaire pour l'EMA : les valeurs sont recopiées de la liste officielle (`tableau_officiel`). La double lecture reste pour les DJA.
- **Versions étudiées** : Rev. 9 du 2025-05-15, Rev. 11 du 2025-12-01, Rev. 13 du 2026-06-01, Rev. 14 du 2026-10-01. Même forme dans les 4.
- **Deux onglets** :
  - « N-nitrosamines » : en-têtes Structure, Name, IUPAC name, SMILES, CAS RN, Synonym/ Acronym (« Synonym » avant 2026), Source, CPCA Category, AI (ng/day), Note, Publication date ;
  - « Other N-nitroso-structures » : les mêmes, sans CPCA Category.
- **En haut de chaque onglet** : la date de version (une date Excel, vers la ligne 5) et la référence (« EMA/CHMP/219920/2026/Rev. 14 »). La ligne d'en-têtes est la 19 ou la 20.
- **Limites** :
  - un nombre (entier ou 26.5) ;
  - « NMI » (19 lignes en octobre 2026) : impureté non mutagène, à contrôler selon ICH Q3A/B, sans limite en ng/jour ;
  - une case vide (1 ligne, olaparib).
- **CAS** : « NA », « NS », vide, et une fois une date (Excel a transformé le numéro).
- **Dates de publication** : une date, ou un texte (« 01 October 2026 (new) », « (updated) », « (update) », « (note updated) », « (update of AI and … ) », « 15/01/2024 »).
- **Noms** :
  - quelques cases portent deux noms séparés par « / » (« N-nitroso-pseudoephedrine/ N-nitrosoephedrine ») ;
  - une case est abîmée (« N-nitroso-desbutyldronedaron+B97:B139e »).
- **Renommages d'octobre 2026** : 19 lignes disparaissent. Le CAS en relie 4, le SMILES identique 3 autres, et 12 restent sans lien. Sur ces 12, 8 ont une ligne ajoutée le même jour avec le même médicament d'origine et la même limite.

## Objectifs, non-objectifs, anti-objectifs

- **Objectif** : l'EMA lue comme les deux autres agences : fiche, désaccords, versions, changements, mesure.
- **Non-objectifs** :
  - lire la formule chimique avec un outil spécialisé ;
  - relier l'EMA aux autres agences par la formule (elles n'en publient pas) ;
  - la TGA.
- **Anti-objectifs** :
  - fusionner deux molécules différentes (pseudoéphédrine et éphédrine) ;
  - annoncer qu'une limite a disparu alors qu'elle a été renommée, sans le signaler.

## Approches pour les renommages (choix : 2)

1. Les afficher tels quels (« retirée » + « ajoutée »), et l'équipe complète le fichier d'alias. C'est simple, mais il y a 12 fausses alertes tant que personne ne le fait.
2. **Retenue.** Même affichage, plus un avertissement sur chaque côté de la paire : « peut-être un renommage de … : vérifier ». L'avertissement est posé quand une ligne retirée et une ligne ajoutée de la même version de la même agence ont le même médicament d'origine (non vide) et la même limite. Rien n'est fusionné. Coût : 400 ng/jour est courant, donc l'avertissement peut viser une vraie nouvelle impureté. C'est pourquoi il dit « peut-être ».
3. Lire la formule chimique avec RDKit : une nouvelle dépendance, exclue par la spec.

## Décisions

- **Dépôt** : `listes/ema/<AAAA-MM-JJ>-<nom>.xlsx`, comme les autres agences. La date du nom est la date de version affichée dans le fichier ; si elles diffèrent, le fichier est mis de côté avec les deux dates dans la raison.
- **Lecteur** : `reader_ema.py`, sur le modèle de `reader_sc.py`.
  - Il lit les deux onglets et relie les colonnes par le début de leur en-tête.
  - Il cherche la ligne d'en-têtes dans les 40 premières lignes.
  - Une colonne attendue absente met le fichier de côté.
- **Valeurs** :
  - nombre → `valeur` recopiée, `unite` « ng/day » ;
  - « NMI » → `valeur` « NMI », `unite` vide, `etat` `tableau_officiel`, avec en tête de `precision` « non mutagène : contrôlée selon ICH Q3A/B, pas de limite en ng/jour ». Elle n'entre pas dans le vote des désaccords (ce n'est pas un nombre). Un passage de 1500 à NMI est un changement de valeur ;
  - case vide → `a_verifier`, raison « case vide dans la liste ».
- **Précision** : `catégorie N` (onglet 1), « autre structure N-nitroso » (onglet 2), puis la note, recopiée. Le tout est tronqué à 300 caractères. Un changement de note est donc un changement de précision.
- **Noms** :
  - une case à deux noms séparés par « / » donne **une fiche par nom**, avec la même limite. Ce ne sont pas des synonymes : ce sont deux molécules ;
  - la colonne Synonym/ Acronym est découpée sur « , » et « / ». Un élément qui contient « nitros » et fait au moins 10 caractères est un nom complet, qui peut relier deux fiches. Les autres sont des sigles, gardés pour la recherche, qui ne relient jamais.
- **Identité d'une version EMA à l'autre** : en plus du nom et du CAS, le SMILES **identique au caractère près** (espaces de bord retirés). Un SMILES porté par deux lignes d'une même version n'est pas utilisé, comme un CAS contesté. C'est le cas des cases à deux noms.
- **CAS** : seul un numéro au format CAS est gardé ; « NA », « NS », une case vide ou une date donnent un CAS vide.
- **Avertissement de renommage** : un nouveau champ `note` (200 caractères au plus) sur les changements, dans le contrat du pipeline et son miroir dans le site. Il s'affiche sous le changement, dans « Nouveautés » et dans l'historique de la fiche. S'il y a plusieurs candidats, il en cite trois au plus.
- **Site** : il connaît déjà « EMA ». Il affiche la note des changements ; « NMI » s'affiche tel quel, avec sa précision.
- **Mesure** :
  - les marques « (new) » et « (update…) » des dates servent de corrigé, comme les dates de Santé Canada. Une ligne « (new) » dont la clé existait déjà dans la version précédente compte comme un renommage relié ;
  - un agent neuf ajoute à `nitrosamines_key.jsonl` une vingtaine de valeurs EMA relevées à la main, et des paires « même molécule » ou « molécules différentes » qui touchent l'EMA, dont pseudoéphédrine / éphédrine.
- **Guide de l'équipe** : le dossier `listes/ema/`, l'adresse du fichier, le sens de « NMI », l'avertissement de renommage.

## Ce qui reste au développeur

- Les libellés exacts des marques de date et leur lecture.
- Le format exact de la note de changement, pourvu qu'elle dise « peut-être » et nomme le candidat.
- Le découpage des lignes d'en-tête vides ou fusionnées, s'il en apparaît dans une version future.
