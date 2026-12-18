
# Desktop Buddy

An interactive, customizable ESP32-powered desktop
companion with a touchscreen and remotely
publishable moods.

[Connect two PCs over HTTPS](docs/hosting.md) | [Build and test a release candidate](docs/release.md)

## Project vision

desk_buddy is a USB-powered desk pet whose expressions,
animations and messages can be updated remotely.

The device connects to an internet-enabled computer
through USB. A companion application will relay
updates from a remote backend.

New compatible moods should be publishable without
reflashing the firmware.

## Current status

Firmware version: 0.6.0

Protocol version: 1

### Implemented

- ESP32 hardware initialization
- ILI9341 display rendering
- XPT2046 touchscreen input
- USB JSON communication protocol
- Device identification and heartbeat commands
- Remote and physical boop interactions
- Structured touchscreen events
- Data-driven mood definitions
- Configurable facial expressions
- Configurable backgrounds and captions
- Character renderer
- Mood validation
- Temporary reactions that preserve active moods
- Configurable animation engine
- Automatic blinking and ear movement
- Animated decorative accessories
- Partial screen rendering
- Non-blocking animation timing
- Native C++ animation tests
- Automated firmware compilation and testing
- Persistent mood storage using ESP32 NVS
- Automatic mood restoration after power cycles
- Persistent animation settings
- Duplicate flash write prevention
- Versioned storage records
- Recovery from invalid storage records
- Reset mood command
- Native C++ storage regression tests
- Cross-platform Python desktop companion
- Automatic USB device discovery
- Device identification and handshake
- Request-response correlation
- Structured device event handling
- Command timeouts and error reporting
- Automatic USB reconnection
- CLI for device control
- Reusable JSON mood definitions
- Automated Python regression tests
- Windows and Linux continuous integration
- FastAPI REST backend
- Persistent SQLite mood catalog
- Strict firmware-compatible mood validation
- Separate administrative and device credentials
- Explicit mood publication
- Transactional revision tracking
- Persistent published mood snapshots
- Interactive Swagger API documentation
- Automated backend regression tests
- Authenticated remote mood synchronization
- Persistent offline publication cache
- Automatic USB reconnection and recovery
- Backend connectivity monitoring and retry backoff
- Device-state reconciliation
- Duplicate mood delivery prevention
- USB acknowledgment and readback verification
- End-to-end backend integration testing
- Responsive visual mood editor (Svinka Studio)
- Firmware-style animated Canvas preview
- Mood catalog management
- Interactive appearance and animation controls
- Local boop reaction preview
- Explicit mood saving and publication
- Administrative authentication
- Frontend and browser integration tests
- 3D-printed enclosure
- Custom artwork and frame-based animations
- Browser-based artwork workshop
- Importable and exportable SVP1 artwork packs
- Custom touchscreen reactions
- Desktop distribution (Windows and Linux)
- Production deployment configuration (Docker Compose and HTTPS)
- Persistent LittleFS artwork storage
- Validated chunked USB artwork transfers
- Artwork synchronization and offline recovery
- Backward-compatible primitive mood rendering
- One-time scheduled moods and artwork
- Optional delivery receipts and physical touchscreen boop inbox

## Hardware

See [Hardware configuration](docs/hardware.md).

## Development setup

1. Install Arduino IDE 2.
2. Install ESP32 by Espressif Systems.
3. Install the required Arduino libraries:
   - Adafruit GFX Library
   - Adafruit ILI9341
   - XPT2046_Touchscreen
4. Open firmware/buddy/buddy.ino.
5. Select ESP32 Dev Module.
6. Select the appropriate serial port.
7. Compile and upload.

Open Serial Monitor at 115200 baud.

## USB communication

Svinka communicates using newline-delimited JSON
over USB serial at 115200 baud.

Example command:

    {"type":"ping"}

Expected response:

    {"type":"pong"}

See the [protocol documentation](docs/protocol.md)
for supported commands, events and error responses.

## Testing

See [Hardware testing](docs/testing.md).

## Architecture

The project will be divided into four main components:

