"""Helpers for the panel cache tests: load the add-on web server, imitate Home Assistant ingress.

The ingress part is a local stand-in for the two hops Core -> Supervisor -> add-on.

Only what matters for browser caching is rebuilt, from the official sources:
  Core 2026.12.3        homeassistant/components/hassio/ingress.py, components/http/headers.py
  Supervisor 2026.12.4  supervisor/api/ingress.py
Both hops copy every header except the ones in the filters below, in both directions, and
pass status codes such as 304 through. Not rebuilt: login, ingress session, WebSocket,
streaming of large bodies.
"""
from datetime import timezone
import gzip
import http.client
import http.server
import importlib
import socketserver
import sys
import types
from unittest.mock import patch
import zoneinfo

CORE_REQUEST_FILTER = {
    "content-length", "content-encoding", "transfer-encoding", "accept-encoding",
    "sec-websocket-extensions", "sec-websocket-protocol", "sec-websocket-version", "sec-websocket-key"}
SUPERVISOR_REQUEST_FILTER = CORE_REQUEST_FILTER - {"accept-encoding"}
RESPONSE_FILTER = {"transfer-encoding", "content-length", "content-type", "content-encoding"}
CORE_ADDED = {"Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff",
              "Server": "", "X-Frame-Options": "SAMEORIGIN"}
MIN_COMPRESSED_SIZE = 128


def import_app(app_dir):
    """Import ytm_sync from app_dir.

    The web server needs neither cryptography nor a time zone database. Development PCs
    (Windows) may lack both, so only there they are replaced during the import.
    """
    sys.path.insert(0, str(app_dir))
    try:
        return importlib.import_module("ytm_sync")
    except (ModuleNotFoundError, zoneinfo.ZoneInfoNotFoundError) as err:
        if isinstance(err, ModuleNotFoundError) and err.name.partition(".")[0] != "cryptography":
            raise
    names = ["cryptography", "cryptography.hazmat", "cryptography.hazmat.primitives",
             "cryptography.hazmat.primitives.ciphers"]
    stubs = {name: types.ModuleType(name) for name in names}
    for attr in ("Cipher", "algorithms", "modes"):
        setattr(stubs[names[-1]], attr, None)
    with patch.dict(sys.modules, stubs), patch("zoneinfo.ZoneInfo", lambda key: timezone.utc):
        return importlib.import_module("ytm_sync")


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = sys.platform != "win32"   # there it would allow two servers on one port

    def handle_error(self, request, client_address):
        return      # browsers drop connections when a test ends


class _Hop(http.server.BaseHTTPRequestHandler):
    prefix = ""             # path prefix this hop accepts and removes
    target_prefix = "/"     # prefix used towards the next hop
    target_port = 0
    request_filter = frozenset()
    added = {}
    compress = False

    def log_message(self, fmt, *args):
        return

    def _proxy(self):
        if not self.path.startswith(self.prefix):
            return self.send_error(404)
        size = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(size) if size else None
        conn = http.client.HTTPConnection("127.0.0.1", self.target_port, timeout=10)
        try:
            conn.putrequest(self.command, self.target_prefix + self.path[len(self.prefix):],
                            skip_host=True, skip_accept_encoding=True)
            for name, value in self.headers.items():
                if name.lower() not in self.request_filter and name.lower() != "connection":
                    conn.putheader(name, value)
            if body is not None:
                conn.putheader("Content-Length", str(len(body)))
            conn.endheaders(body)
            upstream = conn.getresponse()
            data = upstream.read()
        except OSError:
            return self.send_error(502)
        finally:
            conn.close()

        headers = [(n, v) for n, v in upstream.getheaders()
                   if n.lower() not in RESPONSE_FILTER and n.lower() not in {a.lower() for a in self.added}]
        headers += list(self.added.items())
        content_type = upstream.getheader("Content-Type")
        empty = self.command == "HEAD" or upstream.status in (204, 304)
        if content_type or not empty:
            # Like both hops: only the bare type survives, a charset parameter is dropped.
            headers.append(("Content-Type", (content_type or "application/octet-stream").partition(";")[0].strip()))
        if not empty:
            if (self.compress and len(data) > MIN_COMPRESSED_SIZE and (content_type or "").startswith("text/")
                    and "gzip" in self.headers.get("Accept-Encoding", "")):
                data = gzip.compress(data)
                headers.append(("Content-Encoding", "gzip"))
            headers.append(("Content-Length", str(len(data))))
        self.send_response_only(upstream.status)
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        if not empty:
            self.wfile.write(data)

    do_GET = do_POST = do_HEAD = _proxy


def handlers(token: str, addon_port: int, supervisor_port: int):
    """Return the (Core, Supervisor) handler classes for one add-on."""
    supervisor = type("SupervisorHop", (_Hop,), {
        "prefix": f"/ingress/{token}/", "target_port": addon_port,
        "request_filter": SUPERVISOR_REQUEST_FILTER})
    core = type("CoreHop", (_Hop,), {
        "prefix": f"/api/hassio_ingress/{token}/", "target_prefix": f"/ingress/{token}/",
        "target_port": supervisor_port, "request_filter": CORE_REQUEST_FILTER,
        "added": CORE_ADDED, "compress": True})
    return core, supervisor
