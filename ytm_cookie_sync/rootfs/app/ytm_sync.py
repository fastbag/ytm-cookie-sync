"""YTM Cookie Sync – keeps a dedicated YouTube browser session and renews the cookies of
the Music Assistant "YouTube Music" provider when needed.

Principles:
- No passwords, no automated Google sign-in, no CAPTCHA/2FA circumvention. The user
  signs in interactively (noVNC via Home Assistant ingress).
- Cookies, tokens and authorization headers are never logged (only names, count and a
  short SHA-256 fingerprint).
- Cookies are read directly from the Chromium profile database. The browser is NOT
  remote-controlled: in testing, loading music.youtube.com in a DevTools-controlled
  browser caused YouTube to delete the session cookies.
- Cookies are handed to Music Assistant only through its official setup-flow API
  (config/providers/reconfigure or config/providers/setup + config/flows/submit).
  Music Assistant validates them itself (premium check) and restores the previous values
  on failure.
"""
from __future__ import annotations

import base64
import hashlib
import http.server
import json
import logging
import os
import queue
import secrets
import re
import shutil
import signal
import socket
import socketserver
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cookiedb  # noqa: E402
import supervisor as sv  # noqa: E402
from texts import Translator  # noqa: E402
from wsclient import WSClient, WSClosed, recv_frame, send_frame  # noqa: E402

try:
    TZ = ZoneInfo(os.environ.get("TZ") or "UTC")
except ZoneInfoNotFoundError:
    TZ = ZoneInfo("UTC")

OPTIONS_FILE = "/data/options.json"
STATE_FILE = "/data/state.json"
PROFILE_DIR = "/data/chromium"
VNC_PORT = 5900
HTTP_PORT = 8099
LOGIN_DISPLAY = ":99"
# all the sign-in processes get to see
LOGIN_ENV = ("PATH", "HOME", "LANG", "LC_ALL", "TZ",
             "http_proxy", "https_proxy", "all_proxy", "no_proxy",
             "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY")
LOGIN_SIZE = (1280, 900)            # largest size of the sign-in window, and the one it opens with
LOGIN_SIZE_MIN = (240, 240)
INGRESS_PROXY_IP = "172.30.32.2"
NOVNC_DIR = "/usr/share/novnc"
MA_POLL = 15                        # seconds: Music Assistant restart detection
APP_START_CHECKS = 30               # every 2 s: does an app started by the wizard run?
AUTO_FINISH_DELAY = 45              # seconds of stable new sign-in before auto-finish
YTM_URL = "https://music.youtube.com/"
YT_HOSTS = (".youtube.com", "music.youtube.com", ".music.youtube.com")
NEEDED_COOKIES = ("__Secure-3PAPISID", "SAPISID", "LOGIN_INFO")
MIN_BROWSER_INTERVAL = 30 * 60      # at most one cookie check every 30 min
LOGIN_TIMEOUT = 30 * 60             # sign-in mode ends after 30 min at the latest
LOGIN_REQUIRED_RECHECK = 24 * 3600  # signed-out session: check only once a day
NOTICE_TRIES = 8                    # 1, 2, 4 ... min apart: outlasts a Home Assistant restart
BACKOFF = (5 * 60, 15 * 60, 45 * 60, 90 * 60)
MA_LOAD_TIMEOUT = 330               # Music Assistant gives one provider load up to 300 s
MA_FLOW_TIMEOUT = 660               # a refused session is followed by a second load
MA_BAD_TOKEN = (20, 21, 23)         # MA error codes: token missing, not accepted, invalid or expired
MA_SETUP_FAILED = 5                 # MA error code: helper or service unreachable, not the session
SIGNED_OUT = "browser session signed out"
DEFAULT_MA_URL = "http://d5369777-music-assistant:8095"


def read_build_version(manifest: Path) -> str | None:
    """Version from the manifest baked into this running image, not /data or Supervisor."""
    try:
        text = manifest.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return None
    versions = re.findall(r'^version:[ \t]*"([0-9]+\.[0-9]+\.[0-9]+[A-Za-z0-9.+-]*)"[ \t]*$', text, re.MULTILINE)
    return versions[0] if len(versions) == 1 else None


BUILD_VERSION = read_build_version(Path(__file__).with_name("addon-config.yaml"))


def iso_now() -> str:
    return datetime.now(TZ).isoformat(timespec="seconds")


# --------------------------------------------------------------------------- logging
class RedactFilter(logging.Filter):
    """Last line of defence: strip cookie/token-like content from log lines."""

    PATTERNS = [
        (re.compile(r"((?:__Secure-[\w-]+|SAPISID|APISID|HSID|SSID|SID|LOGIN_INFO|SIDCC|PREF|VISITOR_\w+)=)[^;\s\"']+"),
         r"\1***"),
        (re.compile(r"(?i)(bearer\s+)[\w\-.]+"), r"\1***"),
        (re.compile(r"(?i)(\"?(?:token|cookie|authorization)\"?\s*[:=]\s*\"?)[^\"',}\s]+"), r"\1***"),
        (re.compile(r"eyJ[\w-]{10,}\.[\w-]{10,}\.[\w-]+"), "***JWT***"),
    ]

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        for pat, rep in self.PATTERNS:
            msg = pat.sub(rep, msg)
        record.msg, record.args = msg, ()
        return True


log = logging.getLogger("ytm_sync")


def setup_logging(level: str) -> None:
    handler = logging.StreamHandler(sys.stdout)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S")
    fmt.converter = lambda ts: datetime.fromtimestamp(ts, TZ).timetuple()
    handler.setFormatter(fmt)
    handler.addFilter(RedactFilter())
    log.handlers[:] = [handler]
    log.setLevel(getattr(logging, level.upper(), logging.INFO))


def fingerprint(cookie: str) -> str:
    return hashlib.sha256(cookie.encode()).hexdigest()[:10] if cookie else "-"


# --------------------------------------------------------------------------- state
class State:
    def __init__(self) -> None:
        self.data: dict = {
            "status": "start",
            "message": "",
            "last_check": None,
            "last_ok": None,
            "last_refresh": None,
            "last_refresh_result": None,
            "browser_session": "unknown",
            "browser_checked": None,
            "provider_instance": None,
            "provider_state": None,
            "pushed_cookie": "",
            "pushed_fingerprint": "-",
            "last_deep_check": None,
            "retries": 0,
            "next_attempt_ts": 0,
            "last_browser_ts": 0,
            "refused_token": "",  # fingerprint of the MA token the user was told about
            "notice": None,  # message the user should still act on, see Service.announce
        }
        if os.path.exists(STATE_FILE):
            try:
                with open(STATE_FILE, encoding="utf-8") as fh:
                    self.data.update(json.load(fh))
            except (OSError, ValueError) as err:
                log.warning("State file unreadable (%s) – starting with empty state", err)

    def save(self) -> None:
        tmp = STATE_FILE + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(self.data, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, STATE_FILE)

    def __getitem__(self, k):
        return self.data.get(k)

    def __setitem__(self, k, v):
        self.data[k] = v

    def public(self) -> dict:
        return {k: self.data.get(k) for k in (
            "status", "message", "last_check", "last_ok", "last_refresh", "last_refresh_result",
            "browser_session", "browser_checked", "provider_instance", "provider_state",
            "pushed_fingerprint", "last_deep_check", "retries", "next_attempt_ts", "last_browser_ts"
        )}


