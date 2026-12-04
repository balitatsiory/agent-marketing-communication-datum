# Déploiement sur le VPS OVH

Mise en service de la plateforme IAGORA sur `marketing.datumacademy.com`,
hébergée par le VPS OVH `51.75.27.131`.

Le document est écrit pour être suivi dans l'ordre, une seule fois. Les mises à
jour ultérieures tiennent en deux commandes (§8).

---

## 1. Ce qui est déployé, et comment

Trois conteneurs, décrits par [`docker-compose.prod.yml`](../docker-compose.prod.yml) :

| Service | Image | Rôle | Port |
|---|---|---|---|
| `db` | `pgvector/pgvector:pg16` | PostgreSQL 16 et l'extension vectorielle | aucun — réseau interne |
| `api` | construite depuis `backend/` | FastAPI, Uvicorn | aucun — réseau interne |
| `web` | construite depuis `frontend/` | Angular compilé, servi par nginx | `127.0.0.1:8081` |

Le chemin d'une requête :

```
navigateur
   │  https://marketing.datumacademy.com
   ▼
nginx DE L'HÔTE          ← termine TLS, certificat Let's Encrypt   [root]
   │  http://127.0.0.1:8081
   ▼
nginx du conteneur web   ← sert l'application, répartit            [projet]
   ├── /api/     → api:8000      FastAPI
   ├── /medias/  → volume        fichiers déposés
   └── /…        → index.html    routes du routeur Angular
```

Deux nginx, et ce n'est pas une redondance : le premier appartient au VPS, qui
est **partagé** avec d'autres projets, et seul l'administrateur y touche. Le
second appartient au projet, vit dans son image, et se déploie avec lui.

Le frontend n'a aucune configuration à injecter au déploiement :
`environment.production.ts` fixe `apiBaseUrl` à `/api/v1`, donc la même
origine que l'application. Rien à recompiler si le domaine change.

---

## 2. Le problème d'accès, d'abord

Les dossiers annoncés par l'encadrante sont `/srv/datum-admin/platforms/marketing`,
mais ils sont inaccessibles :

```
balita@vps-33aa1eac:/srv/datum-admin$ ls -l
ls: cannot open directory '.': Permission denied
```

Le `+` à la fin de `drwxr-xr-x+`, dans le listing de `/srv`, signale une
**liste de contrôle d'accès** posée sur le dossier. `getfacl` la montre, et
elle explique exactement ce qui se passe :

```
# file: srv/datum-admin
# owner: ubuntu
group:datum-stagiaires:--x
mask::r-x
```

`--x` pour le groupe `datum-stagiaires`, c'est **le droit de traverser sans le
droit de lister**. Ce n'est pas une exclusion : c'est délibéré, et c'est une
façon courante de donner accès à un sous-dossier précis sans ouvrir le reste.
D'où le comportement déroutant :

| Commande | Résultat | Pourquoi |
|---|---|---|
| `cd /srv/datum-admin` | fonctionne | `x` autorise la traversée |
| `ls /srv/datum-admin` | `Permission denied` | `r` manque, le contenu reste caché |
| `cd /srv/datum-admin/platforms/marketing` | **à tester** | dépend des ACL de chaque niveau |

Autrement dit, **le dossier annoncé par l'encadrante est peut-être accessible
en écriture**, même si on ne peut pas le trouver en naviguant. Il faut viser le
chemin complet, à l'aveugle, au lieu de le chercher :

```bash
ls -ld /srv/datum-admin/platforms/marketing && test -w /srv/datum-admin/platforms/marketing && echo "ecriture: OK"
```

**Le test a réussi le 4 décembre** : le dossier est accessible en écriture, et
c'est donc là qu'il faut déployer.

```
drwxrws---+ 2 root datum-stagiaires  /srv/datum-admin/platforms/marketing
group:datum-stagiaires:rwx
flags: -s-
```

Tout y est voulu, et bien fait : `rwx` pour le groupe `datum-stagiaires`, dont
le compte est membre, et le **bit setgid** (`s` dans `drwxrws---`, `flags: -s-`)
qui force chaque fichier créé à appartenir au groupe. Autrement dit, ce que le
compte dépose ici reste lisible par l'encadrante et par l'autre stagiaire, sans
`chgrp` à refaire. `other::---` ferme la porte à tout le reste du serveur.

