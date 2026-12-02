# Rapport : génération de contenu (GEN-1 à GEN-10, historique, reprise)

2 décembre 2026. Branche `claude/generation-historique`, partie de `main` (`db281d0`, PR 44 fusionnée).

**État : écrit et testé dans le dossier de travail, rien n'est commité ni poussé. Votre base de
développement n'a pas été modifiée** (révision `0016` ; la migration `0017` de la PR 44 et la `0018`
de cette branche ne sont pas appliquées).

## 1. Résumé

| Demande | Fait |
|---|---|
| GEN-1 à GEN-10 | Toutes appliquées (détail au chapitre 2) |
| Une adresse par génération | `/publications/generer/:id`. Rien ne se perd : recharger la page reprend à l'étape atteinte |
| Étape du visuel | Plus de génération automatique : un bouton, le choix des médias de référence, « Voir le prompt », le changement de format |
| Nouvelle page | « Historique des générations » : qui, quoi, quand, comment, et « Reprendre » |

## 2. Les dix corrections

| N° | Fait |
|---|---|
| GEN-1 | L'ancien écran à données fictives est supprimé. Le menu ouvre `/publications/generer`, qui crée une demande et redirige. `generer_v2` redirige aussi |
| GEN-2 | « Créer la publication » crée réellement la publication : textes retenus par réseau, hashtags, visuel, date. La génération devient lecture seule |
| GEN-3 | Droit `create_publications` exigé sur toutes les routes de génération, nouvelles et anciennes ; le menu masque l'entrée sans ce droit |
| GEN-4 | Un visuel non enregistré par le stockage est refusé avec un message clair, l'essai est marqué en échec |
| GEN-5 | « Base de connaissances » grisée, avec l'explication |
| GEN-6 | Brief, textes, visuels, prompts envoyés et coûts écrits au fil des étapes |
| GEN-7 | Type de publication, webinaire lié, nom de la formation, date, lien d'inscription, public et durée remplissent les variables des prompts |
| GEN-8 | 1 à 3 variantes, retouches en arbre, « Pour tous les réseaux » reprend un texte et le retient partout |
| GEN-9 | Tons, angles et langues viennent de la base |
| GEN-10 | Largeur et hauteur lues sur l'image générée et enregistrées dans `media` |

## 3. Ajouté

### Base de données (migration `0018`)

| Table | Rôle |
|---|---|
| `tones` | Tons (professionnel, inspirant, direct, pédagogique, enjoué ; « provocateur » désactivé), avec leur consigne de prompt |
| `generation_text_angles` | Angles (annonce, bénéfice, question), avec leur consigne |
| `generation_run_statuses` | En attente, en cours, terminé, échec, annulé |
| `generation_requests` | Une génération : brief, étape atteinte, modèles choisis, publication créée |
| `generation_request_platforms`, `generation_request_media_references` | Réseaux et médias de référence |
| `generation_runs` | Chaque appel au modèle : prompts tels qu'envoyés, jetons, coût, durée, erreur |
| `generation_proposals` | Textes par réseau ; le texte initial ne change jamais, la correction va dans `edited_content` |
| `generation_visuals` | Visuels générés, importés ou retouchés ; toujours adossés à un fichier de la Médiathèque |

### Serveur

- Module `generation` : 15 routes sous `/api/v1/generation` (options, demandes, textes, visuels, aperçu du
  prompt, import, retenue d'un visuel, correction et reprise d'un texte, publication, essai).
- Les routes d'IA existantes acceptent des variables du brief, la consigne de chaque ton et de chaque
  angle, et renvoient les prompts envoyés et les jetons.
- Ouvrir l'écran sans rien saisir reprend la demande vierge restée ouverte ; elle n'entre pas dans l'historique.
- 36 tests dans `tests/modules/generation/test_generation.py`.

### Écrans

