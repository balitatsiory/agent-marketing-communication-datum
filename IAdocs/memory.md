# Contexte du projet — à lire en premier

Ce fichier existe pour qu'une personne — ou un assistant — reprenne le projet sans relire tout
l'historique. Il consigne **ce qui a été décidé, quand et pourquoi**, ainsi que les faits vérifiés.

## 1. Le projet en cinq lignes

**IAGORA** est l'agent IA de marketing et communication digitale de **DATUM Academy**, développé
pendant le stage M2 de **Balita** (ITUniversity / BIHAR). Encadrement : **Arame Niang** et
**Nazim Kazar**. Un second lot, « Agent IA Commercial 2.0 — Prospection et Recrutement », est mené
en parallèle par **Anjara** ; les inscrits aux événements d'IAGORA lui sont transmis (CDC §5.4).

## 2. Documents de référence

| Document | Rôle |
|---|---|
| Fiche de stage | fait autorité sur le périmètre et les huit livrables |
| `Cahier_des_charges_IAGORA_v2-1.docx` (13/09/2026) | livrable n° 1, codes OB/F/E/NF/S |
| `prototype/` | prototype cliquable, issu des wireframes v2.1 |
| `IAdocs/` | ce dossier : PRD, architecture, règles, design, tâches, contexte |
| `IAdocs/base-de-donnees.md` | dictionnaire de données, **généré depuis la base** après chaque migration |
| `backend/README.md` | démarrage, commandes du quotidien, repères |
| `CONTRIBUTING.md`, `docs/TODO.md` | conventions de code ; chantiers non modélisés |

## 3. État au 25 septembre 2026

Le **backend est démarré et fonctionne** : socle, authentification, droits, et les tables des
réseaux sociaux. Il tourne **en local** (PostgreSQL du poste + `uvicorn`), pas en conteneur.

| Ce qui marche | Détail |
|---|---|
| API | FastAPI sur `http://localhost:8000`, documentation Swagger sur `/docs` |
| Base | PostgreSQL local, base **`stage_iagora`**, 9 tables, 5 migrations appliquées |
| Authentification | connexion, renouvellement avec rotation, déconnexion, `/auth/me` |
| Droits | 5 droits (F-22) attribuables un par un, vérifiés à chaque endpoint |
| Réseaux | tables `platforms`, `social_account_statuses`, `social_accounts`, `social_account_metrics` |
| Qualité | 32 tests, `ruff` et `mypy --strict` sans erreur |

**Reste à faire immédiatement :** la collecte des statistiques Meta
(`integrations/social/meta_gateway.py`), qui reprendra les six appels du workflow n8n
`workflows/statistiques-comptes-meta.json`.

Le prototype d'interface a été relu et corrigé. Le module `publications` n'est pas commencé.

## 4. Décisions actées

