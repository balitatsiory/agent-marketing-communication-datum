# Rapport : Publications, lot P3a (écrans du nouveau cycle)

2 décembre 2026. Branche `claude/publications-p2`, empilée sur la PR 54 (lot P2). Aucune migration.

**État : écrit, compilé, testé et essayé dans un navigateur. Rien n'est poussé.**

## 1. Résumé

| Demande | Fait |
|---|---|
| P3 : écrans sur `/publications-v2` | Découpé en P3a (création et détail) et P3b (liste générale, calendrier, tableau de bord) |
| D12 : joindre un fichier sans `manage_media` | Appliquée (commit à part) |

## 2. Ajouté

- `core/api/publications-cycle.api.ts` : client d'API du nouveau cycle.
- `core/models/publication-cycle.ts` : pastilles de statut, libellés, conversion de l'heure d'Antananarivo (UTC+3).
- `/publications/cycle` : liste du nouveau cycle (filtre statut, « mes publications », pagination).
- `/publications/cycle/:id` : détail. Comptes visés avec leur journal, médias, journal de la publication ; gestes permis par le serveur
  (`allowed_actions`) : envoyer, approuver (la version lue est renvoyée), demander une correction, programmer, commenter, annuler,
  relancer un compte, retirer un compte, modifier la légende et la date d'un compte.
- Entrée « Cycle de validation » au menu Publier.

## 3. Retiré de l'écran de création

| Retiré | Pourquoi |
|---|---|
| Choix du validateur | Le nouveau cycle prévient toutes les personnes qui peuvent relire |
| « Maintenant » | Le nouveau cycle exige une date de départ à venir |
| Événement lié | Le nouveau cycle n'a pas encore le lien vers un webinaire (lot W3) |

## 4. Changé

- `/publications/nouvelle` crée sur `/publications-v2` : un compte visé par compte raccordé du réseau choisi (un réseau qui a deux comptes en vise deux).
- Les notifications du nouveau cycle ouvrent `/publications/cycle/{id}` : plus de collision avec l'ancien module.

## 5. Vérifications

| Vérification | Résultat |
|---|---|
| Compilation | Réussie ; seuls les avertissements de budget de style déjà présents |
| Tests frontend | 14 réussis (4 ajoutés : heure d'Antananarivo, aller-retour, pastilles) |
| Tests serveur | Tests P2 réussis, dont le lien de notification |
| Navigateur | Fait sur une base d'essai à la révision `0021` (copie jetable, supprimée ensuite) : création « texte seul » par une rédactrice, liste et fiche vues par un relecteur, approbation (publication et compte « programmés », journal au nom du relecteur), modification d'une légende (« Légende modifiée », statut inchangé), annulation (publication et compte « annulés »). Aucune erreur en console |

## 6. À savoir

1. L'ancien écran de détail `/publications/:id` et la liste générale lisent toujours l'ancien module : une publication créée par le nouvel écran n'y apparaît pas, elle est dans « Cycle de validation ».
2. Le départ vers les réseaux n'est pas branché sur le nouveau cycle (P4). Le détail le dit.
3. **Défauts trouvés à l'essai et corrigés** : cartes de compte qui débordaient sur écran étroit, format affiché en code (`text`) au lieu de « Texte seul », colonne « Réseaux » mal alignée, bouton « Créer une publication » montré sans le droit.
4. **Pas essayé** : création avec des médias (le dépôt de fichier n'a pas pu être piloté depuis le navigateur de test), correction demandée puis renvoi, relance d'un compte en échec (le départ réel n'existe pas avant P4).
5. P3b : liste générale avec les posts importés (`social_posts`), statistiques, calendrier, tableau de bord, bouton du générateur.
