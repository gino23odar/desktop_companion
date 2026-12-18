# Artwork and frame animation

## Scope

Studio edits SVP1 packs in the browser and can import still images, animated GIFs and existing packs. Source aspect ratio is preserved, with black padding and nearest-neighbor downscaling. 80×60 RGB332 images are expanded to RGB565 on the device, scaled 4× to 320×240. There is no per-frame alpha or independent sprite compositor. Text, including any Unicode font available in the source image editor, is baked into pixels. This is not a firmware Unicode text engine. Up to eight frames total, with at least one loop frame; optional last frame is the 1-second boop reaction. Frame interval 250–5000 ms; actual timing depends on serial/display/flash activity. Full-screen transfer at 10 MHz has a theoretical pixel-only lower bound around 123 ms; no guarantee of tear-free updates or a fixed frame rate. The renderer uses a 2560-byte reusable pixel strip buffer plus a small read buffer; no full-screen framebuffer.

## SVP1 binary format

| Offset | Width | Value |
|---|---|---|
| 0 | 4 | ASCII SVP1 |
| 4 | 1 | total frames 1–8 |
| 5 | 1 | boop flag 0 or 1 (if 1, count >= 2) |
| 6 | 2 | unsigned little-endian frame duration in ms |
| 8 | 4800 × count | Row-major RGB332 pixels, top-left origin |
| 8 + 4800 × count | 4 | CRC32/IEEE of all preceding bytes, little-endian |

RGB332 byte: RRRGGGBB; RGB565 expansion uses integer scaling (R*31/7, G*63/7, B*31/3). Maximum file length 38,412 bytes. The maximum canonical base64 representation is 51,216 characters. Browser, Python and C++ validate the same layout. CRC32 detects accidental damage; CRC32+length is used for device comparison, not as a cryptographic identity or authentication mechanism. A deliberately colliding payload is not addressed by this format. HTTPS and scoped API credentials remain the transport/authentication controls.

## Backend

The backend migrates older catalogs on startup. The animation editor uses the existing artwork API and needs no schema change. Back up the database with the server stopped first. Existing mood catalog, active primitive definition and revision are preserved. Immutable artwork packs have unique IDs (1–24 lowercase ASCII letters/digits/underscore/hyphen), at most 128 packs. To edit artwork, save with a new ID. Deletion is forbidden for the active pack. Activation changes the same persistent revision used by primitive publications; duplicate activation is a no-op. Publishing a primitive, even the current fallback ID, switches off artwork. Old `/api/v1/active` returns the current primitive fallback and shared revision; `/api/v2/active` includes nullable `artwork: {id, pack}`. Upgrade server before the companion and Studio; new sync expects the v2 API. An old firmware without the artwork capability still receives primitive fallbacks. An old companion cannot deliver/clear artwork: use the updated companion with artwork-capable firmware.

| Method | Path | Credential |
|---|---|---|
| GET | /api/v1/artworks | admin |
| POST | /api/v1/artworks | admin |
| GET | /api/v1/artworks/{id} | admin |
| DELETE | /api/v1/artworks/{id} | admin |
| GET | /api/v2/active | admin or device |
| PUT | /api/v2/active/artwork | admin |
| PUT | /api/v1/active | admin (primitive activation clears artwork) |

POST body `{"id":"sleepy_stars","pack":"<canonical base64>"}`; artwork activation body `{"artwork_id":"sleepy_stars"}`. Device never receives catalog write permission. POST body limited to 51,472 bytes, HTTP response limited by companion to 64 KiB, cache to 66 KiB. Artwork is inlined in the v2 publication (even when unchanged); conditional downloads and content-addressed assets are future optimizations.

## USB

| Request type | Additional fields | Successful reply |
|---|---|---|
| art_status | — | ack + available, present, size, crc32 |
| art_begin | size, crc32 | ack; starts/restarts staging |
| art_chunk | offset, data (hex, <= 200 bytes decoded) | ack |
| art_commit | — | ack after complete validated file rename |
| art_abort | — | ack; discard staging |
| art_clear | — | ack; remove active pack |
| art_init | confirm = FORMAT_ARTWORK_FS | ack; explicit provisioning only if unavailable |

All commands use existing NDJSON and request correlation. Worst-case chunk requests fit the 511-byte payload limit. Transfers are sequential and synchronous, so a large pack may take many seconds and delay polls. The existing pack is kept during staging. Successful commit relies on LittleFS same-filesystem atomic rename over an existing regular file; power-loss behavior must be verified on hardware. If rename fails, the old file is not explicitly deleted. If a request times out, reconnect/readback before replay; a failed partial upload restarts from byte zero. Incomplete staging is discarded at boot or new begin. Only the active pack is persisted on the ESP32; no on-device catalog. The companion retains the latest validated publication in the existing origin-scoped JSON cache; v1 cache is read as a primitive publication and v2 cache stores artwork. Data directory stays ignored. Primitive mood is still stored by existing NVS logic.

