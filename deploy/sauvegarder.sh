#!/usr/bin/env bash
# Sauvegarde la base ; garde 14 jours. Les fichiers contiennent des données de personnes.
#   ./sauvegarder.sh [dossier]
set -euo pipefail
umask 077
dossier="${1:-$HOME/sauvegardes}"
mkdir -p "$dossier"
# Avant de changer de dossier : un chemin relatif part de là où l'on a lancé le script.
dossier="$(realpath "$dossier")"
cd "$(dirname "$0")"
fichier="$dossier/iagora-$(date +%F-%H%M).dump"
# Un fichier à part pour chaque lancement, effacé si la sauvegarde échoue.
partiel="$(mktemp "$dossier/.iagora-XXXXXX")"
trap 'rm -f "$partiel"' EXIT
# Les noms sont lus dans le conteneur, tels que Compose a compris `.env`.
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB"' > "$partiel"
mv "$partiel" "$fichier"
find "$dossier" -name 'iagora-*.dump' -mtime +14 -delete
echo "$fichier"
