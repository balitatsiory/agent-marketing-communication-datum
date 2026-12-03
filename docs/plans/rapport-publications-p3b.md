# Rapport : Publications, lot P3b (liste générale, calendrier, tableau de bord, générateur)

2 décembre 2026. Branche `claude/publications-p2`, empilée sur la PR 54. Migration `0022` (révision précédente `0021`).

**État : écrit, testé et essayé dans un navigateur. Rien n'est poussé.**

## 1. Résumé

| Demande | Fait |
|---|---|
| Liste générale avec les posts importés | La liste et les statistiques lisent le nouveau cycle ET les posts importés |
| Calendrier, tableau de bord | Ils montrent les publications du cycle et ouvrent leur fiche |
| Bouton du générateur | « Créer la publication » crée une publication du cycle (brouillon par défaut) |
| Formulaire de webinaire | **Pas fait** : le lien webinaire ↔ publication est le lot W3 |

## 2. Ajouté

- `cycle_resumes.py` : les publications du cycle, vues comme les lignes de la liste générale (source « cycle »). Statuts ramenés au vocabulaire de la liste :
  `pending_review` → `review`, `needs_correction` → `changes_requested`, `partially_published` → `partiallyPublished`, `cancelled` et `removed` → `withdrawn`, `publishing` → `scheduled`.
- Migration `0022` : `generation_requests.id_publications` référence `publications`. Les liens existants passent dans `id_publication_workflows` (ancienne clé étrangère, retirée au lot P5). Montée, redescendue et remontée sans erreur.
- `cycle_service.comptes_par_reseau` : les comptes raccordés de chaque réseau.
- Tests : 4 sur la liste et les statistiques (ligne du cycle, publication annulée masquée puis retrouvée, statistiques, post rattaché compté une fois) et 1 sur l'envoi à la validation depuis le générateur.

## 3. Retiré

- Les compteurs fictifs de la liste générale (4 en attente de validation, 7 programmées, 2 à corriger) : ils viennent maintenant des statistiques.

## 4. Changé

- **Générateur** : crée une publication du nouveau cycle. Un compte visé par compte raccordé du réseau, la légende du texte retenu (avec ses hashtags), le texte IA d'origine, le visuel retenu. Brouillon par défaut ; envoyée à la validation, une date à venir est exigée. Le choix du validateur est ignoré (le nouveau cycle prévient toutes les personnes qui relisent).
- Les liens de la liste, du calendrier, du tableau de bord, de l'historique des générations et du générateur ouvrent `/publications/cycle/:id` pour une publication du cycle.
- Filtre de source « Créées dans IAGORA » : ancien circuit + nouveau cycle.
- Un post importé qui est l'envoi d'une cible ne figure qu'une fois.

## 5. Vérifications

| Vérification | Résultat |
|---|---|
| Tests serveur | 602 tests : 600 réussis, 2 échecs sur `tests/test_config.py` (ils lisent le `.env` du dossier principal, où le stockage est `r2`). Un premier passage a signalé une erreur d'installation d'un test du lot P2, qui ne s'est pas reproduite (36 tests du lot réussis seuls, puis suite complète réussie) : à surveiller |
| Tests frontend | 14 réussis ; la compilation passe |
| Navigateur | Base d'essai à `0022` : la liste montre la publication du cycle et un post importé, avec de vrais compteurs ; la carte ouvre la fiche du cycle ; le calendrier la place au bon jour et ouvre la fiche ; le tableau de bord la compte « à valider ». Aucune erreur en console |
| Générateur | Testé côté serveur seulement (le navigateur n'a pas de modèle IA branché) |

## 6. À savoir

1. **Anciennes publications** : les lignes de l'ancien circuit restent lisibles (« workflow ») jusqu'au lot P5. Leur fiche est toujours l'ancienne.
2. **Générateur et anciennes demandes** : une demande terminée avant `0022` perd son lien « n° … » dans l'écran (le lien est conservé en base, dans `id_publication_workflows`).
3. **Générateur** : le mode « Maintenant » ne donne pas de date ; la publication reste un brouillon, et son envoi à la validation demandera de choisir une date sur la fiche.
4. **Numéro de migration** : `0022` suit la `0021` (PR 53, non fusionnée). À revérifier sur `origin/main` avant de fusionner.
5. **Pas de médias dans la liste** : une ligne du cycle n'a pas encore de vignette.
6. **W3** : le lien d'un webinaire vers une publication, et l'événement lié de l'écran de création.
