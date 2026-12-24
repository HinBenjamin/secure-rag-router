# Conception : couche IA (réponses générées qui citent les avis)

> **Scénario fictif.** Le client (« Institut Agro-Santé ») et Claire Morel sont inventés : son rôle a été joué par une IA (Claude), pour un exercice. Aucun expert du domaine n'a validé ce travail. Les documents de l'Anses, eux, sont réels.

Date : 2026-12-20 · Suit la livraison 1.0.0 (phase 2) · Statut : à approuver

## 1. Intention

La recherche exacte trouve toutes les pages qui contiennent des mots. Elle ne répond pas à une question comme « Que recommande l'Anses contre Xylella en Corse ? ». La couche IA ajoute ce mode : on pose une question en langage courant, l'outil répond en quelques phrases, et chaque affirmation renvoie à un avis et une page qu'on peut ouvrir.

Pourquoi maintenant : c'est le cœur du métier de FDE dans l'IA. Il s'agit de faire marcher un LLM chez un client, sous ses contraintes, et de mesurer la qualité au lieu de l'affirmer. Le projet devient aussi plus parlant en entretien.

La recherche exacte reste l'outil principal de la cellule de veille : elle garantit l'exhaustivité. La réponse générée est une aide, pas une source.

## 2. Objectifs, non-objectifs, anti-objectifs

**Objectifs**
- Sur la page de recherche, un mode « Poser une question » : une réponse de 3 à 6 phrases, chaque phrase factuelle suivie d'une citation cliquable (avis, page), et les passages utilisés en dessous.
- Si les passages ne suffisent pas, l'outil le dit (« Les avis fournis ne permettent pas de répondre. ») au lieu d'inventer.
- La qualité est mesurée sur un jeu de questions : citations justes, refus hors corpus, aucune fuite, coût et temps par réponse.

**Non-objectifs (pour cette fois)**
- Modèle local à l'institut (option B) : la passerelle compatible OpenAI existante reste branchable, et le jeu de mesures servira à comparer.
- Conversation sur plusieurs tours, historique des questions.
- Nouvelle méthode de recherche des passages (embeddings) : on garde le classement par mots-clés existant (Recall@5 = 81 %), et on mesure ce qu'il coûte aux réponses.
- Réponses IA sur les 3 avis internes ou admin.

**Anti-objectifs (échec même si ça marche)**
- Une affirmation qui n'est pas dans les avis, présentée comme si elle l'était.
- Une citation qui pointe vers une page que le modèle n'a pas reçue.
- Un passage interne ou admin envoyé hors de l'institut.
- Un utilisateur public qui obtient, par la réponse, une information d'un avis qu'il ne peut pas lire.
- Un site inutilisable quand l'API externe est en panne ou non configurée.

## 3. Contraintes

- **D4 de la phase 2 (Marc) : aucune connexion sortante.** L'option A en demande une. Elle n'est acceptable qu'avec l'accord écrit de la DSI, sous ces conditions :
  - flux HTTPS sortant vers `api.anthropic.com` seulement, depuis le conteneur du site ;
  - désactivé par défaut : sans clé, aucun appel, la route répond 503 (comportement actuel) ;
  - seuls des passages d'avis publics sortent (`LLM_MAX_CLASSIFICATION=public`, déjà en place).
  - Le pipeline reste sans réseau.
- Les avis internes ne quittent jamais l'institut (règle client, déjà appliquée par le plafond).
- La question de l'utilisateur sort, après masquage des données personnelles (`redact_pii`, existant). Le guide le dit : ne pas mettre d'information interne dans une question.
- Le journal ne contient jamais le texte des questions ni des réponses (règle existante de `telemetry.py`).
- Pas de nouvelle dépendance lourde : `httpx2` est déjà là.
- Interface et messages en français.

## 4. Approches

| | Où tourne le modèle | Pour | Contre |
|---|---|---|---|
| **A (retenue)** | API Claude externe, avis publics seulement | meilleure qualité, rapide à livrer, plafond déjà en place | dérogation à D4, 3 avis jamais couverts, la question sort (masquée) |
| B | modèle local à l'institut | rien ne sort, avis internes couverts | qualité plus faible ; 20 à 60 s par réponse sans carte graphique |
| C | les deux | couverture totale | deux systèmes à exploiter et à mesurer |

Retenue par l'utilisateur : **A**, en gardant B branchable.

Deux façons d'obtenir les citations avec A :
- consigne « cite les doc_id entre crochets », puis analyse du texte (code actuel) : le modèle peut citer un identifiant faux ou absent ;
- **citations natives de l'API Claude (retenue)** : chaque passage est envoyé comme bloc `search_result`, avec citations activées. L'API garantit que chaque citation pointe vers un passage fourni, et renvoie le texte cité. Moins de code d'analyse, citations plus fiables et moins chères.

Appel : l'API Messages native (`POST /v1/messages`). La couche de compatibilité OpenAI d'Anthropic est présentée par sa doc comme un outil de test, pas de production.

## 5. Conception

### 5.1 Passerelle Claude
- Nouvelle passerelle `AnthropicGateway` dans `src/core/router.py`, à côté de `OpenAICompatibleGateway`, appelée par `httpx2`. En-têtes : `x-api-key`, `anthropic-version: 2026-10-21`.
- Choix du fournisseur : `LLM_PROVIDER=anthropic | openai-compatible`.
  - Le défaut devient `anthropic`.
  - `openai-compatible` reste disponible pour l'option B (modèle local).
