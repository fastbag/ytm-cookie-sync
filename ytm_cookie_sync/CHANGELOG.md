# Changelog

## 0.4.7
- Local candidate. **Sign-in help** in step 5, manual view and the remote window explains phone passkeys, unavailable paste and optional Google prompts. **Check** closes the window for verification. A pending or failed attempt cannot use a previous success to unlock activation.
- No native Google sign-in or clipboard transfer added. No changes to stored data or permissions. Reopen the panel after updating. Keep an encrypted backup of 0.4.6 for rollback.
- DE: Lokaler Teststand. **Anmeldehilfe** in Schritt 5, manueller Ansicht und Fernfenster erklärt Passkeys, fehlendes Einfügen und mögliche Google-Bestätigungen. **Prüfen** schließt das Fenster und startet die Prüfung. Ein offener oder fehlgeschlagener Versuch gibt die Aktivierung auch bei veraltetem Erfolgsstatus nicht frei.
- DE: Keine native Google-Anmeldung, keine neue Zwischenablagefunktion. Gespeicherte Daten und Rechte bleiben unverändert. Panel nach dem Update neu öffnen. Für die Rückkehr eine verschlüsselte Sicherung von 0.4.6 aufheben.

## 0.4.6
- Fix: on phones the sign-in window showed only the left part of the page. The app's browser now takes the size of your screen, so Google shows its phone layout, upright and lying.
- New: on small screens the sign-in window covers the whole panel, with buttons for back, keyboard, smaller, larger and done. The tapped field stays visible above the keyboard, and swiping scrolls. **Back** returns to the panel; the sign-in goes on and can be opened again.
- Fix: the first tap or click could get lost while the sign-in page was still loading. A note now asks you to wait until the page is drawn. If that takes longer than 15 seconds, the window is released with the remark that a tap may have to be repeated. This covers opening the window, not every later page change inside it.
- On tablets and narrow computer windows the sign-in window is no longer cut off. From 1280 pixels on its size is unchanged.
- Checked with WebKit (the engine of Safari) and Chromium in phone, tablet and computer sizes, with a made-up sign-in page. Not checked: a real iPhone with its on-screen keyboard, and Google's real page.
- Options, stored data and the sign-in are kept. To go back to 0.4.5, restore this app from the backup Home Assistant offers with the update.
- DE: Am Handy war nur der linke Teil der Anmeldeseite zu sehen. Der App-Browser übernimmt jetzt die Größe deines Displays, Google zeigt dadurch seine Handyansicht, hoch und quer.
- DE: Auf kleinen Displays füllt das Anmeldefenster das ganze Panel, mit Knöpfen für Zurück, Tastatur, kleiner, größer und fertig. Das angetippte Feld bleibt über der Tastatur sichtbar, Wischen scrollt. **Zurück** führt zum Panel, die Anmeldung läuft weiter und lässt sich wieder öffnen.
- DE: Der erste Tipp konnte verloren gehen, solange die Anmeldeseite noch lud. Jetzt bittet ein Hinweis zu warten, bis die Seite gezeichnet ist. Dauert das länger als 15 Sekunden, wird das Fenster mit dem Hinweis freigegeben, einen Tipp notfalls zu wiederholen. Das gilt für das Öffnen des Fensters, nicht für jeden späteren Seitenwechsel darin.
- DE: Geprüft mit WebKit (der Technik von Safari) und Chromium in Handy-, Tablet- und Computergrößen, mit einer erfundenen Anmeldeseite. Nicht geprüft: ein echtes iPhone mit seiner Bildschirmtastatur und die echte Google-Seite.
- DE: Einstellungen, Daten und Anmeldung bleiben erhalten. Zurück zu 0.4.5 geht es mit der Sicherung, die Home Assistant beim Update anbietet.

## 0.4.5
Includes everything listed under 0.4.4, which was not released on its own.
- New: every step in YTM Login shows at once, with a spinner, that it is running, and stays locked until the app reports success or an error. An error names the reason and offers another try. This also works after reloading the page, in a second window and when the connection drops for a moment.
- Fix: double clicks no longer start anything twice. The app itself refuses a second start while the first one runs.
- Fix: **Open Music Assistant** led to "404: Not Found" on current Home Assistant versions, which open apps under `/app/`. Older versions still get their address.
- Fix: a sign-in window that has just been opened is no longer labelled "Sign-in finished". The button now reads "I have signed in – check now", and the panel says when it has detected the sign-in.
- Fix: the status bar turns green only after the activation is confirmed and saved. Installing counts as done only once the app runs.
- Fix: typed values stay in place when saving fails.
- Checked on an isolated Home Assistant (amd64) with synthetic accounts: update from 0.4.3 and rollback to 0.4.3. The images for amd64 and aarch64 are built and tested on both architectures.
- DE: Jeder Schritt in YTM Login zeigt sofort mit Spinner, dass er läuft, und bleibt bis zum Erfolg oder Fehler gesperrt. Doppelklicks lösen nichts mehr doppelt aus. Fehler nennen den Grund, danach ist ein neuer Versuch möglich.
- DE: **Music Assistant öffnen** führt nicht mehr zu „404: Not Found“. Ein gerade geöffnetes Anmeldefenster heißt nicht mehr „Anmeldung abgeschlossen“, und Grün erscheint erst nach bestätigter und gespeicherter Aktivierung.