# --------------------------------------------------------------------------- Home Assistant
class HomeAssistant:
    def __init__(self, notify_service: str, t: Translator) -> None:
        self.t = t
        self.token = os.environ.get("SUPERVISOR_TOKEN", "")
        if not self.token:
            try:
                with open("/run/s6/container_environment/SUPERVISOR_TOKEN", encoding="utf-8") as fh:
                    self.token = fh.read().strip()
            except OSError:
                pass
        if not self.token:
            log.warning("No SUPERVISOR_TOKEN – sensor and notifications in Home Assistant unavailable")
        self.notify_service = (notify_service or "").strip()

    def _call(self, method: str, path: str, body: dict | None = None) -> bool:
        """True if Home Assistant accepted the call."""
        if not self.token:
            return False
        req = urllib.request.Request(
            f"http://supervisor/core/api/{path}",
            data=json.dumps(body or {}).encode(),
            method=method,
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({}), sv.NoRedirect()).open(req, timeout=15) as resp:
                resp.read()
            return True
        except (urllib.error.URLError, OSError) as err:
            log.warning("Home Assistant call %s failed: %s", path, err)
            return False

    def set_sensor(self, state: State) -> None:
        d = state.public()
        icon = {"ok": "mdi:check-circle", "login_required": "mdi:account-alert",
                "dry_run": "mdi:test-tube", "refreshing": "mdi:refresh", "login_mode": "mdi:monitor-account"}
        attrs = {
            "friendly_name": "YTM Cookie Sync",
            "icon": icon.get(d["status"], "mdi:alert-circle"),
            **{k: d.get(k) for k in ("message", "last_check", "last_ok", "last_refresh", "last_refresh_result",
                                     "browser_session", "browser_checked", "provider_instance", "provider_state",
                                     "pushed_fingerprint", "last_deep_check", "retries")},
        }
        self._call("POST", "states/sensor.ytm_cookie_sync", {"state": d["status"], "attributes": attrs})

    def sensor_missing(self) -> bool:
        """True if Home Assistant no longer knows the sensor (e.g. after an HA restart)."""
        if not self.token:
            return False
        req = urllib.request.Request("http://supervisor/core/api/states/sensor.ytm_cookie_sync",
                                     headers={"Authorization": f"Bearer {self.token}"})
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({}), sv.NoRedirect()).open(req, timeout=10) as resp:
                resp.read()
            return False
        except urllib.error.HTTPError as err:
            return err.code == 404
        except (urllib.error.URLError, OSError):
            return False  # Home Assistant not reachable right now – try again later

    def notify(self, title: str, message: str, stamp: str, targets: list[str]) -> list[str]:
        """Show a message on the targets "panel" and "phone". Returns those that did not take it."""
        failed = []
        if "panel" in targets and not self._call("POST", "services/persistent_notification/create", {
                "notification_id": "ytm_cookie_sync", "title": title, "message": f"**{stamp}**\n\n{message}"}):
            failed.append("panel")
        if "phone" in targets and self.notify_service:
            # No deep link on purpose: the iOS companion app does not reliably open app/ingress
            # pages from notifications. The message points to the sidebar instead.
            if not self._phone(title=title, message=f"{stamp}: {message}{self.t('notify_suffix')}"):
                failed.append("phone")
        return failed

    def _phone(self, **body) -> bool:
        svc = self.notify_service.replace("notify.", "", 1)
        return self._call("POST", f"services/notify/{svc}", {**body, "data": {"tag": "ytm_cookie_sync"}})

    def dismiss(self, phone: bool = False) -> None:
        self._call("POST", "services/persistent_notification/dismiss", {"notification_id": "ytm_cookie_sync"})
        # Only the companion apps know this command; any other service would send it as text.
        if phone and self.notify_service.replace("notify.", "", 1).startswith("mobile_app_"):
            self._phone(message="clear_notification")


# --------------------------------------------------------------------------- Music Assistant
class MAError(Exception):
    pass


class MusicAssistant:
    def __init__(self, url: str, token: str) -> None:
        u = urllib.parse.urlparse(url)
        self.host = u.hostname or "d5369777-music-assistant"
        self.port = u.port or 8095
        self.token = token

    def _connect(self, timeout: float) -> WSClient:
        """Open an authenticated websocket session. The caller closes it."""
        if not self.token:
            raise MAError("No Music Assistant token configured (option ma_token)")
        try:
            ws = WSClient(self.host, self.port, "/ws", timeout=timeout)
        except OSError:
            raise MAError("Music Assistant unreachable") from None
        try:
            ws.recv_json()  # server info
            self._command(ws, "auth", {"token": self.token})
        except BaseException:
            ws.close()
            raise
        return ws

    @staticmethod
    def _command(ws: WSClient, cmd: str, args: dict, events: list | None = None):
        """Run one command. Setup flow events that precede its answer go to ``events``."""
        message_id = secrets.token_hex(8)
        ws.send_json({"message_id": message_id, "command": cmd, "args": args})
        while True:
            msg = ws.recv_json()
            if events is not None and msg.get("event") == "setup_flow_updated":
                events.append(msg)
            if msg.get("message_id") != message_id or msg.get("partial"):
                continue
            if "error_code" in msg:
                if cmd == "auth":
                    if msg["error_code"] in MA_BAD_TOKEN:
                        raise MAError("Music Assistant rejected the token")
                    raise MAError("Music Assistant unreachable (token not checked)")
                raise MAError(f"{cmd}: Music Assistant rejected the request")
            return msg.get("result")

    def call(self, commands: list[tuple[str, dict]], timeout: float = 180) -> list:
        """Run commands sequentially within one authenticated websocket session."""
        ws = None
        try:
            ws = self._connect(timeout)
            return [self._command(ws, cmd, args) for cmd, args in commands]
        except (WSClosed, OSError, ValueError):
            raise MAError("Connection to Music Assistant lost") from None
        finally:
            if ws:
                ws.close()

    def _submit(self, flow_id: str, values: dict) -> dict:
        """Submit a setup flow form and return the step it ends on.

        Music Assistant answers with a progress step when its check takes longer than two
        minutes, and forgets a flow as soon as it is finished. So the last step can not be
        asked for; it is pushed as an event to connections that are open at that moment.
        """
        deadline = time.time() + MA_FLOW_TIMEOUT
        events: list[dict] = []
        ws = None
        try:
            ws = self._connect(MA_LOAD_TIMEOUT)
            step = self._command(ws, "config/flows/submit",
                                 {"flow_id": flow_id, "values": values}, events) or {}
            while step.get("type") == "progress":
                if not events:
                    remaining = deadline - time.time()
                    if remaining <= 0:
                        raise MAError("Music Assistant did not finish checking in time")
                    ws.sock.settimeout(remaining)
                    events.append(ws.recv_json())
                msg = events.pop(0)
                if msg.get("event") == "setup_flow_updated" and msg.get("object_id") == flow_id:
                    step = msg.get("data") or step
            return step
        except TimeoutError:
            raise MAError("Music Assistant did not finish checking in time") from None
        except (WSClosed, OSError, ValueError):
            raise MAError("Connection to Music Assistant lost") from None
        finally:
            if ws:
                ws.close()

    def reload(self, instance_id: str) -> None:
        """Let Music Assistant load the provider again, with the session it has stored."""
        self.call([("config/providers/reload", {"instance_id": instance_id})], timeout=MA_LOAD_TIMEOUT)

    def reachable(self) -> bool:
        try:
            with urllib.request.urlopen(f"http://{self.host}:{self.port}/info", timeout=5) as resp:
                return resp.status == 200
        except (urllib.error.URLError, OSError):
            return False

    def ytmusic_status(self, wanted_instance: str = "") -> dict:
        configs, loaded = self.call([("config/providers", {"provider_domain": "ytmusic"}), ("providers", {})])
        configs = configs or []
        if wanted_instance:
            configs = [c for c in configs if c.get("instance_id") == wanted_instance]
        if not configs:
            return {"exists": False}
        conf = configs[0]
        inst = conf.get("instance_id")
        loaded_inst = next((p for p in (loaded or []) if p.get("instance_id") == inst), None)
        error = conf.get("last_error")
        return {
            "exists": True,
            "instance_id": inst,
            "enabled": conf.get("enabled"),
            "last_error": "provider reported an error" if error else None,
            "setup_failed": isinstance(error, dict) and error.get("error_code") == MA_SETUP_FAILED,
            "loaded": loaded_inst is not None,
            "available": bool(loaded_inst and loaded_inst.get("available", True)),
            "count": len(configs),
        }

    @staticmethod
    def _form_values(step: dict) -> dict:
        vals = {}
        for entry in step.get("config_entries") or step.get("entries") or []:
            if entry.get("type") in ("secure_string", "label", "divider", "alert"):
                continue
            val = entry.get("value")
            if val is None:
                val = entry.get("default_value")
            if val is not None:
                vals[entry["key"]] = val
        return vals

    def push_cookie(self, cookie: str, username: str, instance_id: str | None) -> tuple[bool, str]:
        """Send the cookies through the official setup flow. Returns (success, message)."""
        if instance_id:
            (step,) = self.call([("config/providers/reconfigure", {"instance_id": instance_id})])
        else:
            (step,) = self.call([("config/providers/setup", {"provider_domain": "ytmusic"})])
        if step.get("type") != "form":
            return False, "Unexpected Music Assistant setup flow step"
        values = self._form_values(step)
        values["cookie"] = cookie
        if username:
            values["username"] = username
        if not values.get("username"):
            self._abort(step)
            return False, "No YouTube username known (set option yt_username)"
        res = self._submit(step["flow_id"], values)
        rtype = res.get("type")
        if rtype == "finish":
            return True, "Music Assistant accepted the cookies (premium check passed)"
        if rtype == "form":
            self._abort(res)
            return False, "Music Assistant rejected the cookies"
        return False, "Music Assistant setup flow did not finish"

    def _abort(self, step: dict) -> None:
        try:
            self.call([("config/flows/abort", {"flow_id": step["flow_id"]})])
        except MAError:
            pass


