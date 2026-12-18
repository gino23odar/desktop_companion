# PR-13: secure internet deployment

## Scope and assumptions

Single-device installation. One Linux VPS (Ubuntu 24.04 LTS is a reasonable starting point), Docker Engine and the Compose v2 plugin, one DNS hostname that you control. A server with approximately 1 vCPU, 2 GB RAM and 20 GB persistent disk is a starting estimate, not a measured requirement. Use a provider firewall; allow public TCP 80 and 443, restrict SSH to your administrative IP where possible. Docker-published ports can bypass host firewall rules, so verify the provider firewall. No external CDN/load balancer is assumed; Caddy receives traffic directly. No production host is created by this PR.

The API runs as UID/GID 10001 in a read-only container, with writable named database volume and bounded temporary storage. Only Caddy publishes ports. Caddy obtains/renews public TLS certificates for the configured hostname; DNS and reachable TCP 80/443 are required. The Caddy certificate/configuration volumes persist across container recreation. Never expose the API container directly: Uvicorn trusts forwarded headers from its isolated Docker network. The proxy replaces incoming X-Forwarded-For/Proto, and the application limits requests by IP (IPv6 /64), with a global bound. Do not introduce another reverse proxy without revisiting this trust boundary.

The production factory disables interactive API documentation and OpenAPI, retains existing bearer roles, masks validation error inputs, checks readiness using the current SQLite publication, and limits actual request bodies to 64 KiB and 12 seconds. The largest existing SVP1 base64 request fits. Limits: 60-request per-client burst, 2 requests/s refill; global 150 burst, 15 requests/s refill; 2,048 tracked clients and 5-minute idle expiry (periodic cleanup). Uvicorn is single-worker, with concurrency limit 32. Limits are in-memory and reset on restart, can affect users sharing an IP, and are not DDoS protection. Only one worker/replica is supported. No public access logs by default, bounded Docker logs. Admin and device tokens remain separate; no login UI changes or password recovery. A stolen bearer token works until rotated. Device token can read the active publication (including private artwork) and, with local opt-in, report delivery and physical boops. It cannot manage catalogs or read the interaction inbox. Keep both private. Secrets in deploy/.env are owner-readable, not encrypted; trusted root/Docker admins can inspect them. No secrets in the image or Git. Browser credentials remain in memory in the existing Studio.

## 1. Development branch and local tests (Windows)

Assuming PR-12 is merged, run in the repository:

```powershell
git switch main
git pull origin main
git switch feat/production-deployment
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend/requirements-dev.txt
python -m unittest discover -s tests/deployment -v
python -m unittest discover -s tests/backend -v
python -m unittest discover -s tests/companion -v
node --test tests/studio/model.test.mjs tests/studio/api.test.mjs tests/studio/artwork.test.mjs
```

Review the deployment pull request before merging. After merge, use an up-to-date checkout of `main`. Existing local development command stays `python -m uvicorn backend.app:create_app --factory --host 127.0.0.1 --port 8000`. No new runtime Python dependency. Docker CI runs only against disposable credentials and a local CA. Do not run the CI smoke script against production.

## 2. Prepare a VPS and DNS

Provision a Linux VPS and a DNS name, e.g. `svinka.YOUR_DOMAIN`. In your DNS provider create an A record pointing to the server's public IPv4. Add AAAA only if IPv6 works on the host; remove incorrect AAAA records. Use direct DNS, no proxy/CDN. Use SSH keys; keep the OS patched, secure the administrator account, and do not expose Docker TCP/socket to the network. Ensure TCP 80/443 reach Caddy and no other service is bound to those ports. Install Docker Engine and Compose using the official Ubuntu instructions: https://docs.docker.com/engine/install/ubuntu/ . Verify `docker version` and `docker compose version`. A user who can operate Docker is effectively root-equivalent; only trusted administrators should have access. For private Git repositories configure a read-only deploy key, or transfer a reviewed checkout over SSH. Do not embed PATs in URLs. Choose a fixed checkout path, e.g. `/opt/svinka` (owned by the trusted deploy user). All commands below are on the VPS unless marked otherwise.

```bash
cd /opt/svinka
# Replace the placeholder with your REAL public DNS name, lowercase, no https:// or path.
python3 deploy/init_env.py svinka.YOUR_REAL_DOMAIN
chmod 600 deploy/.env
```

The generator refuses to overwrite existing credentials. Use the real DNS host everywhere; do not copy example placeholders literally. Read credentials only in a private SSH session, or transfer them using an encrypted password manager. Do not include them in screenshots, shell history or chat. Compose env file is not an encrypted vault.

