# Conception : le registre des valeurs (phase 3)

> **Scénario fictif.** Le client (« Institut Agro-Santé ») et Claire Morel sont inventés : son rôle a été joué par une IA (Claude), pour un exercice. Aucun expert du domaine n'a validé ce travail. Les documents de l'Anses, eux, sont réels.

Date : 2026-12-19 · Suit la phase 2 (`2026-12-18-phase2-production-design.md`) · Statut : à approuver

## 1. Intention

Aujourd'hui, l'outil trouve **les pages** où un terme apparaît. Il faut encore lire chaque page pour relever le chiffre, puis le comparer à ce qu'on savait déjà.

Le registre relève **les chiffres eux-mêmes**. Il les range par substance, avec leur historique, les compare d'une source à l'autre et signale ce qui change.

Le même moteur sert deux métiers, l'un après l'autre :

| Ordre | Domaine | Chiffre | Pour qui (simulation) |
|---|---|---|---|
| 1 | **Nitrosamines** dans les médicaments | dose maximale par jour (AI, en ng/jour) fixée par l'EMA, la FDA, Santé Canada et la TGA | l'équipe réglementaire d'un laboratoire pharmaceutique |
| 2 | **Pesticides** dans les aliments | DJA, relevée dans les avis de l'ANSES et dans OpenFoodTox (EFSA) | la cellule de veille de Claire |

Pourquoi cet ordre : la pharma est le marché visé (décision du 2026-12-19). Les limites nitrosamines sont dans des tableaux officiels, donc plus faciles à relever que les DJA écrites dans des phrases. Et elles changent souvent. Faire marcher les deux domaines prouve que le moteur n'est pas taillé pour un seul cas.

La règle du projet ne change pas :
- chaque chiffre affiché renvoie à sa source ;
- l'outil dit quand il doute ;
- il n'invente jamais.

**Pourquoi c'est rare** (recherches du 2026-12-19 ; plateformes payantes, par exemple Cortellis, non vérifiées) :
- **Nitrosamines :** chaque agence publie sa liste, mais aucun outil trouvé ne met les quatre côte à côte, ne signale les désaccords et ne prévient quand l'une change. Les outils de Lhasa (Vitic, Acrostic) servent à calculer une limite pour une impureté nouvelle, pas à suivre les listes officielles.
- **DJA :** OpenFoodTox est saisi à la main et ne couvre que l'EFSA. Aucun outil trouvé ne relève les valeurs des avis de l'ANSES avec la page de chaque valeur.

## 2. Ce que montrent les sources

### 2.1 Nitrosamines (lecture des pages officielles, 2026-12-19)

