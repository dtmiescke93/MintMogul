"""Send email through the owner's Gmail via Composio (OAuth "Allow" instead of an SMTP app password).

Used only when the SMTP_* keys aren't set. Two ways in:
  - COMPOSIO_CONNECT_KEY (ck_..., from dashboard.composio.dev -> Sessions & API Key): talks to Composio Connect
    (https://connect.composio.dev/mcp), the same connection the owner approved in chat. Preferred.
  - COMPOSIO_API_KEY (ak_ project key) + COMPOSIO_USER_ID or COMPOSIO_GMAIL_ACCOUNT_ID: the developer REST API. Plain text only; attachments
stay with SMTP, so callers get attached=False and can tell the owner.
"""
import json
import urllib.request

from . import config

URL = "https://backend.composio.dev/api/v3/tools/execute/GMAIL_SEND_EMAIL"
CONNECT_URL = "https://connect.composio.dev/mcp"


def ready():
    return bool(config.secret("COMPOSIO_CONNECT_KEY") or (config.secret("COMPOSIO_API_KEY") and
                (config.secret("COMPOSIO_USER_ID") or config.secret("COMPOSIO_GMAIL_ACCOUNT_ID"))))


def _mcp(key, opener):
    state = {"sid": None, "n": 0}

    def post(msg):
        h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
             "MCP-Protocol-Version": "2025-06-18", "x-consumer-api-key": key}
        if state["sid"]:
            h["Mcp-Session-Id"] = state["sid"]
        req = urllib.request.Request(CONNECT_URL, json.dumps(msg).encode(), h, method="POST")
        with (opener or urllib.request.urlopen)(req, timeout=90) as r:  # noqa: S310
            state["sid"] = r.headers.get("Mcp-Session-Id") or state["sid"]
            text = r.read().decode("utf-8", "replace")
            ct = r.headers.get("Content-Type", "")
        if not text.strip():
            return None
        if "event-stream" in ct:
            for line in text.splitlines():
                if line.startswith("data:"):
                    try:
                        d = json.loads(line[5:].strip())
                    except ValueError:
                        continue
                    if d.get("id") == msg.get("id"):
                        return d
            return None
        return json.loads(text)

    def rpc(method, params):
        state["n"] += 1
        r = post({"jsonrpc": "2.0", "id": state["n"], "method": method, "params": params}) or {}
        if r.get("error"):
            raise RuntimeError(str(r["error"].get("message", r["error"]))[:200])
        return r.get("result") or {}

    return post, rpc


def execute(slug, arguments, opener=None):
    """Run any Composio Connect tool (e.g. PINTEREST_CREATE_PIN) with the owner's approved connections.
    Returns (ok, data_or_error)."""
    key = config.secret("COMPOSIO_CONNECT_KEY")
    if not key:
        return False, "COMPOSIO_CONNECT_KEY not set"
    try:
        post, rpc = _mcp(key, opener)
        rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "midas", "version": "1"}})
        try:
            post({"jsonrpc": "2.0", "method": "notifications/initialized"})
        except Exception:  # noqa: BLE001
            pass
        res = rpc("tools/call", {"name": "COMPOSIO_MULTI_EXECUTE_TOOL", "arguments": {
            "tools": [{"tool_slug": slug, "arguments": arguments}], "sync_response_to_workbench": False,
            "thought": f"MIDAS {slug}", "current_step": slug}})
        text = " ".join(c.get("text", "") for c in res.get("content", []) if c.get("type") == "text")
        d = json.loads(text)
        r = ((d.get("data") or {}).get("results") or [{}])[0]
        resp = r.get("response") or {}
        ok = bool(d.get("successful")) and resp.get("successful", True) and not r.get("error")
        return ok, (resp.get("data") if ok else (r.get("error") or resp.get("error") or text[:300]))
    except Exception as e:  # noqa: BLE001
        return False, str(e)[:300]


