#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
if [[ $# -ne 2 || "$2" != '--confirm-replace' ]]; then
    echo 'Usage: bash deploy/restore.sh ABSOLUTE_BACKUP_PATH --confirm-replace' >&2; exit 2
fi
backup=$1
[[ "$backup" = /* && -f "$backup" ]] || { echo 'Provide an existing absolute backup path' >&2; exit 2; }
compose=(docker compose --env-file .env -f compose.yml)
umask 077
mkdir -p backups
chmod 700 backups
exec 9>backups/.backup.lock
flock -n 9 || { echo "Another backup or restore is running" >&2; exit 1; }
# First validate the input using an isolated temp path, not the live DB.
"${compose[@]}" run --rm -T --no-deps api python -m backend.backup --db /tmp/verify.sqlite3 restore --confirm-offline < "$backup"
# Preserve the current state before a destructive restore whenever API is running.
if [[ -n $("${compose[@]}" ps --status running -q api) ]]; then
    old=$(mktemp backups/.pre-restore.XXXXXX)
    if ! "${compose[@]}" exec -T api python -m backend.backup export > "$old"; then
        rm -f -- "$old"
        echo 'Could not preserve the current database; restore cancelled.' >&2; exit 1
    fi
    mv -- "$old" "backups/pre-restore-$(date -u +%Y%m%dT%H%M%SZ).sqlite3"
fi
"${compose[@]}" stop proxy api
if ! "${compose[@]}" run --rm -T --no-deps api python -m backend.backup restore --confirm-offline < "$backup"; then
    echo 'Restore failed; services remain stopped. Inspect before restarting.' >&2; exit 1
fi
"${compose[@]}" up -d --wait
