"""Read-only status projection for the YTM Cookie Sync companion."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from html import escape
from typing import Any
from urllib.parse import unquote, urlsplit

SENSOR = "sensor.ytm_cookie_sync"
DEFAULT_MAX_AGE = 90

RED = {"auth_required", "incompatible", "error", "unavailable", "login_required", "ma_error", "no_provider", "setup_required"}
KNOWN_HELPER = {"ok", "refreshing", "login_required", "login_mode", "error", "ma_error", "no_provider", "provider_disabled", "dry_run", "start", "setup_required"}
KNOWN_PROVIDER = {"loaded", "loading", "disabled", "auth_required", "error", "incompatible", "unavailable"}

LABELS = {
    "loaded": ("Loaded and available", "Geladen und verfügbar"),
    "ok": ("Helper reports OK", "Helfer meldet OK"),
    "auth_required": ("Authentication required", "Anmeldung erforderlich"),
    "login_required": ("Authentication required", "Anmeldung erforderlich"),
    "unavailable": ("Unavailable", "Nicht verfügbar"),
    "error": ("Error", "Fehler"),
    "incompatible": ("Incompatible", "Inkompatibel"),
    "ma_error": ("Music Assistant connection error", "Music-Assistant-Verbindungsfehler"),
    "no_provider": ("No provider configured", "Keine Musikquelle eingerichtet"),
    "setup_required": ("Setup required", "Einrichtung erforderlich"),
    "disabled": ("Disabled", "Deaktiviert"),
    "provider_disabled": ("Provider disabled", "Musikquelle deaktiviert"),
    "loading": ("Loading", "Lädt"),
    "start": ("Starting", "Startet"),
    "refreshing": ("Refreshing", "Wird aktualisiert"),
    "login_mode": ("Sign-in open in helper", "Anmeldung im Helfer geöffnet"),
    "dry_run": ("Test mode only", "Nur Testmodus"),
    "stale": ("Last report is too old or invalid", "Letzte Meldung zu alt oder ungültig"),
    "not_configured": ("No authenticated Home Assistant connection", "Keine authentifizierte Home-Assistant-Verbindung"),
    "unknown": ("Status unknown", "Status unbekannt"),
}


@dataclass(frozen=True)
class Status:
    """Only allowlisted status data; never retain source dictionaries or errors."""

    code: str
    name: str
    checked_at: str | None = None
    instance_id: str | None = None  # internal matching only, never rendered

    @property
    def colour(self) -> str:
        """Return a conservative traffic-light color."""
        if self.code in {"loaded", "ok"}:
            return "green"
        return "red" if self.code in RED else "amber"


def provider_status(config: Any, loaded: Any) -> Status:
    """Read only lifecycle fields, never values, setup_data, or last_error."""
    code = getattr(config, "status", None)
    if code not in KNOWN_PROVIDER:
        code = "unknown"
    if code == "loaded" and (
        loaded is None
        or getattr(loaded, "instance_id", None) != config.instance_id
        or not getattr(loaded, "available", False)
    ):
        code = "unavailable"
    # Config name is intentionally omitted: it may contain an e-mail address.
    return Status(code, "YouTube Music", instance_id=config.instance_id)


def helper_status(states: list[dict[str, Any]], now: datetime, max_age: int) -> Status:
    """Read the fixed HA sensor and require recent timestamps before trusting any state."""
    candidates = [s for s in states if s.get("entity_id") == SENSOR]
    if len(candidates) != 1:
        return Status("unknown", "YTM Cookie Sync")
    state = candidates[0]
    raw = state.get("state")
    code = raw if isinstance(raw, str) and raw in KNOWN_HELPER else "unknown"
    attrs = state.get("attributes")
    check = attrs.get("last_check") if isinstance(attrs, dict) else None
    try:
        when = datetime.fromisoformat(check) if isinstance(check, str) else None
        if when is None or when.tzinfo is None:
            raise ValueError("Missing or naive timestamp")
        age = now.astimezone(UTC) - when.astimezone(UTC)
        when = when.astimezone(UTC)
    except (ValueError, OverflowError):
        return Status("stale" if code != "unknown" else "unknown", "YTM Cookie Sync")
    if age < -timedelta(minutes=5) or age > timedelta(minutes=max_age):
        return Status("stale", "YTM Cookie Sync", when.isoformat())
    target = attrs.get("provider_instance") if isinstance(attrs, dict) else None
    target = target if isinstance(target, str) else None
    return Status(code, "YTM Cookie Sync", when.isoformat(), target)


def panel_url(value: Any) -> str:
    """Accept only a user-provided HTTPS link without credentials or URL secrets."""
    if value is None or value == "":
        return ""
    if not isinstance(value, str) or any(c.isspace() or ord(c) < 33 for c in value) or "\\" in value:
        raise ValueError("Invalid panel URL")
    try:
        parsed = urlsplit(value)
        _ = parsed.port
    except ValueError as exc:
        raise ValueError("Invalid panel URL") from exc
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or any(part in unquote(parsed.path).lower() for part in ("/api/hassio_ingress/", "/provider_page/"))
    ):
        raise ValueError("An HTTPS link without credentials, query or fragment is required")
    return value


def label(status: Status, language: str) -> str:
    """Return a safe localized static status label."""
    return LABELS.get(status.code, LABELS["unknown"])[language == "de"]


def overall(providers: list[Status], helper: Status) -> str:
    """Only claim green when the helper matches the single enabled healthy provider."""
    active = [p for p in providers if p.code != "disabled"]
    if helper.colour == "red" or any(p.colour == "red" for p in active):
        return "red"
    if (len(active) == 1 and active[0].colour == "green" and helper.colour == "green"
            and helper.instance_id is not None and helper.instance_id == active[0].instance_id):
        return "green"
    return "amber"


def render(providers: list[Status], helper: Status, language: str) -> str:
    """Render a static page with no external assets, scripts, or links."""
    german = language == "de"
    status = overall(providers, helper)
    top = {"green": ("Reported healthy", "Status in Ordnung"), "red": ("Attention needed", "Handlungsbedarf"), "amber": ("Not fully verified", "Nicht vollständig geprüft")}[status][german]
    lines = []
    for index, row in enumerate(providers, 1):
        lines.append(f'<li><span>YouTube Music {index}</span><strong class="{row.colour}">{escape(label(row, language))}</strong></li>')
    if not lines:
        lines.append("<li>" + ("Keine YouTube-Music-Quelle eingerichtet." if german else "No YouTube Music source configured.") + "</li>")
    checked = escape(helper.checked_at or ("Nicht verfügbar" if german else "Not available"))
    title = "Status der Musikquellen" if german else "Music source status"
    helper_title = "Lokaler Home-Assistant-Helfer" if german else "Local Home Assistant helper"
    note = (
        "Die Farben zeigen den gemeldeten Status, nicht einen Wiedergabe- oder Google-Kontotest. "
        "Anmeldung und Aktualisierung erfolgen weiterhin im vorhandenen YTM Cookie Sync Add-on. "
        "Der Helferstatus deckt nur eine Musikquelle ab; keine Aussage über weitere Konten."
        if german else
        "The colors show reported status, not a playback or Google account test. "
        "Sign-in and refresh remain in the existing YTM Cookie Sync app. "
        "The helper status covers only one music source; it does not verify additional accounts."
    )
    refresh = "Aktualisieren" if german else "Refresh"
    help_text = (
        "Zum Anmelden in Home Assistant das YTM-Login-Panel öffnen oder in den Plugin-Einstellungen die Schaltfläche benutzen."
        if german else "To sign in, open the YTM Login panel in Home Assistant or use the button in the plugin settings."
    )
    return f"""<!doctype html><html lang="{language}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>YTM Cookie Sync</title>