## 0.4.4
Not released on its own, part of 0.4.5.
- New: when Music Assistant no longer accepts the app's token, you get one notification with the steps to replace it, and the panel says so. Before, only the sensor showed `ma_error`, and an expired session went unnoticed as well.
- New: the panel shows the installed version directly below the status line. It comes from the running app itself, not from the store or a cached page, and reads "unknown" while the status is unavailable.
- New: if Music Assistant works but the app's own browser is signed out, the status says so without raising an alarm.
- Fix: "sign-in required" stays visible with its instructions until you have signed in. Before, the sensor text was replaced after the next check, and the state could change to `ma_error`.
- Fix: a notification is repeated until Home Assistant has accepted it (for about two hours) and shown again after a Home Assistant restart. When it is settled it also disappears from phones with the Home Assistant app.
- Fix: a session that is newer in Music Assistant is no longer replaced without need. When the provider fails, or the cookies last sent are signed out, Music Assistant first loads the provider with its own stored session. The app sends its cookies only if that does not help.
- Fix: a renewal that Music Assistant takes more than two minutes to check is no longer reported as failed.
- Fix: if only the PO Token Generator or YouTube is unreachable, no cookies are sent and the message says so.
- Fix: test mode no longer asks YouTube in the background.
- Options, stored data and the sign-in are kept. Create the backup Home Assistant offers with the update: to go back to 0.4.3, restore this app from it (needs an internet connection).
- DE: Ist das Music-Assistant-Token abgelaufen oder gelöscht, kommt einmalig eine Meldung mit Anleitung, und das Panel zeigt es an.
- DE: Direkt unter dem Statusbalken steht die tatsächlich laufende Version. Ist der Status nicht abrufbar, steht dort „unbekannt“ statt einer alten Nummer.
- DE: „Neue Anmeldung nötig“ bleibt mit Anleitung stehen, bis die Anmeldung erledigt ist, übersteht einen Neustart von Home Assistant und verschwindet danach auch vom Handy.
- DE: Lange Prüfungen gelten nicht mehr als Fehler, neuere Sitzungen in Music Assistant werden nicht mehr unnötig ersetzt, und der Testmodus fragt YouTube nicht mehr im Hintergrund.
- DE: Einstellungen, Daten und Anmeldung bleiben erhalten. Beim Update am besten die angebotene Sicherung anlegen; damit lässt sich 0.4.3 wiederherstellen.

## 0.4.3
- Fix: after an update the panel shows the new version without clearing the browser cache. Panel and noVNC files are revalidated on every use, and the panel address carries the version. Options, stored data and the sign-in are unchanged.
- Checked in Edge, Chrome and Firefox on an isolated Home Assistant with synthetic accounts: update from 0.4.2 with a cached panel, and rollback to 0.4.2.
- Create the backup Home Assistant offers with the update. To go back, restore this app from it (needs an internet connection). A browser may then show an older cached panel until its cache is cleared.
- DE: Nach einem Update erscheint die neue Oberfläche, ohne den Browsercache zu löschen. Einstellungen und Anmeldung bleiben erhalten. Beim Update am besten die angebotene Sicherung anlegen; damit lässt sich 0.4.2 wiederherstellen.

## 0.4.2
- Keep the completed setup checklist visible as a read-only overview and a full-width status bar. Green only for verified browser and provider in live mode; signed-out and provider errors are distinguished, unverified status and test mode remain neutral.
- Manual controls are still available. Viewing the status overview never initiates login, installs apps or changes settings. Background synchronization is unchanged.
- DE: Sichtbare Einrichtungsübersicht und großer, ehrlicher Statusbalken. Keine Anmelde-, Installations- oder Konfigurationsaktion allein durch die Ansicht.

## 0.4.1
- New guided setup in YTM Login: detect Music Assistant, explicitly start it or install/start the official PO Token Generator, validate/save the MA token and configured Google e-mail, and sign in.
- Only a separate, confirmed **Activate** action updates the selected provider. Test mode remains enabled until activation succeeds; working installations retain their existing address, login and configuration.
- Supervisor manager access is restricted in the wizard client to fixed endpoints and approved app slugs; no redirects, status-driven or unconfirmed installs.
- Add language setting `auto` for fresh installations, while existing language choices remain unchanged.
- Retain the 0.3.2 browser-close fix inspired by [SalikLP](https://github.com/SalikLP) ([fork](https://github.com/SalikLP/ytm-cookie-sync)); new original YTM Cookie Sync icon and logo.
- DE: Assistent für Neueinrichtung, bewusste Aktivierung erst nach Anmeldung und Bestätigung; vorhandene Konfiguration und Sitzung bleiben bestehen. Vielen Dank an SalikLP.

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
