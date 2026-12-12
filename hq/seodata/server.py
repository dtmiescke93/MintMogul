"""SEOData HTTP server: speaks DataForSEO's v3 API so OpenSEO can use it in place of api.dataforseo.com.

    SEODATA_LOGIN / SEODATA_PASSWORD   required: OpenSEO sends them as Basic auth (set OpenSEO's DATAFORSEO_API_KEY to
                                       base64("login:password"), and DATAFORSEO_BASE_URL to this server's address)
    python -m hq.seodata.server --host 127.0.0.1 --port 8790
Only you use it: without a login and password it refuses to listen on anything but this machine.
"""
import argparse
import base64
import hmac
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from hq.seodata import core, endpoints  # noqa: E402

MAX_BODY = 2 * 1024 * 1024


def expected_auth():
    login, pw = os.environ.get("SEODATA_LOGIN", ""), os.environ.get("SEODATA_PASSWORD", "")
    return "Basic " + base64.b64encode(f"{login}:{pw}".encode()).decode() if login and pw else None


class Handler(BaseHTTPRequestHandler):
    store = None
    server_version = "SEOData/0.1"

    def log_message(self, fmt, *args):
        return

    def _send(self, code, payload):
        raw = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _authed(self):
        want = expected_auth()
        got = self.headers.get("Authorization", "")
        return want is None or hmac.compare_digest(got.encode(), want.encode())

    def _serve(self, method):
        if self.path in ("/", "/health"):
            return self._send(200, {"ok": True, "service": "seodata", "version": core.VERSION})
        if not self._authed():
            return self._send(401, {"status_code": 40100, "status_message": "You are not authorized."})
        body = None
        if method == "POST":
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                return self._send(413, {"status_code": 40000, "status_message": "Request too large."})
            try:
                body = json.loads(self.rfile.read(n) or b"[]")
            except ValueError:
                return self._send(400, {"status_code": 40000, "status_message": "Invalid JSON."})
        self._send(200, endpoints.handle(method, self.path.split("?")[0], body, self.store))

    def do_GET(self):
        self._serve("GET")

    def do_POST(self):
        self._serve("POST")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=int(os.environ.get("SEODATA_PORT", "8790")))
    a = ap.parse_args(argv)
    if expected_auth() is None and a.host not in ("127.0.0.1", "localhost", "::1"):
        sys.exit("Set SEODATA_LOGIN and SEODATA_PASSWORD before listening beyond this machine.")
    Handler.store = core.Store()
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    print(f"SEOData listening on http://{a.host}:{a.port}")
    srv.serve_forever()


if __name__ == "__main__":
    main()