Seul le dossier parent, `/srv/datum-admin`, n'est pas listable — ce qui ne gêne
en rien, le chemin complet fonctionne.

> Déployer dans `/srv/datum-stagiaires/balita/projet` resterait possible et ne
> changerait rien au fonctionnement : ce qui compte est le port publié sur
> `127.0.0.1` et la ligne du frontal qui le relaie, pas l'emplacement du code.
> Mais l'arborescence `platforms/` de l'encadrante est manifestement prévue
> pour héberger les plateformes du serveur : autant s'y ranger.

---

## 3. Vérifier le terrain

À lancer sur le VPS, en SSH, avant toute installation. Aucune de ces commandes
ne modifie quoi que ce soit.

```bash
ssh balita@51.75.27.131
```

```bash
# Système et ressources. La construction du frontend demande ~1 Go de mémoire.
cat /etc/os-release | head -2 && free -h && df -h /srv
```

```bash
# Docker est-il installé, et ce compte peut-il s'en servir ?
docker info > /dev/null 2>&1 && echo "docker utilisable" || echo "docker INDISPONIBLE pour ce compte"
```

```bash
# Le port 8081 est-il libre ? (le VPS est partagé)
ss -ltn | grep -E ':(8081|8082|8083)\b' || echo "8081, 8082 et 8083 sont libres"
```

```bash
# Qui sert déjà le domaine, et avec quoi ?
systemctl is-active nginx; sudo nginx -T 2>/dev/null | grep -n "marketing.datumacademy.com" || echo "pas de droit sudo, ou nginx autrement configure"
```

Trois réponses décident de la suite :

| Constat | Suite |
|---|---|
| `docker utilisable` | continuer en §4 |
| `docker INDISPONIBLE` | il manque l'appartenance au groupe `docker`, ou Docker n'est pas installé → §11, c'est à demander |
| 8081 occupé | choisir 8082 ou 8083 et le reporter dans `WEB_PORT` du `.env`, ainsi que dans le fichier du serveur frontal |

### Relevé du 4 décembre 2026

| Point | État |
|---|---|
| Système | Ubuntu 24.04.5 LTS, noyau 6.8.0-136 — **redémarrage en attente** |
| Mémoire | 7,7 Go dont 6,8 Go libres, **aucun swap** |
| Disque | 72 Go, 10 % utilisés |
| Compte | `balita` (uid 1003), groupes `balita`, `users`, `datum-stagiaires` |
| `sudo` | **non** |
| Docker | binaire présent, `docker compose` v5.7.1 — mais **`permission denied` sur le socket** : le compte n'est pas dans le groupe `docker` |
| Ports 80 et 443 | **Caddy** (`caddy active`, `/etc/caddy/Caddyfile`, en-tête `Server: Caddy`) |
| nginx, Apache, Traefik | `inactive` — aucun n'est installé |
| Dossier de l'encadrante | `/srv/datum-admin/platforms/marketing` : **accessible en écriture**, groupe `datum-stagiaires`, setgid |
| Node / npm | absents du système — sans importance, l'image du frontend apporte son Node |
| git, python3, curl, openssl | présents |

**Un seul blocage reste : Docker.** Le socket appartient à `root:docker` en
`srw-rw----`, et le groupe est vide :

```
srw-rw---- 1 root docker /var/run/docker.sock
docker:x:988:
```

Personne n'y est encore. Rien ne peut démarrer avant un `usermod -aG docker`,
demandé en §11. Le reste du terrain est dégagé : le dossier de déploiement est
accessible, et le frontal est identifié (§7).

---

## 4. Récupérer le code

Le dépôt est **public** : le clone ne demande aucune authentification, et les
mises à jour tiennent en un `git pull`.

```bash
cd /srv/datum-stagiaires/balita/projet
git clone https://github.com/balitatsiory/agent-marketing-communication-datum.git
cd agent-marketing-communication-datum
```

> Le jour où le dépôt passerait en privé, la voie la plus propre pour un
> serveur est une **clé de déploiement** : `ssh-keygen -t ed25519 -C
> "vps-ovh-iagora"` sur le VPS, la clé publique dans GitHub › le dépôt ›
> Settings › Deploy keys, en lecture seule, et le dépôt basculé sur
> `git@github.com:…`. Un jeton personnel ferait l'affaire aussi, mais il
> s'écrit en clair dans un fichier du serveur et donne accès à tous les
> dépôts du compte.

