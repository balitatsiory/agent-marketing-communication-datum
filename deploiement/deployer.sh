#!/usr/bin/env bash
#
# Déploiement de la pile IAGORA sur le VPS.
#
#   ./deploiement/deployer.sh
#
# Le script est IDEMPOTENT : le relancer après un « git pull » reconstruit ce
# qui a changé, applique les migrations manquantes et laisse le reste en
# place. Les données de la base et les médias ne sont jamais touchés.
#
# Il s'arrête à la première erreur plutôt que d'enchaîner : une pile à moitié
# déployée est plus difficile à diagnostiquer qu'une pile arrêtée net avec un
# message.

set -euo pipefail

# --- où qu'on l'appelle depuis, le script travaille à la racine du dépôt ---
racine="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$racine"

compose=(docker compose -f docker-compose.prod.yml)

titre() { printf '\n\033[1;36m==> %s\033[0m\n' "$1"; }
bon()   { printf '\033[0;32m  ok \033[0m%s\n' "$1"; }
halte() { printf '\n\033[0;31mArrêt : %s\033[0m\n' "$1" >&2; exit 1; }

# ---------------------------------------------------------------------------
# 1. Vérifications préalables
# ---------------------------------------------------------------------------
# Toutes avant la première action : mieux vaut refuser de commencer que
# s'arrêter après avoir construit deux images pendant cinq minutes.
titre "Vérifications"

command -v docker >/dev/null 2>&1 \
  || halte "docker n'est pas installé, ou n'est pas dans le PATH."

docker info >/dev/null 2>&1 \
  || halte "le démon Docker ne répond pas. Soit il est arrêté, soit ce compte
  n'est pas dans le groupe « docker » — dans ce cas, la commande à faire
  passer à l'administrateur du VPS est :

      sudo usermod -aG docker $USER

  puis il faut se déconnecter et se reconnecter pour que le groupe prenne."
bon "docker répond"

docker compose version >/dev/null 2>&1 \
  || halte "le greffon « docker compose » manque (la v1 « docker-compose » ne
  lit pas ce fichier : il utilise la syntaxe Compose v2)."
bon "docker compose présent"

[[ -f .env ]] || halte "il n'y a pas de fichier .env à la racine du dépôt.
  Le créer à partir du modèle, puis le remplir :

      cp deploiement/.env.production.example .env
      nano .env
      chmod 600 .env"
bon ".env présent"

# Les trois valeurs sans lesquelles l'API ne démarre pas. On les vérifie ici
# pour le dire tout de suite, avec le nom qui manque, plutôt que de laisser
# pydantic-settings arrêter le conteneur vingt lignes de journal plus loin.
for cle in JWT_SECRET_KEY TOKEN_ENCRYPTION_KEY POSTGRES_PASSWORD DATABASE_URL; do
  if ! grep -Eq "^${cle}=.+" .env; then
    halte "$cle est vide ou absent dans .env. Le modèle
  deploiement/.env.production.example donne la commande qui engendre chaque clé."
  fi
done
bon "clés renseignées"

# Piège classique : recopier l'URL du poste de développement. L'hôte de la
# base, dans la pile, est « db » — pas 127.0.0.1, qui désignerait le conteneur
# de l'API lui-même, où rien n'écoute sur 5432.
if grep -Eq '^DATABASE_URL=.*(127\.0\.0\.1|localhost)' .env; then
  halte "DATABASE_URL vise 127.0.0.1 : c'est l'adresse du développement. Dans
  la pile, la base s'appelle « db » :

      DATABASE_URL=postgresql+asyncpg://iagora:MOT_DE_PASSE@db:5432/iagora"
fi

if ! grep -Eq '^DATABASE_URL=postgresql\+asyncpg://' .env; then
  halte "DATABASE_URL doit nommer son pilote : « postgresql+asyncpg:// ».
  Sans lui, SQLAlchemy 2.1 choisit psycopg 3, que le projet n'installe pas."
fi