<style>body{{margin:0;background:#111827;color:#f1f5f9;font:16px/1.5 system-ui,sans-serif}}main{{max-width:740px;margin:auto;padding:24px}}section{{padding:18px;background:#1f2937;border-radius:16px;margin-bottom:16px}}h1{{font-size:clamp(25px,6vw,42px)}}h2{{margin:0 0 12px;font-size:20px}}.green{{color:#86efac}}.red{{color:#fca5a5}}.amber{{color:#fde68a}}.summary{{font-size:24px;font-weight:700}}ul{{list-style:none;padding:0}}li{{display:flex;justify-content:space-between;gap:12px;padding:8px 0;border-bottom:1px solid #475569}}.foot{{color:#cbd5e1}}a{{color:#bfdbfe;display:inline-block;padding:8px 0}}</style></head>
<body><main><h1>YTM Cookie Sync</h1><section><p class="{status} summary">● {top}</p><p class="foot">{note}</p></section>
<section><h2>{title}</h2><ul>{''.join(lines)}</ul></section><section><h2>{helper_title}</h2>
<p class="{helper.colour}"><strong>● {escape(label(helper, language))}</strong></p><p class="foot">{checked}</p>
<p>{help_text}</p></section><a href="./">{refresh}</a></main></body></html>"""