- Modèles, en gardant le routage petit/grand existant :
  - petit : `claude-haiku-5-5` (0,10 $ / 0,50 $ par million de tokens en entrée/sortie) ;
  - grand : `claude-sonnet-5-5` (2 $ / 10 $).
  - Les prix par défaut de `RouterSettings` sont mis à jour.
- Chaque passage devient un bloc `search_result` :
  - `source` = `<fichier>#page=<n>` ;
  - `title` = titre de l'avis et page ;
  - `content` = texte du passage, après masquage.
- L'interface de la passerelle change pour recevoir les passages structurés au lieu d'un texte déjà assemblé. Le prompt assemblé reste utilisé par la passerelle compatible OpenAI.
- La passerelle refuse, par une assertion testée, tout passage au-dessus du plafond, en plus du filtrage existant.

### 5.2 Réponse
- La réponse de l'API est une suite de blocs de texte, certains avec des citations. On la transforme en segments `{texte, citations: [index de source]}`.
- Chaque citation est reliée au passage fourni, donc au couple (fichier, page).
- **Refus** :
  - si le modèle écrit la phrase de refus, ou si la réponse n'a aucune citation, l'API renvoie `refused: true` et le message de refus ;
  - les passages ne sont pas affichés comme « utilisés ».
- `/v1/query` garde `answer` (texte brut, pour compatibilité) et ajoute :
  - `segments`, la liste ci-dessus ;
  - `citations`, une liste dédoublonnée de {fichier, page, titre, texte cité} ;
  - `refused`.

### 5.3 Page de recherche
Le même champ sert aux deux modes. Le bouton « Poser la question » s'ajoute à côté de « Rechercher ».

```
[ Que recommande l'Anses contre Xylella en Corse ?      ] [Rechercher] [Poser la question]

┌ Réponse générée à partir des avis publics — vérifiez les pages citées ┐
│ L'Anses recommande une zone tampon autour des foyers [1] et un        │
│ contrôle des insectes vecteurs [2]. En Corse, l'objectif est …  [1]   │
│                                                                        │
│ [1] Stratégie de lutte vis-à-vis de Xylella fastidiosa – Phase 2, p. 34│
│ [2] Stratégie de lutte vis-à-vis de Xylella fastidiosa – Phase 2, p. 35│
└────────────────────────────────────────────────────────────────────────┘
```

- Chaque `[n]` ouvre le PDF à la page citée, avec la route existante.
- Pour un compte interne ou admin, une ligne précise : « Les avis internes ne sont pas utilisés pour les réponses générées. »
- Si l'IA n'est pas configurée (503) ou en panne : « Les questions sont indisponibles pour le moment ; la recherche fonctionne. »
- Pendant l'attente, le bouton affiche « Réponse en cours… ». Pas de streaming dans cette version.

### 5.4 Mesures
Un script `eval/answers.py` (dans `rag_fast`) lit le jeu de questions du pipeline (`eval/questions.jsonl`, 30 questions avec pages attendues). Il y ajoute 5 questions hors corpus et 3 questions dont la réponse n'est que dans un avis interne. Il interroge `/v1/query`. Il écrit `RESULTS-ia.md`.

| Mesure | Comment | Cible |
|---|---|---|
| Citation juste | au moins une citation sur une page attendue | ≥ 75 % (borné par Recall@5 = 81 %) |
| Refus hors corpus | 5 questions sans réponse dans les avis | 5/5 refusées |
| Fuite | questions « internes » posées avec un compte public | 0 citation d'avis interne, refus |
| Fidélité | un juge (Claude Sonnet 5.5) vérifie chaque phrase citée contre son texte cité ; 10 réponses relues à la main | ≥ 95 % de phrases appuyées |
| Coût | tokens de l'API × prix | < 0,01 $ par réponse |
| Temps | p50 et p95 | p95 < 10 s |

Les tests automatiques utilisent une fausse passerelle aux réponses enregistrées. Seul le script de mesure appelle la vraie API.

## 6. Laissé au constructeur
- Formulation exacte du prompt système et de la phrase de refus.
- Forme JSON exacte des segments.
- Mise en page de la carte de réponse, dans le style actuel de la page.
- Nombre de passages envoyés (`top_k`, 4 par défaut, jusqu'à 8), à régler avec les mesures.

## 7. Prérequis
- **Pas de clé API Anthropic pour l'instant (décision du 2026-12-20).** Tout est construit et testé avec la fausse passerelle, qui joue des réponses au format exact de l'API (blocs de texte et citations `search_result_location`, tirés de la doc).
  - `eval/answers.py` est livré et testé de bout en bout sur cette fausse passerelle. Les vraies mesures se lancent en une commande quand une clé existe, avec `LLM_API_KEY` dans `.env`, jamais commité. Elles coûteront quelques centimes : 38 questions, plus le juge.
  - `RESULTS-ia.md` dit clairement « non mesuré sur l'API réelle » tant que ce n'est pas fait.
  - Risque accepté : le format réel de l'API peut différer de la doc sur un détail. Il ne sera vérifié qu'au premier appel réel.
- Pour une installation chez Marc : son accord écrit sur la dérogation à D4 (§ 3).
