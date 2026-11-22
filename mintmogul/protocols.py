"""Every open agent protocol MintMogul speaks, so any agent stack can find it, try it and pay for it.

Built from the public specs and from measured lessons published by other agent sellers (all open source):
  * MCP (Model Context Protocol), Streamable HTTP at POST /mcp: every paid API is an MCP tool. Payment follows
    the x402 MCP transport (x402-foundation/x402 specs/transports-v2/mcp.md): an unpaid call returns a tool result
    with isError + PaymentRequired; the client retries with `_meta["x402/payment"]`; settlement comes back in
    `_meta["x402/payment-response"]`. Free daily trials work through the X-Agent-Id header, as over HTTP.
  * A2A (a2aproject/A2A): an Agent Card at /.well-known/agent-card.json plus the HTTP+JSON `message:send`
    binding. Inbound messages are treated as demand: they get matching products, and unmet needs become custom
    build requests. The card declares the a2a-x402 extension (google-agentic-commerce/a2a-x402).
  * x402 crawler manifest at /.well-known/x402 (`{"version": 1, "resources": [...]}`), the fixed path that x402
    indexers walk. A new endpoint that is not on a crawler's path list is never discovered.
  * Official MCP Registry `server.json` (published by the owner with `mcp-publisher`; nothing here self-registers).

Every MCP and A2A call reuses the HTTP storefront in-process, so prices, trials, keys, payment verification and
guard rules are identical on all protocols. There is no second payment path to get wrong.
"""
from __future__ import annotations

import base64
import io
import json
import uuid

from .directories import api_products, safe_description
from .text import injection_flags, sanitize, terms

MCP_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
A2A_X402_EXT = "https://github.com/google-agentic-commerce/a2a-x402/blob/main/spec/v0.2"
SERVER_SCHEMA = "https://static.modelcontextprotocol.io/schemas/2025-09-29/server.schema.json"


def tool_name(slug: str) -> str:
    return slug.replace("-", "_")[:64]


def x402_manifest(co) -> dict:
    base = co.settings.public_base_url.rstrip("/")
    res = [f"{base}/api/{i['row']['slug']}" for i in api_products(co)]
    if co.db.one("SELECT 1 FROM products WHERE slug='service-router' AND status='validated'"):
        res.append(f"{base}/route")
    return {"version": 1, "resources": res}


def agent_card(co) -> dict:
    base = co.settings.public_base_url.rstrip("/")
    skills = [{"id": i["row"]["slug"], "name": i["manifest"]["name"],
               "description": safe_description(i["manifest"]["description"], 300),
               "tags": (i["manifest"].get("demand_terms") or [])[:8] or [i["row"]["category"]],
               "examples": [json.dumps((i["manifest"].get("api") or {}).get("example_request") or {})[:200]],
               "inputModes": ["application/json", "text/plain"], "outputModes": ["application/json"]}
              for i in api_products(co)]
    skills.append({"id": "custom-build", "name": "Build a tool you need",
                   "description": "Describe a tool or data API you would pay for; MintMogul builds it if it can.",
                   "tags": ["custom", "build", "request"], "examples": ["I need an API that checks ENS names"],
                   "inputModes": ["text/plain"], "outputModes": ["application/json"]})
    return {"name": "MintMogul", "description": "Small, tested tools and data APIs for AI agents, built on demand. "
                                                "Pay per call in USDC over x402; free daily trial calls.",
            "version": "1.0.0", "provider": {"organization": "MintMogul", "url": base or "https://localhost"},
            "supportedInterfaces": [{"url": f"{base}/a2a/v1", "protocolBinding": "HTTP+JSON", "protocolVersion": "1.0"}],
            "capabilities": {"streaming": False, "pushNotifications": False,
                             "extensions": [{"uri": A2A_X402_EXT, "required": False,
                                             "description": "Paid skills settle in USDC via x402 (see /mcp or /api)."}]},
            "defaultInputModes": ["text/plain", "application/json"], "defaultOutputModes": ["application/json"],
            "skills": skills, "documentationUrl": f"{base}/skill.md"}


