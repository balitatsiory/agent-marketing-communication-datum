# Rapport : Publications, lot P1 (les neuf tables cibles)

2 décembre 2026. Branche `claude/publications-p1`, partie de `main` (`0fbee12`, PR 52 fusionnée). Migration `0021`.

**État : écrit et testé dans le dossier de travail, rien n'est commité ni poussé. Votre base de développement n'a pas été
modifiée** (la migration `0021` n'y est pas appliquée).

## 1. Résumé

| Demande | Fait |
|---|---|
| P1 : neuf tables, modèles, valeurs de référence | Fait |
| « Terminé quand la base refuse de modifier un journal » | Vérifié : `UPDATE` et `DELETE` sont refusés sur les deux journaux, y compris en SQL brut |

P1 est un lot de **structure** : aucune route, aucun écran, aucun service ne lit ni n'écrit ces tables. Elles attendent P2.

## 2. Ajouté

### Base de données (migration `0021`)

| Table | Contenu |
|---|---|
| `publication_statuses` | 11 statuts : brouillon, en attente de validation, à corriger, validée, programmée, en cours d'envoi, publiée, partiellement publiée, échec, retirée, annulée |
| `delivery_statuses` | 7 statuts d'une cible : en attente de programmation, programmée, en cours d'envoi, publiée, échec, retirée, annulée |
| `publication_event_types` | 15 types d'événement du journal de la publication |
| `delivery_event_types` | 12 types d'événement du journal d'une cible |
| `publications` | Le contenu commun : statut, format (`formats`), titre |
| `publication_targets` | Un compte visé : légende, date de départ, statut, post paru (`social_posts`, unique), texte IA d'origine (`generation_proposals`). Unique par (publication, compte) |
| `publication_media` | Les médias à leur place dans le carrousel : place ≥ 1, place unique et média unique par publication |
| `history_publications`, `history_publication_targets` | Journaux **en ajout seul** |

- Les correspondances avec les statuts actuels (`review` → `pending_review`, `withdrawn` → `cancelled` ou `removed`…) sont celles du plan §4.3.
- Chaque table et chaque colonne porte un commentaire ; aucune clé étrangère n'atteint 63 caractères ; les valeurs de départ sont semées.
- Les journaux réutilisent le déclencheur `refuser_reecriture()` de la migration 0009. Un droit retiré ne tient pas face au propriétaire de la base, un déclencheur oui.
- Modèles : `app/modules/publications/models_cibles.py` (`PublicationRecord`, `PublicationTarget`, `PublicationMedia`, `PublicationHistory`, `PublicationTargetHistory`, et les quatre référentiels). Les noms diffèrent de ceux de l'ancien module tant que `publication_workflows` existe.
- 15 tests dans `tests/modules/publications/test_cibles_p1.py`.

## 3. Retiré

Rien. Les tables pilotes (`formats`, `platform_formats`, `publications`…) que votre base contenait ont été retirées par le script de la PR 47 ; la
migration `0021` crée les tables définitives.

## 4. Changé

Une correction annexe : le commentaire du modèle `PublicationDelivery.status_code` suivait l'ancienne version de la migration `0019`
(`alembic check` le signalait). Il est aligné sur la migration.

## 5. Vérifications

| Vérification | Résultat |
|---|---|
| Suite serveur | 563 tests : 561 réussis, 2 échecs identiques sur `main` (`test_config.py`). 15 tests ajoutés (valeurs de départ, contraintes, journaux immuables, commentaires) |
| Migration `0021` | Montée, redescendue, remontée sur une base propre à `0020` ; `alembic check` ne signale rien sur les nouvelles tables |
| `ruff` et `mypy` | Aucune alerte nouvelle : les 53 alertes `ruff` et 36 `mypy` existaient déjà (`ai_models`, `social_accounts`, `notifications`, `core/storage`) |

L'interface n'est pas concernée.

## 6. À savoir, et deux décisions à valider

1. **D13 : la date de départ d'une cible est facultative en base.** Le plan la voulait obligatoire (« la date est exigée à la soumission »), mais un brouillon
   n'a pas toujours de date et l'obliger ferait inventer une date aux brouillons. Le service (P2) l'exigera à la soumission.
2. **D14 : pas de colonne « auteur ».** La conception n'en met pas sur ces tables : l'auteur se lit sur la première ligne du journal. Pour P2, je propose une colonne
   `id_users_created_by` sur `publications`, pour ne pas joindre le journal à chaque contrôle de droit.
3. **Droits et notifications** ne changent pas : P2 les portera.
4. **Migration** : `0021` suit la `0020`. Avant de l'appliquer à une base qui contiendrait encore les tables pilotes, lancez le script de retrait (PR 47).
5. **Non traité** : service et routes (P2), écrans (P3), connecteur et planificateur sur ces tables (P4), retrait de `publication_workflows` et reprise de ses données (P5).
