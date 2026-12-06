# Plan par modules

**Mise à jour du 05/12.** Tout ce qui est marqué ✅ est dans `main`, dont : PR 59 à 61 (Publications P5 à P7, Webinaires
W1 à W4, Newsletters N0 à N3), **PR 62** (relevé quotidien et alerte des comptes, RES-1 et RES-3), **PR 63** (prévenir les
inscrits, WEB-9 à WEB-11 ; durée toujours facultative), **PR 64** (onglet « Envois », WEB-12 et NL-8) et **PR 65**
(CAL-3). La base de développement est à `0038`.
**Essais réels jugés réussis** : refus d'une publication, newsletters, webinaires, « prévenir les inscrits ». Le relevé
quotidien a lu Facebook et Instagram sur le vrai Meta. **Pas encore essayé** : l'alerte « compte à reconnecter », un
report ou une réunion créée sur le vrai Zoom, l'envoi réel d'une publication.
**Notifications** (NT1 à NT4) et **WEB-13** sont dans `main` (PR 66, 67, 69 et 70, migrations jusqu'à `0038`) ; leurs
essais à l'écran sont en cours (`rapport-notifications.md`). **Module en cours : Messagerie unifiée** (chapitre 11),
avec le webhook Meta et la mise en ligne sur un serveur ; étude faite le 05/12. D1 à D52 sont tranchées
(chapitre 9) ; **D0 et M1 sont dans `main`** (PR 72) et restent à installer sur le VPS. **M2 à M6 sont écrits**
(branche `claude/messagerie-m2`, migration `0040`), à relire et à essayer (`rapport-messagerie.md`). Les points marqués « proposé » restent des propositions de conception.
✅ marque une correction, un lot ou une décision appliquée ou validée.
Le module Notifications (conception du 02/12, remise à niveau le 03/12) a son chapitre 10 : six tables, quatre lots (NT1 à NT4).

## Prochaines étapes

Ordre au 05/12 : la messagerie et son webhook passent en premier (demande du 05/12).

| Rang | Quoi | Pourquoi maintenant | Ce qu'il faut de vous |
|---|---|---|---|
| 1 | **Installer sur le VPS et donner le webhook à Meta** (chapitre 11) | Meta exige une adresse publique en HTTPS | Suivre `deploiement.md` |
| 2 | **Essayer la messagerie** (M2 à M6 écrits) | En simulation d'abord, puis avec de vrais messages | Relire, faire fusionner, puis `rapport-messagerie.md` |
| 3 | Corrections courtes : TDB-2 (compteurs écrits en dur), IA-3 (écran « Modèles IA » fictif, sans contrôle de droit), AUT-1 (mot de passe), SOC-2 (lien mort), MED-2 ; dates encore affichées en UTC sur « Comptes d'envoi » et « Modèles de mail » ; les deux remarques sur la visionneuse | Visibles, sans conception | Rien |
| 4 | Finir les essais du module Réseaux : alerte « compte à reconnecter » avec un faux compte | Livré, jamais essayé à l'écran | Un faux compte et une dizaine de minutes (`rapport-reseaux.md`, « Pour l'essayer ») |
| 5 | Essais des notifications avec les comptes d'essai ; corrections qui en sortiront | En cours | Vos retours |
| 6 | Écrans des webinaires : WEB-6 (supports), WEB-7 (relevés), WEB-3 (présence) | L'API des deux premiers est prête | Un compte Zoom pour essayer |
| 7 | Prompts et modèles IA (I1 à I3) | Dernier grand lot non commencé avec les Notifications | Après les Notifications |
| Avant la production | Newsletters : adresse publique (`PUBLIC_APP_URL` : les liens de désinscription envoyés aujourd'hui mènent à votre poste), limite d'envoi IONOS, essai Zoom ; premier envoi réel sur Facebook | Sans adresse publique, un destinataire ne peut pas se désinscrire | L'adresse et l'hébergement |
| Plus tard | Journal des appels et erreurs non classées (C1, RES-2) | | Valider les tables de C1 |
| Plus tard | Droits journalisés (AUT-2), variantes de médias (MED-1), retrait après envoi, dépôt de documents (RAG-1), fil d'activité (ACT-1), paramètres (SET-1) | Moins urgent ou à concevoir | Une conception pour RAG-1, ACT-1 et SET-1 |

## Sources

| Source | Rôle dans ce plan |
|---|---|
| `modele_de_donnees_iagora.html` (12 nov. 2026 ; 82 tables, 124 relations) | **Référence principale pour les tables et les colonnes** |
| `docs/Architecture_technique_conception_v1.3.docx` | Règles de gestion, contraintes, scénarios |
| `origin/main` (commit `10c3263`) et base locale `iagora` (révision `0015`) | Existant à faire évoluer |

Le schéma HTML marque 66 tables « validées », 1 « existante » (`format_mappings`) et 15 « à
valider » : 12 pour l'IA et la génération, et `tools_platforms`, `social_api_calls`,
`social_account_unknown_errors`. Adopter ce plan vaut validation des tables « à valider » qu'il
crée.

### Là où les deux conceptions diffèrent

| Sujet | Schéma HTML | Document v1.3 | Proposé |
|---|---|---|---|
| Brouillon de webinaire, type de publication « Autre » | Absents (« pas de brouillon ») | Décidés le 11 nov., à reporter | Suivre le document : déjà en base |
| `publication_targets.current_scheduled_at_denormalized` | Facultatif | Obligatoire | Facultatif en base, exigée à la soumission par le service (D13 ✅) |
| `refresh_tokens.consumed_at` | Absent | Présent | Suivre le HTML : la base utilise `revoked_at` et `revoked_reason` |
| Visuel d'une proposition | `generation_visuals.id_media` | `generation_proposals.id_media` | Suivre le HTML, plus détaillé |

## Vue d'ensemble

| Pôle | Tables cibles | Même nom en base | Équivalent sous un autre nom | Absentes |
|---|---|---|---|---|
| Authentification et droits | 4 | 4 | 0 | 0 |
| Média | 4 | 4 | 0 | 0 |
| Modèles IA, prompts et génération | 20 | 1 | 4 | 15 |
| Publications | 12 | 10 | 1 | 1 |
| Réseaux, connecteurs, outils tiers | 14 | 11 | 0 | 3 |
| Webinaires | 19 | 1 | 10 | 8 |
| Newsletters | 9 | 0 | 6 | 3 |
| **Total** | **82** | **31** | **21** | **30** |
| Notifications (module 04, hors des 82), après `alembic upgrade head` | 6 | 6 | 0 | 0 |

« Même nom » ne veut pas dire « identique » : les écarts de colonnes sont donnés par module. Les
10 tables de publications au même nom, comme `platform_formats`, n'existent que dans la base locale,
pas sur `main`. La base compte aussi 35 tables absentes de la conception ou nommées autrement
(Zoom, SMTP, messagerie, OpenRouter, etc.).

### Ordre de réalisation

| Étape | Contenu | Dépend de |
|---|---|---|
| 0 | Préalables | |
| 1 | Socle commun (S1) | 0 |
| 2 | Prompts et modèles IA (I1 à I3) | S1 ; I3 attend G2 |
| 3 | Génération de contenu (G1 à G3) | S1, I1 |
| 4 | Publications (P1 à P5) | S1, G2 |
| 5 | Webinaires (W1 à W4) | S1 ; W3 attend P1 |
| 6 | Newsletters (N1 à N3) | S1, W1, P1 |
| 7 | Réseaux et connecteurs (C1) | Avec P4 |
| 4b | Notifications : NT1 à NT3 (socle), puis NT4 (une émission par lot de module) | S1, P1 ; NT3 après P4 (fait) ; NT4 avec chaque module |

### Corrections par priorité

Chaque module a trois sous-chapitres : « Corrections » (la liste, 66 au total), « Corrigé » et
« Reste à faire ». Quarante-neuf corrections sont appliquées (✅) : quatre le 01/12, vingt-six le 02/12, quinze le 03/12, quatre le 04/12. Les
constats viennent d'une lecture du code de `origin/main` (`10c3263`) ; ils n'ont pas été rejoués dans
l'application et sont à reconfirmer au moment de corriger. La colonne « Possible » dit si une
correction peut se faire sans attendre un lot.

| Priorité | Sens | Nombre | Appliquées ✅ | Restantes |
|---|---|---|---|---|
| 1 · Critique | Sécurité, données fausses affichées ou envoyées, travail perdu | 11 | 11 | 0 |
| 2 · Importante | Fonction attendue absente ou incomplète | 36 | 27 | 9 |
| 3 · Confort | Finition et nettoyage | 19 | 11 | 8 |
| **Total** | | **66** | **49** | **17** |

Ordre conseillé pour la priorité 1 :

| Rang | Objet | Corrections |
|---|---|---|
| 1 | Droits, validation et envois | PUB-1 ✅, PUB-2 ✅, NL-1 ✅ |
| 2 | Travail perdu ou faussé | PUB-3 ✅, PUB-5 ✅, GEN-2 ✅, IA-1 ✅ |
| 3 | Affichages trompeurs | PUB-4 ✅, GEN-1 ✅, CAL-1 ✅, TDB-1 ✅ |

## 0. Préalables

1. **Conflit de migration : réglé.** La description des intervenants (PR 40 et 43) est la
   `0016` sur `main`. Les corrections IA prennent la `0017`.
2. **Tables déjà présentes en local.** Les 11 tables de publications de la base locale ne viennent
   d'aucune migration de `main`. La migration `0020` (qui crée `formats`) échoue dessus.
   Le script `backend/scripts/retirer_tables_pilote_publications.py` les liste (simulation par défaut) ;
   avec `--confirmer` il écrit d'abord une sauvegarde JSON, puis les supprime. **À lancer par vous**, avant
   `alembic upgrade head` (`publications` contient 2 lignes dans votre base). Essayé sur une copie : rien n'a été
   lancé sur votre base.
3. **Numéros de migration.** Pris sur `origin/main` au moment d'écrire chacune ; une seule tête
   (`alembic heads`) après chaque lot.

Conventions : clé `id_<table>`, dates `timestamptz`, tables de référence `code` et `label`.

## 1. Socle commun

| Table (lot S1) | Colonnes (hors clé et dates) | Utilisée par |
|---|---|---|
| `languages` | `code`, `label`, `is_enabled`, `sort_order` | Prompts, génération, webinaires, newsletters |
| `formats` | `code`, `label`, `min_media_count`, `max_media_count`, `is_enabled`, `sort_order` | Génération, publications |
| `social_platform_formats` | `id_social_platforms`, `id_formats`, `format_duration_hours` ; unique (réseau, format) | Publications ; remplace le nom local `platform_formats` |
| `publication_types` | `code`, `label`, `description`, `requires_event_dates`, `requires_registration_url`, `expected_fields_json`, `is_enabled`, `sort_order` | Prompts, génération |
| `ai_task_types` | `code`, `label`, `description`, `is_enabled`, `sort_order` | Modèles et prompts |
| `tools_platforms` | `code`, `label`, `is_enabled`, `api_base_url`, `api_version`, `api_settings` | Webinaires, newsletters |

Terminé quand la migration monte et descend sur une copie de la base, avec ses valeurs de départ.

### 1.1 Corrections

| N° | Priorité | Page | À corriger ou ajouter | Possible |
|---|---|---|---|---|
| SOC-1 ✅ | 2 · Importante | `/publications/nouvelle`, `/publications/generer_v2` | Les formats et leurs limites sont écrits dans le code : les lire depuis `formats` et `social_platform_formats` | ✅ Appliquée le 02/12 (branche `claude/socle-formats-generation-types`) |
| SOC-2 | 3 · Confort | Menu « Gestion outils tierces » | Le lien `/admin/outils-tierces` n'a pas de page : créer l'écran de `tools_platforms`, ou retirer le lien | Lien : maintenant ; écran : après S1 |

### 1.2 Corrigé

SOC-1 ✅ (migration `0020`, branche `claude/socle-formats-generation-types`, empilée sur la PR 46). Détail :
[le rapport](rapport-socle-formats.md).

| N° | Ce qui a été fait |
|---|---|
| SOC-1 ✅ | `formats` (sept formats, bornes de médias, natures acceptées, rapport d'image) et `social_platform_formats` (formats par réseau, durée d'une story) viennent de la base ; la limite de légende de chaque réseau est dans `social_platforms.max_description_length`. `GET /referentials/formats` les sert ; le composeur et le générateur n'ont plus de liste écrite ; le serveur refuse (422) un format inconnu, désactivé ou qu'un réseau n'accepte pas. `format_code` des publications et des demandes de génération est une clé étrangère vers `formats.code` |

Fait hors liste, dans la migration `0017` (PR 44) : les tables `languages` (Français, Anglais) et `publication_types` (cinq types), qui font partie du lot S1.

### 1.3 Reste à faire

Corrections : 1 restante sur 2.

| N° | Priorité | Page | Possible |
|---|---|---|---|
| SOC-2 | 3 · Confort | Menu « Gestion outils tierces » | Lien : maintenant ; écran : après S1 |

Lot S1, restant : `ai_task_types` et `tools_platforms` (elles servent aux lots I et W/N). `formats` et `social_platform_formats` sont faites. La liste de `publication_types` reste « À valider » dans la conception. Préalable 2 (tables de publications présentes en local) : à faire avant d'appliquer la `0020`.
Hors du plan : `currentFormatSpec` du générateur garde les dimensions en pixels de chaque format dans le code.

## 2. Prompts et modèles IA

### 2.1 Aujourd'hui

| Constat sur `main` et la base locale | Conséquence |
|---|---|
| Une seule table `ai_prompts` (9 lignes), prompts système et gabarits mélangés | Un prompt système ne peut pas être partagé explicitement |
| « Modifier » remplace le contenu d'une version existante | On ne peut plus savoir quel texte a produit un contenu |
| Les gabarits actifs utilisent `{{cible}}`, `{{duree}}`, `{{lien_inscription}}`, `{{nom_formation}}` et `{{date_evenement}}`, que le code ne remplit pas | Ces marqueurs partent tels quels au modèle |
| La génération ne lit que `publication_description` et `image_generation` | Les autres prompts ne sont pas lus |
| Sans version par défaut, un texte écrit dans le code prend le relais | Le prompt envoyé n'est pas celui qu'on administre |
| `ai_models` est le catalogue OpenRouter (431 modèles), avec affectations par tâche, clés et espaces de travail | Structure différente de la conception |

### 2.2 Tables cibles

| Table | Colonnes (hors clé et dates) |
|---|---|
| `ai_system_prompts` | `id_ai_task_types`, `code`, `name`, `description`, `is_enabled`, `id_users_created_by`, `deleted_at` |
| `ai_system_prompt_versions` | `id_ai_system_prompts`, `id_languages`, `version_number`, `system_prompt_text`, `change_note`, `is_in_service`, `id_users_created_by` |
| `ai_prompt_templates` | `id_ai_task_types`, `id_ai_system_prompts`, `id_ai_models_default`, `id_publication_types`, `code`, `name`, `is_enabled`, `id_users_created_by`, `deleted_at` |
| `ai_prompt_template_versions` | `id_ai_prompt_templates`, `id_languages`, `version_number`, `prompt_template`, `variables_schema_json`, `output_schema_json`, `change_note`, `is_in_service`, `id_users_created_by` |

Proposé : versions non modifiables (déclencheur) ; une seule version en service par entité et par
langue ; version unique par entité, langue et numéro.

Ces tables remplacent `ai_prompt_tasks` et `ai_prompt_variables`, que je proposais avant : les
variables sont décrites dans `variables_schema_json`.

### 2.3 Modèles IA : adapter sans remplacer

| Conception | Proposé |
|---|---|
| `ai_models` avec fournisseur, type de tâche, tarifs numériques, `is_default` | Garder le catalogue OpenRouter actuel, qui est synchronisé |
| `ai_task_types` : `text_generation`, `image_generation`, `image_description`, `rag_embedding` | Les créer et y rattacher `ai_task_assignments`, qui porte déjà ces quatre tâches et sert de modèle par défaut |
| `ai_providers` | Ne pas la créer pour l'instant : `provider_slug` suffit |

### 2.4 Reprise des données

| Existant | Devient |
|---|---|
| 6 lignes système | 5 `ai_system_prompts` et 6 versions |
| 3 lignes gabarit | 3 `ai_prompt_templates` et 3 versions |
| `task_code` | `code` de l'entité, rattachée à un type de tâche |
| `is_default` | `is_in_service`, langue française |
| `title` d'une version | `change_note` |

Rattachement proposé : `publication_description`, `message_reply` et `rag_synthesis` à
`text_generation` ; les deux tâches d'image à leur type du même nom.

### 2.5 Lots

| Lot | Contenu | Terminé quand |
|---|---|---|
| I1 | Quatre tables, déclencheurs, reprise des 9 prompts | Chaque ancien prompt actif a sa version en service |
| I2 | Service, routes et écrans sur le nouveau modèle ; retrait d'`ai_prompts` | Changer un texte crée une version ; la génération lit la version en service |
| I3 | Variables contrôlées par `variables_schema_json` et remplies depuis le brief | Aucun `{{...}}` ne part au modèle |

**À corriger sans attendre I3** : ne plus envoyer de marqueur non rempli.

### 2.6 Corrections

IA-1, IA-2, IA-5 et IA-6 sont appliquées (✅) sur la branche `claude/corrections-prompts-ia`
(PR 44) : voir [le rapport](rapport-corrections-IA.md). Les constats de 2.1 décrivent l'état d'avant. La
migration `0017` crée déjà `languages` et `publication_types` : le lot S1 n'a plus à le faire,
et I1 reprendra les colonnes ajoutées à `ai_prompts`.

| N° | Priorité | Page | À corriger ou ajouter | Possible |
|---|---|---|---|---|
| IA-1 ✅ | 1 · Critique | `/admin/prompts/templates`, génération | Cinq variables des gabarits actifs partent telles quelles au modèle : ne plus envoyer de marqueur non rempli | ✅ Appliquée le 01/12 (PR 44) |
| IA-2 ✅ | 2 · Importante | `/admin/prompts/system`, `/admin/prompts/templates` | « Modifier » écrase le texte : créer une nouvelle version et garder l'ancienne | ✅ Appliquée le 01/12 (PR 44) |
| IA-3 | 2 · Importante | Menu « Modèles IA » (`/modeles-ia`) | Il ouvre un écran à données fictives, sans contrôle de droit : pointer vers `/modeles-ia_v2` et retirer l'ancien | Maintenant |
| IA-4 | 2 · Importante | `/admin/prompts/templates` | Ajouter la liste des variables permises et refuser les inconnues | Après I3 |
| IA-5 ✅ | 2 · Importante | `/admin/prompts/system`, `/admin/prompts/templates` | Ajouter la langue par version, le prompt système lié au gabarit, le type de publication et le modèle par défaut | ✅ Appliquée le 01/12 sur `ai_prompts` (PR 44) |
| IA-6 ✅ | 3 · Confort | `/admin/prompts/system`, `/admin/prompts/templates` | Signaler les tâches dont la génération ne lit pas les prompts | ✅ Appliquée le 01/12 (PR 44) |

### 2.7 Corrigé

Quatre corrections sur six, sur la branche `claude/corrections-prompts-ia` (PR 44). Détail : [le rapport](rapport-corrections-IA.md).

| N° | Ce qui a été fait |
|---|---|
| IA-1 ✅ | Une variable non remplie devient « [non précisé] », avec la consigne de ne rien inventer : plus aucun `{{...}}` n'est envoyé au modèle |
| IA-2 ✅ | Modifier le texte, la langue ou un lien crée une version et garde l'ancienne |
| IA-5 ✅ | Langue par version, prompt système lié, type de publication et modèle par défaut, sur la table `ai_prompts` ; une version en service par tâche et par langue |
| IA-6 ✅ | Étiquette « Non lu par la génération » et bandeau sur les tâches concernées |

Fait hors liste, dans la même PR :

- **Consignes des médias de référence** : tâche `reference_media_usage`, une consigne facultative par nature de média (logo, personne…) et par langue, ajoutée au prompt du visuel quand un média de cette nature est joint (pas à la retouche). Consignes de départ pour les logos de partenaires et les intervenants.
- Les 11 retours de revue de CodeRabbit sont appliqués (liens archivés, verrous, coût, modèle sans entrée image, écran des prompts, générateur).
- Tables `languages` et `publication_types` (voir 1.2).

### 2.8 Reste à faire

Corrections : 2 restantes sur 6.

| N° | Priorité | Page | Possible |
|---|---|---|---|
| IA-3 | 2 · Importante | Menu « Modèles IA » (`/modeles-ia`) | Maintenant |
| IA-4 | 2 · Importante | `/admin/prompts/templates` | Après I3 |

Lots :

- **I1** : les quatre tables (`ai_system_prompts`, `ai_system_prompt_versions`, `ai_prompt_templates`, `ai_prompt_template_versions`), les déclencheurs de versions non modifiables et la reprise des 9 prompts. Non commencé : `ai_prompts` reste une table unique, étendue de colonnes.
- **I2** : service, routes et écrans sur le nouveau modèle, retrait d'`ai_prompts`. Le service ne réécrit plus un texte, mais la base ne l'interdit pas encore.
- **I3** : variables remplies depuis le brief et contrôlées par `variables_schema_json`. Cinq variables des gabarits de départ restent « [non précisé] » (`cible`, `duree`, `lien_inscription`, `nom_formation`, `date_evenement`).

## 3. Génération de contenu

### 3.1 Aujourd'hui

| Constat sur `main` | Où |
|---|---|
| Les textes générés ne sont pas enregistrés | `ai_models/service.py`, `generer_textes_publication` |
| Le coût et les jetons sont affichés puis perdus | même fichier |
| Les visuels vont dans `media`, sans dimensions, seulement si R2 répond | `_stocker_image_publication` |
| « Créer la publication » affiche un message mais ne crée rien | `publication-generator-v2.ts`, `finalizePublication` |
| L'option « base de connaissances » est ignorée par le service | `use_knowledge_base` |
| Tons et angles sont écrits dans le code | `inspiring`, `direct`, `funny`, `professional` ; Annonce, Bénéfice, Question |
| Ancien écran `/publications/generer` à données fictives | `app.routes.ts` |
| Générer demande seulement d'être connecté | `ai_models/router.py` |

### 3.2 Tables de référence (lot G1)

| Table | Colonnes propres | Valeurs de la conception |
|---|---|---|
| `generation_object_types` | `default_proposal_count`, `allows_media`, `is_enabled` | publication (3), message (1), newsletter (1, désactivé) |
| `tones` | `prompt_fragment`, `is_enabled` | professionnel, inspirant, direct, pédagogique, enjoué, troll (désactivé) |
| `generation_text_angles` | `prompt_fragment`, `is_enabled` | exemples : factuel, storytelling, question |
| `generation_run_statuses` | | en attente, en cours, terminé, échec, annulé |

### 3.3 Tables de données (lot G2)

| Table | Colonnes (hors clé et dates) |
|---|---|
| `generation_requests` | `id_users_created_by`, `id_generation_object_types`, `id_publication_types`, `id_tones`, `id_languages`, `id_formats`, `id_webinars` (`id_meetings` dans la conception, facultatif), `subject`, `visual_description`, `hashtags_min`, `hashtags_max`, `uses_knowledge_base`, `event_starts_at`, `registration_url`, `type_metadata_json` |
| `generation_request_platforms` | `id_generation_requests`, `id_social_platforms`, `is_shared_selection` ; unique (demande, réseau) |
| `generation_request_media_references` | `id_generation_requests`, `id_media_references`, `usage_hint`, `sort_order` |
| `generation_runs` | `id_generation_requests`, `id_ai_models`, `id_ai_system_prompt_versions`, `id_ai_prompt_template_versions`, `id_generation_run_statuses`, `run_scope`, `run_number`, `variables_values_json`, `rendered_system_prompt`, `rendered_user_prompt`, `raw_response_json`, `input_tokens`, `output_tokens`, `cost_usd`, `duration_ms`, `error_message`, `started_at`, `finished_at` |
| `generation_run_rag_sources` | `id_generation_runs`, `document_chunk_ref`, `similarity_score`, `rank_position` |
| `generation_proposals` | `id_generation_requests`, `id_generation_request_platforms`, `id_generation_runs`, `id_generation_text_angles`, `proposal_batch_number`, `slot_number`, `initial_content`, `edited_content`, `hashtags_json`, `is_selected`, `is_selected_for_all_platforms` |
| `generation_visuals` | `id_generation_requests`, `id_generation_runs`, `id_media`, `id_generation_visuals_parent`, `visual_batch_number`, `slot_number`, `version_number`, `retouch_prompt`, `is_selected` |

Conséquences par rapport à ma proposition précédente :

- une correction de texte s'écrit dans `edited_content` ; `initial_content` ne change pas ;
- les visuels ont leur table, avec l'arbre des retouches ;
- les informations d'événement du brief remplissent les variables des prompts (I3).

### 3.4 Écarts avec l'écran actuel

| Conception | Écran `generer_v2` |
|---|---|
| Type de publication et champs attendus | Absents |
| 3 visuels proposés, puis retouches | Un visuel à la fois |
| Sélection d'une proposition par réseau, ou commune à tous | Par réseau |
| Webinaire lié | À ajouter |

### 3.5 Lots

| Lot | Contenu | Terminé quand |
|---|---|---|
| G1 | Quatre tables de référence | Les listes de l'écran viennent de la base |
| G2 | Sept tables, module `backend/app/modules/generation`, enregistrement par les routes actuelles | Un appel réussi ou en échec laisse une trace avec son coût |
| G3 | Écran : type de publication, webinaire, 3 visuels, retouches, reprise d'une demande | Recharger la page ne perd aucune proposition |

Le bouton « Créer la publication » crée une publication du nouveau cycle (GEN-2, lien définitif fait au lot P3b, migration `0022`).

### 3.6 Corrections

| N° | Priorité | Page | À corriger ou ajouter | Possible |
|---|---|---|---|---|
| GEN-1 ✅ | 1 · Critique | Menu « Générer une publication » | Il ouvre l'ancien écran à données fictives (`/publications/generer`) : pointer vers `/publications/generer_v2` et retirer l'ancien | ✅ Appliquée le 02/12 (branche `claude/generation-historique`) |
| GEN-2 ✅ | 1 · Critique | `/publications/generer_v2`, récapitulatif | « Créer la publication » annonce qu'elle est prête mais ne crée rien : la créer réellement, ou désactiver le bouton | ✅ Appliquée le 02/12 sur l'API actuelle : la publication est créée ; le lien définitif est fait (P3b : elle est créée sur le nouveau cycle) |
| GEN-3 ✅ | 2 · Importante | API `/generation/texts`, `/generation/visual` | Exiger le droit `create_publications` (décision D5) | ✅ Appliquée le 02/12 (branche `claude/generation-historique`) |
| GEN-4 ✅ | 2 · Importante | `/publications/generer_v2`, visuel | Si R2 ne répond pas, le visuel n'est pas enregistré et l'écran ne le signale pas | ✅ Appliquée le 02/12 (branche `claude/generation-historique`) |
| GEN-5 ✅ | 2 · Importante | `/publications/generer_v2`, brief | L'option « base de connaissances » est sans effet : la désactiver et le dire | ✅ Appliquée le 02/12 (branche `claude/generation-historique`) |
| GEN-6 ✅ | 2 · Importante | `/publications/generer_v2` | Conserver les briefs, les propositions et les coûts ; permettre de reprendre une demande | ✅ Appliquée le 02/12 (branche `claude/generation-historique`) |
| GEN-7 ✅ | 2 · Importante | `/publications/generer_v2`, brief | Ajouter le type de publication, le webinaire lié et les informations d'événement | ✅ Appliquée le 02/12 (branche `claude/generation-historique`) |
| GEN-8 ✅ | 3 · Confort | `/publications/generer_v2`, visuel | Proposer trois visuels puis les retouches ; permettre une sélection commune aux réseaux | ✅ Appliquée le 02/12 (1 à 3 variantes, retouches en arbre, texte repris pour tous les réseaux) |
| GEN-9 ✅ | 3 · Confort | `/publications/generer_v2`, brief | Lire les tons, angles et langues depuis la base | ✅ Appliquée le 02/12 (branche `claude/generation-historique`) |
| GEN-10 ✅ | 3 · Confort | Génération de visuels | Enregistrer la largeur et la hauteur dans `media` | ✅ Appliquée le 02/12 (branche `claude/generation-historique`) |

### 3.7 Corrigé

Les dix corrections GEN-1 à GEN-10, plus l'historique des générations demandé en parallèle.
Branche `claude/generation-historique`, migration `0018`. Détail :
[le rapport](rapport-generation-de-contenu.md).

| N° | Ce qui a été fait |
|---|---|
| GEN-1 ✅ | L'ancien écran à données fictives est supprimé. Le menu ouvre `/publications/generer`, qui crée une demande et redirige vers `/publications/generer/:id`. `generer_v2` redirige vers la nouvelle adresse |
| GEN-2 ✅ | « Créer la publication » crée réellement la publication (textes retenus par réseau, visuel, date, hashtags) sur l'API actuelle ; la demande passe en « terminée » et devient lecture seule |
| GEN-3 ✅ | Toutes les routes de génération, nouvelles et anciennes (`/openrouter/generation/*`), exigent le droit `create_publications` ; le menu masque l'entrée sans ce droit |
| GEN-4 ✅ | Un visuel que le stockage n'a pas pu enregistrer est refusé avec un message clair, et l'essai est marqué en échec avec ce message ; le coût de l'appel perdu n'est pas relevé |
| GEN-5 ✅ | L'option « base de connaissances » est grisée, avec l'explication |
| GEN-6 ✅ | Le brief, les textes, les visuels, les prompts envoyés et les coûts sont écrits au fil des étapes (`generation_requests` et tables liées) ; recharger la page ou revenir par l'historique reprend à l'étape atteinte |
| GEN-7 ✅ | Type de publication, webinaire lié (qui reprend titre, date et lien), nom de la formation, date, lien d'inscription, public et durée remplissent les variables des prompts : plus de `[non précisé]` quand le brief est complet |
| GEN-8 ✅ | 1 à 3 variantes par génération, retouches en arbre (chaque retouche garde son parent), « Pour tous les réseaux » reprend un texte et le retient partout |
| GEN-9 ✅ | Tons (`tones`), angles (`generation_text_angles`) et langues (`languages`) viennent de la base, avec leur consigne de prompt |
| GEN-10 ✅ | Largeur et hauteur des visuels générés sont lues sur le fichier et enregistrées dans `media` |

Demandes de la session, faites en plus :

- **Adresse par génération** : `/publications/generer/:id`.
- **Étape du visuel manuelle** : plus de génération automatique ; un bouton « Générer N visuels »,
  le choix des médias de référence, « Voir le prompt » (aperçu sans appel au modèle, y compris sans
  clé OpenRouter) et le changement de format.
- **Historique des générations** (`/publications/generations`) : qui, quoi, quand, avec quel modèle,
  combien de jetons et pour quel coût ; chaque essai montre ses prompts tels qu'envoyés ; « Reprendre »
  pour une génération inachevée ; « Toute l'équipe » pour qui a le droit de relire les publications.

### 3.8 Reste à faire

Corrections : 0 restante sur 10.

Ce qui n'a pas été fait du lot G, volontairement :

- **G1** ✅ : `generation_object_types` est créée (migration `0020` : publication, message, newsletter désactivée) et chaque
  demande en garde le type ; seul « publication » a un écran. `formats` est faite (SOC-1).
- **G2** : `generation_run_rag_sources` (aucune base de connaissances : attend le dépôt de documents, RAG-1) ; les essais
  citent les versions de prompts par `ai_prompts`, en attendant I1 et I2.
- **Création de la publication** : le lien définitif vers les médias est fait (P3b, `publication_media`) ; les
  variantes par réseau restent à faire (MED-1).
- **Base de connaissances** : option grisée tant que le dépôt des documents n'est pas conçu (RAG-1).
- **Routes sans état** `/openrouter/generation/texts` et `/visual` : protégées mais plus utilisées par
  l'écran ; à retirer quand plus aucun script ne les appelle.
- **Variantes** : les trois visuels partent l'un après l'autre, pas en parallèle.
- **Hors module** : les routes d'écriture de Publications contrôlent désormais les droits (PUB-1 ✅).

## 4. Publications

### 4.1 Aujourd'hui

| Constat sur `main` | Conséquence |
|---|---|
| `publication_workflows` : réseaux et médias en JSON, une date, un statut | Pas de suivi par réseau |
| L'écran de création n'envoie que le nom, le type, la taille et la durée des fichiers | Les médias ne sont pas conservés |
| La cible est un réseau, pas un compte | Impossible de choisir entre deux comptes d'un même réseau |
| « Publier maintenant » passe au statut « publiée » ; aucun appel à un réseau trouvé dans le module | Le statut ne reflète pas un envoi réel |

À préserver : 11 routes, notifications, import des posts, statistiques et droits `*_publications`.

### 4.2 Tables

`formats` et `social_platform_formats` viennent de S1, `format_mappings` de C1. Restent neuf tables :

| Table | Contraintes à porter |
|---|---|
| `publication_statuses`, `delivery_statuses`, `publication_event_types`, `delivery_event_types` | `code` unique |
| `publications` | statut et format obligatoires ; `title` ajouté (proposé) |
| `publication_targets` | unique (publication, compte) ; `id_social_posts` unique ; `id_generation_proposals` facultatif |
| `publication_media` | unique (publication, position) et (publication, média) ; position ≥ 1 |
| `history_publications`, `history_publication_targets` | en ajout seul, protégés par déclencheur |

La migration `0005_publications.py` (branche `claude/discussion-context-33b58a`) sert de modèle.

Une proposition retenue est un texte. Le visuel retenu (`generation_visuals`) rejoint la publication
par `publication_media`.

### 4.3 Correspondances

| Statut sur `main` | Cible |
|---|---|
| `draft` | `draft` (proposé : absent de la conception) |
| `review` | `pending_review` |
| `changes_requested` | `needs_correction` |
| `approved`, `scheduled`, `published`, `failed` | identiques |
| `partiallyPublished` | `partially_published` |
| `withdrawn` | `cancelled` avant envoi, `removed` après (proposé) |
| (absent) | `publishing` |

| Événement sur `main` | Cible |
|---|---|
| `created` | `created` (proposé, pour le brouillon) |
| `submitted` | `created_submitted` la première fois, puis `submitted` |
| `comment` | `comment` (proposé) |
| `changes_requested` | `correction_requested` |
| `approved`, `scheduled`, `published`, `failed` | identiques |
| `modified` | `content_modified` après approbation ; `description_edited` sur la cible |
| `withdrawn` | `cancelled` ou `removed` |
| (absent) | `sent`, `partially_published`, `retried` |

### 4.4 API

Les chemins restent. Le contenu de la création et de la modification change :

| Aujourd'hui | Cible |
|---|---|
| `platform_codes`, `captions_by_platform`, `scheduled_at` | `targets[]` : compte, légende, date, proposition IA |
| `media_items` (métadonnées seules) | `media_ids[]` ordonnés, déposés d'abord dans la Médiathèque |
| `hashtags` | intégrés à la légende (proposé) |
| `/{id}/approve` | contrôle de version (409) et règle « valider ses propres publications » |

Une seule fonction de service écrit la ligne et le journal, dans la même transaction.

### 4.5 Lots

| Lot | Contenu | Terminé quand |
|---|---|---|
| P1 ✅ | Neuf tables, modèles, valeurs de référence | La base refuse de modifier un journal |
| P2 ✅ | Service et routes, notifications conservées | Tests des scénarios A à D du document (le document n'en contient pas d'autres) |
| P3a ✅ | Création par compte visé et détail de validation sur `/publications-v2` ; liste du nouveau cycle (`/publications/cycle`) | Une publication créée arrive en validation, s'approuve, se corrige et s'annule depuis l'écran |
| P3b ✅ | Liste générale (avec les posts importés), statistiques, calendrier, tableau de bord, bouton du générateur (migration `0022`) | Un texte généré arrive en validation avec son visuel |
| W3 ✅ | Lien d'un webinaire vers une publication du cycle (`meeting_publications`), et événement lié dans l'écran de création (migration `0027`) | Une publication est rattachée à un webinaire avec son rôle |
| P4 ✅ (envoi) | Connecteur et planificateur sur les comptes visés ; Facebook d'abord (connecteur existant) | Un compte dû part, son résultat est journalisé, la publication passe à publiée, partiellement publiée ou en échec. **Un post réel sur une page de test reste à faire** |
| P5 ✅ | Retrait de `publication_workflows` et de son journal (migration `0023`) | Plus aucune référence |
| P6 ✅ | Refus d'une publication (D19, règles D21) : statut et événement « refusée », service, route, bouton sur la fiche, liste, notification (migration `0025`) | Un relecteur refuse avec un motif, l'auteur est prévenu, la publication ne repart pas |
| P7 ✅ | `review_publications` réunit valider, refuser, publier et demander une correction (D18, migration `0024`) | Plus aucune référence à `publish_publications` ; qui relit programme, reprogramme, relance, annule et importe |

Jusqu'à P4, l'écran indique que rien n'est envoyé. Les notifications
existantes pointent vers les anciens identifiants : `publication_workflows` est vide en local, à
vérifier ailleurs avant P5.

### 4.6 Corrections

| N° | Priorité | Page | À corriger ou ajouter | Possible |
|---|---|---|---|---|
| PUB-1 ✅ | 1 · Critique | API `/publications` (écritures) | Aucun droit exigé, être connecté suffit pour créer, modifier ou approuver : exiger `create_publications`, `review_publications`, `publish_publications` et `validate_own_publications`, et masquer les boutons non permis | ✅ Appliquée le 02/12 (branche `claude/publications-corrections`) : droits exigés sur chaque route d'écriture, boutons masqués selon `allowed_actions` |
| PUB-2 ✅ | 1 · Critique | `/publications/:id`, API de modification | L'API laisse modifier une publication approuvée ou programmée sans changer son statut : la renvoyer en validation | ✅ Appliquée le 02/12 (branche `claude/publications-corrections`) : modifier le contenu d'une publication approuvée, programmée ou en échec la renvoie en validation |
| PUB-3 ✅ | 1 · Critique | `/publications/nouvelle` | Les fichiers ajoutés ne sont pas envoyés : les déposer dans la Médiathèque et garder leur identifiant | ✅ Appliquée le 02/12 : fichiers déposés dans la Médiathèque, `id_media` gardé ; le lien définitif (`publication_media`) est fait (P3a) |
| PUB-4 ✅ | 1 · Critique | `/publications/:id` | La confirmation passe la publication à « publiée » sans envoi aux réseaux : indiquer clairement que rien n'est envoyé | ✅ Appliquée le 02/12 : plus aucun message « publiée » sans envoi ; l'écran dit ce qui s'est passé (envoi activé ou non) |
| PUB-5 ✅ | 1 · Critique | `/publications/nouvelle`, événement lié | La liste des webinaires est fictive et le choix n'est pas enregistré : retirer le champ, ou lire les vrais webinaires et enregistrer le lien | ✅ Appliquée le 02/12 : vrais webinaires et rôle de la publication, lien enregistré ; lien définitif fait par W3 le 03/12 |
| PUB-6 ✅ | 2 · Importante | `/publications/nouvelle`, réseaux | La liste est fictive : proposer les comptes réellement raccordés | ✅ Appliquée le 02/12 : seuls les réseaux raccordés sont proposés, avec le nom du compte ; les cibles par compte sont faites (P3a) |
| PUB-7 ✅ | 2 · Importante | `/publications/nouvelle`, programmation | La date par défaut (12/10/2026) est passée et rien ne la contrôle : exiger une date future, à l'écran et dans l'API | ✅ Appliquée le 02/12 : date future exigée à l'écran et dans l'API ; la date par défaut est demain |
| PUB-8 ✅ | 2 · Importante | `/publications/:id` | Aucune action ne permet d'annuler ou de retirer une publication | ✅ Appliquée le 02/12 : retrait de la publication entière, avec motif ; le retrait par cible attend P2 |
| PUB-9 ✅ | 2 · Importante | `/publications/:id`, modification | Seuls titre, légende et validateur se modifient : ajouter médias, réseaux, date et légende par réseau | ✅ Appliquée le 02/12 : médias, réseaux, date, légende par réseau, événement et format se modifient (ajouter un fichier demande le droit `manage_media`) |
| PUB-10 ✅ | 2 · Importante | Programmation | Aucune tâche n'envoie les publications à l'heure prévue | ✅ Appliquée le 02/12 : une boucle envoie les publications échues ; désactivée par défaut, Facebook seul |

### 4.7 Corrigé

Les dix corrections PUB-1 à PUB-10. Branche `claude/publications-corrections`, migration `0019`.
Détail : [le rapport](rapport-publications.md).

| N° | Ce qui a été fait |
|---|---|
| PUB-1 ✅ | Créer et modifier demandent `create_publications` (auteur seulement), relire et demander une correction `review_publications`, approuver `review_publications` et ne pas être l'auteur (sauf `validate_own_publications`), programmer, envoyer, relancer `publish_publications`, commenter `read_publications`. L'import demande `publish_publications`. Le serveur renvoie `allowed_actions` : l'écran n'affiche que les boutons permis, la route et le menu « Créer une publication » sont protégés |
| PUB-2 ✅ | Modifier le contenu d'une publication approuvée, programmée ou en échec la renvoie en validation, avec une ligne « modifiée » au journal. Changer seulement la date reste possible pour qui a le droit de programmer |
| PUB-3 ✅ | Les fichiers sont déposés dans la Médiathèque à l'envoi ; la publication garde leur `id_media` et le serveur relit nom, genre, taille et dimensions. Un média absent de la Médiathèque est refusé (422) |
| PUB-4 ✅ | Approuver ne dit « publiée » que si un envoi a réussi. Sans envoi activé, la publication est « approuvée » (ou « programmée » avec une date), avec un bandeau, une note au journal et une notification qui disent que rien n'est parti |
| PUB-5 ✅ | La liste vient des vrais webinaires ; le choix et le rôle de la publication (promotion, compte rendu, rediffusion, autre) sont enregistrés, et le webinaire reçoit le lien vers la publication une fois envoyée |
| PUB-6 ✅ | Les réseaux proposés sont ceux qui ont un compte raccordé, avec son nom ; sans compte, l'écran le dit |
| PUB-7 ✅ | Une date passée est refusée (422) à la création, à la modification, à la soumission et à l'approbation ; l'écran bloque l'envoi, propose demain 09:00 et fixe un minimum |
| PUB-8 ✅ | « Retirer » abandonne la publication avant son départ (auteur avant approbation, ou droit de programmer) ; les envois en attente sont annulés et l'auteur est prévenu. Une publication déjà publiée ne se retire pas |
| PUB-9 ✅ | La modification couvre titre, légende, légende par réseau, réseaux, médias, événement lié, validateur et date (effaçable) ; qui ne fait que programmer ne voit que la date |
| PUB-10 ✅ | Une boucle (`PUBLICATION_SENDING_ENABLED`, désactivée par défaut) envoie à l'heure, réseau par réseau, et passe la publication à « publiée », « partiellement publiée » ou « en échec ». « Relancer l'envoi » remet les échecs en file. Seul Facebook est écrit |

Ajouté en même temps : la table `publication_workflow_deliveries` (un envoi par publication et par
réseau : état, identifiant et lien du post, erreur, essais), le détail des envois sur la page de la
publication, et les cinq droits de publication créés par la migration au lieu d'être supposés.

Fait hors liste, lot P1 (migration `0021`, branche `claude/publications-p1`). Détail : [le rapport](rapport-publications-p1.md).

| Table | Rôle |
|---|---|
| `publication_statuses`, `delivery_statuses` | Statuts d'une publication (11) et d'une cible (7), avec l'ordre d'affichage |
| `publication_event_types`, `delivery_event_types` | Vocabulaire des deux journaux (15 et 12 types) |
| `publications` | Le contenu commun : statut, format, titre |
| `publication_targets` | Un compte visé : légende, date de départ, statut, post paru, texte IA d'origine |
| `publication_media` | Les médias, à leur place dans le carrousel (place et média uniques) |
| `history_publications`, `history_publication_targets` | Journaux **en ajout seul** : un déclencheur refuse toute modification ou suppression, y compris pour le propriétaire de la base |

Les neuf tables vivent à côté de `publication_workflows`, que rien ne remplace avant P3 et P5.

Fait hors liste, lot P2 (branche `claude/publications-p2`, empilée sur P1, aucune migration). Détail : [le rapport](rapport-publications-p2.md).

| Élément | Ce qui a été fait |
|---|---|
| Service `cycle_service.py` | Une seule fonction écrit la ligne et son journal par publication, une seule par cible. Création (brouillon ou soumise), modification, soumission, correction demandée, approbation avec verrou de version (409), programmation, modification par cible selon l'étape, annulation de la publication ou d'une cible, relance d'une cible en échec, commentaire, lecture, liste |
| Routes `cycle_router.py` | Sous `/api/v1/publications-v2` (préfixe provisoire : `/publications` appartient à l'ancien module jusqu'à P5) |
| Droits | `create_publications` pour créer et soumettre (auteur seulement), `review_publications` pour relire, `validate_own_publications` pour approuver la sienne, `publish_publications` pour programmer, reprogrammer, relancer, annuler après approbation |
| Notifications | Conservées : demande de validation, correction, approbation, annulation. Type d'entité `publication_cycle` ; le lien ouvre `/publications/cycle/{id}` (corrigé en P3a) |
| Tests | 32 tests : scénarios A à D, droits, verrou de version, dates et légendes, correction avec retrait d'un compte, annulation en cascade, relance, notifications, liste |

Fait hors liste, lot P3a (branche `claude/publications-p2`, empilée sur la PR 54). Détail : [le rapport](rapport-publications-p3a.md).

| Élément | Ce qui a été fait |
|---|---|
| Création | `/publications/nouvelle` envoie à `/publications-v2` : un compte visé par compte raccordé du réseau choisi, avec sa légende et la date de départ ; brouillon ou envoi à la validation |
| Détail | `/publications/cycle/:id` : comptes visés avec journal par compte, médias, journal de la publication, gestes selon `allowed_actions` (envoyer, approuver, corriger, programmer, commenter, annuler, relancer, modifier légende et date) |
| Liste | `/publications/cycle` : statut, réseaux, premier départ, auteur ; filtres statut et « mes publications » ; entrée « Cycle de validation » au menu |
| Retiré de l'écran de création | Le choix du validateur (les personnes qui relisent sont toutes prévenues), « Maintenant » (une date à venir est exigée) et l'événement lié (le lien définitif attend W3) |
| À signaler | La liste générale, les statistiques, le calendrier et le tableau de bord étaient encore sur l'ancien module : P3b |

Fait hors liste, lot P3b (branche `claude/publications-p2`, migration `0022`). Détail : [le rapport](rapport-publications-p3b.md).

| Élément | Ce qui a été fait |
|---|---|
| Liste, statistiques | `GET /publications` et `/publications/stats` lisent aussi les publications du cycle (`cycle_resumes.py`), avec la source « cycle » et le vocabulaire de statut de la liste ; un post importé qui est l'envoi d'une cible ne compte qu'une fois ; le filtre « Créées dans IAGORA » couvre l'ancien circuit et le cycle |
| Écrans | La liste, le calendrier et le tableau de bord ouvrent la fiche du cycle (`/publications/cycle/:id`) pour ces lignes ; les compteurs fictifs de la liste (4, 7, 2) viennent maintenant des statistiques |
| Générateur | « Créer la publication » crée une publication du cycle : un compte visé par compte raccordé du réseau, légende du texte retenu, texte IA d'origine, visuel retenu ; brouillon par défaut. Migration `0022` : `generation_requests.id_publications` référence `publications` ; les anciens liens passent dans `id_publication_workflows` |
| Laissé de côté | Le lien d'événement (webinaire) : lot W3. L'ancien circuit reste lisible (lignes « workflow ») jusqu'à P5 |

Fait hors liste, lot P4 (branche `claude/publications-p2`, aucune migration). Détail : [le rapport](rapport-publications-p4.md).

| Élément | Ce qui a été fait |
|---|---|
| Planificateur | `cycle_envoi.py` : même boucle que l'ancien répartiteur (`PUBLICATION_SENDING_ENABLED`), qui traite aussi les comptes visés dont l'heure est venue. Trois temps validés en base : le compte passe à « en cours » avec `sent` ; le réseau est appelé compte par compte ; le résultat (`published` ou `failed`) est validé tout de suite |
| Connecteur | Celui de Facebook (texte, une image, une vidéo ; carrousel refusé). Les autres réseaux échouent avec un message qui le dit, jamais simulés |
| Résultat | Compte publié : le post est gardé dans `social_posts` et rattaché au compte (`id_social_posts`), repris tel quel par l'import. La publication devient `published`, `partially_published` ou `failed`, l'auteur est prévenu |
| Jamais deux fois | Un compte en échec ne repart que par « Relancer » (personne qui publie). Un résultat inconnu (délai dépassé, serveur arrêté) est un échec marqué « à vérifier » (`uncertain`), jamais renvoyé tout seul |
| Journal | Les lignes `sent`, `published`, `failed` n'ont aucune personne |
| Écran | La fiche dit si l'envoi est activé sur le serveur (`sending_enabled`), signale les comptes « à vérifier » |

Laissé pour plus tard : le retrait **après envoi** (`removed`) demande un appel au réseau, il attend P4. Le planificateur et le connecteur n'écrivent pas encore sur les cibles : les tests simulent leurs écritures. La liste, les statistiques et l'import restent sur l'ancien module.

### 4.8 Reste à faire

Corrections : 0 restante sur 10.

Ce qui n'a pas été fait du lot P, volontairement :

- **P3, P5, P6, P7** : faits. L'ancien circuit est retiré ; les routes du cycle gardent le préfixe `/publications-v2`, la liste
  générale, les statistiques et l'import restent sous `/publications`. La migration `0023` refuse de passer s'il reste des
  lignes dans les anciennes tables.
- **P4** : l'envoi est écrit sur les comptes visés (voir 4.7). Seul Facebook est branché (texte, une image, une vidéo ; le carrousel est refusé). Instagram,
  LinkedIn et TikTok échouent avec un message qui le dit, ils ne sont jamais simulés. Aucun essai sur une page réelle ; le retrait après envoi (`removed`) n'est pas fait.
- **Envoi** : désactivé par défaut. Pour l'activer : `PUBLICATION_SENDING_ENABLED=true`. La boucle tourne dans le
  processus de l'API ; avec plusieurs processus, le verrouillage de ligne évite les doubles envois.
- **Dépôt des médias** : D12 ✅ appliquée. Un auteur qui n'a que `create_publications` peut joindre un fichier ; les
  écrans (création, détail) et `POST /media` acceptent `manage_media` ou `create_publications`.
- **Options** : `/publications/options` demande `create_publications`.
- **Retrait par cible** et **légende modifiable par cible** : faits côté API en P2 (annulation avant envoi) ; les écrans sont faits (P3a), le retrait après envoi reste à faire.
- **Autres écrans** : les boutons « Créer une publication » du tableau de bord, du calendrier et des notifications
  sont masqués sans le droit ; le calendrier et le tableau de bord lisent désormais l'API (CAL-1 ✅, TDB-1 ✅).

Lots P1 à P7 : faits et dans `main` ; il reste un essai sur une page Facebook réelle et le retrait après envoi.

## 5. Webinaires

La conception nomme l'événement `meetings` (19 tables). La base utilise surtout `webinar_*`.
Proposé : **ne rien renommer** et préfixer les nouvelles tables en `webinar_`.

| Lot | Ajouts (nom de la conception) | Terminé quand |
|---|---|---|
| W1 ✅ | `history_webinars`, `webinar_registration_sources` à la place de la colonne `source` ; présence, désabonnement et langue sur les inscriptions ; drapeaux sur les types et catégories ; sujet de l'intervenant (migration `0026`) | Chaque changement de statut ou report est journalisé |
| W2 ✅ | `webinar_resource_types`, `webinar_resources`, `webinar_recordings` (la colonne `replay_url` est reprise) (migration `0028`) ; API seulement, l'écran est WEB-6 | Un support fichier ou lien s'ajoute à un webinaire |
| W3 ✅ | `webinar_publication_links` reçoit `id_publications` ; une publication ou une adresse (migration `0027`) | Une publication est rattachée avec son rôle |
| W4 ✅ | `webinar_statistic_types`, `webinar_statistics`, `webinar_statistic_values` (migration `0029`) ; API seulement, l'écran est WEB-7. `id_tools_platforms` non créé : `tools_platforms` n'est pas validée | Un relevé Zoom est conservé sans écraser le précédent |

Écarts conservés (proposé) :

| Conception | Base actuelle, gardée |
|---|---|
| `meeting_speakers` par réunion, photos dans `meeting_speaker_media` | Annuaire de 32 personnes, lien `webinar_meeting_speakers`, une photo par personne |
| `meeting_platform_links` | Colonnes Zoom de `webinars` et comptes Zoom |
| 3 statuts, sans brouillon | 4 statuts, avec brouillon (`past` pour « terminé ») |

### 5.1 Corrections

| N° | Priorité | Page | À corriger ou ajouter | Possible |
|---|---|---|---|---|
| WEB-1 ✅ | 2 · Importante | `/webinaires`, fiche | Ajouter « Annuler le webinaire » : le statut existe, aucune action ne le pose | ✅ Appliquée le 03/12 : brouillon ou programmé, motif facultatif au journal ; la réunion Zoom n'est pas supprimée, les inscrits ne sont pas prévenus |
| WEB-2 ✅ | 2 · Importante | `/webinaires/:id/modifier`, fiche | Journaliser les reports et changements de statut, et les afficher | ✅ Appliquée le 03/12 : journal en ajout seul, motif du report, historique sur la fiche |
| WEB-3 | 2 · Importante | Fiche, onglet inscriptions | Ajouter la présence et le désabonnement | Maintenant (W1 fait) |
| WEB-4 ✅ | 2 · Importante | `/inscription/:slug` | IAGORA n'envoie ni confirmation ni rappel : vérifier ce que le site DATUM envoie déjà avant de l'ajouter | ✅ Appliquée le 03/12 (PR 61, N2 et N3) : confirmation selon D27 et rappels, quand l'envoi automatique est activé |
| WEB-5 ✅ | 2 · Importante | Fiche, onglet publications | Choisir une publication existante au lieu de saisir une adresse | ✅ Appliquée le 03/12 : choix dans la liste (PR 56), lien par identifiant depuis W3 |
| WEB-6 | 3 · Confort | Fiche, détail | Ajouter les supports (fichier ou lien) et le compte rendu | Maintenant (W2 fait) |
| WEB-7 | 3 · Confort | `/webinaires`, statistiques | Conserver des relevés datés | Maintenant (W4 fait) |
| WEB-8 ✅ | 3 · Confort | Menu « Webinaires (démo) » | Retirer `/webinaires_prototype` et ses formulaires | ✅ Appliquée le 02/12 (commit `fbac5c6`, constatée le 03/12) |
| WEB-9 ✅ | 2 · Importante | Fiche | Après un report ou une annulation, rien ne rappelle de prévenir les inscrits | ✅ Appliquée le 03/12 (PR 63) : la fiche propose « Prévenir les inscrits », qui ouvre le message prérempli ; l'envoi reste déclenché par une personne |
| WEB-10 ✅ | 3 · Confort | `/newsletter/envois` | L'ancienne date du message de report se recopie à la main | ✅ Appliquée le 03/12 : date que les inscrits connaissent, tirée du journal |
| WEB-11 ✅ | 2 · Importante | `/newsletter/modeles` | Le seul modèle de changement est écrit pour un report : il annonce une « nouvelle séance » même en cas d'annulation | ✅ Appliquée le 03/12 : modèle standard « Annulation — séance », installable seul depuis la fiche |
| WEB-12 ✅ | 2 · Importante | Fiche | Les messages d'un webinaire (rappels, report, annulation…) ne se voient que mêlés aux autres dans la Boîte d'envois | ✅ Appliquée le 04/12 (PR 64) : onglet « Envois » avec les programmés puis l'historique ; « Voir » ouvre l'envoi |
| WEB-13 ✅ | 2 · Importante | `/webinaires/:id/modifier`, fiche | Un report ou une annulation s'enregistre sans prévenir personne : l'oubli est possible (D32) | ✅ Faite le 04/12 (branche `claude/web-13-annonce`) : le message se valide à l'écran et part à l'enregistrement |

### 5.2 Corrigé

WEB-1, WEB-2 et WEB-5 (03/12, PR 59), avec les lots W1 à W4 ; WEB-4 (03/12, PR 61) ; WEB-8 (02/12) ;
WEB-9 à WEB-11 (03/12, PR 63) ; WEB-12 (04/12) ; WEB-13 (04/12).

Règles de l'annonce obligatoire (WEB-13 ; D32, D43 à D46) :

- elle vaut pour un webinaire validé, avec des inscrits non désabonnés, dont la séance (ancienne ou nouvelle) est à
  venir ; un changement de date ou d'heure à la minute près, ou une annulation ;
- le message part tout de suite, avec le modèle en service ; sans compte d'envoi, sans modèle, ou sans le droit
  `send_newsletters`, **rien n'est enregistré** (le droit : choix fait en codant, à confirmer) ;
- le message part après l'enregistrement ; s'il n'est pas accepté, le changement reste, la personne en est
  avertie et la fiche propose de nouveau de prévenir (choix fait après relecture, à confirmer) ;
- une date effacée alors que des inscrits attendent est refusée ; archiver aussi, tant que ce n'est pas annulé ;
- un changement repris de zoom.us n'envoie rien : la fiche propose « Prévenir les inscrits » ;
- un changement du seul lien d'accès n'impose pas d'annonce.

Règles de la proposition (WEB-9) :

- elle ne concerne qu'un webinaire qui a été validé, qui a des inscrits non désabonnés et dont la séance est à venir ;
- la date connue des inscrits est celle en vigueur à la validation, à la première inscription ou au dernier message de
  changement ; revenir à cette date fait disparaître la proposition ;
- seul un message envoyé à **tous les inscrits** compte ; un essai à une adresse saisie ne la fait pas disparaître ;
- le motif saisi pour l'historique est interne : il n'est jamais repris dans le message.

Fait hors liste et déjà fusionné : les intervenants (tables, liens avec les webinaires, photos et description), PR 39, 40 et 43.

### 5.3 Reste à faire

Corrections : 3 restantes sur 13.

| N° | Priorité | Page | Possible |
|---|---|---|---|
| WEB-3 | 2 · Importante | Fiche, onglet inscriptions | Maintenant (colonnes créées par W1 ; API et écran à écrire) |
| WEB-6 | 3 · Confort | Fiche, détail | Maintenant (supports : API prête ; compte rendu : aucune saisie ni lecture Zoom) |
| WEB-7 | 3 · Confort | `/webinaires`, statistiques | Maintenant (API prête) |

Lots W1 à W4 : faits. Les droits Zoom de lecture des participants (`meeting:read:list_past_participants:admin`) ne sont pas
exigés à la vérification d'un compte : sans eux, le relevé garde les inscrits et signale le refus.

## 6. Newsletters

**Lots N0 à N3 faits et fusionnés le 03/12** (PR 61). Les décisions D22 à D29 (chapitre 9) sont tranchées.
Sources : le document « IAGORA — Module Newsletters (n°11) » (12/11, 9 tables, règles R1 à R15) et le modèle de données.

### 6.0 Avant les lots (constaté le 03/12)

| Sujet | État |
|---|---|
| Modèles | 5 modèles standards, brouillon ou publié ; modifier un modèle publié change aussitôt ce qui partira. Les versions gardent l'état précédent. Une seule langue |
| Envoi | Immédiat, pendant la requête, 200 destinataires au plus. Ni programmation, ni rappel, ni annulation, ni relance |
| Destinataires | Une liste d'adresses. « Charger les inscrits » ne prend que ceux qui ont consenti ; l'envoi ne garde ni le webinaire ni l'inscription |
| Désinscription | **Aucune** : le pied « Se désabonner » est en commentaire ; `unsubscribed_at` existe sur les inscriptions mais rien ne le lit ni ne l'écrit |
| Confirmation d'inscription | IAGORA n'envoie rien quand quelqu'un s'inscrit |
| Données | 5 modèles, 5 versions, 1 envoi, 1 destinataire ; 2 comptes SMTP |

Choix de l'écran « Nouveau webinaire » et ce qu'ils donnent aujourd'hui (analyse du 03/12, d'après le code ; le
comportement réel de Zoom reste à vérifier avec un compte) :

