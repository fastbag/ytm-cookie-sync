# Update and rollback

**0.4.6 → 0.4.7** is a local review candidate. Keep an encrypted Home Assistant backup of the app before any approved test. No changes to the options, session storage or backend protocol. Reopen the ingress panel and check the version. To go back, restore this app from its 0.4.6 backup and reopen the panel. Panel-only upgrade and downgrade checks do not establish Supervisor restore behavior.

**0.4.6 → 0.4.7** ist ein lokaler Teststand. Vor einer freigegebenen Aktualisierung eine verschlüsselte Sicherung der App erstellen. Optionen, Sitzungsdaten und Backend-Protokoll bleiben unverändert. Ingress-Panel neu öffnen und die Versionsanzeige kontrollieren. Für den Rückweg nur die App aus der Sicherung von 0.4.6 wiederherstellen und das Panel erneut öffnen. Der Paneltest belegt keine Supervisor-Wiederherstellung.

## Earlier versions

*(Deutsch weiter unten)*

**0.4.5 → 0.4.6** changes only how the sign-in window is shown. Nothing that is stored changes, and the way back is the one described here, to 0.4.5.

## What an update touches
| | 0.4.3 → 0.4.5 |
|---|---|
| Options, MA token, browser profile | unchanged |
| `state.json` | two new fields: `notice`, the message you still have to act on, and `refused_token`, a short fingerprint of an expired MA token. No cookie, token or account in them |
| Music Assistant | nothing is sent because of the update |
| Automations | state names are unchanged. `login_required` now stays until you have signed in, instead of changing in between |

## Update
1. Accept the backup Home Assistant offers with the update. It holds the old program and all data of this app, **including the signed-in browser profile and the MA token**, so keep it encrypted.
2. Update, open **YTM Login** and wait for the first check.
3. `sensor.ytm_cookie_sync` shows `ok`. A new sign-in is not needed.

## Back to 0.4.3
1. **Settings → System → Backups** → the backup made with the update → restore **only this app**. This needs an internet connection.
2. Check that the app shows version 0.4.3, then choose **Check now** in YTM Login.

| Afterwards | Why |
|---|---|
| The browser session is the one from the day of the backup | Signed in again since then? Then sign in once more. |
| A newer session in Music Assistant keeps running at first | 0.4.3 replaces it with its own as soon as the provider fails for any reason, even a short one. 0.4.5 lets Music Assistant try its own session first. |
| Do not restore Music Assistant as well | It is not part of this update, and an older backup brings back an older session. |

Do not uninstall the app before you have checked that the backup exists: uninstalling can delete the browser profile.

## Moving to a sign-in inside Music Assistant
There is nothing to move to yet. Google offers no supported way for Music Assistant to sign in and renew by itself, so keep this app. If that changes, these rules apply:

- Only one side renews a session. This app lets go before the other side starts.
- You sign in anew there. No cookie, browser profile, password or token is taken from this app.
- Until the new way has proven itself, this app stays installed and can take over again.
- Nothing is uninstalled automatically.

0.4.5 has no buttons for this. **Stopping the app is no handover**: it starts again with the next boot.

## How this was checked
With made-up sessions, on Windows, the code of 0.4.3 and 0.4.5 against Music Assistant 2.11.0 and 2.11.2 test servers: update, back with the data kept, forward again, and back with the data of the backup.

On a Home Assistant OS 18.4 test system (Supervisor 2026.12.4, Core 2026.12.3, amd64) with a made-up sign-in page and Music Assistant: update from 0.4.3 to 0.4.5 with the offered backup, then this backup restored. 0.4.3 came back with its options, data and sign-in.

The built images for amd64 and aarch64 were also updated from 0.4.3, taken back and updated again with the same made-up data, without Home Assistant.

Not tried with 0.4.5: real Google accounts, Home Assistant on an aarch64 device.

---

# Update auf 0.4.5 und der Weg zurück

**0.4.5 → 0.4.6** ändert nur die Darstellung des Anmeldefensters. An den gespeicherten Daten ändert sich nichts, und der Weg zurück ist der hier beschriebene, dann zu 0.4.5.

