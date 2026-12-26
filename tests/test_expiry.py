"""Offline tests: noticing an expired session, and telling the user until it is settled."""
from datetime import datetime
import http.server
from pathlib import Path
import sys
import tempfile
import threading
import types
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ytm_cookie_sync/rootfs/app"))
import ytm_sync as app

INSTANCE = "ytmusic--synthetic"
CREATE, DISMISS = "services/persistent_notification/create", "services/persistent_notification/dismiss"
PHONE = "services/notify/mobile_app_synthetic"


class FakeHomeAssistant(app.HomeAssistant):
    """The real class on a connection that can be down; notifications do not survive a restart."""

    def __init__(self, notify_service):
        with patch.dict("os.environ", {"SUPERVISOR_TOKEN": "synthetic"}):
            super().__init__(notify_service, app.Translator("en"))
        self.up, self.calls, self.shown, self.states = True, [], None, []

    def _call(self, _method, path, body=None):
        if not self.up:
            return False
        self.calls.append((path, body))
        if path == CREATE:
            self.shown = body["title"]
        elif path == DISMISS:
            self.shown = None
        elif path.startswith("states/") and self.states[-1:] != [body["state"]]:
            self.states.append(body["state"])
        return True

    def sensor_missing(self):
        return self.up and not self.states

    def restart(self):
        self.shown, self.states = None, []

    def phone(self):
        return [body["message"] for path, body in self.calls if path.startswith("services/notify/")]


class ExpiryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.now = 1_800_000_000.0
        clock = types.SimpleNamespace(time=lambda: self.now, sleep=lambda _s: None)
        test = self

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return cls.fromtimestamp(test.now, tz)

        self.sent_ok = True
        for patcher in (patch.object(app, "STATE_FILE", str(Path(folder.name, "state.json"))),
                        patch.object(app, "time", clock), patch.object(app, "datetime", Clock),
                        patch.object(app, "deep_check", side_effect=lambda *_: self.sent_ok)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.ma_ok, self.browser_ok, self.unclear = True, True, False
        self.svc = self.service()

    def service(self, notify_service="notify.mobile_app_synthetic"):
        svc = app.Service.__new__(app.Service)
        svc.opt, svc.dry_run, svc.deep_hours, svc.max_retries = {}, False, 12, 3
        svc.t, svc.state, svc.ha = app.Translator("en"), app.State(), FakeHomeAssistant(notify_service)
        svc.wizard_pending = svc.auto_finish = False
        svc.login_previous_status, svc.ma_reachable = None, True
        svc.next_ma_poll, svc.next_sensor_check = float("inf"), 0
        svc.browser = Mock(ua="", lang="en-US")
        svc.browser.cleanup_closed_login.return_value = svc.browser.login_active.return_value = False
        svc.browser.export_cookies.side_effect = lambda: {
            "logged_in": self.browser_ok and not self.unclear, "complete": True, "check_failed": self.unclear,
            "consent": False, "cookie": "C=own"}
        svc.ma = Mock()
        svc.ma.ytmusic_status.side_effect = lambda *_: {
            "exists": True, "instance_id": INSTANCE, "enabled": True, "loaded": self.ma_ok,
            "available": self.ma_ok, "last_error": None if self.ma_ok else "error", "setup_failed": False}

        def push(*_):
            self.ma_ok = True
            return True, "accepted"
        svc.ma.push_cookie.side_effect = push
        return svc

    def minutes(self, count, svc=None):
        """What the main loop does, once a minute; Music Assistant is checked every 30."""
        svc = svc or self.svc
        for _ in range(count):
            self.now += 60
            svc._tick(None, float("inf"))
            svc._deliver_notice()
            if int(self.now) % 1800 == 0:
                svc.check()

    def expire(self):
        self.ma_ok = self.browser_ok = False
        self.minutes(30)
        self.assertEqual(self.svc.state["status"], "login_required")

    def test_the_request_stays_until_the_user_signed_in(self):
        self.expire()
        text = self.svc.state["message"]
        self.minutes(6 * 60)
        self.assertEqual((self.svc.state["status"], self.svc.state["message"]), ("login_required", text))
        self.assertEqual(len(self.svc.ha.phone()), 1)
        self.browser_ok = True
        self.svc.handle("login_done")
        self.assertEqual(self.svc.state["status"], "ok")
        self.assertIsNone(self.svc.ha.shown)
        self.assertEqual(self.svc.ha.phone()[1:], ["clear_notification"])
        self.assertIsNone(self.svc.state["notice"])

    def test_one_reminder_a_day_and_no_flapping(self):
        self.expire()
        self.minutes(49 * 60)
        self.assertEqual(len(self.svc.ha.phone()), 3)
        self.assertEqual(self.svc.ha.states[-2:], ["refreshing", "login_required"])
        self.assertEqual(self.svc.ha.states.count("login_required"), 1)

    def test_back_after_music_assistant_was_gone(self):
        self.expire()
        status = self.svc.ma.ytmusic_status.side_effect
        self.svc.ma.ytmusic_status.side_effect = app.MAError("Music Assistant unreachable")
        self.svc.check()
        self.assertEqual(self.svc.state["status"], "ma_error")
        self.svc.ma.ytmusic_status.side_effect = status
        self.svc.check()
        self.assertEqual(self.svc.state["status"], "login_required")
        self.assertIn("Manual view, then Start sign-in", self.svc.state["message"])
        self.assertIn("Sign-in help", self.svc.state["message"])
        self.assertNotIn("starts automatically", self.svc.state["message"])

    def test_message_reaches_the_user_after_an_outage(self):
        self.svc.ha.up = False
        self.expire()
        self.minutes(20)
        self.assertEqual((self.svc.ha.shown, self.svc.ha.phone()), (None, []))
        self.svc.ha.up = True
        self.minutes(40)
        self.assertEqual(self.svc.ha.shown, "YouTube Music: sign-in required")
        self.assertEqual(len(self.svc.ha.phone()), 1)

    def test_message_survives_restarts(self):
        self.expire()
        self.svc.ha.restart()
        self.minutes(2)
        self.assertEqual(self.svc.ha.shown, "YouTube Music: sign-in required")
        self.assertEqual(len(self.svc.ha.phone()), 1, "the phone still has it")
        self.svc.ha.up = False
        self.svc.announce("login_required", "again", "text")
        after = self.service()  # the app restarts and reads its state file
        self.minutes(5, after)
        self.assertEqual((after.ha.shown, len(after.ha.phone())), ("again", 1))

    def test_the_main_loop_delivers(self):
        self.svc.ha.up = False
        self.svc.announce("login_required", "waiting", "text")
        self.svc.ha.up, self.svc.ha.states = True, ["login_required"]
        self.now += 120
        self.svc.language, self.svc.interval = "en", 1800
        self.svc.commands = Mock()
        self.svc.commands.get.side_effect = [app.queue.Empty(), "__stop__"]
        with patch.object(app, "ThreadingServer"), patch.object(app.threading, "Thread"), \
                patch.object(app.signal, "signal"), patch.object(self.svc, "validate_token"):
            self.svc.run()
        self.assertEqual((self.svc.ha.shown, len(self.svc.ha.phone())), ("waiting", 1))

    def refuse_token(self, svc=None, error="Music Assistant rejected the token"):
        ma = (svc or self.svc).ma.ytmusic_status
        working, ma.side_effect = ma.side_effect, app.MAError(error)
        return lambda: setattr(ma, "side_effect", working)

    def test_an_expired_token_is_told_once(self):
        self.svc.opt["ma_token"] = "old"
        restore = self.refuse_token()
        self.minutes(5 * 24 * 60)
        self.assertEqual((self.svc.state["status"], self.svc.token_state), ("ma_error", "rejected"))
        self.assertIn("ma_token", self.svc.state["message"])
        self.assertEqual(len(self.svc.ha.phone()), 1)
        self.assertEqual([path for path, _ in self.svc.ha.calls].count(CREATE), 1)
        self.svc.ha.restart()
        self.minutes(2)
        self.assertEqual(self.svc.ha.shown, "YouTube Music: new Music Assistant token needed")
        self.assertEqual(len(self.svc.ha.phone()), 1)
        restore()
        self.minutes(30)
        self.assertEqual((self.svc.state["status"], self.svc.token_state), ("ok", "ok"))
        self.assertIsNone(self.svc.ha.shown)
        self.assertEqual(self.svc.ha.phone()[1:], ["clear_notification"])
        self.refuse_token()
        self.minutes(30)
        self.assertEqual(len(self.svc.ha.phone()), 3, "the next expiry is news again")

    def test_restart_is_no_news_but_another_bad_token_is(self):
        self.svc.opt["ma_token"] = "old"
        self.refuse_token()
        self.minutes(30)
        for token, messages in (("old", 0), ("also-bad", 1)):
            after = self.service()
            after.opt["ma_token"] = token
            self.refuse_token(after)
            self.minutes(60, after)
            self.assertEqual(len(after.ha.phone()), messages, token)
        self.assertNotIn("also-bad", Path(app.STATE_FILE).read_text(encoding="utf-8"))

    def test_an_outage_is_no_expired_token(self):
        for error in ("Music Assistant unreachable", "Connection to Music Assistant lost",
                      "Music Assistant unreachable (token not checked)"):
            restore = self.refuse_token(error=error)
            self.minutes(60)
            self.assertEqual(self.svc.state["status"], "ma_error")
            restore()
        self.assertEqual(self.svc.ha.phone(), [])
        self.assertIsNone(self.svc.ha.shown)

    def test_the_sign_in_request_returns_after_the_token(self):
        self.expire()
        restore = self.refuse_token()
        self.minutes(60)
        self.assertEqual(self.svc.ha.shown, "YouTube Music: new Music Assistant token needed")
        restore()
        self.minutes(30)
        self.assertEqual(self.svc.state["status"], "login_required")
        self.assertEqual(self.svc.ha.shown, "YouTube Music: sign-in required")
        self.minutes(5 * 60)
        self.assertEqual(sum("sign-in" in m or "signed in" in m for m in self.svc.ha.phone()), 2)

    def test_the_token_message_goes_even_if_youtube_fails_next(self):
        restore = self.refuse_token()
        self.minutes(30)
        restore()
        self.ma_ok, self.unclear = False, True
        self.minutes(30)
        self.assertEqual(self.svc.state["status"], "error")
        self.assertIsNone(self.svc.ha.shown)

    def test_a_wrong_phone_service_is_not_tried_forever(self):
        def refuse_phone(_method, path, _body=None):
            tried.append(path)
            return path != PHONE
        tried = []
        with patch.object(self.svc.ha, "_call", side_effect=refuse_phone), \
                patch.object(self.svc.ha, "sensor_missing", return_value=False):
            self.expire()
            self.minutes(12 * 60)
        self.assertEqual(tried.count(PHONE), app.NOTICE_TRIES)
        self.assertEqual(tried.count(CREATE), 1)

    def test_only_companion_apps_get_the_clear_command(self):
        self.svc = self.service("notify.telegram")
        self.expire()
        self.ma_ok = True
        self.minutes(30)
        self.assertEqual(self.svc.state["status"], "ok")
        self.assertNotIn("clear_notification", self.svc.ha.phone())
        self.assertIsNone(self.svc.ha.shown)

    def test_own_session_is_still_watched_after_ma_kept_its_own(self):
        self.svc.state["browser_session"], self.svc.state["pushed_cookie"] = "signed in", "C=sent"
        self.sent_ok = self.browser_ok = False
        self.minutes(30)
        self.assertEqual((self.svc.state["status"], self.svc.state["pushed_cookie"]), ("ok", ""))
        self.minutes(14 * 60)
        self.assertEqual((self.svc.state["status"], self.svc.state["browser_session"]), ("ok", "signed out"))
        self.assertIn("own browser session is signed out", self.svc.state["message"])
        self.assertEqual(self.svc.ha.phone(), [], "nothing to do yet")
        self.svc.ma.push_cookie.assert_not_called()
        self.browser_ok = True
        self.minutes(14 * 60)
        self.assertEqual(self.svc.state["message"], app.Translator("en")("ok"))

    def test_an_unclear_answer_is_no_expiry(self):
        self.svc.state["browser_session"], self.unclear = "signed in", True
        self.minutes(24 * 60)
        self.assertEqual((self.svc.state["status"], self.svc.state["browser_session"]), ("ok", "signed in"))
        self.ma_ok = False
        self.minutes(3 * 60)
        self.assertEqual(self.svc.state["status"], "error")
        self.assertIn("Wait for the next check", self.svc.state["notice"]["message"])
        self.assertNotIn("sign in again", self.svc.state["notice"]["message"])

    def test_never_signed_in_here_is_not_asked_about(self):
        self.minutes(24 * 60)
        self.svc.browser.export_cookies.assert_not_called()

    def test_a_failed_sign_in_stays_visible_while_ma_works(self):
        self.browser_ok = False
        self.svc.handle("login_done")
        self.minutes(60)
        self.assertEqual(self.svc.state["status"], "ok")
        self.assertEqual(self.svc.ha.shown, "YouTube Music: sign-in not detected")
        self.browser_ok = True
        self.svc.handle("login_done")
        self.assertIsNone(self.svc.ha.shown)

    def test_state_of_an_older_version_is_read(self):
        Path(app.STATE_FILE).write_text('{"status": "login_required", "browser_session": "signed out"}')
        self.svc = self.service()
        self.expire()
        self.assertEqual(self.svc.ha.shown, "YouTube Music: sign-in required")

    def test_notice_is_not_published(self):
        self.expire()
        self.assertNotIn("notice", self.svc.state.public())


class PageAnswerTests(unittest.TestCase):
    """The real page request, against a local server."""

    def ask(self, code, body="", location=None):
        class Page(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append(self.headers["Cookie"])
                self.send_response(code)
                if location:
                    self.send_header("Location", location)
                self.end_headers()
                self.wfile.write(body.encode())

            def log_message(self, *_):
                pass
        seen = []
        server = http.server.HTTPServer(("127.0.0.1", 0), Page)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with patch.object(app, "YTM_URL", f"http://127.0.0.1:{server.server_port}/"), \
                    self.assertLogs(app.log, "DEBUG") as logs:
                app.log.debug("start")
                result = app.deep_check("C=secret", "")
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual(seen, ["C=secret"])
        return result, "\n".join(logs.output)

    def test_answers(self):
        self.assertIs(self.ask(200, '"LOGGED_IN":true')[0], True)
        self.assertIs(self.ask(200, '"LOGGED_IN":false')[0], False)
        self.assertIsNone(self.ask(200, "something else")[0])
        self.assertIsNone(self.ask(503)[0])

    def test_redirect_is_named_but_no_expiry(self):
        result, logged = self.ask(302, location="https://consent.youtube.com/m?continue=private-part")
        self.assertIsNone(result)
        self.assertIn("consent.youtube.com", logged)
        self.assertNotIn("private-part", logged)


if __name__ == "__main__":
    unittest.main()