## Animation editor

Open **Animation editor** from the mood studio or go to `/studio/artwork.html`. Try the editable **Cloud Nap** sample first. It has four loop frames with a 550 ms interval and a fifth frame that reacts to a touch. Edits stay in this tab until you export or save them. You can edit, import, preview and export without entering a token.

1. Select a thumbnail to edit. **Play loop** animates the device preview while the drawing canvas stays on your selection. With playback off, both show the selected frame. **Boop** previews the reserved reaction for one second.
2. Use a mouse, pen or touch to draw. **Fill** replaces a connected area of the same color. **Pick color** copies a pixel into the pencil. The eraser, **Clear frame**, **New pack** and **+ Frame** use the background color. Enable **Pixel grid** for precise work. Undo and redo cover the last 40 drawing, caption, timing and frame edits. The shortcuts are Ctrl/Cmd+Z and Ctrl/Cmd+Shift+Z.
3. Type a caption, choose Sans, Serif or Mono and a position, then **Add text**. Studio measures ink bounds and scales down to fit. It rejects captions that would need a size below 6 px. Text becomes pixels, so use undo to change it. **Apply to all frames** includes the boop frame. Font and glyph availability depend on the editing computer.
4. Duplicate, move or remove frames using the timeline. The last frame can be reserved for boops. New loop frames go before it. Uncheck the option to move the reaction into the loop. One loop frame must remain and the total limit is eight. All loop frames share one interval of 250–5000 ms.
5. Use **Export .svp** for a local copy. To save remotely, connect with the admin token, enter a pack ID, optionally enter a collection and select **Save new pack**. A collection is an ID prefix. For example, collection `bedtime` and name `stars` yield `bedtime__stars`. The full ID is limited to 24 characters. Existing IDs with a double underscore also appear in the matching group. Choose a new ID to save edits to an existing pack.
6. Choose **Publish saved pack** and confirm, or schedule the saved ID under **Surprises**. The published preview shows the first frame of the server snapshot. Check Companion for USB delivery. Publish a primitive mood from the mood editor to switch out of artwork mode. Active and scheduled packs are protected from deletion.

## Imports and limits

- **Add image** accepts PNG, JPEG or WebP up to 5 MiB and 4096 × 4096. It replaces the untouched example or a fresh blank canvas and otherwise appends a loop frame. Transparency and padding use black.
- **Open GIF** replaces the timeline after confirmation. The browser needs WebCodecs `ImageDecoder` with GIF support. Use HTTPS or a loopback development server. On unsupported browsers use individual stills or an SVP1 pack. No source files are uploaded.
- GIF limits are 5 MiB, 1024 × 1024, 120 source frames and 16,777,216 total canvas pixels across source frames. Up to eight source frames are kept in order. Longer GIFs are sampled at eight equal time intervals. The proposed uniform interval uses the total duration divided by the selected frame count and clamped to the firmware range. Missing or zero frame delays use 100 ms. Exact variable timing and loop counts are lost.
- **Open .svp** validates the header, byte count, timing and checksum before replacing the timeline. Importing a file starts a new draft. Export important edits before navigating away or disconnecting.

## Sample artwork

[Cloud-Nap.svp](../examples/artwork/Cloud-Nap.svp) is the editable starter in Studio. It has four sleeping frames and a touch reaction. To preview it over USB, pause desktop synchronization, then run the following from the repository root.

```powershell
python -m companion art-load examples/artwork/Cloud-Nap.svp
```

Tap the screen to wake Svinka. Resuming synchronization restores the active server publication. To keep Cloud Nap, save and publish it in Studio.

`examples/artwork/sleepy_stars.svp` contains two sleeping loop frames and a third boop frame, interval 750 ms. Source PNGs are provided. This is original simple sample pixel art designed for this project, not a third-party sprite pack.

## Acceptance

- Run companion, backend, JS and native codec tests.
- Run `node --test tests/studio/*.test.mjs` and `python -m unittest discover -s tests/studio -p "test_browser*.py" -v` with Playwright Chromium installed.
- Compile the integrated Arduino sketch and confirm capability.
- Validate normal moods, local artwork transfer, power-cycle persistence, custom and default boops.
- Publish artwork through Studio, then publish a primitive. Verify both on hardware.
- Interrupt USB during a transfer with an old artwork installed; confirm old artwork remains, reconnect and verify latest publication. Test lost network and cache restart.
- Test invalid/truncated/corrupt packs, duplicate publications, device-token restrictions, filesystem mount failure and 10-minute thermal/rendering stability.
- Use the [production deployment guide](deployment.md) before connecting from another PC.