---

## 5. Remplir la configuration

```bash
cp deploiement/.env.production.example .env
nano .env
chmod 600 .env
```

Les trois secrets à produire. Une seule commande les affiche tous, et elle
n'utilise que `openssl` et le `python3` du système — rien à installer, et
surtout **pas besoin que Docker fonctionne** : cette étape peut donc se faire
avant que l'accès Docker soit accordé.

```bash
echo "POSTGRES_PASSWORD=$(openssl rand -hex 24)"; echo "JWT_SECRET_KEY=$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')"; echo "TOKEN_ENCRYPTION_KEY=$(openssl rand -base64 32 | tr '+/' '-_')"
```

Trois choix à expliquer, parce qu'ils ne sont pas interchangeables :

- `rand -hex` pour le mot de passe de la base, et pas `-base64` : le mot de
  passe est recopié dans `DATABASE_URL`, où `@`, `/` et `:` ont un sens. Le
  codage hexadécimal n'en produit aucun, donc aucune échappée à prévoir ;
- `token_urlsafe` pour la signature des jetons : c'est la commande que donne
  déjà `backend/.env.example`, et la vérification au démarrage refuse la
  valeur d'exemple ;
- pour la clé Fernet, `openssl rand -base64 32 | tr '+/' '-_'` donne
  exactement ce qu'attend `Fernet` — 32 octets aléatoires en base64 *url-safe*.
  C'est la même chose que `Fernet.generate_key()`, sans avoir besoin de la
  bibliothèque `cryptography`, absente du système. L'API vérifie la clé au
  démarrage : si elle était mal formée, elle le dirait tout de suite.

Puis reporter le mot de passe de la base dans `DATABASE_URL` :

```
DATABASE_URL=postgresql+asyncpg://iagora:LE_MOT_DE_PASSE@db:5432/iagora
```

Trois pièges, tous vérifiés par le script de déploiement avant de construire
quoi que ce soit :

- l'hôte de la base est **`db`**, le nom du service dans la pile — pas
  `127.0.0.1`, qui dans le conteneur de l'API désigne l'API elle-même, et pas
  le port `5433`, qui n'existe que sur le poste de développement ;
- le pilote est **nommé** : `postgresql+asyncpg://`. Sans lui, SQLAlchemy 2.1
  choisit psycopg 3, absent de l'image, et l'API ne démarre pas ;
- le mot de passe ne doit contenir ni `@`, ni `/`, ni `:` — une URL ne les
  supporte pas en clair. Le `tr -d '/+='` ci-dessus les écarte à la source.

**`TOKEN_ENCRYPTION_KEY` se sauvegarde ailleurs que sur le VPS**, dès
maintenant. Elle chiffre en base les identifiants Meta, Zoom et SMTP, et signe
les empreintes des adresses désinscrites. Perdue, tous les comptes raccordés
sont à ressaisir. Remplacée, les désinscriptions redeviennent silencieusement
joignables.

Les trois automatismes — envoi des publications, newsletters, relevé des
statistiques — restent à `false` au premier démarrage. Une base neuve ne doit
rien envoyer à personne avant qu'on ait vérifié l'installation.

---

## 6. Déployer

```bash
./deploiement/deployer.sh
```

Le script vérifie la configuration, construit les deux images, démarre la
pile, applique les 37 migrations Alembic et interroge `/health`. Compter cinq à
dix minutes la première fois, l'essentiel étant `npm ci` et la compilation
Angular.

Puis le premier compte administrateur — l'API ne permet pas de le créer
elle-même, puisque créer un utilisateur exige le droit `manage_users` que
personne ne détient encore sur une base neuve :

```bash
docker compose -f docker-compose.prod.yml exec api python -m scripts.creer_administrateur --email prenom.nom@datumacademy.com --prenom Prenom --nom Nom
```

Le mot de passe est demandé dans l'invite et n'est pas affiché : il n'entre
donc ni dans l'historique du shell, ni dans la liste des processus. Dix
caractères au moins. Le compte reçoit tous les droits de la table, et pourra
créer les autres comptes depuis l'interface.

À ce stade, la pile tourne, mais le domaine ne la sert pas encore. Contrôle
local, depuis le VPS :

```bash
curl -i http://127.0.0.1:8081/health
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8081/
```