| Date | Décision | Raison |
|---|---|---|
| 17/09 | **FastAPI**, rangement **par domaine** | typage et documentation générée ; 12 domaines à garder lisibles |
| 17/09 | **API REST**, GraphQL écarté | front en HTML/JS sans framework |
| 17/09 | **n8n en test, Graph API en production** | prototypage rapide, puis moins de dépendances |
| 17/09 | **PostgreSQL**, NoSQL écarté | entités très reliées ; JSONB pour le souple |
| 17/09 | Suppression = **archivage** | l'historique référence les objets |
| 17/09 | **Meta d'abord** (Facebook, Instagram) | LinkedIn et TikTok restent au périmètre, plus tard |
| 18/09 | Clés **`id_<table>` en BIGINT identity** ; FK `id_<table_cible>[_<rôle>]` | choix de l'équipe |
| 18/09 | Statut **`idea` supprimé** ; ajout de `publishing` et `removed` | le cycle commence à `draft` ; éviter le double envoi ; garder visible un post retiré |
| 18/09 | **Tables de référence** `code` + `label` | ajouter une valeur sans migration, libellés affichables, règles portées par la donnée |
| 18/09 | **Historique en table, en ajout seul** ; JSON écarté | requêtes transverses, intégrité, immutabilité |
| 18/09 | Dates passées **déduites** de l'historique | éviter deux sources pour la même information |
| 18/09 | **Archivage selon le statut** ; une publication en ligne reste visible | sinon les statistiques deviennent fausses |
| 18/09 | IAGORA est un **outil interne** | ni multi-organisation, ni facturation, ni inscription libre |
| 21/09 | `null` ≠ `0` pour les statistiques | Meta renvoie un ensemble vide quand la donnée n'existe pas |
| 24/09 | **Python 3.12** dans l'image, **pip + requirements**, SQLAlchemy **asynchrone** | outillage classique, facile à expliquer en soutenance |
| 24/09 | pytest en `--import-mode=importlib` + `pythonpath = ["."]` | deux `test_router.py` dans des dossiers différents feraient échouer la collecte |
| 24/09 | Nom de contrainte **raccourci à la main au-delà de 63 caractères** | PostgreSQL tronque sans prévenir ; `tests/test_naming.py` le vérifie |
| 25/09 | **Commentaires SQL sur chaque table et colonne**, déclarés dans les modèles | la base se documente elle-même ; `IAdocs/base-de-donnees.md` en est généré |
| 25/09 | **Exécution en local**, Docker plus tard | l'utilisateur veut garder la main : journaux dans son terminal, rechargement immédiat, débogage depuis l'éditeur |
| 25/09 | Bases **`stage_iagora`** et **`stage_iagora_test`** | noms choisis par l'utilisateur ; tirets bas, donc pas de guillemets en SQL |
| 25/09 | L'API **refuse de démarrer** si une clé est restée à sa valeur d'exemple | une clé Fernet invalide ne se verrait qu'au premier chiffrement, des semaines plus tard |
| 25/09 | La racine `/` **redirige vers `/docs`** | un 404 sur `http://localhost:8000` laissait croire que l'API n'avait pas démarré |
| 08/10 | Tables d'historique : nom préfixé **`history_`** (par exemple `history_publications`) | choix de l'utilisateur ; remplace `publication_history` et `publication_target_history` cités dans `architecture.md` |
| 25/11 | **Service d'envoi des courriels : SMTP IONOS** (`smtp.ionos.fr`), en SSL/TLS implicite sur le port 465, STARTTLS sur 587 en secours | tranche la question laissée ouverte dans `tasks.md` §6 ; la boîte existe déjà chez l'hébergeur du domaine, aucun service tiers à souscrire |
| 25/11 | Les identifiants d'envoi vivent **en base, chiffrés par Fernet** (`email_account_credentials`), et non dans `.env` | plusieurs comptes possibles, changement de mot de passe sans redéploiement, et la date de chaque remplacement est conservée |
| 25/11 | Un **seul compte d'envoi actif**, tenu par un index unique partiel et non par le service | une requête concurrente ne peut pas créer deux expéditeurs |
| 25/11 | **`aiosmtplib`** plutôt que `smtplib` | `smtplib` est bloquant : un serveur lent immobiliserait la boucle d'événements, donc toute l'API |
| 25/11 | **Une coquille unique** porte la bannière et la signature ; un modèle ne porte que son corps | changer le logo ne doit pas demander de rouvrir chaque modèle — et un modèle oublié enverrait l'ancien |
| 25/11 | Les cinq **modèles standards** vivent dans des fichiers `.html` et s'installent à la demande | du HTML dans un fichier se relit et se corrige ; noyé dans une migration, il ne se relit plus |
| 25/11 | Un envoi part **message par message**, jamais en copie cachée | le prénom de chacun, et les adresses des inscrits ne se montrent pas les unes aux autres |
| 25/11 | Les **cumuls d'un envoi sont déduits** du détail par destinataire | un total qui ne correspond pas au détail est invérifiable |
| 25/11 | La maquette de la boîte d'envois garde son URL en **`/newsletter/envois_prototype`** | demandée pour une démonstration ; la page branchée prend l'URL d'origine |
| 26/11 | Zoom par application **Server-to-Server OAuth** ; un compte = Account ID, Client ID, Client Secret (chiffré, `zoom_account_credentials`) et l'**adresse de l'hôte** | le droit de lister les utilisateurs n'est pas accordé ; ce type d'application n'a pas de « refresh token » : on redemande un jeton d'une heure |
| 26/11 | Trois droits : `manage_zoom_accounts`, `manage_webinars`, `create_zoom_meetings` | créer une réunion agit sur le compte Zoom de l'école et peut envoyer des courriels |
| 26/11 | Une réunion créée n'est **pas modifiable** depuis IAGORA (titre, date, durée, lien) | ni `meeting:update` ni `meeting:delete` ne sont accordés ; archiver une fiche ne touche pas Zoom |
| 26/11 | Publications liées par **adresse** (`webinar_publication_links`), sans clé vers `publications` | le module 08 n'est pas sur `main` (branche `feat/module-08-publications`) ; à remplacer quand il sera intégré |
| 26/11 | L'inscription peut se faire dans IAGORA (**formulaire public** `/inscription/:slug` : e-mail, prénom, nom), sur une page existante ou sur la page Zoom | revient sur l'hypothèse « inscriptions sur le site seulement » ; IAGORA doit être accessible publiquement pour que le formulaire serve |
| 26/11 | Newsletters : **seuls les inscrits ayant consenti** sont repris ; la case n'est jamais cochée d'avance | CDC S-05 ; s'inscrire sur la page Zoom ne vaut pas accord |
| 26/11 | Import du site : dates déduites enregistrées **« à confirmer »**, flyers rapatriés vers R2 sous `webinaires/{slug}/flyer-origine-{sha12}.{ext}` avec un slug normalisé | aucune date sûre dans les fichiers ; un « %C3%A9 » dans une clé rendrait l'image introuvable |
| 26/11 | Les maquettes 12a et 12b restent sous `/webinaires_prototype` | même règle que la boîte d'envois |
| 26/11 | La migration `0011` **réunit les deux lignées** parties de la `0008` (`0010` et `0010_ai_prompts`) | `main` avait deux têtes : `alembic upgrade head` échouait ; un test refuse désormais d'en avoir deux |
| 26/11 | Une adresse effacée est reconnue par une **empreinte à clé** (`erased_email_fingerprint`), jamais conservée | la reprise des inscrits depuis Zoom la recréait |
| 26/11 | Une fiche réservée pendant un appel à Zoom l'est en **`FOR NO KEY UPDATE`** | `FOR UPDATE` bloquait toute nouvelle inscription pendant l'appel |
| 26/11 | Avant de créer une réunion, IAGORA **reprend une réunion identique** (titre et heure) rattachée à aucune fiche | une réponse de Zoom perdue puis un nouvel essai créaient un doublon |
| 26/11 | Le formulaire public répond **toujours le même message**, sans promettre de courriel | Zoom peut refuser l'inscription après coup |
| 26/11 | Un webinaire **déjà validé ne passe plus** d'un lien fourni à « Zoom » | la réunion ne se crée qu'à la validation d'un brouillon |
| 26/11 | Export CSV des inscrits réservé à **`manage_webinars`**, **sans** les lignes effacées ni le lien Zoom personnel ; les valeurs commençant comme une formule sont neutralisées | le fichier sort d'IAGORA : le lien donne accès à la réunion, et un tableur exécuterait un prénom saisi dans le formulaire public |
| 26/11 | Visuel d'un webinaire **importé depuis le poste** (PNG, JPEG, WebP, 10 Mo), droit `manage_webinars` ; la fiche perd son adresse d'origine et compte comme modifiée à la main ; l'ancien fichier n'est pas supprimé du stockage | ni un nouvel import du site ni un rapatriement ne doivent écraser un visuel choisi ; une clé peut servir à plusieurs bases |
| 30/11 | Intervenants : `meeting_speakers`, référentiel `meeting_speaker_statuses` (confirmé, à valider), rattachement `webinar_meeting_speakers` | un intervenant participe à plusieurs webinaires ; un autre type d'événement aura sa propre table de rattachement |
| 30/11 | La photo est une **référence média de nature « personne »**, portée par `meeting_speakers.id_media_references` (facultative) ; elle se saisit par son lien sur « Médias de référence » | `media_references.id_media` est obligatoire : une personne sans photo ne peut pas avoir de référence |
| 30/11 | `scripts/import_intervenants.py` est **rejouable** : le fichier fait foi pour la fiche, la photo n'est jamais touchée, et chaque couple (personne, webinaire) n'est rattaché qu'une fois | un intervenant retiré à l'écran ne doit pas revenir |
| 01/12 | La migration des intervenants est la **`0014`, à la suite de la `0013` de la messagerie**, dont le fichier est repris à l'identique sur la branche | la base de développement est déjà à `0013` : sans ce fichier, `alembic upgrade head` échoue |
| 01/12 | La **description d'une personne** vit dans `meeting_speakers.description` (migration `0016`, après la `0015` des publications), saisie à l'écran ; l'import ne l'écrit pas. `media_references.description` reste le texte destiné au modèle d'image | une personne sans photo doit pouvoir être décrite |
| 01/12 | Prompts : changer le texte, la langue ou un lien **crée une version** ; titre et description se mettent à jour sur place | on doit pouvoir relire le texte qui a produit un contenu |
| 01/12 | Une version **en service par tâche et par langue** ; la génération retombe sur le français | `languages` et `publication_types` ouvrent le socle commun (migration `0017`) |
| 01/12 | Une variable de prompt non remplie devient **« [non précisé] »**, avec la consigne de ne rien inventer | un `{{...}}` brut partait au modèle |
| 01/12 | **Consignes des médias de référence** : une consigne facultative par nature de média (tâche `reference_media_usage`, gabarits seulement), ajoutée au visuel quand un média de cette nature est joint ; à défaut, la consigne sans nature ; la retouche n'en reçoit pas | « ces logos sont ceux de partenaires et doivent figurer sur le flyer » ; la nature était déjà connue, mais son effet n'était écrit nulle part |
| 02/12 | Chaque génération est une **demande** (`generation_requests`) à l'adresse `/publications/generer/:id` ; brief, textes, visuels et essais sont écrits au fil des étapes | rien ne se perd, une génération inachevée se reprend, et chaque appel au modèle est tracé avec ses prompts et son coût |
| 02/12 | Ouvrir l'écran sans rien saisir **reprend la demande vierge** de l'utilisateur ; une demande vierge n'entre pas dans l'historique | une visite ne doit pas empiler de lignes vides |
| 02/12 | Le visuel ne se génère **que sur clic** ; « Voir le prompt » le montre sans appeler le modèle | un appel d'image coûte ; l'utilisateur choisit médias, format et variantes d'abord |
| 02/12 | Un visuel que le stockage n'a pas enregistré est **refusé** (décision D6) | sans fichier en Médiathèque il n'y a pas de visuel |
| 02/12 | Générer demande **`create_publications`** (décision D5) ; l'historique de toute l'équipe demande `review_publications` | un compte qui ne rédige pas ne doit pas dépenser de crédits IA |
| 02/12 | L'heure d'un événement saisie à l'écran est gardée **telle quelle** (heure murale, sans fuseau) | le pilote de base la convertissait avec le fuseau de la machine |
| 02/12 | Les cinq droits de publication (`read_`, `create_`, `review_`, `publish_`, `validate_own_publications`) sont **créés par la migration `0019`**, et chaque route d'écriture en exige un ; le serveur renvoie `allowed_actions` et l'écran n'affiche que les boutons permis | les droits existaient dans la base de l'un seulement ; être connecté suffisait pour tout faire |
| 02/12 | **Approuver ne publie pas** : la publication devient « programmée » (ou « approuvée » sans date) ; elle n'est « publiée » qu'après un envoi réussi. Sans envoi activé, l'écran, le journal et la notification le disent | « publiée » ne doit jamais signifier « rien n'est parti » |
| 02/12 | Modifier le contenu d'une publication **approuvée, programmée ou en échec** la renvoie en validation ; changer la seule date reste permis à qui programme | un contenu changé après approbation n'a pas été relu |
| 02/12 | Les médias d'une publication sont des **fichiers de la Médiathèque** (`id_media` obligatoire) ; les déposer demande `manage_media` (à trancher : D12) | le navigateur n'envoyait que le nom des fichiers |
| 02/12 | Une date de publication **passée est refusée** partout (création, modification, soumission, approbation) | le défaut de l'écran était déjà passé |
| 02/12 | Le retrait d'une publication est **définitif** et réservé à l'auteur avant l'approbation ou à qui programme ; une publication déjà publiée ne se retire pas | on n'efface pas un post déjà paru depuis cet écran |
| 02/12 | L'envoi est **un par publication et par réseau** (`publication_workflow_deliveries`), fait par une boucle **désactivée par défaut** (`PUBLICATION_SENDING_ENABLED`) ; Facebook seul, jamais de simulation pour les autres réseaux | un envoi réel doit être choisi, pas subi ; un réseau non écrit échoue avec un message |
| 02/12 | Un envoi suit **trois temps validés un à un** : lignes « en cours » (`sending`), résultat de chaque réseau validé aussitôt, puis statut et notifications. Un envoi dont le résultat est incertain (délai dépassé, serveur arrêté) est **« à vérifier » (`unknown`)** et n'est jamais renvoyé tout seul ; l'utilisateur regarde la Page avant de relancer | un doublon sur la Page d'un client est pire qu'un retard ; relancer sans savoir peut publier deux fois |
| 02/12 | Les gestes d'écriture sur une publication **verrouillent sa ligne** avant de lire le statut, et sont refusés tant qu'un envoi est en cours | le répartiteur et un relecteur peuvent agir en même temps |
| 02/12 | Un validateur doit **avoir le droit de relire** ; « toute l'équipe » = ceux qui relisent | une demande de validation ne part pas vers quelqu'un qui ne peut pas agir |
| 02/12 | Les **neuf tables cibles de Publications** (migration `0021`) vivent à côté de `publication_workflows` jusqu'au lot P5 ; leurs modèles portent d'autres noms (`PublicationRecord`, `PublicationTarget`…) et rien ne les écrit avant P2 | on remplace l'ancienne table sans casser l'écran actuel |
| 02/12 | Les journaux `history_publications` et `history_publication_targets` sont **en ajout seul**, par `refuser_reecriture()` (déclencheur) et non par un droit retiré | un droit retiré ne tient pas face au propriétaire de la base |
| 02/12 | La date de départ d'une cible est **facultative en base**, exigée à la soumission par le service (D13, à valider) | un brouillon n'a pas toujours de date |
| 02/12 | **D1 à D12 tranchées** : OpenRouter gardé (`ai_task_types` oui, `ai_providers` non) ; prompts en quatre tables, reprise des 9 prompts (lot I) ; variable obligatoire sans valeur : on bloque ; tons et angles en tables ; générer demande `create_publications` ; visuel non enregistré : échec signalé ; brouillon, titre et commentaire gardés ; envoi réel au lot P4 ; noms `webinar_*` et `mail_*` gardés ; annuaire d'intervenants gardé ; newsletter sans webinaire permise (`id_webinars` facultatif) | réponse de l'utilisateur, le plan chapitre 9 les liste |
| 02/12 | **D12 : aucun droit supplémentaire** pour joindre un fichier à sa publication (plus de `manage_media`)  ; appliqué : `POST /media` demande `manage_media` ou `create_publications` (`require_any`), le reste de la Médiathèque garde `manage_media` | un rédacteur ne doit pas être bloqué à l'écran de création |
| 02/12 | Le lot P3 est coupé en **P3a** (création et détail sur `/publications-v2`, liste `/publications/cycle`) puis **P3b** (liste générale avec posts importés, calendrier, tableau de bord) ; le lien d'événement lié et le choix du validateur sortent de l'écran de création jusqu'à W3 | la liste actuelle mélange publications rédigées et posts importés, que les nouvelles tables ne portent pas |
| 02/12 | **P3b** : la liste générale et ses statistiques lisent le nouveau cycle (source `cycle`, `cycle_resumes.py`) en plus de l'ancien circuit et des posts importés ; un post rattaché à une cible ne compte qu'une fois ; le générateur crée une publication du cycle (migration `0022` : `generation_requests.id_publications` → `publications`, anciens liens dans `id_publication_workflows`) ; le lien webinaire ↔ publication reste au lot W3 | on bascule les écrans sans casser l'ancien circuit avant P5 |
| 02/12 | **P4** : `cycle_envoi.py` envoie les comptes visés (même boucle que l'ancien répartiteur) en trois temps validés ; l'envoi se fait avec le compte visé ; un résultat inconnu est `failed` + `uncertain`, jamais renvoyé tout seul ; le post paru va dans `social_posts` et se rattache au compte (`id_social_posts`) ; essai réel non fait | un envoi ne part jamais deux fois tout seul |
| 03/12 | **Module Notifications** (conception de Balita du 02/12, remise à niveau en 1.1 le 03/12 dans `documentation/04_Notifications/`) entré au plan, chapitre 10 : six tables (texte non stocké), 43 types dont 6 actifs, lots NT1 à NT4, décisions D15 à D20 prises (voir la ligne suivante) ; aucun code avant la revue des colonnes | le module demande un feu vert explicite avant toute table |
| 03/12 | **D15 à D20** : six tables adoptées avec « archivé » ; titre, bouton, adresse sur le type ; par compte visé pour échec et confirmation, sinon par publication ; **`review_publications` réunit valider, créer, publier et administrer** pour les audiences ; **`PUBLICATION_REFUSEE` gardé** en plus de la correction (donc un refus à créer, lot P6, règles D21 non validées) ; journal d'activité séparé | réponse de l'utilisateur ; 44 types semés dont 6 actifs |
| 03/12 | **D18 révisée** : `review_publications` réunit **valider, refuser, publier, demander une correction** (`publish_publications` à retirer, lot P7, code non commencé) ; les **huit** alertes techniques (compte à reconnecter, Zoom injoignable, modèle IA indisponible, quota IA atteint, échecs réseau répétés, version d'API en fin de vie, données manquantes, échec d'indexation) vont à **tous les utilisateurs** | proposition de l'utilisateur ; remplace « valider, créer, publier, administrer » |
| 02/12 | `publications` porte l'**auteur** (`id_users_created_by`, D14, validé) ; une cible sans date reste possible en base mais pas à la soumission | le contrôle de droit n'a pas à joindre le journal |
| 02/12 | Le cycle de vie sur les tables cibles est servi sous **`/publications-v2`** jusqu'à P5 ; une seule fonction écrit la ligne et son journal ; le journal n'a **pas de personne** pour `sent`, `published`, `partially_published`, `failed` ; la version lue (plus grand id du journal des cibles) protège l'approbation (409) | `/publications` appartient à l'ancien module ; le planificateur et le réseau ne sont pas des personnes |

## 5. Faits vérifiés

**Site datumacademy.com** — l'inscription aux webinaires s'y fait (application Laravel), avec deux
formulaires séparés, en ligne et en présentiel. Champs : prénom, nom, email, activité
professionnelle, entreprise **ou** université, questions. **Ni ville, ni source (UTM), ni case de
consentement.** Le site envoie lui-même l'email de confirmation contenant le lien Zoom.
→ Contradiction avec F-10 à F-13, qui confient cela à IAGORA. **Question ouverte.**

**API Meta (vérifié le 21/09, version v26.0)**
- Instagram : `impressions` est **obsolète** pour les contenus créés après le 2 juillet 2024 ;
  utiliser **`views`**. Indicateurs disponibles : `views`, `reach`, `likes`, `comments`, `saved`,
  `shares`, `total_interactions`, plus les indicateurs propres aux reels et aux stories.
- Facebook : `post_impressions` et ses variantes `_unique` sont **obsolètes depuis la v25**.
- Statistiques de Page : exigent **`read_insights` et `pages_read_engagement`**, et la tâche
  **ANALYZE** sur la Page.
- Instagram : certains indicateurs n'existent pas en dessous de **100 abonnés**.
- Données jusqu'à **48 h** de retard, conservées **2 ans**. Stories : statistiques **24 h** seulement.
- Fenêtres de réponse : **24 h** Messenger et Instagram, **48 h** TikTok, **aucun** envoi automatisé
  sur LinkedIn.
- Erreurs utiles : `190` jeton expiré · `4`, `17`, `613` quota · `10` audience insuffisante.

**Premier test de collecte (21/09)** — la chaîne n8n fonctionne ; la page de test n'a que 1 et 3
abonnés, donc Meta ne renvoie ni `page_views_total`, ni `page_impressions`, ni `reach`. À refaire
sur un compte ayant de l'audience, après avoir vérifié `read_insights`.

**Noms des bases** — la décision du 25/09 note `stage_iagora` et `stage_iagora_test`, mais `backend/.env` utilise **`iagora`** et **`iagora_test`** (PostgreSQL sur le port **5433**). C'est le fichier `.env` qui fait foi : vérifié le 25/11/2026.

**Zoom (26/11/2026)** — le code est testé contre un **Zoom simulé** (`backend/tests/faux_zoom.py`) : aucun
appel au vrai Zoom n'a encore été fait. À confirmer avec le compte réel : la liste des réunions
(`scheduled`, `previous_meetings`) et l'ajout d'inscrit, que Zoom réserve aux hôtes sous licence payante.

**Migrations sur une base vide (26/11/2026)** — `alembic upgrade head` échoue à la révision **0004**
(`cannot insert multiple commands into a prepared statement`) : une base neuve ne se monte pas.

**Formulaire public** — aucune limite de débit : à ajouter **avant** de l'exposer sur Internet, chaque
inscription pouvant déclencher un appel à Zoom et un courriel.

## 6. Environnement de travail

- Poste **Windows**, dépôt `D:\Datum\stage-project\agent-marketing-communication-datum`.
- **n8n** tourne dans Docker (`docker compose up -d`), accessible sur `http://localhost:5678` ;
  les webhooks publics passent par un tunnel cloudflared dont l'URL change à chaque démarrage.
- **`gh` n'est pas installé** : les pull requests sont ouvertes à la main depuis GitHub.
- Dépôt GitHub : `balitatsiory/agent-marketing-communication-datum`.

### Le backend, en local

| Élément | Valeur |
|---|---|
| PostgreSQL | service Windows `postgresql-x64-16`, port **5432**, à démarrer à la main |
| Base de travail | **`stage_iagora`**, propriétaire `iagora` |
| Base de test | **`stage_iagora_test`**, vidée par `pytest` |
| Environnement Python | `backend/.venv`, **Python 3.13** (l'image Docker vise 3.12) |
| Configuration | `backend/.env`, ignoré par git ; modèle dans `.env.example` |
| Démarrer | depuis `backend/` : `.\.venv\Scripts\activate` puis `uvicorn app.main:app --reload` |
| Premier administrateur | `python -m app.cli create-admin --email … --first-name … --last-name …` |
| Migrations | `alembic upgrade head` · nouvelle : `alembic revision --autogenerate -m "…"` |
| Dictionnaire de données | `python -m app.cli db-doc > ..\IAdocs\base-de-donnees.md` |

**Docker reste en place** (`backend/Dockerfile`, `backend/docker-compose.yml`) pour la
démonstration et la production. Deux pièges déjà rencontrés : `docker compose restart` ne relit
pas `.env` (utiliser `up -d --force-recreate`), et `up -d` masque les journaux (les suivre avec
`logs -f backend`).

## 7. Façon de travailler retenue

1. **Pas de code applicatif sans feu vert explicite.**
2. On avance **point par point**, chaque décision est validée avant la suivante.
3. Les modifications se font dans le **dossier principal** (pour être testées tout de suite), sans
   écraser les fichiers en cours de modification.
4. On ne commite pas sur `main` : une PR passe par une branche dédiée.
5. Toute décision nouvelle est ajoutée ici, avec sa date et sa raison.

## 8. Ce qui reste bloqué

Voir `IAdocs/tasks.md` §6. Les plus structurantes : le partage des rôles avec le site Datum pour les
webinaires, les droits des utilisateurs, le fournisseur LLM et la génération d'images, et le choix
des indicateurs du tableau de bord.

## 9. 3 décembre 2026 : Publications P5 à P7 et Webinaires W1 à W4

Branche `claude/p5-p7-webinaires`, migrations `0023` à `0029`. Détail :
`docs/plans/rapport-publications-p5-p7-webinaires.md`.

| Décision | Raison |
|---|---|
| L'ancien circuit (`publication_workflows`) est retiré ; la migration refuse s'il reste des lignes | Un seul modèle de publication, sans perte silencieuse |
| `review_publications` réunit relire et publier (D18) | Un seul droit pour la même équipe |
| Refus définitif, avec motif, par qui peut approuver (D21 proposée, **à confirmer**) | « Demander une correction » couvre déjà la reprise |
| Les tables de webinaires gardent le préfixe `webinar_`, les journaux `history_` | D9 : ne rien renommer |
| Les relevés Zoom sont gardés sans donnée personnelle | Un effacement d'inscrit ne doit pas laisser de copie |
| `tools_platforms` n'est pas créée avec W4 | Table non validée dans la conception |

**3 décembre, après essai à l'écran :** les règles du refus (D21) sont validées ; PR 59 et 60 fusionnées, base de développement à `0029`.

**3 décembre, Newsletters :** noms de tables gardés ; désinscription par adresse (empreinte), réabonnement explicite ; tous les types de messages à tous les inscrits non désabonnés ; publication facultative ; rappels la veille et une heure avant, à essayer en mode simulation ; comptes SMTP gardés. Confirmation d'inscription (D27, validée) : IAGORA confirme seulement quand Zoom ne le fait pas.

**3 décembre, Newsletters réalisées** (`claude/newsletters`, migrations `0030` à `0033`) : tout ce qui est automatique est désactivé par défaut (`NEWSLETTER_AUTOMATIC_SENDING`) ; un mode simulation écrit les messages en fichiers (`NEWSLETTER_SIMULATION`) ; chaque destinataire est marqué avant le départ, une interruption ne renvoie rien. Détail : `docs/plans/rapport-newsletters.md`.

**3 décembre, soir :** PR 61 fusionnée, base à `0033`, envoi automatique activé en local. Premier essai réel : envoi manuel accepté ; confirmation automatique bloquée par un webinaire sans durée (à corriger).

**3 décembre, soir — Réseaux et connecteurs** (branche `claude/reseaux-connecteurs`) : RES-1 (relevé quotidien, `SOCIAL_COLLECTION_ENABLED`, désactivé par défaut) et RES-3 (alerte à toute l'équipe, D18). Tout changement d'état d'un compte passe par `social_accounts/etats.py`. RES-2/C1 attend la validation de ses tables. PR 62 : migration `0034` (causes de panne conformes à la conception).

**3 décembre, nuit — Prévenir les inscrits** (branche `claude/prevenir-les-inscrits`) : après un report ou une annulation, la fiche propose le message prérempli (`newsletter/avis.py`) ; rien ne part sans une personne. Modèle standard « Annulation — séance ». Le report se distingue de l'annulation par `{{ancienne_date}}` dans le modèle.

**3 décembre — durée facultative (décision) :** la durée d'un webinaire n'est jamais exigée (`VARIABLES_FACULTATIVES` dans les newsletters ; la durée mise d'office par Zoom n'est pas reprise).

**3 décembre, fin de journée :** PR 63 fusionnée, essais « prévenir les inscrits » réussis. Prochaine étape proposée : migration `0004` sur base vide, puis les corrections courtes.

**4 décembre :** onglet « Envois » sur la fiche d'un webinaire (`features/webinars/webinar-sends`, filtre `GET /newsletter/sends?id_webinars=`) ; la Boîte d'envois affiche l'heure du poste. Branche `claude/onglet-envois-webinaire`.

**4 décembre — Notifications :** module choisi comme suivant. D30 à D36 présentées, en attente (plan, chapitre 10.7) ; aucun code avant la réponse.

**4 décembre, réponses :** D30 (tables validées), D31 (tout le monde), D34 (lot envoyé : envois d'une personne), D36 (non lues). D32 (annonce obligatoire aux inscrits : forme à choisir), D33 et D35 à préciser.

**4 décembre — NT1 fait** (branche `claude/notifications-nt1`, migration `0035`) : référentiels des notifications et `notifications/textes.py`. D32 : annonce obligatoire à l'écran et immédiate (WEB-13, à faire). D33 : l'auteur reçoit aussi les informations générales. D35 : une alerte par essai raté. Suite : NT2.

**4 décembre — NT2 et NT3 faits** (branche `claude/notifications-nt2`, migration `0036`) : on émet par `notifications.service.emettre` et on solde par `solder` (jamais de texte stocké ; détails ajoutés par `details`, D37). Décisions D37 à D42 appliquées ou notées pour NT4 (D41 : toujours notifier). L'ancienne table reste sous `notifications_anciennes`. Suite : NT4.

**4 décembre — NT4 fait** (branche `claude/notifications-nt4`, migration `0037`) : les modules émettent leurs avis (`*/annonces.py`) ; `notifications/veille.py` regarde ce qu'aucune action ne déclenche. Un avis émis sur un chemin d'erreur doit être validé avant que la requête échoue. D43 à D46 : réponses pour WEB-13.

**4 décembre — WEB-13 fait** (branche `claude/web-13-annonce`) : `newsletter/annonce_changement.py` ; on exige l'annonce **avant** de modifier la fiche, et l'envoi valide la transaction. Choix à confirmer : sans le droit `send_newsletters`, le report ou l'annulation est refusé.

**5 décembre — Messagerie unifiée :** étude (plan, chapitre 11) avec webhook Meta et mise en ligne sur un VPS OVH ; rien n'est codé, D47 à D53 à prendre. Le dépôt est public : les comptes de `seed_dev.py` ne doivent jamais exister sur un serveur.

**5 décembre — D0 et M1** (branche `claude/messagerie`) : `deploy/`, `docs/deploiement.md`, `app/outils/` (préparer le serveur, abonner la Page), module `webhooks` (migration `0039`). L'image de l'API exclut `scripts/` : les commandes du serveur vivent dans `app/outils`. D53 (migration `0004`) sans réponse.

**5 décembre — M2 à M6** (branche `claude/messagerie-m2`, migration `0040`) : module `messages` (lecture des événements, fils, réponses, veille des fenêtres), brouillon IA dans `ai_models`, écran branché, `python -m app.outils.simuler_message`. Réponses simulées par défaut. Aucun envoi réel ni vrai événement Meta essayé. D54 à D59 à confirmer.

**6 décembre — M7** (branche `claude/messagerie-ecran`) : écran refait d'après la maquette (`inbox-view`, `messages-stats`, `webhook-accordion`), routes `/messages/analytics`, `/history` et `/webhook`, `MESSAGING_SIMULATION=false` par défaut sur le serveur (compose). Aucun envoi réel essayé. D60 à D62.

