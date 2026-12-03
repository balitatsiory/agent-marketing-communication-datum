# Rapport : publications (PUB-1 à PUB-10)

2 décembre 2026. Branche `claude/publications-corrections`, partie de `main` (`355880c`, PR 45 fusionnée).

**État : écrit et testé dans le dossier de travail, rien n'est commité ni poussé. Votre base de
développement n'a pas été modifiée** (la migration `0019` n'y est pas appliquée).

## 1. Résumé

| Demande | Fait |
|---|---|
| PUB-1 à PUB-10 | Toutes appliquées (détail au chapitre 2) |
| Envoi réel | Une boucle envoie les publications à l'heure prévue, **désactivée par défaut**. Seul Facebook est écrit |
| Honnêteté de l'écran | Plus aucun message ne dit « publiée » quand rien n'est parti |

## 2. Les dix corrections

| N° | Fait |
|---|---|
| PUB-1 | Chaque route d'écriture exige un droit (`create_`, `review_`, `publish_`, `validate_own_publications`). Le serveur renvoie `allowed_actions` ; l'écran n'affiche que les boutons permis ; la route et le menu « Créer une publication » sont protégés, comme les boutons du tableau de bord, du calendrier et des notifications |
| PUB-2 | Modifier le contenu d'une publication approuvée, programmée ou en échec la renvoie en validation (ligne « modifiée » au journal). Changer seulement la date reste permis à qui programme |
| PUB-3 | Les fichiers sont déposés dans la Médiathèque ; la publication garde leur `id_media`, le serveur relit nom, genre, taille et dimensions. Un média absent de la Médiathèque est refusé |
| PUB-4 | Approuver ne dit « publiée » que si un envoi a réussi. Sinon : « approuvée » ou « programmée », avec bandeau, journal et notification qui disent que rien n'est parti |
| PUB-5 | La liste vient des vrais webinaires ; le choix et le rôle de la publication sont enregistrés ; le webinaire reçoit le lien vers la publication une fois envoyée |
| PUB-6 | Seuls les réseaux avec un compte raccordé sont proposés, avec le nom du compte ; sans compte, l'écran le dit |
| PUB-7 | Date passée refusée (422) à la création, à la modification, à la soumission et à l'approbation ; l'écran bloque l'envoi, propose demain 09:00 et fixe un minimum |
| PUB-8 | « Retirer » (avec motif facultatif) abandonne la publication avant son départ ; les envois en attente sont annulés, l'auteur est prévenu |
| PUB-9 | Titre, légende, légende par réseau, réseaux, médias, événement lié, validateur et date (effaçable) se modifient |
| PUB-10 | La boucle envoie réseau par réseau et passe la publication à « publiée », « partiellement publiée » ou « en échec » ; « Relancer l'envoi » remet les échecs en file |

## 3. Ajouté

### Base de données (migration `0019`)

| Objet | Rôle |
|---|---|
| Cinq droits `*_publications` | Créés par la migration (`ON CONFLICT DO NOTHING`) ; la descente ne les supprime pas |
| `publication_workflows.id_webinars`, `id_webinar_publication_types` | Webinaire lié et rôle de la publication (`ON DELETE SET NULL`, contrainte : pas de rôle sans webinaire) |
| `publication_workflow_deliveries` | Un envoi par publication et par réseau : état (`pending`, `published`, `failed`, `cancelled`), compte, identifiant et lien du post, erreur, essais. Unique (publication, réseau) |

### Serveur