Les réponses attendues sont `{"status":"ok",…}` et `200`. Si c'est le cas, tout
ce qui relève du projet est fait.

---

## 7. Brancher le domaine

**Le frontal du VPS est Caddy**, et non nginx : relevé le 4 décembre par
`caddy active`, `/etc/caddy/Caddyfile` présent, et l'en-tête `Server: Caddy`
sur les trois requêtes d'essai. C'est donc
[`deploiement/Caddyfile-marketing`](../deploiement/Caddyfile-marketing) qui
s'applique, et le fichier nginx ne sert pas sur ce serveur.

Le bloc à ajouter tient en trois lignes :

```
marketing.datumacademy.com {
	reverse_proxy 127.0.0.1:8081
}
```

```bash
sudo nano /etc/caddy/Caddyfile      # remplacer le bloc « en préparation »
sudo caddy validate --config /etc/caddy/Caddyfile
sudo systemctl reload caddy
```

Caddy obtient et renouvelle le certificat lui-même : pas de certbot à lancer.
Et surtout, il n'a besoin **d'aucun** des deux réglages qu'un nginx aurait
exigés — ses valeurs par défaut sont justement l'absence de limite :

| Réglage | nginx par défaut | Caddy par défaut |
|---|---|---|
| Taille du corps de requête | **1 Mo** — le dépôt d'un visuel échoue en `413` | aucune limite |
| Délai de lecture de l'amont | **60 s** — une génération IA est coupée | aucun délai |

Les deux restent documentés en commentaire dans le fichier, au cas où il
faudrait poser des garde-fous explicites.

> **Si le `/etc/caddy/Caddyfile` contient un `import`** d'un dossier accessible
> en écriture au compte de déploiement, le bloc peut y être déposé sans droits
> root — et cette étape cesse d'attendre l'administrateur. À vérifier avec
> `cat /etc/caddy/Caddyfile`.

### Le fichier nginx, si le frontal changeait

[`deploiement/nginx-hote-marketing.conf`](../deploiement/nginx-hote-marketing.conf)
reste dans le dépôt. Il ne s'applique pas à ce serveur, mais il porte les deux
réglages ci-dessus, qui redeviendraient indispensables.

```bash
sudo cp deploiement/nginx-hote-marketing.conf /etc/nginx/sites-available/marketing.datumacademy.com
sudo ln -sf /etc/nginx/sites-available/marketing.datumacademy.com /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
```

Deux points à ne pas manquer :

- **le fichier qui affiche « Plateforme commerciale en préparation » doit être
  retiré**, pas doublé. Deux blocs `server` pour un même `server_name`, et
  nginx garde le premier chargé en ignorant l'autre — sans autre signe qu'un
  `conflicting server name` au rechargement ;
- `client_max_body_size 60m` est indispensable. Sans cette ligne, nginx refuse
  tout fichier de plus d'un mégaoctet par un `413` : le dépôt d'image échoue
  dans l'interface, et le journal de l'API reste muet, puisque la requête ne
  l'atteint jamais.

Si aucun certificat n'existe encore pour ce sous-domaine :

```bash
sudo certbot --nginx -d marketing.datumacademy.com
```

Vérification finale, depuis n'importe quelle machine :

```bash
curl -I https://marketing.datumacademy.com
curl -s https://marketing.datumacademy.com/health
```

---

## 8. Mettre à jour

```bash
cd /srv/datum-stagiaires/balita/projet/agent-marketing-communication-datum
git pull
./deploiement/deployer.sh
```

Le script est idempotent : il reconstruit ce qui a changé, applique les
migrations manquantes et laisse le reste en place. La base et les médias ne
sont jamais touchés. L'interruption de service dure le temps du redémarrage
des conteneurs, quelques secondes.

Revenir en arrière après un déploiement raté :

```bash
git log --oneline -5
git checkout <le-commit-d-avant>
./deploiement/deployer.sh
```

Avec une réserve, qui vaut d'être connue avant d'en avoir besoin : **les
migrations Alembic, elles, ne reviennent pas en arrière toutes seules**. Si le
déploiement fautif en a appliqué une, il faut la redescendre explicitement
(`alembic downgrade -1`) — et toutes ne sont pas réversibles sans perte. D'où
la sauvegarde ci-dessous.

---

## 9. Sauvegardes

Trois choses à conserver, et elles ne se sauvegardent pas de la même façon.

