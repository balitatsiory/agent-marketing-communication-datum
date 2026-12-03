# Rapport : socle des formats et types de génération (SOC-1, G1)

2 décembre 2026. Branche `claude/socle-formats-generation-types`, **empilée sur la PR 46**
(`claude/publications-corrections`) : sa migration `0020` suit la `0019`.

**État : écrit et testé dans le dossier de travail. Votre base de développement n'a pas été
modifiée.** Avant d'appliquer la `0020` sur votre base, il faut retirer les tables pilotes (chapitre 6).

## 1. Résumé

| Demande | Fait |
|---|---|
| SOC-1 | Les formats, leurs bornes et les formats de chaque réseau viennent de la base ; les écrans n'ont plus de liste écrite |
| G1 | `generation_object_types` créée ; chaque demande de génération en garde le type |
| Limites de légende | Lues dans `social_platforms.max_description_length`, renseignée par la migration là où elle était vide |
| P1 à P5, G2 (sources RAG), G3 | Non traités ici : voir « Reste à faire » |

## 2. Ajouté

### Base de données (migration `0020`)

| Table ou colonne | Rôle |
|---|---|
| `formats` | Sept formats : bornes de médias, natures de fichier acceptées, aide affichée, rapport d'image demandé au modèle, ordre. Désactivable, jamais supprimée |
| `social_platform_formats` | Formats que chaque réseau accepte ; durée d'une story (24 h) |
| `generation_object_types` | Publication (3 propositions, médias permis), message (1), newsletter (1, désactivée) |
| `generation_requests.id_generation_object_types` | Type de la demande, `publication` pour les demandes existantes |
| `social_platforms.max_description_length` | Renseignée : Instagram 2 200, Facebook 63 206, LinkedIn 3 000, TikTok 2 200 |

`publication_workflows.format_code` et `generation_requests.format_code` : la contrainte `CHECK` sur une
liste écrite dans le code devient une clé étrangère vers `formats.code`.

### Serveur

- `GET /api/v1/referentials/formats` : formats, formats par réseau, limites de légende (connexion seule).
- Une publication ou une demande de génération refuse (422, `invalid_format`) un format inconnu ou désactivé ;
  une publication refuse un réseau qui n'accepte pas son format. Un réseau sans format décrit n'est pas contrôlé.
- Le rapport d'image d'un visuel généré est lu dans `formats` (il était dans le code).
- 11 tests dans `tests/modules/referentials/test_formats.py`.

### Interface

- `FormatsStore` et `ReferentialsApi` : le composeur (`/publications/nouvelle`) et le générateur lisent les formats,
  l'aide, les réseaux compatibles et la limite de légende depuis l'API. Un échec de chargement s'affiche.

### Outil

- `backend/scripts/retirer_tables_pilote_publications.py` : liste les tables pilotes (simulation par défaut) ;
  avec `--confirmer`, écrit une sauvegarde JSON puis les supprime.

## 3. Retiré

| Retiré | Pourquoi |
|---|---|
| `core/data/platform-formats.data.ts` (bornes, formats par réseau, limites de légende) | SOC-1 |
| `FORMATS_VALIDES` (publications), `FORMAT_CODES` et `FORMAT_ASPECT_RATIOS` (génération), littéral `FormatCode` | Remplacés par la table `formats` |

## 4. Changé

| Sujet | Avant | Après |
|---|---|---|
| Format inconnu | 400 sur la publication ; contrainte `CHECK` en base | 422 `invalid_format` ; clé étrangère |
| Réseau incompatible | Grisé à l'écran seulement | Refusé aussi par le serveur |
| Nouveau format | Modifier le code serveur et deux écrans | Une ligne dans `formats` (et ses réseaux) |

## 5. Vérifications

| Vérification | Résultat |
|---|---|
| Suite serveur | 519 tests : 517 réussis, 2 échecs identiques sur `main` (`test_config.py`). 11 tests ajoutés ; 1 test ancien adapté (format inconnu : 422 au lieu de 400) |
| Migration `0020` | Montée, redescendue, remontée sur une copie ; `alembic check` ne signale rien sur les nouveaux objets |
| `ruff` et `mypy` | Aucune alerte sur les fichiers touchés ; les 53 alertes `ruff` et 36 `mypy` restantes (`ai_models`, `social_accounts`, `notifications`, `core/storage`) existaient déjà |
| Interface | Compilation de développement et de production, 10 tests réussis |
| Application | Sur une copie : sept formats avec leur aide, Facebook ouvert pour « Texte seul » et fermé pour « Document », compteur « 0 / 63206 » |

## 6. À savoir

1. **Tables pilotes** : votre base (et la base de test partagée) contient onze tables venues d'une migration de
   travail jamais fusionnée (`formats`, `platform_formats`, `publications`…). La `0020` échoue dessus. Lancez
   `python -m scripts.retirer_tables_pilote_publications` (simulation), puis `--confirmer` si la liste vous convient
   (`publications` y a 2 lignes ; la sauvegarde JSON est écrite avant toute suppression). Je n'ai rien lancé sur vos bases.
2. **Format désactivé** : un format désactivé n'est plus proposé et est refusé à la création, mais les publications
   qui l'utilisent déjà restent lisibles.
3. **Générateur** : les dimensions en pixels de chaque format restent dans le code de l'écran (`currentFormatSpec`).
4. **Non traité** : `generation_run_rag_sources` (pas de base de connaissances), `ai_task_types` et `tools_platforms`
   (lots I, W et N), SOC-2 (page des outils tierces).
