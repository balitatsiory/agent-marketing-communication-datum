#!/usr/bin/env bash
# Sauvegarde la base ; garde 14 jours. Les fichiers contiennent des données de personnes.
#   ./sauvegarder.sh [dossier]
set -euo pipefail
umask 077
dossier="${1:-$HOME/sauvegardes}"
mkdir -p "$dossier"
cd "$(dirname "$0")"
lire() { grep -E "^$1=" .env | head -1 | cut -d= -f2-; }
fichier="$dossier/iagora-$(date +%F-%H%M).dump"
docker compose exec -T db pg_dump -U "$(lire POSTGRES_USER)" -Fc "$(lire POSTGRES_DB)" > "$fichier.partiel"
mv "$fichier.partiel" "$fichier"
find "$dossier" -name 'iagora-*.dump' -mtime +14 -delete
echo "$fichier"