| Agence | Format de la liste | Identifiants | Historique publié | Vérifié ? |
|---|---|---|---|---|
| **Santé Canada** | Excel (`appendix-1.xlsx`), aussi en tableau HTML | nom (et sigle), substance active d'origine, CAS (souvent vide), structure en image | une date par ligne (« Date most recently published ») ; version du 2026-03-11 | oui |
| **FDA** | tableaux HTML sur la page (tableau 1 : environ 230 lignes ; tableaux des limites provisoires et des valeurs propres à une substance) | nom, substance d'origine, catégorie de puissance ; structure par un lien vers une image | **table des révisions** (révision, nitrosamine, changement, date) ; tableau 1 mis à jour le 24/09/2026 | oui (nombre de lignes : non compté) |
| **TGA** (Australie) | PDF et DOCX | non vérifié | table des révisions, selon la recherche | **non** : le site refuse les lectures automatiques (403) |
| **EMA** | annexe 1 en Excel (l'ancienne adresse du PDF y redirige), deux onglets ; Rev. 14 du 2026-10-01 | nom, IUPAC, SMILES, CAS (souvent « NA »), synonymes et sigles, substance d'origine | une date de publication par ligne, avec les marques « (new) » et « (update…) » | oui (2026-12-20, 4 versions) |

Points à retenir :
- Unité commune : ng/jour.
- Les limites portent parfois une précision : « provisoire » (FDA), notes de bas de tableau, limite fondée sur une catégorie de puissance. Une limite provisoire n'est pas comparable telle quelle à une limite définitive.
- Les agences ne sont pas toujours d'accord. Pour la catégorie la plus puissante : 18 ng/jour à l'EMA, 26,5 ng/jour à la FDA.
- **Le CAS manque souvent** pour les impuretés propres à un médicament (NDSRI). Reconnaître la même nitrosamine d'une liste à l'autre est le point dur.
- La table des révisions de la FDA et les dates de Santé Canada sont des **corrigés gratuits** : on peut vérifier que l'outil détecte bien les changements que l'agence a elle-même annoncés.

### 2.2 DJA (mesure du 2026-12-19, release courante des 39 avis)

- 14 626 passages. **282 citent « DJA », dans 7 avis seulement.**
- 263 de ces passages sont du texte et 19 des tableaux. Les DJA sont donc surtout dans des phrases : « La DJA du fenpropimorphe, fixée lors de son approbation, est de 0,003 mg/kg p.c./j. »
- Une expression simple trouve 53 phrases du type « DJA … valeur unité ».
- Pièges vus dans le corpus :
  1. **Appels de note.** « (DJA 47 ) est fixée à 3 mg/kg pc/j » : 47 est une note. Autre cas : « 0,008 mg/kg p.c. 7 /j ».
  2. **« % DJA ».** Les colonnes « AJE_UB enfants (% DJA) » (Indicateurs p. 96-97) sont des pourcentages de la DJA, pas des DJA.
  3. **Deux valeurs proches pour une même substance** : benzovindiflupyr, SDHI p. 111 et p. 112.
  4. **Lignes fusionnées** : Indicateurs p. 40, tableau déjà signalé.
  5. **Valeur citée, fixée par une autre instance** : « fixée lors de son approbation ».

## 3. Objectifs, non-objectifs, anti-objectifs

**Objectifs (les deux domaines)**
- Pour une substance, afficher les chiffres **en vigueur** (le dernier de chaque source) et leur **historique**, recopiés tels quels, chacun avec un lien vers sa source.
- Marquer « à vérifier » tout chiffre dont la lecture n'est pas sûre (§5.3).
- Mettre en évidence les désaccords entre sources.
- Après chaque mise à jour, lister ce qui est nouveau ou a changé.
- Montrer l'âge de chaque source : « liste FDA : version du 2026-09-24, il y a 45 jours ».
- Garder les acquis : 0 fuite de droits, aucune connexion sortante, rien de recherché dans les journaux ni dans les adresses.

**Non-objectifs (v1)**
- Les résultats d'analyse propres au laboratoire (« votre médicament dépasse la nouvelle limite »). C'est la suite naturelle pour la pharma, mais elle demande des données internes simulées : après les deux domaines.
- Le téléchargement automatique des listes (§6.1).
- Swissmedic et les autres agences.
- ARfD, AOEL, LMR pour les pesticides.
- Le JMPR : pas de base téléchargeable.
- Un LLM, local ou externe, pour relever les chiffres.
- La reconnaissance des molécules par leur structure chimique (§6.3).
- Les alertes par e-mail, et la modification des chiffres à l'écran.

**Anti-objectifs** (échec même si « ça marche »)
- Un chiffre faux affiché **sans** « à vérifier ».
- Un chiffre rattaché à la mauvaise substance, ou deux nitrosamines différentes fusionnées.
- Une limite provisoire comparée à une limite définitive comme si c'était la même chose.
- Une liste ancienne présentée comme à jour.
- Laisser croire que le registre est exhaustif : « aucune valeur relevée » ne doit jamais se lire « il n'y en a pas ».
- Un chiffre d'une source `interne` ou `admin` déduit par un compte qui n'y a pas droit, même indirectement : par un désaccord signalé, un nombre de nouveautés ou l'ordre d'affichage.
- Une connexion sortante, quelle qu'elle soit.

## 4. Approches

**Organisation** (choisie le 2026-12-19) :

| Option | Retenue ? | Pourquoi |
|---|---|---|
| **Nitrosamines d'abord, dans le même outil, puis les DJA** | **Oui** | Réutilise connexion, droits, journal et liens vers la source. Prouve qu'un même moteur sert deux métiers. |
| Un projet pharma séparé | Non | Plus clair à présenter, mais il faut recopier la partie sécurité. |
| Remplacer les pesticides | Non | Perd l'histoire avec Claire et la preuve des deux métiers. |

**Relevé des chiffres** :

| Approche | Retenue ? | Pourquoi |
|---|---|---|
| **Lecture directe des tableaux officiels + règles strictes + double lecture, sans LLM** | **Oui** | Déterministe : un chiffre ne peut pas être inventé. Tourne sans réseau. |
| Relevé par un LLM | Non | Un modèle peut écrire un chiffre absent de la source : c'est l'erreur qui a lancé le projet. |
| Saisie à la main | Non comme voie principale | Ne passe pas à l'échelle. Gardée seulement pour l'identité des substances (§6.3, §7.4). |

## 5. Le moteur commun

### 5.1 Vue d'ensemble

| Où | Ce qui change |
|---|---|
| Pipeline (`doc-ingestion-pipeline`) | Un lecteur par source. Chaque lecteur écrit des lignes au même format. Le pipeline écrit `valeurs.jsonl` et `nouveautes.jsonl` dans chaque release, publiée en une seule fois comme le corpus. |
| Routeur (`rag_fast`) | Charge les deux fichiers (chemins `VALEURS_PATH`, `NOUVEAUTES_PATH`, comme `DOCUMENTS_PATH`), filtre par droits et sert la page `/valeurs`. Ajoute le nombre de nouveautés à la ligne de mise à jour. |

- Sans ces fichiers, `/valeurs` affiche « Registre indisponible » et le reste de l'outil fonctionne. *(choix de Claude)*
- Un déploiement a un seul domaine : le laboratoire a les nitrosamines, l'institut de Claire a les DJA. Le domaine est donné par les fichiers publiés, pas par une option de configuration. *(choix de Claude)*
- Aucune nouvelle dépendance. Les lecteurs utilisent ce qui est déjà installé :
  - openpyxl, installé avec Docling, pour les fichiers Excel ;
  - `html.parser` de la bibliothèque standard pour les pages HTML ;
  - Docling pour les PDF et les DOCX ;
  - pypdf pour la seconde lecture.

### 5.2 Le fichier `valeurs.jsonl` (contrat pipeline → routeur)

Une ligne par chiffre et par version de source. Le modèle est écrit dans `contract.py` et son miroir dans le routeur, comme `CorpusRecord`.

| Champ | Contenu |
|---|---|
| `substance` | nom tel qu'écrit dans la source |
| `cle` | clé de rapprochement (§6.3, §7.4) |
| `type` | `AI` (nitrosamines) ou `DJA` |
| `valeur`, `unite` | texte recopié tel quel (appels de note retirés) |
| `precision` | « provisoire », catégorie de puissance, note de bas de tableau : recopiée telle quelle, ou vide |
| `source` | `EMA`, `FDA`, `SC`, `TGA`, `ANSES` (avis) ou `EFSA` (OpenFoodTox) |
| `version` | date de la version de la liste, ou date de l'avis |
| `fichier`, `pages` | le fichier déposé ; les pages pour un PDF |
| `lien` | adresse officielle de la liste, si connue (le navigateur de l'utilisateur l'ouvre, pas le serveur) |
| `classification` | `public` pour les listes officielles et l'EFSA ; celle de l'avis pour l'ANSES |
| `citee` | DJA rapportée d'une autre instance (§7.2) |
| `etat` | `tableau_officiel`, `lue_deux_fois` ou `a_verifier` (§5.3) |
| `raison` | raison du doute, si `a_verifier` |
| `extrait` | la ligne du tableau ou la phrase, recopiée telle quelle |

### 5.3 L'état d'un chiffre

| État | Quand | Affiché |
|---|---|---|
| `tableau_officiel` | lu dans un fichier structuré (Excel, tableau HTML) : la cellule est recopiée, rien n'est reconstruit | « lu dans la liste officielle » |
| `lue_deux_fois` | lu dans un PDF ou un texte. pypdf relit la même page sans passer par Docling et y retrouve la même valeur, la même unité et la même substance, dans la même fenêtre de texte. Aucun signal de doute | « lu deux fois » |
| `a_verifier` | sinon | « à vérifier sur la source », avec la raison en clair |

Exemples de raison :
- « les deux lectures de la page diffèrent » ;
- « tableau à la structure douteuse » (avertissement `tableau_a_verifier` de la phase 2) ;
- « plusieurs valeurs dans la phrase » ;
- « colonne inattendue dans la liste ».

### 5.4 Versions et nouveautés

- Chaque fichier déposé est **une version** d'une source. Le pipeline garde toutes les versions déposées : c'est l'historique.
- À chaque release, il compare la dernière version de chaque source à la précédente et écrit `nouveautes.jsonl`. Une nouveauté est l'un de ces cas :
  - une substance ajoutée ;
  - une substance retirée ;
  - une valeur changée ;
  - une précision changée (par exemple « provisoire » devenu définitif).
- Au premier passage, il n'y a pas de nouveauté. Le dépôt de plusieurs versions anciennes d'un coup rejoue l'historique.
- **Le routeur ne montre que les nouveautés tirées de sources visibles par le compte, et les compte pour lui seul.**
- Une valeur EFSA ne compte comme nouveauté que pour une substance qui a déjà une valeur dans un avis visible par le compte. Sinon, chaque nouveau fichier OpenFoodTox noierait la liste. *(choix de Claude)*
- La ligne de mise à jour devient : « Mise à jour du 19/12 à 02:00 · 3 changements ». Elle mène à la liste.
- **Fichier illisible :** un fichier que son lecteur ne sait pas lire est mis de côté, comme un PDF en phase 2. C'est le cas d'une colonne attendue absente, d'un tableau introuvable ou d'un nom sans date. La ligne de mise à jour dit « 1 liste non intégrée (voir avec la DSI) ». La source garde sa dernière version lue, avec son âge affiché. Le reste est publié. *(choix de Claude : c'est le comportement existant pour les PDF)*
- **Version suspecte :** une nouvelle version qui perd plus de 10 % des lignes de la précédente est mise de côté de la même façon. Une lecture ratée ne doit pas se lire comme « 40 nitrosamines retirées ». *(choix de Claude)*

### 5.5 Désaccords

- **Affichage :** la valeur et l'unité sont toujours affichées telles qu'écrites.
- **Conversion :** la comparaison passe par une conversion interne (ng, µg, mg, g ; par jour, ou par kg de poids corporel et par jour). Une unité non reconnue n'est pas comparée, et la ligne l'indique.
- **Limites provisoires :** une limite marquée provisoire est affichée à part et n'entre pas dans le calcul du désaccord.
- **Valeurs prises en compte :** le désaccord est calculé **par compte, sur les seules valeurs qu'il voit**.
- **Marque :** « sources en désaccord » sur la substance. Chaque valeur en vigueur qui diffère des autres est mise en évidence.

### 5.6 La page `/valeurs`

Elle demande une connexion, comme `/recherche`. La substance cherchée part en POST, jamais dans l'adresse ni dans les journaux.

```
Registre · Nitrosamines                       Mise à jour du 19/12 · 3 changements

[ nitroso-varenicline       ] [Chercher]

N-nitroso-varenicline (NNV)  ·  substance d'origine : varenicline      ⚠ sources en désaccord

En vigueur
┌──────────┬──────────────┬─────────────┬───────────────┬────────────────────────────┐
│ Source   │ Limite       │ Précision   │ Version       │ État                       │
├──────────┼──────────────┼─────────────┼───────────────┼────────────────────────────┤
│ EMA      │ 37 ng/day    │             │ 2026-11 (r22) │ lu deux fois · page 31     │
│ FDA      │ 37 ng/day    │ catégorie 1 │ 2026-09-24    │ lu dans la liste officielle│
│ S. Canada│ 18 ng/day    │             │ 2026-03-11    │ lu dans la liste officielle│
│ TGA      │ —            │             │ 2026-01-29    │ non trouvée sous ce nom    │
└──────────┴──────────────┴─────────────┴───────────────┴────────────────────────────┘
Historique : FDA 2025-06-10 → 1500 ng/day · FDA 2026-03-19 → 37 ng/day   [voir tout]

Liste TGA : version du 2026-01-29, il y a 324 jours. Vérifier s'il existe une version plus récente.
```

*(Chiffres de la maquette : illustration, pas des données vérifiées.)*

- **Recherche :** la saisie, pliée (minuscules, sans accents ni ponctuation), est comparée au nom, au sigle, aux autres noms et au CAS. Si un seul résultat correspond exactement, sa fiche s'ouvre. Sinon, la page liste les substances dont le nom contient la saisie. *(choix de Claude)*
- **Liens :** chaque ligne ouvre sa source. Pour un PDF déposé, c'est la page, avec les droits vérifiés et l'accès écrit au journal (existant). Pour une liste officielle, c'est l'adresse de l'agence.
- **Âge des sources :** au-delà de 60 jours sans nouvelle version, l'âge est affiché en avertissement. *(choix de Claude)*
- **Aucun résultat :** « Aucune valeur relevée pour « … » dans les sources auxquelles vous avez accès. Cela ne veut pas dire qu'il n'y en a pas. » Pour les DJA, la phrase est suivie d'un lien vers la recherche exacte dans les avis.
- Le vocabulaire technique reste caché, comme pour la recherche : pas de « score » ni de « clé ».

## 6. Domaine 1 : les nitrosamines

### 6.1 Arrivée des listes

- **Dépôt :** quelqu'un télécharge les listes à la main sur un poste qui a internet, puis les dépose dans le dossier partagé, sous `listes/<source>/`. Le nom de chaque fichier commence par la date de la version (`2026-09-24-fda.html`). Un fichier sans date est mis de côté (§5.4). Le serveur ne télécharge rien.
- **Pourquoi à la main en v1 :**
  - le site de la TGA refuse les lectures automatiques ;
  - l'adresse de l'annexe de l'EMA change à chaque révision ;
  - un dépôt à la main garde la règle « aucune connexion sortante ».

  L'âge des listes affiché (§5.6) rappelle qu'il faut en chercher une nouvelle.
- **Historique pour la démonstration :** les versions anciennes sont prises sur les pages archivées (Wayback Machine) et déposées avec leur date. La démo rejoue ainsi de vrais changements passés.
- **Simulation :** le client est l'équipe réglementaire d'un laboratoire pharmaceutique fictif. Ses contraintes sont celles de l'institut : poste interne, pas de connexion sortante, comptes individuels.

### 6.2 Un lecteur par agence

| Agence | Lecteur | Point d'attention |
|---|---|---|
| Santé Canada | openpyxl sur `appendix-1.xlsx` | Les colonnes sont reliées par leur en-tête, pas par leur position. Les appels de note dans la colonne « AI limit (ng/day) » sont retirés de la valeur et gardés dans `precision`. |
| FDA | `html.parser` sur la page enregistrée | Les tableaux sont reconnus par leur titre (tableau 1 ; limites provisoires → `precision` « provisoire » ; valeurs propres à une substance). Les marques `#` et `**` vont dans `precision`. |
| EMA | openpyxl sur l'annexe 1 Excel | Voir le design court `2026-12-20-registre-ema-design.md` : « NMI », formule SMILES, cases à deux noms, avertissement de renommage. |
| TGA | Docling sur le DOCX (structuré) ; sinon le PDF avec double lecture | Format non vérifié. |

- Une colonne attendue qui manque fait mettre le fichier de côté (§5.4).
- **Pages archivées :** la mise en page des anciennes versions (Wayback Machine) peut différer. Le lecteur FDA doit lire les versions déposées pour la démo, ou les mettre de côté de façon visible.
- Une colonne nouvelle et inconnue est signalée dans `status.json`, sans faire échouer la nuit.

### 6.3 Reconnaître la même nitrosamine d'une liste à l'autre

- **Clé :** le nom plié, sans le sigle entre parenthèses. « N-nitroso-varenicline (NNV) » et « N-Nitroso Varenicline » donnent la même clé. Le sigle est gardé comme autre nom.
- **CAS :** s'il est connu dans une liste, il est la clé prioritaire.
- **`nitrosamines.csv`** dans le dossier partagé (colonnes `nom,cas,autres_noms`) relie les écritures que le pliage ne rapproche pas. Il est tenu par l'équipe réglementaire.
- **Rapprochements :** aucun rapprochement approximatif. Un nom inconnu reste une substance à part, et la fiche l'affiche « présente dans une seule liste ». Deux noms qui se ressemblent sans être identiques ne sont jamais fusionnés seuls.
- **Structure chimique :** les liens d'image de la FDA semblent contenir la structure encodée. Une clé par structure serait plus sûre, mais demande une bibliothèque de chimie (nouvelle dépendance). À évaluer après la mesure, si les noms posent trop de problèmes.

### 6.4 Mesure (nitrosamines)

| Critère | Cible |
|---|---|
| Changements annoncés par la FDA (table des révisions) et Santé Canada (dates des lignes), sur les versions déposées, retrouvés par l'outil | **100 %** |
| Changement signalé à tort | **0** |
| Clé de contrôle : 30 nitrosamines relevées à la main dans les quatre listes, par quelqu'un qui n'a lu ni le code ni ce document ; chiffre faux affiché sans « à vérifier » | **0** |
| Deux nitrosamines différentes fusionnées | **0** |
| Nitrosamines de la clé reconnues comme la même d'une liste à l'autre | ≥ 90 % (les autres restent à part, jamais fusionnées à tort) |

**Démonstration :** 5 nitrosamines. Pour chacune : la limite en vigueur dans chaque agence, le désaccord et le dernier changement, avec la source ouverte, en moins d'une minute.

## 7. Domaine 2 : les DJA (après les nitrosamines)

### 7.1 Sources

- Les avis du dossier partagé, lus depuis le `DoclingDocument` en cache. Il n'y a pas de seconde conversion.
- OpenFoodTox (EFSA), fichier xlsx déposé à la main dans `/srv/veille/references/`.

### 7.2 Relever une DJA dans un avis

**Phrases** (voie principale) :
- **Valeur :** un nombre suivi d'une unité de DJA reconnue. Les unités sont `g|mg|µg|ng` par `kg` de poids corporel et par jour, avec leurs variantes (`pc/j`, `p.c./j`, `p.c. /jour`). La liste des variantes est construite sur le corpus.
- **Attache à « DJA » :** la valeur suit « DJA » (ou « dose journalière admissible/acceptable ») dans la même phrase, après « est de », « est fixée à », « de » ou « : ».
- **Une seule DJA par phrase :** une phrase qui en contient deux ou plus est marquée « à vérifier ».
- **Pas d'enchaînement :** une valeur séparée de « DJA » par une autre valeur de référence (« ARfD », « AOEL ») n'est pas prise.
- **Appels de note :** un nombre collé à « DJA » ou placé au milieu de l'unité est un appel de note. Il est retiré et n'est jamais pris comme valeur.
- **Substance :**
  - un nom présent dans la même phrase ;
  - sinon, le titre de puce juste avant (« ● Fenpropimorphe ») ;
  - sinon, rien n'est relevé.
- **Découpage en phrases :** il ne coupe pas sur les points des abréviations (« p.c./j », « cf. », « n° »).

**Tableaux** (voie secondaire) :
- **Colonne :** seulement si son en-tête est une DJA, et pas un pourcentage de DJA.
- **Substance :** la première cellule de la ligne.
- **Unité :** celle de l'en-tête si la cellule n'en a pas.
- **Tableau signalé :** si le tableau porte déjà `tableau_a_verifier`, ses valeurs sont « à vérifier ».

**Valeur citée :** une phrase qui rapporte la valeur d'une autre instance (« fixée lors de son approbation », « retenue par l'EFSA ») est relevée avec `citee: true`. Elle s'affiche « valeur citée dans l'avis ». Le registre dit ce que chaque document écrit, pas qui a fixé la valeur.

**Doublons :** une même valeur répétée dans un même avis donne une seule ligne, avec toutes ses pages. *(choix de Claude)*

**Tableaux et double lecture :** la double lecture des tableaux ne contrôle pas la position de la ligne sur la page. Les tableaux de DJA sont rares, et les règles de la phase 2 ont attrapé les 4 tableaux faux sur 15. *(choix de Claude : à revoir si la mesure trouve une valeur de tableau fausse et non signalée)*

### 7.3 OpenFoodTox

- **Valeurs gardées :** seulement celles de type ADI (= DJA), avec la substance, le CAS, la valeur, l'unité, l'année et la référence de l'avis EFSA.
- **Colonnes :** leurs noms changent selon la version (2.0, 3.0). Le pipeline relie les colonnes par leur en-tête. Si l'une manque, le fichier est mis de côté (§5.4).
- **Affichage :** « Source : EFSA OpenFoodTox, avis EFSA <année> <référence> », sans page. Une ligne précise que l'EFSA ne garantit pas la base et qu'elle n'a pas de valeur réglementaire.
- **Licence :** CC BY 4.0, source citée à l'écran.

### 7.4 Identité des substances

C'est la même règle que §6.3, avec `substances.csv` (`nom,cas,autres_noms`) tenu par la cellule de Claire. Il relie les noms français et anglais (« chlorpyriphos ; chlorpyrifos »).

### 7.5 Valeur en vigueur

Pour les DJA, la valeur « en vigueur » d'une source est la plus récente : pour l'ANSES, celle de l'avis le plus récent qui donne une DJA pour cette substance ; pour l'EFSA, la plus récente d'OpenFoodTox. Toutes les autres sont dans l'historique.

### 7.6 Mesure (DJA)

| Critère | Cible |
|---|---|
| Clé de contrôle : environ 30 DJA relevées à la main dans les 7 avis, par quelqu'un qui n'a lu ni le code ni ce document, pièges du §2.2 compris | — |
| DJA fausse marquée « lue deux fois » | **0** |
| DJA rattachée à la mauvaise substance | **0** |
| DJA de la clé retrouvées | ≥ 80 % (les autres restent trouvables par la recherche) |
| Fuite (valeur, désaccord, nombre de nouveautés) vers un compte sans droit | **0**, par des tests sur les trois rôles |

## 8. Pour les deux domaines

- **Connexion sortante :** aucune (`deploy/check-offline.sh` existant).
- **Durée de la nuit depuis le cache :** reste de l'ordre de quelques minutes.
- **Tests des droits :** avec des valeurs fictives `interne` et `admin`, y compris pour les nitrosamines, où toutes les vraies listes sont publiques.

## 9. Ce qui reste au développeur

- **Ordre de travail :** moteur et lecteurs Santé Canada et FDA d'abord. Ces deux formats sont vérifiés et ont un corrigé pour les changements. Puis l'EMA et la TGA, après avoir ouvert les vrais fichiers. Puis les DJA.
- **Noms de colonnes et titres de tableaux exacts :** à relever sur les fichiers déposés.
- **Fenêtre de texte de la double lecture :** à fixer sur la clé de contrôle.
- **Expressions et variantes d'unités des DJA :** les 53 phrases trouvées le 2026-12-19 sont le point de départ.
- **Format de `nouveautes.jsonl` :** il suffit que le routeur puisse filtrer chaque ligne par droits.
- **Emplacement de `/valeurs` :** un onglet à côté de la recherche.

## 10. Questions ouvertes

- **Format TGA :** non vérifié (site fermé aux robots). Il faut l'ouvrir à la main avant d'écrire son lecteur. Le format EMA a été vérifié le 2026-12-20 : c'est un fichier Excel.
- **Licences des listes :** aucune condition de réutilisation n'est visible chez Santé Canada et la FDA. Les pages des gouvernements sont en général réutilisables, mais c'est à confirmer avant toute présentation commerciale.
- **Avis ANSES sur HAL :** licence CC BY-NC-ND (pas d'usage commercial). Un client payant devrait faire tourner l'outil sur ses propres copies.
- **Claire (simulation) :** veut-elle ARfD et AOEL juste après la DJA ?
