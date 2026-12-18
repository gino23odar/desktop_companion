# Scheduled surprises and optional interaction sharing

## What this adds

Svinka can change to a saved mood or artwork at a future time without Studio staying open. The backend executes each due occurrence once. A delivery receipt can confirm that the companion read back the published state from the physical ESP32. A boop inbox displays shared touchscreen touches while Studio is open.

There are no firmware or wire-protocol changes. The original USB protocol v1 and artwork format remain supported. Existing companions continue to receive scheduled publications; they need the updated companion to share receipts or boops. Build/install the new desktop distribution to enable sharing on the recipient PC.

## Schedule a surprise

1. Run the local backend or deploy the production backend as described in [deployment.md](deployment.md).
2. Open `/studio/`, create and save a primitive mood or artwork.
3. Open **Schedule surprises**, or go directly to `/studio/surprises.html` on the same origin.
4. Connect with the administrative token, select the kind and saved design, and pick a future time in your browser's local timezone. The timezone label is shown in the form. The browser converts the selection to an ISO timestamp with timezone; the backend stores UTC.
5. Press **Schedule surprise**. The list shows the pending item. Cancel it before its due time if needed. Refresh to reload the catalogs. A pending target cannot be deleted until its schedule is cancelled or executed.
6. At the chosen time (within normal polling/processing latency), the backend publishes the latest saved definition. Artwork packs remain immutable. Editing a primitive mood before its scheduled time changes what gets sent. Publishing an already-active identical selection does not increment the revision. If several items are overdue, they execute in due-time order, and the last one becomes active.

A running server is required for punctual execution. During a server outage, pending surprises are applied after startup, in order, in one transaction. If the recipient PC is offline, it retrieves the current published state once it reconnects; it does not replay intermediate missed moods. Choose one-time or recurring schedules, with at most 64 pending items and a first date up to 366 days ahead. The latest 100 completed/cancelled records are retained.

## Delivery and boops are recipient-controlled

In the updated desktop companion, pause synchronization before editing settings. The recipient can independently select **Share verified delivery with the sender** and **Share physical touchscreen boops with the sender**, save settings, and restart synchronization. Neither preference is enabled by default, including when upgrading existing settings. Explain the feature to the recipient; she can leave both disabled, and mood synchronization still works normally. To turn sharing off, pause, uncheck the preference(s), save and resume. Sharing must be agreed again before sending reports to a different server.

- Receipt: revision, original publication timestamp, and whether the actual mood/artwork was verified or only a primitive fallback was verified on a legacy device. The server records its receipt time. Receipts prove USB readback, not that a person is present or saw the picture. A previous receipt remains visible with its time until a newer publication changes the current state.
- Boop: only physical touchscreen events with the firmware `source: touch` field are eligible; the local companion sends a random event ID. No PC identifier, name, cursor position, keystroke, or personal data payload is sent. The server records receipt time and keeps the latest 100 events. The companion throttles to one touch per second, sends best-effort live events, and drops expired/disconnected events instead of maintaining a persistent backlog.

The sender sees new boops in the Studio inbox while the page is open (refreshes every ten seconds). The inbox does not send background push or email. An administrator can clear the inbox. Disabling sharing prevents future reports but does not delete earlier server records or backups. Delete unwanted historical data from backups according to your retention policy. A device token cannot read the inbox, schedule, or publish moods.

For development with the CLI, the equivalent options are explicit per run:

```powershell
python -m companion sync --share-delivery --share-boops
```

Without flags, CLI sharing is disabled. Existing servers that do not yet offer the reporting endpoints still synchronize moods normally.

## API and migration

| Method and path | Role | Behavior |
|---|---|---|
| GET `/api/v1/schedules` | admin | List pending and bounded history |
| POST `/api/v1/schedules` | admin | Create `{kind, target_id, publish_at}` |
| DELETE `/api/v1/schedules/{id}` | admin | Cancel pending item |
| GET `/api/v1/delivery` | admin | Current revision and matching receipt, if any |
| POST `/api/v1/delivery` | device | Record `{revision, published_at, status}` after verified readback |
| GET `/api/v1/boops` | admin | Latest shared touches |
| POST `/api/v1/boops` | device | Record `{event_id}` (32 lowercase hexadecimal characters) |
| DELETE `/api/v1/boops` | admin | Clear shared inbox |

Database schema 3 is applied transactionally on startup from schema 1 or 2. It retains existing mood, artwork and active publication state. Production backup/restore accepts valid schema 2 and 3 snapshots; restoration of schema 2 is upgraded on backend start. Back up the schema 2 database **before** upgrading. Rolling back to PR 13 requires its schema 2 backup; do not point the older backend at a schema 3 database. The new tables and optional reports are included in backups and should be treated as private data. The single-worker deployment constraint is unchanged. Scheduler order, cancellation, and publication revision changes are protected by SQLite transactions.

## Verification

```powershell
python -m unittest discover -s tests/backend -v
python -m unittest discover -s tests/deployment -v
python -m unittest discover -s tests/companion -v
python -m unittest discover -s tests/desktop -v
node --test tests/studio/*.test.mjs
python -m playwright install chromium
python -m unittest discover -s tests/studio -p 'test_browser*.py' -v
```

For a physical acceptance test, first verify sharing is disabled after upgrading, then publish a mood and enable receipt sharing with the recipient's consent. Verify that only a successfully read-back state creates a receipt, touch the screen with boop sharing enabled, disable the preference and confirm subsequent touches remain local. Schedule a mood, shut down Studio, and verify that it appears on the device after the scheduled time. Disconnect USB or internet, schedule another mood, reconnect, and verify the latest state is recovered. Do not expose credentials in screenshots or logs.

## Temporary designs, love notes and recurring dates

Back up the SQLite file first. The updated backend migrates versions 1–3 to schema 4 on startup. Deploy the updated server and Studio together. The existing companion and firmware continue to work.

Open **Surprises** and choose a saved mood or artwork. Select a duration to send it immediately or schedule it. For a temporary mood, enter up to 24 printable ASCII characters to override its message without editing the catalog. **Restore now** ends a temporary design early. A second temporary design keeps the original return snapshot. A permanent publication cancels the return. Expiration runs on the server. A disconnected display may keep the last design until it reconnects.

The first date uses the browser's time zone. Choose once, daily, weekly or yearly. Repeats use a fixed UTC time, so a local daylight-saving change can shift the display time. February 29 repeats on leap years. After downtime, each rule catches up at most once in order of its latest due occurrence. Expired temporary windows are skipped. Cancel the pending rule to stop all future runs.

## Tap to reveal

Choose one to eight rewards and one to five taps. The companion must have physical boop sharing enabled and be online. Count taps at least one second apart within 15 seconds. On success the backend randomly publishes one of the selected designs for the reward duration. The same duration is the cooldown. Duplicate event IDs in the inbox never advance the counter. Disabling the challenge prevents new rewards. Use **Restore now** to end an active reward.

Administrator endpoints are `POST/DELETE /api/v1/temporary`, `GET /api/v1/personal`, and `PUT/DELETE /api/v1/challenge`. Existing schedule requests accept optional `repeat`, `duration` in seconds, and `note` fields. Pending schedules and their notes, rewards and temporary snapshots are stored in SQLite and backups. No additional touch data is requested.
