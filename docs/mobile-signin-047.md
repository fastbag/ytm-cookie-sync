# 0.4.7 · Schritt 5 auf dem Handy

Lokaler, unveröffentlichter Teststand vom 26.12.2026 auf [v0.4.6](https://github.com/fastbag/ytm-cookie-sync/commit/4fbeba7d49c0c7955bc973117200925ff8765704). Die Änderungen betreffen das Panel, die Anmeldehinweise, die Version und die Tests. Die Anmeldetechnik, gespeicherte Optionen und Rechte bleiben unverändert.

## Was bei Schritt 5 passiert

Die ersten vier Haken stehen für MA, PO-Dienst, MA-Berechtigung und gespeicherte Kontobezeichnung. Sie belegen keine erfolgreiche Google-Anmeldung. Im Panel sieht der Nutzer einen noVNC-Bildschirm des separaten Add-on-Browsers. Der vom iPhone dargestellte Bildschirm ist kein lokales Google-Eingabefeld. Ein [Passkey auf dem iPhone](https://support.apple.com/en-euro/guide/iphone/iphf538ea8d0/ios) steht dieser entfernten Sitzung über noVNC nicht direkt zur Verfügung. Auch [Googles geräteübergreifende Passkey-Anmeldung](https://support.google.com/accounts/answer/13548313?hl=en) hat eigene Voraussetzungen wie die Nähe zum anmeldenden Gerät. Eine Übertragung per Fernbildschirm ist damit nicht belegt.

In Schritt 5, in der manuellen Ansicht und im offenen Fenster gibt es die **Anmeldehilfe**. Sie greift auf keine Zwischenablage zu und sendet nichts. Falls Google selbst eine Alternative anbietet, kann eine [Bestätigung in einer angemeldeten iPhone-App](https://support.google.com/accounts/answer/7026266?co=GENIE.Platform%3DiOS&hl=de) möglich sein. Nur die selbst gestartete Anfrage für das richtige Konto bestätigen. Ein zusätzlicher Prüfschritt ist möglich. [Google entscheidet, welche Browser es zulässt](https://support.google.com/accounts/answer/7675428?hl=en). Bei fehlender Option, abgelehntem Browser oder ungeklärter Prüfung aufhören. Keine Passwörter in die Fernzwischenablage kopieren.

„Zurück“ blendet den mobilen Bildschirm aus, die bestehende Anmeldung kann weiterlaufen. „Prüfen“ beendet die Ansicht und fordert die Prüfung an. Ein erkanntes Anmeldezeichen allein gibt die Aktivierung nicht frei. Beim Wechsel zwischen Status- und Einrichtungsmeldung verhindert die Oberfläche, dass ein älteres OK einen offenen oder fehlgeschlagenen Vorgang überschreibt. Die bestehende serverseitige Prüfung bleibt erforderlich.

## Was für Safari, Chrome und den Standardbrowser noch fehlt

Ein separat geöffneter Systembrowser kann den Benutzer bei Google anmelden. Das gibt der MA-Quelle noch keine nutzbare Berechtigung. [Google OAuth mit PKCE](https://developers.google.com/identity/protocols/oauth2/native-app) sichert den Codeaustausch. [YouTube Data API](https://developers.google.com/youtube/data/guides/authentication) dokumentiert API-Zugriff. Keiner dieser Schritte dokumentiert die für den [MA-Provider](https://www.music-assistant.io/music-providers/youtube-music/) erforderliche Wiedergabesitzung. Der [Setup-Code in 2.11.2](https://github.com/music-assistant/server/blob/6691ebbcabdc413fbf8d34ccc45007a7f5794fc2/music_assistant/providers/ytmusic/setup_flow.py) und der geprüfte Entwicklungsstand enthalten dieselbe Datei (Git-Blob `c9aa68c2a65c4457ecd8d89ccd85ab1c93d330a0`). Sie verlangt Nutzername, Sitzungscookie und PO-Token-URL. Die [MA-Diskussion zur Unterscheidung von Bibliothek und Wiedergabe](https://github.com/orgs/music-assistant/discussions/4252) beschreibt dieselbe Lücke.

Für einen späteren echten Start im Systembrowser fehlen folgende Voraussetzungen.

1. Ein offiziell unterstützter Dienstzugang für das gewählte YouTube-Profil, die Wiedergabeberechtigung und eine definierte Erneuerung oder persönliche Wiederanmeldung.
2. Unterstützung in der Originalquelle. MA muss den einmaligen Vorgang an Benutzer und konkrete Quellinstanz binden, das Ergebnis selbst prüfen und erst nach Bestätigung atomar übernehmen. Keine Zugangsdaten zurück an die Oberfläche. Bei Abbruch oder geänderter Quellversion bleibt die vorherige Sitzung erhalten.
3. Nur eine zuständige Erneuerungsinstanz. Der Benutzer sieht getrennt, ob die Anmeldung bestätigt und die Quelle betriebsbereit ist. Ein Rücksprung, ein geöffneter Browser oder die bloße Kontobezeichnung dürfen kein Grün erzeugen.

Solange Punkt 1 fehlt, gibt es keinen neuen externen Anmeldebutton. Kein Zugriff auf Passwörter, Passkeys oder lokale Browserprofile durch die neue Hilfe. Keine Umleitung von Anmeldedaten.

## Prüfprotokoll

| Prüfung | Beobachtung |
| --- | --- |
| Python 3.14.6 unter Windows | 88/88 bestanden |
| Node 26.15.1, tatsächliches Panel-JavaScript | 46/46 bestanden. Abbruch, keine Doppelaktionen, alte Erfolge bei offenem oder negativem Status, fehlende Antwort, Hilfe ohne Schreibzugriff |
| Chromium 159.0.8154.113 und WebKit 26.5 | Je 5/5 Abläufe. 390 × 844, 320 × 568, 412 × 915, 844 × 390, Desktop 1366 × 900. Deutsche und englische Oberfläche |
| Originaler Add-on-HTTP-Handler | Je drei Abrufe direkt und über nachgebildete Ingress-Weiterleitung. Der Panelinhalt entsprach in beiden Richtungen der erwarteten Version |

Das Browser-Szenario beginnt mit vier synthetischen grünen Schritten auf 0.4.6. Ein Test-Canvas nimmt kein Einfügen an und bietet kein lokales Passwortfeld. Das reproduziert die **Auswirkung**. Die genaue Ursache des Einfügefehlers auf einem echten iPhone bleibt offen. Beim Wechsel auf 0.4.7 bleibt die nachgebildete Sitzung offen, die Hilfe ist aufrufbar. Die Prüfung schlägt kontrolliert fehl, Schritt 6 bleibt gesperrt. Wiederöffnen und Rückkehr zum alten Panel erzeugen keine Aktivierung. Die Browserläufe verwenden eine nachgebildete API. Das HTTP-Szenario testet zusätzlich den echten Handler mit temporären Webdateien.

Kein reales iPhone, Android-Gerät, Apple-Schlüsselbund, Face ID, Google-Dienst, echter VNC-Datenweg, Medienaufruf oder HAOS/Supervisor-Update. Keine Aussage über die Wiederherstellung eines laufenden Containers oder einer echten Sitzung. Keine Änderung an Produktivsystemen.

## Wiederholen

In einer isolierten Testumgebung im Repo-Stamm, mit dem Basiscommit im lokalen Git und den [Browser-Voraussetzungen](../tests/mobile/README.md) lassen sich die Prüfungen so wiederholen.

```sh
python -B -m unittest discover -s tests
node --test tests/test_manual_panel.js tests/test_feedback_panel.js tests/test_signin_window.js
node tests/mobile/signin-help.cjs chromium
node tests/mobile/signin-help.cjs webkit
python -B tests/mobile/panel_roundtrip.py
```

Der letzte Test benötigt ausschließlich lokale Loopback-Ports. Für spätere freigegebene Image-Tests gilt die [Anleitung zu Update und Rückkehr](update-and-rollback.md).