## 3. Optional: migrate your current Windows database

If you prefer an empty server, skip this step. The backend creates the initial idle mood automatically. Otherwise stop the local backend and all writers. In PowerShell in the repo:

```powershell
python -m backend.backup --db data/desk_buddy.sqlite3 verify
Get-ChildItem data/desk_buddy.sqlite3*
Copy-Item data/desk_buddy.sqlite3 data/svinka-migration.sqlite3
```

Only copy a cleanly closed schema-v2 or schema-v3 database with no `-wal`, `-shm` or `-journal` sidecars. Do not remove those files manually. Use SQLite's online backup if unsure. Windows PowerShell 5.1 redirects binary stdout as text; do NOT use `python -m backend.backup export > file` in that shell. Instead use `python -c "from pathlib import Path; from backend.backup import export_database; f=open('data/svinka-migration.sqlite3','wb'); export_database(Path('data/desk_buddy.sqlite3'),f); f.close()"` after backing up any existing migration file.

Transfer the verified snapshot with SCP over SSH to a private directory on the server (replace USER, VPS_HOST, absolute destination):

```powershell
scp data/svinka-migration.sqlite3 USER@VPS_HOST:~/svinka-migration.sqlite3
```

On the server, before first start:

```bash
chmod 600 ~/svinka-migration.sqlite3
cd /opt/svinka
docker compose --env-file deploy/.env -f deploy/compose.yml build api
# If replacing existing data, preserve a backup first; restore.sh takes a pre-restore snapshot when API is running.
bash deploy/restore.sh "$HOME/svinka-migration.sqlite3" --confirm-replace
```

This validates the file, restores with the API stopped, then starts both services. For fresh deployments it is not necessary to create an initial database before restoring. The original snapshot is left untouched. Only trusted backups should be restored. Never run two server copies against the same DB. A restored revision can be lower than a previously seen revision; the companion already accepts the authoritative current snapshot.

## 4. Start production (if not already started by restore)

```bash
cd /opt/svinka
docker compose --env-file deploy/.env -f deploy/compose.yml config --quiet
docker compose --env-file deploy/.env -f deploy/compose.yml up -d --build --wait --wait-timeout 120
docker compose --env-file deploy/.env -f deploy/compose.yml ps
docker compose --env-file deploy/.env -f deploy/compose.yml logs --tail 50 proxy api
```

Do not print expanded `docker compose config` (it contains credentials). The API is healthy when its database is available; Caddy running does not mean a public certificate is ready yet. Check externally with certificate verification enabled:

```bash
curl --fail --silent --show-error https://YOUR_REAL_HOST/health
curl -I http://YOUR_REAL_HOST/health
```

Expected health: `{"status":"ok"}`. HTTP redirects to HTTPS (308). Check that `https://YOUR_REAL_HOST/docs` is 404 and the public internet cannot reach port 8000. Never use `curl -k` or bypass certificate verification. If TLS fails, check DNS, firewall, certificate errors in proxy logs and clock. Do not repeatedly reissue certificates by deleting the Caddy volume.

## 5. Connect Studio and desktop companion

Visit `https://YOUR_REAL_HOST/studio/` or `/studio/artwork.html` and authenticate using the production **admin** token. Existing catalog should be present if migrated. In the installed desktop companion, pause, replace the server origin with `https://YOUR_REAL_HOST` (no path, no trailing endpoint), enter the production **device** token, save, and start. Origin change requires a new token and creates a separate cache. Keep the USB discovery setting `auto` unless a specific port is needed. Enable auto-start only with her consent. Exit via the GUI/tray; PR-12's reported terminal Ctrl+C shutdown freeze is not addressed by this deployment PR.

Test from a different network (phone on cellular). Save and publish separately, verify the display and device readback; publish a primitive mood, then custom artwork, then test USB/network reconnect. Her computer must be powered on and the companion running to receive new content; the last installed state remains on the powered device when offline. No inbound access to her network.

## 6. Backups and restore

On server:

```bash
bash deploy/backup.sh
ls -lh deploy/backups
```

The script uses SQLite's online backup API; validates schema v2/v3, SQLite integrity, all mood/artwork records and active state; verifies received bytes in a disposable container. Backup max 64 MiB. Snapshot is written privately and renamed only after success. Do not use raw live file copy. Store an encrypted off-host copy (backups contain private artwork/messages). Retain several known-good versions and monitor disk. There is deliberately no automatic deletion. The script does not export the credentials or TLS certificates; store credentials separately in a password manager and keep a recovery plan for DNS/certificates.

