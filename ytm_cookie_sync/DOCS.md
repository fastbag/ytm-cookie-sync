# YTM Cookie Sync

*(Deutsch weiter unten)*

## Step 5 on a phone

Choose **Sign-in help** before starting or in the remote window. The browser runs on the Home Assistant host. A phone passkey cannot be used directly through this display. Opening Google separately in a system browser does not sign in the app. Avoid password paste and repeated attempts. If Google offers another method such as a phone prompt, verify the account and approve only a request you started. This option is not guaranteed. Stop if none is suitable. **Back** hides the window. **Check** ends the window and starts verification.

## How it works
Music Assistant's YouTube Music provider authenticates with browser cookies. Google rotates cookies in open YouTube tabs, so a cookie copied from your everyday browser stops working once you keep using YouTube there. Music Assistant stores rotated cookies itself only from version 2.11 on.

This app keeps a **dedicated** browser session on your Home Assistant host that is used only for Music Assistant (the same idea as the "private window" method in the Music Assistant docs):

1. You sign in once in the panel **YTM Login** (Chromium shown through noVNC, only reachable through Home Assistant ingress, admins only).
2. The app reads the cookies **directly from the browser's cookie database**. The browser is never remote-controlled: in testing, YouTube deleted the session cookies when music.youtube.com was loaded in a DevTools-controlled browser.
3. The cookies are handed to Music Assistant through the official setup-flow API (`config/providers/reconfigure` / `config/providers/setup` + `config/flows/submit`). Music Assistant runs its own premium check and restores the previous values on failure.
4. Every `check_interval_minutes` the app asks Music Assistant whether the provider is healthy (local only). Every `deep_check_hours` one plain page request checks whether the cookies last sent are still signed in at YouTube (not in test mode). If Music Assistant has moved on to a session of its own, the app's browser session is checked instead: a signed-out one is shown in the status, without a notification. After a Music Assistant restart a check runs after about 60 s.
5. If the provider fails or that check does, the app first lets Music Assistant load the provider again with its own stored session, which may be newer. Only if that does not help does the app re-read its cookies and send them (limited retries: 5/15/45 min, then a 6 h pause and a notification).
6. If Google has ended the session, the app reports **login_required** (sensor, persistent notification, optional phone notification). The message stays until you have signed in and is repeated once a day. Open **YTM Login** → **Manual view** → **Start sign-in**; the Google sign-in page pre-fills your e-mail. The read-only status overview does not launch a browser. Follow the Google options in the app browser. The app checks a detected sign-in before updating Music Assistant.
7. If Music Assistant no longer accepts the app's **token** (expired or deleted), the app can check nothing. It then reports `ma_error` with the steps to replace the token and sends **one** notification. It is withdrawn once a token works again.

A fully unattended re-login after Google has ended the session is **not** possible and not attempted (no stored password, no 2FA/CAPTCHA circumvention).

## Setup
**Prerequisite:** the **Music Assistant** app (2.10 or newer, stable or beta) is installed and running.

Start this app and open **YTM Login** in the sidebar. A setup wizard guides you through the remaining steps:
1. Music Assistant – detected automatically (a stopped app can be started with one click).
2. **YT Music PO Token Generator** – installed and started with one click if missing.
3. **Music Assistant token** – in Music Assistant as an **admin**: **Settings → Profile → Long-lived access tokens → Create**, paste it into the wizard (the token of the Home Assistant integration is *not* sufficient).
4. **Google e-mail** of your Premium account.
5. **Sign in** in the browser shown in the panel – the app detects the sign-in by itself.
6. **Activate** – explicitly confirm the selected provider and account. The provider is checked/created or updated; test mode is switched off only if Music Assistant accepts the update.

Existing active users retain their address, browser profile and configuration; they do not have to run the wizard. For manual setups including external Music Assistant servers, use the Configuration tab and choose **Manual setup** in YTM Login to restore the normal login and check controls while keeping test mode. Use **Show setup wizard** to return without losing saved setup progress. The wizard uses the Supervisor manager role for app detection, explicit start/install and storage of its own options. Nothing is installed or started without your confirmation. The values are stored in this Configuration tab. **Tip:** do not use YouTube in the app browser afterwards and do not sign out there.

## Entities
`sensor.ytm_cookie_sync` – state `ok`, `login_required`, `refreshing`, `error`, `ma_error`, `no_provider`, `provider_disabled`, `dry_run`, `login_mode`; attributes with timestamps and a short cookie fingerprint (never cookie values).

## Commands
Panel buttons or the action `hassio.addon_stdin` with `input`: `login`, `login_done`, `check`, `refresh`.

## Security
- No Google password is stored by the app. If you let Chromium's password manager save your password in the app browser, note that Chromium on Linux without a keyring stores it only weakly encrypted in the app's data folder (and thus in Home Assistant backups).
- Cookie values, tokens and authorization headers are never written to the log.
- The browser runs as a dedicated non-root user with `--no-sandbox` (the container has no user namespaces). VNC listens on localhost only; the web server only accepts the Home Assistant ingress proxy.
- `/data` (profile, state) is part of Home Assistant backups – keep backups encrypted.

## Known limitations
- How long a session lasts depends on Google and is not predictable.
- Phone notifications contain no deep link: the iOS companion app did not reliably open app/ingress pages from notifications.

---

# YTM Cookie Sync (Deutsch)

## Schritt 5 auf dem Handy

