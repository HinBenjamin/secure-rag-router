# secure-rag-router

[![evals](https://github.com/HinBenjamin/secure-rag-router/actions/workflows/evals.yml/badge.svg)](https://github.com/HinBenjamin/secure-rag-router/actions/workflows/evals.yml)

Le site qui retrouve une information dans des documents réglementaires et montre toujours sa source : la page du PDF ou la ligne de la liste officielle. Chacun ne voit que les documents permis par son rôle.

## Les deux dépôts

| Dépôt | Rôle |
|---|---|
| [doc-ingestion-pipeline](https://github.com/HinBenjamin/doc-ingestion-pipeline) | **Prépare** : lit les PDF et les listes officielles, sans réseau, et publie des fichiers propres. |
| [secure-rag-router](https://github.com/HinBenjamin/secure-rag-router) | **Montre** : le site de recherche, le registre des valeurs et les réponses de l'IA, selon les droits de chacun. |

Démo en ligne, sans compte : [registre des nitrosamines](https://huggingface.co/spaces/BenjH11/registre-nitrosamines) (données publiques figées, non officielle).

## Ce que fait ce dépôt

- **Recherche** (`/recherche`) : toutes les pages où un terme apparaît, avec l'extrait et le lien vers la page du PDF.
- **Registre des valeurs** (`/valeurs`) : la limite publiée pour chaque nitrosamine par Santé Canada, la FDA et l'EMA, les désaccords et l'historique. Le registre recopie les listes, il ne calcule aucune limite.
- **Réponses de l'IA** (en option) : quelques phrases, chacune avec sa source. Sans clé d'IA, tout le reste fonctionne.
- **Sécurité** : droits appliqués avant la recherche, données personnelles masquées avant l'appel au modèle, journal sans le texte des questions.

## Démarrage

Prérequis : Python 3.11+ et [uv](https://docs.astral.sh/uv/).

```bash
uv venv && source .venv/bin/activate
uv pip install -r requirements-dev.txt
uvicorn src.api.main:app --reload
```

La démo sur une entreprise fictive est sur <http://127.0.0.1:8000/demo>. Ses réponses demandent une clé d'IA (`LLM_API_KEY`) ; sans elle, `/v1/query` répond `503`.

Pour voir le registre, préparer d'abord les listes avec doc-ingestion-pipeline, puis créer un compte et lancer le site avec ces fichiers :

```bash
export USERS_PATH=../comptes.json
export VALEURS_PATH=../doc-ingestion-pipeline/data/published/current/valeurs.jsonl
export CHANGEMENTS_PATH=../doc-ingestion-pipeline/data/published/current/changements.jsonl
python -m src.core.accounts add moi --role interne --name "Moi"
uvicorn src.api.main:app
```

Avec Docker : `cp .env.example .env`, puis `docker compose up --build`.

## Tests

```bash
python -m pytest -q        # sans clé ni réseau
python evals/run_evals.py  # 26 questions, modèle simulé
```

Les deux tournent sur GitHub à chaque envoi de code, avec la construction de l'image Docker.

## Profils

`PROFIL=anses` choisit un profil livré (`src/profils/`) ; `PROFIL_PATH=/chemin/client.toml` choisit le fichier d'un client (prioritaire). Sans rien : `generique` (« documents », « Fiche du document »…). Le même fichier sert aux deux dépôts : le site lit `[interface]` et `[ia]`, le pipeline `[reference]`, `[titre]` et `[resume]`. Une clé absente prend la valeur de `generique.toml` ; une clé inconnue arrête le démarrage. Les pages lisent leurs textes sur `GET /v1/profil` (sans connexion, textes d'interface seulement).

Exemple minimal pour un client :

```toml
[interface]
outil = "Recherche dans les notes"
fiche = "Fiche de la note"
chercher_dans = "Chercher dans cette note"
dans_n = { un = "dans {n} note", plusieurs = "dans {n} notes" }

[ia]
refus = "Les notes fournies ne permettent pas de répondre."
```

Chaque phrase est écrite en entier (jamais composée à partir d'un nom) ; une phrase avec un nombre donne ses deux formes, avec `{n}`. Le prompt `v4` (défaut) reprend la phrase de refus du profil ; le site refuse de démarrer si le prompt choisi en annonce une autre (ex. `PROMPT_VERSION=v3` hors profil `anses`).

**Le profil Anses, exemple d'adaptation à un client :** `src/profils/anses.toml` (site) et `src/ingest/profils/anses.toml` (pipeline) : numéro de saisine `AAAA-SA-NNNN`, titre « AVIS relatif à … », section « Conclusions et recommandations » de l'agence, libellés « Conseiller terrain / Chargé de veille / Direction ». Avec ce profil, le site et le pipeline rendent exactement ce que rendait la version `anses-1.1.0`.

## Résultats mesurés

- **Droits** : 0 fuite sur les 26 questions du benchmark, avec un modèle simulé.
- **IA** : la qualité des réponses n'est pas encore mesurée sur l'API Claude. [RESULTS-ia.md](RESULTS-ia.md) vient d'une fausse passerelle.
- **Lecture des PDF et registre** : voir [RESULTS.md](https://github.com/HinBenjamin/doc-ingestion-pipeline/blob/main/RESULTS.md) dans l'autre dépôt.

## Limites

- La recherche est exacte : elle ne connaît ni les synonymes ni les abréviations (« X. fastidiosa » ne trouve pas `Xylella`).
- Le masquage des données personnelles repose sur des motifs : il ne reconnaît pas les noms de personnes.
- Les clés de `data/users.json` sont fictives et en clair, pour la démo seulement.

## Documentation

- [Fonctionnement technique](docs/technique.md) : choix de conception, configuration, API, IA, évaluation.
- [Installation et exploitation](docs/passation/exploitation.md), pour l'équipe informatique.
- [Guide du registre](docs/passation/guide-registre.md) et [guide de la recherche](docs/passation/guide-veille.md), pour les utilisateurs.

## Licence

Code sous licence [MIT](LICENSE). Les documents et listes cités restent soumis aux conditions de leurs éditeurs.