def _send_connect(key, to, subject, body, opener):
    post, rpc = _mcp(key, opener)
    rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "midas", "version": "1"}})
    try:
        post({"jsonrpc": "2.0", "method": "notifications/initialized"})
    except Exception:  # noqa: BLE001
        pass
    res = rpc("tools/call", {"name": "COMPOSIO_MULTI_EXECUTE_TOOL", "arguments": {
        "tools": [{"tool_slug": "GMAIL_SEND_EMAIL", "arguments": {
            "recipient_email": to, "subject": subject[:150], "body": body, "include_signature": True}}],
        "sync_response_to_workbench": False, "thought": "MIDAS outbox send", "current_step": "SENDING_EMAIL"}})
    text = " ".join(c.get("text", "") for c in res.get("content", []) if c.get("type") == "text")
    try:
        d = json.loads(text)
        ok = bool(d.get("successful")) and not any(
            r.get("error") or r.get("successful") is False
            for r in ((d.get("data") or {}).get("results") or []) if isinstance(r, dict))
    except ValueError:
        ok = not res.get("isError") and "error" not in text.lower()
    return ok, "sent via Gmail (Composio)" if ok else (text or "Composio Gmail send failed")[:200]


def send(to, subject, body, opener=None, verbatim=False):
    """Returns (ok, detail). opener is for tests. verbatim: sent exactly as written (purchase orders, cancellations,
    tracking requests: an address, UPC or quantity must never be reworded)."""
    if not ready():
        return False, "Gmail via Composio not set up (COMPOSIO_CONNECT_KEY)"
    if opener is None and not verbatim:    # humanizer gate on marketing email only (tests pass an opener and skip it)
        try:
            from . import voice
            body = voice.public(body, "email", keep="Keep the address, STOP and unsubscribe lines exactly.")
        except Exception:
            pass
    if config.secret("COMPOSIO_CONNECT_KEY"):
        try:
            return _send_connect(config.secret("COMPOSIO_CONNECT_KEY"), to, subject, body, opener)
        except Exception as e:  # noqa: BLE001
            return False, f"Composio Gmail error: {str(e)[:200]}"
    if not ready():
        return False, "Gmail via Composio not set up (COMPOSIO_API_KEY + COMPOSIO_USER_ID)"
    req_body = {"arguments": {"recipient_email": to, "subject": subject[:150], "body": body, "include_signature": True},
                "version": config.secret("COMPOSIO_TOOL_VERSION") or "latest"}
    if config.secret("COMPOSIO_GMAIL_ACCOUNT_ID"):
        req_body["connected_account_id"] = config.secret("COMPOSIO_GMAIL_ACCOUNT_ID")
    if config.secret("COMPOSIO_USER_ID"):
        req_body["user_id"] = config.secret("COMPOSIO_USER_ID")
    req = urllib.request.Request(URL, json.dumps(req_body).encode(),
                                 {"x-api-key": config.secret("COMPOSIO_API_KEY"), "Content-Type": "application/json"},
                                 method="POST")
    try:
        with (opener or urllib.request.urlopen)(req, timeout=60) as r:  # noqa: S310
            d = json.loads(r.read())
    except Exception as e:  # noqa: BLE001
        return False, f"Composio Gmail error: {str(e)[:200]}"
    ok = bool(d.get("successful", d.get("success", False)))
    return ok, "sent via Gmail (Composio)" if ok else str(d.get("error") or d)[:200]


def find_tools(use_case, opener=None):
    """Which Composio actions can do this (e.g. "reply to a Facebook comment"). Returns (ok, list of slugs + what they need)."""
    key = config.secret("COMPOSIO_CONNECT_KEY")
    if not key:
        return False, "COMPOSIO_CONNECT_KEY not set"
    try:
        post, rpc = _mcp(key, opener)
        rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "midas", "version": "1"}})
        try:
            post({"jsonrpc": "2.0", "method": "notifications/initialized"})
        except Exception:  # noqa: BLE001
            pass
        res = rpc("tools/call", {"name": "COMPOSIO_SEARCH_TOOLS", "arguments": {"queries": [{"use_case": use_case[:300]}]}})
        text = " ".join(c.get("text", "") for c in res.get("content", []) if c.get("type") == "text")
        try:
            return True, json.loads(text)
        except ValueError:
            return True, text[:6000]
    except Exception as e:  # noqa: BLE001
        return False, str(e)[:300]