Schedule after verifying a manual backup. Example `crontab -e` for the trusted Docker-capable deploy user, replacing the fixed path if different:

```cron
15 3 * * * umask 077; /bin/bash /opt/svinka/deploy/backup.sh >> /opt/svinka/deploy/backups/backup.log 2>&1
```

Time is VPS local time; test cron environment and monitor output/failures, rotate logs and prune only after off-host copy verification. This schedules local backups only, not off-host uploads or notifications.

To restore, first verify the selected backup and preserve the current database. The provided restore script validates before stopping services, takes a pre-restore snapshot if API is running, and replaces the DB atomically. If API is already stopped, manually preserve existing DB before proceeding. Run during a maintenance window:

```bash
bash deploy/restore.sh /opt/svinka/deploy/backups/svinka-YYYYMMDDTHHMMSSZ.sqlite3 --confirm-replace
```

On failure after stop, services intentionally remain stopped; investigate and restore a known-good snapshot or restart after confirming database integrity. Run a test restore on a disposable VPS/stack periodically. Never use `docker compose down -v` in production: it deletes database AND certificate volumes.

## 7. Credential rotation

```bash
python3 deploy/rotate_token.py device
docker compose --env-file deploy/.env -f deploy/compose.yml up -d --no-deps --force-recreate --wait api
```

Use `admin` instead of `device` to rotate only the admin credential. The token changes on disk atomically; the old token is invalid after API recreation, not before. Rotation has a short service interruption. Enter the new device token in her companion or new admin token in Studio. Existing device/cache content remains, and revocation cannot remotely erase already downloaded material. Rotate separately and never share the admin credential with the companion. If both credentials or host are compromised, investigate the server and backups, not just rotate. Keep SSH access and DNS secure.

## 8. Updates and rollback

This PR provides reproducible CI builds and HTTPS smoke tests, not an automated push-to-production job. No server identity, SSH credentials or deployment approval policy has been supplied. Deploy a reviewed main-branch commit only after all checks pass. On the server:

```bash
cd /opt/svinka
bash deploy/backup.sh
git rev-parse HEAD  # Record the current good commit.
git fetch origin main
git switch --detach origin/main  # Or an exact reviewed commit on main.
docker compose --env-file deploy/.env -f deploy/compose.yml up -d --build --wait --wait-timeout 120
```

Check health, Studio and actual device after each update. Roll back by checking out the recorded good commit and rebuilding with the same Compose project and volumes, provided its DB schema is compatible. If schema changed incompatibly, preserve newer data and use a known-good backup during an explicit offline restore. Never blindly roll back or destroy volumes. Patch base images regularly (`docker compose ... pull proxy`; `docker compose ... build --pull api`) and redeploy with smoke tests. Image tags track compatible patches but are not immutable digests; pin verified digests if you need bit-for-bit builds.

## 9. Operational checks

- Verify Caddy automatic certificate renewal and expiry monitoring, DNS and firewall.
- Monitor container health and logs; restart policy handles crashes, but unhealthy status alone does not automatically restart containers.
- Use an external HTTPS uptime monitor for /health if desired; no tokens needed. No uptime monitor has been provisioned.
- Ensure backups are copied off the VPS and restore tested; monitor disk and RAM.
- Keep the API single-worker and isolated. Do not scale the rate limiter or SQLite write architecture horizontally without redesign.
- Confirm native credential storage and startup from PR-12 on target platform; fix the reported Ctrl+C bug separately before final release.

## 10. Verification and limits

Run `python -m unittest discover -s tests/deployment -v` (20 tests). Production CI additionally builds containers, uses a disposable local CA for verified HTTPS, tests redirect, protected endpoints, artwork publication, non-root backend, private port, backup/restore, credential rotation, and spoofed forwarding headers. CI teardown deletes disposable volumes only. The Docker/Caddy stack is untested in the authoring environment because Docker/Caddy are unavailable. Public DNS/TLS, actual production deployment, browser integration, Windows installer and physical ESP32 tests are not verified by PR-13. No provider, domain, hosting account or production credentials have been selected or created. Provider charges and requirements vary. A single VPS is a single point of failure and the rate limiter is not DDoS protection. No automated production deployment, remote backup service, alerting service or code signing is included. No firmware, companion or Studio changes are needed. Backend `create_app` preserves development behavior by default.
