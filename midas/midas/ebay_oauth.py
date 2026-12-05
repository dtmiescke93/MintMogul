"""Connect eBay from a phone: the owner taps one link, signs in on eBay's own page, and MIDAS keeps the long-lived
refresh token itself (no copying tokens around; eBay's "Get a User Token" button only gives 2-hour tokens).

  GET /ebay/connect?key=<dashboard password>   -> eBay's consent page (state tied to this request, 15 min)
  GET /ebay/callback?code=...&state=...         -> code swapped for a refresh token, saved to the volume's secrets,
                                                    then the one-time eBay setup (policies, ship-from) runs

Owner setup: EBAY_CLIENT_ID, EBAY_CLIENT_SECRET, EBAY_RUNAME as GitHub secrets, and in eBay's developer portal the
RuName's "auth accepted URL" set to https://<your app>.fly.dev:8787/ebay/callback . Nothing else.
"""
import base64
import json
import secrets
import time
import urllib.parse
import urllib.request

from . import config

AUTH = "https://auth.ebay.com/oauth2/authorize"
TOKEN = "https://api.ebay.com/identity/v1/oauth2/token"
SCOPES = " ".join("https://api.ebay.com/oauth/api_scope/" + s for s in ("sell.inventory", "sell.fulfillment",
                                                                         "sell.account", "sell.finances"))
_STATES = {}


def ready():
    return all(config.secret(k) for k in ("EBAY_CLIENT_ID", "EBAY_CLIENT_SECRET", "EBAY_RUNAME"))


def consent_url():
    if not ready():
        return None
    st = secrets.token_urlsafe(24)
    now = time.time()
    for k in [k for k, t in _STATES.items() if now - t > 900]:
        _STATES.pop(k, None)
    _STATES[st] = now
    return AUTH + "?" + urllib.parse.urlencode({"client_id": config.secret("EBAY_CLIENT_ID"), "response_type": "code",
                                                "redirect_uri": config.secret("EBAY_RUNAME"), "scope": SCOPES,
                                                "state": st})


def callback(code, state, post=None):
    """Swap the code for tokens. Returns (ok, message)."""
    t = _STATES.pop(state or "", None)
    if not t or time.time() - t > 900:
        return False, "This sign-in link expired or was not started from MIDAS. Open /ebay/connect again."
    if not code:
        return False, "eBay did not send a code (sign-in cancelled?)."
    basic = base64.b64encode(f"{config.secret('EBAY_CLIENT_ID')}:{config.secret('EBAY_CLIENT_SECRET')}".encode()).decode()
    body = urllib.parse.urlencode({"grant_type": "authorization_code", "code": code,
                                   "redirect_uri": config.secret("EBAY_RUNAME")}).encode()
    try:
        if post:
            j = post(TOKEN, body, basic)
        else:
            req = urllib.request.Request(TOKEN, data=body, method="POST", headers={
                "Authorization": f"Basic {basic}", "Content-Type": "application/x-www-form-urlencoded"})
            with urllib.request.urlopen(req, timeout=30) as r:
                j = json.loads(r.read().decode())
    except Exception as e:  # noqa: BLE001
        return False, f"eBay refused the sign-in: {str(e)[:120]}"
    rt = j.get("refresh_token")
    if not rt:
        return False, "eBay answered without a refresh token."
    config.save_secrets({"EBAY_REFRESH_TOKEN": rt})
    try:
        from . import connectors
        eb = connectors.get("ebay")
        eb.__class__._tok = (None, 0)
        s = eb.setup()
        extra = ("Set up: " + "; ".join(s.get("done", []))) if s.get("done") else ""
        todo = (" Still to do: " + "; ".join(s.get("todo", []))) if s.get("todo") else ""
    except Exception as e:  # noqa: BLE001
        extra, todo = "", f" Setup will retry later ({str(e)[:80]})."
    return True, ("eBay is connected. " + extra + todo).strip()