| Visioconférence | Inscription | IAGORA connaît l'inscrit | Qui confirme aujourd'hui |
|---|---|---|---|
| Réunion Zoom | Créer un formulaire | Tout de suite, et le transmet à Zoom | Zoom, si la case « Zoom envoie la confirmation » est cochée (par défaut) |
| Réunion Zoom | Page Zoom | Après « synchroniser les inscrits », à la main | Zoom, selon la même case |
| Réunion Zoom | Ajouter une page (externe) | Non, sauf saisie à la main | La page externe, s'il y en a une qui le fait |
| Lien fourni | Créer un formulaire | Tout de suite | **Personne** |
| Lien fourni | Ajouter une page | Non, sauf saisie à la main | La page externe |
| L'une ou l'autre | Aucune | Pas d'inscrit | Personne |

Conséquences pour les rappels : pour « Page Zoom », reprendre les inscrits de Zoom avant chaque envoi ; pour « Ajouter
une page », IAGORA ne peut écrire qu'aux inscrits saisis à la main. La case « Zoom envoie la confirmation » est affichée
même quand l'inscription est externe ou absente, où elle n'a aucun effet.

**Étendre les tables actuelles** sans les renommer (D22).

| Conception | En base | Lot | Ajouts |
|---|---|---|---|
| `newsletter_template_categories` | `mail_categories` | | |
| `newsletter_templates` | `mail_templates` | N1 | le texte passe dans les versions |
| `newsletter_template_versions` | `mail_template_versions` | N1 | `version_number`, `is_in_service` |
| `newsletter_template_version_texts` | absente | N1 | objet, pré-en-tête et corps par langue |
| `newsletter_batch_statuses` | `newsletter_send_statuses` | N1 | « en cours » et « annulé » |
| `history_newsletter_batches` | absente | N1 | journal en ajout seul |
| `newsletter_reminder_schedules` | absente | N2 | délais avant la séance |
| `newsletter_batches` | `newsletter_sends` | N2 | webinaire, publication, outil d'envoi, rappel, `is_manual`, `is_registration_confirmation` |
| `newsletter_batch_recipients` | `newsletter_send_recipients` | N3 | inscription, `is_rejected`, `attempts`, `retry_after` |