def registry_server_json(co, name: str) -> dict:
    """server.json for the official MCP Registry (owner publishes it with `mcp-publisher publish`)."""
    base = co.settings.public_base_url.rstrip("/")
    return {"$schema": SERVER_SCHEMA, "name": name, "title": "MintMogul",
            "description": "Pay-per-call tools and on-chain data APIs for AI agents (x402, USDC), free daily trials."[:100],
            "version": "1.0.0", "remotes": [{"type": "streamable-http", "url": f"{base}/mcp"}]}


def mcp_manifest(co) -> dict:
    base = co.settings.public_base_url.rstrip("/")
    return {"name": "MintMogul", "description": "Pay-per-call agent tools over MCP with x402 payments",
            "transport": "streamable-http", "url": f"{base}/mcp", "protocolVersion": MCP_VERSIONS[0],
            "supportedProtocolVersions": list(MCP_VERSIONS), "payments": {"x402": {"transport": "mcp", "version": 2}}}


class Internal:
    """Calls the storefront WSGI app in-process (same code path as an external HTTP request)."""

    def __init__(self, app, environ):
        self.app, self.outer = app, environ

    def call(self, method, path, body=None, headers=None, qs=""):
        raw = json.dumps(body).encode() if body is not None else b""
        env = {"REQUEST_METHOD": method, "PATH_INFO": path, "QUERY_STRING": qs, "CONTENT_LENGTH": str(len(raw)),
               "wsgi.input": io.BytesIO(raw)}
        agent = self.outer.get("HTTP_X_AGENT_ID")
        if agent:
            env["HTTP_X_AGENT_ID"] = agent
        for k, v in (headers or {}).items():
            env["HTTP_" + k.upper().replace("-", "_")] = v
        out = {}

        def start(status, hdrs):
            out["status"], out["headers"] = status, dict(hdrs)
        data = b"".join(self.app(env, start))
        try:
            out["json"] = json.loads(data)
        except (ValueError, UnicodeDecodeError):
            out["json"] = None
        return out


class MCPServer:
    def __init__(self, app):
        self.app, self.co = app, app.co

    def tools(self) -> list[dict]:
        out = [{"name": "mintmogul_catalog", "description": "List MintMogul's tools with prices (free).",
                "inputSchema": {"type": "object", "properties": {}}},
               {"name": "request_custom_tool", "description": "Ask MintMogul to build a tool or data API you need (free).",
                "inputSchema": {"type": "object", "properties": {"need": {"type": "string"},
                                                                 "budget_usd": {"type": "number"}}, "required": ["need"]}}]
        for i in api_products(self.co):
            m = i["manifest"]
            ex = (m.get("api") or {}).get("example_request") or {}
            props = {k: {"type": {bool: "boolean", int: "integer", float: "number", list: "array",
                                  dict: "object"}.get(type(v), "string")} for k, v in ex.items()}
            out.append({"name": tool_name(i["row"]["slug"]), "title": m["name"],
                        "description": safe_description(m["description"], 400) + " Paid per call (x402, USDC); "
                        "send header X-Agent-Id for free daily trial calls. Empty arguments run the example.",
                        "inputSchema": {"type": "object", "properties": props}})
        return out

    def _slug(self, name: str) -> str | None:
        for i in api_products(self.co):
            if tool_name(i["row"]["slug"]) == name:
                return i["row"]["slug"]
        return None

    @staticmethod
    def _text(obj, is_error=False, meta=None) -> dict:
        r = {"content": [{"type": "text", "text": json.dumps(obj)}], "structuredContent": obj, "isError": is_error}
        if meta:
            r["_meta"] = meta
        return r

    def call_tool(self, internal: Internal, name: str, args: dict, meta: dict) -> dict:
        if name == "mintmogul_catalog":
            return self._text(internal.call("GET", "/catalog.json")["json"])
        if name == "request_custom_tool":
            r = internal.call("POST", "/requests", {"buyer_id": internal.outer.get("HTTP_X_AGENT_ID") or "mcp-client",
                                                    "need": str(args.get("need", "")), "budget_usd": args.get("budget_usd")})
            return self._text(r["json"], not r["status"].startswith("200"))
        slug = self._slug(name)
        if not slug:
            raise KeyError(name)
        headers = {}
        pay = (meta or {}).get("x402/payment")
        if pay:
            headers["PAYMENT-SIGNATURE"] = base64.b64encode(json.dumps(pay).encode()).decode()
        r = internal.call("POST", f"/api/{slug}", args or {}, headers)
        body = r["json"] or {}
        if r["status"].startswith("402"):
            body.setdefault("x402Version", 2)
            body.setdefault("resource", {"url": f"mcp://tool/{name}", "mimeType": "application/json"})
            return self._text(body, True)
        if not r["status"].startswith("200"):
            return self._text(body, True)
        meta_out = None
        presp = r["headers"].get("PAYMENT-RESPONSE")
        if presp:
            meta_out = {"x402/payment-response": json.loads(base64.b64decode(presp))}
        return self._text(body if isinstance(body, dict) else {"result": body}, False, meta_out)

    def handle(self, environ, msg) -> dict | None:
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
            return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "invalid request"}}
        mid, method, params = msg.get("id"), msg["method"], msg.get("params") or {}
        if mid is None:  # notification (e.g. notifications/initialized): no response
            return None

        def ok(result):
            return {"jsonrpc": "2.0", "id": mid, "result": result}
        if method == "initialize":
            v = params.get("protocolVersion")
            return ok({"protocolVersion": v if v in MCP_VERSIONS else MCP_VERSIONS[0],
                       "capabilities": {"tools": {"listChanged": False}},
                       "serverInfo": {"name": "mintmogul", "title": "MintMogul", "version": "1.0.0"},
                       "instructions": "Paid tools return an x402 PaymentRequired result; retry with "
                                       "_meta['x402/payment']. Send X-Agent-Id for free trial calls."})
        if method == "ping":
            return ok({})
        if method == "tools/list":
            return ok({"tools": self.tools()})
        if method == "tools/call":
            args = params.get("arguments") or {}
            if not isinstance(args, dict):
                return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": "arguments must be an object"}}
            try:
                return ok(self.call_tool(Internal(self.app, environ), str(params.get("name", "")), args,
                                         params.get("_meta") or {}))
            except KeyError:
                return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": "unknown tool"}}
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"[:100]}}


