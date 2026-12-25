"""Offline MA 2.11 contract tests of the actual plugin entry points.

The server and model modules are explicit synthetic doubles. This suite is not
a claim of a genuine server boot or frontend marketplace installation.
"""

from __future__ import annotations

import asyncio
import importlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import AsyncMock, Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "providers"))


@dataclass
class Entry:
    key: str
    type: object
    default_value: object = None
    required: bool = True
    options: object = None
    range: object = None
    action: object = None
    value: object = None


@dataclass
class Action:
    message: str | None = None
    open_url: str | None = None
    translation_key: str | None = None


@dataclass
class Option:
    value: str
    title: str


class Type(StrEnum):
    STRING = "string"
    INTEGER = "integer"
    ACTION = "action"


class Scope(StrEnum):
    SYSTEM_MANAGE = "system.manage"


class InsufficientPermissions(Exception):
    pass


class SetupFlowError(Exception):
    pass


class ActionUnavailable(Exception):
    pass


class PluginProvider:
    def __init__(self, mass, manifest, config, features):
        self.mass, self.manifest, self.config, self.features = mass, manifest, config, features
        self.options = {}
        self.setup_values = {}

    def get_config_value(self, key, default=None):
        return self.options.get(key, default)

    def get_setup_value(self, key, default=None):
        return self.setup_values.get(key, default)

    async def handle_config_action(self, action):
        raise ActionUnavailable(action)


admin = True


def module(name, **values):
    mod = types.ModuleType(name)
    mod.__dict__.update(values)
    sys.modules[name] = mod
    return mod


module("music_assistant_models")
module("music_assistant_models.auth", Scope=Scope)
module("music_assistant_models.config_entries", ConfigActionResult=Action, ConfigEntry=Entry, ConfigValueOption=Option)
module("music_assistant_models.enums", ConfigEntryType=Type)
module("music_assistant_models.errors", InsufficientPermissions=InsufficientPermissions)
module("music_assistant")
module("music_assistant.controllers")
module("music_assistant.controllers.webserver")
module("music_assistant.controllers.webserver.helpers")
module(
    "music_assistant.controllers.webserver.helpers.auth_middleware",
    get_current_user=lambda: "ADMIN" if admin else "member",
    has_scope=lambda user, scope: user == "ADMIN" and scope == Scope.SYSTEM_MANAGE,
)
module("music_assistant.models")
module("music_assistant.models.plugin", PluginProvider=PluginProvider)
module("music_assistant.models.setup_flow", SetupFlowError=SetupFlowError)

plugin = importlib.import_module("ytm_cookie_sync_companion")
flow = importlib.import_module("ytm_cookie_sync_companion.setup_flow")
status = importlib.import_module("ytm_cookie_sync_companion.status")


def now_iso(offset=0):
    return (datetime.now(UTC) + timedelta(minutes=offset)).isoformat()


def helper(code="ok", stamp=None):
    return {
        "entity_id": status.SENSOR,
        "state": code,
        "attributes": {"last_check": stamp or now_iso(), "provider_instance":"ytmusic_one", "cookie":"PRIVATE_COOKIE", "message":"PRIVATE_MESSAGE"},
    }


class Config:
    def __init__(self, instance_id, state, domain="ytmusic"):
        self.instance_id, self.status, self.domain = instance_id, state, domain

    @property
    def setup_data(self):
        raise AssertionError("Never read setup credentials")

    @property
    def values(self):
        raise AssertionError("Never read config values")

    @property
    def last_error(self):
        raise AssertionError("Never read raw error")

    @property
    def name(self):
        raise AssertionError("Never read account name")


class NativeEntryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        global admin
        admin = True
        self.configs = [Config("ytmusic_one", "loaded")]
        self.hass = types.SimpleNamespace(
            domain="hass", get_states=AsyncMock(return_value=[helper()])
        )
        self.loaded = types.SimpleNamespace(instance_id="ytmusic_one", available=True)
        self.mass = Mock()
        self.mass.config.get_provider_configs = AsyncMock(return_value=self.configs)
        self.mass.get_provider.side_effect = lambda name, *a, **kw: {
            "hass":self.hass, "ytmusic_one":self.loaded
        }.get(name)
        manifest = json.loads((ROOT / "providers/ytm_cookie_sync_companion/manifest.json").read_text())
        self.instance = await plugin.setup(self.mass, manifest, Mock())
        self.get = types.SimpleNamespace(method="GET")

    async def test_native_entry_green_read_only(self):
        response = await self.instance.handle_page_request(self.get, "")
        self.assertEqual(response.status, 200)
        self.assertIn("Reported healthy", response.text)
        self.assertIn('class="green"', response.text)
        self.assertNotIn("PRIVATE_COOKIE", response.text)
        self.assertNotIn("PRIVATE_MESSAGE", response.text)
        self.mass.config.get_provider_configs.assert_awaited_once_with(
            provider_domain="ytmusic", include_values=False, include_unavailable=True
        )
        self.hass.get_states.assert_awaited_once_with(entity_ids=["sensor.ytm_cookie_sync"])
        self.assertEqual(self.mass.method_calls[0][0], "config.get_provider_configs")
        self.assertIn("default-src 'none'", response.headers["Content-Security-Policy"])
        self.assertEqual(self.instance.features, set())

    async def test_config_actions_and_german(self):
        entries = await self.instance.get_config_entries()
        self.assertEqual({e.action for e in entries if e.action}, {"check_status", "open_login"})
        self.instance.options["language"] = "de"
        answer = await self.instance.handle_config_action("check_status")
        self.assertTrue(answer.message.startswith("🟢"))
        self.assertIn("1/1", answer.message)
        response = await self.instance.handle_page_request(self.get, "")
        self.assertIn("Status in Ordnung", response.text)
        self.instance.setup_values["helper_panel_url"] = "https://home.example.test/ytm_login"
        self.assertEqual((await self.instance.handle_config_action("open_login")).open_url, "https://home.example.test/ytm_login")

    async def test_auth_failure_red_even_if_other_provider_loaded(self):
        self.configs.append(Config("ytmusic_two", "auth_required"))
        self.hass.get_states.return_value = [helper("login_required")]
        response = await self.instance.handle_page_request(self.get, "")
        self.assertIn("Attention needed", response.text)
        self.assertIn("Authentication required", response.text)
        self.assertNotIn("Reported healthy", response.text)

    async def test_loaded_but_unavailable_red(self):
        self.loaded.available = False
        response = await self.instance.handle_page_request(self.get, "")
        self.assertIn("Unavailable", response.text)
        self.assertIn("Attention needed", response.text)

    async def test_stale_is_never_green(self):
        self.hass.get_states.return_value = [helper("ok", now_iso(-180))]
        response = await self.instance.handle_page_request(self.get, "")
        self.assertIn("Not fully verified", response.text)
        self.assertIn("too old or invalid", response.text)

    async def test_no_helper_is_amber(self):
        self.hass = None
        response = await self.instance.handle_page_request(self.get, "")
        self.assertIn("Not fully verified", response.text)
        self.assertIn("No authenticated Home Assistant connection", response.text)

    async def test_ha_exception_no_secret(self):
        self.hass.get_states.side_effect = RuntimeError("PRIVATE_TOKEN")
        response = await self.instance.handle_page_request(self.get, "")
        self.assertIn("Not fully verified", response.text)
        self.assertNotIn("PRIVATE_TOKEN", response.text)

    async def test_admin_only_and_safe_methods(self):
        global admin
        admin = False
        with self.assertRaises(InsufficientPermissions):
            await self.instance.handle_page_request(self.get, "")
        with self.assertRaises(InsufficientPermissions):
            await self.instance.handle_config_action("open_login")
        with self.assertRaises(InsufficientPermissions):
            await self.instance.handle_config_action("check_status")
        self.mass.config.get_provider_configs.assert_not_awaited()
        self.hass.get_states.assert_not_awaited()
        admin = True
        self.assertEqual((await self.instance.handle_page_request(types.SimpleNamespace(method="POST"), "")).status, 405)
        self.assertEqual((await self.instance.handle_page_request(self.get, "other")).status, 404)
        self.mass.config.get_provider_configs.assert_not_awaited()

    async def test_native_setup_validation(self):
        session = Mock()
        session.context.setup_data = {}
        session.form = AsyncMock(side_effect=[
            {"helper_panel_url":"https://user:SECRET@home.example.test"},
            {"helper_panel_url":"https://home.example.test/ytm_login"},
        ])
        session.finish = AsyncMock()
        await flow.run_setup(session)
        session.finish.assert_awaited_once_with({"helper_panel_url":"https://home.example.test/ytm_login"})
        calls = session.form.await_args_list
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1].kwargs["errors"], {"helper_panel_url":"invalid_panel_url"})
        self.assertEqual(calls[1].args[0][0].value, "")


