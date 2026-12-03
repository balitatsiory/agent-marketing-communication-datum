# Rapport : Newsletters, lots N0 à N3 et corrections NL-2 à NL-7

3 décembre 2026. Branche `claude/newsletters`, partie de `main`.

**État : écrit, testé et proposé dans la PR 61, non fusionnée. Votre base de développement n'a pas été touchée** (elle est à `0029`).

## 1. Résumé

| Lot | Contenu | Migration | Corrections |
|---|---|---|---|
| N0 | Désinscription et retrait des prototypes | `0030` | NL-2, NL-7 |
| N1 | Versions « en service », français et anglais, journal des envois | `0031` | NL-6 |
| N2 | Webinaire, programmation, rappels, annulation, simulation | `0032` | NL-3, NL-4 |
| N3 | Essais, relance, confirmation d'inscription | `0033` | NL-5 |

## 2. Ajouté

- Lien « Se désabonner » et en-tête `List-Unsubscribe` dans chaque message ; page `/desabonnement/:jeton` ; case de
  réabonnement sur le formulaire d'inscription. L'adresse n'est gardée qu'en empreinte et n'apparaît dans aucune URL.
- Versions mises en service, y compris une plus ancienne ; texte par langue.
- Envoi programmé, rappels (la veille et une heure avant, réglables), annulation avec motif, historique.
- « Tous les inscrits, pris au moment de l'envoi » ; relance des seuls échecs.
- Confirmation d'inscription selon D27 ; reprise des inscrits Zoom avant un rappel pour « Page Zoom ».
- Réglages : `PUBLIC_APP_URL`, `NEWSLETTER_AUTOMATIC_SENDING`, `NEWSLETTER_SIMULATION`, `NEWSLETTER_SIMULATION_DIR`,
  `NEWSLETTER_INTERVAL_SECONDS` (voir `.env.example`).

## 3. Retiré

- `/newsletter/envois_prototype` et `/newsletter/modeles_prototype`, avec leurs données fictives et `email-preview`.
- Les colonnes de texte et d'état de `mail_templates` : le texte vit dans les versions.

## 4. Modifié

- Un texte modifié ne part qu'une fois sa version **mise en service**.
- Les messages d'un webinaire vont à **tous les inscrits** sauf désabonnés (D25) ; le consentement « actualités » ne les
  filtre plus. Les textes du formulaire et de l'écran le disent.
- Les rappels des envois et du modèle de confirmation annoncent « la veille » et « une heure avant ».
- L'effacement d'un inscrit efface aussi sa trace dans les envois.

## 5. Mise en service

```powershell
alembic upgrade head
```

**Avant d'activer les confirmations**, mettez à jour le modèle de confirmation **déjà installé** : il garde son texte
(« deux heures avant ») tant qu'une nouvelle version n'est pas mise en service. Réglez aussi `PUBLIC_APP_URL`.

Puis, pour essayer sans rien envoyer, dans `backend/.env` :

```
NEWSLETTER_SIMULATION=true
NEWSLETTER_AUTOMATIC_SENDING=true
```

Les messages sont écrits en `.eml` dans `var/courriels`, relatif au dossier d'où le serveur est lancé
(`backend/var/courriels` s'il démarre depuis `backend/`) ; un chemin absolu est possible.

Les retours arrière perdent les désinscriptions (`0030`), les textes autres que français et le journal (`0031`), les
programmations et délais (`0032`), les essais (`0033`).

## 6. Choix faits, à confirmer

| Sujet | Choix |
|---|---|
| Nouveaux essais | 3 au plus, après 5 puis 30 minutes, seulement si l'envoi automatique est activé |
| Rappel en retard | Au-delà de 30 minutes (serveur arrêté), il est annulé |
| Rappel annulé à la main | Il n'est pas recréé, sauf si la séance change de date |
| Interruption pendant un envoi | Le destinataire est marqué « résultat inconnu » et ne repart que par « Relancer » |
| Confirmation et envoi désactivé | Aucune confirmation n'est mise en attente : rien ne partira en retard à l'activation |
| Réabonnement par le formulaire | La case envoie un lien à l'adresse (un par heure au plus) ; seul ce lien réabonne |

## 7. Vérifications

| Contrôle | Résultat |
|---|---|
| Tests du serveur (suite complète, après la relecture) | 587 réussis, 2 échecs connus dans `tests/test_config.py` (votre `.env`) |
| Migrations | Montées et descendues sur une **copie** de votre base : les 5 modèles gardent le même contenu |
| Style et types | `ruff` et `mypy` sans erreur sur les fichiers touchés |
| Frontend | Compilation de production et 17 tests réussis |
| À l'écran (base jetable, simulation) | Rappel réglé, webinaire, inscription, confirmation écrite en fichier après relance, désinscription, nouvelle version hors service ; aucune erreur dans la console |

## 8. Relecture de la PR 61 (CodeRabbit)

24 remarques, toutes vérifiées dans le code.

| Sujet | Correction |
|---|---|
| Relance pendant un départ : doublon possible | Chaque départ est marqué pour 15 minutes ; la relance le laisse |
| Résultat tardif qui effaçait une annulation | Statut relu sous verrou après le transport ; une annulation reste |
| Réabonnement sans preuve | Lien envoyé à l'adresse |
| Langue désactivée bloquant les modifications | Ses textes sont repris d'une version à l'autre |
| Confirmations simultanées : perte ou mauvais compte | Une préparation à la fois par webinaire ; nombre compté sur les lignes |
| Versions et mise en service simultanées | Verrou sur le modèle |
| Liste, recherche, statut, prénom, jeton, fiche d'envoi | Corrigés (liste : dernière version et version en service seulement) |
| Écrans : langue, délais, fiche refermée | Corrigés |
| Retour arrière `0031` | La liste des variables est reconstituée |
| Clé `TOKEN_ENCRYPTION_KEY` | Règle écrite dans `.env.example` : ne pas la changer sans plan |
| Documentation | Mise à jour |

La colonne `resubscribe_requested_at` (`0030`) et `sending_until` (`0033`) ont été ajoutées à ces migrations, non encore
appliquées à votre base.

## 9. Pas fait

- Aucun message réellement envoyé par IONOS, aucun essai avec Zoom.
- Le rappel déclenché à son heure n'a été vérifié que par les tests, pas à l'écran jusqu'au fichier.
- La publication jointe à un envoi n'a pas d'écran ; l'anglais s'écrit mais aucun inscrit n'a encore de langue.
