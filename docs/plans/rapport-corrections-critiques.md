# Rapport : corrections critiques restantes (NL-1, CAL-1, TDB-1) et CAL-2

2 décembre 2026. Branche `claude/corrections-critiques`, partie de `main` (`7318320`, PR 47 fusionnée).
Aucune migration.

**État : écrit et testé dans le dossier de travail, rien n'est commité ni poussé.** Avec ces corrections,
les 11 corrections de priorité 1 du plan sont toutes appliquées.

## 1. Résumé

| Correction | Fait |
|---|---|
| NL-1 | Un envoi de newsletter n'utilise plus aucune valeur d'exemple : valeurs saisies ou tirées du webinaire, envoi bloqué s'il en manque |
| CAL-1 | Le calendrier lit les publications et les webinaires de l'API |
| TDB-1 | Le tableau de bord lit l'API ; ce qui n'a pas de donnée est retiré |
| CAL-2 (en plus) | Le bouton du panneau du calendrier, qui ne faisait rien, ouvre la publication |

## 2. NL-1 : newsletters

Le serveur remplaçait toute variable absente par une valeur d'exemple (« Mialy », « Piloter sa donnée sans équipe data »,
liens en `/exemple`) : elles partaient dans de vrais e-mails.

| Avant | Après |
|---|---|
| Valeurs manquantes complétées par des exemples | 422 `missing_variables`, avant tout enregistrement, avec la liste des valeurs manquantes |
| « Bonjour Mialy » pour un destinataire sans nom | 422 `missing_recipient_name` tant qu'aucun prénom par défaut n'est saisi ; un destinataire nommé garde son prénom |
| Aucun champ à l'écran | Un champ par variable du modèle (`variables_to_fill`), préremplissable depuis un webinaire |
| Aucune garantie finale | Un message qui contient encore un `{{…}}` (hors commentaires HTML) est refusé |

- **Webinaire** : `GET /newsletter/webinar-variables/{id}` (ou `id_webinars` à l'envoi) fournit titre, date, heure, fuseau, durée,
  lien d'accès et lien de rediffusion, **seulement ceux que le webinaire connaît**. Date et heure sont celles d'Antananarivo
  (GMT+3 si le webinaire n'a pas de fuseau lisible). La saisie prime sur le webinaire.
- **Aperçu d'un modèle** : il garde ses valeurs d'exemple, c'est son rôle.
- 5 tests ajoutés (`TestValeursReelles`) ; les tests d'envoi existants donnent maintenant de vraies valeurs.

## 3. CAL-1 et CAL-2 : calendrier

- Le magasin des publications ne contient plus de publication d'exemple (fichier `publications.data.ts` supprimé, 975 lignes) :
  il charge celles de l'API, avec états « chargement » et « erreur » (bouton « Réessayer »).
- Le calendrier montre aussi les **webinaires datés** (couleur distincte, lien vers la fiche), en vue mois et dans « À venir ».
- Vue Kanban : mêmes données, cartes cliquables. CAL-2 : le bouton du panneau ouvre la publication.
- La page « Webinaires (démo) » charge elle aussi les vraies publications.

## 4. TDB-1 : tableau de bord

| Bloc | Source |
|---|---|
| À traiter | Publications à valider, comptes à reconnecter, envois de newsletter à reprendre : statistiques de l'API |
| Compteurs | Statistiques des publications (publiées, programmées, à valider, brouillons) |
| Abonnés | Relevés quotidiens des comptes actifs, regroupés par réseau ; sans relevé, le bloc le dit |
| Webinaires | Statistiques et deux prochaines séances de l'API |
| Publications qui ont porté | Publications parues de l'API |
| Par canal | Publications par réseau et abonnés des comptes |

Un bloc dont le chargement échoue le dit (bandeau « Impossible de charger… », bouton « Réessayer ») : il n'affiche pas de zéros.

**Retiré, faute de donnée** : les messages non lus et hors délai (aucune API de messagerie), la barre de présence aux webinaires
(aucune présence enregistrée), et le bouton « 30 derniers jours », qui ne faisait rien.

## 5. Vérifications

| Vérification | Résultat |
|---|---|
| Suite serveur | 548 tests : 546 réussis, 2 échecs identiques sur `main` (`test_config.py`). 5 tests ajoutés pour NL-1 ; les tests d'envoi existants adaptés |
| `ruff` et `mypy` | Aucune alerte nouvelle : les 53 alertes `ruff` et 36 `mypy` existaient déjà (`ai_models`, `social_accounts`, `notifications`, `core/storage`) |
| Interface | Compilation de développement et 10 tests réussis |
| Application | Sur une copie : calendrier (3 publications et 2 webinaires du mois, Kanban par statut), tableau de bord (compteurs, courbe de 10 relevés, bloc messages absent), formulaire d'envoi (champs vides, envoi bloqué, valeurs du webinaire préremplies, « lien d'accès » manquant tant qu'il n'est pas saisi) |

Aucun e-mail n'a été envoyé : l'envoi réel n'a pas été essayé.

## 6. À savoir

1. **Compilation de production en échec sur `main`** : `publication-generator.scss` dépasse le plafond de 20 ko (21,04 ko).
   Elle vient de la PR 48 et n'a rien à voir avec ce travail ; la compilation de développement passe. Une ligne dans
   `frontend/angular.json` (budget) ou un allègement du style la règle.
2. **Menu latéral** : ses compteurs écrits en dur (calendrier, messages, réseaux, modèles IA, utilisateurs) existent
   toujours : c'est TDB-2, non traité ici.
3. **Messages** : le bloc est retiré du tableau de bord, mais l'écran `/messages` reste à données fictives (MSG-1).
4. **Un webinaire sans lien d'accès** bloque l'envoi d'une confirmation : le lien se saisit à la main.
5. **Non traité** : NL-2 à NL-7 (désinscription, rattachement à un webinaire, envoi programmé…), RES-1 à 3, WEB-1 à 8.