Dans la conception, un lot concerne toujours un webinaire et ses inscrits. La base permet un envoi
sans webinaire, à des destinataires identifiés par leur adresse : autorisé, `id_webinars` facultatif (D11 ✅). Reprise : 5 modèles, 5 versions, 1 envoi.

Lots proposés, dans l'ordre. `N0` est ajouté pour traiter la désinscription tout de suite, sur les tables actuelles.

| Lot | Contenu | Terminé quand |
|---|---|---|
| N0 ✅ | Désinscription (NL-2) : lien signé dans chaque e-mail, page publique, réabonnement par le formulaire, table d'empreintes (D23, D24), exclusion à l'envoi, adresses saisies contrôlées ; textes de consentement ajustés (D25) ; retrait des prototypes (NL-7) (migration `0030`) | Une personne désabonnée ne reçoit plus rien |
| N1 ✅ | Modèles : versions numérotées avec mise en service, texte par langue (français obligatoire), statuts « en cours » et « annulé », journal en ajout seul (NL-6) (migration `0031`) | Modifier un modèle ne change rien tant que la version n'est pas mise en service |
| N2 ✅ | Envois : rattachés au webinaire, programmés, rappels (D28), annulation ; envoi en arrière-plan, désactivé par défaut ; **mode simulation** qui écrit les messages dans un dossier au lieu de les envoyer (NL-3, NL-4) (migration `0032`) | Un rappel part à son heure et s'annule avant ; l'essai se fait sans rien envoyer |
| N3 ✅ | Destinataires : inscription liée, essais comptés, relance des seuls échecs, confirmation d'inscription selon D27 (NL-5) ; lien d'accès personnel de l'inscrit à la place du lien commun de la réunion (migration `0033`) | Seuls les échecs repartent |

