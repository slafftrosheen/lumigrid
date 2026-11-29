"""LAN controls for the LumiGrid display."""

import argparse
import hmac
import ipaddress
import json
import os
import socket
from base64 import b64encode
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from time import monotonic

from common import CONTROL_DIR, RENDER_DIR, SETTINGS_DIR, Settings, load_settings, read_json, write_json


STATIC = Path(__file__).resolve().parent / "web_assets"
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}


class IPv6Server(ThreadingHTTPServer):
    address_family = socket.AF_INET6


class Handler(BaseHTTPRequestHandler):
    def log_request(self, code="-", size="-"):
        if self.path != "/api/status" or code != 200:
            super().log_request(code, size)

    def setup(self):
        self.request.settimeout(5)
        super().setup()

    def respond(self, status, data, content_type, headers=()):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        )
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def json(self, status, value):
        self.respond(status, json.dumps(value).encode(), "application/json")

    def authorized(self):
        expected = self.server.authorization
        actual = self.headers.get("Authorization", "").encode()
        if expected is None or hmac.compare_digest(actual, expected):
            return True
        self.respond(401, b"Authentication required.", "text/plain",
                     [("WWW-Authenticate", 'Basic realm="LumiGrid Display"')])
        return False

    def do_GET(self):
        if not self.authorized():
            return
        if self.path in ASSETS:
            name, content_type = ASSETS[self.path]
            self.respond(200, (STATIC / name).read_bytes(), content_type)
        elif self.path == "/api/settings":
            try:
                self.json(200, {"settings": asdict(load_settings()), "warning": None})
            except (OSError, ValueError) as error:
                self.json(200, {"settings": asdict(Settings()), "warning": str(error)})
        elif self.path == "/api/status":
            try:
                state = read_json(RENDER_DIR / "display.json", None)
                if state and 0 <= monotonic() - state["updated"] <= 3:
                    self.json(200, {"online": True, **state})
                    return
            except (OSError, ValueError, KeyError, TypeError):
                pass
            self.json(200, {"online": False})
        else:
            self.json(404, {"error": "Page not found."})

    def do_PUT(self):
        if not self.authorized():
            return
        if self.path not in ("/api/settings", "/api/test"):
            self.json(404, {"error": "Endpoint not found."})
            return
        # HTML forms cannot supply this header. Cross-origin fetch requires
        # a preflight, and this server never grants CORS permission.
        if self.headers.get("X-Lumigrid-Request") != "1" or self.headers.get_content_type() != "application/json":
            self.json(415, {"error": "Send JSON from the LumiGrid interface."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 4096:
                raise ValueError("Request must contain between 1 and 4096 bytes.")
            data = json.loads(self.rfile.read(length))
            if self.path == "/api/settings":
                settings = Settings.parse(data)
                write_json(SETTINGS_DIR / "settings.json", asdict(settings), durable=True)
                self.json(200, {"settings": asdict(settings)})
                return
            if not isinstance(data, dict) or data.keys() != {"active"} or type(data["active"]) is not bool:
                raise ValueError("Panel test requires an active boolean.")
            write_json(CONTROL_DIR / "test.json", monotonic() + 30 if data["active"] else 0)
            self.json(200, {"active": data["active"]})
        except ValueError as error:
            self.json(400, {"error": str(error)})
        except TimeoutError:
            self.close_connection = True
        except OSError as error:
            self.log_error("Write failed: %s", error)
            self.json(500, {"error": "Could not write display configuration."})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default=os.getenv("LUMIGRID_WEB_HOST", "127.0.0.1"),
                        type=ipaddress.ip_address)
    parser.add_argument("--port", default=os.getenv("LUMIGRID_WEB_PORT", "8080"), type=int)
    args = parser.parse_args()
    password = os.getenv("LUMIGRID_WEB_PASSWORD", "")
    if not args.host.is_loopback and len(password) < 12:
        parser.error("LAN access requires LUMIGRID_WEB_PASSWORD (at least 12 characters).")
    authorization = b"Basic " + b64encode(f"admin:{password}".encode()) if password else None
    server_class = IPv6Server if args.host.version == 6 else ThreadingHTTPServer
    with server_class((str(args.host), args.port), Handler) as server:
        server.authorization = authorization
        print(f"LumiGrid Display listening on {args.host} port {args.port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
