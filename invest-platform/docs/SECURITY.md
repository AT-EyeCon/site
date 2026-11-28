# Security considerations

**Default posture:** single user, bound to 127.0.0.1, no auth needed because nothing outside the
computer can reach it.

Before exposing it beyond localhost:
1. Set `APP_TOKEN` (long random string). All `/api/*` routes except `/api/health` then require it
   (header or same-site cookie, compared in constant time).
2. Prefer Cloudflare Tunnel + Cloudflare Access (SSO login) in front, over opening a port.
3. Serve over HTTPS only (the token cookie gets `Secure` on HTTPS).

Built in:
- Content-Security-Policy `default-src 'self'` (no inline script or style; tested by the browser suite),
  `frame-ancestors 'none'`, `nosniff`, `no-referrer`. Exported HTML reports get a stricter CSP
  (no scripts at all).
- All dynamic text in the UI and in HTML exports is escaped; the export renderer only emits http(s) links
  (tested with a `<script>` and `javascript:` payload).
- Tickers validated against `^[A-Z0-9.\-^=]{1,12}$` before any URL is built.
- CSV upload capped at 1 MB; rows parsed, never evaluated.
- Settings endpoint accepts a fixed allow-list of keys with type and range checks; API keys come only
  from the environment and are never returned (only set / not set).
- SQL uses parameters everywhere.
- AI output is display-only text: never executed, never turned into orders.

Known gaps: no rate limiting; no audit log; SQLite file is unencrypted (keep it on an encrypted disk);
the optional v0.7.1 engine is unsupported upstream (pinned commit; review before upgrades).
