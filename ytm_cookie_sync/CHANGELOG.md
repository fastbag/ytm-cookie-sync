# Changelog

## 0.3.2
- Fix a stuck sign-in window when Chromium is closed directly: release the remaining Xvfb/x11vnc processes and the sign-in lock so the window can be reopened without restarting the app. Closing alone does not force a cookie update. Thanks to [SalikLP](https://github.com/SalikLP) for inspiring this fix in their [fork](https://github.com/SalikLP/ytm-cookie-sync).
- Add offline login-window lifecycle regression tests; preserve the existing sign-in, configuration and security behavior.
- DE: Direkt geschlossenes Anmeldefenster kann ohne App-Neustart wieder geöffnet werden; keine erzwungene Cookie-Übertragung beim bloßen Schließen. Vielen Dank an [SalikLP](https://github.com/SalikLP).

## 0.3.1
- Re-publish `sensor.ytm_cookie_sync` within a minute after a Home Assistant restart (previously it was missing until the next check).

## 0.3.0
- First public version.
- Cookies are read directly from the Chromium profile database (no remote-controlled browser).
- Hand-over to Music Assistant through the official setup-flow API (MA validates premium itself and rolls back on failure).
- Music Assistant restart detection, deep check, limited retries with back-off.
- Sign-in panel (noVNC through ingress) starts automatically when a new sign-in is required; sign-in is finished automatically once new cookies are detected.
- English and German texts; amd64 and aarch64.
