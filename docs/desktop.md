# Svinka Companion Desktop

## Pair a new PC

1. Install the Windows package or launch the Linux app, then connect Svinka with a USB data cable. Close any Serial Monitor using the port.
2. On the sender's PC open the deployed **HTTPS** Studio at `/studio/`, sign in as administrator and expand **Pair a PC** below the published preview. Choose **Create setup code** and **Copy code**. Send the whole line privately. A loopback address such as `127.0.0.1` works only for testing on the same PC.
3. On the recipient's PC paste the line under **Pair a PC** and choose **Pair and connect**. Verify that the address in the confirmation dialog is the expected server before agreeing. The app automatically saves a device credential in the operating system vault and starts USB discovery.
4. In **Connection** check Server, USB and Delivery. Publish a mood from Studio and check the desired revision and verified readback. A verified readback refers to the last check.
5. To change USB selection or opt into reporting, use **Pause → Settings → Save settings → Start / Resume**. Startup at login is separate and optional in packaged builds.

Pairing replaces the local connection and resets USB selection to automatic and all optional sharing and remote reaction controls to off. Existing installations resume with their saved settings until explicitly paired again. The manual device-token flow still works with older servers. No ESP32 firmware changes are required.

### Code lifetime and revocation

- A setup code grants device access to whoever redeems it first. Keep it private and clear the clipboard after use. The single server worker stores only a digest and a five-minute monotonic deadline in memory. Issuing another code, cancelling, or restarting invalidates the pending code. Closing Studio clears the field locally but does not cancel the server invitation. Select **Cancel unused code** to invalidate it immediately.
- Redeeming uses an authorization header and consumes the invitation once. If a response is lost or the vault is locked, fix the issue and generate a fresh code. No setup code or secret goes into a URL, log message or settings file.
- Each redemption produces a new device-scoped credential authenticated with the configured device key. Paired devices can fetch publications and submit the same optional reports as manually configured devices. The server never returns either configured bearer token. Credentials survive restarts. There is no individual server-side revocation. [Rotate the device token](deployment.md) to revoke all paired credentials and the old manual token together, then pair again. Forgetting a connection affects only that PC.

Windows uses a Tk window and a tray icon. Linux uses a window. Pause lasts until the next launch. Exit stops sync. The app needs a running backend and does not install USB drivers or flash firmware.

## Source run — Windows PowerShell

From the repository root, stop any CLI companion (`Ctrl+C`) and Arduino Serial Monitor. Keep the existing backend running. Activate your existing `.venv`, install the desktop-only dependencies, then launch:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r companion/desktop/requirements.txt
python -m companion.desktop --self-test
python -m companion.desktop
```

`--self-test` checks dependency imports only (no writes or connections). Source runs cannot enable persistent startup; use the installed executable to test it. If the backend is stopped, start it as in PR-11, with its existing environment variables and DB path. If necessary regenerate missing credentials only with the backend stopped. The device token copied to the GUI must match the running backend, not the admin token. In the same PowerShell session that launched the backend:

```powershell
$env:BUDDY_DEVICE_TOKEN | Set-Clipboard
```

For manual setup, open **Settings** and enter `http://127.0.0.1:8000`, paste the device token, leave USB discovery `auto`, and click **Save settings**, then **Start / Resume**. Clear the clipboard (`Set-Clipboard -Value ' '`). Select `port` and enter `COM5` if auto discovery is ambiguous (use the currently assigned port). Alternatively select `serial` for a known CP210x USB serial number. Open Studio at `http://127.0.0.1:8000/studio/` or `/studio/artwork.html` and authenticate there separately using the admin token. Publish a mood or artwork. The app status reports desired revision and last verified readback, not live video or a guarantee of current display state.

You cannot point another PC at this loopback address to reach your own computer. It points to the recipient's own computer. Do not expose the local HTTP service or weaken transport validation; Follow [secure deployment](deployment.md) to supply a reachable HTTPS origin.

## Build Windows installer

Use 64-bit Windows, Python 3.12, a clean venv and Inno Setup 6 installed. Install the build dependencies:

```powershell
python -m pip install -r companion/desktop/requirements-build.txt
.\packaging\windows\build.ps1
```

