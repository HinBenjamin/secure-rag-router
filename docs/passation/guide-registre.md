# Registre des valeurs — guide de l'équipe réglementaire

Le registre montre, pour chaque nitrosamine, la limite d'apport acceptable (AI, en ng/jour) publiée par chaque agence, avec la source, la version de la liste et la ligne exacte d'où vient le chiffre. Il signale quand les agences ne sont pas d'accord et ce qui a changé depuis la dernière liste. Il ne calcule rien et ne devine rien.

Adresse : la même que la recherche, page **Registre des valeurs** (`/valeurs`). Même identifiant, même mot de passe.

## Déposer une liste

Copier le fichier tel qu'il a été téléchargé sur le site de l'agence, dans le dossier partagé :

| Agence | Dossier | Fichier |
|---|---|---|
| Santé Canada | `listes/sc/` | l'annexe Excel (`.xlsx`) de la page « Established acceptable intake limits for N-nitrosamines » |
| FDA | `listes/fda/` | la page « CDER Nitrosamine Impurity Acceptable Intake Limits », enregistrée en HTML (`.html`) |
| EMA | `listes/ema/` | l'annexe 1 Excel (`.xlsx`) « Acceptable intakes (AIs) established for N-nitrosamines » : https://www.ema.europa.eu/en/documents/other/appendix-1-acceptable-intakes-established-n-nitrosamines_en.xlsx |

- **Le nom commence par la date de la version**, au format AAAA-MM-JJ : `2026-09-24-fda.html`, `2026-03-11-annexe.xlsx`. C'est la date de mise à jour indiquée par l'agence, pas la date du téléchargement. Un fichier sans date est mis de côté.
- **EMA : la date du nom est celle écrite en haut du fichier** (par exemple « 01 October 2026 », donc `2026-10-01-ema.xlsx`). Si elles diffèrent, le fichier est mis de côté, avec les deux dates dans la raison.
- **Un fichier par version.** Garder les anciennes versions dans le dossier : c'est en comparant une version à la précédente que le registre trouve les changements.
- Deux fichiers de la même agence avec la même date : le second est mis de côté.
- Les listes sont publiques : tout le monde les voit, conseillers terrain compris.
- Le registre est à jour le lendemain matin (mise à jour chaque nuit à 2 h).

### Nommer la même molécule dans plusieurs listes

Le registre réunit deux lignes quand elles ont le même nom complet (majuscules, accents, espaces et tirets ignorés) ou le même numéro CAS. Il ne réunit jamais par ressemblance, ni par sigle : deux listes donnent parfois le même sigle à deux molécules.

Si une même molécule reste en deux fiches parce que les agences l'écrivent autrement, l'indiquer dans `nitrosamines.csv`, à la racine du dossier partagé :

```
nom,cas,autres_noms
N-nitrosodimethylamine,62-75-9,NDMA;Dimethylnitrosamine
```

`autres_noms` : séparés par des points-virgules. Le fichier est pris en compte la nuit suivante. Dans Excel, l'enregistrer de préférence en « CSV UTF-8 (délimité par des virgules) » (le CSV avec points-virgules d'Excel français est aussi lu). Sans les colonnes `nom`, `cas` et `autres_noms`, il est mis de côté (« liste non intégrée : nitrosamines.csv ») et les fiches restent séparées.

Quand une agence écrit deux noms dans une même case (« … aka … », « … or … »), le registre prend les deux : pas besoin de les ajouter. Les synonymes de la colonne « Synonym » de l'EMA sont pris aussi.

Exception : quand l'EMA écrit deux noms séparés par « / » (« N-nitroso-pseudoephedrine / N-nitrosoephedrine »), ce sont souvent deux molécules qui partagent une limite. Le registre fait une ligne pour chacune, sans leur donner le CAS de la case (un seul numéro pour deux molécules). Si une autre version ou une autre liste les relie, il les réunit, sauf si une liste les publie sur deux lignes (la FDA le fait pour ces deux-là).

## Lire une fiche

Chercher un nom, un sigle ou un numéro CAS. Si une seule substance correspond, sa fiche s'ouvre ; sinon, choisir dans la liste.