## Was ein Update berührt
| | 0.4.3 → 0.4.5 |
|---|---|
| Optionen, MA-Token, Browserprofil | unverändert |
| `state.json` | zwei neue Felder: `notice`, die noch offene Meldung an dich, und `refused_token`, ein kurzer Fingerabdruck eines abgelaufenen MA-Tokens. Ohne Cookie, Token oder Konto |
| Music Assistant | durch das Update wird nichts gesendet |
| Automationen | Statusnamen unverändert. `login_required` bleibt jetzt bis zur Anmeldung stehen und wechselt nicht mehr zwischendurch |

## Update
1. Die Sicherung anlegen, die Home Assistant beim Update anbietet. Sie enthält das alte Programm und alle Daten dieser App, **auch das angemeldete Browserprofil und das MA-Token**, also verschlüsselt aufbewahren.
2. Aktualisieren, **YTM Login** öffnen und die erste Prüfung abwarten.
3. `sensor.ytm_cookie_sync` zeigt `ok`. Eine neue Anmeldung ist nicht nötig.

## Zurück zu 0.4.3
1. **Einstellungen → System → Backups** → die Sicherung vom Update → **nur diese App** wiederherstellen. Das braucht eine Internetverbindung.
2. Prüfen, dass die App Version 0.4.3 zeigt, dann in YTM Login **Jetzt prüfen** wählen.

| Danach | Grund |
|---|---|
| Die Browser-Sitzung ist die vom Tag der Sicherung | Seitdem neu angemeldet? Dann noch einmal anmelden. |
| Eine neuere Sitzung in Music Assistant läuft zunächst weiter | 0.4.3 ersetzt sie durch die eigene, sobald der Provider aus irgendeinem Grund ausfällt, auch nur kurz. 0.4.5 lässt Music Assistant zuerst die eigene Sitzung versuchen. |
| Music Assistant nicht mit wiederherstellen | Es gehört nicht zu diesem Update, und eine ältere Sicherung bringt eine ältere Sitzung zurück. |

Die App nicht deinstallieren, bevor du geprüft hast, dass die Sicherung vorhanden ist: Dabei kann das Browserprofil gelöscht werden.

## Umstieg auf eine Anmeldung in Music Assistant
Dafür gibt es noch kein Ziel. Google bietet keinen unterstützten Weg, über den Music Assistant sich selbst anmelden und die Sitzung erneuern dürfte. Diese App also behalten. Falls sich das ändert, gilt:

- Nur eine Seite erneuert eine Sitzung. Diese App gibt frei, bevor die andere beginnt.
- Du meldest dich dort neu an. Aus dieser App werden weder Cookie noch Browserprofil, Passwort oder Token übernommen.
- Bis sich der neue Weg bewährt hat, bleibt diese App installiert und kann wieder übernehmen.
- Nichts wird automatisch deinstalliert.

0.4.5 hat dafür keine Schaltflächen. **Die App zu stoppen ist keine Übergabe**: Beim nächsten Neustart läuft sie wieder.

## Wie das geprüft wurde
Mit erfundenen Sitzungen unter Windows, der Code von 0.4.3 und 0.4.5 gegen Testserver mit Music Assistant 2.11.0 und 2.11.2: Update, zurück mit behaltenen Daten, wieder vorwärts, und zurück mit den Daten der Sicherung.

Auf einem Testsystem mit Home Assistant OS 18.4 (Supervisor 2026.12.4, Core 2026.12.3, amd64), erfundener Anmeldeseite und erfundenem Music Assistant: Update von 0.4.3 auf 0.4.5 mit der angebotenen Sicherung, danach diese Sicherung wiederhergestellt. 0.4.3 lief wieder mit Optionen, Daten und Anmeldung.

Die fertigen Images für amd64 und aarch64 wurden außerdem ohne Home Assistant mit denselben erfundenen Daten von 0.4.3 aktualisiert, zurückgesetzt und erneut aktualisiert.

Mit 0.4.5 nicht ausprobiert: echte Google-Konten, Home Assistant auf einem aarch64-Gerät.
