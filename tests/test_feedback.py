"""Offline tests: every user action runs once, ends with a clear result and never leaves the panel waiting."""
import http.client
import json
from pathlib import Path
import queue
import sys
import threading
import time
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_setup_wizard as base

app, sv = base.app, base.sv
GOOD = {"complete": True, "logged_in": True, "cookie": "synthetic", "check_failed": False}
FINISH = {"confirm": True}


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        self.svc = base.SetupTests().service()
        self.svc.state.update(message="synthetic reason", next_attempt_ts=0, last_browser_ts=0)
        self.svc.ma.ytmusic_status.return_value = {"exists": False}
        for target in (patch.object(self.svc, "_prerequisites", return_value=True),
                       patch.object(app.Browser, "peek_signin", return_value=(True, "-")),
                       patch.object(sv, "environment", return_value=dict(base.ENV)),
                       patch.object(app.time, "sleep")):
            target.start()
            self.addCleanup(target.stop)

    def op(self):
        return self.svc.op["action"], self.svc.op["state"], self.svc.op["message"]

    def run_queued(self):
        self.svc.handle(self.svc.commands.get_nowait())

    def test_slow_save_runs_once_and_reports_running(self):
        for action, body in (("save_token", {"token": base.NEW_TOKEN, "target": self.svc._target_label(app.DEFAULT_MA_URL)}),
                             ("save_email", {"email": base.EMAIL})):
            with self.subTest(action=action):
                entered, release, results = threading.Event(), threading.Event(), []
                def slow(changes):
                    entered.set()
                    release.wait(10)
                with patch.object(sv, "save_own_options", side_effect=slow) as save, patch.object(app, "MusicAssistant"):
                    first = threading.Thread(target=lambda: results.append(self.svc.setup_action(action, body)))
                    first.start()
                    self.assertTrue(entered.wait(5))
                    self.assertEqual(self.op(), (action, "running", ""))
                    for _ in range(5):
                        self.assertEqual(self.svc.setup_action(action, body)["message"], "busy")
                    self.assertEqual(self.svc.request_command("refresh")["message"], "busy")
                    release.set()
                    first.join(5)
                self.assertEqual(results, [{"ok": True}])
                self.assertEqual(save.call_count, 1)
                self.assertEqual(self.op(), (action, "done", ""))
                self.assertTrue(self.svc.commands.empty())

    def test_errors_end_the_action_and_allow_another_try(self):
        for error, message in ((sv.SupervisorError("x"), "save_failed"), (RuntimeError("x"), "internal")):
            with patch.object(sv, "save_own_options", side_effect=error):
                try:
                    self.svc.setup_action("save_email", {"email": base.EMAIL})
                except RuntimeError:
                    pass
            self.assertEqual(self.op(), ("save_email", "error", message))
        with patch.object(sv, "save_own_options"):
            self.assertTrue(self.svc.setup_action("save_email", {"email": base.EMAIL})["ok"])
        self.assertEqual(self.op()[1], "done")

    def test_refused_start_does_not_keep_the_panel_waiting(self):
        self.svc._prerequisites.return_value = False
        for action, body in (("login", {}), ("finish", FINISH), ("save_email", {"email": base.EMAIL})):
            self.assertFalse(self.svc.setup_action(action, body)["ok"])
            self.assertEqual(self.op(), (action, "error", "prerequisites"))
        self.assertTrue(self.svc.commands.empty())

    def test_slow_music_assistant_is_reported_as_unreachable(self):
        with patch.object(app, "MusicAssistant") as ma, patch.object(sv, "save_own_options") as save:
            ma.return_value.token = base.NEW_TOKEN
            ma.return_value.call.side_effect = app.MAError("Music Assistant unreachable: timed out")
            result = self.svc.setup_action("save_token", {"token": base.NEW_TOKEN, "target": self.svc._target_label(app.DEFAULT_MA_URL)})
        self.assertEqual(result["message"], "unreachable")
        self.assertEqual(self.op(), ("save_token", "error", "unreachable"))
        save.assert_not_called()

    def test_install_is_done_only_when_the_app_runs(self):
        cases = ((None, ["stopped", "started"], ("install_po", "done", "")),
                 (None, ["stopped"] * 99, ("install_po", "error", "app_failed")),
                 (sv.SupervisorError("x"), ["started"], ("install_po", "error", "app_failed")),
                 (RuntimeError("x"), ["started"], ("install_po", "error", "app_failed")))
        for error, states, expected in cases:
            with self.subTest(expected=expected, error=error), patch.object(sv, "install_and_start", side_effect=error) as install, \
                 patch.object(sv, "environment", side_effect=[dict(base.ENV)] + [{**base.ENV, "po_state": s} for s in states]), \
                 patch.object(app.threading, "Thread") as thread:
                self.assertTrue(self.svc.setup_action("install_po", {"confirm": True})["ok"])
                self.assertEqual(self.op(), ("install_po", "running", ""))
                self.assertEqual(self.svc.setup_action("install_po", {"confirm": True})["message"], "busy")
                self.svc._app_job(*thread.call_args.kwargs["args"])
                self.assertEqual(self.op(), expected)
                self.assertNotEqual(self.svc.setup_job["state"], "running")
                install.assert_called_once()

    def test_sign_in_start_and_check(self):
        self.svc.browser.start_login = Mock()
        self.assertTrue(self.svc.setup_action("login", {})["ok"])
        self.assertFalse(self.svc.setup_action("login", {})["ok"])
        self.assertEqual(self.svc.commands.qsize(), 1)
        self.run_queued()
        self.svc.browser.start_login.assert_called_once()
        self.assertEqual(self.op(), ("login", "done", ""))
        self.svc.browser.login_active.return_value = True
        for action in ("login", "check", "refresh"):
            self.assertEqual(self.svc.request_command(action)["message"], "login_open")
        self.assertEqual(self.svc.setup_action("finish", FINISH)["message"], "login_open")
        for exp, expected in ((GOOD, ("login_done", "done", "")),
                              ({**GOOD, "complete": False, "logged_in": False}, ("login_done", "error", "not_signed_in")),
                              ({**GOOD, "logged_in": False, "check_failed": True}, ("login_done", "error", "signin_unclear")),
                              (None, ("login_done", "error", "signin_unclear"))):
            self.svc.wizard_pending = True
            self.svc._verify_browser_only = Mock(return_value=exp)
            self.assertTrue(self.svc.request_command("login_done")["ok"])
            self.assertEqual(self.svc.request_command("login_done")["message"], "busy")
            self.assertEqual(self.svc.commands.qsize(), 1)
            self.run_queued()
            self.assertEqual(self.op(), expected)
        self.svc.check.assert_not_called()

    def test_failed_sign_in_start_can_be_repeated(self):
        self.svc.browser.start_login = Mock(side_effect=[app.BrowserError("x"), ValueError("x"), None])
        for expected in ("login_failed", "internal", ""):
            self.assertTrue(self.svc.setup_action("login", {})["ok"])
            try:
                self.run_queued()
            except ValueError:
                pass
            self.assertEqual(self.svc.op["message"], expected)

    def activate(self, refresh=None, save=None):
        self.svc.refresh.side_effect = refresh
        with patch.object(sv, "save_own_options", side_effect=save) as saved:
            self.assertTrue(self.svc.setup_action("finish", FINISH)["ok"])
            self.assertEqual(self.svc.setup_action("finish", FINISH)["message"], "busy")
            self.assertEqual(self.svc.commands.qsize(), 1)
            self.run_queued()
        return saved

    def accepted(self, *args, **kwargs):
        self.svc.state.update(status="ok", last_refresh_result="success", provider_state="ok")

    def test_activation_results(self):
        self.svc.ha = Mock()
        self.activate(refresh=lambda *a, **k: self.svc.state.update(status="error"))
        self.assertEqual(self.op(), ("finish", "error", "finish_failed"))
        self.assertEqual(self.svc.op["detail"], "synthetic reason")
        self.assertTrue(self.svc.dry_run)
        self.svc._verify_browser_only = Mock(return_value={**GOOD, "complete": False})
        self.activate()
        self.assertEqual(self.op(), ("finish", "error", "not_signed_in"))
        self.svc._verify_browser_only = Mock(return_value=GOOD)
        self.activate(refresh=self.accepted, save=sv.SupervisorError("x"))
        self.assertEqual(self.op(), ("finish", "error", "finish_failed"))
        self.assertTrue(self.svc.dry_run)
        self.activate(refresh=self.accepted).assert_called_once_with({"dry_run": False})
        self.assertEqual(self.op(), ("finish", "done", ""))
        self.assertFalse(self.svc.dry_run)
        self.assertEqual(self.svc.setup_action("finish", FINISH)["message"], "already_active")

    def test_live_mode_is_not_reported_before_it_is_saved(self):
        self.svc.state = type("State", (dict,), {"public": lambda s: dict(s)})(self.svc.state)
        seen = []
        def look(*_):
            seen.append((self.svc.status_payload()["dry_run"], self.svc.setup_payload()["steps"]["active"]))
        def refresh(*a, **k):
            self.accepted()
            look()
        self.activate(refresh=refresh, save=look)
        self.assertEqual(seen, [(True, "missing")] * 2)
        self.assertFalse(self.svc.status_payload()["dry_run"])

    def test_sequence_only_grows_also_after_a_restart(self):
        numbers = []
        for _ in range(3):
            self.svc.request_command("check"); numbers.append(self.svc.op["seq"])
            self.run_queued(); numbers.append(self.svc.op["seq"])
        self.assertEqual(numbers, sorted(set(numbers)))
        self.svc.op = app.Service.op        # as after a restart
        with patch.object(app.time, "time", return_value=time.time() + 1):
            self.svc.request_command("check")
        self.assertGreater(self.svc.op["seq"], numbers[-1])