# --------------------------------------------------------------------------- browser
class BrowserError(Exception):
    pass


def chromium_bin() -> str:
    for name in ("chromium-browser", "chromium"):
        if path := shutil.which(name):
            return path
    raise BrowserError("Chromium not found")


def user_agent() -> str:
    try:
        out = subprocess.run([chromium_bin(), "--version"], capture_output=True, text=True, timeout=20).stdout
        major = re.search(r"(\d+)\.", out).group(1)
    except (BrowserError, AttributeError, OSError, subprocess.SubprocessError):
        major = "156"
    arch = "aarch64" if os.uname().machine in ("aarch64", "arm64") else "x86_64"
    return f"Mozilla/5.0 (X11; Linux {arch}) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{major}.0.0.0 Safari/537.36"


def _as_chrome_user(cmd: list[str]) -> list[str]:
    return ["su-exec", "chrome"] + cmd if os.geteuid() == 0 and shutil.which("su-exec") else cmd


def _login_env() -> dict[str, str]:
    """Environment of the sign-in processes: they show web pages and must not see SUPERVISOR_TOKEN."""
    env = {key: os.environ[key] for key in LOGIN_ENV if key in os.environ}
    return {"PATH": os.defpath, **env, "DISPLAY": LOGIN_DISPLAY}


def _remove_stale_locks() -> None:
    for name in ("SingletonLock", "SingletonSocket", "SingletonCookie"):
        try:
            os.unlink(os.path.join(PROFILE_DIR, name))
        except FileNotFoundError:
            pass
        except OSError as err:
            log.debug("Cannot remove lock file %s: %s", name, err)


def _read_yt_cookies() -> list[dict]:
    try:
        return cookiedb.read_cookies(PROFILE_DIR, YT_HOSTS)
    except (cookiedb.CookieDBError, OSError, sqlite3.Error, UnicodeDecodeError) as err:
        raise BrowserError(f"Cookie database unreadable: {err}") from err


