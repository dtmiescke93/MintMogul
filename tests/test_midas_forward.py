"""The public port forwards only MIDAS's public pages to MIDAS (127.0.0.1:MIDAS_PORT)."""
import io
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from mintmogul import server as S


class _Midas(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/free"):
            self.send_response(301)
            self.send_header("Location", "/books/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        body = f"midas {self.path} {self.headers.get('Cookie', '')}".strip().encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = b"got " + self.rfile.read(n)
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def test_forwards_store_paths_only(monkeypatch):
    srv = HTTPServer(("127.0.0.1", 0), _Midas)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("MIDAS_PORT", str(srv.server_address[1]))
    seen = {}

    def start(status, headers):
        seen["status"], seen["headers"] = status, dict(headers)

    out = S._to_midas({"QUERY_STRING": "a=1", "wsgi.input": io.BytesIO()}, start, "GET", "/books/x")
    assert seen["status"].startswith("200") and out == [b"midas /books/x?a=1"]
    out = S._to_midas({"HTTP_COOKIE": "midas_session=abc", "wsgi.input": io.BytesIO()}, start, "GET", "/midas/api/overview")
    assert out == [b"midas /api/overview midas_session=abc"]                          # prefix stripped, cookie passed
    S._to_midas({"wsgi.input": io.BytesIO()}, start, "GET", "/midas")
    assert seen["status"].startswith("308") and seen["headers"]["Location"] == "/midas/"
    S._to_midas({"wsgi.input": io.BytesIO()}, start, "GET", "/free/old")
    assert seen["status"].startswith("301") and seen["headers"]["Location"] == "/books/"     # redirects pass through
    out = S._to_midas({"CONTENT_LENGTH": "7", "CONTENT_TYPE": "x", "wsgi.input": io.BytesIO(b"email=a")}, start,
                      "POST", "/books/join")
    assert out == [b"got email=a"]
    srv.shutdown()
    assert S._midas_path("GET", "/books/") and S._midas_path("POST", "/api/subscribe")
    assert S._midas_path("GET", "/midas/") and S._midas_path("POST", "/midas/api/engine")
    assert not S._midas_path("GET", "/midasx") and not S._midas_path("GET", "/dashboard")   # storefront's own page stays
    assert not S._midas_path("POST", "/api/orders") and not S._midas_path("GET", "/") and not S._midas_path("GET", "/health")
    monkeypatch.setenv("MIDAS_PORT", "1")                                             # MIDAS down -> 503, never a crash
    S._to_midas({"wsgi.input": io.BytesIO()}, start, "GET", "/books/")
    assert seen["status"].startswith("503")
    S._MIDAS_DOWN["until"] = 0                                                        # don't leak into other tests


def test_stuck_midas_never_ties_up_the_store(monkeypatch):
    """After MIDAS fails, the store answers 'busy' at once (no waiting) until the cooldown passes."""
    import time
    S._MIDAS_DOWN["until"] = 0
    monkeypatch.setenv("MIDAS_PORT", "1")
    seen = {}

    def start(status, headers):
        seen["status"] = status
    S._to_midas({"wsgi.input": io.BytesIO()}, start, "GET", "/books/")
    assert seen["status"].startswith("503") and S._MIDAS_DOWN["until"] > time.time()
    calls = []
    monkeypatch.setattr("urllib.request.OpenerDirector.open", lambda *a, **k: calls.append(1))
    t = time.time()
    S._to_midas({"wsgi.input": io.BytesIO()}, start, "GET", "/midas/api/overview")
    assert seen["status"].startswith("503") and not calls and time.time() - t < 1
    assert S._forward_timeout(True, "POST", 5_000_000) == 300 and S._forward_timeout(False, "GET", 0) == 20
    S._MIDAS_DOWN["until"] = 0


def test_live_server_never_takes_test_coins(monkeypatch, tmp_path):
    """On the live server a storefront still pointed at a test network refuses payment instead of taking fake money."""
    from types import SimpleNamespace
    app = S.App.__new__(S.App)
    pol = SimpleNamespace(allows=lambda k: True)
    app.co = SimpleNamespace(policy=pol, settings=SimpleNamespace(pay_to_evm="0x" + "ab" * 20, x402_network="eip155:84532"),
                             db=SimpleNamespace(one=lambda *a: {"status": "published"}))
    monkeypatch.setenv("FLY_APP_NAME", "mintmogul")
    ok, why = app._live_ready({"id": 1})
    assert not ok and "test network" in why
    app.co.settings.x402_network = "eip155:8453"
    assert app._live_ready({"id": 1}) == (True, "ok")
