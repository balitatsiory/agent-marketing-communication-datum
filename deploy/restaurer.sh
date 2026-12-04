#!/usr/bin/env bash
# Remplace la base du serveur par une sauvegarde (format « pg_dump -Fc »).
#   ./restaurer.sh ~/iagora.dump
set -euo pipefail
fichier="$(realpath "${1:?Usage : ./restaurer.sh chemin/vers/sauvegarde.dump}")"
cd "$(dirname "$0")"
[ -f "$fichier" ] || { echo "Introuvable : $fichier" >&2; exit 1; }
lire() { grep -E "^$1=" .env | head -1 | cut -d= -f2-; }
utilisateur="$(lire POSTGRES_USER)"
base="$(lire POSTGRES_DB)"

read -r -p "La base « $base » du serveur sera REMPLACÉE. Taper « remplacer » : " reponse
[ "$reponse" = "remplacer" ] || { echo "Rien n'a été changé."; exit 1; }

docker compose stop web api
docker compose up -d --wait db
docker compose exec -T db dropdb -U "$utilisateur" --if-exists --force "$base"
docker compose exec -T db createdb -U "$utilisateur" "$base"
docker compose exec -T db pg_restore -U "$utilisateur" -d "$base" --no-owner --exit-on-error < "$fichier"
echo "Base restaurée. Démarrer : docker compose up -d --build"
