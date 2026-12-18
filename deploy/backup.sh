#!/usr/bin/env bash
# Run from any directory. Keep all snapshots private; copy off-host securely.
set -euo pipefail
umask 077
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
mkdir -p backups
chmod 700 backups
compose=(docker compose --env-file .env -f compose.yml)
# Serialize backup jobs (also avoids timestamp collisions).
exec 9>backups/.backup.lock
flock -n 9 || { echo 'Backup already running' >&2; exit 1; }
name="backups/svinka-$(date -u +%Y%m%dT%H%M%SZ).sqlite3"
tmp=$(mktemp backups/.snapshot.XXXXXX)
trap 'rm -f -- "$tmp"' EXIT
"${compose[@]}" exec -T api python -m backend.backup export > "$tmp"
test -s "$tmp"
# The exporter verified the complete snapshot before writing it to stdout.
# Verify the actual received bytes as well, through a disposable container.
"${compose[@]}" run --rm -T --no-deps api python -m backend.backup --db /tmp/verify.sqlite3 restore --confirm-offline < "$tmp" >/dev/null
mv -- "$tmp" "$name"
echo "Backup created: $name"
# No automatic deletion: configure a retention policy only after off-host copies are verified.