if grep -Eq '^DATABASE_URL=.*MOT_DE_PASSE_ICI' .env; then
  halte "DATABASE_URL a gardé le « MOT_DE_PASSE_ICI » du modèle : y recopier
  la valeur de POSTGRES_PASSWORD."
fi
bon "DATABASE_URL cohérente"

if ! grep -Eq '^ENVIRONMENT=production' .env; then
  printf '\033[0;33m  ! ENVIRONMENT ne vaut pas « production » : /docs restera ouvert au public.\033[0m\n'
fi

# Un .env lisible par tous les comptes du VPS porterait pourtant la clé de
# chiffrement de tous les identifiants de plateformes.
if [[ "$(stat -c '%a' .env)" != "600" ]]; then
  printf '\033[0;33m  ! .env est lisible par d'\''autres comptes. À resserrer : chmod 600 .env\033[0m\n'
fi

# ---------------------------------------------------------------------------
# 2. Construction
# ---------------------------------------------------------------------------
titre "Construction des images"
# La construction du frontend demande ~1 Go de mémoire : sur un VPS à 2 Go
# sans fichier d'échange, c'est elle qui se fait tuer par le noyau (code 137).
# Le guide explique comment ajouter un swap si cela arrive.
"${compose[@]}" build
bon "images construites"

# ---------------------------------------------------------------------------
# 3. Démarrage
# ---------------------------------------------------------------------------
titre "Démarrage de la pile"
"${compose[@]}" up -d
bon "conteneurs lancés"

# ---------------------------------------------------------------------------
# 4. Migrations
# ---------------------------------------------------------------------------
# « run » et non « exec » : un conteneur jetable, qui ne dépend pas de l'état
# de l'API. Son depends_on attend quand même que la base réponde.
#
# Les migrations créent aussi les droits (table permissions) : elles doivent
# passer AVANT la création du premier compte administrateur.
titre "Migrations de la base"
"${compose[@]}" run --rm api alembic upgrade head
bon "base à jour"

# ---------------------------------------------------------------------------
# 5. Contrôle
# ---------------------------------------------------------------------------
titre "État de la pile"
"${compose[@]}" ps

adresse="$("${compose[@]}" port web 80 2>/dev/null || true)"
if ! command -v curl >/dev/null 2>&1; then
  # Sans curl, pas de contrôle automatique : le dire, plutôt que d'enchaîner
  # dix échecs et d'accuser l'application.
  printf '\033[0;33m  ! curl absent : contrôle de /health à faire à la main.\033[0m\n'
  adresse=""
fi
if [[ -n "$adresse" ]]; then
  titre "Point de contrôle"
  # L'API met quelques secondes à ouvrir son écoute : on laisse passer
  # plusieurs tentatives avant de déclarer une panne.
  for essai in 1 2 3 4 5 6 7 8 9 10; do
    if reponse="$(curl -fsS --max-time 5 "http://${adresse}/health" 2>/dev/null)"; then
      bon "http://${adresse}/health → ${reponse}"
      break
    fi
    if [[ "$essai" == 10 ]]; then
      halte "/health ne répond pas après 10 tentatives. Lire le journal :

      docker compose -f docker-compose.prod.yml logs --tail 50 api"
    fi
    sleep 3
  done
fi

cat <<'FIN'

Déploiement terminé.

Et ensuite :

  * Premier compte administrateur, s'il n'existe pas encore (le script
    demande le mot de passe sans l'afficher) :

      docker compose -f docker-compose.prod.yml exec api \
        python -m scripts.creer_administrateur --email prenom.nom@datumacademy.com \
        --prenom Prenom --nom Nom

  * Le nginx de l'hôte doit relayer marketing.datumacademy.com vers le port
    ci-dessus : voir deploiement/nginx-hote-marketing.conf. Cette partie
    demande les droits root, donc l'administrateur du VPS.

  * Journaux :

      docker compose -f docker-compose.prod.yml logs -f api

FIN