Suivi de la conception sans nouvelle décision : une version ne se modifie pas (on en crée une) ; une seule est en service
par modèle ; les variables se déduisent du texte ; le statut d'un envoi se calcule depuis ses destinataires.

À fournir : **une adresse publique de l'application** (le lien de désinscription d'un e-mail ne peut pas viser votre poste ;
le réglage `PUBLIC_APP_URL` vaut `http://localhost:4200` par défaut) et **la limite d'envoi horaire du compte IONOS**.

### 6.1 Corrections

| N° | Priorité | Page | À corriger ou ajouter | Possible |
|---|---|---|---|---|
| NL-1 ✅ | 1 · Critique | `/newsletter/envois`, nouvel envoi | L'écran ne saisit aucune variable et le serveur les remplace par des **valeurs d'exemple** (titre, date, heure, liens fictifs), qui partent dans les vrais e-mails : les saisir ou les tirer du webinaire, et bloquer s'il en manque | ✅ Appliquée le 02/12 (branche `claude/corrections-critiques`) : valeurs saisies ou tirées du webinaire ; un envoi sans valeur est refusé |
| NL-2 ✅ | 2 · Importante | E-mails et envois | Le pied « Se désabonner » est en commentaire (prévu pour les e-mails non transactionnels), aucune désinscription n'est gérée et les adresses saisies à la main ne sont pas contrôlées | ✅ Appliquée le 03/12 : désinscription par adresse (empreinte), lien dans chaque message, page publique, désabonnés écartés, adresses saisies contrôlées |
| NL-3 ✅ | 2 · Importante | `/newsletter/envois` | Rattacher l'envoi à un webinaire en base, pas seulement à un texte | ✅ Appliquée le 03/12 : l'envoi garde le webinaire ; destinataires pris parmi les inscrits au moment de l'envoi |
| NL-4 ✅ | 2 · Importante | `/newsletter/envois` | Ajouter l'envoi programmé et les rappels : aujourd'hui tout part immédiatement | ✅ Appliquée le 03/12 : envoi programmé, rappels, annulation ; désactivé par défaut |
| NL-5 ✅ | 2 · Importante | `/newsletter/envois`, détail | Relancer les seuls destinataires en échec et compter les essais | ✅ Appliquée le 03/12 : relance des seuls échecs, essais comptés |
| NL-6 ✅ | 3 · Confort | `/newsletter/modeles` | Ajouter les textes par langue et la version « en service » | ✅ Appliquée le 03/12 : versions mises en service, texte français et anglais |
| NL-7 ✅ | 3 · Confort | Prototypes | Retirer `/newsletter/envois_prototype` (au menu) et `/newsletter/modeles_prototype` | ✅ Appliquée le 03/12 : les deux prototypes et leurs données sont supprimés |
| NL-8 ✅ | 3 · Confort | `/newsletter/envois` | Les heures s'affichent en UTC alors qu'elles se saisissent en heure locale | ✅ Appliquée le 04/12 (même branche) : heures du poste |

