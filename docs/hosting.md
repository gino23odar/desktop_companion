# Getting Svinka online for two PCs

**Keep testing locally for free.** For a gift that works across homes when your own PC is off, I recommend a small Linux VPS with a DNS name. This runs the existing, single-worker Docker Compose stack. The ESP32 uses USB. Her Windows PC runs Companion and makes outbound HTTPS requests. Your browser uses the same server. Neither home needs a forwarded port. The server holds your private moods, photos and any shared events.

If you already have an always-on Linux server, you can use that instead. With a private network or VPN, both PCs would need access and a trusted HTTPS address. The development URL `127.0.0.1` only works on the same PC. Avoid exposing the development server.

## Before renting anything

1. Verify local Studio → Companion → Svinka on USB. Stop the Arduino Serial Monitor. Confirm a mood, artwork and touch reaction.
2. Review the code you want to deploy on main. Decide whether to start with the idle mood or move your existing catalog.
3. Budget for ongoing server, backups and DNS costs. You need a hostname under your control. A subdomain of an existing domain works. You also take responsibility for OS patches and backups.

## 1. Prepare one host

A reasonable starting estimate is Ubuntu 24.04 LTS, 1 vCPU, 2 GB RAM and 20 GB persistent disk. Use an SSH key and a trusted sudo account. At the provider firewall, restrict SSH to your admin IP where practical and allow public TCP 80 and 443. Keep 8000 closed. Docker can bypass ordinary host firewall rules. Point a DNS A record such as `svinka` at the public IPv4 address. Use DNS-only mode. Add AAAA only if IPv6 works.

On Windows, replace the example hostname with yours throughout. Verify it resolves to the server's IP. Verify the SSH host fingerprint through the provider console before accepting it.

```powershell
$svinkaHost = "svinka.example.org"
Resolve-DnsName $svinkaHost -Type A
ssh "youruser@$svinkaHost"
```

In SSH, follow the [official Docker Engine instructions for Ubuntu](https://docs.docker.com/engine/install/ubuntu/) including the Compose plugin. Then run these commands. For a private repository use a dedicated read-only deploy key on the server and verify GitHub's SSH host key. A public checkout can use the HTTPS clone address.

```bash
sudo apt-get update
sudo apt-get install -y git python3
sudo docker version
sudo docker compose version
sudo mkdir -p /opt/svinka
sudo chown "$USER" /opt/svinka
git clone --branch main git@github.com:gino23odar/desktop_companion.git /opt/svinka
cd /opt/svinka
git rev-parse HEAD
```

Check the commit against GitHub before running it. Keep the checkout private to trusted administrators.

## 2. Create secrets once and start

Replace the sample name with your real lowercase hostname. The generator rejects reserved example names. It creates separate random admin and device tokens in a private file. Never paste that file into chat, issues, logs or Git. If migrating a local database, follow [deployment step 3](deployment.md#3-optional-migrate-your-current-windows-database) **before first start**, using the same code version for export and restore. Run Docker commands with sudo if needed.

```bash
cd /opt/svinka
python3 deploy/init_env.py svinka.example.org
chmod 600 deploy/.env
sudo docker compose --env-file deploy/.env -f deploy/compose.yml config --quiet
sudo docker compose --env-file deploy/.env -f deploy/compose.yml up -d --build --wait --wait-timeout 120
sudo docker compose --env-file deploy/.env -f deploy/compose.yml ps
```

The API should become healthy and proxy should run. [Caddy provisions HTTPS](https://caddyserver.com/docs/automatic-https) after DNS and ports are ready. In a private SSH session without screen sharing, use `less deploy/.env` to copy the **admin** token to your password manager. Quit with Q. Keep the device key on the server. Use pairing for her PC.

## 3. Test outside the server

On your Windows PC, from the updated repository root in PowerShell, use the real DNS hostname. This needs Python 3.12 and no packages or tokens.

```powershell
$svinkaHost = "svinka.example.org"
python deploy/check_site.py $svinkaHost
Start-Process "https://$svinkaHost/studio/"
```

Expect HTTPS, health, Studio, authentication and disabled API docs checks to pass. Check from a second network too, for example a phone on cellular. Never bypass a certificate warning. If DNS fails, check the A and AAAA records. If HTTPS times out, check the provider firewall and `sudo docker compose --env-file deploy/.env -f deploy/compose.yml logs --tail 50 proxy api`. HTTP 401 on a private API without a credential is expected. A 503 on health warrants checking storage and API logs.

## 4. Connect her PC

1. Install the verified Windows Companion installer from the [release candidate](release.md). Plug in Svinka with a USB **data** cable. Close other serial programs. Her PC needs neither Python nor Arduino IDE for the installer.
2. On your PC, sign into the hosted Studio with your admin token. Open **Pair a PC → Create setup code → Copy code**. Share it privately. The invitation lasts five minutes and can be used once.
3. On her PC, paste the setup line into **Pair a PC → Pair and connect**. Confirm the exact HTTPS hostname. Check Server, USB and Delivery. Leave sharing off unless she chooses it. Enable start at login if she wants automatic reconnection.
4. Send a saved mood, then an artwork. Verify the physical screen. Unplug and reconnect USB. Shut down your own PC and try publishing from your phone on cellular. The recipient PC must be awake, online and running Companion for live changes.

## 5. Protect the gift

Run `cd /opt/svinka && sudo bash deploy/backup.sh` before upgrades and regularly. Store encrypted copies off-host. Test restore on disposable infrastructure. Never delete production volumes to troubleshoot. Keep a private record of the working Git SHA. Follow [operations](deployment.md) for backups, rotation, revocation and rollback. Keep the OS and container images patched. If you retire the server, remove DNS and securely handle snapshots and credentials.