class LoopTests(unittest.TestCase):
    """The real command loop: automatic sign-in check, time limit and errors."""

    def run_loop(self, svc, commands, tick):
        svc.commands = queue.Queue()
        for cmd in commands:
            svc.commands.put(cmd)
        svc.commands.put("__stop__")
        svc._tick, svc._deliver_notice = tick, Mock()
        svc.validate_token, svc.interval, svc.deep_hours = Mock(return_value="ok"), 1800, 12
        with patch.object(app, "ThreadingServer"), patch.object(app.threading, "Thread"), patch.object(app.signal, "signal"):
            svc.run()

    def service(self):
        svc = base.SetupTests().service()
        svc._command = Mock(return_value="")
        return svc

    def test_automatic_check_does_not_repeat_a_click(self):
        svc = self.service()
        self.assertTrue(svc.request_command("login_done")["ok"])
        first = [True]
        def tick(cmd, at):      # sign-in time limit in the round before the click is read
            auto = first.pop() if first else False
            return ("login_done" if auto else cmd), at
        self.run_loop(svc, ["check", "login_done"], tick)
        self.assertEqual([c.args[0] for c in svc._command.call_args_list], ["login_done"])
        self.assertEqual((svc.op["action"], svc.op["state"]), ("login_done", "done"))

    def test_automatic_check_is_shown_as_running(self):
        svc, seen = self.service(), []
        svc._command.side_effect = lambda cmd: seen.append((cmd, svc.op["action"], svc.op["state"])) or ""
        self.run_loop(svc, ["ignored"], lambda cmd, at: ("login_done", at))
        self.assertEqual(seen, [("login_done", "login_done", "running")])
        self.assertEqual(svc.op["state"], "done")

    def test_displaced_or_crashed_commands_are_released(self):
        svc = self.service()
        svc.request_command("check")
        self.run_loop(svc, ["check"], lambda cmd, at: ("login_done", at))
        self.assertEqual((svc.op["action"], svc.op["state"]), ("check", "error"))
        for tick, command in ((Mock(side_effect=RuntimeError("x")), None), (lambda cmd, at: (cmd, at), RuntimeError("x"))):
            svc = self.service()
            svc._command.side_effect = command
            svc.request_command("refresh")
            self.run_loop(svc, ["refresh"], tick)
            self.assertEqual((svc.op["action"], svc.op["state"], svc.op["message"]), ("refresh", "error", "internal"))


class HttpTests(unittest.TestCase):
    def test_parallel_clicks_over_http_start_one_command(self):
        svc = base.SetupTests().service()
        with patch.object(app.Handler, "service", svc):
            server = app.ThreadingServer(("127.0.0.1", 0), app.Handler)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            answers, gate = [], threading.Barrier(8)
            def click():
                conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
                gate.wait(5)
                conn.request("POST", "/api/check", headers={"Sec-Fetch-Site": "same-origin"})
                answers.append(json.loads(conn.getresponse().read()))
                conn.close()
            clicks = [threading.Thread(target=click) for _ in range(8)]
            [c.start() for c in clicks]
            [c.join(10) for c in clicks]
        self.assertEqual(sorted(a["ok"] for a in answers), [False] * 7 + [True])
        self.assertEqual({a["op"]["state"] for a in answers}, {"running"})
        self.assertEqual(svc.commands.qsize(), 1)


if __name__ == "__main__":
    unittest.main()