### 6.2 Corrigé

NL-1 ✅ (aucune migration, branche `claude/corrections-critiques`). Détail :
[le rapport](rapport-corrections-critiques.md).

| N° | Ce qui a été fait |
|---|---|
| NL-1 ✅ | Un envoi n'utilise plus aucune valeur d'exemple. Les valeurs se saisissent à l'écran (un champ par variable du modèle, `variables_to_fill`) ou se tirent d'un webinaire (titre, date, heure, fuseau, durée, liens, via `GET /newsletter/webinar-variables/{id}` ou `id_webinars`) ; la saisie prime. Une valeur manquante bloque l'envoi (422 `missing_variables`) avant tout enregistrement. Le prénom vient du nom de chaque destinataire ; un destinataire sans nom bloque l'envoi (422 `missing_recipient_name`) tant qu'un prénom par défaut n'est pas saisi. Dernier filet : un message qui contiendrait encore un `{{…}}` (hors commentaires) est refusé. L'aperçu d'un modèle garde ses valeurs d'exemple |

### 6.3 Reste à faire

Corrections : 0 restante sur 8. Lots N0 à N3 : faits. NL-2 à NL-7 : PR 61 ; NL-8 : 04/12.

- **Mise en service** : une adresse publique (`PUBLIC_APP_URL`), la limite horaire IONOS, un essai avec un vrai compte Zoom.
- **Apostrophes** : corrigé le 03/12 (PR 63) — l'objet et l'aperçu de boîte de réception
  affichaient `&#x27;` à la place d'une apostrophe venue d'une valeur (titre, nature du changement).
- ✅ **Durée du webinaire** (03/12, décision) : **toujours facultative**. Sans durée, la ligne ou la phrase qui ne parle
  que d'elle est retirée du message (confirmation, rappels, rediffusion, envois à la main) ; une phrase qui porte aussi
  une autre valeur ou un lien reste, sans la durée. Une réunion Zoom demandée sans durée laisse la fiche sans durée.
- **Lien d'accès** : le lien personnel n'existe que pour un inscrit transmis à Zoom ; sinon c'est le lien de la réunion,
  alors que le modèle de confirmation parle d'un « lien personnel ».
- **Publication jointe** (D26) : la colonne et l'API existent, l'écran ne la propose pas.
- **Plusieurs modèles de confirmation** en service : le dernier modifié est employé.

## 7. Réseaux et connecteurs

Les 11 tables de comptes sociaux sont en base ; `social_posts` y a des colonnes en plus (contenu et
compteurs), à conserver.

| Lot | Tables | Quand |
|---|---|---|
| C1 | `social_api_calls`, `social_account_unknown_errors`, `format_mappings` (dite « existante », mais absente de la base et de `main`) | Avec P4 |

### 7.1 Corrections

| N° | Priorité | Page | À corriger ou ajouter | Possible |
|---|---|---|---|---|
| RES-1 ✅ | 2 · Importante | `/reseaux/:id` | Statistiques et posts ne se collectent qu'à la demande : ajouter un relevé automatique quotidien | ✅ Appliquée le 03/12 (branche `claude/reseaux-connecteurs`) : une fois par jour et par compte actif Facebook ou Instagram, quand `SOCIAL_COLLECTION_ENABLED` est vrai |
| RES-2 | 2 · Importante | `/reseaux/:id` | Ajouter le journal des appels API et la file des erreurs non classées | Après C1 |
| RES-3 ✅ | 3 · Confort | `/reseaux`, notifications | Notifier quand un compte est à reconnecter | ✅ Appliquée le 03/12 (même branche) : tout le monde est prévenu (D18), à la vérification, au relevé ou à l'envoi ; aussi pour une autorisation incomplète |

### 7.2 Corrigé

RES-1 et RES-3 (03/12), sans nouvelle table. Migration `0034` : les causes de panne reprennent les valeurs de la
conception (une base neuve portait des valeurs provisoires). Corrigé au passage :

- un relevé sans les abonnés d'un jour passé effaçait ce chiffre des courbes : la dernière valeur de chaque mesure est lue ;
- un refus à l'import des publications ne changeait pas l'état du compte ;
- un passage est inscrit avant l'appel au réseau, et un second est refusé tant que le premier dure ;
- reconnecter une Page Facebook remet en service l'Instagram qui emprunte ses clés ;
- un envoi refusé pour des clés expirées ou une permission manquante met le compte en cause.

### 7.3 Reste à faire

Corrections : 1 restante sur 3.

| N° | Priorité | Page | Possible |
|---|---|---|---|
| RES-2 | 2 · Importante | `/reseaux/:id` | Après C1 |

Lot C1 : rien n'est commencé. `social_api_calls` et `social_account_unknown_errors` sont « à valider » ; les colonnes de
`format_mappings` ne sont décrites nulle part. Sans connecteur de collecte pour LinkedIn et TikTok, leurs comptes ne
sont ni relevés ni vérifiés.

## 8. Autres modules

| Module | Ce que disent les conceptions | Proposé |
|---|---|---|
| Authentification et droits | Complet ; `user_events` proposé | Ajouter le journal des droits ; garder la suppression logique |
| Média | Complet | Suppression en cascade des variantes (document) |
| Notifications | Module 04 : six tables, texte non stocké | **Voir le chapitre 10** |
| Calendrier | Vue calculée | Aucune table |
| Messagerie | « À explorer » | Garder les 3 tables existantes |
| Tableau de bord | « À explorer » ; `social_post_statistics` recommandée (document) | Après P4 |
| Base de connaissances | Pas de tables ; liens prévus depuis la génération | Concevoir avant d'activer l'option du générateur |
| Activité, Webhooks | « À explorer » ou principe seul | À concevoir |

### 8.1 Corrections : utilisateurs et droits

| N° | Priorité | Page | À corriger ou ajouter | Possible |
|---|---|---|---|---|
| AUT-1 | 2 · Importante | `/profil` | Page « à venir » : permettre de changer son mot de passe, l'API existe déjà | Maintenant |
| AUT-2 | 3 · Confort | `/utilisateurs`, historique | Le panneau est vide : journaliser les droits (`user_events`) et les afficher | Après ajout de la table |

### 8.2 Corrections : média

| N° | Priorité | Page | À corriger ou ajouter | Possible |
|---|---|---|---|---|
| MED-1 | 2 · Importante | Publications, `/medias` | Aucune variante par réseau n'est créée : les générer et les montrer | Avec P3 et P4 |
| MED-2 | 3 · Confort | Base | Supprimer les variantes avec leur média (cascade) | Maintenant |

### 8.3 Corrections : notifications

| N° | Priorité | Page | À corriger ou ajouter | Possible |
|---|---|---|---|---|
| NOT-1 | 2 · Importante | `/notifications` | Seul le module Publications en émet : ajouter webinaires, comptes à reconnecter et messages (comptes : fait avec RES-3) | Selon les modules (lot NT4, chapitre 10) |

### 8.4 Corrections : calendrier

| N° | Priorité | Page | À corriger ou ajouter | Possible |
|---|---|---|---|---|
| CAL-1 ✅ | 1 · Critique | `/calendrier` | Il affiche des publications fictives, l'API n'est jamais appelée : charger les vraies publications, puis les webinaires | ✅ Appliquée le 02/12 (branche `claude/corrections-critiques`) : publications et webinaires viennent de l'API |
| CAL-2 ✅ | 3 · Confort | `/calendrier`, panneau | Le bouton « Modifier » ne fait rien | ✅ Appliquée le 02/12 (branche `claude/corrections-critiques`) : le bouton ouvre la publication |
| CAL-3 ✅ | 2 · Importante | `/calendrier`, tableau de bord | Cliquer sur un webinaire mène à une adresse qui n'existe pas : on retombe sur le tableau de bord | ✅ Appliquée le 04/12 (branche `claude/calendrier-fiche-webinaire`) : le calendrier ouvre la fiche en fenêtre ; le tableau de bord mène à la fiche |