- Firmware: Character rendering and interaction.
- Companion: USB and internet communication.
- Backend: Mood storage and synchronization.
- Studio: Visual mood creation and publishing.

These components will be introduced incrementally.

## Custom moods

The character's appearance can be updated over
USB without reflashing the firmware.

Use set_mood to send a complete mood definition.

Use get_mood to retrieve the current selection.

## Desktop companion

The desktop companion allows the desk buddy
to be controlled from a computer over USB.

### Windows setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1

python -m pip install -r companion/requirements.txt
```

### Linux setup

```bash
python3 -m venv .venv
source .venv/bin/activate

python -m pip install -r companion/requirements.txt
```

### Example commands

```bash
python -m companion ports
python -m companion hello
python -m companion info
python -m companion set-mood moods/sleepy.json
python -m companion watch
```

### Tests

```bash
python -m unittest discover -s tests/companion -v
```

See [Desktop companion documentation](docs/companion.md)
for additional information.

See [Mood definitions](docs/moods.md) for the
supported fields and values.

See [Animation engine](docs/animations.md)
for animation settings and testing instructions.

See [Persistent storage](docs/storage.md)
for storage behavior and recovery details.

## Backend

The backend provides authenticated mood management
and publication endpoints for the desk buddy.

### Installation

```powershell
python -m pip install -r backend/requirements-dev.txt
```

### Configuration

Generate separate administrative and device tokens.

```powershell
$env:BUDDY_ADMIN_TOKEN = (python -c "import secrets; print(secrets.token_urlsafe(32))")

$env:BUDDY_DEVICE_TOKEN = (python -c "import secrets; print(secrets.token_urlsafe(32))")
```

### Run the local server

```powershell
python -m uvicorn backend.app:create_app --factory --host 127.0.0.1 --port 8000
```

Interactive documentation:

http://127.0.0.1:8000/docs

### Tests

```powershell
python -m unittest discover -s tests/backend -v
```

See [Backend documentation](docs/backend.md)
for API endpoints, authentication and database behavior.

## Remote synchronization

The desktop companion periodically retrieves the published
mood from the backend and synchronizes it with the ESP32.

### Windows

Configure the backend URL and the existing device token.

```powershell
$env:BUDDY_API_URL = "http://127.0.0.1:8000"
```

Start synchronization:

```powershell
python -m companion sync
```

The companion supports offline caching, automatic
reconnection and physical device-state reconciliation.

See [Synchronization documentation](docs/sync.md).

## Svinka Studio

Start the backend following the instructions
in [Backend documentation](docs/backend.md).

Open:

http://127.0.0.1:8000/studio/

Authenticate with the administrative token to create,
edit, preview, save and publish moods.

Start physical device synchronization:

```powershell
python -m companion sync
```

See [Studio documentation](docs/studio.md)
for configuration and testing instructions.

## Svinka Companion Desktop

The desktop companion provides a graphical interface for configuring and synchronizing Svinka without requiring manual command-line interaction.

### Features

- Persistent connection settings.
- Native operating-system credential storage.
- Automatic USB discovery and reconnection.
- Primitive mood and custom artwork synchronization.
- Offline publication caching.
- Windows system tray integration.
- Optional automatic startup at login.
- Connection diagnostics and rotating application logs.
- Windows installer and Linux distribution package.

### Development

Install the desktop dependencies and launch the application:

`python -m pip install -r companion/desktop/requirements.txt`

`python -m companion.desktop`

Standalone distribution packages are generated by the Desktop companion CI workflow.

See [Desktop Companion Documentation](docs/desktop.md) for configuration, installation, packaging and troubleshooting instructions.

## Production deployment

See [Secure internet deployment](docs/deployment.md) for HTTPS setup, token management, persistent storage, backup and restore, and cross-PC synchronization. This repository includes deployment configuration; a running public server still needs to be provisioned.


## Scheduled surprises and interaction sharing

See [Scheduled surprises](docs/interactions.md) for remote scheduling, delivery receipts and recipient-controlled boop sharing.
