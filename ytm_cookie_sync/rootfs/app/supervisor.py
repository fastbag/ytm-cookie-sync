"""Restricted Home Assistant Supervisor client used by the setup wizard."""
from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.request

log = logging.getLogger("ytm_sync")
MA_REPOSITORY = "https://github.com/music-assistant/home-assistant-addon"
MA_REPO_SLUG = "d5369777"
MA_SLUGS = ("d5369777_music_assistant", "d5369777_music_assistant_beta",
            "d5369777_music_assistant_nightly", "d5369777_music_assistant_dev")
PO_SLUG = "d5369777_ytm_po_token_generator"
GET_PATHS = ("/addons", "/store/repositories", "/addons/self/info", "/core/api/config")
POST_PATHS = ("/store/repositories", "/addons/self/options", f"/store/addons/{PO_SLUG}/install",
              f"/addons/{PO_SLUG}/start", *(f"/addons/{slug}/start" for slug in MA_SLUGS))
OPTION_KEYS = {"ma_token", "ma_url", "yt_username", "dry_run"}


class SupervisorError(Exception):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _token() -> str:
    tok = os.environ.get("SUPERVISOR_TOKEN", "")
    if not tok:
        try:
            with open("/run/s6/container_environment/SUPERVISOR_TOKEN", encoding="utf-8") as fh:
                tok = fh.read().strip()
        except OSError:
            pass
    return tok


def call(method: str, path: str, body: dict | None = None, timeout: float = 30) -> dict:
    if not ((method == "GET" and path in GET_PATHS) or (method == "POST" and path in POST_PATHS)):
        raise SupervisorError("unsupported Supervisor action")
    tok = _token()
    if not tok:
        raise SupervisorError("no Supervisor token")
    req = urllib.request.Request(
        f"http://supervisor{path}", method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"})
    try:
        # Never route a Supervisor credential through an HTTP redirect or proxy.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        with opener.open(req, timeout=timeout) as resp:
            data = json.loads(resp.read(2_000_000) or b"{}")
    except urllib.error.HTTPError as err:
        raise SupervisorError(f"Supervisor HTTP {err.code}") from None
    except (urllib.error.URLError, OSError, ValueError):
        raise SupervisorError("Supervisor request failed") from None
    if not isinstance(data, dict):
        raise SupervisorError("unexpected Supervisor response")
    if "result" not in data:
        return data
    if data.get("result") != "ok":
        raise SupervisorError("Supervisor action failed")
    return data.get("data") or {}


def hostname(slug: str) -> str:
    if slug not in MA_SLUGS:
        raise SupervisorError("unsupported MA app")
    return slug.replace("_", "-")


def installed_apps() -> dict[str, str]:
    return {a["slug"]: a.get("state", "unknown") for a in call("GET", "/addons").get("addons", [])
            if isinstance(a, dict) and a.get("slug") in (*MA_SLUGS, PO_SLUG)}


def environment(preferred: str | None = None, preserve: bool = False) -> dict:
    """Prefer the configured server. Detect another channel only for fresh setup."""
    apps = installed_apps()
    if preserve:
        ma_slug = preferred if preferred in apps else None
    elif preferred in apps and apps[preferred] == "started":
        ma_slug = preferred
    else:
        ma_slug = next((s for s in MA_SLUGS if apps.get(s) == "started"), None) or next((s for s in MA_SLUGS if s in apps), None)
    return {"ma_slug": ma_slug, "ma_state": apps.get(ma_slug), "po_state": apps.get(PO_SLUG)}


def ensure_repository() -> None:
    repos = call("GET", "/store/repositories")
    repos = repos if isinstance(repos, list) else repos.get("repositories", [])
    if any(r.get("slug") == MA_REPO_SLUG or (r.get("source") or "").rstrip("/") == MA_REPOSITORY
           for r in repos if isinstance(r, dict)):
        return
    call("POST", "/store/repositories", {"repository": MA_REPOSITORY}, timeout=120)


def install_and_start(slug: str) -> None:
    """Only the fixed PO Token Generator can be installed."""
    if slug != PO_SLUG:
        raise SupervisorError("unsupported install")
    apps = installed_apps()
    if slug not in apps:
        ensure_repository()
        call("POST", f"/store/addons/{PO_SLUG}/install", {}, timeout=1800)
        apps = installed_apps()
    if apps.get(slug) != "started":
        call("POST", f"/addons/{PO_SLUG}/start", {}, timeout=600)


def start_ma(slug: str) -> None:
    if slug not in MA_SLUGS or slug not in installed_apps():
        raise SupervisorError("unsupported or missing MA app")
    call("POST", f"/addons/{slug}/start", {}, timeout=600)


def own_options() -> dict:
    opts = call("GET", "/addons/self/info").get("options")
    if not isinstance(opts, dict):
        raise SupervisorError("unable to read existing options")
    return opts


def save_own_options(changes: dict) -> dict:
    """Merge explicitly requested keys into our own options, preserving every other key."""
    if not set(changes) <= OPTION_KEYS:
        raise SupervisorError("unsupported option")
    opts = dict(own_options())
    opts.update(changes)
    call("POST", "/addons/self/options", {"options": opts})
    return opts


def ha_language() -> str:
    try:
        return (call("GET", "/core/api/config").get("language") or "en")[:2]
    except SupervisorError:
        return "en"