Öffne die **Anmeldehilfe** vor dem Start oder direkt im Fernfenster. Der Browser läuft auf dem Home-Assistant-Rechner. Der Passkey deines Handys steht dort über die Bildübertragung nicht direkt zur Verfügung. Öffnest du Google separat im Systembrowser, bleibt die App-Sitzung unverändert. Kopiere kein Passwort in die Fernzwischenablage und wiederhole fehlgeschlagene Eingaben nicht. Wenn Google eine Bestätigung am Handy anbietet, prüfe das Konto und bestätige nur deine eigene Anfrage. Fehlt eine passende Option, höre hier auf. **Zurück** blendet das Fenster aus. **Prüfen** schließt das Fenster und startet die Prüfung.

## Funktionsweise
Der YouTube-Music-Provider von Music Assistant meldet sich mit Browser-Cookies an. Google rotiert Cookies in offenen YouTube-Tabs; ein aus dem Alltagsbrowser kopiertes Cookie wird ungültig, sobald man dort weiter YouTube nutzt. Music Assistant speichert rotierte Cookies erst ab Version 2.11 selbst.

Die App hält eine **eigene** Browsersitzung auf dem Home-Assistant-Rechner, die nur Music Assistant nutzt (Prinzip „privates Fenster“ aus der Music-Assistant-Doku):

1. Einmalige Anmeldung im Panel **YTM Login** (Chromium über noVNC, nur über Home-Assistant-Ingress, nur Admins).
2. Die Cookies werden **direkt aus der Cookie-Datenbank** des Browsers gelesen, der Browser wird nie ferngesteuert.
3. Übergabe an Music Assistant über die offizielle Setup-Flow-Schnittstelle; Music Assistant prüft selbst (Premium) und stellt bei Fehlern den alten Stand wieder her.
4. Alle `check_interval_minutes` Prüfung des Provider-Status (nur lokal), alle `deep_check_hours` ein einzelner Seitenabruf bei YouTube (nicht im Testmodus; nutzt Music Assistant inzwischen eine eigene Sitzung, wird die des App-Browsers geprüft und nur im Status gemeldet), nach einem Music-Assistant-Neustart nach ca. 60 s.
5. Fällt der Provider oder diese Prüfung aus, lädt Music Assistant ihn zuerst mit seiner eigenen gespeicherten Sitzung neu, die neuer sein kann. Erst wenn das nicht hilft, werden die Cookies neu gelesen und übertragen (begrenzte Wiederholungen 5/15/45 min, dann 6 h Pause und Meldung).
6. Hat Google die Sitzung beendet, meldet die App **login_required** (Sensor, Hinweis, optional Handy). Die Meldung bleibt bis zur Anmeldung stehen und kommt einmal täglich erneut. Panel **YTM Login** öffnen → **Manuelle Ansicht** → **Anmeldung starten**; die Google-Anmeldeseite zeigt die vorausgefüllte E-Mail. Die reine Statusübersicht startet keinen Browser. Beachte die von Google angebotenen Optionen. Die App prüft die erkannte Anmeldung vor der Aktualisierung in Music Assistant.
7. Akzeptiert Music Assistant das **Token** der App nicht mehr (abgelaufen oder gelöscht), kann die App nichts prüfen. Sie meldet dann `ma_error` mit einer Anleitung und schickt **eine** Meldung, die verschwindet, sobald ein Token wieder gilt.

Eine vollständig unbeaufsichtigte Neuanmeldung ist **nicht** möglich und wird nicht versucht (kein gespeichertes Passwort, keine Umgehung von 2FA/CAPTCHA).

## Einrichtung
**Voraussetzung:** Die App **Music Assistant** (ab 2.10, stabil oder Beta) ist installiert und läuft.

Diese App starten und in der Seitenleiste **YTM Login** öffnen. Ein Einrichtungsassistent führt durch die restlichen Schritte:
1. Music Assistant – wird automatisch erkannt (gestoppte App per Klick starten).
2. **YT Music PO Token Generator** – per Klick installieren und starten, falls er fehlt.
3. **Music-Assistant-Token** – in Music Assistant als **Admin**: **Einstellungen → Profil → Langzeit-Zugriffstoken → Erstellen**, im Assistenten einfügen (das Token der Home-Assistant-Integration reicht nicht).
4. **Google-E-Mail** des Premium-Kontos.
5. Im Browser im Panel **anmelden** – die App erkennt die Anmeldung selbst.
6. **Aktivieren** – Provider und Konto ausdrücklich bestätigen. Provider prüfen/anlegen bzw. aktualisieren; Testmodus erst nach Erfolg ausschalten.

Bestehende aktive Installationen behalten Adresse, Browserprofil und Konfiguration und benötigen den Assistenten nicht. Für manuelle Einrichtungen (auch externe Music-Assistant-Server) Konfigurationsreiter verwenden und in YTM Login **Manuelle Einrichtung** wählen. Die bisherigen Anmelde- und Prüfknöpfe funktionieren im Testmodus. **Assistent anzeigen** kehrt ohne Verlust der gespeicherten Fortschritte zurück. Die Eingaben landen in diesem Konfigurationsreiter. **Hinweis:** Im App-Browser danach nicht YouTube nutzen und nicht abmelden.

## Sicherheit
Kein Google-Passwort in der App. Speichert man das Passwort im Passwortmanager des App-Browsers, liegt es unter Linux ohne Schlüsselbund nur schwach verschlüsselt im Datenordner der App (und damit in HA-Sicherungen). Protokolle enthalten nie Cookie-Werte oder Tokens. Sicherungen verschlüsselt halten. Die Supervisor-Rolle `manager` braucht der Einrichtungsassistent (Apps erkennen und auf Knopfdruck installieren).