**La base**, avant chaque mise à jour qui porte une migration :

```bash
docker compose -f docker-compose.prod.yml exec -T db pg_dump -U iagora -d iagora --format=custom > ~/sauvegardes/iagora-$(date +%F-%H%M).dump
```

Restauration :

```bash
cat ~/sauvegardes/iagora-2026-12-04-1430.dump | docker compose -f docker-compose.prod.yml exec -T db pg_restore -U iagora -d iagora --clean --if-exists
```

**Les médias**, si `STORAGE_BACKEND=local` — ils vivent dans un volume Docker,
que ni `git` ni `pg_dump` ne voient :

```bash
docker run --rm -v iagora-prod_medias:/source:ro -v ~/sauvegardes:/cible alpine tar czf /cible/medias-$(date +%F).tar.gz -C /source .
```

**Le fichier `.env`**, et surtout `TOKEN_ENCRYPTION_KEY` : hors du VPS, dans un
gestionnaire de mots de passe. C'est la seule des trois qui soit
irremplaçable — une base restaurée avec une autre clé rend illisibles tous les
identifiants de plateformes enregistrés.

Automatiser la sauvegarde de la base, une fois que tout tourne :

```bash
crontab -e
```

```
# Tous les jours à 3 h, et on garde les quatorze derniers jours.
0 3 * * * cd /srv/datum-stagiaires/balita/projet/agent-marketing-communication-datum && docker compose -f docker-compose.prod.yml exec -T db pg_dump -U iagora -d iagora --format=custom > ~/sauvegardes/iagora-$(date +\%F).dump 2>> ~/sauvegardes/erreurs.log
0 4 * * * find ~/sauvegardes -name 'iagora-*.dump' -mtime +14 -delete
```

---

## 10. Quand ça ne marche pas

**La construction du frontend est tuée, code de sortie 137.** Le noyau a
manqué de mémoire : `npm ci` et la compilation Angular demandent environ 1 Go.
Peu probable sur ce VPS, qui a 7,7 Go dont 6,8 Go libres — mais il n'a **aucun
swap**, donc aucune marge si un autre projet consomme tout au même moment.
Vérifier avec `free -h`, et ajouter un fichier d'échange — cela demande root :

```bash
sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
```

**`502 Bad Gateway`.** La pile est arrêtée, ou le port du nginx de l'hôte ne
correspond pas à `WEB_PORT`.

```bash
docker compose -f docker-compose.prod.yml ps
curl -i http://127.0.0.1:8081/health
sudo tail -20 /var/log/nginx/marketing.error.log
```

**`413` au dépôt d'une image.** `client_max_body_size` manque dans le nginx de
l'hôte (§7). Les deux nginx doivent l'avoir : celui du conteneur l'a déjà.

**L'API redémarre en boucle.** Presque toujours la configuration : pydantic
refuse de démarrer sur un réglage manquant ou incohérent, et le dit.

```bash
docker compose -f docker-compose.prod.yml logs --tail 40 api
```

**`/health` répond `503` avec `"database":"unreachable"`.** L'API tourne, la
base ne répond pas. Le plus souvent `DATABASE_URL` vise `127.0.0.1` au lieu de
`db`, ou son mot de passe ne correspond pas à celui qui a créé le volume.

```bash
docker compose -f docker-compose.prod.yml logs --tail 20 db
```

**La page s'affiche mais aucune donnée n'arrive.** Ouvrir la console du
navigateur : si les appels partent vers `http://127.0.0.1:8000/api/v1/…`,
l'image a été construite en configuration de développement. `npm run build`
utilise la configuration `production` par défaut (`angular.json`) ; vérifier
qu'aucun `--configuration development` ne traîne.

**`bad interpreter: /bin/bash^M`.** Le script a été récupéré avec des fins de
ligne Windows. Le `.gitattributes` du dépôt l'empêche désormais ; pour un
fichier déjà sur le serveur : `sed -i 's/\r$//' deploiement/deployer.sh`.

**Un rechargement sur une route interne répond 404.** Le `try_files … /index.html`
du nginx du conteneur ne s'applique pas. À vérifier avec
`docker compose -f docker-compose.prod.yml exec web nginx -T`.

---

## 11. Ce qu'il faut demander à l'encadrante

**Une seule demande, après le relevé du 4 décembre** : l'accès à Docker. Le
dossier de déploiement s'est révélé accessible (§2) et le frontal est
identifié (§7), donc les deux autres points tombent.