- `GET /publications/options` (réseaux raccordés, webinaires, rôles, état de l'envoi), `POST /{id}/withdraw`, `POST /{id}/retry`.
- `connectors.py` : interface d'un réseau et connecteur Facebook (texte, une image, une vidéo ; carrousel refusé).
- `dispatcher.py` : choisit les publications échues en verrouillant les lignes (pas de double envoi), envoie, écrit les résultats, le journal et les notifications.
- Réglages : `PUBLICATION_SENDING_ENABLED` (faux par défaut), `PUBLICATION_DISPATCH_INTERVAL_SECONDS` (60).
- 37 tests dans `tests/modules/publications/test_publications_corrections.py`.

### Écrans

- Composeur : réseaux et événements réels, date par défaut demain, dépôt des fichiers avec progression, messages vrais.
- Détail : boutons selon `allowed_actions`, envois par réseau (état, erreur, lien), retrait avec confirmation, relance, formulaire d'édition complet.

## 4. Retiré

| Retiré | Pourquoi |
|---|---|
| Liste fictive de réseaux et de webinaires du composeur | PUB-5, PUB-6 |
| Date par défaut du 12/10/2026 | PUB-7 |
| Message « Publication confirmée et publiée ! » | PUB-4 |
| Compteur fictif « 24 » du menu Publications | Donnée inventée |
| Publication directe « publiée » à l'approbation | PUB-4 |

Aucune table n'est supprimée.

## 5. Changé

| Sujet | Avant | Après |
|---|---|---|
| Routes d'écriture | Connexion seule | Un droit par geste |
| Approbation immédiate | Statut « publiée » | « programmée » (ou « approuvée »), puis « publiée » après envoi |
| Médias | Nom et taille seulement | `id_media` d'un fichier de la Médiathèque |
| Import des posts | Connexion seule | Droit `publish_publications` |
| Commentaires | Connexion seule | Droit `read_publications` |
| Compte administrateur de `seed_dev.py` | Sans droits de publication | Les cinq droits |

## 6. Vérifications

| Vérification | Résultat |
|---|---|
| Suite serveur | 508 tests : 506 réussis, 2 échecs identiques sur `main` (`test_config.py`, deux tests de configuration). 37 tests ajoutés pour les publications ; 2 tests anciens adaptés aux nouveaux droits et à l'approbation sans envoi |
| Migration `0019` | Montée, redescendue, remontée ; `alembic check` ne signale rien sur les nouveaux objets |
| `ruff` et `mypy` | Aucune alerte sur les fichiers touchés. Les alertes restantes (`ai_models`, `social_accounts`, `notifications`, `core/storage`) existaient déjà et ne sont pas de ce travail |
| Interface | Compilation de développement et de production, 10 tests réussis ; budgets de style dépassés comme avant pour d'autres écrans |
| Application | Parcours essayé sur une copie de la base, avec **Facebook simulé** : création avec événement et date, date passée bloquée, ajout d'un fichier, approbation, retrait, envoi automatique à l'heure (publié, puis échec simulé), relance, compte lecteur sans bouton d'écriture |

Aucun envoi réel vers Facebook n'a été fait : le connecteur n'est testé que sur des réponses simulées.

## 7. À savoir

1. **Migration** : `0019` suit la `0018` (PR 45). Appliquez la PR 45 avant elle.
2. **Droits** : les cinq droits sont créés par la migration, mais **personne ne les reçoit** : à accorder dans « Droits ». Sans eux, plus personne ne peut créer ni relire.
3. **Médiathèque** : joindre un fichier demande `manage_media`, en plus de `create_publications`. Un auteur sans ce droit voit un message clair. À trancher : D12 du plan.
4. **Envoi** : désactivé tant que `PUBLICATION_SENDING_ENABLED=true` n'est pas posé. Désactivé, une publication approuvée reste « programmée » sans rien envoyer, et l'écran le dit.
5. **Réseaux** : Instagram, LinkedIn et TikTok échouent avec un message qui le dit ; ils ne sont jamais simulés.
6. **Boucle** : elle tourne dans le processus de l'API ; elle ne démarre pas en environnement de test.
7. **Menu** : le compteur fictif de « Publications » est retiré.
8. **Non traité** : tables cibles par compte et média définitif (P1 à P3), retrait par cible, lien définitif vers les webinaires (W3), essai sur une page Facebook réelle.
9. **Tests hors périmètre** : `test_config.py` a 2 échecs identiques sur `main` ; `test_publications_listing.py` demande la colonne `profile_url` dans la base de test (ancienne base).

## 8. Retours de relecture (CodeRabbit, PR 46)

28 remarques, toutes vérifiées sur le code ; toutes étaient fondées et sont corrigées.

### Un envoi ne part jamais deux fois (dispatcher, arrêt du serveur)

| Remarque | Correction |
|---|---|
| Arrêt du serveur en plein envoi, doublon au redémarrage | Le serveur laisse finir l'envoi en cours (jusqu'à 60 s) avant de s'arrêter ; aucune nouvelle publication n'est commencée |
| Échec d'écriture après qu'un réseau a accepté la publication | Un envoi suit trois temps validés un à un : lignes « en cours » (`sending`), résultat de chaque réseau validé aussitôt, puis statut, journal et notifications. Tant qu'une ligne est « en cours », personne d'autre n'envoie, ne modifie, n'approuve ni ne retire la publication |
| Serveur arrêté, ou écriture perdue, après l'acceptation | La ligne « en cours » passe à « à vérifier » (`unknown`) au bout de 10 minutes et n'est jamais renvoyée toute seule |
| Délai dépassé chez Facebook, enregistré comme un échec | Délai de lecture ou d'écriture, réponse sans identifiant, erreur inattendue : « à vérifier » ; l'écran demande de regarder la Page avant de relancer. Un délai de connexion reste un échec net |
| Jeton illisible : l'envoi recommençait sans fin et en silence | Devient un échec enregistré (« secret illisible »), avec journal et notification ; toute autre erreur avant l'appel est aussi un échec enregistré |
| Réponse Facebook inattendue (liste, erreur en texte) | Lue sans planter ; un succès sans identifiant est « à vérifier » |
| Hashtags non envoyés | Ajoutés au texte de chaque réseau quand il ne les contient pas |

