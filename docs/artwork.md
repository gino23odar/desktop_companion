# PR-11 — Artwork and frame animation

## Scope

A complete frame animation pack (SVP1), not layered sprites or arbitrary code execution. Browser imports PNG/JPEG/WebP still images (one at a time); animated containers are not supported as timelines. Source aspect ratio is preserved, with black padding and nearest-neighbor downscaling. 80×60 RGB332 images are expanded to RGB565 on the device, scaled 4× to 320×240. There is no per-frame alpha or independent sprite compositor. Text, including any Unicode font available in the source image editor, is baked into pixels. This is not a firmware Unicode text engine. Up to eight frames total, with at least one loop frame; optional last frame is the 1-second boop reaction. Frame interval 250–5000 ms; actual timing depends on serial/display/flash activity. Full-screen transfer at 10 MHz has a theoretical pixel-only lower bound around 123 ms; no guarantee of tear-free updates or a fixed frame rate. The renderer uses a 2560-byte reusable pixel strip buffer plus a small read buffer; no full-screen framebuffer.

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

Schema version 2 automatically migrates existing v1 databases in a transaction. Back up the database with the server stopped first. Existing mood catalog, active primitive definition and revision are preserved. Immutable artwork packs have unique IDs (1–24 lowercase ASCII letters/digits/underscore/hyphen), at most 128 packs. To edit artwork, save with a new ID. Deletion is forbidden for the active pack. Activation changes the same persistent revision used by primitive publications; duplicate activation is a no-op. Publishing a primitive, even the current fallback ID, switches off artwork. Old `/api/v1/active` returns the current primitive fallback and shared revision; `/api/v2/active` includes nullable `artwork: {id, pack}`. Upgrade server before the companion and Studio; new sync expects the v2 API. An old firmware without the artwork capability still receives primitive fallbacks. An old companion cannot deliver/clear artwork: use the updated companion with artwork-capable firmware.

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

## Studio

Visit `/studio/` then open Custom artwork workshop, or `/studio/artwork.html`. Authenticate with the admin token again on this separate page. Add frames (one at a time), reorder/remove, choose timing and optionally mark the last frame as boop. Save under an unused ID and explicitly publish. Export/import `.svp` or load a saved pack. Published preview is the first frame, not delivery confirmation. Return to the primitive editor and publish an existing mood to clear artwork on next successful sync. Tokens remain in memory only. No additional runtime dependencies. Browser test dependency remains Playwright.

## Sample artwork

`examples/artwork/sleepy_stars.svp` contains two sleeping loop frames and a third boop frame, interval 750 ms. Source PNGs are provided. This is original simple sample pixel art designed for this project, not a third-party sprite pack.

## Acceptance

- Run companion, backend, JS and native codec tests.
- Run both browser integration tests locally and in CI.
- Compile the integrated Arduino sketch and confirm capability.
- Validate normal moods, local artwork transfer, power-cycle persistence, custom and default boops.
- Publish artwork through Studio, then publish a primitive. Verify both on hardware.
- Interrupt USB during a transfer with an old artwork installed; confirm old artwork remains, reconnect and verify latest publication. Test lost network and cache restart.
- Test invalid/truncated/corrupt packs, duplicate publications, device-token restrictions, filesystem mount failure and 10-minute thermal/rendering stability.
- The backend is still local-only until production deployment. Do not expose it publicly.
