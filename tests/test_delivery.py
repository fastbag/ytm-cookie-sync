"""Offline tests: how cookies reach Music Assistant, and when they are not sent."""
import json
from pathlib import Path
import tempfile
import time
import types
import unittest
from unittest.mock import Mock, patch
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ytm_cookie_sync/rootfs/app"))
import ytm_sync as app

INSTANCE = "ytmusic--synthetic"
FLOW = "synthetic-flow"
FORM = {"type": "form", "flow_id": FLOW, "entries": [
    {"key": "username", "type": "string", "value": "test@example.invalid"},
    {"key": "cookie", "type": "secure_string"}]}
PROGRESS = {"type": "progress", "flow_id": FLOW}
FINISH = {"type": "finish", "flow_id": FLOW}
REFUSED = {**FORM, "errors": {"base": "refused"}}


def event(step, flow_id=FLOW):
    return {"event": "setup_flow_updated", "object_id": flow_id, "data": step}


class FakeServer:
    """Answers like Music Assistant: ``script`` maps a command to messages around its answer."""

    def __init__(self, submit, *, before=(), after=(), refuse=(), code=23, form=FORM):
        self.refuse, self.code, self.form, self.values = refuse, code, form, None
        self.submit, self.before, self.after = submit, list(before), list(after)
        self.commands, self.open = [], 0

    def connect(self, *_args, **_kwargs):
        self.open += 1
        server, queue = self, [{"server_id": "synthetic"}]

        class Socket:
            sock = Mock()

            def send_json(self, msg):
                command = msg["command"]
                server.commands.append(command)
                answer = {"message_id": msg["message_id"]}
                if command in server.refuse:
                    queue.append({**answer, "error_code": server.code, "details": "synthetic"})
                    return
                if command == "config/flows/get":  # a finished flow is unknown
                    queue.append({**answer, "error_code": 999, "details": "unknown flow"})
                    return
                result = {"config/providers/reconfigure": server.form, "config/providers/setup": server.form,
                          "config/flows/submit": server.submit}
                around = command == "config/flows/submit"
                if around:
                    server.values = msg["args"]["values"]
                queue.extend(server.before if around else [])
                queue.append({**answer, "result": result.get(command)})
                queue.extend(server.after if around else [])

            def recv_json(self):
                if not queue:
                    raise app.WSClosed("synthetic end")
                if isinstance(queue[0], Exception):
                    raise queue.pop(0)
                return queue.pop(0)

            def close(self):
                server.open -= 1

        return Socket()


class DeliveryTests(unittest.TestCase):
    def push(self, *args, **kwargs):
        server = FakeServer(*args, **kwargs)
        with patch.object(app, "WSClient", server.connect):
            try:
                result = app.MusicAssistant("http://127.0.0.1:1", "synthetic").push_cookie("C=1", "", INSTANCE)
            except app.MAError as err:
                result = err
        self.assertEqual(server.open, 0, "connection left open")
        self.assertNotIn("config/flows/get", server.commands)
        return result

    def test_quick_answer(self):
        self.assertTrue(self.push(FINISH)[0])
        self.assertFalse(self.push(REFUSED)[0])

    def test_slow_check_ends_with_the_pushed_step(self):
        other = [event(FINISH, "another-flow"), {"event": "queue_updated", "object_id": FLOW, "data": FINISH}]
        self.assertTrue(self.push(PROGRESS, after=[event(PROGRESS), *other, event(FINISH)])[0])
        self.assertFalse(self.push(PROGRESS, after=[*other, event(REFUSED)])[0])
        self.assertFalse(self.push(PROGRESS, after=[event({"type": "abort"})])[0])

    def test_result_pushed_just_before_the_answer_is_not_lost(self):
        self.assertTrue(self.push(PROGRESS, before=[event(PROGRESS), event(FINISH)])[0])

    def test_no_result_is_no_success(self):
        for end in ([], [event(FINISH, "another-flow")], [TimeoutError()]):
            self.assertIsInstance(self.push(PROGRESS, after=end), app.MAError)

    def test_only_a_stored_brand_account_id_is_kept(self):
        brand = "123456789012345678901"
        empty = {**FORM, "entries": [{"key": "username", "type": "string"}, {"key": "cookie", "type": "secure_string"}]}
        new = "own@example.invalid"
        other = "987654321098765432109"
        for stored, instance, sent, option in ((brand, INSTANCE, other, other), (brand, INSTANCE, brand, new), ("old@example.invalid", INSTANCE, new, new),
                                       (None, INSTANCE, new, new), (brand, None, new, new), (None, None, new, new)):
            form = empty if stored is None else {**FORM, "entries": [{**FORM["entries"][0], "value": stored}]}
            server = FakeServer(FINISH, form=form)
            with self.subTest(stored=stored, instance=instance), patch.object(app, "WSClient", server.connect):
                ma = app.MusicAssistant("http://127.0.0.1:1", "synthetic")
                self.assertTrue(ma.push_cookie("C=1", option, instance)[0])
                self.assertEqual(server.values, {"username": sent, "cookie": "C=1"})

    def test_refusals_are_told_apart_and_leave_nothing_open(self):
        self.assertIn("rejected the token", str(self.push(FINISH, refuse=("auth",))))
        self.assertIn("rejected the request", str(self.push(FINISH, refuse=("config/flows/submit",))))

    def test_only_a_bad_token_counts_as_one(self):
        for code in (20, 21, 23):
            self.assertIn("rejected the token", str(self.push(FINISH, refuse=("auth",), code=code)))
        for code in (5, 22, 999):
            self.assertIn("unreachable", str(self.push(FINISH, refuse=("auth",), code=code)))

    def test_only_a_setup_failure_counts_as_one(self):
        ma = app.MusicAssistant("http://127.0.0.1:1", "synthetic")
        for error, expected in ((None, False), ({"error_code": 5}, True), ({"error_code": 6}, False), ("x", False)):
            conf = {"instance_id": INSTANCE, "enabled": True, "last_error": error}
            with patch.object(ma, "call", return_value=[[conf], []]):
                self.assertIs(ma.ytmusic_status()["setup_failed"], expected)


