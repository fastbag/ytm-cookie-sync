"""Offline safety regression tests for 0.4.1 setup; no HA, MA or Google access."""
import io
import json
from pathlib import Path
import queue
import threading
import unittest
from unittest.mock import Mock, patch, mock_open
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ytm_cookie_sync/rootfs/app"))
import ytm_sync as app
import supervisor as sv

TOKEN = "synthetic-token-not-an-actual-secret"
NEW_TOKEN = "different-synthetic-token-for-tests"
EMAIL = "test@example.invalid"
ENV = {"ma_slug": sv.MA_SLUGS[0], "ma_state": "started", "po_state": "started"}


class SetupTests(unittest.TestCase):
    def service(self, *, dry_run=True, token=TOKEN):
        svc = app.Service.__new__(app.Service)
        svc.opt = {"ma_url": app.DEFAULT_MA_URL, "ma_token": token,
                   "yt_username": EMAIL, "dry_run": dry_run}
        svc.dry_run = dry_run
        svc.env = dict(ENV)
        svc.env_error = ""
        svc.ma = Mock()
        svc.ma.token = token
        svc.browser = Mock()
        svc.browser.login_active.return_value = False
        svc.language = "de"
        svc.t = app.Translator("de")
        svc.state = {"browser_session": "signed in", "provider_state": None,
                     "provider_instance": None, "pushed_fingerprint": "-",
                     "status": "dry_run", "last_refresh_result": None}
        svc.token_state = "ok" if token else "missing"
        svc.setup_job = {"action": None, "state": "idle", "message": ""}
        svc.setup_lock = threading.Lock()
        svc.setup_nonce = "synthetic-csrf-nonce"
        svc.wizard_pending = False
        svc.wizard_activation_queued = False
        svc.commands = queue.Queue()
        svc.auto_finish = False
        svc.login_previous_status = None
        svc.login_ok_since = 0.0
        svc.set_status = Mock()
        svc._verify_browser_only = Mock(return_value={"complete": True, "logged_in": True, "cookie": "synthetic"})
        svc.check = Mock()
        svc.refresh = Mock()
        return svc

    def test_existing_active_never_runs_wizard(self):
        svc = self.service(dry_run=False)
        with patch.object(sv, "environment") as env, patch.object(sv, "save_own_options") as save:
            self.assertTrue(svc.setup_payload()["complete"])
            self.assertFalse(svc.setup_action("install_po", {"confirm": True})["ok"])
            env.assert_not_called()
            save.assert_not_called()

    def test_existing_init_preserves_ma_url_and_language(self):
        options = {"ma_url": app.DEFAULT_MA_URL, "ma_token": TOKEN, "language": "de", "dry_run": False}
        with patch("builtins.open", mock_open(read_data=json.dumps(options))), \
             patch.object(app, "State"), patch.object(app, "Browser"), patch.object(app, "HomeAssistant"), \
             patch.object(app, "MusicAssistant") as ma, patch.object(sv, "environment") as env, \
             patch.object(sv, "ha_language") as ha_lang, patch.object(app, "setup_logging"):
            svc = app.Service()
            ma.assert_called_once_with(app.DEFAULT_MA_URL, TOKEN)
            self.assertEqual(svc.language, "de")
            self.assertFalse(svc.dry_run)
            ha_lang.assert_not_called()
            env.assert_not_called()

    def test_fresh_detection_but_no_silent_server_switch(self):
        apps = {sv.MA_SLUGS[0]: "stopped", sv.MA_SLUGS[1]: "started"}
        with patch.object(sv, "installed_apps", return_value=apps):
            self.assertEqual(sv.environment(preferred=sv.MA_SLUGS[0], preserve=True)["ma_slug"], sv.MA_SLUGS[0])
            self.assertEqual(sv.environment(preferred=sv.MA_SLUGS[0], preserve=False)["ma_slug"], sv.MA_SLUGS[1])
        svc = self.service()
        svc.env["ma_slug"] = sv.MA_SLUGS[1]
        self.assertEqual(svc._ma_url(), app.DEFAULT_MA_URL)
        svc.opt["ma_token"] = ""
        self.assertEqual(svc._ma_url(), f"http://{sv.hostname(sv.MA_SLUGS[1])}:8095")

    def test_get_payload_does_not_expose_email_token_or_change_settings(self):
        svc = self.service()
        with patch.object(sv, "environment", return_value=ENV), patch.object(app.Browser, "peek_signin", return_value=(True, "-")), \
             patch.object(sv, "save_own_options") as save, patch.object(sv, "install_and_start") as install:
            payload = json.dumps(svc.setup_payload())
            self.assertNotIn(TOKEN, payload)
            self.assertNotIn(EMAIL, payload)
            self.assertNotIn("pushed_cookie", payload)
            save.assert_not_called()
            install.assert_not_called()

    def test_wrong_target_never_sends_new_token(self):
        svc = self.service()
        with patch.object(svc, "_prerequisites", return_value=True), patch.object(app, "MusicAssistant") as ma:
            self.assertFalse(svc.setup_action("save_token", {"token": NEW_TOKEN, "target":"wrong:8095"})["ok"])
            ma.assert_not_called()

    def test_failed_save_keeps_existing_runtime_token_and_options(self):
        svc = self.service()
        old_ma = svc.ma
        with patch.object(svc, "_prerequisites", return_value=True), patch.object(app, "MusicAssistant") as ma, \
             patch.object(sv, "save_own_options", side_effect=sv.SupervisorError("synthetic fail")):
            ma.return_value.token = NEW_TOKEN
            self.assertFalse(svc.setup_action("save_token", {"token": NEW_TOKEN,
                           "target":svc._target_label(app.DEFAULT_MA_URL)})["ok"])
            self.assertIs(svc.ma, old_ma)
            self.assertEqual(svc.ma.token, TOKEN)
            self.assertEqual(svc.opt["ma_token"], TOKEN)

    def test_rejected_new_token_never_overwrites_good_old_token(self):
        svc = self.service()
        old = svc.ma
        with patch.object(svc, "_prerequisites", return_value=True), patch.object(app, "MusicAssistant") as ma, \
             patch.object(sv, "save_own_options") as save:
            ma.return_value.token = NEW_TOKEN
            ma.return_value.call.side_effect = app.MAError("Music Assistant rejected the token")
            self.assertEqual(svc.setup_action("save_token", {"token":NEW_TOKEN,"target":svc._target_label(app.DEFAULT_MA_URL)})["message"], "rejected")
            save.assert_not_called()
            self.assertIs(svc.ma, old)

    def test_new_token_and_detected_target_saved_before_runtime_change(self):
        svc = self.service(token="")
        svc.env["ma_slug"] = sv.MA_SLUGS[1]
        url = svc._ma_url()
        old = svc.ma
        with patch.object(svc, "_prerequisites", return_value=True), patch.object(app, "MusicAssistant") as ma, \
             patch.object(sv, "save_own_options") as save:
            ma.return_value.token = NEW_TOKEN
            save.side_effect = lambda changes: self.assertIs(svc.ma, old)
            result = svc.setup_action("save_token", {"token":NEW_TOKEN,"target":svc._target_label(url)})
            self.assertTrue(result["ok"])
            save.assert_called_once_with({"ma_token": NEW_TOKEN, "ma_url":url})
            self.assertIs(svc.ma, ma.return_value)
            self.assertEqual(svc.opt["ma_url"], url)

    def test_install_requires_explicit_confirmation_and_allowlisted_app(self):
        svc = self.service()
        with patch.object(sv, "environment", return_value=ENV), patch.object(app.threading, "Thread") as thread:
            self.assertEqual(svc.setup_action("install_po", {})["message"], "confirmation")
            thread.assert_not_called()
            self.assertTrue(svc.setup_action("install_po", {"confirm":True,"slug":"arbitrary"})["ok"])
            self.assertEqual(thread.call_args.kwargs["args"], ("install_po", sv.MA_SLUGS[0]))
            self.assertEqual(svc.setup_action("install_po", {"confirm":True})["message"], "busy")

    def test_wizard_signin_does_not_activate_or_send_cookies(self):
        svc = self.service()
        svc.wizard_pending = True
        svc.handle("login_done")
        self.assertFalse(svc.wizard_pending)
        self.assertTrue(svc.dry_run)
        svc.check.assert_not_called()
        svc.refresh.assert_not_called()

    def test_unconfirmed_activation_has_no_effect(self):
        svc = self.service()
        with patch.object(sv, "save_own_options") as save:
            self.assertEqual(svc.setup_action("finish", {})["message"], "confirmation")
            svc.wizard_finish()
            svc.refresh.assert_not_called()
            save.assert_not_called()

    def test_activation_rechecks_and_saves_live_mode_only_after_success(self):
        svc = self.service()
        svc.ma.ytmusic_status.return_value = {"exists":False}
        with patch.object(svc, "_prerequisites", return_value=True), \
             patch.object(app.Browser, "peek_signin", return_value=(True, "-")), \
             patch.object(sv, "save_own_options") as save:
            self.assertTrue(svc.setup_action("finish", {"confirm":True})["ok"])
            self.assertEqual(svc.commands.get_nowait(), "wizard_finish")
            def succeed(*args, **kwargs):
                self.assertFalse(svc.dry_run)
                save.assert_not_called()
                svc.state.update(status="ok", last_refresh_result="success")
            svc.refresh.side_effect = succeed
            svc.wizard_finish()
            save.assert_called_once_with({"dry_run":False})
            self.assertFalse(svc.dry_run)
            self.assertFalse(svc.wizard_activation_queued)

    def test_failed_or_ambiguous_activation_remains_test_mode(self):
        for status in [{"exists":True,"enabled":True,"count":2,"instance_id":"one"},{"exists":False}]:
            svc = self.service()
            svc.ma.ytmusic_status.return_value = status
            svc.wizard_activation_queued = True
            with patch.object(svc, "_prerequisites", return_value=True), patch.object(sv, "save_own_options") as save:
                svc.wizard_finish()
                save.assert_not_called()
                self.assertTrue(svc.dry_run)
                if status["exists"]:
                    svc.refresh.assert_not_called()

    def request(self, svc, path="/api/setup/install_po", body=b"{}", **headers):
        handler = app.Handler.__new__(app.Handler)
        handler.path, handler.service = path, svc
        handler.headers = {"Host":"ha.local", "Origin":"https://ha.local", "Sec-Fetch-Site":"same-origin",
                           "Content-Type":"application/json","Content-Length":str(len(body)),
                           "X-YTM-Setup-Token":svc.setup_nonce}
        handler.headers.update(headers)
        handler.rfile = io.BytesIO(body)
        handler._allowed = Mock(return_value=True)
        handler.send_error = Mock()
        handler._json = Mock()
        handler.do_POST()
        return handler

    def test_http_rejects_bad_nonce_path_origin_and_bodies(self):
        svc = self.service()
        svc.setup_action = Mock(return_value={"ok":True})
        cases = [
            ({"X-YTM-Setup-Token":"wrong"}, 403, "/api/setup/install_po", b"{}"),
            ({"Sec-Fetch-Site":"cross-site"}, 403, "/api/setup/install_po", b"{}"),
            ({"Origin":"https://other.invalid","Sec-Fetch-Site":""}, 403, "/api/setup/install_po", b"{}"),
            ({"Host":"bad/host"}, 403, "/api/setup/install_po", b"{}"),
            ({"Content-Length":"9000"}, 413, "/api/setup/install_po", b"{}"),
            ({"Content-Length":"-1"}, 400, "/api/setup/install_po", b"{}"),
            ({"Content-Type":"text/plain"}, 415, "/api/setup/install_po", b"{}"),
            ({}, 404, "/wrong/api/setup/install_po", b"{}"),
            ({}, 404, "/api/setup/evil", b"{}"),
            ({}, 400, "/api/setup/install_po", b"not-json"),
            ({}, 400, "/api/setup/install_po", b"[]"),
        ]
        for headers, code, path, body in cases:
            with self.subTest(headers=headers,path=path):
                h = self.request(svc, path, body, **headers)
                self.assertEqual(h.send_error.call_args.args[0], code)
        svc.setup_action.assert_not_called()
        self.request(svc, "/api/setup/install_po", b'{"confirm":true}')
        svc.setup_action.assert_called_once_with("install_po", {"confirm":True})

    def test_supervisor_blocks_arbitrary_endpoints_and_redirects(self):
        with patch.object(sv, "_token") as tok, patch.object(sv.urllib.request, "build_opener") as opener:
            with self.assertRaises(sv.SupervisorError):
                sv.call("POST", "/addons/unknown/install", {})
            tok.assert_not_called()
            opener.assert_not_called()
        with patch.object(sv, "_token", return_value=TOKEN), patch.object(sv.urllib.request, "build_opener") as opener:
            opener.return_value.open.side_effect = sv.urllib.error.HTTPError("http://supervisor/addons", 302,"redirect",{},None)
            with self.assertRaisesRegex(sv.SupervisorError, "302"):
                sv.call("GET", "/addons")
            self.assertIsInstance(opener.call_args.args[0], sv.urllib.request.ProxyHandler)
            self.assertIsInstance(opener.call_args.args[1], sv.NoRedirect)
            self.assertIsNone(sv.NoRedirect().redirect_request(None,None,None,None,None))

    def test_supervisor_merges_only_own_options_and_po_install_is_fixed(self):
        old = {"ma_token":TOKEN,"keep":"value"}
        with patch.object(sv, "own_options", return_value=old), patch.object(sv, "call") as call:
            sv.save_own_options({"dry_run":False})
            call.assert_called_once_with("POST", "/addons/self/options", {"options":{"ma_token":TOKEN,"keep":"value","dry_run":False}})
            self.assertEqual(old, {"ma_token":TOKEN,"keep":"value"})
            with self.assertRaises(sv.SupervisorError):
                sv.save_own_options({"arbitrary": 1})
        with patch.object(sv, "installed_apps") as apps:
            with self.assertRaises(sv.SupervisorError):
                sv.install_and_start("arbitrary")
            apps.assert_not_called()


if __name__ == "__main__":
    unittest.main()