- `/publications/generer` (ouverture) et `/publications/generer/:id` (le parcours en cinq étapes).
- Indicateur « Enregistré à… » dans la barre du haut, avec un bouton pour réessayer en cas d'échec.
- Étape 2 : type de publication, webinaire, informations de l'événement, tons et langues de la base.
- Étape 4 : bouton « Générer N visuels », « Voir le prompt » (génération et retouche), galerie avec
  dimensions et coût de chaque version, import de fichier déposé dans la Médiathèque.
- `/publications/generations` : filtres (état, format, sujet), « Les miennes » et « Toute l'équipe » (droit de
  relire les publications), détail des essais, prompts de chaque essai, pagination.
- Menu : « Historique des générations » sous « Générer une publication ».

## 4. Retiré

| Retiré | Pourquoi |
|---|---|
| Ancien écran `publication-generator` à données fictives, `generation.data.ts`, `models/generation.ts` | GEN-1 |
| Dossier `publication-generator-v2` | Devenu `publication-generator` (même composant, réécrit) |
| Génération automatique du visuel à l'arrivée à l'étape 4 | Demande de l'utilisateur |
| Proposition « demo » (sujet AWS, brief prérempli) | Le brief part vide |
| Repli silencieux quand le stockage échoue | GEN-4 |

Aucune table n'est supprimée.

## 5. Changé

| Sujet | Avant | Après |
|---|---|---|
| Adresse | `/publications/generer_v2`, aucun identifiant | `/publications/generer/:id` |
| Textes et visuels | Perdus au rechargement | Enregistrés, avec prompts et coûts |
| Retouche | Chat local, version écrasable | Chaque retouche crée une version fille |
| Visuel importé | Fichier gardé dans le navigateur | Déposé dans la Médiathèque |
| Choix du modèle de l'écran | Perdu au rechargement | Gardé avec la génération |
| Routes `/openrouter/generation/*` | Connexion seule | Droit `create_publications` |
| Photo générée sans dimensions | `width` et `height` vides | Renseignés |

## 6. Vérifications

| Vérification | Résultat |
|---|---|
| Suite serveur (471 tests) | 468 réussis, 3 échecs identiques sur `main` dans mon environnement (2 tests de configuration, 1 test de liste des publications : ancienne base de test) |
| Migration `0018` | Montée, redescendue, remontée ; `alembic check` ne signale rien sur les nouvelles tables |
| `ruff` et `mypy` | Aucune alerte sur `generation` et `referentials` ; celles de `ai_models` sont inchangées |
| Interface | Compilation de production et 10 tests réussis ; budget de style dépassé pour le générateur (17,5 ko pour 12) comme pour d'autres écrans |
| Application | Parcours complet essayé sur une copie de la base avec une **IA simulée** : réseaux, brief, textes, rechargement, prompt, trois visuels, retouche, publication, historique, génération inachevée |

L'essai n'a fait aucun appel réel à OpenRouter : la qualité des vrais textes et visuels n'est pas évaluée.

## 7. À savoir

1. **Migration** : `0018` suit la `0017` (PR 44). Avant de l'appliquer à votre base, appliquez la PR 44.
2. **Heure de l'événement** : saisie à l'écran, elle est gardée telle quelle (heure murale), sans conversion de fuseau.
   La date de publication, elle, est un instant réel.
3. **Anciennes routes** `/openrouter/generation/texts` et `/visual` : protégées, mais l'écran ne les
   utilise plus. À retirer quand plus aucun script ne les appelle.
4. **Variantes** : les trois visuels partent l'un après l'autre (une minute ou plus avec un vrai modèle).
5. **Réseaux proposés** : ceux qui sont ouverts dans « Réseaux & plateformes » ; sans réseau ouvert, l'étape 1 le dit.
6. **Non traité** : base de connaissances (RAG), création de variantes de média par réseau (P3), contrôle
   des droits sur les routes d'écriture de Publications (PUB-1).
