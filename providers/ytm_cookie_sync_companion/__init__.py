"""Native read-only YTM Cookie Sync companion for Music Assistant 2.11."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from aiohttp import web
from music_assistant_models.auth import Scope
from music_assistant_models.config_entries import ConfigActionResult, ConfigEntry, ConfigValueOption
from music_assistant_models.enums import ConfigEntryType
from music_assistant_models.errors import InsufficientPermissions

from music_assistant.controllers.webserver.helpers.auth_middleware import get_current_user, has_scope
from music_assistant.models.plugin import PluginProvider

from .status import DEFAULT_MAX_AGE, SENSOR, Status, helper_status, label, overall, panel_url, provider_status, render

if TYPE_CHECKING:
    from music_assistant.mass import MusicAssistant
    from music_assistant_models.config_entries import ProviderConfig
    from music_assistant_models.provider import ProviderManifest
    from music_assistant.models import ProviderInstanceType

async def setup(
    mass: MusicAssistant, manifest: ProviderManifest, config: ProviderConfig
) -> ProviderInstanceType:
    """Create the native plugin instance; no login or networking is started here."""
    return YTMCookieSyncCompanion(mass, manifest, config, set())


def _require_admin() -> None:
    """Fail closed for status and login navigation, including direct config actions."""
    user = get_current_user()
    if user is None or not has_scope(user, Scope.SYSTEM_MANAGE):
        raise InsufficientPermissions("Only a server administrator may check the YTM helper")


class YTMCookieSyncCompanion(PluginProvider):
    """Use documented MA and Home Assistant provider APIs for local status only."""

    async def get_config_entries(self) -> tuple[ConfigEntry, ...]:
        """Native options and explicit one-shot actions."""
        return (
            ConfigEntry(key="language", type=ConfigEntryType.STRING, default_value="en", options=[ConfigValueOption("en", "English"), ConfigValueOption("de", "Deutsch")]),
            ConfigEntry(key="max_age_minutes", type=ConfigEntryType.INTEGER, default_value=DEFAULT_MAX_AGE, range=(30, 1440)),
            ConfigEntry(key="check_status", type=ConfigEntryType.ACTION, action="check_status"),
            ConfigEntry(key="open_login", type=ConfigEntryType.ACTION, action="open_login"),
        )

    def _language(self) -> str:
        return "de" if self.get_config_value("language", "en") == "de" else "en"

    def _max_age(self) -> int:
        value = self.get_config_value("max_age_minutes", DEFAULT_MAX_AGE)
        if isinstance(value, int) and not isinstance(value, bool) and 30 <= value <= 1440:
            return value
        return DEFAULT_MAX_AGE

    async def _snapshot(self) -> tuple[list[Status], Status]:
        """Read lifecycle metadata and exactly one existing HA sensor on demand."""
        _require_admin()
        provider_rows: list[Status] = []
        try:
            configs = await self.mass.config.get_provider_configs(
                provider_domain="ytmusic", include_values=False, include_unavailable=True
            )
            for conf in configs:
                if conf.domain != "ytmusic":
                    continue
                instance = self.mass.get_provider(conf.instance_id, return_unavailable=True)
                provider_rows.append(provider_status(conf, instance))
        except Exception:
            # Do not expose exceptions, configuration values, tokens or account names.
            provider_rows = [Status("unknown", "YouTube Music")]
        hass = self.mass.get_provider("hass")
        if hass is None or hass.domain != "hass":
            return provider_rows, Status("not_configured", "YTM Cookie Sync")
        try:
            # Official HA plugin's existing authenticated connection; no extra token,
            # no service calls or state dump, no external Google request.
            states = await asyncio.wait_for(hass.get_states(entity_ids=[SENSOR]), timeout=8)
            helper = helper_status(states, datetime.now(UTC), self._max_age())
        except Exception:
            helper = Status("unknown", "YTM Cookie Sync")
        return provider_rows, helper

    async def handle_config_action(self, action: str) -> ConfigActionResult | None:
        """Check status or open the administrator's existing HTTPS login panel."""
        _require_admin()
        if action == "check_status":
            rows, helper = await self._snapshot()
            colour = overall(rows, helper)
            count = len(rows)
            language = self._language()
            good = sum(p.code == "loaded" for p in rows)
            text = (
                f"{good}/{count} YouTube-Music-Quellen geladen und verfügbar. Helfer: {label(helper, language)}."
                if language == "de"
                else f"{good}/{count} YouTube Music sources loaded and available. Helper: {label(helper, language)}."
            )
            prefix = {"red":"🔴", "amber":"🟡", "green":"🟢"}[colour]
            return ConfigActionResult(message=f"{prefix} {text}")
        if action == "open_login":
            try:
                url = panel_url(self.get_setup_value("helper_panel_url", ""))
            except ValueError:
                url = ""
            if url:
                return ConfigActionResult(open_url=url)
            return ConfigActionResult(
                message="Open the YTM Login panel in Home Assistant; no HTTPS helper link has been configured.",
                translation_key="manual_login",
            )
        return await super().handle_config_action(action)

    async def handle_page_request(self, request: web.Request, path: str) -> web.StreamResponse:
        """Serve the admin-only native provider page with no side effects."""
        _require_admin()
        if path not in {"", "/"}:
            return web.Response(status=404, text="Not found")
        if request.method != "GET":
            return web.Response(status=405, headers={"Allow": "GET"})
        rows, helper = await self._snapshot()
        return web.Response(
            text=render(rows, helper, self._language()), content_type="text/html",
            headers={
                "Cache-Control":"no-store", "Referrer-Policy":"no-referrer",
                "Content-Security-Policy":"default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'",
            },
        )
