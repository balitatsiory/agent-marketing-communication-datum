# Rapport : Publications, lot P4 (envoi vers les réseaux sur les comptes visés)

2 décembre 2026. Branche `claude/publications-p2`, empilée sur la PR 54. Aucune migration.

**État : écrit et testé avec des réseaux simulés. Rien n'est poussé. Aucun envoi réel n'a été fait** : il faut une Page Facebook de test et son jeton.

## 1. Résumé

| Demande | Fait |
|---|---|
| Planificateur sur les comptes visés | Fait (`cycle_envoi.py`) |
| Connecteur Facebook | Le connecteur existant (`connectors.py`) est réutilisé tel quel |
| « Un post réel sur une page de test » | **Pas fait** : testé avec un faux réseau seulement |
| Retrait après envoi (`removed`) | Pas fait |

## 2. Ajouté

- **`cycle_envoi.py`** : trois temps, chacun validé en base avant le suivant.
  1. *Préparer* : la publication est verrouillée sans attente (`FOR UPDATE SKIP LOCKED`) ; les envois interrompus sont repris ; chaque compte dû passe à `publishing`, le journal reçoit `sent` (compte, et publication la première fois) ; validation.
  2. *Envoyer* : le réseau est appelé, compte par compte, avec **le compte visé** (et non plus « le premier compte du réseau »), sa légende, son jeton et les médias dans l'ordre.
  3. *Enregistrer* : le résultat de chaque compte est validé tout de suite (`published` ou `failed`) ; quand tous sont terminés, la publication passe à `published`, `partially_published` ou `failed`, et son auteur reçoit une notification (avec le lien du nouvel écran).
- Le post paru est gardé dans `social_posts` et rattaché au compte visé (`id_social_posts`) ; s'il existe déjà (importé avant), il est réutilisé : la liste générale ne le compte qu'une fois.
- **Jamais deux fois** : un compte en échec ne repart que par « Relancer ». Un résultat inconnu (le réseau ne répond pas après avoir reçu la requête, serveur arrêté) devient `failed` avec `uncertain` vrai, et n'est jamais renvoyé tout seul. Les envois « en cours » depuis plus de 10 minutes sont repris de la même façon.
- Le journal n'a aucune personne pour `sent`, `published` et `failed`.
- La boucle existante (`PUBLICATION_SENDING_ENABLED`, désactivée par défaut) traite aussi le nouveau cycle.
- La fiche d'une publication dit si l'envoi est activé (`sending_enabled`), et signale les comptes « à vérifier ».
- 9 tests (réseau simulé) : envoi réussi et journal, rien avant l'heure, échec net puis relance manuelle, résultat inconnu, réseau sans connecteur (publiée partiellement), envoi interrompu, modification refusée pendant l'envoi, planificateur et arrêt, post déjà importé.

## 3. Retiré

Rien. L'ancien répartiteur continue de traiter l'ancien circuit jusqu'au lot P5.

## 4. Changé

- La fiche du cycle ne dit plus « le départ n'est pas branché » : elle dit si l'envoi est activé sur le serveur.

## 5. Vérifications

| Vérification | Résultat |
|---|---|
| Tests serveur | 611 tests : 609 réussis, 2 échecs sur `tests/test_config.py` (ils lisent le `.env` du dossier principal, où le stockage est `r2`). 9 tests ajoutés |
| Frontend | Compilation réussie, 14 tests réussis |
| Envoi réel | **Non fait** |

## 6. À savoir

1. **Pour essayer sur une vraie Page** : un compte Facebook raccordé avec un jeton valide, `PUBLICATION_SENDING_ENABLED=true`, une publication approuvée avec une date proche. Commencer par du texte seul. Rien dans ce lot n'a été essayé contre Facebook.
2. **Carrousel** : refusé par le connecteur Facebook (message clair), comme avant.
3. **Autres réseaux** : Instagram, LinkedIn et TikTok échouent avec « pas pris en charge », jamais simulés.
4. **Plusieurs processus** : le verrouillage de ligne évite les doubles envois.
5. **Une panne d'écriture après un envoi accepté** laisse le compte « en cours » ; après 10 minutes, il devient « à vérifier ».
6. **Non traité** : retrait après envoi (`removed`, appel au réseau), reprise des données de `publication_workflows` (P5).
