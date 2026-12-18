# Phase 1 : décisions prises pendant l'exécution

Décisions prises en cours de route, à la place du développeur. Chacune indique ce qu'elle coûte si elle est fausse.

## Décisions

| Tâche | Décision | Coût si c'est faux |
|---|---|---|
| 3 | Un numéro de section à 4 niveaux en début de ligne (« 3.2.1.4 Titre ») reste masqué comme une adresse IP : l'exempter laissait fuir une vraie IP. | Numéros de section masqués dans ce que voit le LLM (250 cas sur le corpus). |
| 4 | Vérification des fichiers attendus dans une fonction à part, `check_expected_files`. | Aucun. |
| 9 | Ouverture du PDF à la bonne page (`#page=N`) non vérifiée : le panneau de navigateur bloque les pop-ups. | Le lien ouvre la page 1 ; la page « N » reste affichée. **À vérifier à la main dans Chrome/Edge.** |
| 9 | Pop-up bloquée → message d'erreur, la page de résultats reste affichée. | Aucun. |
| 11 | anses.fr protégé par un contrôle anti-robot, non contourné : PDF pris sur des copies publiques, avec ton accord. | Une copie pourrait différer de l'original. |
| 11 | Identifiant honnête « doc-ingestion-pipeline/0.1 », jamais celui d'un navigateur. | Un site peut le bloquer plus tard ; on peut alors déposer les PDF à la main. |
| 11 | 4 avis sur 8 datent d'avant 2019 ; 2 avis d'autorisation n'ont pas de numéro de saisine. | Démo seulement. |
| 12 | Questions écrites par Claude à ta demande, depuis les PDF bruts, avant le code d'extraction. | Angles morts : confirmé par la revue (voir plus bas). |
| 13 | Pas de `HybridChunker` : regroupement page par page. | Morceaux moins équilibrés. |
| 13 | OCR désactivé ; jamais `torch.load(weights_only=False)`. | Un PDF scanné ne donnerait aucun texte (aucun dans le pilote). |
| 13 | Conclusions : section de l'Agence/l'Anses, jusqu'au prochain titre en majuscules. | Signature ou mots-clés inclus dans certaines fiches. |
| 13 | Tableaux Markdown compactés ; en-tête trop long tronqué « […] ». | Aucun sur le texte des cellules. |
| 14 | Corpus non écrit en cas d'erreur bloquante. | Un PDF cassé bloque la mise à jour jusqu'à ce qu'on le retire. |
| 14 | Lignes tronquées exclues du contrôle des colonnes. | Aucun. |
| 15 | Faux positifs du masquage gardés (chemin LLM seulement). | Voir tâche 3. |
| 15 | Comparaison NotebookLM non faite (demande ton compte Google). | Pas de point de comparaison externe. |
| 15 | Compteur renommé « passages ». | Aucun. |
| Revue | Défauts C1 et C2 de la recherche exacte corrigés (texte seul, « ET » par page), plus `no-store` sur les documents et formulaires en POST. | — |

## Points mineurs de la revue, non corrigés

1. Le surlignage marque des bouts de mots (« CAS » dans « occasion »).
2. Un pluriel n'est surligné qu'en partie.
3. Côté requête, un mot composé n'est pas découpé (« anti-fongique » ne trouve pas « antifongique ») ; une lettre seule est ignorée sans prévenir (« vitamine D »).
4. Robustesse de la page `/recherche` : double clic sur « suivants », changement de profil entre deux pages, erreur réseau sur la fiche, URL de blob jamais libérées.
5. Pas de contrôle croisé entre le niveau d'accès d'un passage et celui de sa fiche (les deux viennent du même manifeste aujourd'hui).
6. Un tableau sur plusieurs pages est cité à sa première page (prévu par le plan, aucun cas dans le pilote).
7. Cache Docling : la clé ignore la version de Docling, une conversion partielle est gardée, l'écriture n'est pas atomique.
8. `corpus.jsonl` et `documents.jsonl` ne sont pas écrits de façon atomique.
9. Les tableaux d'une section « Conclusions » ne sont pas repris dans la fiche.
10. Tri `c10` avant `c2` (corrigé au passage), titre du commit `e16df98`.