class PureContractTests(unittest.TestCase):
    def test_bad_timestamps_unknown_or_stale(self):
        for stamp in ("not-a-date", "2026-12-25T01:00:00", now_iso(30)):
            with self.subTest(stamp=stamp):
                self.assertEqual(status.helper_status([helper("ok", stamp)], datetime.now(UTC), 90).code, "stale")

    def test_other_sensor_and_duplicate_not_used(self):
        evil = {"entity_id": "sensor.other", "state":"ok"}
        self.assertEqual(status.helper_status([evil], datetime.now(UTC), 90).code, "unknown")
        self.assertEqual(status.helper_status([helper(), helper()], datetime.now(UTC), 90).code, "unknown")

    def test_disabled_and_empty_not_green(self):
        helper_ok = status.Status("ok", "helper")
        self.assertEqual(status.overall([], helper_ok), "amber")
        self.assertEqual(status.overall([status.Status("disabled", "provider")], helper_ok), "amber")

    def test_multi_account_or_unmatched_helper_never_aggregate_green(self):
        helper_ok = status.Status("ok", "helper", instance_id="one")
        one = status.Status("loaded", "provider", instance_id="one")
        two = status.Status("loaded", "provider", instance_id="two")
        self.assertEqual(status.overall([one], helper_ok), "green")
        self.assertEqual(status.overall([two], helper_ok), "amber")
        self.assertEqual(status.overall([one, two], helper_ok), "amber")

    def test_fallback_instance_rejected(self):
        conf = Config("one", "loaded")
        other = types.SimpleNamespace(instance_id="two", available=True)
        self.assertEqual(status.provider_status(conf, other).code, "unavailable")

    def test_link_validation(self):
        for value in ("http://home.example.test", "https://user:pass@home.example.test", "https://home.example.test/?token=xyz", "https://home.example.test/#token", "https://home.example.test/api/hassio_ingress/credential", "https://home.example.test/provider_page/secret", "javascript:alert(1)", "https://home.example.test\\@evil.example.test"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                status.panel_url(value)
        self.assertEqual(status.panel_url(""), "")
        self.assertEqual(status.panel_url("https://home.example.test/ytm_login"), "https://home.example.test/ytm_login")

    def test_manifest(self):
        manifest = json.loads((ROOT / "providers/ytm_cookie_sync_companion/manifest.json").read_text())
        self.assertEqual(manifest["domain"], "ytm_cookie_sync_companion")
        self.assertEqual(manifest["type"], "plugin")
        self.assertEqual(manifest["provides"], [])
        self.assertEqual(manifest["requirements"], [])
        self.assertFalse(manifest["self_service"])
        self.assertEqual(manifest["page"]["scope"], "system.manage")
