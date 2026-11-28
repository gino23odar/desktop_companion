# PR-11 firmware integration — artwork support

The archive includes three new firmware source files and a native codec test. It deliberately does **not** replace `buddy.ino` or `SerialProtocol.cpp/.h`: the exact current repository versions were unavailable. Integrate the following hooks in your current sketch, preserving unrelated PR-06 rendering fixes. Compile and upload before claiming firmware completion.

## 1. Files and prerequisites

Place `ArtworkFormat.h`, `ArtworkPlayer.h`, and `ArtworkPlayer.cpp` in `firmware/buddy/`. They use the existing Adafruit ILI9341/GFX and ArduinoJson 7 libraries plus `LittleFS.h`, included in the Arduino ESP32 board package. Keep your existing board and partition scheme; check that it provides a filesystem partition (normally labelled `spiffs` on the default ESP32 partition scheme). Do not enable Erase All Flash Before Sketch Upload, and do not change partitions just to resolve a mount failure. Back up your device's base mood and artwork first. LittleFS mounting is deliberately non-destructive during boot.

## 2. Serial protocol integration

In `firmware/buddy/SerialProtocol.h`, change the firmware version to `0.6.0`. Keep protocol version `1` because the previous commands and reply shapes are preserved and artwork is capability-negotiated.

In `SerialProtocol.cpp`, add `#include "ArtworkPlayer.h"`. Locate the existing `processCommand` handler after complete JSON, root, request ID and `type` validation, but before the built-in command dispatch or `unknown_command` response. With the existing parsed `JsonDocument request`, add:

```cpp
JsonDocument artResponse;
JsonObject artObject = artResponse.to<JsonObject>();
if (ArtworkPlayer::handle(request.as<JsonObjectConst>(), artObject)) {
    // The earlier request-ID validation must already have succeeded.
    // Null or absent request IDs are omitted, matching protocol v1.
    if (!request["request_id"].isNull()) {
        artObject["request_id"] = request["request_id"].as<uint32_t>();
    }
    serializeJson(artResponse, Serial);
    Serial.println();
    return;
}
```

If your dispatcher uses a differently named request object, substitute its actual name. If it is already a `JsonObjectConst`, pass it directly rather than calling `.as<JsonObjectConst>()`. You may reuse your existing `sendResponse` helper if it serializes the document and adds one LF. **Do not** dispatch artwork before request-ID validation or send an extra acknowledgment. The new commands generate their own `ack` or `error` response, but the original serial dispatcher owns correlation.

In the existing `hello` reply, add the integer capability field:

```cpp
response["artwork"] = 1;
```

Use the actual response variable name. Only advertise capability after the new handler and display hooks are integrated. Existing `hello` responses remain backward compatible.

## 3. Main sketch integration

Add to `buddy.ino`:

```cpp
#include "ArtworkPlayer.h"
```

At the start of the existing `showActiveMood()` function, before drawing the normal base mood, add:

```cpp
if (ArtworkPlayer::show()) return;
```

Keep all of the original primitive renderer and animation-reset code after this guard. A missing/corrupt/unreadable pack falls back to the existing character. Insert a callback *after* the definition of `showActiveMood()` and before `setup()`:

```cpp
void redrawArtworkIfIdle() {
    if (!booping) showActiveMood();
}
```

If the existing function is inside an anonymous namespace, place the callback in that same namespace. In `setup()`, after TFT initialization and restoration of the base mood, before the first `showActiveMood()` call, insert:

```cpp
ArtworkPlayer::begin(tft, redrawArtworkIfIdle);
```

In `updateAnimation()`, keep the existing `if (booping) return;` (or equivalent guard). Immediately afterward add:

```cpp
if (ArtworkPlayer::active()) {
    ArtworkPlayer::tick();
    return;
}
```

In `startBoop()`, preserve the existing timer, `booping` flag, reaction mood and touch-event logic. Replace only the existing full-screen reaction draw (for example `renderer.render(reaction, AnimationFrame{});`) with:

```cpp
if (!ArtworkPlayer::showBoop()) {
    renderer.render(reaction, AnimationFrame{});
}
```

Use your actual existing reaction/render call verbatim inside the guard. `updateInteraction()` must still call `showActiveMood()` after the 1-second boop ends, so the artwork restarts at frame zero. Keep serial and touch polling and the existing loop delay.

`get_mood` and `set_mood` continue to read/write the stored primitive fallback. They do not silently remove artwork; use `art_clear` or publish a primitive through the updated companion to switch modes. The renderer never uses `set_mood` to change artwork metadata.

## 4. Compile, upload, provision

Push the firmware changes to your feature branch, fetch it on Pop!_OS, close any Serial Monitor, and compile/upload with Arduino IDE as in PR-06. Keep the default USB baud and existing pins. Windows does not need Arduino IDE.

Reconnect to Windows, stop `sync` and `watch`, and run:

```powershell
python -m companion hello
python -m companion art-status
```

Expected: `hello` reports `firmware: 0.6.0`, `protocol: 1`, `artwork: 1`. `art-status` reports `available`, `present`, `size` and `crc32`.

If and only if `available` is false, check that your selected board partition scheme includes the expected filesystem. If you have confirmed it and intentionally want to initialize the artwork filesystem, use:

```powershell
python -m companion art-init --confirm-format
python -m companion art-status
```

**Warning:** the explicit initialization command can format the LittleFS partition if it cannot mount. It destroys data in that partition (not the separate Preferences/NVS partition under the existing partition scheme). Do not use it on a filesystem containing artwork you need to recover. Never make formatting automatic on boot.

Verify a local transfer before using network sync:

```powershell
python -m companion art-load examples/artwork/sleepy_stars.svp
python -m companion art-status
python -m companion boop
```

Two sleeping frames loop; a third frame is the optional custom boop. Power cycle with the companion stopped and verify persistence. Then switch back:

```powershell
python -m companion art-clear
python -m companion get-mood
```

If the new commands fail, do not erase the whole flash. Check `hello`, firmware build output, filesystem status and exact dispatcher insertion first. Uploading old firmware retains protocol compatibility but cannot render packs. Use the original primitive mood or clear artwork before a downgrade.