Expected output: `dist/installer/SvinkaCompanion-Setup.exe`. The script builds a PyInstaller one-directory windowed app, checks the frozen dependency imports, then compiles the installer. Run the installer, launch the Start Menu entry, configure as above. Installation is per-user and does not require administrator privileges. Exit any previous instance before upgrading/uninstalling. The unsigned installer/executable may prompt Windows SmartScreen; do not bypass security controls blindly. Verify the source and CI provenance before trusting it. For a manual upgrade, compare the installer with the SHA-256 printed in the build log for the trusted commit. The artifact includes a checksum file for transfer checks. A checksum packaged beside an executable alone cannot establish its origin. Automatic updates and code signing are not enabled.

```powershell
(Get-FileHash -Algorithm SHA256 -Path .\SvinkaCompanion-Setup.exe).Hash
``` No Python installation is needed on the recipient's PC after installation.

For a build without installer, the entire `dist/SvinkaCompanion/` folder is required; the executable alone will not work. Startup entries refer to the executable's installed path, so enable startup only from the stable installation.

## GitHub Actions packages

`.github/workflows/desktop-ci.yml` builds on Windows 2022 and Ubuntu 24.04 with Python 3.12. Go to **Actions → Desktop companion CI → successful run → Artifacts**. Download `SvinkaCompanion-Windows`, extract the outer GitHub ZIP and find the installer inside. Linux artifact contains a `.tar.gz`. Build artifacts are not a published GitHub Release and expire according to repository retention settings. CI has read-only repository permissions. No real tokens are used in CI. Windows build will use Inno Setup 6 from the runner or install it via Chocolatey if absent. Review resulting CI logs before trusting packages.

## Linux x86_64

Build target: Ubuntu 24.04; use a compatible x86_64 distribution with glibc at least as new as the build runner, a graphical desktop and a Secret Service provider (e.g. GNOME Keyring). Tk and Xvfb are needed for source GUI/tests; frozen build includes Tk runtime components. Build with Python 3.12:

```bash
python -m pip install -r companion/desktop/requirements-build.txt
bash packaging/linux/build.sh
```

Extract the tarball, then `bash install.sh`. This installs to `~/.local/opt/svinka-companion` and creates a menu entry; no sudo is needed. Launch from the menu or `~/.local/opt/svinka-companion/SvinkaCompanion`. Linux app remains a normal window; minimizing keeps sync running, closing exits. `Start automatically at login` registers an XDG autostart entry. Unlock the Secret Service keyring if necessary. If USB permissions fail, on Ubuntu/Pop!_OS check `groups` and `ls -l /dev/ttyUSB0`; if the device is owned by group dialout, `sudo usermod -aG dialout "$USER"` then log out and back in. Do not chmod the port to world-writable or run the app as root. Install USB drivers only if needed from trusted vendor/OS sources.

Upgrade by exiting, running the installed `uninstall.sh`, then installing the new package; this removes the menu/startup entry and keeps data, so opt in to startup again. The uninstall script does not delete user data or vault credentials. No Linux distribution repository or DEB/RPM is provided.

## Data and credentials

Windows `%LOCALAPPDATA%\SvinkaCompanion` / Linux `${XDG_DATA_HOME:-$HOME/.local/share}/svinka-companion`:

- `settings.json` — validated server origin, USB selection and random credential reference; no raw token.
- `cache-<credential_id>.json` — existing PR-11 offline publication cache, scoped to credential generation and origin; contains mood/artwork (not encrypted).
- `companion.log` and rotations — INFO diagnostics, up to about 1.5 MB across three files; avoid sharing publicly if they contain personal IDs or machine paths.
- `desktop.lock` — advisory OS lock; its presence after exit is normal. Do not delete it while the app runs.

The device token is stored using explicit Windows Credential Manager (WinVaultKeyring) or Linux Secret Service. No plain-text fallback. If vault missing/locked, app fails closed and shows a notice. Native credential access can prompt or temporarily block the GUI. Credentials are present in process memory while syncing; this is not protection against malware running as the user. The OS vault protects the token at rest, not all application data. Credential replacement writes a fresh vault entry before atomically replacing settings; old entry/cache cleanup is best effort and warning displayed if it fails. Changing origin requires a new token and uses a fresh cache. In a crash between the vault and config writes, orphan vault entries may need manual removal. Settings save validates syntax, not whether token is authorized; status reports authentication failures on sync. The app does not store the admin token. Only paste a device credential. It is not able to distinguish an admin credential purely from its string.

