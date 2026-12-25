"""Opt-in real MA 2.11 fixture smoke. Only synthetic users and provider statuses.

Run in the official template environment pinned to MA 2.11.0 with pytest installed.
No actual Home Assistant connection, Google account, playback or external submission.
"""

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from music_assistant.helpers.provider_manifest import read_manifest_file
from music_assistant.models.plugin import PluginProvider
from music_assistant.testing import full_mass_context
from music_assistant_models.auth import UserRole
from music_assistant_models.enums import ProviderTier

ROOT = Path(__file__).resolve().parents[1]
DOMAIN = "ytm_cookie_sync_companion"


async def api(mass, token, command, **args):
    async with mass.http_session_no_ssl.post(
        f"{mass.webserver.internal_base_url}/api",
        json={"message_id":"smoke", "command":command, "args":args},
        headers={"Authorization":f"Bearer {token}"},
    ) as response:
        payload = await response.json()
        assert response.status == 200, (command, response.status, str(payload)[:250])
        return payload


async def page(mass, address):
    async with mass.http_session_no_ssl.get(f"{mass.webserver.internal_base_url}/{address}") as response:
        assert response.status == 200, response.status
        assert response.headers["Cache-Control"] == "no-store"
        assert "sandbox" in ";".join(response.headers.getall("Content-Security-Policy"))
        return await response.text()


async def main():
    manifest, problems = await read_manifest_file(ROOT / "providers" / DOMAIN / "manifest.json")
    assert not problems, problems
    assert manifest.page is not None
    assert manifest.page.scope.value == "system.manage"
    print("PASS real MA 2.11 manifest parser", flush=True)

    with (
        tempfile.TemporaryDirectory(prefix="ma-ytm-fixture-") as directory,
        patch("music_assistant.helpers.util.ifaddr.get_adapters", return_value=[]),
    ):
        async with full_mass_context(
            Path(directory), dev_providers_paths=(ROOT / "providers",)
        ) as mass:
            assert mass.get_provider_manifest(DOMAIN).tier == ProviderTier.COMMUNITY
            assert mass.get_provider_manifest(DOMAIN).page is not None
            admin = await mass.webserver.auth.create_user(username="synthetic_admin", role=UserRole.ADMIN)
            token = await mass.webserver.auth.create_token(admin, "synthetic smoke")
            member = await mass.webserver.auth.create_user(username="synthetic_member", role=UserRole.USER)
            member_token = await mass.webserver.auth.create_token(member, "synthetic smoke")
            setup_step = await api(mass, token, "config/providers/setup", provider_domain=DOMAIN)
            error_step = await api(
                mass, token, "config/flows/submit", flow_id=setup_step["flow_id"],
                values={"helper_panel_url":"https://home.example.test/?token=synthetic"},
            )
            assert error_step.get("result") is None
            finish_step = await api(
                mass, token, "config/flows/submit", flow_id=error_step["flow_id"],
                values={"helper_panel_url":"https://home.example.test/ytm_login"},
            )
            instance_id = finish_step["result"]["instance_id"]
            provider = mass.get_provider(instance_id)
            assert isinstance(provider, PluginProvider), type(provider)
            await asyncio.wait_for(provider.initialized.wait(), timeout=12)
            print("PASS real server dev discovery, native setup flow and PluginProvider loading", flush=True)

            entries = await api(mass, token, "config/providers/get_entries", instance_id=instance_id)
            assert any(row["key"] == "check_status" for row in entries)
            action = await api(mass, token, "config/providers/invoke_action",
                               instance_id=instance_id, action="check_status")
            assert "🟡" in action["message"], action
            login_action = await api(mass, token, "config/providers/invoke_action",
                                     instance_id=instance_id, action="open_login")
            assert login_action["open_url"] == "https://home.example.test/ytm_login"
            address = await api(mass, token, "providers/open_page", instance_id=instance_id)
            text = await page(mass, address)
            assert "Not fully verified" in text
            assert "No authenticated Home Assistant connection" in text
            async with mass.http_session_no_ssl.post(f"{mass.webserver.internal_base_url}/{address}") as response:
                assert response.status == 405, response.status
            async with mass.http_session_no_ssl.post(
                f"{mass.webserver.internal_base_url}/api",
                json={"message_id":"member","command":"providers/open_page","args":{"instance_id":instance_id}},
                headers={"Authorization":f"Bearer {member_token}"},
            ) as response:
                assert response.status != 200, "member must not open admin page"
            async with mass.http_session_no_ssl.post(
                f"{mass.webserver.internal_base_url}/api",
                json={"message_id":"member","command":"config/providers/invoke_action",
                      "args":{"instance_id":instance_id,"action":"check_status"}},
                headers={"Authorization":f"Bearer {member_token}"},
            ) as response:
                assert response.status != 200, "member must not invoke admin status action"
            print("PASS native options/actions, HTTPS navigation, authenticated admin page, member refusals and POST rejection", flush=True)

            # The live HTTP route still runs the actual plugin. Only these two data
            # sources are isolated doubles; no real YouTube account or HA is involved.
            synth_id = "ytmusic_synthetic"
            synth = SimpleNamespace(domain="ytmusic", instance_id=synth_id, available=True)
            helper = SimpleNamespace(domain="hass", get_states=AsyncMock())
            original = mass.get_provider
            def configured(name, *args, **kwargs):
                if name == "hass":
                    return helper
                if name == synth_id:
                    return synth
                return original(name, *args, **kwargs)
            rows = [SimpleNamespace(domain="ytmusic", instance_id=synth_id, status="loaded")]
            with (
                patch.object(mass.config, "get_provider_configs", new=AsyncMock(return_value=rows)),
                patch.object(mass, "get_provider", side_effect=configured),
            ):
                def report(state, offset=0):
                    helper.get_states.return_value = [{
                        "entity_id":"sensor.ytm_cookie_sync", "state":state,
                        "attributes":{"last_check":(datetime.now(UTC)+timedelta(minutes=offset)).isoformat(),
                                      "provider_instance":synth_id, "message":"SYNTHETIC_SECRET_MUST_NOT_LEAK"},
                    }]
                report("ok")
                rich = await page(mass, address)
                assert "Reported healthy" in rich and "SYNTHETIC_SECRET_MUST_NOT_LEAK" not in rich
                helper.get_states.assert_awaited_with(entity_ids=["sensor.ytm_cookie_sync"])
                report("login_required")
                assert "Attention needed" in await page(mass, address)
                report("ok", -240)
                assert "Not fully verified" in await page(mass, address)
                print("PASS real native HTTP page with synthetic green, red and stale HA inputs", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