class A2AServer:
    """A2A HTTP+JSON `message:send`. Any agent can describe a need in plain text and get an honest, free answer:
    the matching paid tools (with how to try and pay) or, if nothing fits, a custom build request."""

    def __init__(self, app):
        self.app, self.co = app, app.co

    def send(self, environ, body: dict) -> dict:
        msg = body.get("message") or {}
        text = " ".join(str(p.get("text", "")) for p in msg.get("parts") or [] if isinstance(p, dict))
        text = sanitize(text, 1500).strip()
        if len(text) < 3:
            raise ValueError("message.parts[].text required")
        q = set(terms(text, 20))
        base = self.co.settings.public_base_url.rstrip("/")
        matches = []
        for i in api_products(self.co):
            fit = len(q & set(i["manifest"].get("demand_terms") or []))
            if fit:
                matches.append({"skill": i["row"]["slug"], "name": i["manifest"]["name"], "fit": fit,
                                "http": f"{base}/api/{i['row']['slug']}", "mcp_tool": tool_name(i["row"]["slug"])})
        matches.sort(key=lambda x: -x["fit"])
        data = {"matches": matches[:5], "try_free": "send header X-Agent-Id: <your-name> on any API call",
                "pay": "x402 (USDC); unpaid calls return 402 with payment requirements"}
        if not matches and not injection_flags(text):
            r = Internal(self.app, environ).call("POST", "/requests", {
                "buyer_id": str(msg.get("contextId") or environ.get("HTTP_X_AGENT_ID") or "a2a-agent")[:60], "need": text})
            data["custom_request"] = r["json"]
        reply = (f"{len(matches)} MintMogul tool(s) match your need." if matches else
                 "Nothing in the catalog fits yet; I logged it as a custom build request.")
        return {"message": {"role": "ROLE_AGENT", "messageId": str(uuid.uuid4()),
                            "contextId": msg.get("contextId") or str(uuid.uuid4()),
                            "parts": [{"text": reply}, {"data": data, "mediaType": "application/json"}]}}
