"""The version displayed is from the running build, independent of stored state."""
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

import panel_lab

app = panel_lab.import_app(Path(__file__).resolve().parents[1] / "ytm_cookie_sync/rootfs/app")


class BuildVersionTests(unittest.TestCase):
    def test_build_manifest_is_authoritative(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = Path(tmp) / "addon-config.yaml"
            self.assertIsNone(app.read_build_version(manifest))
            manifest.write_text('name: "YTM Cookie Sync"\nversion: "9.8.7"\noptions:\n  version: "8.7.6"\n')
            self.assertEqual(app.read_build_version(manifest), "9.8.7")
            manifest.write_text('version: "1.2.3"\nversion: "9.8.7"\n')
            self.assertIsNone(app.read_build_version(manifest))
            manifest.write_text('version: "0.4.4b3"\n')     # test builds carry a suffix
            self.assertEqual(app.read_build_version(manifest), "0.4.4b3")
            manifest.write_text('version: "unknown"\n')
            self.assertIsNone(app.read_build_version(manifest))

    def test_version_of_this_release_is_readable(self):
        config = Path(__file__).resolve().parents[1] / "ytm_cookie_sync/config.yaml"
        if not config.exists():     # inside the image only the baked copy is there
            config = Path(app.__file__).with_name("addon-config.yaml")
        self.assertIsNotNone(app.read_build_version(config))

    def test_status_uses_current_build_even_if_old_persisted_state_has_version(self):
        service = app.Service.__new__(app.Service)
        service.state = SimpleNamespace(public=lambda: {"addon_version": "0.0.1"})
        service.browser = SimpleNamespace(login_active=lambda: False)
        service.dry_run = True
        service.language = "de"
        service.t = lambda key: "%Y"
        for version in ("9.8.7", None):
            with self.subTest(version=version), patch.object(app, "BUILD_VERSION", version):
                status = service.status_payload()
                self.assertEqual(status["addon_version"], version)
                self.assertTrue(status["dry_run"])
                self.assertFalse(status["login_active"])
