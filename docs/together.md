# Together

Update the backend and install the matching Companion. Sign into Studio → **Shared memories and remote boops** on the sender's PC. On the recipient PC, use the normal device pairing flow. An administrative token belongs only on the sender's devices.

## Send a boop

1. On her PC, choose **Pause → Settings → Allow short boops sent from Studio → Save settings → Start / Resume** if she wants incoming reactions. This starts off on upgrades and on pairing. It is independent of sharing physical touches or delivery receipts.
2. In Studio press **Send a boop**. With the device online, Companion checks about every three seconds and uses the existing USB boop command for a one-second reaction. The current design returns automatically. It does not report a touch back to you.
3. Turn the option off the same way to stop incoming reactions. Sharing physical boops can remain off throughout.

This feature assumes one server worker and one desk buddy. A pending boop expires after 15 seconds. A new one replaces it, with a five-second sending cooldown. The first connected, opted-in device to claim it consumes it. It may be missed during a game, a restart, a USB or network failure. A successful send only confirms server acceptance. Boops are never stored in backups.

## Share a photo

- Choose a PNG, JPEG or WebP up to 5 MiB and 4096 × 4096. Review the optional caption and pixel preview. The browser sends only the 80 × 60 RGB332 artwork and a new lowercase artwork ID. The original file, location tags and camera metadata stay on your computer. The pixel image itself may still be private.
- **Share photo** adds a saved artwork and explicitly shares it with **every device credential** for this server. Existing private artwork stays private unless published. Memories count toward the 128-pack limit. Give a revised photo a fresh ID.
- She can open **Connection → Memories** on Companion to browse on her PC, even with the ESP32 unplugged. The viewer loads on demand. Use Refresh after changes. **Show on Svinka** publishes the selected photo to the display. Like any saved artwork, a memory can also be scheduled.
- **Stop sharing** hides it from future album requests. To remove it completely, also publish a different design, remove any schedules or rewards that depend on it, and delete the saved pack in the animation editor. Previously viewed copies, offline display caches and backups may persist. Keep backups private. The server creates an empty sharing table for databases without one and includes album membership in future backups.

## Catch a Heart

Boops and photos work with existing artwork firmware 0.6.0. For the game, upload **firmware/buddy/buddy.ino** version 0.7.0 from the same checkout using your existing ESP32 board configuration and libraries. Pause Companion and close the serial monitor before uploading. Verify the normal face and touch reaction first.

Hold anywhere on the screen for 2½ seconds. The initial press shows the normal boop. When prompted, lift your finger. Wait for green and **TAP NOW!**, then tap once. The reaction time appears in milliseconds. An early tap or a four-second timeout ends the round. The current design returns after the result. A stuck hold cancels automatically. No coordinates, score or game touches leave the board. Short physical boops now report on release, so a long hold does not count toward tap rewards.

For a hardware check, test an early tap, timeout and successful catch on both a mood and an artwork. Publish a different design mid-game and verify that it appears at the end. Check that long presses never add a shared boop and that reception stops when disabled.