> Bonjour Arame,
>
> Pardon, j'ai été trop technique. En une phrase : il me manque une commande
> de ta part sur le VPS.
>
> ```
> sudo usermod -aG docker balita
> ```
>
> Mon compte n'a pas le droit de lancer des conteneurs Docker, et toute
> l'application tourne en conteneurs. Sans cette commande, je ne peux rien
> démarrer.
>
> Pour le reste, j'ai trouvé : le serveur utilise Caddy, et
> `/srv/datum-admin/platforms/marketing` est bien accessible — je déploie donc
> là, comme tu l'avais prévu.
>
> Quand l'application tournera, il restera trois lignes à ajouter dans
> `/etc/caddy/Caddyfile` pour que `marketing.datumacademy.com` l'affiche. Je te
> les enverrai, c'est l'affaire de deux minutes.
>
> Merci !

### La version longue, si elle en demande le détail

Ce qui suit était la demande initiale, en trois points. Elle s'est révélée
trop détaillée pour être lue : le premier point suffit.

> Bonjour Arame,
>
> J'ai préparé le déploiement de la plateforme marketing (PostgreSQL, l'API
> Python et le frontend, en conteneurs Docker). Tout est prêt de mon côté,
> mais il me manque trois choses sur le VPS, qui demandent les droits root.
>
> **1. L'accès à Docker — c'est le point bloquant.** Le binaire est bien là,
> mais mon compte n'a pas accès au socket :
>
> ```
> permission denied while trying to connect to the docker API
> at unix:///var/run/docker.sock
> ```
>
> Il me faut l'appartenance au groupe `docker` :
>
> ```
> sudo usermod -aG docker balita
> ```
>
> Rien ne peut démarrer avant cela.
>
> **2. Comment raccorder `marketing.datumacademy.com` à ma pile ?** Les ports
> 80 et 443 sont bien pris, mais le service `nginx` est à l'arrêt et il n'y a
> pas de `/etc/nginx/sites-enabled/` : je n'arrive donc pas à savoir ce qui
> sert le domaine aujourd'hui (la page « Plateforme commerciale en
> préparation »). Est-ce Caddy, Apache, ou un conteneur de répartition du
> genre Traefik ?
>
> Ma pile publiera son port sur `127.0.0.1:8081` uniquement — rien
> directement exposé sur Internet, le TLS et le certificat restent de ton
> côté. Il faut juste que le frontal relaie ce port. Deux réglages comptent,
> quel que soit l'outil :
>
> * taille maximale du corps de requête à **60 Mo** — sinon le dépôt des
>   visuels de publication échoue dès un mégaoctet ;
> * délai de lecture à **300 s** — la génération de contenu interroge un
>   modèle d'IA, qui peut dépasser la minute.
>
> Si c'est un nginx, j'ai déjà écrit le fichier de site, dans le dépôt :
> `deploiement/nginx-hote-marketing.conf`. Si c'est autre chose, dis-moi quoi
> et je m'adapte.
>
> **3. Le dossier de déploiement.** `/srv/datum-admin/platforms/marketing` est
> traversable depuis mon compte mais pas listable (l'ACL donne `--x` au groupe
> `datum-stagiaires`), donc je ne peux pas vérifier ce qu'il contient. Deux
> possibilités :
>
> * tu me donnes l'écriture sur `/srv/datum-admin/platforms/marketing`, et je
>   déploie là où c'était prévu ;
> * ou je déploie dans `/srv/datum-stagiaires/balita/projet`, où j'ai déjà les
>   droits. Cela ne change rien au fonctionnement : ce qui compte est le port
>   relayé, pas l'emplacement du code.
>
> Dis-moi ce que tu préfères.
>
> **Un dernier point, pour information** : le VPS signale
> `*** System restart required ***`, avec un noyau mis à jour en attente.
> Mieux vaudrait redémarrer avant la mise en service qu'au milieu d'une
> démonstration — mais c'est ta décision, le serveur est partagé.
>
> Merci !

Si Docker ne peut pas être ouvert à ce compte, le déploiement reste possible —
PostgreSQL et Node installés sur le système, l'API en service `systemd` — mais
c'est une autre procédure, plus longue à mettre en place et à maintenir, et
elle demande elle aussi des droits root. Il faudra alors en convenir avec elle.
