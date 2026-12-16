# LinkedIn : connexion OAuth, renouvellement des jetons et relevé

Branche `claude/linkedin-community-api-integration-8e30aa`. **Aucune migration.**
Couvre le raccordement et la lecture d'une Page LinkedIn. La publication n'est pas écrite.

## Ce qui est fait

- **Raccordement OAuth** : Réseaux → Connecter un compte → Raccordement OAuth → « Se connecter
  avec LinkedIn », puis choix des Pages (rôle super administrateur exigé). La saisie manuelle reste
  possible ; l'identifiant est le numéro de la Page.
- **Renouvellement** : toutes les heures, 7 jours avant l'échéance. Sans jeton de renouvellement,
  le compte passe « à reconnecter » à l'échéance et l'équipe est prévenue.
- **Vérification, statistiques, publications parues** : mêmes boutons et même relevé quotidien que
  Meta. Mesures : abonnés, impressions (vues), portée, interactions.

## Mise en service

1. Portail développeur LinkedIn, onglet « Auth » : relever le client id et le secret, ajouter
   l'adresse de retour `http://localhost:4200/reseaux/retour-linkedin` (et celle du serveur,
   `https://<domaine>/reseaux/retour-linkedin`).
2. `.env` : `LINKEDIN_CLIENT_ID`, `LINKEDIN_CLIENT_SECRET`. Redémarrer.
3. Si LinkedIn répond `unauthorized_scope_error`, aligner `LINKEDIN_SCOPES` sur les permissions
   listées dans l'onglet « Auth ».
4. Relevé quotidien : `SOCIAL_COLLECTION_ENABLED=true`.

## Vérifications

- Suite du serveur : 751 réussis, 1 échec antérieur
  (`test_migration_0002::test_les_plateformes_sont_semees_desactivees_et_sans_api`).
- `test_linkedin.py` : LinkedIn simulé. Application compilée et parcours joué dans le navigateur
  contre un faux LinkedIn.
- **Non essayé contre le vrai LinkedIn.**

## Après la relecture de la PR 82

Les 8 remarques de CodeRabbit sont traitées, chacune avec un essai.

| Remarque | Correction |
|---|---|
| Sans identifiants OAuth, un jeton saisi à la main expirait sans alerte | La surveillance des échéances tourne toujours ; seul le renouvellement exige les identifiants |
| Un refus de renouvellement arrêtait aussi une Page encore valable | Chaque Page est jugée sur sa propre échéance |
| Un compteur absent d'une réponse partielle remettait la valeur à zéro | Il reste inconnu ; une publication sans aucune activité vaut toujours zéro |
| La vérification exigeait le droit de publier | Seuls les droits de lecture sont exigés |
| Rôles et publications lus sur la première page de résultats seulement | Les pages suivantes sont lues (10 au plus) |
| LinkedIn ignoré par l'alerte « données manquantes » | La veille suit la même liste de réseaux que le relevé |
| Billet refusé au-delà d'environ 90 Pages | Limite relevée |

## Limites

- Niveau « Development » : quota d'appels réduit (100 à 500 par application selon la doc, période
  non précisée). Un relevé coûte environ 6 appels par Page et par jour.
- Le renouvellement automatique est réservé par LinkedIn à certains partenaires.
- Version d'API `202611`, à relever avant novembre 2027 (`social_platforms.api_version`).
- Les abonnés des jours passés ne sont pas reconstitués : la courbe commence au premier relevé.
- Statistiques limitées aux 12 derniers mois et au trafic non sponsorisé.
- L'import lit les 50 publications les plus récentes.

## Défaut antérieur constaté

Sur une base vierge, `alembic upgrade head` échoue à la migration `0004` (plusieurs instructions
dans un seul `op.execute`, refusé par asyncpg). Les bases déjà migrées ne sont pas touchées.
