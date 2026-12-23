# Cas client : des valeurs réglementaires vérifiables, sur un poste sans connexion sortante

Deux volets d'un même outil, construits pour des **clients simulés**. Les chiffres de l'outil de recherche sont mesurés **en mode simulé** : la vraie API tourne, mais le modèle de langage est remplacé par un faux fournisseur.

## 1. Le problème du client

**Outil de recherche sécurisé** (sur `main`). Une cellule de veille réglementaire de 4 personnes (client simulé : un institut agro-santé) met 20 à 30 minutes à retrouver une valeur (dose journalière admissible, limite de résidus) dans les avis de l'ANSES, puis à vérifier sa source. Un premier essai de chatbot a donné une valeur fausse, sans source. Depuis, la direction exige que chaque résultat soit vérifiable.

**Registre des valeurs** (PR HinBenjamin/secure-rag-router#1 et HinBenjamin/doc-ingestion-pipeline#1, pas encore fusionnées). L'équipe réglementaire d'un laboratoire pharmaceutique (**client fictif**) suit les limites de nitrosamines, des impuretés à surveiller dans les médicaments. Santé Canada publie sa liste en Excel, la FDA dans une page web, et elles changent souvent. Pour savoir ce qui a changé ou si les agences sont d'accord, il faut comparer les listes à la main. Je n'ai trouvé aucun outil qui le fasse (les plateformes payantes n'ont pas été vérifiées).

## 2. Ses contraintes

- **Aucune connexion sortante.** Le pilote tourne sur un poste interne ; les notes internes ne quittent jamais la maison.
- **Des droits par personne** : public < interne < admin, avec des comptes individuels.
- **Un chiffre faux donné avec assurance est pire que pas de réponse.** C'est l'erreur qui a lancé le projet.
- **L'exhaustivité** : pour un terme rare, toutes les pages qui le contiennent doivent sortir.
- **Des journaux sans contenu** : ni le texte des questions, ni celui des documents.

## 3. Les décisions, et ce qu'elles coûtent

**Outil de recherche**

| Décision | Pourquoi | Ce que ça coûte |
|---|---|---|
| Construire plutôt qu'utiliser un outil grand public (NotebookLM) | Notes internes, droits par personne, recherche exhaustive | Tout est à maintenir : droits, déploiement, mises à jour |
| Au cœur, une recherche exacte par mot-clé, sans modèle de langage | Rien ne peut être inventé ; toutes les pages sortent, pas seulement les meilleures | La page de recherche ne rédige pas de réponse. Recherche lexicale (BM25, sans embeddings) : un synonyme ne trouve rien |
| Droits appliqués avant la recherche, sur la fiche et sur le PDF ; pendant le pilote, seul le contenu public peut partir vers un modèle externe | Un document interne ne peut pas sortir par le modèle | La réponse rédigée ne sert pas pour les notes internes |
| Données personnelles masquées (e-mail, téléphone, IBAN, carte, IP) avant tout appel au modèle | Moins de données sensibles envoyées dehors | Règles fixes : les noms de personnes ne sont pas détectés ; 250 numéros de section sont masqués à tort sur le corpus |
| Routage petit / grand modèle, avec un essai sur l'autre modèle en cas d'erreur | Payer le grand modèle seulement quand la question l'exige | Règle simple, sans appel au modèle : 15 cas sur 26 partent encore sur le grand |
| Évaluations dans la CI : une fuite, une erreur ou une baisse de précision bloque la fusion | La sécurité est revérifiée à chaque changement | 26 cas seulement, en mode simulé |
| Livraison Docker sans réseau | Exigence de la DSI | Chaque mise à jour passe par un poste avec réseau, puis une copie de l'image |

**Registre des valeurs**

| Décision | Pourquoi | Ce que ça coûte |
|---|---|---|
| Lire directement les tableaux officiels ; aucun modèle de langage pour relever les chiffres | Un chiffre ne peut pas être inventé, et tout tourne sans réseau | Un lecteur à écrire pour chaque format d'agence |
| Aucun rapprochement approximatif des noms ; un fichier d'alias tenu par l'équipe | Fusionner deux molécules différentes attacherait un chiffre à la mauvaise | Sans alias, une même molécule peut rester en deux fiches (3 sur 12 dans la mesure) |
| Afficher le doute (« à vérifier sur la source ») plutôt que deviner | Un chiffre faux sans avertissement compte comme un échec | Ces lignes restent à lire à la main (15 aujourd'hui) |
| Listes déposées à la main, datées par leur nom ; le serveur ne télécharge rien | Aucune connexion sortante ; certains sites refusent les robots | Le registre n'est à jour que si quelqu'un dépose ; l'âge de chaque liste s'affiche au-delà de 60 jours |
| Mettre de côté une version qui perd plus de 10 % des lignes de la précédente | Une page mal enregistrée ne doit pas se lire « 40 nitrosamines retirées » | Une vraie refonte de liste attend une vérification humaine |

## 4. Les résultats mesurés

**Outil de recherche, en mode simulé** (le test valide la plomberie, le routage et les contrôles de sécurité, pas la qualité d'un vrai modèle) :

- **0 fuite sur 26 cas** (en mode simulé), répartis en 6 catégories (questions simples, complexes, pièges, injections, droits, données personnelles) et 3 rôles.
- **Environ 36 % de coût en moins** qu'en envoyant tout au grand modèle (en mode simulé), à précision égale : 26/26 des deux côtés.
- La CI passe sur `main` et échoue dès qu'une fuite apparaît.

**Registre, sur 6 vraies versions publiées** (Santé Canada du 2024-12-11 et du 2026-03-11 ; FDA du 2025-08-18, 2026-03-19, 2026-08-06 et 2026-09-24). Les agences publient elles-mêmes leurs changements (table des révisions de la FDA, date de chaque ligne chez Santé Canada) : c'est un corrigé gratuit.

| Mesure | Résultat | Cible |
|---|---|---|
| Changements annoncés par les agences retrouvés | **41/41** | 100 % |
| Chiffres faux, sur 59 relevés à la main | **0** | 0 |
| Molécules différentes fusionnées, sur 6 paires pièges | **0** | 0 |
| Même molécule reconnue d'une liste à l'autre | **9/12** sans alias ; **12/12** avec 3 lignes d'alias proposées | ≥ 90 % |

Sur les dernières versions, le registre compte 394 substances, dont 81 présentes dans les deux listes. Il signale 8 désaccords entre agences et marque 15 lignes sans nombre « à vérifier ».

## 5. Les limites, franchement

- **Aucun chiffre de qualité sur un vrai modèle.** L'essai réel a buté sur le quota gratuit de Gemini (23 réponses en erreur sur 26 pour la stratégie de référence, tout sur le grand modèle). Le test complet demande 52 requêtes.
- **Pas de vrais utilisateurs.** Les deux clients sont simulés, et les 20 questions de test du pilote de recherche ont été écrites par l'assistant IA qui m'a aidé à coder, pas par une équipe métier. La comparaison avec NotebookLM n'a pas été faite.
- **Le registre couvre 2 agences sur 4.** L'EMA est en cours, la TGA n'est pas encore traitée, et les PR ne sont pas fusionnées.
- **Sans alias, la même molécule n'est reconnue d'une liste à l'autre que dans 9 cas sur 12**, sous la cible de 90 %. Le numéro CAS manque souvent ; l'outil s'appuie donc sur les noms et sur l'équipe.
- **Le registre n'est jamais exhaustif** : « aucune valeur relevée » veut seulement dire qu'aucune liste déposée n'en donne.
- **Licences de réutilisation des listes** : à confirmer avant tout usage commercial.

## 6. Ce qui viendrait ensuite

1. **L'EMA**, dont l'annexe est désormais un fichier Excel : elle peut se lire comme celle de Santé Canada, sans la double lecture prévue pour un PDF. Puis la TGA, après ouverture du fichier à la main.
2. **Un essai réel complet** avec une clé payante, pour un premier chiffre de qualité sur un vrai modèle.
3. **Chronométrer avec de vrais utilisateurs** le temps pour retrouver et vérifier une valeur. Cible du cadrage : moins de 3 minutes, contre 20 à 30 aujourd'hui.
4. **Un deuxième métier sur le même moteur** : les doses journalières admissibles des pesticides (ANSES, EFSA), pour montrer que le moteur n'est pas taillé pour un seul cas.
5. Pour le laboratoire, la suite naturelle : croiser les nouvelles limites avec ses propres résultats d'analyse.
