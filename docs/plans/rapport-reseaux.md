# Réseaux et connecteurs : relevé quotidien et alerte de reconnexion

Branche `claude/reseaux-connecteurs`, 03/12. Corrections RES-1 et RES-3 du chapitre 7 du plan.
**Une migration de données (`0034`), aucun changement d'écran.**

## Ce qui est fait

### RES-1 : relevé quotidien

- Quand `SOCIAL_COLLECTION_ENABLED=true`, le serveur vérifie toutes les heures
  (`SOCIAL_COLLECTION_INTERVAL_SECONDS`) ce qui n'a pas été relevé dans la journée (UTC).
- Par compte **actif** Facebook ou Instagram : statistiques, puis publications parues. Une
  actualisation faite à la main compte pour la journée.
- Premier relevé : 30 jours ; ensuite les 7 derniers jours, davantage après une interruption.
- Quota atteint ou réseau indisponible : nouvel essai une heure plus tard.
- Au journal des passages du compte, le déclencheur affiche « Automatique ».

### RES-3 : « compte à reconnecter »

- Quand un compte passe à « à reconnecter » ou « autorisation incomplète », tous les utilisateurs
  actifs reçoivent une notification « Alertes comptes » avec le geste à faire et un lien vers le
  compte (D18).
- Le constat peut venir d'une vérification, d'un relevé (manuel ou automatique) ou d'un envoi refusé.
- Une seule alerte par changement d'état ; elle est marquée lue chez tout le monde quand le compte
  est reconnecté, vérifié avec succès ou débranché.

## Défauts corrigés au passage

| Défaut | Effet avant | Maintenant |
|---|---|---|
| Lecture d'un jour : seul le dernier relevé comptait | Un relevé sans les abonnés d'un jour passé les effaçait des courbes, ce que le relevé quotidien aurait rendu systématique | Dernière valeur connue de chaque mesure |
| Refus à l'import des publications | L'état du compte ne changeait pas | Même règle que les statistiques |
| Passage inscrit mais non validé avant l'appel | Un serveur arrêté ne laissait aucune trace ; deux demandes appelaient Meta deux fois | Inscrit d'abord ; le second est refusé (409), abandon après 10 minutes |
| Reconnexion d'une Page | L'Instagram qui emprunte ses clés restait « à reconnecter » | Il repart avec elle |
| Résultat arrivé après une reconnexion ou un débranchement | Il écrasait le nouvel état | Ignoré |
| `tests/modules/newsletter/test_lots.py` | 5 échecs selon le `.env` du poste | Réglages fixés par les tests |

## Après la relecture de la PR 62

Les 7 remarques de CodeRabbit sont traitées.

| Remarque | Correction |
|---|---|
| Une base installée par les migrations débranche un compte dont l'autorisation est retirée, sans alerte | **Migration `0034`** : les causes de panne reprennent les sept valeurs de la conception du 27/10. Elle ne change rien à une base déjà conforme |
| Instagram non relancé après une autorisation retirée | Réglé par la même migration |
| Un refus d'envoi tardif touchait un compte reconnecté | Ignoré si la clé a été remplacée ou révoquée |
| Une vérification réussie effaçait une panne constatée pendant l'appel | Le succès ne s'applique que si l'état du compte n'a pas changé |
| Minuit abrégeait l'attente d'une heure | Le délai passe avant le changement de jour |
| Le relevé pouvait refaire une actualisation manuelle faite pendant la tournée | Nouvelle vérification juste avant chaque appel |
| Quota ou panne sur les mesures compté comme un succès | Le passage échoue et reprend une heure plus tard |

La cause de l'écart des référentiels : la correction avait été écrite le 20/11 dans le commit `0875ebd`,
sur une branche jamais fusionnée.

**Après fusion : `alembic upgrade head`.**

## Pour l'essayer

1. Vérifier un compte avec un jeton périmé : la fiche passe « à reconnecter » et la notification arrive.
2. Reconnecter le compte : la notification est marquée lue.
3. Ajouter `SOCIAL_COLLECTION_ENABLED=true` au `.env`, redémarrer, ouvrir le journal des passages :
   deux lignes « Automatique » par compte Facebook ou Instagram. **Cela appelle réellement Meta**, et
   met à jour les titres et compteurs des publications parues.

## Vérifications

- Suite complète du serveur, sans les réglages d'envoi du poste : 602 réussis, 1 échec déjà connu
  (`test_config`, stockage `r2` du `.env`).
- Après la correction des essais newsletters : newsletters, comptes et publications avec le `.env`
  du poste, 120 réussis.
- Essai de bout en bout : vrai serveur, vraie boucle, faux Meta local, base jetable. Un compte sain
  relevé une fois ; un compte au jeton périmé passé « à reconnecter » avec une alerte, sans second
  appel.
- Après la relecture : suite complète, 612 réussis, même échec connu ; migration `0034` essayée sur une copie de la
  base de développement (aucune valeur changée) et sur les valeurs provisoires des migrations.
- **Non essayé** : contre le vrai Meta ; les écrans n'ont pas été rejoués (aucun code d'écran modifié).

## Limites

- LinkedIn et TikTok : aucune lecture n'est écrite, leurs comptes ne sont ni relevés ni surveillés.
- Pas d'alerte avant l'expiration d'un jeton, seulement quand il ne répond plus.
- Le relevé ne détecte pas les publications supprimées sur le réseau.

## Reste : RES-2 (lot C1)

Journal des appels API et file des erreurs non classées. `social_api_calls` et
`social_account_unknown_errors` sont « à valider » dans la conception, la seconde n'y est pas
détaillée au-delà de ses colonnes, et `format_mappings` n'a pas de colonnes vérifiées. Rien n'est
créé tant que ces tables ne sont pas validées.
