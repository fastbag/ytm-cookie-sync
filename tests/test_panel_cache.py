"""Offline tests: a new add-on version must reach browsers that cached the old panel.

Real add-on web server, synthetic files and status, directly and through a local copy of the
Home Assistant ingress hops. The browser cache is modelled here.
"""
from email.utils import parsedate_to_datetime
import http.client
import http.server
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import panel_lab

app = panel_lab.import_app(Path(__file__).resolve().parents[1] / "ytm_cookie_sync/rootfs/app")
TOKEN = "synthetic-ingress-token"
DAY = 24 * 3600


class BrowserCache:
    """The part of RFC 9111 that matters here, with the 10 % rule browsers use when a
    response carries Last-Modified but no lifetime (section 4.2.2)."""

    def __init__(self, port):
        self.port, self.store = port, {}

    def fetch(self, path, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request("GET", path, headers=headers or {})
        resp = conn.getresponse()
        body = resp.read()
        conn.close()
        return resp, body

    def get(self, path):
        cached = self.store.get(path)
        if cached and time.time() < cached["fresh_until"]:
            return cached["body"], None
        resp, body = self.fetch(path, {"If-Modified-Since": cached["modified"]} if cached else None)
        if resp.status == 304:
            body = cached["body"]
        control, modified = resp.getheader("Cache-Control") or "", resp.getheader("Last-Modified")
        lifetime = 0
        if "no-cache" not in control and modified:
            lifetime = (parsedate_to_datetime(resp.getheader("Date"))
                        - parsedate_to_datetime(modified)).total_seconds() / 10
        if "no-store" not in control:
            self.store[path] = {"body": body, "fresh_until": time.time() + lifetime,
                                "modified": modified or cached["modified"]}
        return body, resp.status


class PanelCacheTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for target, name, value in ((app, "NOVNC_DIR", tmp.name), (app.Handler, "service", SimpleNamespace(
                status_payload=lambda: {"status": "synthetic"}, setup_payload=lambda: {"complete": True}))):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.install("old panel", age=48 * DAY)
        (self.root / "vnc.html").write_text("synthetic noVNC", encoding="utf-8")
        self.port = self.listen(app.Handler)
        # Port of the Supervisor hop is only known once it listens.
        core, supervisor = panel_lab.handlers(TOKEN, self.port, 0)
        core.target_port = self.listen(supervisor)
        self.ingress_port = self.listen(core)
        self.ways = (("direct", self.port, "/"), ("ingress", self.ingress_port, f"/api/hassio_ingress/{TOKEN}/"))

    def listen(self, handler):
        server = panel_lab.Server(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server.server_address[1]

    def install(self, text, age=0):
        """run.sh copies index.html at every start: its mtime is the container start time."""
        page = self.root / "index.html"
        page.write_text(text, encoding="utf-8")
        start = time.time() - age
        os.utime(page, (start, start))

    @staticmethod
    def request(port, path, method="GET", headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request(method, path, headers=headers or {})
        resp = conn.getresponse()
        resp.body = resp.read()
        conn.close()
        return resp

    def test_static_files_must_be_revalidated(self):
        for way, port, base in self.ways:
            for name in ("", "index.html", "index.html?v=1", "vnc.html?autoconnect=1"):
                for method in ("GET", "HEAD"):
                    with self.subTest(way=way, name=name, method=method):
                        resp = self.request(port, base + name, method)
                        self.assertEqual(resp.status, 200)
                        self.assertEqual(resp.headers.get_all("Cache-Control"), ["no-cache"])
                        self.assertTrue(resp.getheader("Last-Modified"))
                        self.assertIsNone(resp.getheader("Clear-Site-Data"))

    def test_unchanged_file_costs_only_a_304(self):
        for way, port, base in self.ways:
            with self.subTest(way=way):
                modified = self.request(port, base + "index.html").getheader("Last-Modified")
                resp = self.request(port, base + "index.html", headers={"If-Modified-Since": modified})
                self.assertEqual((resp.status, resp.body), (304, b""))
                self.assertEqual(resp.headers.get_all("Cache-Control"), ["no-cache"])

    def test_api_stays_uncached_and_ingress_security_headers_stay(self):
        for way, port, base in self.ways:
            for name in ("api/status", "api/setup"):
                with self.subTest(way=way, name=name):
                    resp = self.request(port, base + name)
                    json.loads(resp.body)
                    self.assertEqual(resp.headers.get_all("Cache-Control"), ["no-store"])
        resp = self.request(self.ingress_port, self.ways[1][2] + "index.html")
        for name, value in panel_lab.CORE_ADDED.items():
            self.assertEqual(resp.headers.get_all(name), [value])

    def test_update_reaches_a_browser_with_a_cached_panel(self):
        for way, port, base in self.ways:
            with self.subTest(way=way):
                self.install("old panel", age=48 * DAY)
                browser = BrowserCache(port)
                self.assertEqual(browser.get(base + "index.html"), (b"old panel", 200))
                self.assertEqual(browser.get(base + "index.html"), (b"old panel", 304))
                self.install("new panel")
                self.assertEqual(browser.get(base + "index.html"), (b"new panel", 200))

    def test_panel_cached_by_an_older_release_needs_the_new_address(self):
        for way, port, base in self.ways:
            with self.subTest(way=way):
                self.install("old panel", age=48 * DAY)
                browser = BrowserCache(port)
                # Releases up to 0.4.2 used the unchanged standard library method.
                with patch.object(app.Handler, "end_headers", http.server.SimpleHTTPRequestHandler.end_headers):
                    self.assertEqual(browser.get(base + "index.html"), (b"old panel", 200))
                self.install("new panel")
                # Known limit: the old address is not even requested, so no header can help there.
                self.assertEqual(browser.get(base + "index.html"), (b"old panel", None))
                self.assertEqual(browser.get(base + "index.html?v=new"), (b"new panel", 200))


if __name__ == "__main__":
    unittest.main()
