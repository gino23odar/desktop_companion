# Svinka Companion Desktop — PR-12

## Scope and platform decisions

The desktop app wraps PR-11's existing `ArtworkSynchronizer`. It does not start a backend, change API endpoints, install drivers, flash firmware, or modify the enclosure. It uses the same protocol, discovery, artwork and fallback behavior. It must have an existing configured server and its **device** token; internet hosting uses [secure deployment](deployment.md). Windows has a Tk settings/status window and pystray Win32 tray; Linux uses a visible Tk window (no Linux tray in this release). Startup at login is opt-in and available only in packaged builds. Installing the app never registers autostart by itself. Pause is for the current process, not a persistent setting: a later launch resumes synchronization using saved credentials. Exit closes USB and stops the app until it is launched again.

## Source run — Windows PowerShell

From repo root after merging PR-11 and creating `feature/pr-12-desktop-distribution`, copy the archive contents into the repository. Stop any CLI companion (`Ctrl+C`) and Arduino Serial Monitor. Keep the existing backend running. Activate your existing `.venv`, install the desktop-only dependencies, then launch:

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

In the app, enter `http://127.0.0.1:8000`, paste the device token, leave USB discovery `auto`, and click **Save settings**, then **Start / Resume**. Clear the clipboard (`Set-Clipboard -Value ' '`). Select `port` and enter `COM5` if auto discovery is ambiguous (use the currently assigned port). Alternatively select `serial` for a known CP210x USB serial number. Open Studio at `http://127.0.0.1:8000/studio/` or `/studio/artwork.html` and authenticate there separately using the admin token. Publish a mood or artwork. The app status reports desired revision and last verified readback, not live video or a guarantee of current display state.

You cannot point another PC at this loopback address to reach your own computer. It points to the recipient's own computer. Do not expose the local HTTP service or weaken transport validation; Follow [secure deployment](deployment.md) to supply a reachable HTTPS origin.

## Build Windows installer

Use 64-bit Windows, Python 3.12, a clean venv and Inno Setup 6 installed. Install the build dependencies:

```powershell
python -m pip install -r companion/desktop/requirements-build.txt
.\packaging\windows\build.ps1
```

Expected output: `dist/installer/SvinkaCompanion-Setup.exe`. The script builds a PyInstaller one-directory windowed app, checks the frozen dependency imports, then compiles the installer. Run the installer, launch the Start Menu entry, configure as above. Installation is per-user and does not require administrator privileges. Exit any previous instance before upgrading/uninstalling. The unsigned installer/executable may prompt Windows SmartScreen; do not bypass security controls blindly. Verify the source and CI provenance before trusting it. Code signing and automatic updates are outside this PR. No Python installation is needed on the recipient's PC after installation.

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

Actual environment results: 19 desktop tests (including Tk with Xvfb), 67 companion tests, 40 backend tests, 20 JS tests passed = 146. Python 3.13.5 Linux; Node 22.16.0. Syntax checks for Python and Linux shell scripts. Test vault is fake; no new physical ESP32 or browser test, no native Windows registry/tray test, no actual installer/frozen build in this environment (dependencies and Windows unavailable). The build workflows and native integration require CI and physical tests.

## Manual acceptance

1. Install Windows package using a standard user, launch without Python in PATH. First run prompts for settings; no startup entry by default.
2. Enter valid loopback origin and device token, save, start. Verify USB and server status, publish both artwork and primitive moods from Studio. Unplug/replug ESP32. Stop backend and verify cached behavior; restart backend.
3. Pause during a transfer; confirm the USB connection closes and the next resume verifies/reconciles the device. Confirm CLI can use the port while paused. Never run both simultaneously.
4. Close window, confirm tray remains; open from tray, pause/resume, then exit. Launch again, confirm no token re-entry and automatic sync. Start second desktop instance; it must not create another worker.
5. Enter invalid token, confirm authentication failure without token in logs. Replace with proper token. Check settings JSON has no raw token. Change origin, confirm new token required and old cache not reused.
6. From installed app, enable startup, sign out/in, verify tray starts and reconnects; disable startup, sign out/in, confirm no auto launch. Confirm uninstall removes login entry. Test Forget connection before uninstall if desired.
7. On Linux, build/install the tarball, test menu launch, keyring, USB, sync, minimize, close, login startup and uninstall. Verify actual Linux desktop support and dependencies.

## README / gitignore manual edits

Add a README section linking `docs/desktop.md`, with `python -m companion.desktop` as the developer launch command, and GitHub Actions artifact instructions. List Windows installer, Linux tarball, OS credential storage, optional startup and tray as implemented subject to platform validation. Keep internet deployment and interactive features planned.

Append if not already ignored (preserve existing rules):

```gitignore
/build/
/dist/
/SvinkaCompanion.spec
```

Do not commit executables, settings, tokens, local logs, cache or virtual environments. Packaging source and docs are committed; output binaries are CI artifacts.


## Optional interaction sharing

Starting with the updated companion, delivery receipts and physical boop reporting can be enabled independently in the settings while paused. Both default to disabled, including upgrade from schema 1. See [Scheduled surprises and sharing](interactions.md) for consent and operation.
