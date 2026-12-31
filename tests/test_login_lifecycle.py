"""Offline regression tests for the sign-in window lifecycle.

Run from repository root: python3 -m unittest discover -s tests -v
No Google session, no actual Chromium/VNC process and no MA requests.
"""
from pathlib import Path
import queue
import signal
import subprocess
import sys
import threading
import time
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ytm_cookie_sync/rootfs/app"))
import ytm_sync as app


class FakeProcess:
    def __init__(self, executable):
        self.executable = executable
        self.returncode = None
        self.signals = []
        self.timeout_on_wait = False
        self.killed = False
        self.waits = []

    def poll(self):
        return self.returncode

    def send_signal(self, sig):
        self.signals.append(sig)
        if not self.timeout_on_wait:
            self.returncode = 0

    def wait(self, timeout=None):
        self.waits.append(timeout)
        if self.timeout_on_wait and not self.killed:
            raise subprocess.TimeoutExpired(self.executable, timeout)
        return self.returncode

    def kill(self):
        self.killed = True
        self.returncode = -9


class ImmediateLock:
    """Fail fast if a stale login lock is held, instead of waiting 120 seconds."""
    def __init__(self):
        self._lock = threading.Lock()

    def acquire(self, timeout=None):
        return self._lock.acquire(blocking=False)

    def release(self):
        self._lock.release()

    def locked(self):
        return self._lock.locked()


class FakeState(dict):
    def save(self):
        pass

    def public(self):
        return dict(self)


class LoginLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.processes = []
        self.environments = {}
        self.spawn_fail = None
        for p in (patch.object(app, "user_agent", return_value="test-browser"),
                  patch.object(app, "_remove_stale_locks"),
                  patch.object(app, "chromium_bin", return_value="chromium"),
                  patch.object(app, "_as_chrome_user", side_effect=lambda command: command),
                  patch.object(app.time, "sleep"),
                  patch.object(app.Browser, "log_profile"),
                  patch.object(app.Browser, "peek_signin", return_value=(False, "-")),
                  patch.object(app, "_read_yt_cookies", return_value=[]),
                  patch.object(app.subprocess, "Popen", side_effect=self.spawn)):
            p.start()
            self.addCleanup(p.stop)
        self.browser = app.Browser("de")
        self.browser.lock = ImmediateLock()

    def spawn(self, args, **kwargs):
        if args[0] == self.spawn_fail:
            raise OSError("synthetic start failure")
        self.environments[args[0]] = kwargs.get("env")
        proc = FakeProcess(args[0])
        self.processes.append(proc)
        return proc

    def service(self):
        svc = app.Service.__new__(app.Service)
        svc.opt = {"yt_username": ""}
        svc.language = "de"
        svc.t = app.Translator("de")
        svc.state = FakeState(status="login_required", message="old login required",
                              browser_session="signed out", provider_instance="synthetic",
                              pushed_fingerprint="-")
        svc.browser = self.browser
        svc.ha = Mock()
        svc.ma = Mock()
        svc.auto_finish = False
        svc.wizard_pending = False
        svc.login_baseline = "-"
        svc.login_ok_since = 0.0
        svc.login_previous_status = None
        svc.next_ma_poll = time.time() + 3600
        svc.next_sensor_check = time.time() + 3600
        svc.commands = queue.Queue()
        svc.dry_run = True
        svc.check = Mock()
        svc._verify_browser_only = Mock(return_value=None)
        return svc

    def panel_request(self, service, path, method="POST"):
        # Exercise the actual ingress handler's route and service queue with no sockets.
        handler = app.Handler.__new__(app.Handler)
        handler.service = service
        handler.path = path
        handler._allowed = Mock(return_value=True)
        handler.headers = {"Host": "ha.local", "Sec-Fetch-Site": "same-origin"}
        handler._json = Mock()
        if method == "POST":
            handler.do_POST()
        else:
            handler.do_GET()
        return handler._json.call_args.args[0]

    def assert_helpers_reaped(self, processes):
        xvfb, vnc, chrome = processes
        self.assertEqual(chrome.signals, [])
        self.assertEqual(vnc.signals, [signal.SIGTERM])
        self.assertEqual(xvfb.signals, [signal.SIGTERM])
        self.assertEqual(vnc.poll(), 0)
        self.assertEqual(xvfb.poll(), 0)

    def test_closed_window_direct_reopen(self):
        self.browser.start_login()
        old = self.processes[:]
        old[-1].returncode = 0
        self.assertFalse(self.browser.login_active())
        self.browser.start_login()
        self.assert_helpers_reaped(old)
        self.assertTrue(self.browser.login_active())
        self.assertTrue(self.browser.lock.locked())
        self.assertEqual(len(self.processes), 6)
        self.browser.stop_login()
        self.assertFalse(self.browser.lock.locked())

    def test_closed_window_cookie_check_does_not_wait_on_lock(self):
        self.browser.start_login()
        old = self.processes[:]
        old[-1].returncode = 0
        result = self.browser.export_cookies()
        self.assert_helpers_reaped(old)
        self.assertFalse(result["complete"])
        self.assertFalse(self.browser.lock.locked())
        self.assertEqual(self.browser.login_procs, [])

    def test_panel_reopens_after_window_close_without_cookie_update(self):
        svc = self.service()
        self.assertEqual(self.panel_request(svc, "/api/login")["queued"], "login")
        svc.handle(svc.commands.get_nowait())
        self.assertTrue(self.panel_request(svc, "/api/status", "GET")["login_active"])
        old = self.processes[:]
        old[-1].returncode = 0
        next_check = time.time() + 30
        self.assertEqual(svc._tick(None, next_check), (None, next_check))
        self.assert_helpers_reaped(old)
        self.assertFalse(self.browser.lock.locked())
        status = self.panel_request(svc, "/api/status", "GET")
        self.assertEqual(status["status"], "login_required")
        self.assertFalse(status["login_active"])
        self.assertFalse(svc.auto_finish)
        svc.check.assert_not_called()
        svc._verify_browser_only.assert_not_called()
        self.panel_request(svc, "/api/login")
        cmd, _ = svc._tick(svc.commands.get_nowait(), next_check)
        svc.handle(cmd)
        self.assertTrue(self.panel_request(svc, "/api/status", "GET")["login_active"])
        self.assertTrue(svc.auto_finish)
        self.browser.stop_login()

    def test_queued_reopen_at_same_tick_as_window_close(self):
        svc = self.service()
        svc.handle("login")
        self.processes[-1].returncode = 0
        self.panel_request(svc, "/api/login")
        cmd, _ = svc._tick(svc.commands.get_nowait(), time.time() + 30)
        svc.handle(cmd)
        self.assertTrue(self.browser.login_active())
        self.assertTrue(svc.auto_finish)
        self.assertEqual(svc.login_previous_status, ("login_required", "old login required"))
        self.browser.stop_login()

    def test_explicit_finish_after_close_still_runs_existing_confirmation_path(self):
        svc = self.service()
        svc.handle("login")
        self.processes[-1].returncode = 0
        self.panel_request(svc, "/api/login_done")
        cmd, _ = svc._tick(svc.commands.get_nowait(), time.time() + 30)
        self.assertEqual(cmd, "login_done")
        svc.handle(cmd)
        svc._verify_browser_only.assert_called_once_with()
        svc.check.assert_called_once_with(force_refresh=False)
        self.assertFalse(self.browser.lock.locked())

    def test_normal_finish_still_flushes_chromium_with_sigint(self):
        self.browser.start_login()
        chrome = self.processes[-1]
        self.browser.stop_login()
        self.assertEqual(chrome.signals, [signal.SIGINT])
        self.assertFalse(self.browser.lock.locked())
        self.browser.stop_login()  # repeated cleanup must be harmless

    def test_sign_in_processes_do_not_get_the_tokens(self):
        secrets = {"SUPERVISOR_TOKEN": "synthetic-secret", "HASSIO_TOKEN": "synthetic-secret",
                   "UNKNOWN_SETTING": "synthetic-secret"}
        with patch.dict(app.os.environ, {**secrets, "PATH": "/synthetic/bin", "TZ": "Europe/Berlin", "no_proxy": "local", "all_proxy": "socks"}, clear=True):
            self.browser.start_login()
        self.assertEqual(set(self.environments), {"Xvfb", "x11vnc", "chromium"})
        for name, env in self.environments.items():
            with self.subTest(process=name):
                self.assertEqual(env, {"PATH": "/synthetic/bin", "TZ": "Europe/Berlin", "no_proxy": "local",
                                       "all_proxy": "socks", "DISPLAY": app.LOGIN_DISPLAY})
        self.browser.stop_login()

    def test_partial_start_failure_reaps_helpers_and_unlocks(self):
        self.spawn_fail = "chromium"
        with self.assertRaises(OSError):
            self.browser.start_login()
        self.assertEqual([p.signals for p in self.processes],
                         [[signal.SIGTERM], [signal.SIGTERM]])
        self.assertFalse(self.browser.lock.locked())
        self.spawn_fail = None
        self.browser.start_login()
        self.assertTrue(self.browser.login_active())
        self.browser.stop_login()

    def test_unresponsive_helper_killed_and_reaped_before_reopening(self):
        self.browser.start_login()
        old = self.processes[:]
        old[-1].returncode = 0
        old[1].timeout_on_wait = True
        self.browser.start_login()
        self.assertTrue(old[1].killed)
        self.assertEqual(old[1].waits, [30, None])
        self.assertTrue(self.browser.login_active())
        self.browser.stop_login()


if __name__ == "__main__":
    unittest.main()
