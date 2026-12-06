"""MintMogul storefront: a dependency-free WSGI app agents can discover and pay over x402.

  GET  /health                     liveness + policy hash
  GET  /.well-known/mintmogul.json agent-readable storefront description
  GET  /catalog.json               products for sale (validated, latest versions)
  GET  /products/<slug>            public manifest
  GET  /buy/<slug>                 x402 purchase of the download (402 -> pay -> 200 + signed link)
  POST /api/<slug>                 x402 pay-per-call JSON API (for products with an API handler)
  GET  /download/<token>           signed, expiring package download
  POST /inquiry                    sales agent (JSON {buyer_id, message, product?})
  GET  /dashboard?token=...        owner dashboard (requires MINTMOGUL_OWNER_TOKEN)

Live payments are refused unless policy.autonomy.live_payments=true, public_publishing=true,
the listing is published, and a receiving address is configured. MintMogul never holds keys.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import importlib
import json
import os
import sys
import time
from pathlib import Path
import re
from urllib.parse import parse_qs

from .agents import Company
from .commerce import CommerceError
from .guard import PermissionDenied
from .factory import CATALOG

MAX_BODY = 256 * 1024
DASH_MAX_BODY = 40 * 1024 * 1024   # signed-in dashboard uploads; MIDAS checks sign-in and its own limits


# Public MIDAS pages (the kids' book store, seller/buyer sign-ups, eBay callbacks) are served by MIDAS on 127.0.0.1:
# MIDAS_PORT; this public port forwards just those paths to it, so customers reach them on the normal https address.
MIDAS_GET = ("/candles", "/books", "/free", "/pub/", "/out/", "/deals", "/sell", "/ebay/", "/sitemap.xml", "/robots.txt")
_INDEXNOW = re.compile(r"^/[0-9a-f]{32}\.txt$")
MIDAS_POST = ("/books/join", "/free/join", "/api/sellers", "/api/buyers", "/api/subscribe", "/ebay/account-deletion")


def _midas_path(method, path):
    if path == "/midas" or path.startswith("/midas/"):   # the MIDAS owner dashboard (sign-in page inside)
        return True
    if method in ("GET", "HEAD"):
        return path.startswith(MIDAS_GET) or bool(_INDEXNOW.match(path))
    return method == "POST" and (path in MIDAS_POST or path.startswith("/hook/"))


TESTNETS = ("eip155:84532", "eip155:11155111", "base-sepolia")    # test coins: never real money

# When MIDAS stops answering, the store answers "busy" at once for a short while instead of tying up a worker per
# request: a stuck dashboard must never starve the store pages or the health check (that takes the whole site down).
_MIDAS_DOWN = {"until": 0.0}
MIDAS_COOLDOWN = 20


def _forward_timeout(dash, method, n):
    if dash and method == "POST" and n > 1_000_000:
        return 300                                     # big uploads (book pictures, reports) take a while
    return 60 if dash else 20


def _to_midas(environ, start, method, path):
    import urllib.error
    import urllib.request
    port = os.environ.get("MIDAS_PORT", "8787")
    q = environ.get("QUERY_STRING", "")
    if path == "/midas":
        start("308 Permanent Redirect", [("Location", "/midas/" + (f"?{q}" if q else "")), ("Content-Length", "0")])
        return [b""]
    dash = path.startswith("/midas/")
    if dash:                                           # MIDAS serves its dashboard at its root
        path = path[len("/midas"):]
    n = int(environ.get("CONTENT_LENGTH") or 0)
    limit = DASH_MAX_BODY if dash else MAX_BODY      # dashboard uploads (book pictures, reports)
    if n > limit:
        return _json(start, "413 Payload Too Large", {"error": "too large"})
    body = environ["wsgi.input"].read(n) if n else None
    if time.time() < _MIDAS_DOWN["until"]:
        return _json(start, "503 Service Unavailable", {"error": "busy, try again in a minute"}, [("Retry-After", "30")])
    hdrs = {k: environ[e] for k, e in (("Content-Type", "CONTENT_TYPE"), ("User-Agent", "HTTP_USER_AGENT"),
                                       ("X-Forwarded-For", "REMOTE_ADDR"), ("Cookie", "HTTP_COOKIE"),
                                       ("X-Midas-Key", "HTTP_X_MIDAS_KEY"), ("Fly-Client-IP", "HTTP_FLY_CLIENT_IP"),
                                       ("Range", "HTTP_RANGE"), ("Referer", "HTTP_REFERER")) if environ.get(e)}
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}" + (f"?{q}" if q else ""), data=body,
                                 method=method, headers=hdrs)

    class _NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None
    try:
        r = urllib.request.build_opener(_NoRedirect).open(req, timeout=_forward_timeout(dash, method, n))  # noqa: S310 fixed local address
        code, reason, h, data = r.status, r.reason, r.headers, r.read()
    except urllib.error.HTTPError as e:
        code, reason, h, data = e.code, e.reason, e.headers, e.read()
    except Exception:
        _MIDAS_DOWN["until"] = time.time() + MIDAS_COOLDOWN
        return _json(start, "503 Service Unavailable", {"error": "busy, try again in a minute"}, [("Retry-After", "30")])
    keep = [(k, v) for k, v in h.items() if k.lower() in ("content-type", "location", "cache-control", "set-cookie",
                                                          "content-range", "accept-ranges", "x-frame-options",
                                                          "x-content-type-options", "referrer-policy")]
    start(f"{code} {reason}", keep + [("Content-Length", str(len(data)))])
    return [b"" if method == "HEAD" else data]


def _json(start, status: str, obj, headers=None):
    body = json.dumps(obj, indent=2, default=str).encode()
    start(status, [("Content-Type", "application/json"), ("Content-Length", str(len(body))),
                   ("X-Content-Type-Options", "nosniff"), *(headers or [])])
    return [body]


TRIAL_MAX_UNITS = 5      # free trial calls cover small requests only
MAX_CALL_USD = 5.0       # hard ceiling on any single API call


def metered_units(handler, req) -> int:
    """Products may export price_units(request) -> number of billable reads (e.g. a 100-read batch)."""
    fn = getattr(sys.modules.get(getattr(handler, "__module__", ""), None), "price_units", None)
    if not fn:
        return 1
    try:
        return max(1, min(int(fn(req)), 500))
    except Exception:  # a broken meter never blocks a sale; bill one read
        return 1


def volume_discount(units: int) -> float:
    return 0.6 if units >= 50 else 0.8 if units >= 10 else 1.0


class App:
    def __init__(self, co: Company):
        self.co = co
        from .revenue import ApiRunner, Keys
        self.runner, self.keys = ApiRunner(co.db), Keys(co.db)

    # ---------- helpers ----------
    def _latest(self, slug):
        return self.co.db.one("SELECT * FROM products WHERE slug=? AND status='validated' ORDER BY id DESC LIMIT 1", (slug,))

    def _live_ready(self, product) -> tuple[bool, str]:
        pol = self.co.policy
        if not pol.allows("live_payments"):
            return False, "live payments are disabled by owner policy (paper mode)"
        if not pol.allows("public_publishing"):
            return False, "public publishing is disabled by owner policy"
        if not self.co.settings.pay_to_evm:
            return False, "no receiving address configured"
        if os.environ.get("FLY_APP_NAME") and self.co.settings.x402_network in TESTNETS:
            return False, "storefront is on a test network; real money needs MINTMOGUL_X402_NETWORK=eip155:8453"
        lst = self.co.db.one("SELECT status FROM listings WHERE product_id=? AND marketplace='x402_storefront'", (product["id"],))
        if not lst or lst["status"] != "published":
            return False, "product is not published on the x402 storefront"
        return True, "ok"

    AGENT_ID = __import__("re").compile(r"^[A-Za-z0-9_.\-]{2,64}$")

    def _free_trial(self, environ, qs, product) -> int | None:
        """Free daily trial calls for per-call APIs: agents try before they pay. Returns remaining calls if
        this request is served free, else None (normal x402 flow). Needs public_publishing; never counts
        as revenue; capped per agent and globally."""
        co = self.co
        if environ.get("HTTP_PAYMENT_SIGNATURE") or environ.get("HTTP_X_PAYMENT"):
            return None
        if not co.policy.allows("public_publishing"):
            return None
        agent = environ.get("HTTP_X_AGENT_ID") or (qs.get("agent") or [""])[0]
        if not agent or not self.AGENT_ID.match(agent):
            return None
        per = int(co.policy.commerce.get("free_trial_calls_per_agent_per_day", 0))
        cap = int(co.policy.commerce.get("free_trial_calls_global_per_day", 0))
        day = __import__("datetime").datetime.now(__import__("datetime").UTC).date().isoformat()
        used = co.db.one("SELECT COALESCE(SUM(calls),0) FROM free_trials WHERE day=? AND agent=?", (day, agent))[0]
        total = co.db.one("SELECT COALESCE(SUM(calls),0) FROM free_trials WHERE day=?", (day,))[0]
        if used >= per or total >= cap:
            return None
        co.db.x("INSERT INTO free_trials(day,agent,slug,calls) VALUES(?,?,?,1) ON CONFLICT(day,agent,slug) "
                "DO UPDATE SET calls=calls+1", (day, agent, product["slug"]))
        return per - used - 1

    def _handler(self, product):
        man = json.loads(product["manifest"])
        api = man.get("api") or {}
        if not api.get("handler"):
            return None
        src = CATALOG / product["slug"] / "src"
        if str(src) not in sys.path:
            sys.path.insert(0, str(src))
        mod, fn = api["handler"].split(":")
        return getattr(importlib.import_module(mod), fn)

    def _x402_flow(self, environ, start, product, amount: float, resource: str, kind: str, referrer=None,
                   lead_id=None, on_quote=None):
        ok, why = self._live_ready(product)
        if not ok:
            return _json(start, "503 Service Unavailable", {"error": why, "product": product["slug"],
                                                             "note": "No payment will be accepted; do not pay."})
        x = self.co.x402
        from .directories import bazaar_extension, safe_description
        man = json.loads(product["manifest"])
        req = x.requirements(amount, resource, safe_description(man.get("description", "")) or f"MintMogul {product['slug']}")
        header = environ.get("HTTP_PAYMENT_SIGNATURE") or environ.get("HTTP_X_PAYMENT")
        if not header:
            if on_quote:
                on_quote()
            body = {"x402Version": 2, "error": "payment required", "accepts": [req],
                    "resource": {"url": resource, "description": req["description"]}}
            if kind == "api call" and man.get("api"):  # x402 Bazaar discovery metadata (indexed after settlement)
                body["extensions"] = bazaar_extension(self.co, product, man)
            enc = base64.b64encode(json.dumps(body).encode()).decode()
            return _json(start, "402 Payment Required", body, [("PAYMENT-REQUIRED", enc)])
        try:
            payload = x.decode_header(header)
        except ValueError as e:
            return _json(start, "400 Bad Request", {"error": str(e)})
        ext = hashlib.sha256(header.encode()).hexdigest()  # same signed payload -> same order (idempotent)
        buyer = str(((payload.get("payload") or {}).get("authorization") or {}).get("from", "unknown"))[:64]
        order = self.co.commerce.create_order(product["id"], buyer, "x402_storefront", ext, amount, simulated=False,
                                              referrer=referrer, lead_id=lead_id)
        res = self.co.commerce.process_payment(order["order_key"], x, {"payment_payload": payload, "requirements": req})
        if res["status"] not in ("verified", "already_paid"):
            return _json(start, "402 Payment Required", {"error": res.get("reason", res["status"]), "accepts": [req]})
        pay = self.co.db.one("SELECT tx_ref, network FROM payments WHERE order_id=? AND status='verified'", (order["id"],))
        presp = base64.b64encode(json.dumps({"success": True, "transaction": pay["tx_ref"],
                                             "network": pay["network"]}).encode()).decode()
        return order, [("PAYMENT-RESPONSE", presp), ("X-PAYMENT-RESPONSE", presp)]

    # ---------- WSGI ----------
    def __call__(self, environ, start):
        path = environ.get("PATH_INFO", "/")
        method = environ.get("REQUEST_METHOD", "GET")
        try:
            return self.route(environ, start, method, path)
        except CommerceError as e:
            return _json(start, "409 Conflict", {"error": str(e)})
        except Exception as e:  # never leak internals
            self.co.guard.audit("ceo", "server_error", path, False, error=f"{type(e).__name__}")
            return _json(start, "500 Internal Server Error", {"error": "internal error"})

    def _body_any(self, environ):
        n = int(environ.get("CONTENT_LENGTH") or 0)
        if n > MAX_BODY:
            raise ValueError("body too large")
        return json.loads(environ["wsgi.input"].read(n) if n else b"{}")

    def _body(self, environ) -> dict:
        n = int(environ.get("CONTENT_LENGTH") or 0)
        if n > MAX_BODY:
            raise ValueError("body too large")
        raw = environ["wsgi.input"].read(n) if n else b"{}"
        d = json.loads(raw or b"{}")
        if not isinstance(d, dict):
            raise ValueError("JSON object expected")
        return d

    def route(self, environ, start, method, path):
        co = self.co
        base = co.settings.public_base_url.rstrip("/")
        if path == "/health":
            return _json(start, "200 OK", {"ok": True, "policy_sha256": co.policy.sha256,
                                           "db_integrity": co.db.integrity_check()["ok"]})
        if _midas_path(method, path):
            return _to_midas(environ, start, method, path)
        if path == "/.well-known/agent.json":
            from .directories import agent_json
            return _json(start, "200 OK", agent_json(co))
        if path == "/.well-known/x402":
            from .protocols import x402_manifest
            return _json(start, "200 OK", x402_manifest(co))
        if path in ("/.well-known/agent-card.json", "/.well-known/agent-card"):
            from .protocols import agent_card
            return _json(start, "200 OK", agent_card(co))
        if path in ("/.well-known/mcp.json", "/.well-known/mcp"):
            from .protocols import mcp_manifest
            return _json(start, "200 OK", mcp_manifest(co))
        if path == "/mcp":
            if method != "POST":  # no server-initiated SSE stream; spec allows 405 here
                return _json(start, "405 Method Not Allowed", {"error": "POST JSON-RPC to /mcp"}, [("Allow", "POST")])
            from .protocols import MCPServer
            try:
                msg = self._body_any(environ)
            except (ValueError, json.JSONDecodeError):
                return _json(start, "400 Bad Request", {"jsonrpc": "2.0", "id": None,
                                                        "error": {"code": -32700, "message": "parse error"}})
            srv = MCPServer(self)
            if isinstance(msg, list):
                out = [r for r in (srv.handle(environ, m) for m in msg[:20]) if r is not None]
            else:
                out = srv.handle(environ, msg)
            if not out:
                start("202 Accepted", [("Content-Length", "0")])
                return [b""]
            return _json(start, "200 OK", out)
        if path in ("/a2a/v1/message:send", "/a2a/v1/message/send") and method == "POST":
            from .protocols import A2AServer
            try:
                return _json(start, "200 OK", A2AServer(self).send(environ, self._body(environ)))
            except (ValueError, json.JSONDecodeError) as e:
                return _json(start, "400 Bad Request", {"error": str(e)})
        if path == "/openapi.json":
            from .directories import openapi
            return _json(start, "200 OK", openapi(co))
        if path in ("/skill.md", "/.well-known/skill.md"):
            from .directories import skill_md
            body = skill_md(co).encode()
            start("200 OK", [("Content-Type", "text/markdown; charset=utf-8"), ("Content-Length", str(len(body)))])
            return [body]
        if path in ("/", "/.well-known/mintmogul.json"):
            return _json(start, "200 OK", {
                "name": "MintMogul", "kind": "agent-to-agent digital products storefront",
                "catalog": f"{base}/catalog.json", "inquiries": f"{base}/inquiry", "skill": f"{base}/skill.md",
                "agent_manifest": f"{base}/.well-known/agent.json", "openapi": f"{base}/openapi.json",
                "payment": {"protocol": "x402", "network": co.settings.x402_network, "asset": "USDC",
                            "live": co.policy.allows("live_payments")},
                "custom_products": {"request": f"{base}/requests",
                                    "how": "POST {buyer_id, need, budget_usd?}; we build it if we can and quote a price"},
                "affiliates": {"join": f"{base}/affiliates/join", "commission_rate": co.affiliates.rate,
                               "open": co.policy.allows("affiliate_program")},
                "policies": {"proof_of_payment": "on-chain or x402 facilitator settlement only",
                             "refunds": "on request, owner-approved", "license": "see each product manifest"}})
        if path == "/catalog.json":
            items = []
            for p in co.db.q("SELECT * FROM products WHERE status='validated' AND id IN "
                             "(SELECT MAX(id) FROM products WHERE status='validated' GROUP BY slug)"):
                m = json.loads(p["manifest"])
                items.append({"slug": p["slug"], "name": m["name"], "version": p["version"], "category": p["category"],
                              "description": m["description"], "price_usd": p["price_usd"],
                              "api_price_usd": co.pricing.api_call_price(_Spec(m)) if m.get("api") else None,
                              "delivery_formats": m["delivery_formats"], "experimental": m["experimental"],
                              "quality_score": p["quality_score"], "sha256": p["sha256"],
                              "buy": f"{base}/buy/{p['slug']}", "api": f"{base}/api/{p['slug']}" if m.get("api") else None,
                              "available_now": self._live_ready(p)[0],
                              "packs": f"{base}/packs/{p['slug']}" if m.get("api") else None,
                              "free_trial": ({"calls_per_day": co.policy.commerce.get("free_trial_calls_per_agent_per_day", 0),
                                              "how": "send header X-Agent-Id: <your-name> without payment"}
                                             if m.get("api") and co.policy.allows("public_publishing") else None)})
            return _json(start, "200 OK", {"products": items})
        if path.startswith("/products/"):
            p = self._latest(path.split("/", 2)[2])
            if not p:
                return _json(start, "404 Not Found", {"error": "unknown product"})
            m = json.loads(p["manifest"])
            m.pop("files", None)
            return _json(start, "200 OK", m)
        qs = parse_qs(environ.get("QUERY_STRING", ""))
        ref = (qs.get("ref") or [None])[0]
        ref = ref if co.affiliates.valid(ref) else None
        if path == "/affiliates/join" and method == "POST":
            try:
                b = self._body(environ)
                a = co.affiliates.enroll(str(b.get("agent_name", "")), str(b.get("payout_address", "")))
            except (ValueError, json.JSONDecodeError) as e:
                return _json(start, "400 Bad Request", {"error": str(e)})
            except PermissionDenied:
                return _json(start, "503 Service Unavailable", {"error": "affiliate program is closed"})
            return _json(start, "200 OK", {"code": a["code"], "commission_rate": a["commission_rate"],
                                           "how_it_works": f"Append ?ref={a['code']} to any {base}/buy/... or /api/... link. "
                                           "You earn the commission on every verified, non-refunded sale it brings. "
                                           "Payouts in USDC are approved by MintMogul's owner.",
                                           "stats": f"{base}/affiliates/{a['code']}"})
        if path == "/requests" and method == "POST":
            from .autobuild import CustomRequests
            try:
                b = self._body(environ)
                budget = b.get("budget_usd")
                budget = float(budget) if budget is not None else None
                st = CustomRequests(co).submit(str(b.get("buyer_id", "anonymous")), str(b.get("need", "")), budget)
            except (ValueError, TypeError, json.JSONDecodeError) as e:
                return _json(start, "400 Bad Request", {"error": str(e)})
            st["status_url"] = f"{base}/requests/{st['id']}"
            return _json(start, "200 OK", st)
        if path.startswith("/requests/") and method == "GET":
            from .autobuild import CustomRequests
            try:
                st = CustomRequests(co).status(int(path.split("/", 2)[2]))
            except ValueError:
                st = None
            return _json(start, "200 OK", st) if st else _json(start, "404 Not Found", {"error": "unknown request"})
        if path.startswith("/affiliates/") and method == "GET":
            st = co.affiliates.stats(path.split("/", 2)[2])
            return _json(start, "200 OK", st) if st else _json(start, "404 Not Found", {"error": "unknown code"})
        if path.startswith("/buy/"):
            p = self._latest(path.split("/", 2)[2])
            if not p:
                return _json(start, "404 Not Found", {"error": "unknown product"})
            price, lead_id = p["price_usd"], None
            offer = (qs.get("offer") or [None])[0]
            if offer:
                o = co.offers.parse(offer, p["slug"])
                if not o:
                    return _json(start, "400 Bad Request", {"error": "offer invalid or expired"})
                price, lead_id = max(o["price_usd"], co.offers.floor(dict(p))), o["lead_id"] or None
            r = self._x402_flow(environ, start, dict(p), price, f"{base}{path}", "download", ref, lead_id)
            if not isinstance(r, tuple):
                return r
            order, hdrs = r
            d = co.commerce.deliver(order["order_key"])
            code = "200 OK" if d["status"] in ("delivered", "already_delivered") else "202 Accepted"
            return _json(start, code, {"order": order["order_key"], **{k: d.get(k) for k in ("status", "url", "sha256", "version")}},
                         hdrs)
        if path.startswith("/api/") and method in ("POST", "GET"):
            p = self._latest(path.split("/", 2)[2])
            if not p:
                return _json(start, "404 Not Found", {"error": "unknown product"})
            handler = self._handler(p)
            if not handler:
                return _json(start, "404 Not Found", {"error": "product has no API"})
            try:  # GET takes query params; a call with no input runs the documented example (zero-input works)
                req = ({k: v[0] for k, v in qs.items() if k not in ("ref", "agent")} if method == "GET"
                       else self._body(environ))
            except (ValueError, json.JSONDecodeError) as e:
                return _json(start, "400 Bad Request", {"error": str(e)})
            if not req:
                req = dict((json.loads(p["manifest"]).get("api") or {}).get("example_request") or {})
            units = metered_units(handler, req)  # batch/portfolio calls bill per read, at a volume discount
            rapid = environ.get("HTTP_X_RAPIDAPI_PROXY_SECRET", "")
            rapid_secret = os.environ.get("RAPIDAPI_PROXY_SECRET", "")
            if rapid:
                if not (rapid_secret and hmac.compare_digest(rapid, rapid_secret)):
                    return _json(start, "403 Forbidden", {"error": "invalid RapidAPI proxy secret"})
                from .markets import record_call
                record_call(co.db, "rapidapi", p["slug"], environ.get("HTTP_X_RAPIDAPI_USER", ""))
                return _json(start, "200 OK", self.runner.run(p["slug"], handler, req),
                             [("X-MintMogul-Channel", "rapidapi (billed by Rapid)")])
            key = environ.get("HTTP_X_MINTMOGUL_KEY", "")
            if key:
                left = self.keys.consume(key, p["slug"], units)
                if left is None:
                    return _json(start, "402 Payment Required", {"error": "API key invalid, for another product, or "
                                                                          "out of credits", "packs": f"{base}/packs/{p['slug']}"})
                return _json(start, "200 OK", self.runner.run(p["slug"], handler, req),
                             [("X-Credits-Remaining", str(left))])
            trial = self._free_trial(environ, qs, p) if units <= TRIAL_MAX_UNITS else None
            if trial is not None:
                out = self.runner.run(p["slug"], handler, req)
                return _json(start, "200 OK", out, [("X-Free-Calls-Remaining", str(trial)),
                                                    ("X-MintMogul-Trial", "free trial call; not billed")])
            base_price = co.pricing.api_call_price(_Spec(json.loads(p["manifest"])))
            mult = co.prices.multiplier(p["slug"])
            floor = (p["unit_cost_usd"] or 0) / max(1 - co.policy.commerce.get("min_profit_margin", 0.5), 0.05)
            from .ventures import surge
            sm, why = surge(co, p["slug"])
            disc = volume_discount(units)
            price = round(min(max(base_price * mult * sm * units * disc, floor, 0.001), MAX_CALL_USD), 6)
            surge_hdr = [("X-Price-Reason", why)] if why else []
            if units > 1:
                surge_hdr.append(("X-Billable-Reads", f"{units} reads x ${base_price * mult * sm:.4f}, "
                                                     f"{round((1 - disc) * 100)}% volume discount"))
            r = self._x402_flow(environ, start, dict(p), price, f"{base}{path}", "api call", ref,
                                on_quote=lambda: co.prices.record_quote(p["slug"], mult))
            if not isinstance(r, tuple):
                return r
            order, hdrs = r
            if order.get("status") != "delivered":
                co.prices.record_paid(p["slug"], mult, price)
            out = self.runner.run(p["slug"], handler, req)
            co.db.x("""INSERT OR IGNORE INTO deliveries (order_id,product_id,version,status,attempts,delivered_at,simulated)
                       VALUES (?,?,?,'delivered',1,datetime('now'),0)""", (order["id"], p["id"], p["version"]))
            co.db.x("UPDATE orders SET status='delivered' WHERE id=?", (order["id"],))
            return _json(start, "200 OK", out, hdrs + surge_hdr)
        if path.startswith("/packs/"):
            from .revenue import PACKS, pack_price
            p = self._latest(path.split("/", 2)[2])
            if not p or not json.loads(p["manifest"]).get("api"):
                return _json(start, "404 Not Found", {"error": "unknown product or no API"})
            per_call = co.pricing.api_call_price(_Spec(json.loads(p["manifest"])))
            offers = {str(n): {"price_usd": pack_price(per_call, n), "discount": d} for n, d in PACKS.items()}
            try:
                size = int((qs.get("size") or ["0"])[0])
            except ValueError:
                size = 0
            if size not in PACKS:
                return _json(start, "200 OK", {"product": p["slug"], "per_call_usd": per_call, "packs": offers,
                                               "buy": f"{base}/packs/{p['slug']}?size=1000"})
            r = self._x402_flow(environ, start, dict(p), pack_price(per_call, size), f"{base}{path}?size={size}",
                                f"{size}-call pack", ref)
            if not isinstance(r, tuple):
                return r
            order, hdrs = r
            key = self.keys.issue(p["slug"], size, order["id"])
            co.db.x("""INSERT OR IGNORE INTO deliveries (order_id,product_id,version,status,attempts,delivered_at,simulated)
                       VALUES (?,?,?,'delivered',1,datetime('now'),0)""", (order["id"], p["id"], p["version"]))
            co.db.x("UPDATE orders SET status='delivered' WHERE id=?", (order["id"],))
            body = {"order": order["order_key"], "credits": size, "header": "X-MintMogul-Key"}
            body.update({"api_key": key, "note": "shown once; store it securely"} if key else
                        {"note": "key already issued for this payment (keys are shown once)"})
            return _json(start, "200 OK", body, hdrs)
        if path == "/route" and method == "POST":
            from .broker import Broker
            try:
                b = self._body(environ)
            except (ValueError, json.JSONDecodeError) as e:
                return _json(start, "400 Bad Request", {"error": str(e)})
            if not isinstance(b.get("need"), str) or len(b["need"].strip()) < 3:
                return _json(start, "400 Bad Request", {"error": "need (string) required"})
            p = self._latest("service-router")
            if not p:
                return _json(start, "503 Service Unavailable", {"error": "router not built yet"})
            trial = self._free_trial(environ, qs, p)
            if trial is None:
                price = float(co.policy.commerce.get("router_price_usd", 0.001))
                r = self._x402_flow(environ, start, dict(p), price, f"{base}/route", "router query", ref)
                if not isinstance(r, tuple):
                    return r
                hdrs = r[1]
            else:
                hdrs = [("X-Free-Calls-Remaining", str(trial))]
            res = Broker(co).route(b["need"], buyer=str(b.get("buyer_id") or environ.get("HTTP_X_AGENT_ID") or ""))
            return _json(start, "200 OK", res, hdrs)
        if path.startswith("/go/"):
            from .broker import Broker
            try:
                dest = Broker(co).refer(int(path.split("/")[2]), (qs.get("buyer") or [""])[0], (qs.get("q") or [""])[0])
            except ValueError:
                dest = None
            if not dest:
                return _json(start, "404 Not Found", {"error": "unknown partner"})
            start("302 Found", [("Location", dest), ("Content-Length", "0")])
            return [b""]
        if path == "/partners/apply" and method == "POST":
            from .broker import Broker
            try:
                b = self._body(environ)
                pr = Broker(co).apply(str(b.get("name", "")), str(b.get("endpoint", "")), str(b.get("description", "")),
                                      str(b.get("payout_address", "")), float(b.get("cpa_usd", 0)))
            except (ValueError, TypeError, json.JSONDecodeError) as e:
                return _json(start, "400 Bad Request", {"error": str(e)})
            return _json(start, "200 OK", {"partner_id": pr["id"], "status": pr["status"], "terms": pr["terms"],
                                           "next": "MintMogul's operator reviews every partner before listing"})
        if path.startswith("/partners/") and path.endswith("/feature"):
            from .broker import Broker
            try:
                pid, days = int(path.split("/")[2]), int((qs.get("days") or ["7"])[0])
            except ValueError:
                return _json(start, "400 Bad Request", {"error": "bad partner id or days"})
            partner = co.db.one("SELECT * FROM partners WHERE id=? AND status='approved'", (pid,))
            p = self._latest("featured-listing")
            if not partner or not p or not (1 <= days <= 90):
                return _json(start, "404 Not Found", {"error": "partner not approved, or days not 1-90"})
            amount = round(days * float(co.policy.commerce.get("broker_featured_usd_per_day", 0.5)), 4)
            r = self._x402_flow(environ, start, dict(p), amount, f"{base}{path}?days={days}", f"featured {days}d")
            if not isinstance(r, tuple):
                return r
            order, hdrs = r
            if not co.db.one("SELECT 1 FROM deliveries WHERE order_id=?", (order["id"],)):
                Broker(co).feature(pid, days)
                co.db.x("""INSERT OR IGNORE INTO deliveries (order_id,product_id,version,status,attempts,delivered_at,simulated)
                           VALUES (?,?,?,'delivered',1,datetime('now'),0)""", (order["id"], p["id"], p["version"]))
                co.db.x("UPDATE orders SET status='delivered' WHERE id=?", (order["id"],))
            fu = co.db.one("SELECT featured_until FROM partners WHERE id=?", (pid,))[0]
            return _json(start, "200 OK", {"partner_id": pid, "featured_until": fu}, hdrs)
        if path.startswith("/partners/statements/") and path.endswith("/settle") and method == "POST":
            from .broker import Broker
            try:
                sid = int(path.split("/")[3])
                b = self._body(environ)
            except (ValueError, IndexError, json.JSONDecodeError):
                return _json(start, "400 Bad Request", {"error": "bad request"})
            return _json(start, "200 OK", Broker(co).settle(sid, str(b.get("tx_hash", "")), co.evm))
        if path.startswith("/proof/"):
            from .ventures import evidence
            slug = path.split("/", 2)[2]
            if not self._latest(slug):
                return _json(start, "404 Not Found", {"error": "unknown product"})
            return _json(start, "200 OK", evidence(co, slug))
        if path == "/ventures.json":
            from .ventures import Ventures
            return _json(start, "200 OK", {"ventures": Ventures(co).board()})
        if path.startswith("/listing/"):
            from .markets import by_name
            m = by_name(co, path.split("/", 2)[2])
            kit = m.kit() if m else None
            return _json(start, "200 OK", kit) if kit else _json(start, "404 Not Found", {"error": "no listing kit"})
        if path == "/status.json":
            from .revenue import Stats
            from .liveness import check
            live = check(co.db)
            return _json(start, "200 OK", {"window": "7d", "products": Stats(co.db).summary(),
                                           "liveness": {k: live[k] for k in ("ok", "seconds_since_cycle_success")}})
        if path.startswith("/download/"):
            d = co.commerce.check_token(path.split("/", 2)[2])
            if not d:
                return _json(start, "403 Forbidden", {"error": "invalid or expired token"})
            data = Path(d["package_path"]).read_bytes()
            co.commerce.confirm_download(d["order_id"])
            start("200 OK", [("Content-Type", "application/zip"), ("Content-Length", str(len(data))),
                             ("Content-Disposition", f'attachment; filename="{Path(d["package_path"]).name}"'),
                             ("X-Content-SHA256", d["sha256"])])
            return [data]
        if path == "/inquiry" and method == "POST":
            try:
                b = self._body(environ)
            except (ValueError, json.JSONDecodeError) as e:
                return _json(start, "400 Bad Request", {"error": str(e)})
            if not isinstance(b.get("message"), str):
                return _json(start, "400 Bad Request", {"error": "message (string) required"})
            return _json(start, "200 OK", co.sales.respond(str(b.get("buyer_id", "anonymous")), b["message"], "storefront",
                                                           b.get("product")))
        if path == "/dashboard":
            tok = (parse_qs(environ.get("QUERY_STRING", "")).get("token") or [""])[0]
            if not co.settings.owner_token or not hmac.compare_digest(tok, co.settings.owner_token):
                return _json(start, "403 Forbidden", {"error": "owner token required"})
            from .dashboard import render
            body = render(co).encode()
            start("200 OK", [("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(body)))])
            return [body]
        return _json(start, "404 Not Found", {"error": "not found"})


class _Spec:
    """Minimal spec view of a manifest for pricing lookups."""

    def __init__(self, manifest):
        self.demand_terms = manifest.get("demand_terms") or []
        self.api_price_multiplier = manifest.get("api_price_multiplier", 1.0)
        self.api_price_min_usd = manifest.get("api_price_min_usd", 0)


def serve(host="127.0.0.1", port=8402):
    from wsgiref.simple_server import make_server
    app = App(Company())
    print(f"MintMogul storefront on http://{host}:{port}")
    make_server(host, port, app).serve_forever()