### Droits, états et modifications (service)

| Remarque | Correction |
|---|---|
| Validateur sans le droit de relire | Refusé (422) ; la liste des validateurs et « toute l'équipe » ne contiennent que ceux qui relisent ; soi-même seulement avec le droit de valider ses publications |
| « Publier maintenant » depuis la validation sans le droit de publier | Le droit est exigé dès que `publish_now` est vrai |
| Approbation d'un contenu corrigé après un échec | Les réseaux en échec repartent ; ceux « à vérifier » et ceux déjà publiés ne bougent pas |
| Relance impossible après une publication partielle | Autorisée ; seuls les réseaux en échec ou à vérifier repartent |
| Date effacée sur une publication programmée | Refusée (422) pour « approuvée » et « programmée » |
| Reprogrammer une publication « approuvée » | Elle passe à « programmée », donc entre dans la file |
| Hashtags effacés par une modification sans changement | Ils suivent la légende seulement si elle change et qu'on n'en donne pas |
| `captions_by_platform: null` sans effet | Efface les légendes par réseau ; l'absence du champ les garde |
| Changer seulement le rôle (ou seulement le webinaire) | L'autre moitié garde sa valeur ; `null` explicite retire le lien |
| Contrôle du statut puis écriture non atomiques | La ligne est verrouillée avant de lire le statut : modifier, soumettre, corriger, approuver, retirer, relancer |
| Retrait d'une publication en cours d'envoi | Refusé tant qu'un envoi est en cours, ou si un réseau l'a déjà reçue ou doit être vérifié |
| Actions annoncées ≠ routes | « Commenter » demande `read_publications` ; « Retirer » (auteur) demande `create_publications` ; « Relancer » aussi pour « partiellement publiée » |
| Webinaires limités à 200 | Tous les webinaires à venir ou en brouillon sont proposés, puis les 200 plus récents parmi les passés et annulés |
| Brouillon d'avant la Médiathèque : une correction de légende échouait | Les anciens fichiers renvoyés à l'identique sont conservés ; un nouveau fichier doit venir de la Médiathèque |

### Interface

| Remarque | Correction |
|---|---|
| Joindre un fichier sans `manage_media` | Message avant la saisie ; formats à médias bloqués avec la raison ; bouton d'ajout masqué dans la modification |
| Fichier ajouté pendant l'envoi | Ajout refusé pendant un envoi |
| Enregistrer puis renvoyer : l'écran gardait l'ancien statut si le renvoi échouait | La publication est mise à jour dès que l'enregistrement réussit |
| « Retirée » affichée comme « Brouillon » | La frise du cycle est masquée pour une publication retirée |
| Règle des rôles de webinaire écrite deux fois | Un seul assistant `rolesFor` |
| Envoi « à vérifier » | Bandeau et libellé « À vérifier sur la Page » |

### Réglages et tests

- `PUBLICATION_DISPATCH_INTERVAL_SECONDS` doit valoir au moins 1.
- Le test du cycle de notification impose `PUBLICATION_SENDING_ENABLED=false` : il ne dépend plus du `.env`.
- 26 tests ajoutés pour ces remarques ; 3 anciens adaptés (compte qui relit et programme, hashtag ajouté au texte du réseau, délai de lecture « à vérifier »).

**Migration `0019` modifiée** : l'état d'un envoi accepte `sending` et `unknown`. La `0019` n'est pas fusionnée et n'a été appliquée à aucune base partagée ; si vous l'avez montée sur une copie, refaites-la.
