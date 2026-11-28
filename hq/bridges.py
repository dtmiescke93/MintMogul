"""Bridges: let Goldloop's server use the app hubs connected to your Claude account.

  zapier    Zapier MCP (9,000+ apps) over Streamable HTTP: https://mcp.zapier.com/api/v1/connect, Bearer ZAPIER_MCP_TOKEN
  composio  Composio REST (500+ apps): POST https://backend.composio.dev/api/v3/tools/execute/{slug}, x-api-key COMPOSIO_API_KEY
  custom    any other remote MCP server: GOLDLOOP_MCP_SERVERS='{"name": {"url": "...", "token_env": "NAME_TOKEN"}}'

Safety rule (code, not prompt): read-only tools (get/list/search/find/fetch/read...) run straight away. Anything that
posts, sends, buys, deletes or changes something goes into a queue for the owner's yes (decide()), and runs
only after it. Passwords, cookies and card numbers are never accepted as arguments.
"""
import json
import os
import re
import time
import urllib.request
import uuid
from pathlib import Path

DATA = Path(os.environ.get("GOLDLOOP_DATA", Path(__file__).resolve().parents[1] / "data"))
QUEUE = DATA / "bridge_requests.json"
ZAPIER_URL = "https://mcp.zapier.com/api/v1/connect"
COMPOSIO_URL = "https://backend.composio.dev/api/v3/tools/execute/"
READ = re.compile(r"(^|_|\b)(get|list|search|find|fetch|read|lookup|retrieve|query|describe|count|check|status|inspect|discover)(_|\b|$)", re.I)
WRITE = re.compile(r"(send|post|create|publish|upload|delete|remove|update|write|buy|pay|charge|transfer|reply|comment|invite|share|schedule|cancel|refund)", re.I)
SECRETS = re.compile(r"(password|passwd|cookie|card_number|cvv|ssn|secret)", re.I)


def _env(k, d=None):
    return os.environ.get(k, d)


def servers():
    out = {}
    if _env("ZAPIER_MCP_TOKEN"):
        out["zapier"] = {"kind": "mcp", "url": ZAPIER_URL, "token": _env("ZAPIER_MCP_TOKEN")}
    if _env("COMPOSIO_API_KEY"):
        out["composio"] = {"kind": "composio", "token": _env("COMPOSIO_API_KEY")}
    try:
        for name, c in json.loads(_env("GOLDLOOP_MCP_SERVERS", "{}")).items():
            if c.get("url", "").startswith("https://"):
                out[name] = {"kind": "mcp", "url": c["url"], "token": _env(c.get("token_env", ""), "")}
    except Exception:
        pass
    return out


def is_read(tool):
    return bool(READ.search(tool)) and not WRITE.search(tool)


# ------------------------------------------------------------------------------------------------ MCP (Streamable HTTP)
class MCP:
    def __init__(self, url, token, timeout=90):
        self.url, self.token, self.timeout, self.sid, self.n = url, token, timeout, None, 0

    def _post(self, msg):
        h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
             "MCP-Protocol-Version": "2025-06-18"}
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        if self.sid:
            h["Mcp-Session-Id"] = self.sid
        req = urllib.request.Request(self.url, json.dumps(msg).encode(), h, method="POST")
        with urllib.request.urlopen(req, timeout=self.timeout) as r:  # noqa: S310 (https only, checked above)
            self.sid = r.headers.get("Mcp-Session-Id") or self.sid
            body = r.read().decode("utf-8", "replace")
            ct = r.headers.get("Content-Type", "")
        if not body.strip():
            return None
        if "event-stream" in ct:
            last = None
            for line in body.splitlines():
                if line.startswith("data:"):
                    try:
                        d = json.loads(line[5:].strip())
                        if d.get("id") == msg.get("id"):
                            last = d
                    except Exception:
                        continue
            return last
        return json.loads(body)

    def rpc(self, method, params=None):
        self.n += 1
        r = self._post({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params or {}})
        if r and r.get("error"):
            raise RuntimeError(f"{method}: {r['error'].get('message', r['error'])}")
        return (r or {}).get("result")

    def start(self):
        self.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                "clientInfo": {"name": "goldloop", "version": "1"}})
        try:
            self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})
        except Exception:
            pass
        return self

    def tools(self):
        return [{"name": t["name"], "description": (t.get("description") or "")[:200]}
                for t in (self.rpc("tools/list") or {}).get("tools", [])]

    def call(self, tool, args):
        r = self.rpc("tools/call", {"name": tool, "arguments": args}) or {}
        text = "\n".join(c.get("text", "") for c in r.get("content", []) if c.get("type") == "text")
        return {"ok": not r.get("isError"), "text": text[:6000]}


def _composio(token, slug, args):
    body = {"arguments": args, "user_id": _env("COMPOSIO_USER_ID", "default"), "version": _env("COMPOSIO_TOOL_VERSION", "latest")}
    req = urllib.request.Request(COMPOSIO_URL + slug, json.dumps(body).encode(),
                                 {"x-api-key": token, "Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=90) as r:  # noqa: S310
        d = json.loads(r.read())
    return {"ok": bool(d.get("successful", d.get("success", True))), "text": json.dumps(d.get("data", d))[:6000]}


# ------------------------------------------------------------------------------------------------ public
def list_tools(server):
    s = servers().get(server)
    if not s:
        return {"error": f"{server} is not set up (add its key)"}
    if s["kind"] == "composio":
        return {"note": "Composio tools are named like INSTAGRAM_GET_USER_INFO; search them in the Composio dashboard"}
    return MCP(s["url"], s["token"]).start().tools()


def _run(server, tool, args):
    s = servers()[server]
    if s["kind"] == "composio":
        return _composio(s["token"], tool, args)
    return MCP(s["url"], s["token"]).start().call(tool, args)


def call(server, tool, args=None, why=""):
    """Run a read-only tool now; queue anything else for the owner's yes."""
    args = args or {}
    if server not in servers():
        return {"error": f"{server} is not set up (add its key)"}
    if SECRETS.search(json.dumps(args)):
        return {"error": "refused: arguments look like passwords, cookies or card data"}
    if is_read(tool):
        try:
            return _run(server, tool, args)
        except Exception as e:
            return {"error": str(e)[:300]}
    q = _load()
    item = {"id": uuid.uuid4().hex[:8], "server": server, "tool": tool, "args": args, "why": why[:300],
            "status": "needs_yes", "ts": time.time()}
    q.append(item)
    _save(q)
    return {"queued": item["id"], "note": "waits for the owner's yes"}


def pending():
    return [i for i in _load() if i["status"] == "needs_yes"]


def decide(rid, yes, reason=""):
    q = _load()
    for i in q:
        if i["id"] == rid and i["status"] == "needs_yes":
            i["status"], i["reason"] = ("approved" if yes else "declined"), reason
            if yes:
                try:
                    i["result"] = _run(i["server"], i["tool"], i["args"])
                    i["status"] = "done" if i["result"].get("ok") else "failed"
                except Exception as e:
                    i["status"], i["result"] = "failed", {"error": str(e)[:300]}
            _save(q)
            return i
    return {"error": "no such pending request"}


def _load():
    try:
        return json.loads(QUEUE.read_text())
    except Exception:
        return []


def _save(q):
    QUEUE.parent.mkdir(parents=True, exist_ok=True)
    QUEUE.write_text(json.dumps(q[-300:], indent=1))


def status():
    return {"ready": sorted(servers()), "waiting_for_yes": len(pending()),
            "add_keys": [k for k in ("ZAPIER_MCP_TOKEN", "COMPOSIO_API_KEY") if not _env(k)]}