class DecisionTests(unittest.TestCase):
    """``after`` is what Music Assistant reports once it has loaded the provider again."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for patcher in (patch.object(app, "STATE_FILE", str(Path(folder.name, "state.json"))),
                        patch.object(app, "time", types.SimpleNamespace(time=time.time, sleep=lambda _s: None))):
            patcher.start()
            self.addCleanup(patcher.stop)

    @staticmethod
    def status(healthy, setup_failed=False):
        return {"exists": True, "instance_id": INSTANCE, "enabled": True, "loaded": healthy, "available": healthy,
                "last_error": None if healthy else "provider reported an error", "setup_failed": setup_failed}

    def service(self, before, after, *, dry_run=False, sent_is_signed_in=True):
        Path(app.STATE_FILE).unlink(missing_ok=True)
        svc = app.Service.__new__(app.Service)
        svc.opt, svc.dry_run, svc.deep_hours, svc.max_retries = {}, dry_run, 12, 3
        svc.t, svc.ha, svc.state = app.Translator("en"), Mock(), app.State()
        svc.state["pushed_cookie"] = "C=sent"
        svc.browser = Mock(ua="", lang="en-US")
        svc.browser.export_cookies.return_value = {
            "logged_in": True, "complete": True, "check_failed": False, "consent": False, "cookie": "C=own"}
        svc.ma = Mock()
        svc.ma.ytmusic_status.side_effect = [before, after, self.status(True)]
        svc.ma.push_cookie.return_value = (True, "accepted")
        patcher = patch.object(app, "deep_check", return_value=sent_is_signed_in)
        svc.asked = patcher.start()
        self.addCleanup(patcher.stop)
        return svc

    def test_a_passing_problem_keeps_the_session_of_ma(self):
        svc = self.service(self.status(False), self.status(True))
        svc.check()
        svc.ma.reload.assert_called_once_with(INSTANCE)
        svc.ma.push_cookie.assert_not_called()
        svc.browser.export_cookies.assert_not_called()
        self.assertEqual((svc.state["status"], svc.state["provider_state"]), ("ok", "ok"))

    def test_an_outdated_copy_does_not_replace_a_working_session(self):
        svc = self.service(self.status(True), self.status(True), sent_is_signed_in=False)
        svc.check()
        svc.ma.push_cookie.assert_not_called()
        svc.state["last_deep_check"] = None
        svc.ma.ytmusic_status.side_effect = [self.status(True)]
        svc.check()  # the outdated copy is not asked about again
        self.assertEqual(svc.asked.call_count, 1)

    def test_cookies_are_sent_when_ma_can_not_help_itself(self):
        for before, signed_in in ((self.status(False), True), (self.status(True), False)):
            svc = self.service(before, self.status(False), sent_is_signed_in=signed_in)
            svc.ma.reload.side_effect = app.MAError("refused")
            svc.check()
            svc.ma.push_cookie.assert_called_once_with("C=own", "", INSTANCE)
            self.assertEqual(svc.state["status"], "ok")

    def test_an_unreachable_helper_is_not_answered_with_cookies(self):
        svc = self.service(self.status(False), self.status(False, setup_failed=True))
        svc.check()
        svc.ma.push_cookie.assert_not_called()
        self.assertEqual((svc.state["status"], svc.state["retries"]), ("error", 1))
        self.assertGreater(svc.state["next_attempt_ts"], time.time() + 200)
        svc.ma.ytmusic_status.side_effect = [self.status(False)]
        svc.check()  # limited like every other attempt
        svc.ma.reload.assert_called_once()

    def test_ma_gone_while_loading(self):
        svc = self.service(self.status(False), app.MAError("Music Assistant unreachable"))
        svc.check()
        svc.ma.push_cookie.assert_not_called()
        self.assertEqual(svc.state["status"], "ma_error")

    def test_the_user_still_decides(self):
        svc = self.service(self.status(True), self.status(True))
        svc.check(force_refresh=True)
        svc.ma.reload.assert_not_called()
        svc.ma.push_cookie.assert_called_once()

    def test_test_mode_changes_nothing_and_asks_nobody(self):
        svc = self.service(self.status(True), self.status(True), dry_run=True, sent_is_signed_in=False)
        svc.check()
        svc.asked.assert_not_called()
        svc.ma.ytmusic_status.side_effect = [self.status(False)]
        svc.check()
        svc.ma.reload.assert_not_called()
        svc.ma.push_cookie.assert_not_called()
        self.assertEqual(svc.state["status"], "dry_run")

    def test_nothing_secret_is_stored_after_ma_kept_its_session(self):
        svc = self.service(self.status(False), self.status(True))
        svc.check()
        self.assertEqual(json.loads(Path(app.STATE_FILE).read_text(encoding="utf-8"))["pushed_cookie"], "")


if __name__ == "__main__":
    unittest.main()
