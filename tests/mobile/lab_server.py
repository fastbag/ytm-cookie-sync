"""Runs inside the add-on image: the real add-on, a made-up sign-in page and a small Home Assistant stand-in.

  :8099  the add-on itself, unchanged
  :8123  /                               a page with a header and the panel in an iframe, like Home Assistant
         /api/hassio_ingress/TOKEN/...   handed on to the add-on, WebSocket included
         /lab/...                        what the sign-in page has seen
  :9000  the sign-in page, opened by the app browser instead of Google
"""
import http.server
import json
import os
from pathlib import Path
import shutil
import socket
import socketserver
import sys
import threading
import time

sys.path.insert(0, "/app")
PREFIX = "/api/hassio_ingress/synthetic-ingress-token"
events: list = []
slow = [0]      # seconds the sign-in page takes to answer
SIGNIN = (Path(__file__).parent / "signin.html").read_bytes()
SHELL = b"""<!DOCTYPE html><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover, user-scalable=no">
<style>html,body{margin:0;height:100%;overflow:hidden}header{height:56px;box-sizing:border-box;padding:16px;font:20px sans-serif;background:#03a9f4;color:#fff}
iframe{display:block;border:0;width:100%;height:calc(100% - 56px)}</style>
<header>YTM Login</header><iframe id="panel" title="YTM Login" src="PREFIX/index.html"></iframe>""".replace(b"PREFIX", PREFIX.encode())


class Site(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        return

    def reply(self, body, kind="text/html; charset=utf-8"):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        time.sleep(slow[0])
        self.reply(SIGNIN)

    def do_POST(self):
        events.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.reply(b"{}", "application/json")


class Front(socketserver.BaseRequestHandler):
    def handle(self):
        head = b""
        while b"\r\n\r\n" not in head:
            data = self.request.recv(65536)
            if not data:
                return
            head += data
        first, rest = head.split(b"\r\n", 1)
        method, path, version = first.split(b" ")
        if not path.startswith(PREFIX.encode() + b"/"):
            if path == b"/lab/events":
                body = json.dumps(events).encode()
            elif path.startswith(b"/lab/slow/"):
                slow[0] = int(path.rsplit(b"/", 1)[1])
                body = b"[]"
            elif path == b"/lab/clear":
                events.clear()
                body = b"[]"
            else:
                body = SHELL
            return self.request.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nConnection: close\r\nContent-Length: %d\r\n\r\n" % len(body) + body)
        lines = rest.split(b"\r\n")
        if not any(line.lower().startswith(b"upgrade:") for line in lines):
            lines = [b"Connection: close"] + [x for x in lines if not x.lower().startswith(b"connection:")]
        addon = socket.create_connection(("127.0.0.1", 8099))
        addon.sendall(b" ".join((method, path[len(PREFIX):], version)) + b"\r\n" + b"\r\n".join(lines))

        if any(line.lower().startswith(b"upgrade:") for line in lines):
            # Home Assistant answers the browser's handshake itself, always as HTTP/1.1.
            answer = addon.recv(65536)
            self.request.sendall(answer.replace(b"HTTP/1.0 101", b"HTTP/1.1 101", 1))

        def pipe(a, b):
            try:
                while data := a.recv(65536):
                    b.sendall(data)
            except OSError:
                pass
            for s in (a, b):
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
        back = threading.Thread(target=pipe, args=(addon, self.request), daemon=True)
        back.start()
        pipe(self.request, addon)
        back.join(5)


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = daemon_threads = True


# What run.sh does before it starts the add-on
os.makedirs("/data/chromium", exist_ok=True)
shutil.chown("/data/chromium", "chrome", "chrome")
os.chmod("/data", 0o711)
shutil.copy("/app/index.html", "/usr/share/novnc/index.html")
if not os.path.exists("/data/options.json"):
    Path("/data/options.json").write_text(json.dumps({
        "ma_url": "http://127.0.0.1:9", "ma_token": "synthetic-token", "yt_username": "test@example.invalid",
        "language": os.environ.get("LAB_LANG", "de"), "dry_run": True, "log_level": "info"}))
import ytm_sync as app  # noqa: E402

start = app.Browser.start_login
app.Browser.start_login = lambda self, url="": start(self, "http://127.0.0.1:9000/ServiceLogin")
for port, handler in ((8123, Front), (9000, Site)):
    threading.Thread(target=Server(("0.0.0.0", port), handler).serve_forever, daemon=True).start()
app.Service().run()
