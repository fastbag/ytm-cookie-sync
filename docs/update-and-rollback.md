# Update to 0.4.4, and the way back

*(Deutsch weiter unten)*

Draft. 0.4.4 is not released.

## What an update touches
| | 0.4.3 → 0.4.4 |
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
| A newer session in Music Assistant keeps running at first | 0.4.3 replaces it with its own as soon as the provider fails for any reason, even a short one. 0.4.4 lets Music Assistant try its own session first. |
| Do not restore Music Assistant as well | It is not part of this update, and an older backup brings back an older session. |

Do not uninstall the app before you have checked that the backup exists: uninstalling can delete the browser profile.

## Moving to a sign-in inside Music Assistant
There is nothing to move to yet. Google offers no supported way for Music Assistant to sign in and renew by itself, so keep this app. If that changes, these rules apply:

- Only one side renews a session. This app lets go before the other side starts.
- You sign in anew there. No cookie, browser profile, password or token is taken from this app.
- Until the new way has proven itself, this app stays installed and can take over again.
- Nothing is uninstalled automatically.

0.4.4 has no buttons for this. **Stopping the app is no handover**: it starts again with the next boot.

## Trying the local test build
For test systems only. A copy in the `addons` folder is a **second** app with its own data: it does not take over the settings, the sign-in or the backup of the installed one.

- Stop the installed app and turn off **Start on boot** first. Both would use the same sensor and notification and send their sessions to the same provider.
- Leave `dry_run` on. The test build then sends nothing to Music Assistant.
- Afterwards uninstall the copy and start the installed app again.

## How this was checked
With made-up sessions, on Windows, the code of 0.4.3 and 0.4.4 against Music Assistant 2.11.0 and 2.11.2 test servers: update, back with the data kept, forward again, and back with the data of the backup.

On a Home Assistant OS 18.4 test system (Supervisor 2026.12.4, Core 2026.12.3, amd64) with a made-up sign-in page and Music Assistant: update from 0.4.3 to the test build 0.4.4b2 with the offered backup, then this backup restored. 0.4.3 came back with its options, data and sign-in.

Not tried: real Google accounts, aarch64.

---

# Update auf 0.4.4 und der Weg zurück

Entwurf. 0.4.4 ist nicht veröffentlicht.

## Was ein Update berührt
| | 0.4.3 → 0.4.4 |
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
| Eine neuere Sitzung in Music Assistant läuft zunächst weiter | 0.4.3 ersetzt sie durch die eigene, sobald der Provider aus irgendeinem Grund ausfällt, auch nur kurz. 0.4.4 lässt Music Assistant zuerst die eigene Sitzung versuchen. |
| Music Assistant nicht mit wiederherstellen | Es gehört nicht zu diesem Update, und eine ältere Sicherung bringt eine ältere Sitzung zurück. |

Die App nicht deinstallieren, bevor du geprüft hast, dass die Sicherung vorhanden ist: Dabei kann das Browserprofil gelöscht werden.

## Umstieg auf eine Anmeldung in Music Assistant
Dafür gibt es noch kein Ziel. Google bietet keinen unterstützten Weg, über den Music Assistant sich selbst anmelden und die Sitzung erneuern dürfte. Diese App also behalten. Falls sich das ändert, gilt:

- Nur eine Seite erneuert eine Sitzung. Diese App gibt frei, bevor die andere beginnt.
- Du meldest dich dort neu an. Aus dieser App werden weder Cookie noch Browserprofil, Passwort oder Token übernommen.
- Bis sich der neue Weg bewährt hat, bleibt diese App installiert und kann wieder übernehmen.
- Nichts wird automatisch deinstalliert.

0.4.4 hat dafür keine Schaltflächen. **Die App zu stoppen ist keine Übergabe**: Beim nächsten Neustart läuft sie wieder.

## Den lokalen Testbuild ausprobieren
Nur für Testsysteme. Eine Kopie im Ordner `addons` ist eine **zweite** App mit eigenen Daten: Sie übernimmt weder Einstellungen noch Anmeldung oder Sicherung der installierten.

- Zuerst die installierte App stoppen und **Beim Booten starten** ausschalten. Beide würden denselben Sensor und dieselbe Meldung nutzen und ihre Sitzungen an denselben Provider senden.
- `dry_run` eingeschaltet lassen. Dann sendet der Testbuild nichts an Music Assistant.
- Danach die Kopie deinstallieren und die installierte App wieder starten.

## Wie das geprüft wurde
Mit erfundenen Sitzungen unter Windows, der Code von 0.4.3 und 0.4.4 gegen Testserver mit Music Assistant 2.11.0 und 2.11.2: Update, zurück mit behaltenen Daten, wieder vorwärts, und zurück mit den Daten der Sicherung.

Auf einem Testsystem mit Home Assistant OS 18.4 (Supervisor 2026.12.4, Core 2026.12.3, amd64), erfundener Anmeldeseite und erfundenem Music Assistant: Update von 0.4.3 auf den Testbuild 0.4.4b2 mit der angebotenen Sicherung, danach diese Sicherung wiederhergestellt. 0.4.3 lief wieder mit Optionen, Daten und Anmeldung.

Nicht ausprobiert: echte Google-Konten, aarch64.