### 8.5 Corrections : messagerie

| N° | Priorité | Page | À corriger ou ajouter | Possible |
|---|---|---|---|---|
| MSG-1 | 2 · Importante | `/messages` | Écran à données fictives, boutons sans action et aucune API alors que les tables existent : signaler la démo, puis créer le module | Chapitre 11 (étude du 05/12) |

### 8.6 Corrections : tableau de bord et menu

| N° | Priorité | Page | À corriger ou ajouter | Possible |
|---|---|---|---|---|
| TDB-1 ✅ | 1 · Critique | `/tableau-de-bord` | Publications, webinaires, messages, envois et réseaux sont fictifs : brancher les API ou masquer les blocs | ✅ Appliquée le 02/12 (branche `claude/corrections-critiques`) : blocs branchés sur l'API, blocs sans donnée retirés |
| TDB-2 | 2 · Importante | Menu latéral | Les compteurs sont écrits en dur (publications, calendrier, messages, réseaux, modèles IA, utilisateurs) : les calculer ou les retirer | Maintenant |

### 8.7 Corrections : activité, paramètres, connaissances, webhooks

| N° | Priorité | Page | À corriger ou ajouter | Possible |
|---|---|---|---|---|
| ACT-1 | 3 · Confort | `/historique` | Page « à venir » : concevoir le fil d'activité | Après conception |
| SET-1 | 3 · Confort | `/parametres` | Page « à venir » : définir son contenu | Après conception |
| RAG-1 | 3 · Confort | Aucune page | Créer le dépôt des documents de référence. Les webhooks n'ont pas d'écran à corriger | Après conception |

### 8.8 Corrigé

CAL-1 ✅, CAL-2 ✅ et TDB-1 ✅ (aucune migration, branche `claude/corrections-critiques`). Détail :
[le rapport](rapport-corrections-critiques.md).

| N° | Ce qui a été fait |
|---|---|
| CAL-1 ✅ | Le calendrier charge les publications de l'API (le magasin ne contient plus de publication d'exemple) et les webinaires datés ; états de chargement et d'erreur, avec « Réessayer ». Vue mois et vue Kanban lisent les mêmes données |
| CAL-2 ✅ | Le bouton du panneau ouvre la publication ; les cartes du Kanban aussi |
| TDB-1 ✅ | « À traiter » (publications à valider, comptes à reconnecter, envois de newsletter à reprendre), compteurs par statut, courbe d'abonnés (relevés des comptes), webinaires (statistiques et prochaines séances), publications les plus vues et activité par canal viennent de l'API. Un bloc qui échoue le dit au lieu d'afficher des zéros. Retirés, faute de donnée : les messages (aucune API), la présence aux webinaires, le sélecteur « 30 derniers jours » sans effet |

### 8.9 Reste à faire

Corrections : 10 restantes sur 14.

| N° | Priorité | Page | Possible |
|---|---|---|---|
| AUT-1 | 2 · Importante | `/profil` | Maintenant |
| MED-1 | 2 · Importante | Publications, `/medias` | Avec P3 et P4 |
| NOT-1 | 2 · Importante | `/notifications` | Selon les modules |
| MSG-1 | 2 · Importante | `/messages` | Maintenant |
| TDB-2 | 2 · Importante | Menu latéral | Maintenant |
| AUT-2 | 3 · Confort | `/utilisateurs`, historique | Après ajout de la table |
| MED-2 | 3 · Confort | Base | Maintenant |
| ACT-1 | 3 · Confort | `/historique` | Après conception |
| SET-1 | 3 · Confort | `/parametres` | Après conception |
| RAG-1 | 3 · Confort | Aucune page | Après conception |

Conceptions encore « à explorer » ou à valider : notifications, messagerie, tableau de bord, base de connaissances, activité et webhooks (voir le tableau de ce chapitre).

## 9. Décisions

Les décisions D1 à D14 sont toutes tranchées. Réponses du 02/12 pour D1 à D12 ; D13 et D14 ont été validées avec le lot P2. D30 à D42 (Notifications) ont été tranchées le 04/12. D15 à D20 (module Notifications, chapitre 10) ont été tranchées le 03/12. D21 (règles du refus) a été validée le 03/12 après essai. D22 à D29 (Newsletters) ont été tranchées le 03/12.

