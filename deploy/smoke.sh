#!/usr/bin/env bash
# CI only: local HTTPS with a temporary test CA and disposable credentials.
# Never run this script on the production server: it intentionally writes publications.
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
# Only the isolated CI environment, never a public hostname.
set -a
source .env
set +a
[[ "$BUDDY_PUBLIC_HOST" == localhost && "$BUDDY_ADMIN_TOKEN" == ci_admin_* && "$BUDDY_DEVICE_TOKEN" == ci_device_* ]] || exit 2
compose=(docker compose --env-file .env -f compose.yml)
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
for i in {1..30}; do
    if "${compose[@]}" cp proxy:/data/caddy/pki/authorities/local/root.crt "$tmp/root.crt" 2>/dev/null; then break; fi
    sleep 1
done
test -s "$tmp/root.crt"
curl_args=(--noproxy '*' --cacert "$tmp/root.crt" --resolve localhost:443:127.0.0.1 --max-time 10 -sS)
url=https://localhost
curl "${curl_args[@]}" --retry 15 --retry-all-errors --retry-delay 1 -f "$url/health" > /dev/null
code=$(curl --noproxy '*' --resolve localhost:80:127.0.0.1 -sS -o /dev/null -w '%{http_code}' http://localhost/health)
[[ "$code" == 308 ]]
"${compose[@]}" exec -T proxy caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
"${compose[@]}" exec -T api python -c 'import os; assert os.getuid() == 10001'
api_id=$("${compose[@]}" ps -q api)
[[ $(docker inspect -f '{{json (index .NetworkSettings.Ports "8000/tcp")}}' "$api_id") == null ]]
code=$(curl "${curl_args[@]}" -o /dev/null -w '%{http_code}' "$url/api/v2/active")
[[ "$code" == 401 ]]
code=$(curl "${curl_args[@]}" -H "Authorization: Bearer $BUDDY_DEVICE_TOKEN" -o /dev/null -w '%{http_code}' "$url/api/v1/artworks")
[[ "$code" == 403 ]]
curl "${curl_args[@]}" -f -D "$tmp/headers" "$url/studio/artwork.html" >/dev/null
grep -iq '^strict-transport-security:' "$tmp/headers"
grep -iq '^content-security-policy:' "$tmp/headers"
grep -iq '^cache-control: no-store' "$tmp/headers"
[[ $(curl "${curl_args[@]}" -o /dev/null -w '%{http_code}' "$url/docs") == 404 ]]
python3 - "$tmp/artwork.json" <<'PY'
import base64,json,sys
from pathlib import Path
Path(sys.argv[1]).write_text(json.dumps({'id':'ci_artwork','pack':base64.b64encode(Path('../examples/artwork/sleepy_stars.svp').read_bytes()).decode()}))
PY
curl "${curl_args[@]}" -f -H "Authorization: Bearer $BUDDY_ADMIN_TOKEN" -H 'Content-Type: application/json' --data-binary "@$tmp/artwork.json" "$url/api/v1/artworks" >/dev/null
curl "${curl_args[@]}" -f -X PUT -H "Authorization: Bearer $BUDDY_ADMIN_TOKEN" -H 'Content-Type: application/json' -d '{"artwork_id":"ci_artwork"}' "$url/api/v2/active/artwork" >/dev/null
curl "${curl_args[@]}" -f -H "Authorization: Bearer $BUDDY_DEVICE_TOKEN" "$url/api/v2/active" > "$tmp/before.json"
bash backup.sh
backup=$(find "$PWD/backups" -maxdepth 1 -name 'svinka-*.sqlite3' -type f -print | sort | tail -n 1)
test -n "$backup"
curl "${curl_args[@]}" -f -X PUT -H "Authorization: Bearer $BUDDY_ADMIN_TOKEN" -H 'Content-Type: application/json' -d '{"mood_id":"idle"}' "$url/api/v1/active" >/dev/null
bash restore.sh "$backup" --confirm-replace
curl "${curl_args[@]}" -f --retry 10 --retry-all-errors --retry-delay 1 -H "Authorization: Bearer $BUDDY_DEVICE_TOKEN" "$url/api/v2/active" > "$tmp/after.json"
python3 - "$tmp/before.json" "$tmp/after.json" <<'PY'
import json,sys
assert json.load(open(sys.argv[1])) == json.load(open(sys.argv[2]))
PY
old_device=$BUDDY_DEVICE_TOKEN
python3 rotate_token.py device
"${compose[@]}" up -d --force-recreate --no-deps --wait api
source .env
code=$(curl "${curl_args[@]}" -H "Authorization: Bearer $old_device" -o /dev/null -w '%{http_code}' "$url/api/v2/active")
[[ "$code" == 401 ]]
curl "${curl_args[@]}" -f -H "Authorization: Bearer $BUDDY_DEVICE_TOKEN" "$url/api/v2/active" >/dev/null
# Spoofed forwarding headers cannot create new per-IP rate buckets.
limited=0
for i in {1..100}; do
    code=$(curl "${curl_args[@]}" -H "X-Forwarded-For: 198.51.100.$i" -H "Authorization: Bearer $BUDDY_DEVICE_TOKEN" -o /dev/null -w '%{http_code}' "$url/api/v2/active")
    if [[ "$code" == 429 ]]; then limited=1; break; fi
    [[ "$code" == 200 ]]
done
[[ "$limited" == 1 ]]
echo 'HTTPS proxy, roles, artwork, persistence, backup/restore, rotation and rate-limit smoke checks passed.'