- **En vigueur** : une ligne par agence, avec la limite de sa dernière liste déposée. Le nom de l'agence ouvre sa page officielle. Sous le chiffre, la ligne de la liste, recopiée telle quelle.
- **⚠ sources en désaccord** : les agences ne donnent pas le même chiffre (après conversion en ng/jour). La valeur minoritaire est surlignée ; à égalité, toutes le sont.
- **non trouvée sous ce nom** : la dernière liste de cette agence ne contient pas ce nom. Elle peut donner la limite sous un synonyme (salbutamol / albuterol) : chercher l'autre nom, puis l'ajouter à `nitrosamines.csv`.
- Sous le nom de l'agence, le **médicament d'origine** : une agence peut inscrire la même nitrosamine pour plusieurs médicaments, une ligne chacun.
- **Limites provisoires** : à part, jamais comparées aux limites définitives.
- **« NMI » (EMA)** : non mutagène. L'impureté se contrôle comme une impureté ordinaire (ICH Q3A/B) : il n'y a pas de limite en ng/jour. Elle n'entre pas dans le calcul d'un désaccord, mais reste affichée à côté des chiffres des autres agences.
- **« autre structure N-nitroso » (EMA)** : la ligne vient du second onglet de l'annexe, qui couvre les structures N-nitroso autres que les nitrosamines.
- **État** de chaque chiffre :
  - « lu dans la liste officielle » : lu dans le tableau de l'agence ;
  - « à vérifier sur la source » : le registre n'a pas trouvé de nombre (par exemple « voir note ») ; lire la liste avant de citer ;
  - « case vide dans la liste » : l'agence n'a rien écrit dans la case de la limite ; lire la note de la ligne ;
  - « deux numéros CAS publiés pour ce nom » : une liste a changé le CAS de cette substance d'une version à l'autre (souvent une coquille corrigée). Le registre garde une seule fiche, rangée sous le nom ; vérifier le CAS sur la source avant de le citer.
- **Historique** : les changements d'une version à l'autre (ajout, retrait, valeur, précision, ou même limite inscrite pour un autre médicament : « substance d'origine changée »).
- **« … et … : deux lignes d'une même liste, pas réunies »** (liste des avertissements de la page) : un synonyme, un CAS ou une formule reliait deux noms qu'une agence publie sur deux lignes séparées. Le registre les garde à part, et ces noms perdent alors aussi leurs autres rapprochements (CAS, `nitrosamines.csv`) : chacun est rangé sous son seul nom. Une ligne de `nitrosamines.csv` ne peut pas réunir deux noms qu'une liste publie sur deux lignes. Si l'équipe pense que c'est une seule molécule, il faut le signaler au développeur.
- **« peut-être renommée en … : vérifier »** : une substance a disparu d'une version, et une autre est apparue le même jour, pour le même médicament et avec la même limite. C'est souvent un renommage (l'EMA a renommé une vingtaine de lignes en octobre 2026). Le registre ne réunit rien : vérifier sur la liste, et si c'est bien la même molécule, ajouter les deux noms à `nitrosamines.csv`.
- **« Liste … : version du …, il y a N jours »** : la dernière version déposée date de plus de 60 jours. Vérifier sur le site de l'agence s'il en existe une plus récente. Certaines agences ne mettent leur liste à jour que quelques fois par an : l'avertissement peut rester affiché même si la liste déposée est la plus récente.

## Ligne de mise à jour

Sous le titre : « Mise à jour du 19/12 à 02:00 · 3 changements ».

- **« 3 changements »** : les changements trouvés dans les listes déposées depuis la mise à jour précédente. Cliquer pour les voir, par agence.
- **« 1 liste non intégrée : listes/fda/… »** : un fichier n'a pas pu être lu (nom sans date, format inattendu, ou version qui a perdu plus de 10 % des lignes de la précédente, ce qui fait penser à une page mal enregistrée). L'agence garde sa version précédente. Vérifier le fichier, sinon voir avec la DSI.
- **« Registre indisponible »** : aucune liste n'a encore été publiée.

## Mise à jour du code

Le site doit être mis à jour **avant** le pipeline quand le format des fichiers du registre change (par exemple le champ `note` des changements, ajouté avec l'EMA). Le site accepte l'ancien format comme le nouveau ; l'inverse n'est pas vrai : un site trop ancien affiche « Registre indisponible ».

## Ce que le registre ne fait pas

- Il ne télécharge rien : une nouvelle version n'arrive que si quelqu'un la dépose.
- Il ne couvre pas encore la TGA (Australie).
- Il ne rapproche jamais deux noms parce qu'ils se ressemblent.
- Il ne dérive pas de limite pour une nitrosamine absente des listes.
- « Aucune valeur relevée » ne veut pas dire qu'il n'y en a pas : seulement qu'aucune liste déposée n'en donne.
