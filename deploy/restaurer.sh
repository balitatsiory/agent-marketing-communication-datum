#!/usr/bin/env bash
# Remplace la base du serveur par une sauvegarde (format « pg_dump -Fc »).
#   ./restaurer.sh ~/iagora.dump
# La sauvegarde est d'abord chargée à côté : la base en place n'est retirée qu'ensuite.
set -euo pipefail
fichier="$(realpath "${1:?Usage : ./restaurer.sh chemin/vers/sauvegarde.dump}")"
cd "$(dirname "$0")"
[ -f "$fichier" ] || { echo "Introuvable : $fichier" >&2; exit 1; }

docker compose up -d --wait db
# « < /dev/null » : sans lui, ces commandes avaleraient la réponse à la question.
# Les noms sont lus dans le conteneur, tels que Compose a compris `.env`.
utilisateur="$(docker compose exec -T db printenv POSTGRES_USER < /dev/null)"
base="$(docker compose exec -T db printenv POSTGRES_DB < /dev/null)"
nouvelle="${base}_restauration"
ancienne="${base}_ancienne"
supprimer() {
  docker compose exec -T -e PGOPTIONS='--client-min-messages=warning' db \
    dropdb -U "$utilisateur" --if-exists --force "$1" < /dev/null
}
sql() { docker compose exec -T db psql -U "$utilisateur" -d postgres -v ON_ERROR_STOP=1 -q "$@" < /dev/null; }

read -r -p "La base « $base » du serveur sera REMPLACÉE. Taper « remplacer » : " reponse
[ "$reponse" = "remplacer" ] || { echo "Rien n'a été changé."; exit 1; }

supprimer "$nouvelle"
docker compose exec -T db createdb -U "$utilisateur" "$nouvelle" < /dev/null
trap 'supprimer "$nouvelle"' EXIT
if ! docker compose exec -T db pg_restore -U "$utilisateur" -d "$nouvelle" --no-owner --exit-on-error < "$fichier"; then
  echo "Échec de la restauration : la base en place n'a pas été touchée." >&2
  exit 1
fi

# La sauvegarde est entière : on échange les deux bases, en une seule transaction.
docker compose stop web api
supprimer "$ancienne"
sql -c "select pg_terminate_backend(pid) from pg_stat_activity where datname = '$base'" > /dev/null
sql --single-transaction \
  -c "alter database \"$base\" rename to \"$ancienne\"" \
  -c "alter database \"$nouvelle\" rename to \"$base\""
supprimer "$ancienne"

echo "Base restaurée ; le site reste arrêté. Dans cet ordre :"
echo "  docker compose up -d --build --wait api"
echo "  docker compose exec api python -m app.outils.preparer_serveur   (base venue d'un poste)"
echo "  docker compose up -d --build"