class Browser:
    """Chromium sign-in mode (visible through VNC) and cookie database access."""

    def __init__(self, language: str) -> None:
        self.lock = threading.Lock()
        self.login_procs: list[subprocess.Popen] = []
        self.size_lock = threading.Lock()
        self._login_owns_lock = False
        self.login_started = 0.0
        self.ua = user_agent()
        self.lang = "de-DE" if language == "de" else "en-US"
        self.flags = [
            f"--user-data-dir={PROFILE_DIR}",
            "--password-store=basic",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-dev-shm-usage",
            "--no-sandbox",  # container without user namespaces; browser runs as dedicated user "chrome"
            "--disable-features=Translate,MediaRouter",
            f"--lang={self.lang}",
        ]

    def login_active(self) -> bool:
        return bool(self.login_procs) and self.login_procs[-1].poll() is None

    def cleanup_closed_login(self) -> bool:
        """Reap orphaned login helpers after Chromium exits outside the panel."""
        if not self.login_procs or self.login_active():
            return False
        self.stop_login()
        return True

    def start_login(self, url: str = YTM_URL) -> None:
        if self.login_active():
            return
        self.cleanup_closed_login()
        if not self.lock.acquire(timeout=120):
            raise BrowserError("Browser busy")
        self._login_owns_lock = True
        started: list[subprocess.Popen] = []
        chrome: subprocess.Popen | None = None
        try:
            _remove_stale_locks()
            env = _login_env()
            width, height = LOGIN_SIZE
            xvfb = subprocess.Popen(["Xvfb", LOGIN_DISPLAY, "-screen", "0", f"{width}x{height}x24", "-nolisten", "tcp"],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
            started.append(xvfb)
            time.sleep(1.5)
            vnc = subprocess.Popen(["x11vnc", "-display", LOGIN_DISPLAY, "-localhost", "-rfbport", str(VNC_PORT),
                                    "-forever", "-shared", "-nopw", "-quiet", "-noxdamage"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
            started.append(vnc)
            # deliberately WITHOUT remote debugging: a normal browser for the Google sign-in
            chrome = subprocess.Popen(
                _as_chrome_user([chromium_bin(), *self.flags, f"--user-agent={self.ua}",
                                 "--window-position=0,0", f"--window-size={width},{height}", "--start-maximized", url]),
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
            started.append(chrome)
            self.login_procs = started
            self.login_started = time.time()
            log.info("Sign-in mode started")
        except Exception:
            try:
                self._stop_login_processes(started, chrome)
            finally:
                self.login_procs = []
                self._release_login_lock()
            raise

    def resize_login(self, width: int, height: int) -> bool:
        """Fit the sign-in window to the screen it is shown on, so that pages use their phone layout."""
        width, height = (max(low, min(high, value))
                         for low, high, value in zip(LOGIN_SIZE_MIN, LOGIN_SIZE, (width, height)))
        with self.size_lock:
            if not self.login_active():
                return False
            script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "screen.py")
            try:
                done = subprocess.run(_as_chrome_user([sys.executable, script, str(width), str(height)]),
                                      env={"DISPLAY": LOGIN_DISPLAY, "PATH": os.environ.get("PATH", os.defpath)}, timeout=30,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except (OSError, subprocess.SubprocessError) as err:
                log.warning("Sign-in window size not changed (%s)", err.__class__.__name__)
                return False
            if done.returncode:
                log.warning("Sign-in window size not changed to %dx%d", width, height)
            return done.returncode == 0

    def _release_login_lock(self) -> None:
        if self._login_owns_lock:
            self._login_owns_lock = False
            self.lock.release()

    @staticmethod
    def _stop_login_processes(procs: list[subprocess.Popen],
                              chrome: subprocess.Popen | None) -> None:
        for proc in reversed(procs):
            if proc.poll() is None:
                # Chromium: SIGINT instead of SIGTERM – only then are cookies reliably flushed (tested)
                try:
                    proc.send_signal(signal.SIGINT if proc is chrome else signal.SIGTERM)
                    proc.wait(30)
                except ProcessLookupError:
                    # It exited between poll() and signalling.
                    proc.poll()
                except subprocess.TimeoutExpired:
                    log.warning("Process did not terminate – killing it")
                    proc.kill()
                    proc.wait()

    def stop_login(self) -> None:
        if not self.login_procs:
            return
        chrome = self.login_procs[-1]
        try:
            self._stop_login_processes(self.login_procs, chrome)
            time.sleep(2)
        finally:
            self.login_procs = []
            self._release_login_lock()
        self.log_profile("after sign-in mode")
        log.info("Sign-in mode ended")

    def export_cookies(self) -> dict:
        """Read the YouTube cookies from the profile database and check with ONE plain page
        request whether YouTube considers them signed in. The browser is not started."""
        if self.login_active():
            raise BrowserError("Sign-in mode active – check only after the sign-in is finished")
        self.cleanup_closed_login()
        if not self.lock.acquire(timeout=120):
            raise BrowserError("Browser busy")
        try:
            cookies = _read_yt_cookies()
        finally:
            self.lock.release()
        header = cookiedb.cookie_header(cookies)
        names = sorted({c["name"] for c in cookies if not c["partitioned"]})
        complete = all(n in names for n in NEEDED_COOKIES)
        logged = deep_check(header, self.ua, self.lang) if complete else False
        log.info("Cookie database: %d YouTube cookies (%s), complete=%s, YouTube check signed_in=%s, fingerprint=%s",
                 len(names), ",".join(names), complete, logged, fingerprint(header))
        return {
            "logged_in": logged is True,
            "check_failed": logged is None,
            "consent": "SOCS" not in names,
            "cookie": header,
            "names": names,
            "complete": complete,
        }

    @staticmethod
    def peek_signin() -> tuple[bool, str]:
        """During sign-in mode: (sign-in cookies complete?, fingerprint of the cookie header)."""
        try:
            cookies = _read_yt_cookies()
        except BrowserError:
            return False, "-"
        names = {c["name"] for c in cookies if not c["partitioned"]}
        return all(n in names for n in NEEDED_COOKIES), fingerprint(cookiedb.cookie_header(cookies))

    @staticmethod
    def log_profile(when: str) -> None:
        """Diagnostics without content: size and age of the cookie database."""
        try:
            st = os.stat(cookiedb.find_db(PROFILE_DIR))
            log.info("Profile %s: cookie DB %d bytes, modified %s", when, st.st_size,
                     datetime.fromtimestamp(st.st_mtime, TZ).strftime("%Y-%m-%d %H:%M:%S"))
        except (cookiedb.CookieDBError, OSError) as err:
            log.info("Profile %s: no cookie DB (%s)", when, err)


def deep_check(cookie: str, ua: str, lang: str = "en-US") -> bool | None:
    """One plain page request with the cookies: still signed in? True/False, None if
    inconclusive. Response cookies are discarded."""
    if not cookie:
        return None
    req = urllib.request.Request(YTM_URL, headers={"Cookie": cookie, "User-Agent": ua,
                                                   "Accept-Language": f"{lang},{lang[:2]};q=0.9"})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({}), sv.NoRedirect()).open(req, timeout=30) as resp:
            body = resp.read(3_000_000).decode("utf-8", errors="replace")
    except urllib.error.HTTPError as err:  # redirects are not followed and end up here, too
        host = urllib.parse.urlsplit(err.headers.get("Location") or "").hostname
        log.warning("Deep check: YouTube answered %d%s – inconclusive", err.code, f" (redirect to {host})" if host else "")
        return None
    except (urllib.error.URLError, OSError) as err:
        log.warning("Deep check: YouTube unreachable (%s)", err)
        return None
    if '"LOGGED_IN":true' in body:
        return True
    if '"LOGGED_IN":false' in body:
        return False
    return None


# --------------------------------------------------------------------------- ingress web server
class Handler(http.server.SimpleHTTPRequestHandler):
    service = None  # type: Service
    _static = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=NOVNC_DIR, **kwargs)

    def send_head(self):
        self._static = True
        try:
            return super().send_head()
        finally:
            self._static = False

    def end_headers(self):
        # Panel and noVNC files: the browser may keep them, but must ask before each use (usually
        # a short 304). Without this it guesses a lifetime from Last-Modified, up to several days,
        # and keeps showing the old panel after an update.
        if self._static:
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def log_message(self, fmt, *args):  # no access logs
        return

    def _allowed(self) -> bool:
        if self.client_address[0] in (INGRESS_PROXY_IP, "127.0.0.1"):
            return True
        self.send_error(403, "Only reachable through Home Assistant ingress")
        return False

    def _api_path(self) -> str:
        # Supervisor normally strips the ingress prefix; accept its exact prefixed form too.
        parsed = urllib.parse.urlsplit(self.path)
        if parsed.scheme or parsed.netloc or parsed.query or parsed.fragment:
            return ""
        path = parsed.path
        prefixed = re.fullmatch(r"/api/hassio_ingress/[A-Za-z0-9_-]+(/api/[a-z_]+(?:/[a-z_]+)?)", path)
        return prefixed.group(1) if prefixed else path

    def _same_origin(self) -> bool:
        site = self.headers.get("Sec-Fetch-Site")
        if site and site != "same-origin":
            return False
        host = self.headers.get("Host", "")
        if not host or any(c.isspace() or c in "/\\@" for c in host):
            return False
        origin = self.headers.get("Origin")
        if not origin:
            return True
        try:
            u = urllib.parse.urlsplit(origin)
            if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password or u.path or u.query or u.fragment:
                return False
            # The trusted Supervisor proxy may replace Host. Modern browsers still
            # supply an unforgeable same-origin Fetch Metadata header in that case.
            return u.netloc.lower() == host.lower() or site == "same-origin"
        except ValueError:
            return False

    def do_GET(self):
        if not self._allowed():
            return
        path = self._api_path()
        p = urllib.parse.urlparse(self.path).path
        if p.endswith("/websockify"):
            return self._ws_bridge()
        if path == "/api/status":
            return self._json(self.service.status_payload())
        if path == "/api/setup":
            return self._json(self.service.setup_payload())
        return super().do_GET()

    def do_POST(self):
        if not self._allowed():
            return
        if not self._same_origin():
            return self.send_error(403)
        if self.headers.get("Transfer-Encoding"):
            return self.send_error(400)
        path = self._api_path()
        if path.startswith("/api/setup/"):
            action = path.removeprefix("/api/setup/")
            if action not in ("install_po", "start_ma", "save_token", "save_email", "login", "finish"):
                return self.send_error(404)
            nonce = self.headers.get("X-YTM-Setup-Token", "")
            if not nonce.isascii() or not secrets.compare_digest(nonce, self.service.setup_nonce):
                return self.send_error(403)
            body = self._json_body()
            if body is None:
                return None
            return self._json({**self.service.setup_action(action, body), "op": self.service.op})
        if path == "/api/view":
            body = self._json_body()
            if body is None:
                return None
            size = [body.get("width"), body.get("height")]
            if any(type(value) is not int for value in size):
                return self.send_error(400)
            return self._json({"ok": self.service.browser.resize_login(*size)})
        if path in ("/api/login", "/api/login_done", "/api/refresh", "/api/check"):
            action = path.rsplit("/", 1)[-1]
            return self._json({**self.service.request_command(action), "op": self.service.op})
        self.send_error(404)

    def _json_body(self) -> dict | None:
        """The JSON object of a POST request, or None after answering with an error."""
        error, body = 400, None
        if self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
            error = 415
        else:
            try:
                raw_size = self.headers.get("Content-Length", "")
                size = int(raw_size) if raw_size.isascii() and raw_size.isdecimal() else -1
                if size > 8192:
                    error = 413
                elif size >= 0:
                    raw = self.rfile.read(size)
                    body = json.loads(raw) if len(raw) == size else None
            except (ValueError, OSError):
                pass
        if isinstance(body, dict):
            return body
        self.send_error(error)
        return None

    def _json(self, obj):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _ws_bridge(self):
        """WebSocket (noVNC) <-> TCP (x11vnc), only while sign-in mode is active."""
        if not self.service.browser.login_active():
            self.send_error(409, "Sign-in mode not active")
            return
        key = self.headers.get("Sec-WebSocket-Key", "")
        accept = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest())
        proto = (self.headers.get("Sec-WebSocket-Protocol") or "").split(",")[0].strip()
        self.send_response(101)
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", accept.decode())
        if proto:
            self.send_header("Sec-WebSocket-Protocol", proto)
        self.end_headers()
        client = self.connection
        try:
            vnc = socket.create_connection(("127.0.0.1", VNC_PORT), timeout=10)
        except OSError:
            return
        vnc.settimeout(None)
        client.settimeout(None)
        stop = threading.Event()

        def vnc_to_ws():
            try:
                while not stop.is_set():
                    data = vnc.recv(65536)
                    if not data:
                        break
                    send_frame(client, data, opcode=0x2, mask=False)
            except OSError:
                pass
            stop.set()

        threading.Thread(target=vnc_to_ws, daemon=True).start()
        try:
            while not stop.is_set():
                _op, data = recv_frame(client)
                vnc.sendall(data)
        except (WSClosed, OSError):
            pass
        stop.set()
        try:
            vnc.close()
        except OSError:
            pass
        self.close_connection = True


class ThreadingServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


# --------------------------------------------------------------------------- service
class Service:
    # What the user started last. The panel shows it and offers no second start while it runs.
    # state: idle | running | done | error; message: key of a panel text; seq only ever grows.
    op: dict = {"seq": 0, "action": None, "state": "idle", "message": "", "detail": ""}
    op_lock = threading.Lock()
    login_ok_since = 0.0
    wizard_activation_queued = False

    def __init__(self) -> None:
        with open(OPTIONS_FILE, encoding="utf-8") as fh:
            self.opt = json.load(fh)
        setup_logging(self.opt.get("log_level", "info"))
        self.language = self.opt.get("language") or "auto"
        if self.language not in ("en", "de"):
            self.language = "de" if sv.ha_language() == "de" else "en"
        self.t = Translator(self.language)
        self.state = State()
        self.ha = HomeAssistant(self.opt.get("notify_service", ""), self.t)
        self.env: dict = {}
        self.env_error = ""
        self.ma = MusicAssistant(self.opt.get("ma_url") or DEFAULT_MA_URL, self.opt.get("ma_token", ""))
        self.browser = Browser(self.language)
        self.commands: queue.Queue = queue.Queue()
        self.dry_run = bool(self.opt.get("dry_run", True))
        self.interval = int(self.opt.get("check_interval_minutes", 30)) * 60
        self.deep_hours = int(self.opt.get("deep_check_hours", 12))
        self.max_retries = int(self.opt.get("max_retries", 3))
        self.auto_finish = False
        self.login_baseline = "-"
        self.login_ok_since = 0.0
        self.login_previous_status: tuple[str, str] | None = None
        self.ma_reachable: bool | None = None
        self.next_ma_poll = 0.0
        self.next_sensor_check = time.time() + 60
        self.token_state = "unknown"      # unknown | ok | missing | rejected | no_admin | unreachable
        self.setup_job = {"action": None, "state": "idle", "message": ""}
        self.wizard_pending = False
        self.wizard_activation_queued = False
        self.setup_lock = threading.Lock()
        self.setup_nonce = secrets.token_urlsafe(32)

    # ---- one user action at a time
    def _op_begin(self, action: str) -> bool:
        with self.op_lock:
            if self.op["state"] == "running":
                return False
            # Time based, so that an open panel also follows after a restart of the app.
            seq = max(self.op["seq"] + 1, int(time.time() * 1000))
            self.op = {"seq": seq, "action": action, "state": "running", "message": "", "detail": ""}
            return True

    def _op_end(self, action: str, failed: str = "", detail: str = "") -> None:
        with self.op_lock:
            if self.op["state"] == "running" and self.op["action"] == action:
                self.op = {"seq": self.op["seq"] + 1, "action": action, "state": "error" if failed else "done",
                           "message": failed, "detail": detail}

    def request_command(self, action: str) -> dict:
        """Panel buttons: queue a command once; further clicks are refused until it is finished."""
        if action != "login_done" and self.browser.login_active():
            return {"ok": False, "message": "login_open"}
        if not self._op_begin(action):
            return {"ok": False, "message": "busy"}
        self.commands.put(action)
        return {"ok": True, "queued": action}

    # ---- setup wizard
    def _existing_active(self) -> bool:
        # Legacy and manually configured active installations must keep their settings.
        return not self.dry_run and not self.wizard_activation_queued and bool(self.opt.get("ma_token"))

    def _detect(self) -> None:
        try:
            configured = self.opt.get("ma_url") or DEFAULT_MA_URL
            preferred = next((slug for slug in sv.MA_SLUGS
                              if urllib.parse.urlsplit(configured).hostname == sv.hostname(slug)), None)
            # Do not silently switch a configured account to a different MA server.
            preserve = bool(self.opt.get("ma_token")) or configured.rstrip("/") != DEFAULT_MA_URL
            self.env = sv.environment(preferred=preferred, preserve=preserve)
            self.env_error = ""
        except (sv.SupervisorError, ValueError):
            self.env, self.env_error = {}, "Supervisor detection unavailable"

    def _ma_url(self) -> str:
        configured = self.opt.get("ma_url") or DEFAULT_MA_URL
        if self.opt.get("ma_token") or configured.rstrip("/") != DEFAULT_MA_URL:
            return configured
        slug = self.env.get("ma_slug")
        return f"http://{sv.hostname(slug)}:8095" if slug in sv.MA_SLUGS else configured

    @staticmethod
    def _target_label(url: str) -> str:
        # Never return a configured URL's userinfo, path, query or fragment to the panel.
        u = urllib.parse.urlsplit(url)
        return f"{u.hostname or 'd5369777-music-assistant'}:{u.port or 8095}"

    @staticmethod
    def _token_result(client: MusicAssistant) -> str:
        if not client.token:
            return "missing"
        try:
            client.call([("config/providers", {"provider_domain": "ytmusic"})], timeout=20)
            return "ok"
        except MAError as err:
            text = str(err)
            return ("rejected" if "rejected the token" in text else
                    "unreachable" if ("unreachable" in text or "lost" in text) else "no_admin")

    def validate_token(self) -> str:
        self.token_state = self._token_result(self.ma)
        return self.token_state

    def _save_options(self, changes: dict) -> None:
        # Persist first. Failed writes must never replace working runtime settings.
        sv.save_own_options(changes)
        self.opt.update(changes)

    def setup_payload(self) -> dict:
        if self._existing_active():
            return {"complete": True, "language": self.language, "csrf": self.setup_nonce}
        self._detect()
        active = self.browser.login_active()
        complete_cookies = Browser.peek_signin()[0] if not active else False
        env, err = self.env, self.env_error
        steps = {
            "ma": "ok" if env.get("ma_state") == "started" else
                  ("stopped" if env.get("ma_slug") else ("unknown" if err else "missing")),
            "po": "ok" if env.get("po_state") == "started" else
                  ("stopped" if env.get("po_state") else ("unknown" if err else "missing")),
            "token": self.token_state,
            "email": "ok" if self.opt.get("yt_username") else "missing",
            "signin": "ok" if not active and complete_cookies and self.state["browser_session"] == "signed in" else "missing",
            "active": "ok" if not self.dry_run and not self.wizard_activation_queued
                      and self.state["provider_state"] == "ok" else "missing",
        }
        # A read-only status call never saves options, sends cookies or exports an email address.
        return {"steps": steps, "complete": False, "ma_slug": env.get("ma_slug"),
                "ma_target": self._target_label(self._ma_url()) if env.get("ma_slug") else "",
                "env_error": err, "job": dict(self.setup_job),
                "login_active": active, "language": self.language, "csrf": self.setup_nonce}

    def _app_job(self, action: str, slug: str) -> None:
        try:
            if action == "install_po":
                sv.install_and_start(sv.PO_SLUG)
            elif action == "start_ma" and slug in sv.MA_SLUGS:
                sv.start_ma(slug)
            else:
                raise sv.SupervisorError("unsupported app")
            wanted = "po_state" if action == "install_po" else "ma_state"
            for _ in range(APP_START_CHECKS):       # success only once the app really runs
                self._detect()
                if self.env.get(wanted) == "started":
                    break
                time.sleep(2)
            else:
                raise sv.SupervisorError("app is not running")
            self.setup_job.update(state="done", message="")
            self._op_end(action)
        except Exception as err:  # an unexpected error must not leave the wizard waiting forever
            log.warning("Setup: requested app action failed (%s)", err.__class__.__name__)
            self.setup_job.update(state="error", message="app_failed")
            self._op_end(action, "app_failed")

    def _prerequisites(self, *, token: bool = False, email: bool = False) -> bool:
        self._detect()
        if self.env.get("ma_state") != "started" or self.env.get("po_state") != "started":
            return False
        if token and self.validate_token() != "ok":
            return False
        return not email or bool(self.opt.get("yt_username"))

    def setup_action(self, action: str, body: dict) -> dict:
        """Explicit wizard actions; never initiate changes from a status read."""
        if not self.setup_lock.acquire(blocking=False):
            return {"ok": False, "message": "busy"}
        try:
            if self._existing_active():
                return {"ok": False, "message": "already_active"}
            if self.setup_job["state"] == "running" or self.wizard_activation_queued:
                return {"ok": False, "message": "busy"}
            if self.browser.login_active():
                return {"ok": False, "message": "login_open"}
            if not self._op_begin(action):
                return {"ok": False, "message": "busy"}
            result = {"ok": False, "message": "internal"}
            try:
                result = self._setup_action(action, body)
            finally:
                # Started or queued work ends its own entry later.
                if not result["ok"] or action in ("save_token", "save_email"):
                    self._op_end(action, result.get("message", ""))
            return result
        finally:
            self.setup_lock.release()

    def _setup_action(self, action: str, body: dict) -> dict:
        try:
            if action in ("install_po", "start_ma"):
                if body.get("confirm") is not True:
                    return {"ok": False, "message": "confirmation"}
                self._detect()
                slug = self.env.get("ma_slug")
                if not slug or slug not in sv.MA_SLUGS:
                    return {"ok": False, "message": "prerequisites"}
                if action == "install_po" and self.env.get("ma_state") != "started":
                    return {"ok": False, "message": "prerequisites"}
                self.setup_job.update(action=action, state="running", message="")
                threading.Thread(target=self._app_job, args=(action, slug), daemon=True).start()
                return {"ok": True}
            if action == "save_token":
                token = body.get("token")
                if not isinstance(token, str):
                    return {"ok": False, "message": "token"}
                token = token.strip()
                if not 20 <= len(token) <= 4096 or any(c.isspace() for c in token):
                    return {"ok": False, "message": "token"}
                if not self._prerequisites():
                    return {"ok": False, "message": "prerequisites"}
                target = self._ma_url()
                # Exact displayed target must match before a new token can be sent there.
                if body.get("target") != self._target_label(target):
                    return {"ok": False, "message": "prerequisites"}
                candidate = MusicAssistant(target, token)
                result = self._token_result(candidate)
                if result != "ok":
                    return {"ok": False, "message": result}
                changes = {"ma_token": token}
                if target != (self.opt.get("ma_url") or DEFAULT_MA_URL):
                    changes["ma_url"] = target
                self._save_options(changes)
                self.ma = candidate
                self.token_state = "ok"
                return {"ok": True}
            if action == "save_email":
                email = body.get("email")
                if not isinstance(email, str) or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email.strip()) or len(email) > 200:
                    return {"ok": False, "message": "email"}
                if not self._prerequisites(token=True):
                    return {"ok": False, "message": "prerequisites"}
                self._save_options({"yt_username": email.strip()})
                return {"ok": True}
            if action == "login":
                if self.wizard_pending or not self._prerequisites(token=True, email=True):
                    return {"ok": False, "message": "prerequisites"}
                self.wizard_pending = True
                self.commands.put("login")
                return {"ok": True}
            if action == "finish":
                if body.get("confirm") is not True:
                    return {"ok": False, "message": "confirmation"}
                if not self._prerequisites(token=True, email=True) or self.state["browser_session"] != "signed in" or not Browser.peek_signin()[0]:
                    return {"ok": False, "message": "prerequisites"}
                self.wizard_activation_queued = True
                self.commands.put("wizard_finish")
                return {"ok": True}
        except sv.SupervisorError:
            return {"ok": False, "message": "save_failed"}
        return {"ok": False, "message": "unknown action"}

    @staticmethod
    def _signin_problem(exp: dict | None) -> str:
        if exp and exp["complete"] and exp["logged_in"]:
            return ""
        return "signin_unclear" if not exp or (exp["complete"] and exp.get("check_failed")) else "not_signed_in"

    def wizard_finish(self) -> str:
        """Only the confirmed UI action can leave test mode and update MA. Returns what failed, if anything."""
        if not self.wizard_activation_queued:
            return ""
        try:
            if not self.dry_run or self.browser.login_active() or not self._prerequisites(token=True, email=True):
                return "prerequisites"
            problem = self._signin_problem(self._verify_browser_only())
            if problem:
                return problem
            wanted = self.opt.get("ma_instance_id") or ""
            try:
                status = self.ma.ytmusic_status(wanted)
            except MAError:
                self.set_status("ma_error", self.t("wizard_token"))
                return "finish_failed"
            if (wanted and not status["exists"]) or (status["exists"] and
                    (not status["enabled"] or (status.get("count", 1) > 1 and not wanted))):
                self.set_status("error", self.t("wizard_provider"))
                return "finish_failed"
            self.state["next_attempt_ts"] = 0
            self.state["last_browser_ts"] = 0
            # One explicitly authorised attempt; do not persist live mode on failure.
            self.dry_run = False
            try:
                self.refresh(status.get("instance_id"), reason="confirmed setup activation", manual=True)
            finally:
                self.dry_run = True
            if self.state["status"] != "ok" or self.state["last_refresh_result"] != "success":
                return "finish_failed"
            try:
                self._save_options({"dry_run": False})
            except sv.SupervisorError:
                self.set_status("error", self.t("wizard_save"))
                return "finish_failed"
            self.dry_run = False
            log.info("Setup: confirmed activation succeeded")
            return ""
        finally:
            self.wizard_activation_queued = False

    # ---- helpers
    def set_status(self, status: str, message: str, notify: str | None = None) -> None:
        changed = status != self.state["status"] or message != self.state["message"]
        self.state["status"], self.state["message"] = status, message
        self.state.save()
        self.ha.set_sensor(self.state)
        if changed:
            level = logging.INFO if status in ("ok", "dry_run", "login_mode", "refreshing") else logging.WARNING
            log.log(level, "Status %s: %s", status, message)
        if notify:
            self.announce(status, notify, message)
        elif status == "ok":
            self._settle_notice()

    def announce(self, kind: str, title: str, message: str) -> None:
        """Tell the user, and keep trying until Home Assistant took the message."""
        self.state["notice"] = {"kind": kind, "title": title, "message": message,
                                "stamp": datetime.now(TZ).strftime(self.t("stamp")),
                                "open": ["panel", "phone"], "tries": 0, "next_ts": 0}
        self._deliver_notice()

    def _deliver_notice(self) -> None:
        notice = self.state["notice"]
        if not notice or not notice["open"] or time.time() < notice["next_ts"]:
            return
        notice["open"] = self.ha.notify(notice["title"], notice["message"], notice["stamp"], notice["open"])
        notice["tries"] += 1
        notice["next_ts"] = time.time() + 60 * 2 ** (notice["tries"] - 1)
        if notice["open"] and notice["tries"] >= NOTICE_TRIES:
            log.warning("Notification not delivered (%s) – giving up", ", ".join(notice["open"]))
            notice["open"] = []
        self.state.save()

    def _settle_notice(self) -> None:
        """Withdraw the message, unless it is about a failed sign-in that is still missing."""
        notice = self.state["notice"]
        if notice and notice["kind"] == "login_not_detected" and self.state["browser_session"] == "signed out":
            return
        self.ha.dismiss(phone=bool(notice))
        if notice:
            self.state["notice"] = None
            self.state.save()

    def status_payload(self) -> dict:
        d = self.state.public()
        active = self.browser.login_active()
        # Live mode counts only once the activation is confirmed and saved.
        d.update(login_active=active, login_detected=bool(active and self.login_ok_since), op=self.op,
                 dry_run=bool(self.dry_run or self.wizard_activation_queued), language=self.language,
                 addon_version=BUILD_VERSION, now=datetime.now(TZ).strftime(self.t("stamp")))
        return d

    # ---- main logic
    @staticmethod
    def _healthy(st: dict) -> bool:
        return bool(st.get("exists") and st["enabled"] and st["loaded"] and st["available"]
                    and not st["last_error"])

    def _token_refused(self) -> None:
        """Without a valid token nothing can be checked, so say it, but only once per token."""
        self.token_state = "rejected"
        self.state["provider_state"] = "token refused"
        token = fingerprint(self.opt.get("ma_token") or "")
        told = self.state["refused_token"] == token
        self.state["refused_token"] = token
        self.set_status("ma_error", self.t("token_refused"), notify=None if told else self.t("token_refused_title"))

    def _token_accepted(self) -> None:
        if self.state["refused_token"]:
            self.token_state = "ok"
            self.state["refused_token"] = ""
            if (self.state["notice"] or {}).get("kind") == "ma_error":
                self._settle_notice()

    def _ok_text(self) -> str:
        return self.t("ok_no_spare" if self.state["browser_session"] == "signed out" else "ok")

    def _check_own_session(self) -> None:
        """Music Assistant runs on a session of its own: would ours still be there to help?"""
        try:
            exp = self.browser.export_cookies()
        except (BrowserError, OSError) as err:
            log.info("Deep check: own browser session not readable (%s)", err)
            return
        if exp["complete"] and exp["check_failed"]:
            return
        self.state["browser_checked"] = iso_now()
        self.state["browser_session"] = "signed in" if exp["logged_in"] and exp["complete"] else "signed out"
        log.info("Deep check: own browser session %s", self.state["browser_session"])

    def check(self, force_refresh: bool = False) -> None:
        self.state["last_check"] = iso_now()
        try:
            st = self.ma.ytmusic_status(self.opt.get("ma_instance_id") or "")
        except MAError as err:
            self.state["provider_state"] = "unknown"
            if "rejected the token" in str(err):
                self._token_refused()
                return
            self.set_status("ma_error", str(err))
            return
        self._token_accepted()
        if not st["exists"]:
            self.state["provider_instance"] = None
            self.state["provider_state"] = "not configured"
            if force_refresh:
                self.refresh(instance_id=None, reason="manual: create YouTube Music provider", manual=True)
            elif self.opt.get("auto_create_provider"):
                self.refresh(instance_id=None, reason="YouTube Music provider missing – creating it")
            else:
                self.set_status("no_provider", self.t("no_provider"))
            return
        inst = st["instance_id"]
        self.state["provider_instance"] = inst
        healthy = self._healthy(st)
        self.state["provider_state"] = "ok" if healthy else (
            st["last_error"] or ("disabled" if not st["enabled"] else "not loaded"))
        if not st["enabled"]:
            self.set_status("provider_disabled", self.t("provider_disabled"))
            return
        reason = None
        if force_refresh:
            reason = "manual request"
        elif not healthy:
            reason = f"provider error: {st['last_error'] or 'not loaded/available'}"
        elif self.deep_hours and not self.dry_run and self._deep_due():
            self.state["last_deep_check"] = iso_now()
            res = None
            if self.state["pushed_cookie"]:
                res = deep_check(self.state["pushed_cookie"], self.browser.ua, self.browser.lang)
            else:
                self._check_own_session()
            if res is False:
                reason = "deep check: the cookies last sent are no longer signed in"
            elif res is True:
                log.info("Deep check: the cookies last sent are still signed in")
        if reason is None:
            self.state["retries"] = 0
            self.state["last_ok"] = iso_now()
            self.set_status("ok", self._ok_text())
            return
        self.refresh(instance_id=inst, reason=reason, manual=force_refresh)

    def _deep_due(self) -> bool:
        if not self.state["pushed_cookie"] and self.state["browser_session"] == "unknown":
            return False  # never signed in here, nothing to check
        last = self.state["last_deep_check"]
        if not last:
            return True
        return (datetime.now(TZ) - datetime.fromisoformat(last)).total_seconds() >= self.deep_hours * 3600

    def refresh(self, instance_id: str | None, reason: str, manual: bool = False) -> None:
        now = time.time()
        if not manual:
            if now < (self.state["next_attempt_ts"] or 0):
                if self.state["last_refresh_result"] == SIGNED_OUT:
                    # nothing to wait for: only the user can help, so keep saying that
                    asked = (self.state["notice"] or {}).get("kind") == "login_required"
                    self.set_status("login_required", self.t("login_required", hint=""),
                                    notify=None if asked else self.t("login_required_title"))
                    return
                wait = int(((self.state["next_attempt_ts"] or 0) - now) / 60)
                self.set_status(self.state["status"] if self.state["status"] != "ok" else "error",
                                self.t("next_attempt", reason=reason, wait=wait))
                return
            if now - (self.state["last_browser_ts"] or 0) < MIN_BROWSER_INTERVAL:
                return
            if instance_id and not self.dry_run and self._settled_by_ma(instance_id, reason):
                return
        log.info("Renewal started: %s", reason)
        if manual or self.state["status"] != "login_required":  # no flapping on the daily retry
            self.set_status("refreshing", self.t("refreshing", reason=reason))
        self.state["last_browser_ts"] = now
        self.state["last_refresh"] = iso_now()
        try:
            exp = self.browser.export_cookies()
        except (BrowserError, OSError) as err:
            self._fail(f"cookie read failed: {err}")
            return
        self.state["browser_checked"] = iso_now()
        if exp["complete"] and exp["check_failed"]:
            self._fail(self.t("check_unclear"))
            return
        if not exp["logged_in"] or not exp["complete"]:
            self.state["browser_session"] = "signed out"
            self.state["next_attempt_ts"] = now + LOGIN_REQUIRED_RECHECK
            self.state["last_refresh_result"] = SIGNED_OUT
            hint = self.t("consent_hint") if exp["consent"] else ""
            self.set_status("login_required", self.t("login_required", hint=hint),
                            notify=self.t("login_required_title"))
            return
        self.state["browser_session"] = "signed in"
        if self.dry_run:
            self.state["last_refresh_result"] = "dry run – not sent"
            self.set_status("dry_run", self.t("dry_run", fp=fingerprint(exp["cookie"])))
            return
        try:
            ok, msg = self.ma.push_cookie(exp["cookie"], self.opt.get("yt_username") or "", instance_id)
        except MAError as err:
            ok, msg = False, str(err)
        if not ok:
            self._fail(msg)
            return
        log.info("%s", msg)
        self.state["pushed_cookie"] = exp["cookie"]
        self.state["pushed_fingerprint"] = fingerprint(exp["cookie"])
        self.state["last_deep_check"] = iso_now()
        self.state["retries"] = 0
        self.state["next_attempt_ts"] = 0
        self.state["last_refresh_result"] = "success"
        time.sleep(20)  # follow-up check
        try:
            st = self.ma.ytmusic_status(self.opt.get("ma_instance_id") or "")
            good = st.get("exists") and st.get("available") and not st.get("last_error")
        except MAError:
            good = False
        if good:
            self.state["provider_instance"] = st["instance_id"]
            self.state["provider_state"] = "ok"
            self.state["last_ok"] = iso_now()
            self.set_status("ok", self.t("ok_refreshed"))
        else:
            self._fail(self.t("push_verify_failed"))

    def _settled_by_ma(self, instance_id: str, reason: str) -> bool:
        """Let Music Assistant try its own session first; True if there is nothing to send.

        That session may be newer than ours: Music Assistant 2.11 stores rotated cookies
        itself, and the user may have signed in there. Loading the provider checks it.
        """
        log.info("Music Assistant checks its own session first: %s", reason)
        if self.state["status"] != "login_required":
            self.set_status("refreshing", self.t("refreshing", reason=reason))
        self.state["last_browser_ts"] = time.time()
        try:
            self.ma.reload(instance_id)
        except MAError as err:
            log.info("Reload: %s", err)  # the status below decides
        try:
            st = self.ma.ytmusic_status(instance_id)
        except MAError as err:
            self.state["provider_state"] = "unknown"
            self.state["last_browser_ts"] = 0
            self.set_status("ma_error", str(err))
            return True
        if self._healthy(st):
            # the copy we sent is no longer the one in use, so it says nothing any more
            self.state["pushed_cookie"] = ""
            self.state["provider_state"] = "ok"
            self.state["retries"] = 0
            self.state["next_attempt_ts"] = 0
            self.state["last_ok"] = iso_now()
            self.set_status("ok", self._ok_text())
            return True
        if st.get("setup_failed"):
            self._fail(self.t("ma_not_ready"))
            return True
        return False

    def _fail(self, msg: str) -> None:
        self.state["retries"] = (self.state["retries"] or 0) + 1
        n = self.state["retries"]
        self.state["last_refresh_result"] = msg
        if n >= self.max_retries:
            self.state["next_attempt_ts"] = time.time() + 6 * 3600
            self.set_status("error", self.t("fail_final", n=n, msg=msg), notify=self.t("fail_final_title"))
            self.state["retries"] = 0
        else:
            wait = BACKOFF[min(n - 1, len(BACKOFF) - 1)]
            self.state["next_attempt_ts"] = time.time() + wait
            self.state["last_browser_ts"] = 0
            self.set_status("error", self.t("fail_retry", n=n, max=self.max_retries, msg=msg, wait=wait // 60))

    # ---- commands
    def handle(self, cmd: str) -> str:
        """Run a command; returns the key of a panel text if it failed, otherwise an empty string."""
        cmd = cmd.strip().lower()
        failed = "internal"
        try:
            failed = self._command(cmd)
        finally:
            if failed and cmd == "login":
                self.wizard_pending = False
            self._op_end("finish" if cmd == "wizard_finish" else cmd, failed,
                         self.state["message"] if failed == "finish_failed" else "")
        return failed

    def _command(self, cmd: str) -> str:
        log.info("Command: %s", cmd)
        if cmd == "login":
            if self.browser.login_active():
                return ""
            try:
                previous_status = (self.state["status"], self.state["message"])
                relogin = self.state["status"] == "login_required" or self.state["browser_session"] == "signed out"
                url = YTM_URL
                user = (self.opt.get("yt_username") or "").strip()
                if relogin and "@" in user:
                    url = (f"https://accounts.google.com/ServiceLogin?service=youtube&hl={self.language}&passive=true"
                           "&continue=" + urllib.parse.quote(YTM_URL, safe="") + "&Email=" + urllib.parse.quote(user))
                # auto-finish only once the sign-in cookies CHANGED compared to now
                was_complete, self.login_baseline = Browser.peek_signin()
                self.auto_finish = relogin or not was_complete or self.wizard_pending
                self.login_ok_since = 0.0
                self.browser.start_login(url)
                self.login_previous_status = previous_status
                self.set_status("login_mode", self.t("login_mode"))
            except (BrowserError, OSError):
                self.wizard_pending = False
                self.set_status("error", self.t("login_failed_start", err="browser start failed"))
                return "login_failed"
        elif cmd == "login_done":
            self.auto_finish = False
            self.login_previous_status = None
            self.browser.stop_login()
            self.state["next_attempt_ts"] = 0
            self.state["last_browser_ts"] = 0
            # verify the browser first; new cookies (different fingerprint) are always sent if a
            # provider exists, otherwise the normal check runs
            exp = self._verify_browser_only()
            new_session = bool(exp and exp["logged_in"] and exp["complete"]
                               and fingerprint(exp["cookie"]) != self.state["pushed_fingerprint"])
            if self.wizard_pending:
                # A completed wizard sign-in validates the session, not a provider write.
                self.wizard_pending = False
            elif new_session and self.state["provider_instance"] and not self.dry_run:
                log.info("New sign-in detected – sending cookies to Music Assistant")
                self.check(force_refresh=True)
            else:
                self.check(force_refresh=False)
            return self._signin_problem(exp)
        elif cmd == "refresh":
            self.state["next_attempt_ts"] = 0
            self.check(force_refresh=True)
        elif cmd == "check":
            self.check()
        elif cmd == "wizard_finish":
            return self.wizard_finish()
        else:
            log.warning("Unknown command: %s (allowed: login, login_done, refresh, check)", cmd)
        return ""

    def _verify_browser_only(self) -> dict | None:
        try:
            exp = self.browser.export_cookies()
        except (BrowserError, OSError) as err:
            log.warning("Cookie check failed: %s", err)
            return None
        self.state["browser_checked"] = iso_now()
        self.state["browser_session"] = "signed in" if exp["logged_in"] and exp["complete"] else "signed out"
        self.state["last_browser_ts"] = time.time()
        if self.state["browser_session"] == "signed in":
            self.state["next_attempt_ts"] = 0
            self._settle_notice()
        else:
            hint = self.t("consent_hint") if exp["consent"] else ""
            self.announce("login_not_detected", self.t("login_not_detected_title"),
                          self.t("login_not_detected", hint=hint))
        self.state.save()
        self.ha.set_sensor(self.state)
        return exp

    def stdin_reader(self) -> None:
        for line in sys.stdin:
            line = line.strip().strip('"')
            if line:
                self.commands.put(line)

    def _tick(self, cmd: str | None, next_check: float) -> tuple[str | None, float]:
        """Background duties: MA restart detection and automatic sign-in completion."""
        if self.browser.cleanup_closed_login():
            # A closed window is not the user's explicit "Sign-in finished" action.
            # Restore the pre-login status; never trigger a forced cookie update here.
            self.auto_finish = False
            self.login_ok_since = 0.0
            if cmd != "login_done":
                self.wizard_pending = False
            previous_status, self.login_previous_status = self.login_previous_status, None
            if cmd != "login_done" and previous_status and self.state["status"] == "login_mode":
                self.set_status(*previous_status)
            log.info("Sign-in window closed; login resources released")
        if time.time() >= self.next_ma_poll:
            self.next_ma_poll = time.time() + MA_POLL
            up = self.ma.reachable()
            if up and self.ma_reachable is False:
                log.info("Music Assistant reachable again (restart detected) – checking in 60 s")
                next_check = time.time() + 60
                self.state["last_browser_ts"] = 0
            elif not up and self.ma_reachable:
                log.info("Music Assistant unreachable (restarting?)")
            self.ma_reachable = up
        if time.time() >= self.next_sensor_check:
            self.next_sensor_check = time.time() + 60
            if self.ha.sensor_missing():
                log.info("Sensor missing in Home Assistant (restart?) – publishing it again")
                self.ha.set_sensor(self.state)
                notice = self.state["notice"]
                if notice:  # Home Assistant does not keep its notifications over a restart
                    notice.update(open=["panel", *(t for t in notice["open"] if t != "panel")], tries=0, next_ts=0)
        if not cmd and self.auto_finish and self.browser.login_active():
            complete, fp = Browser.peek_signin()
            if complete and fp != self.login_baseline:
                if not self.login_ok_since:
                    self.login_ok_since = time.time()
                    log.info("New sign-in cookies detected – finishing in %d s", AUTO_FINISH_DELAY)
                elif time.time() - self.login_ok_since >= AUTO_FINISH_DELAY:
                    log.info("Sign-in finished automatically")
                    cmd = "login_done"
            else:
                self.login_ok_since = 0.0
        if self.browser.login_active() and time.time() - self.browser.login_started > LOGIN_TIMEOUT:
            log.info("Sign-in mode ended automatically after %d min", LOGIN_TIMEOUT // 60)
            cmd = "login_done"
        return cmd, next_check

    def run(self) -> None:
        self.browser.log_profile("at start")
        # Existing configured MA connection is used unchanged; wizard detection is read-only.
        log.info("Music Assistant access check: %s", self.validate_token())
        log.info("YTM Cookie Sync starting – check interval %d min, deep check %s h, dry_run=%s, language=%s",
                 self.interval // 60, self.deep_hours or "off", self.dry_run, self.language)
        Handler.service = self
        server = ThreadingServer(("0.0.0.0", HTTP_PORT), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        threading.Thread(target=self.stdin_reader, daemon=True).start()
        signal.signal(signal.SIGTERM, lambda *_: self.commands.put("__stop__"))
        next_check = time.time() + 20
        while True:
            try:
                cmd = self.commands.get(timeout=min(max(1, next_check - time.time()), MA_POLL))
            except queue.Empty:
                cmd = None
            if cmd == "__stop__":
                break
            asked, handled = cmd, False
            try:
                cmd, next_check = self._tick(cmd, next_check)
                if cmd and cmd != asked and not self._op_begin(cmd) and self.op["action"] == cmd:
                    cmd = None      # the user has just pressed the same button: that command comes next
                self._deliver_notice()
                if cmd:
                    handled = cmd == asked
                    self.handle(cmd)
                elif time.time() >= next_check and not self.browser.login_active():
                    self.check()
                    next_check = time.time() + self.interval
            except Exception as err:  # the service must never die from a single error
                log.error("Unexpected error (%s)", err.__class__.__name__)
                self.set_status("error", self.t("internal_error", err=err.__class__.__name__))
                next_check = time.time() + self.interval
            if asked and not handled:       # displaced by the sign-in time limit, or an error before it ran
                self._op_end("finish" if asked == "wizard_finish" else asked, "internal")
        log.info("Service stopping")
        self.browser.stop_login()
        server.shutdown()


if __name__ == "__main__":
    Service().run()
