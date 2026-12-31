"""User-facing texts (status messages, notifications). Logs stay in English."""
from __future__ import annotations

TEXTS: dict[str, dict[str, str]] = {
    "en": {
        "ok": "YouTube Music in Music Assistant is working",
        "ok_no_spare": "YouTube Music in Music Assistant is working. The app's own browser session is signed "
                       "out, so if Music Assistant loses its session, a new sign-in is needed",
        "ok_refreshed": "Cookies renewed and confirmed by Music Assistant",
        "no_provider": "No YouTube Music provider in Music Assistant yet – open the panel \"YTM Login\" "
                       "and finish the setup",
        "token_refused_title": "YouTube Music: new Music Assistant token needed",
        "token_refused": "Music Assistant no longer accepts the app's token (expired or deleted). Until this is fixed, "
                         "the app can neither check nor renew the YouTube Music session. In Music Assistant, sign in "
                         "as an admin and create a new one under Settings → Profile → Long-lived access tokens. Enter "
                         "it as ma_token in the Configuration tab of this app, save and restart the app.",
        "wizard_token": "The Music Assistant token is missing or not valid – open the panel \"YTM Login\"",
        "wizard_provider": "Select an enabled, unambiguous provider in Configuration before activation.",
        "wizard_save": "Provider updated, but live mode could not be saved; test mode remains enabled.",
        "provider_disabled": "The YouTube Music provider is disabled in Music Assistant – no action",
        "provider_ambiguous": "Music Assistant has several YouTube Music providers. Enter the one to look after as "
                              "ma_instance_id in the Configuration tab of this app, save and restart the app.",
        "refreshing": "Renewal in progress ({reason})",
        "next_attempt": "{reason} – next renewal attempt in {wait} min",
        "login_required": "The Google session in the app browser is no longer signed in{hint}. "
                          "Open YTM Login in Home Assistant. Choose Manual view, then Start sign-in. "
                          "Use Sign-in help if a passkey or paste is unavailable. "
                          "Only approve a phone prompt you requested.",
        "login_required_title": "YouTube Music: sign-in required",
        "consent_hint": " (consent page)",
        "dry_run": "Test mode (dry_run): valid browser cookies found but NOT sent to Music Assistant "
                   "(fingerprint {fp}).",
        "login_mode": "Sign-in mode active – sign in to YouTube Music in the app browser",
        "login_failed_start": "Sign-in mode could not be started: {err}",
        "login_not_detected_title": "YouTube Music: sign-in not detected",
        "login_not_detected": "No valid YouTube Music sign-in found in the app browser{hint}. See Sign-in help in YTM Login.",
        "fail_retry": "Renewal failed (attempt {n}/{max}): {msg}. Next attempt in {wait} min.",
        "fail_final": "Renewal failed {n} times: {msg}. Next attempt in 6 h.",
        "fail_final_title": "YouTube Music: automatic renewal failed",
        "internal_error": "Internal error: {err}",
        "check_unclear": "YouTube sign-in check inconclusive. Wait for the next check before taking action",
        "push_verify_failed": "Cookies sent, but the follow-up check in Music Assistant failed",
        "ma_not_ready": "Music Assistant cannot load YouTube Music, but not because of the sign-in "
                        "(PO Token Generator or YouTube not reachable). Its session was kept",
        "notify_suffix": " Open the Home Assistant app → sidebar \"YTM Login\".",
        "stamp": "%Y-%m-%d %H:%M",
    },
    "de": {
        "ok": "YouTube Music in Music Assistant funktioniert",
        "ok_no_spare": "YouTube Music in Music Assistant funktioniert. Der App-Browser ist abgemeldet: "
                       "Verliert Music Assistant seine Sitzung, ist eine neue Anmeldung nötig",
        "ok_refreshed": "Cookies erneuert und von Music Assistant bestätigt",
        "no_provider": "In Music Assistant ist noch kein YouTube-Music-Provider eingerichtet – "
                       "Panel „YTM Login“ öffnen und die Einrichtung abschließen",
        "token_refused_title": "YouTube Music: neues Music-Assistant-Token nötig",
        "token_refused": "Music Assistant akzeptiert das Token der App nicht mehr (abgelaufen oder gelöscht). Bis das "
                         "behoben ist, kann die App die YouTube-Music-Sitzung weder prüfen noch erneuern. In Music "
                         "Assistant als Admin unter Einstellungen → Profil → Langzeit-Zugriffstoken ein neues "
                         "erstellen, im Reiter „Konfiguration“ dieser App bei ma_token eintragen, speichern und die "
                         "App neu starten.",
        "wizard_token": "Das Music-Assistant-Token fehlt oder ist ungültig – Panel „YTM Login“ öffnen",
        "wizard_provider": "Vor der Aktivierung einen eindeutigen, aktivierten Provider in der Konfiguration auswählen.",
        "wizard_save": "Provider aktualisiert, aber der Live-Modus konnte nicht gespeichert werden; Testmodus bleibt aktiv.",
        "provider_disabled": "Der YouTube-Music-Provider ist in Music Assistant deaktiviert – keine Aktion",
        "provider_ambiguous": "In Music Assistant gibt es mehrere YouTube-Music-Provider. Den gewünschten im Reiter "
                              "„Konfiguration“ dieser App bei ma_instance_id eintragen, speichern und die App neu "
                              "starten.",
        "refreshing": "Erneuerung läuft ({reason})",
        "next_attempt": "{reason} – nächster Erneuerungsversuch in {wait} min",
        "login_required": "Die Google-Sitzung im App-Browser ist nicht mehr angemeldet{hint}. "
                          "Öffne YTM Login in Home Assistant. Wähle „Manuelle Ansicht“, dann „Anmeldung starten“. "
                          "Bei Problemen mit Passkey oder Einfügen öffne die Anmeldehilfe. "
                          "Bestätige am Handy nur deine eigene Anfrage.",
        "login_required_title": "YouTube Music: neue Anmeldung nötig",
        "consent_hint": " (Einwilligungsseite)",
        "dry_run": "Testmodus (dry_run): gültige Browser-Cookies gefunden, aber NICHT an Music Assistant "
                   "übertragen (Fingerabdruck {fp}).",
        "login_mode": "Anmeldemodus aktiv – YouTube Music im App-Browser anmelden",
        "login_failed_start": "Anmeldemodus nicht startbar: {err}",
        "login_not_detected_title": "YouTube Music: Anmeldung nicht erkannt",
        "login_not_detected": "Im App-Browser ist keine gültige YouTube-Music-Anmeldung erkennbar{hint}. "
                              "Öffne die Anmeldehilfe in YTM Login.",
        "fail_retry": "Erneuerung fehlgeschlagen (Versuch {n}/{max}): {msg}. Neuer Versuch in {wait} min.",
        "fail_final": "Erneuerung {n}x fehlgeschlagen: {msg}. Nächster Versuch in 6 h.",
        "fail_final_title": "YouTube Music: automatische Erneuerung fehlgeschlagen",
        "internal_error": "Interner Fehler: {err}",
        "check_unclear": "YouTube-Anmeldung unbestätigt. Warte die nächste Prüfung ab",
        "push_verify_failed": "Cookies übertragen, Nachkontrolle in Music Assistant aber nicht erfolgreich",
        "ma_not_ready": "Music Assistant kann YouTube Music nicht laden, aber nicht wegen der Anmeldung "
                        "(PO Token Generator oder YouTube nicht erreichbar). Die Sitzung blieb erhalten",
        "notify_suffix": " Home-Assistant-App öffnen → Seitenleiste „YTM Login“.",
        "stamp": "%d.%m.%Y · %H:%M Uhr",
    },
}


class Translator:
    def __init__(self, language: str) -> None:
        self.lang = language if language in TEXTS else "en"

    def __call__(self, key: str, **kw) -> str:
        text = TEXTS[self.lang].get(key) or TEXTS["en"][key]
        return text.format(**kw) if kw else text
