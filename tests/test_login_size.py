"""Offline tests: the sign-in window takes the size of the screen it is shown on, within limits."""
import http.client
import json
from pathlib import Path
import subprocess
import sys
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import panel_lab

app = panel_lab.import_app(Path(__file__).resolve().parents[1] / "ytm_cookie_sync/rootfs/app")


class ResizeTests(unittest.TestCase):
    def setUp(self):
        self.browser = app.Browser.__new__(app.Browser)
        self.browser.size_lock = threading.Lock()
        self.browser.login_active = Mock(return_value=True)
        self.run = patch.object(app.subprocess, "run", return_value=SimpleNamespace(returncode=0)).start()
        patch.object(app, "_as_chrome_user", side_effect=lambda cmd: ["as-chrome", *cmd]).start()
        self.addCleanup(patch.stopall)

    def size(self):
        return self.run.call_args.args[0][-2:]

    def test_phone_size_is_passed_on_as_the_browser_user_without_secrets(self):
        with patch.dict(app.os.environ, {"SUPERVISOR_TOKEN": "synthetic-secret"}):
            self.assertIs(self.browser.resize_login(390, 584), True)
        self.assertEqual(self.size(), ["390", "584"])
        self.assertEqual(self.run.call_args.args[0][0], "as-chrome")
        self.assertEqual(set(self.run.call_args.kwargs["env"]), {"DISPLAY", "PATH"})

    def test_size_stays_within_what_the_display_can_do(self):
        for asked, used in (((5000, 5000), ["1280", "900"]), ((1, -7), ["240", "240"]), ((10 ** 30, 500), ["1280", "500"])):
            with self.subTest(asked=asked):
                self.browser.resize_login(*asked)
                self.assertEqual(self.size(), used)

    def test_nothing_happens_without_a_sign_in_window(self):
        self.browser.login_active.return_value = False
        self.assertIs(self.browser.resize_login(390, 584), False)
        self.run.assert_not_called()

    def test_failures_are_reported_and_never_raised(self):
        self.run.return_value.returncode = 1
        self.assertIs(self.browser.resize_login(390, 584), False)
        for error in (OSError("synthetic"), subprocess.TimeoutExpired("screen.py", 30)):
            self.run.side_effect = error
            self.assertIs(self.browser.resize_login(390, 584), False)
        self.assertFalse(self.browser.size_lock.locked())


class EndpointTests(unittest.TestCase):
    def setUp(self):
        self.browser = SimpleNamespace(resize_login=Mock(return_value=True))
        patcher = patch.object(app.Handler, "service", SimpleNamespace(browser=self.browser))
        patcher.start()
        self.addCleanup(patcher.stop)
        server = panel_lab.Server(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.port = server.server_address[1]

    def post(self, body, path="/api/view", **headers):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request("POST", path, body, {"Content-Type": "application/json", **headers})
        resp = conn.getresponse()
        data = resp.read()
        conn.close()
        return resp.status, data

    def test_size_from_the_panel_also_through_the_ingress_path(self):
        for path in ("/api/view", "/api/hassio_ingress/synthetic/api/view"):
            status, data = self.post('{"width": 390, "height": 584}', path)
            self.assertEqual((status, json.loads(data)), (200, {"ok": True}))
        self.browser.resize_login.assert_called_with(390, 584)

    def test_everything_else_is_refused(self):
        for body, headers, status in (
                ('{"width": "390", "height": 584}', {}, 400), ('{"width": 390.5, "height": 584}', {}, 400),
                ('{"width": true, "height": 584}', {}, 400), ('{"width": 390}', {}, 400), ("[390, 584]", {}, 400),
                ("not json", {}, 400), ("", {}, 400),
                # Refused before the body is read. Sent without one: Windows may cut such a connection before the answer arrives.
                ("", {"Content-Type": "text/plain"}, 415), ("", {"Origin": "https://example.invalid"}, 403),
                ("", {"Sec-Fetch-Site": "cross-site"}, 403)):
            with self.subTest(body=body, headers=headers):
                self.assertEqual(self.post(body, **headers)[0], status)
        self.browser.resize_login.assert_not_called()


if __name__ == "__main__":
    unittest.main()
