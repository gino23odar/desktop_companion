# Pocket Studio

Visit **Phone dashboard** from Studio, or open `/studio/phone/` on your HTTPS host. To install, use your browser's Install or Add to Home Screen action where available. A phone cannot reach your PC through 127.0.0.1. Test locally in a desktop browser first.

1. Enter the admin token on your own phone. Keep this credential in your password manager. The recipient PC uses Companion pairing instead.
2. Pick a saved design. Tap ☆ to remember its ID on that browser. **Tapping a favorite publishes immediately**, independently of a note or schedule in the form.
3. Use the form to publish or schedule in your phone's local time. On a server with temporary surprises, choosing a mood also offers a five-minute love note. Keep it to 24 printable ASCII characters. Manage repeats, cancellations and early restore in Surprises.
4. Check the published preview and revision. The preview shows the first frame for artwork. A verified receipt requires the recipient to enable delivery sharing. A fallback receipt means the device displayed the ordinary mood.
5. Enable optional alerts on supported browsers. With touch sharing enabled in Companion, new shared touches appear on the visible dashboard on the next refresh (about 12 seconds). Alerts stop on disconnect or reload. This does not use background push. The inbox remains available when phone notifications are blocked.

Disconnect before leaving a shared phone. Favorites save design IDs in local storage. Remove them with the star or clear site data. The app does not save your admin token, API responses, notes or photos. The service worker only caches the public interface. A connection is required to sign in or send. After an interrupted request, check the current revision or schedule before retrying.
