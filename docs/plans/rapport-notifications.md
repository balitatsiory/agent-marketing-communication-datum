# Notifications — lots NT1 à NT3

4 décembre. Migrations `0035` (référentiels) et `0036` (événements, destinataires, suivi).

## Ce qui a été fait

- Un événement est enregistré une fois ; chaque destinataire a son suivi : vu, lu, archivé. Le texte
  n'est jamais stocké.
- Publications et comptes réseaux émettent par `notifications.service.emettre` ; ce qui est traité est
  marqué lu par `solder`.
- Écran : « Critiques non lues » en tête, « Archiver » à la place de la suppression, filtres « Déjà
  vues » et « Archivées », types lus dans la base.
- Les anciennes lignes sont reprises avec leur titre, leur texte et leur origine (migrations `0036` et
  `0038`) ; l'ancienne table est gardée sous `notifications_anciennes`.

## Changements visibles

- Le titre est le nom du type ; le nom de la publication est dans la phrase.
- Une publication parue sur plusieurs comptes donne un avis par compte (D17).
- Une légende changée après approbation prévient de nouveau les relecteurs.

## Pour l'essayer

Appliquer les migrations (dossier `backend`), puis redémarrer l'API :

```powershell
.\.venv\Scripts\alembic.exe upgrade head
```

Il faut deux comptes : **A** (auteur : `read_publications`, `create_publications`) et **R**
(relecteur : `read_publications`, `review_publications`). Une demande de validation va à tous les
relecteurs sauf l'auteur.

| N° | Faire | Résultat attendu |
|---|---|---|
| 1 | Ouvrir `/notifications` après la migration | Les anciennes lignes gardent leur titre, leur texte, leur origine et leur état lu ou non lu |
| 2 | A crée une publication et l'envoie à la validation | R reçoit « Publication à valider » : « « T » attend votre validation. Envoyée par A. », bouton « Voir et valider » ; le compteur du menu augmente ; A ne reçoit rien |
| 3 | R demande une correction : « préciser l'heure » | La demande de R passe en lue toute seule ; A reçoit « Publication à corriger » avec le motif et « Demandé par R. » |
| 4 | A corrige et renvoie | R reçoit une nouvelle demande, « Renvoyée par A. » ; l'ancienne reste lue |
| 5 | R approuve, date future, envoi désactivé | A reçoit « Publication approuvée » : « Par R : elle est programmée. L'envoi vers les réseaux n'est pas activé… » |
| 6 | A change la légende d'un compte de cette publication | La publication repart en relecture ; R reçoit une nouvelle demande |
| 7 | Sur une autre publication en relecture, R refuse avec un motif | A reçoit « Publication refusée » avec le motif |
| 8 | R annule une publication de A pas encore partie | A reçoit « Publication annulée » : « annulée par R », puis le motif |
| 9 | Archiver une notification | Elle quitte la liste ; elle est sous « Archivées » ; « Désarchiver » la ramène |
| 10 | « Tout marquer comme lu » | Le compteur du menu tombe à zéro ; rien ne disparaît |
| 11 | Chercher un mot du motif | Seules les notifications qui le contiennent restent |
| 12 | Se connecter avec un autre compte | Ni lecture ni archivage de A ne s'y voient : chacun a son suivi |

### Alerte de compte (appelle réellement Meta)

| N° | Faire | Résultat attendu |
|---|---|---|
| 13 | « Vérifier » un compte Facebook dont le jeton ne fonctionne plus | Tout le monde reçoit « Compte à reconnecter », dans « Critiques non lues », bouton « Voir le compte » |
| 14 | Reconnecter ce compte | L'alerte passe en lue chez tout le monde |

### Échec d'envoi (facultatif)

**Attention :** avec `PUBLICATION_SENDING_ENABLED=true`, toute publication Facebook programmée et
arrivée à échéance part **pour de vrai**. Vérifier qu'aucune n'attend, et remettre `false` après.

| N° | Faire | Résultat attendu |
|---|---|---|
| 15 | Programmer à quelques minutes une publication visant **Instagram seul**, l'approuver, attendre | A reçoit « Publication échouée » : « n'a pas été publiée sur Instagram : L'envoi automatique n'est pas pris en charge… » |
| 16 | Relancer le compte en échec | L'alerte passe en lue ; un nouvel échec arrive au passage suivant |