To rotate: pause, edit token, save, resume. To remove: pause, select **Forget connection**, confirm; this deletes the referenced vault credential and cache and settings, not server records or installed artwork. Disable login startup separately if desired. On uninstall, data and credentials are deliberately retained for upgrade; use Forget connection before uninstalling if you want them removed. Delete remaining logs/data directory after app exits if desired; manual cleanup of orphan vault entries may be necessary (service `Svinka Companion`). Server token revocation is independent; rotate on server if compromised.

## Concurrency and shutdown

One desktop process per user data directory; OS lock releases on process exit. Windows serial ports are exclusive by default; PR-12 also sets pyserial exclusive on POSIX (cooperating processes). Stop CLI/Arduino Serial Monitor before desktop use. Pause/Exit signals the worker, which stops between USB requests, waits for current HTTP/serial I/O, and closes the link; pending art staging is replaced on subsequent reconciliation as in PR-11. Commit acknowledgment may be ambiguous after cancellation; next sync reads the installed metadata. A disconnected device retries using existing backoff. No forced termination during a transfer is recommended. No strict shutdown deadline is promised; a blocked driver or socket can delay exit. No firmware changes.

Windows tray: close window hides it after tray ready; **Open**, **Pause**, **Resume**, **Exit** via tray menu. If tray cannot initialize, closing exits. Exit from the menu/window stops sync. Linux close exits. Startup checkbox registers/removes a per-user login entry, not a service and not system-wide. If vault locked at login, open app and unlock/retry. Startup option checks registered entry, not whether OS policy allows it to run.

## Tests

```powershell
python -m unittest discover -s tests/desktop -v
python -m unittest discover -s tests/companion -v
python -m unittest discover -s tests/backend -v
node --test tests/studio/model.test.mjs tests/studio/api.test.mjs tests/studio/artwork.test.mjs
```

Optional real Tk GUI test (fake worker and vault) on a graphical machine:

```powershell
$env:SVINKA_GUI_TEST = '1'
python -m unittest discover -s tests/desktop -v
Remove-Item Env:SVINKA_GUI_TEST
```

Linux headless CI: `SVINKA_GUI_TEST=1 xvfb-run -a python -m unittest discover -s tests/desktop -v`.

## Manual acceptance

1. Install Windows package using a standard user, launch without Python in PATH. First run prompts for settings; no startup entry by default.
2. Enter valid loopback origin and device token, save, start. Verify USB and server status, publish both artwork and primitive moods from Studio. Unplug/replug ESP32. Stop backend and verify cached behavior; restart backend.
3. Pause during a transfer; confirm the USB connection closes and the next resume verifies/reconciles the device. Confirm CLI can use the port while paused. Never run both simultaneously.
4. Close window, confirm tray remains; open from tray, pause/resume, then exit. Launch again, confirm no token re-entry and automatic sync. Start second desktop instance; it must not create another worker.
5. Enter invalid token, confirm authentication failure without token in logs. Replace with proper token. Check settings JSON has no raw token. Change origin, confirm new token required and old cache not reused.
6. From installed app, enable startup, sign out/in, verify tray starts and reconnects; disable startup, sign out/in, confirm no auto launch. Confirm uninstall removes login entry. Test Forget connection before uninstall if desired.
7. On Linux, build/install the tarball, test menu launch, keyring, USB, sync, minimize, close, login startup and uninstall. Verify actual Linux desktop support and dependencies.

## Optional interaction sharing

Starting with the updated companion, delivery receipts and physical boop reporting can be enabled independently in the settings while paused. Both default to disabled, including upgrade from schema 1. See [Scheduled surprises and sharing](interactions.md) for consent and operation.

## Remote boops and photos

Go to **Connection → Memories** to see the shared album. To receive short reactions, pause sync and enable **Allow short boops sent from Studio** in Settings. Save, then resume. See [Together](together.md) for privacy, compatibility and the touchscreen game.
