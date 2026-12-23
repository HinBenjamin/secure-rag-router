# Dépôt et accueil — plan

**Spec :** `docs/superpowers/specs/2026-12-23-depot-accueil-design.md`. Exécution en ligne, TDD.

1. **Derniers ajouts.** Test `test_recent_documents_are_filtered_and_sorted` (public ne voit pas l'interne ; ordre décroissant ; « s.d. » en dernier ; `limite`). `DocumentIndex.recent(role, limit)` + `GET /v1/documents`.
2. **Dépôt côté serveur.** Tests dans `tests/test_depot.py` : admin dépose → fichier dans `public/`, 201, journal ; non-admin 403 ; pas configuré 404 ; niveau inconnu 422 ; noms refusés (`../x.pdf`, `.x.pdf`, `x.txt`) ; pas un PDF 415 ; trop gros 413 ; même identifiant dans un autre niveau 409 ; aucun fichier temporaire laissé. `/v1/me` → `depot`.
3. **Page.** `search.html` : accueil (derniers ajouts, zone de dépôt) caché dès qu'une recherche s'affiche. Vérification navigateur sur la démo CNIL.
4. **Exploitation.** `docker-compose.prod.yml` (3 dossiers en écriture, `DEPOT_PATH`), `README.md` (table de config), `docs/passation/exploitation.md`, `docs/passation/guide-veille.md`.
5. **Revue finale** par un relecteur neuf.