Instagram n'a pas de connecteur : rien n'est envoyé au réseau.

## Vérifications

- Suite complète du serveur : 650 réussis, 1 échec déjà connu (`test_config`, stockage `r2`).
- Écran : compilation réussie, 17 essais réussis.
- Migration : montée, retour et remontée sur une copie de la base de développement.
- Écran essayé sur une base jetable : liste, archivage, vue « Archivées », largeur réduite.
- **Non essayé** : envoi réel vers un réseau ; vrai Meta ; scénarios 6 et 11 à l'écran (le premier est
  vérifié par les essais du serveur).

## Limites

- Les 17 types de NT4 sont inactifs : webinaires, newsletters, génération, droits n'émettent rien.
- Le retour arrière de `0036` perd les notifications créées depuis la montée.

# NT4 — les avis des autres modules

Migrations `0037` (les 17 types sont activés) et `0038` (origine des anciennes lignes). Appliquer `alembic upgrade head`, redémarrer l'API.

| N° | Faire | Résultat attendu |
|---|---|---|
| 17 | Valider un webinaire | Tout le monde reçoit « Webinaire créé », avec la date de la séance |
| 18 | Changer sa date ou son lien | « Webinaire modifié » |
| 19 | L'annuler | « Webinaire retiré », avec le nombre de publications liées |
| 20 | Raccorder puis débrancher un compte portant une publication approuvée | « Compte ajouté », « Compte retiré » ; l'auteur reçoit « Publications bloquées » |
| 21 | Changer les droits d'une personne | Elle seule reçoit « Droits modifiés » |
| 22 | Déposer un fichier non reconnu dans la médiathèque | « Import refusé » à son auteur |
| 23 | Générer des textes | « Propositions prêtes » ; en cas d'échec, « Génération échouée » |
| 24 | Envoyer une newsletter à une adresse | « Lot envoyé » aux relecteurs |
| 25 | Laisser une publication non validée à moins de 24 h de sa date | Son auteur reçoit « Publication non validée » (dans les 15 minutes), une seule fois |

Plus longs à provoquer, vérifiés par les essais du serveur : création Zoom ratée, modèle IA muet,
confirmation ou rappel non envoyé, données non reçues depuis deux jours.

# WEB-13 — report et annulation annoncés

Pour essayer sans rien envoyer : `NEWSLETTER_SIMULATION=true` dans `backend/.env`, puis **redémarrer
l'API** (le réglage n'est lu qu'au démarrage ; les messages sont alors écrits en fichiers). **Sans cela, les inscrits reçoivent réellement le message.**

| N° | Faire | Résultat attendu |
|---|---|---|
| 26 | Changer la date d'un webinaire validé, séance à venir, avec au moins un inscrit non désabonné | La fenêtre « Prévenir les inscrits » s'ouvre ; « Enregistrer et prévenir » enregistre et envoie |
| 27 | Même geste, puis « Ne rien changer » | La date reste l'ancienne |
| 28 | Annuler ce webinaire | La même fenêtre, avec le modèle d'annulation ; la fiche dit que le message est parti |
| 29 | Archiver un webinaire à venir qui a des inscrits | Refusé : « annulez-le d'abord » |
| 30 | Retirer le modèle d'annulation, puis annuler | La fenêtre le dit et n'enregistre rien |
| 31 | Annuler avec un compte sans le droit `send_newsletters` | Refusé, rien ne change |
| 32 | Reporter un webinaire sans inscrit | Enregistré directement, sans fenêtre |
| 33 | Annuler avec un serveur de messagerie qui refuse | Le webinaire est annulé, un message dit combien d'inscrits n'ont rien reçu, et la fiche propose « Prévenir les inscrits » |

## Vérifications (NT4 et WEB-13)

- Suite complète du serveur : 665 réussis, 1 échec déjà connu (`test_config`, stockage `r2`).
- Écran : compilation et 17 essais réussis ; sur une base jetable, en simulation : report puis annulation
  avec leur message, avis affichés dans `/notifications`.
- Migration `0037` : montée, retour et remontée sur une copie de la base de développement.
- **Non essayé** : envoi réel, vrai Zoom, vrai modèle IA.
