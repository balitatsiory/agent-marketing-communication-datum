# Rapport : corrections IA-1, IA-2, IA-5 et IA-6

1ᵉʳ décembre 2026. Branche `claude/corrections-prompts-ia`, partie de `main` (`b7c53cb`, mise à jour le 01/12 après la fusion des PR 40 et 43), dans le
dossier de travail `.claude/worktrees/uml-database-diagram-502b46`.

**État : commité sur la branche et proposé dans la
[PR 44](https://github.com/balitatsiory/agent-marketing-communication-datum/pull/44), non fusionnée. Votre base de développement n'a pas été modifiée** (en révision `0016`). Ce rapport décrit les quatre corrections ; les ajouts faits ensuite dans la même PR (retours de revue, consignes des médias de référence) sont dans le plan, aux sous-chapitres « Corrigé ».

## 1. Résumé

| N° | Demande | Fait | Ce qui reste |
|---|---|---|---|
| IA-1 | Ne plus envoyer de marqueur `{{...}}` non rempli | Remplacé par « [non précisé] », avec la consigne de ne rien inventer | Remplir ces variables depuis le brief (lot I3) |
| IA-2 | « Modifier » ne doit plus écraser le texte | Une nouvelle version est créée, l'ancienne reste | Rien |
| IA-5 | Langue, prompt système lié, type de publication, modèle par défaut | Les quatre réglages existent et se saisissent à l'écran | Le type de publication classe seulement ; la refonte en quatre tables (I1, I2) reste à faire |
| IA-6 | Signaler les tâches non lues par la génération | Étiquette dans la liste et bandeau d'avertissement | Rien |

Le plan prévoyait IA-5 « après I2 ». Je l'ai faite sur la table actuelle `ai_prompts`, sans la
refonte.

## 2. Ajouté

### Base de données (migration `0017`)

| Élément | Détail |
|---|---|
| Table `languages` | Français, Anglais |
| Table `publication_types` | Campagne, Promotion d'événement, Inscription webinaire, Mise en avant formation, Autre |
| `ai_prompts.id_languages` | Obligatoire ; les 9 prompts existants passent en français |
| `ai_prompts.id_ai_prompts_system` | Prompt système lié à un gabarit |
| `ai_prompts.id_publication_types` | Type de publication d'un gabarit |
| `ai_prompts.id_ai_models_default` | Modèle par défaut d'un gabarit |
| Contrainte | Les trois liens sont réservés aux gabarits |

### Serveur

| Élément | Détail |
|---|---|
| Module `referentials` | Lecture des langues et des types de publication |
| Route `GET /openrouter/prompts/options` | Listes de choix, avec le droit `manage_ai_models` |
| Paramètre `language` | Sur `GET /openrouter/generation/context` et sur la génération d'image |
| Réponses des prompts | Langue, noms des liens, liens supprimés ou désactivés, citation par un gabarit |
| Réponses des tâches | `is_read_by_generation`, langues en service |
| Réponse du contexte | `is_from_template` : le modèle vient du gabarit |
| Contrôles | Prompt système lié : même tâche et même langue. Modèle : activé et capable de la tâche (image ou texte) |
| Refus de suppression | Un prompt système cité par un gabarit en service ne se supprime pas |
| Tests | 28 tests dans `tests/modules/ai_models/test_prompts.py` |

### Écrans `/admin/prompts/system` et `/admin/prompts/templates`

- Étiquette de langue sur chaque version, et recherche par langue.
- Champ « Langue » ; pour les gabarits, « Prompt système lié », « Type de publication » et
  « Modèle par défaut ».
- Détail des liens sur les cartes et dans la fenêtre agrandie.
- Message indiquant, avant d'enregistrer, si une nouvelle version sera créée.
- Case pour que le gabarit en service suive la nouvelle version du prompt système qu'il cite.
- Étiquette « Non lu par la génération » et bandeau sur les quatre tâches concernées.

### Écran `/publications/generer_v2`

- Mention « modèle du gabarit » quand le modèle vient du gabarit.
- Changer de langue recharge les prompts et le modèle.

## 3. Retiré

| Retiré | Pourquoi |
|---|---|
| Réécriture du texte d'une version par « Modifier » | IA-2 |
| Envoi de `{{...}}` bruts au modèle | IA-1 |
| Unicité « une version en service par tâche » | Remplacée par « par tâche et par langue » |
| Fonction `_get_default_prompt` | Remplacée par une résolution tenant compte de la langue et des liens |
| Envoi systématique du modèle par le générateur | Il masquait le modèle du gabarit |
| Libellés « Actif par défaut », « Activer par défaut », « Aucun défaut » | Remplacés par « En service », « Mettre en service », « Aucune version en service » |

Aucune donnée, table, route ni page n'a été supprimée.

## 4. Changé

| Sujet | Avant | Après |
|---|---|---|
| Modifier le texte, la langue ou un lien | La version était écrasée | Nouvelle version |
| Modifier le titre ou la description seuls | Mise à jour | Inchangé : mise à jour, sans nouvelle version |
| Nouvelle version d'un prompt en service | Sans objet | Elle prend sa place, sauf si on décoche la case |
| Version dans une autre langue | Sans objet | Créée hors service, sauf si on coche la case |
| Bouton « Nouvelle version » | Copie d'une version | Renommé « Dupliquer » |
| Effacer une description | Impossible : un champ vidé était ignoré | Possible |
| Variable écrite `{{ sujet }}` | Non reconnue | Remplie |

### Ce que la génération emploie désormais

| Élément | Ordre de choix |
|---|---|
| Gabarit | En service dans la langue demandée, sinon en français |
| Prompt système | Lié au gabarit de la langue demandée ; sinon en service dans cette langue ; sinon lié au gabarit français ; sinon français |
| Modèle | Choisi à la main dans le générateur ; sinon celui du gabarit s'il est activé ; sinon celui de la tâche |

La retouche d'image n'utilise toujours pas le texte du gabarit, mais suit le même prompt système et
le même modèle.

### IA-1 sur les gabarits actuels

Cinq variables ne sont toujours pas remplies : `cible`, `duree`, `lien_inscription`,
`nom_formation`, `date_evenement`. Le modèle reçoit par exemple :

> Cible : [non précisé].

et la consigne de ne rien inventer à la place (ni nom, ni date, ni lien, ni tarif).

## 5. Fichiers

| Fichier | Lignes ajoutées | Retirées |
|---|---|---|
| `backend/app/modules/ai_models/service.py` | 587 | 172 |
| `backend/app/modules/ai_models/schemas.py` | 66 | 1 |
| `backend/app/modules/ai_models/models.py` | 31 | 0 |
| `backend/app/modules/ai_models/router.py` | 17 | 3 |
| `backend/app/modules/ai_models/constants.py` | 10 | 0 |
| `backend/alembic/env.py` | 1 | 0 |
| `backend/tests/.../test_openrouter_keys_and_workspaces.py` | 1 | 0 |
| `frontend/.../ai-prompts/ai-prompts.ts` | 198 | 11 |
| `frontend/.../ai-prompts/ai-prompts.html` | 169 | 19 |
| `frontend/.../ai-prompts/ai-prompts.scss` | 62 | 0 |
| `frontend/src/app/core/api/openrouter.api.ts` | 57 | 2 |
| `frontend/.../publication-generator-v2.ts` | 41 | 3 |
| `frontend/.../publication-generator-v2.html` | 7 | 1 |
| `IAdocs/memory.md` (3 décisions) | 3 | 0 |

Nouveaux : `backend/alembic/versions/0017_prompts_langue_liens_modele.py`,
`backend/app/modules/referentials/` (3 fichiers), `backend/tests/modules/ai_models/test_prompts.py`.

## 6. Vérifications

| Vérification | Résultat |
|---|---|
| Migration montée, redescendue puis remontée sur une copie de la base | Réussie ; texte, version, état et dates des 9 prompts inchangés |
| Tests du module Modèles IA | 36 sur 36 (un import manquant corrigé dans un test existant) |
| Suite serveur complète (412 tests) | 409 réussis, 3 échecs liés à mon environnement de test (voir ci-dessous) |
| Analyse statique `ruff` et `mypy` du module | Aucune alerte nouvelle ; les alertes déjà présentes sur `main` restent |
| Compilation et tests de l'interface | Réussis (7 sur 7) |
| Essai dans l'application | Modification de gabarit et de prompt système, gabarit anglais, génération de texte et d'image |

L'essai a été fait sur une copie de la base, supprimée ensuite, **avec une IA simulée** : aucun appel
à OpenRouter, donc la qualité des textes produits avec « [non précisé] » n'est pas évaluée. Le
visuel simulé ne s'affichait pas, faute de service des fichiers locaux dans ce montage.

Les 3 échecs :

- 2 tests de configuration : j'avais chargé les réglages de stockage de votre `.env`. Sans eux, les
  7 tests du fichier réussissent.
- 1 test de liste des publications : la base de test, recopiée de l'ancienne, n'a pas la colonne
  `social_accounts.profile_url`. Il échouait de la même façon sur `main` sans mes changements.

## 7. À valider ou à savoir

1. **Types de publication** : la conception les marque « À valider ».
2. **Numéro de migration** : `0017`, à la suite de la `0016` (description des intervenants), déjà
   sur `main`.
3. **Base vide** : sur une base neuve, la migration `0004` de `main` échoue (plusieurs commandes
   dans une même requête). Ce défaut est antérieur et n'est pas corrigé ici.
4. **Avant d'essayer chez vous** : n'appliquez la migration `0017` à votre base que pour exécuter ce
   code. Avec le code actuel de `main`, la création d'un prompt échouerait ensuite et Alembic ne
   reconnaîtrait plus la révision.
5. Pendant les vérifications, `npx` a téléchargé l'outil `prettier` dans le cache npm sans que je
   vous le demande. Il n'a rien modifié dans le projet.
