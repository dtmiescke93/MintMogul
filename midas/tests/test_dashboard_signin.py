"""Owner sign-in: a login page, a 30-day signed cookie, the dashboard and its API locked without it."""
import threading
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from midas import server as S

PW = "correct-horse-battery-staple"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _open(url, data=None, cookie=None):
    req = urllib.request.Request(url, data=data, headers={"Cookie": cookie} if cookie else {})
    try:
        r = urllib.request.build_opener(NoRedirect).open(req, timeout=10)
        return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


@pytest.fixture()
def srv(monkeypatch, tmp_path):
    monkeypatch.setenv("MIDAS_DATA", str(tmp_path))
    monkeypatch.setattr(S, "_dashboard_password", lambda: PW)
    S._FAILS.clear()
    h = ThreadingHTTPServer(("127.0.0.1", 0), S.Handler)
    threading.Thread(target=h.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{h.server_address[1]}"
    h.shutdown()


def test_sign_in_flow(srv):
    code, hd, _ = _open(srv + "/")
    assert code == 303 and hd["Location"] == "login"                       # dashboard needs sign-in
    code, _, body = _open(srv + "/login")
    assert code == 200 and b'type="password"' in body and b"noindex" in body
    assert _open(srv + "/api/overview")[0] == 401
    code, _, body = _open(srv + "/login", urllib.parse.urlencode({"password": "nope"}).encode())
    assert code == 401 and b"match. Try again" in body
    code, hd, _ = _open(srv + "/login", urllib.parse.urlencode({"password": PW}).encode())
    assert code == 303 and hd["Location"] == "./"
    sc = hd["Set-Cookie"]
    assert "HttpOnly" in sc and "SameSite=Strict" in sc and "Max-Age=2592000" in sc
    cookie = sc.split(";")[0]
    assert _open(srv + "/", cookie=cookie)[0] == 200                          # signed in: dashboard opens
    assert _open(srv + "/login", cookie=cookie)[1]["Location"] == "./"
    code, hd, _ = _open(srv + "/logout", cookie=cookie)
    assert code == 303 and "Max-Age=0" in hd["Set-Cookie"]
    assert _open(srv + "/", cookie="midas_session=123.forged")[0] == 303      # forged cookie refused


def test_old_key_link_becomes_a_cookie_and_lockout(srv):
    code, hd, _ = _open(srv + "/?key=" + PW)
    assert code == 303 and hd["Location"] == "./" and "midas_session=" in hd["Set-Cookie"]
    for _ in range(10):
        _open(srv + "/login", urllib.parse.urlencode({"password": "bad"}).encode())
    code, _, body = _open(srv + "/login", urllib.parse.urlencode({"password": PW}).encode())
    assert code == 429                                                       # 10 misses -> 15-minute lockout


def test_session_tokens_expire_and_follow_the_password():
    t = S._session_token(PW)
    assert S._session_ok(PW, t) and not S._session_ok("other-password!", t)
    assert not S._session_ok(PW, S._session_token(PW, exp=1))