| N° | Question | Décision |
|---|---|---|
| D1 ✅ | Modèles IA : conception ou catalogue OpenRouter ? | Garder OpenRouter ; ajouter `ai_task_types` ; pas d'`ai_providers` |
| D2 ✅ | Prompts : adopter les prompts système séparés des gabarits ? | Oui : les quatre tables de la conception (`ai_system_prompts`, `ai_prompt_templates` et leurs versions), avec reprise des 9 prompts. Reste à faire (lot I) |
| D3 ✅ | Variable sans valeur | Obligatoire : bloquer ; facultative : laisser vide (déjà appliqué, IA-1) |
| D4 ✅ | Valeurs des tons et des angles | Tons de la conception (« drôle » devient « enjoué ») ; angles actuels ; les deux listes vivent dans des tables (`tones`, `generation_text_angles`, déjà créées en G1) |
| D5 ✅ | Droit nécessaire pour générer | `create_publications` (déjà appliqué, GEN-3) |
| D6 ✅ | Visuel que R2 n'a pas pu enregistrer | Échec signalé : `id_media` est obligatoire (déjà appliqué, GEN-4) |
| D7 ✅ | Brouillon, titre et commentaire de publication | Les garder en plus de la conception (déjà dans P1 et P2) |
| D8 ✅ | Envoi réel et annulation avant envoi | Envoi au lot P4 ; annulation avant envoi incluse (faite en P2) |
| D9 ✅ | Noms des webinaires et des newsletters | Garder les noms actuels |
| D10 ✅ | Annuaire d'intervenants | Le garder : une personne est saisie une fois et réutilisée |
| D11 ✅ | Newsletters sans webinaire | Les autoriser : `id_webinars` facultatif |
| D13 ✅ | Date de départ d'une cible (`current_scheduled_at_denormalized`) | Validé : facultative en base (un brouillon n'a pas toujours de date, et l'obliger ferait inventer une date) ; exigée à la soumission par le service (fait en P2). Le plan la voulait obligatoire |
| D14 ✅ | Auteur d'une publication | Validé : une colonne `id_users_created_by` sur `publications` (migration `0021`), pour ne pas joindre le journal à chaque contrôle de droit |
| D12 ✅ | Droit pour joindre un fichier à une publication | Aucun droit supplémentaire : joindre un fichier à sa publication ne demande plus `manage_media` (réponse du 02/12 : « aucun droit nécessaire »). ✅ Appliqué : le dépôt (`POST /media`) demande `manage_media` **ou** `create_publications` ; le reste de la Médiathèque garde `manage_media` |
| D15 ✅ | Notifications : adopter les six tables du module 04, qui ne stockent pas le texte, à la place de la table actuelle | Oui, avec l'état « archivé ». L'écran garde sa forme : titre, texte, bouton et état sont calculés. Reprise des lignes existantes par un type « ancienne notification » |
| D16 ✅ | Titre, bouton et adresse d'une notification | Colonnes ajoutées au type : `action_label`, `action_route`, `source_scope` ; le titre est le `label` du type |
| D17 ✅ | Une notification par publication, ou par compte visé ? | Mixte : par compte visé pour un échec ou une confirmation, par publication pour le reste |
| D18 ✅ | Droits des audiences | `review_publications` réunit **valider, refuser, publier et demander une correction** (`publish_publications` disparaît, lot P7). Il désigne les destinataires de `validators` (sauf l'auteur, prévenu seulement s'il est seul et a `validate_own_publications`), `communication_team` et `administrators`. Les huit alertes techniques (compte à reconnecter, Zoom injoignable, modèle IA indisponible, quota IA atteint, échecs réseau répétés, version d'API en fin de vie, données manquantes, échec d'indexation) vont à tout le monde |
| D19 ✅ | Types propres à notre cycle | Ajouter `PUBLICATION_A_CORRIGER`, `PUBLICATION_APPROUVEE`, `PUBLICATION_ANNULEE` **et garder `PUBLICATION_REFUSEE`** : 43 types. Le refus est à créer dans Publications (lot P6) |
| D20 ✅ | Notifications et journal d'activité (`user_events`) | Séparés |
| D21 ✅ | Refus d'une publication (suite de D19) | Depuis « en attente de validation », par qui peut approuver, motif obligatoire, **définitif** (statut « refusée » ; ses comptes sont annulés ; l'auteur en crée une nouvelle). « Demander une correction » reste la voie pour une publication à retravailler. ✅ Appliquée avec P6, essayée à l'écran et validée le 03/12 |
| D22 ✅ | Newsletters : noms des tables | Garder `mail_*` et `newsletter_sends`, les étendre (réponse du 03/12) |
| D23 ✅ | Portée d'une désinscription | **Par adresse**, pour tous les webinaires et tous les messages ; le formulaire d'inscription permet de se réabonner explicitement (réponse du 03/12) |
| D24 ✅ | Désinscription d'une adresse saisie à la main (D11) | Une table des adresses désabonnées, en empreinte, consultée à chaque envoi (réponse du 03/12 ; s'écarte de la règle R8) |
| D25 ✅ | Qui reçoit quoi | **Tous les types** (confirmation, rappels, changements, compte rendu, rediffusion) à **tous les inscrits non désabonnés** ; le consentement « actualités » n'est plus exigé pour les messages d'un webinaire. Les textes du formulaire et de l'écran doivent le dire (réponse du 03/12) |
| D26 ✅ | Publication pour un compte rendu ou une rediffusion | Facultative (réponse du 03/12) |
| D27 ✅ | Confirmation d'inscription automatique | IAGORA confirme **quand il connaît l'inscrit et que Zoom ne confirme pas** : lien fourni avec formulaire IAGORA, ou réunion Zoom dont la case « Zoom envoie la confirmation » est décochée, ou inscrit refusé par Zoom. Jamais pour « Page Zoom », « Ajouter une page » ni « Aucune » (chapitre 6.0 ; validé le 03/12). Comportement réel de Zoom à vérifier avec un compte |
| D28 ✅ | Délais de rappel | Déclarés par modèle de rappel : la veille (1 440 minutes) et une heure avant (60). Un rappel dont l'heure est déjà passée n'est pas envoyé. Un mode simulation permettra de les essayer (réponse du 03/12) |
| D29 ✅ | Service d'envoi | Garder les comptes d'envoi SMTP (`id_email_accounts`) ; pas de `tools_platforms` (réponse du 03/12) |
| D30 ✅ | Notifications : les six tables, colonne par colonne | Validées avec deux ajustements : adresses des boutons `/webinaires?fiche={id_webinars}` et `/newsletter/envois?detail={id_newsletter_sends}` ; le lien vers un compte visé est vidé si ce compte est retiré d'une publication (réponse du 04/12) |
| D31 ✅ | Qui est prévenu d'une autorisation incomplète ? | **Tout le monde**, comme le code de la PR 62 : le type `AUTORISATION_INCOMPLETE` passe de l'audience « auteur » à « tout le monde » (réponse du 04/12) |
| D32 ✅ | Report ou annulation : prévenir les inscrits | **Obligatoire à l'écran, départ immédiat** : on n'enregistre pas une nouvelle date ni une annulation sans envoyer le message aux inscrits (réponse du 04/12). Correction WEB-13, à faire |
| D33 ✅ | Une information destinée à tout le monde et la personne qui a agi | Elle la reçoit aussi (réponse du 04/12) ; la règle des relecteurs (D18 : sauf l'auteur) ne change pas |
| D34 ✅ | Quels envois donnent « Lot envoyé » ? | Seulement les envois lancés par une personne ; un échec de confirmation ou de rappel par envoi, avec le nombre d'inscrits (réponse du 04/12) |
| D35 ✅ | Essais ratés répétés (Zoom, modèle IA) | **Une alerte à chaque essai**, chez chacun (réponse du 04/12). Les alertes de compte restent émises au changement d'état |
| D36 ✅ | Compteur du menu | Les notifications **non lues** (réponse du 04/12) |
| D37 ✅ | Messages actuels plus détaillés que les phrases de la conception | Garder les détails à la suite de la phrase : motif, qui a agi, et l'avertissement « l'envoi n'est pas activé » (réponse du 04/12) |
| D38 ✅ | Quels webinaires notifient ? | « Créé » à la validation, pas pour les imports ; « modifié » pour la date, l'heure ou le lien ; « retiré » à l'annulation et à l'archivage (réponse du 04/12) |
| D39 ✅ | Seuils | Publication non validée : 24 h avant ; données manquantes : après 2 jours ; chaque cas signalé une fois (réponse du 04/12) |
| D40 ✅ | Échec de confirmation ou de rappel | Alerte après le dernier essai automatique (réponse du 04/12) |
| D41 ✅ | Résultats déjà affichés à l'écran (propositions prêtes, génération échouée, import refusé) | **Toujours notifier** (réponse du 04/12) |
| D42 ✅ | « Droits modifiés » | Émis sans attendre le journal des droits, vers la personne concernée (réponse du 04/12, saisie « D4 ») |
| D43 ✅ | WEB-13 sans compte d'envoi actif ou sans modèle en service | **Bloquer** : le report ou l'annulation ne s'enregistre pas (réponse du 04/12) |
| D44 ✅ | WEB-13 : simple correction de date | Toujours envoyer, sans exception (réponse du 04/12) |
| D45 ✅ | WEB-13 : date changée sur zoom.us | Proposer seulement « Prévenir les inscrits » (réponse du 04/12) |
| D46 ✅ | WEB-13 : archiver un webinaire à venir qui a des inscrits | Refusé : annuler d'abord (réponse du 04/12) |
| D47 ✅ | Messagerie : canaux de la première version | Messages privés Messenger et Instagram ; les commentaires ensuite (réponse du 05/12) |
| D48 ✅ | Adresse du serveur | Le nom fourni par OVH avec le VPS (`vps-….vps.ovh.net`) ; modifiable plus tard, en redonnant l'adresse à Meta (réponse du 05/12) |
| D49 ✅ | Base du serveur | **Copie complète** de la base de développement (webinaires, intervenants, médias…), puis tous les comptes d'essai désactivés et sans droit, et un administrateur créé par vous (réponse du 05/12) |
| D50 ✅ | Tables du prototype de messagerie | Remplacées ; les 8 conversations fictives disparaissent (lot M2) |
| D51 ✅ | Qui lit et qui répond aux messages | Deux droits : `read_messages` et `reply_messages` |
| D52 ✅ | Réponse assistée par l'IA | Pas dans la première version ; la fausse base de connaissances n'est pas reprise |

## 10. Notifications (module 04)

Source : `documentation/04_Notifications/module-04-notifications.md`, version 1.2 du 03/12 (la 1.0 est gardée à côté). Elle met la conception d'accord avec la base et applique D15 à D20 : c'est le texte de référence des colonnes, des 44 types et des exemples. Ce chapitre dit **ce qu'il faut faire et dans quel ordre**. Les six tables sont écrites (NT1 et NT2) ; le § 10.1 décrit la situation d'avant NT1.

### 10.1 Aujourd'hui

| Constat sur la base et le code | Conséquence |
|---|---|
| Une seule table, `notifications` (migration `0012`) : une ligne par destinataire, **titre et texte déjà écrits**, `is_read`/`read_at`, `requires_action`, bouton (`action_label`, `action_url`), lien libre (`entity_type`, `entity_id`), `source_scope`, `platform_code`, type limité à 10 valeurs | Le texte ne se corrige pas après coup ; pas d'état « vu » ni « archivé » ; pas de clé étrangère vers l'objet |
| Deux modules émettent : Publications (validation, correction, approbation, refus, annulation, publication parue, envoi en échec) et Comptes sociaux depuis la PR 62 (à reconnecter, autorisation incomplète) | Deux des dix types (`message_reply`, `webinar_reminder`) ne sont jamais émis ; Webinaires et Newsletters n'émettent rien |
| Une personne supprimée supprime ses notifications (`ON DELETE CASCADE`) ; `DELETE /notifications/{id}` efface | Le module veut qu'on archive, pas qu'on supprime |
| L'écran `/notifications` filtre par texte, source, type, plateforme, non lues, action requise ; le compteur de la barre latérale lit `/notifications/stats` | À garder tel quel : il doit marcher avant et après chaque lot |
| La notification suit l'objet : une demande de validation est marquée lue quand la publication est traitée | À garder (règle 11 du module) |
| Une ligne dans la base de développement (04/12) | Elle sera reprise (règle 10 du module) ; à vérifier sur les autres environnements |

### 10.2 Tables cibles

| Table | Rôle | Colonnes propres au module |
|---|---|---|
| `notification_priorities` | Urgence : `critical`, `to_process`, `info` | `code`, `label`, `sort_order` |
| `notification_audiences` | Qui est concerné : `author`, `subject_user`, `validators`, `communication_team`, `administrators`, `all_users` | `code`, `label` |
| `notification_event_types` | 44 types : modèle de phrase, urgence, audience | `code`, `label`, `message_template`, `source_module`, `source_scope`, priorité, audience, `id_permissions` (vide au départ), `action_label`, `action_route`, `is_active` |
| `notification_events` | Ce qui s'est passé, une fois | type, acteur, clés vers `webinars`, `publications`, `publication_targets`, `social_accounts`, `newsletter_sends`, `payload_json`, `occurred_at` |
| `notifications` | Une ligne par destinataire et par événement | événement, utilisateur, dates ; unique (événement, utilisateur) |
| `notification_views` | Vu, lu, archivé, par destinataire | `seen_at`, `read_at`, `archived_at` ; pas de ligne = jamais affichée |

Le texte est produit à l'affichage par une seule fonction : `message_template.format(**payload_json)`.

### 10.3 Écarts entre le module et notre base

| Sujet | Module (1.0) | Notre base | Retenu dans la 1.1 |
|---|---|---|---|
| Webinaires, newsletters | `id_meetings`, `id_newsletter_batches` | `webinars`, `newsletter_sends` | Nos noms (D9) |
| Auteur d'une publication | Point ouvert | `publications.id_users_created_by` | Utilisé (D14) |
| Droits | `valider`, `créer`/`publier`, `administrer` | `review_publications`, `publish_publications`, `create_publications`, `manage_users` ; pas de droit `administrer` | `review_publications` réunit valider, refuser, publier, demander une correction ; alertes techniques à tout le monde (D18) |
| Table `notifications` | Nouvelle | Existe, autre forme | Renommée `notifications_anciennes`, reprise, puis supprimée à P5 |
| Titre, bouton, adresse | Absents | L'écran les affiche | Ajoutés au type (D16) |
| Urgence | Priorité seule | `requires_action` | `to_process` ou `critical` remplace `requires_action` |
| Refus d'une publication | `PUBLICATION_REFUSEE` | Le cycle n'a qu'une demande de correction | Les deux : `PUBLICATION_A_CORRIGER` et `PUBLICATION_REFUSEE` ; le refus est à créer (lot P6, D19) |
| Approbation, annulation | Absentes | Émises | `PUBLICATION_APPROUVEE`, `PUBLICATION_ANNULEE` (D19) |
| Granularité | Par cible | Par publication | Par compte visé pour échec et confirmation (D17) |
| Suppression | Interdite | `DELETE` existe | Route retirée, « archiver » |
| Recherche | Non dite | Recherche sur le texte stocké | Sur le texte généré, dans le service |
| Types sans module | Tous actifs | — | Semés inactifs, activés par leur lot |

### 10.4 Les 44 types

| État | Nombre | Types |
|---|---|---|
| **Émis aujourd'hui** (activés à NT3) | 9 | `PUBLICATION_A_VALIDER`, `PUBLICATION_A_CORRIGER`, `PUBLICATION_REFUSEE`, `PUBLICATION_APPROUVEE`, `PUBLICATION_ANNULEE`, `PUBLICATION_ECHOUEE`, `PUBLICATION_CONFIRMEE`, `COMPTE_A_RECONNECTER`, `AUTORISATION_INCOMPLETE` |
| **À activer avec un lot de module** (NT4) | 17 | `DROITS_MODIFIES`, `IMPORT_REFUSE`, `PUBLICATIONS_BLOQUEES_COMPTE`, `COMPTE_AJOUTE`, `COMPTE_RETIRE`, `PROPOSITIONS_PRETES`, `GENERATION_ECHOUEE`, `MODELE_IA_INDISPONIBLE`, `PUBLICATION_NON_VALIDEE`, `WEBINAIRE_CREE`, `WEBINAIRE_MODIFIE`, `WEBINAIRE_RETIRE`, `ZOOM_INJOIGNABLE`, `CONFIRMATION_NON_ENVOYEE`, `RAPPEL_NON_ENVOYE`, `LOT_ENVOYE`, `DONNEES_MANQUANTES` |
| **Inactifs : rien ne peut encore les émettre** | 17 | `INVITATION_ACCEPTEE`, `CONSENTEMENT_IA_MANQUANT`, `QUOTA_IA_ATTEINT`, `ECHEC_RESEAU_REPETE`, `REFUS_PLATEFORME` (couvert par `PUBLICATION_ECHOUEE`), `VERSION_API_FIN_DE_VIE`, `QUOTA_PUBLICATION_PROCHE`, `PUBLICATION_REPORTEE`, `LIMITE_ENVOI_ATTEINTE` (aucune limite horaire n'est codée), `LOT_A_VALIDER`, `CONTACTS_AJOUTES`, `MESSAGE_ENTRANT`, `FENETRE_BIENTOT_FERMEE`, `FENETRE_EXPIREE`, `MESSAGE_LINKEDIN_LECTURE_SEULE`, `REPONSE_PROPOSEE_A_VALIDER`, `INDEXATION_ECHOUEE` |
| **Reprise** | 1 | `NOTIFICATION_ANCIENNE` (inactif) |

Le détail (priorité, audience, modèle de texte, droit) est au § 5 du module. Depuis sa rédaction : le refus de publication (P6) et les alertes de compte sont émis, et IAGORA envoie confirmations et rappels (N2, N3). D32 ajouterait un 45e type.

### 10.5 Lots

| Lot | Contenu | Terminé quand |
|---|---|---|
| NT1 ✅ | Les trois tables de référence (`notification_priorities`, `notification_audiences`, `notification_event_types`) et leurs valeurs (3 urgences, 6 audiences, 44 types dont 9 actifs) ; migration `0035` ; `notifications/textes.py` produit les phrases et les adresses | ✅ Fait le 04/12 (branche `claude/notifications-nt1`) : chaque phrase se remplit, et échoue s'il manque une valeur |
| NT2 ✅ | `notification_events`, nouvelle `notifications`, `notification_views` ; `emettre`, `solder`, vu, lu, archivé ; reprise de l'ancienne table, gardée sous `notifications_anciennes` ; route `DELETE` retirée ; migration `0036` | ✅ Fait le 04/12 (branche `claude/notifications-nt2`) : destinataires actifs seulement, droit retiré = plus de notification ; montée, retour et remontée essayés sur une copie de la base |
| NT3 ✅ | Publications et comptes émettent par `emettre` ; un avis par compte visé ; la notification suit l'objet ; l'écran gagne « Déjà vues », « Archivées », « Archiver » et le groupe « Critiques non lues » ; les filtres par type viennent de la base | ✅ Fait le 04/12 : cycle de validation, envoi et alerte de compte testés ; écran essayé sur une base jetable. Détail ajouté à la suite des phrases (D37) |
| NT4 ✅ | Les 17 autres types sont activés (migration `0037`) et émis par leurs modules ; veille toutes les 15 min pour la publication non validée et les données manquantes | ✅ Fait le 04/12 (branche `claude/notifications-nt4`, sur la 67) : 26 types actifs sur 44 ; les inactifs attendent leur module |

Ordre : NT1, puis NT2, puis NT3 (P1 et P4 sont faits). Les modules Webinaires, Newsletters et Comptes sont déjà livrés : leurs notifications restantes forment NT4, module par module.

### 10.6 Corrections liées

| N° | Priorité | Page | À corriger ou ajouter | Possible |
|---|---|---|---|---|
| NOT-1 | 2 · Importante | `/notifications` | Ajouter webinaires et messages ; comptes à reconnecter faits (RES-3) | Webinaires ✅ (NT4) ; messages avec la messagerie (MSG-1) |
| NOT-2 ✅ | 2 · Importante | `/notifications` | « Supprimer » efface une notification : archiver à la place | ✅ NT3 : « Archiver » et « Désarchiver », plus de suppression |
| NOT-3 ✅ | 3 · Confort | Menu latéral | Le compteur de notifications doit suivre `notification_views` | ✅ NT3 : il compte les non lues et non archivées (D36) |

NOT-2 et NOT-3 ne sont pas comptées dans les 66 corrections.

### 10.7 Reste à valider

D15 à D20 et D30 à D42 sont tranchées (chapitre 9). Aucune question n'est ouverte avant NT4.

Colonnes validées par D30 (hors identifiant) :

| Table | Colonnes |
|---|---|
| `notification_priorities` | `code`, `label`, `sort_order` |
| `notification_audiences` | `code`, `label` |
| `notification_event_types` | `code`, `label`, `message_template`, `source_module`, `source_scope`, priorité, audience, `id_permissions` (facultatif), `action_label`, `action_route`, `is_active` |
| `notification_events` | type, `id_users_actor`, `id_webinars`, `id_publications`, `id_publication_targets`, `id_social_accounts`, `id_newsletter_sends`, `payload_json`, `occurred_at` |
| `notifications` | événement, utilisateur, `created_at`, `updated_at` ; unique (événement, utilisateur) |
| `notification_views` | notification (unique), `seen_at`, `read_at`, `archived_at` |

À voir plus tard : la date de fin de vie de l'API LinkedIn (module, § 8, point 3) ; la reprise des anciennes lignes sur les autres
environnements (point 8). Le document de conception n'est pas encore mis à jour avec ces points.

### 10.8 Reste à faire

NT1 à NT4 sont faits. Restent les types des modules qui n'existent pas ou ne font pas encore l'action (messagerie, base
de connaissances, invitation, consentement IA, quotas, report par quota, version d'API).

Choix faits en branchant NT4, à relire :

- « Webinaire créé » donne la date de création, puis « Séance le … » en détail ;
- « modifié » : aussi quand la date ou le lien changés sur zoom.us sont repris (« Actualiser », synchronisation) ;
- « retiré » : seulement pour un webinaire validé dont la séance n'a pas eu lieu, une seule fois ;
- publication non validée : brouillons compris ; les heures sont données à l'heure d'Antananarivo ;
- données manquantes : comptes actifs Facebook et Instagram, et seulement si le relevé automatique est activé ;
- modèle IA indisponible : délai, réseau, panne d'OpenRouter ou modèle introuvable ; une clé ou un quota refusé donne
  seulement « Génération échouée » ;
- confirmation ou rappel : si aucun compte d'envoi n'est actif, rien n'est signalé (le passage échoue et recommence).

Scénarios d'essai de NT1 à NT3 : [le rapport](rapport-notifications.md).

- **Base de développement** : lancer `alembic upgrade head` après la fusion (migrations `0035` et `0036`).
- `notifications_anciennes` est gardée : à supprimer plus tard, la reprise vérifiée sur chaque environnement.
- Une légende changée après approbation renvoie la publication en relecture : les relecteurs sont désormais prévenus
  (ils ne l'étaient pas).
- Publication parue sur trois comptes : trois avis, un par compte (D17), au lieu d'un résumé.

**Écarts de texte avec la conception, à relire** (migration `0035`) :

- `COMPTE_A_RECONNECTER` : « Le compte {account_name} doit être reconnecté. {advice} » — le conseil actuel est gardé ;
- `AUTORISATION_INCOMPLETE` : « Autorisation incomplète pour {account_name}. {advice} » — un relevé ne connaît pas la
  permission manquante ;
- `CONFIRMATION_NON_ENVOYEE` : « La confirmation de {recipient_count} inscrit(s) à « {title} » n'a pas pu être envoyée »
  (un événement par envoi, D34) ;
- boutons : textes et adresses repris de l'application actuelle ; la conception n'en donnait que trois exemples.

D33 et D35 se jouent à l'émission : la personne qui agit reçoit aussi les informations destinées à tout le monde, et
chaque essai raté donne une alerte.

## 11. Messagerie unifiée et webhook Meta (module 12)

Demande du 05/12. Source : cahier des charges, exigences E-01 à E-03 et § 10 ; document d'architecture, « Module
Webhooks ». La partie « Module Messagerie » de ce document n'a **que des titres** : les tables ci-dessous sont une
proposition.

| Exigence | Contenu |
|---|---|
| E-01 | Les messages reçus sur les canaux connectés sont regroupés en un point et signalés dès réception |
| E-02 | Une réponse fondée sur la base de connaissances est proposée ; rien ne part sans action d'une personne |
| E-03 | Le temps restant avant la fermeture de la fenêtre de réponse est affiché ; une conversation expirée ne permet plus d'envoyer |

### 11.1 Aujourd'hui

- `main` : l'écran `/messages` est fictif, sans API (MSG-1).
- La base de développement contient trois tables créées par le prototype (`message_conversations`,
  `conversation_messages`, `message_ai_generations`) avec **8 conversations fictives**, aucune venant de Meta.
- La branche `messagerie_unifiee_messages` (1 commit, 108 commits de retard) apporte une API, un écran et les trois
  tables. Sa migration porte le numéro `0013`, déjà pris dans `main`.

**À reprendre du prototype :** l'écran (liste, fil, compte à rebours, saisie), le découpage des routes.

**À ne pas reprendre tel quel :**

| Constat | Risque |
|---|---|
| Le webhook ne vérifie ni le jeton de vérification, ni la signature | N'importe qui peut injecter de faux messages |
| Aucun droit : tout compte connecté lit et répond | Messages de personnes ouverts à tous |
| La conversation passe en « répondue » même quand rien n'est parti | Une demande reste sans réponse sans que personne le sache |
| Des conversations fictives sont créées à la première ouverture | Fausses données mêlées aux vraies |
| La « base de connaissances » est une liste de mots-clés, avec une confiance et des sources inventées | Réponse présentée comme fondée alors qu'elle ne l'est pas |
| Aucun dédoublonnage ; seuls les messages privés sont lus | Messages en double ; commentaires ignorés |

### 11.2 Ce que Meta demande (pages officielles lues le 05/12)

Sources : [webhooks Messenger](https://developers.facebook.com/documentation/business-messaging/messenger-platform/webhooks),
[premiers pas des webhooks](https://developers.facebook.com/docs/graph-api/webhooks/getting-started/),
[vue d'ensemble Messenger](https://developers.facebook.com/documentation/business-messaging/messenger-platform/overview),
[messagerie Instagram](https://developers.facebook.com/documentation/business-messaging/instagram-messaging/get-started),
[champs des webhooks Instagram](https://developers.facebook.com/documentation/instagram-platform/webhooks/fields),
[webhooks de Page](https://developers.facebook.com/docs/graph-api/webhooks/getting-started/webhooks-for-pages/),
[publication d'une application](https://developers.facebook.com/docs/development/release/).

- **Adresse** : HTTPS avec un certificat valide (auto-signé refusé).
- **Vérification** : un `GET` avec `hub.verify_token` à comparer au nôtre, puis renvoyer `hub.challenge`.
- **Réception** : `POST` signé (`X-Hub-Signature-256`, HMAC-SHA256 avec le secret de l'application) ; répondre `200` en
  5 secondes au plus ; dédoublonner. Après **1 heure** d'échecs, Meta désabonne la Page ou le compte.
- **Abonnement** : champs cochés dans le tableau de bord, puis `POST /{page}/subscribed_apps`.
- **Droits** : messages Messenger `pages_messaging`, `pages_manage_metadata` ; Instagram `instagram_basic`,
  `instagram_manage_messages` ; commentaires de Page : champ `feed` (`pages_manage_metadata`, `pages_show_list`) ;
  commentaires Instagram : champ `comments` (`instagram_manage_comments`).
- **Instagram** : compte professionnel lié à une Page, et « Autoriser l'accès aux messages » activé.
- **Qui est reçu** : sans revue de l'application, seulement les personnes ayant un rôle sur l'application (administrateurs,
  développeurs, testeurs). Pour des messages de **vrais prospects**, il faut une application publiée et, selon le cas,
  une revue (App Review). Les pages se contredisent sur le détail : « non exigée pour sa seule Page » pour Messenger,
  une revue décrite même pour son propre compte Instagram. **À confirmer dans le tableau de bord de l'application.**
- **Non précisé par les pages lues** : l'obligation d'une politique de confidentialité et d'une procédure de suppression
  des données. À prévoir avant la revue.
- **Fenêtre de réponse** : 24 heures ; jusqu'à 7 jours pour une conversation ouverte par une publicité
  Click-to-Messenger ou Click-to-Direct. La balise « agent humain » (7 jours) demande une revue : hors première version.

### 11.3 Mise en ligne sur le serveur (VPS OVH)

Guide pas à pas : [deploiement.md](../deploiement.md). Pile Docker Compose (`deploy/`) : PostgreSQL (pgvector), l'API,
le site compilé et Caddy (certificat HTTPS automatique). La base est une copie de celle du poste (D49) ; les comptes
d'essai y sont fermés par `python -m app.outils.preparer_serveur`, qui crée votre administrateur. Webhook :
`https://<nom-du-vps>/api/v1/webhooks/meta`.

**Le dépôt GitHub est public** : les secrets restent dans `deploy/.env`, sur le serveur. Au départ, aucun envoi
automatique n'est activé sur le serveur.

Non réglés : la migration `0004` échoue toujours sur une base vide (D53 sans réponse ; sans effet ici) ; le poste et le
serveur partagent le même espace de fichiers R2.

### 11.4 Tables

| Table | Colonnes (hors identifiant et dates) |
|---|---|
| `webhook_events` | source, objet, compte, empreinte (unique), charge reçue, traité le, erreur, essais |
| `message_conversations` | compte social, canal, fil, publication, contact (identifiant, nom), état, dernier message reçu, fin de la fenêtre, première réponse, ouverte le |
| `conversation_messages` | conversation, sens, identifiant Meta (unique), auteur, texte, pièces jointes (nature seule), qui a répondu, état d'envoi, erreur, simulé, retiré le |
| `message_ai_generations` | conversation, demandé par, état, modèle, brouillon, erreur, jetons, coût |

La réception enregistre l'événement, le traite aussitôt et, en cas de panne, la veille le reprend (cinq essais). Les
charges reçues sont effacées après 90 jours. Les trois types `MESSAGE_ENTRANT`, `FENETRE_BIENTOT_FERMEE` et
`FENETRE_EXPIREE` sont actifs ; ils vont aux titulaires de `reply_messages`.

### 11.5 Lots

| Lot | Contenu | État |
|---|---|---|
| D0 | Mise en ligne : pile Docker avec HTTPS, préparation de la base copiée, sauvegardes, guide | ✅ Dans `main` (PR 72) ; reste l'installation sur le VPS |
| M1 | Webhook Meta : vérification, signature, enregistrement, effacement, abonnement de la Page | ✅ Dans `main` (PR 72) ; correctif du jeton de Page sur `claude/messagerie-m2` |
| M2 | Conversations Facebook et Instagram, nom du contact, fenêtre, écran | Écrit, tests automatiques ; à essayer |
| M3 | Répondre : droits, envoi, fenêtre fermée, échec visible et relance | Écrit ; **aucun envoi réel essayé** |
| M4 | Commentaires et mentions, réponse publique | Écrit ; formats de Meta à confirmer avec de vrais événements |
| M5 | Avis : nouveau message, fenêtre bientôt fermée (4 h avant), fenêtre fermée | Écrit, tests automatiques ; à essayer |
| M6 | Brouillon de réponse par l'IA, à la demande, relu avant envoi | Écrit ; essayé avec un modèle simulé seulement |
| M7 | Écran refait d'après la maquette (quatre colonnes), « Statistiques & Analyse » sur les vraies données, accordéon du webhook à donner à Meta ; sur le serveur, les réponses partent réellement | Écrit, essayé à l'écran sur une copie de base ; **aucun envoi réel essayé** |

Du prototype, M7 reprend la mise en page, les statistiques et l'historique, mais sur les vraies données. Pas repris : la
synchronisation manuelle, le bouton « simuler un message », la fausse base de connaissances et sa note de confiance, les
chiffres inventés (« -27 % économisés », « 100 % E-03 »). Pas fait : la fenêtre de 7 jours (« agent humain »), la réponse privée à un
commentaire, l'affichage des pièces jointes, l'assignation d'une conversation.

### 11.6 Décisions

D47 à D52 sont tranchées (chapitre 9). Serveur : VPS OVH « VPS-2 » sous Ubuntu 24 ; la Page et le compte Instagram
professionnel sont liés. **D53** (corriger la migration `0004`) reste sans réponse : elle ne conditionne plus la mise en
ligne, puisque la base du serveur est une copie.

Choix pris le 05/12 en écrivant M2 à M6, **à confirmer** :

| N° | Choix |
|---|---|
| D54 | M6 est fait maintenant (D52 le reportait) : modèle de la tâche « Génération de texte », consigne `message_reply` ; le nom du contact n'est pas transmis au modèle, le texte des messages l'est (OpenRouter) |
| D55 | Les réponses sont **simulées par défaut** (`MESSAGING_SIMULATION`) ; l'envoi réel se choisit |
| D56 | Seules les personnes qui peuvent répondre sont prévenues |
| D57 | Avis « bientôt fermée » 4 heures avant (`MESSAGING_WINDOW_WARNING_HOURS`) |
| D58 | Les deux nouveaux droits ne sont donnés à personne automatiquement (écran « Droits ») |
| D59 | Les conversations sont conservées sans limite : **durée à décider** (données personnelles) |
| D60 | Sur le serveur, `MESSAGING_SIMULATION` vaut `false` par défaut : les réponses partent réellement (demande du 06/12) ; en local, la simulation reste la valeur par défaut |
| D61 | Le jeton de vérification du webhook n'est montré qu'à qui a le droit `manage_social_accounts` ; l'adresse et les champs le sont à qui lit la messagerie |
| D62 | Les statistiques comptent par jour UTC ; les « origines » du prototype (fenêtres de 7 jours) sont remplacées par la répartition par canal |

## Annexe : les 82 tables de la conception

### Authentification et droits

| Table cible | Statut dans la conception | En base | Lot |
|---|---|---|---|
| `users` | Validé | même nom | En place |
| `user_permissions` | Validé | même nom | En place |
| `permissions` | Validé | même nom | En place |
| `refresh_tokens` | Validé | même nom | En place |

### Média

| Table cible | Statut dans la conception | En base | Lot |
|---|---|---|---|
| `media` | Validé | même nom | En place |
| `media_variants` | Validé | même nom | En place |
| `media_references` | Validé | même nom | En place |
| `media_reference_natures` | Validé | même nom | En place |

### Modèles IA, prompts et génération

| Table cible | Statut dans la conception | En base | Lot |
|---|---|---|---|
| `ai_providers` | À valider | absente | Reportée (D1) |
| `ai_task_types` | À valider | absente | S1 |
| `ai_models` | À valider | même nom | Adapter (D1) |
| `ai_system_prompts` | À valider | `ai_prompts` | I1 |
| `ai_system_prompt_versions` | À valider | `ai_prompts` | I1 |
| `languages` | Validé | absente | S1 |
| `generation_object_types` | Validé | absente | G1 |
| `ai_prompt_templates` | À valider | `ai_prompts` | I1 |
| `ai_prompt_template_versions` | À valider | `ai_prompts` | I1 |
| `publication_types` | À valider | absente | S1 |
| `generation_requests` | Validé | absente | G2 |
| `tones` | Validé | absente | G1 |
| `generation_request_media_references` | Validé | absente | G2 |
| `generation_runs` | À valider | absente | G2 |
| `generation_run_statuses` | Validé | absente | G1 |
| `generation_run_rag_sources` | À valider | absente | G2 |
| `generation_request_platforms` | Validé | absente | G2 |
| `generation_proposals` | À valider | absente | G2 |
| `generation_text_angles` | Validé | absente | G1 |
| `generation_visuals` | À valider | absente | G2 |

### Publications

| Table cible | Statut dans la conception | En base | Lot |
|---|---|---|---|
| `publications` | Validé | même nom | P1 |
| `publication_media` | Validé | même nom | P1 |
| `publication_targets` | Validé | même nom | P1 |
| `formats` | Validé | même nom | S1 |
| `social_platform_formats` | Validé | `platform_formats` | S1 |
| `format_mappings` | Existant | absente | C1 |
| `publication_statuses` | Validé | même nom | P1 |
| `publication_event_types` | Validé | même nom | P1 |
| `history_publications` | Validé | même nom | P1 |
| `history_publication_targets` | Validé | même nom | P1 |
| `delivery_statuses` | Validé | même nom | P1 |
| `delivery_event_types` | Validé | même nom | P1 |

### Réseaux, connecteurs, outils tiers

| Table cible | Statut dans la conception | En base | Lot |
|---|---|---|---|
| `social_platforms` | Validé | même nom | En place |
| `social_account_statuses` | Validé | même nom | En place |
| `social_account_error_causes` | Validé | même nom | En place |
| `social_accounts` | Validé | même nom | En place |
| `social_account_tokens` | Validé | même nom | En place |
| `social_account_unknown_errors` | À valider | absente | C1 |
| `tools_platforms` | À valider | absente | S1 |
| `social_posts` | Validé | même nom | En place |
| `social_account_statistics` | Validé | même nom | En place |
| `social_account_statistic_values` | Validé | même nom | En place |
| `social_account_statistic_types` | Validé | même nom | En place |
| `social_platform_statistic_types` | Validé | même nom | En place |
| `social_account_syncs` | Validé | même nom | En place |
| `social_api_calls` | À valider | absente | C1 |

### Webinaires

| Table cible | Statut dans la conception | En base | Lot |
|---|---|---|---|
| `meeting_types` | Validé | `webinar_types` | W1 ✅ |
| `meeting_statuses` | Validé | `webinar_statuses` | Gardé tel quel |
| `meeting_theme_categories` | Validé | `webinar_categories` | W1 ✅ |
| `registration_sources` | Validé | `webinar_registration_sources` | W1 ✅ |
| `meeting_resource_types` | Validé | `webinar_resource_types` | W2 ✅ |
| `meeting_publication_types` | Validé | `webinar_publication_types` | Gardé tel quel |
| `meetings` | Validé | `webinars` | W1 ✅ |
| `history_meetings` | Validé | `history_webinars` | W1 ✅ |
| `meeting_category_multiple` | Validé | `webinar_category_links` | Gardé tel quel |
| `meeting_platform_links` | Validé | `webinars` | Gardé tel quel |
| `meeting_registrations` | Validé | `webinar_registrations` | W1 ✅ |
| `meeting_recordings` | Validé | `webinar_recordings` | W2 ✅ |
| `meeting_resources` | Validé | `webinar_resources` | W2 ✅ |
| `meeting_speakers` | Validé | même nom | Gardé tel quel |
| `meeting_speaker_media` | Validé | `meeting_speakers` | Gardé tel quel |
| `meeting_publications` | Validé | `webinar_publication_links` | W3 ✅ |
| `meeting_statistics` | Validé | `webinar_statistics` | W4 ✅ |
| `meeting_statistic_values` | Validé | `webinar_statistic_values` | W4 ✅ |
| `meeting_statistic_types` | Validé | `webinar_statistic_types` | W4 ✅ |

### Newsletters

| Table cible | Statut dans la conception | En base | Lot |
|---|---|---|---|
| `newsletter_reminder_schedules` | Validé | même nom | N2 ✅ |
| `newsletter_template_categories` | Validé | `mail_categories` | Gardé tel quel |
| `newsletter_batch_statuses` | Validé | `newsletter_send_statuses` | N1 ✅ |
| `newsletter_templates` | Validé | `mail_templates` | N1 ✅ |
| `newsletter_template_versions` | Validé | `mail_template_versions` | N1 ✅ |
| `newsletter_template_version_texts` | Validé | `mail_template_version_texts` | N1 ✅ |
| `newsletter_batches` | Validé | `newsletter_sends` | N2 ✅ |
| `newsletter_batch_recipients` | Validé | `newsletter_send_recipients` | N3 ✅ |
| `history_newsletter_batches` | Validé | `history_newsletter_sends` | N1 ✅ |

### Notifications (module 04, hors des 82)

| Table cible | Statut | En base | Lot |
|---|---|---|---|
| `notification_priorities` | Validé (D30) | `notification_priorities` | NT1 ✅ |
| `notification_audiences` | Validé (D30) | `notification_audiences` | NT1 ✅ |
| `notification_event_types` | Validé (D30) | `notification_event_types` | NT1 ✅ |
| `notification_events` | Validé (D30) | `notification_events` | NT2 ✅ |
| `notifications` | Validé (D30) | `notifications` (une ligne par destinataire et par événement) | NT2 ✅ |
| `notification_views` | Validé (D30) | `notification_views` | NT2 ✅ |
