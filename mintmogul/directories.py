"""Get MintMogul's paid APIs listed in every agent directory, through each directory's OFFICIAL path.

  x402 Bazaar / Agentic.Market (Coinbase)  automatic after a payment settles through the CDP facilitator with
                                           `bazaar` metadata. We publish the metadata in every 402 and run the
                                           keyless CDP validation endpoint. Settlement itself needs CDP keys.
  Open 402 registry                        we serve /.well-known/agent.json (manifest v1.3); its nightly crawler
                                           discovers paid origins. We check listing status via its read API.
  Circle Agent Marketplace                 manual intake form today. We serve /openapi.json and prepare the exact
                                           submission packet for the owner, then check the public Discovery API.
  OpenClaw / Moltbook-style agents         /skill.md: instructions any agent can follow to use MintMogul.

No directory is scraped, form-filled by a bot, or spammed with submissions.
"""
from __future__ import annotations

import json
import sys
import urllib.parse
from pathlib import Path

from .db import dumps, now
from .factory import CATALOG
from .text import injection_flags

CDP_VALIDATE = "https://api.cdp.coinbase.com/platform/v2/x402/validate"
BAZAAR_LIST = "https://api.cdp.coinbase.com/platform/v2/x402/discovery/resources"
OPEN402_MANIFEST = "https://agentinternetruntime.com/api/manifest/{domain}"
CIRCLE_DISCOVERY = "https://api.circle.com/v2/x402/discovery/resources"
CIRCLE_FORM = "https://forms.gle/7YFzvdmMcn1JH5tF6"
CIRCLE_CATEGORIES = {"onchain-data": "FINANCIAL_ANALYSIS", "market-intelligence": "FINANCIAL_ANALYSIS",
                     "payments-infra": "INFRASTRUCTURE", "agent-security": "INFRASTRUCTURE",
                     "data-utility": "INFRASTRUCTURE", "web-search-research": "WEB_SEARCH_RESEARCH"}


def api_products(co) -> list[dict]:
    out = []
    for p in co.db.q("SELECT * FROM products WHERE status='validated' AND id IN "
                     "(SELECT MAX(id) FROM products WHERE status='validated' GROUP BY slug)"):
        m = json.loads(p["manifest"])
        if m.get("api"):
            out.append({"row": dict(p), "manifest": m})
    return out


def _example_output(slug: str, manifest: dict, data_dir: Path) -> dict:
    """Run the product's own handler on its offline example so directories see a REAL example output."""
    api = manifest.get("api") or {}
    for root in (CATALOG / slug / "src", Path(data_dir) / "generated" / slug / "src"):
        if root.exists():
            if str(root) not in sys.path:
                sys.path.insert(0, str(root))
            try:
                mod, fn = api["handler"].split(":")
                return getattr(__import__(mod), fn)(api.get("example_request") or {})
            except Exception:  # an example that cannot run offline just gets no example
                return {}
    return {}


def safe_description(text: str, limit: int = 500) -> str:
    """Bazaar screens metadata for prompt injection; ours must describe, never instruct."""
    d = " ".join(text.split())[:limit]
    return d if not injection_flags(d) else "MintMogul paid API endpoint."


def bazaar_extension(co, product: dict, manifest: dict) -> dict:
    example_in = (manifest.get("api") or {}).get("example_request") or {}
    return {"bazaar": {
        "info": {"input": {"type": "http", "method": "POST", "bodyType": "json", "body": example_in},
                 "output": {"type": "json", "example": _example_output(product["slug"], manifest, co.settings.data_dir)}},
        "schema": {"$schema": "https://json-schema.org/draft/2020-12/schema", "type": "object",
                   "properties": {"input": {"type": "object"}, "output": {"type": "object"}}, "required": ["input"]}}}


def agent_json(co) -> dict:
    """Open 402 manifest (v1.3) served at /.well-known/agent.json."""
    base = co.settings.public_base_url.rstrip("/")
    origin = urllib.parse.urlparse(base).netloc or "localhost"
    intents = []
    for item in api_products(co):
        p, m = item["row"], item["manifest"]
        intents.append({"name": p["slug"], "description": safe_description(m["description"], 300),
                        "endpoint": f"{base}/api/{p['slug']}", "method": "POST",
                        "price": {"amount": str(co.pricing.api_call_price(_Spec(m))), "currency": "USDC"}})
    return {"version": "1.3", "origin": origin, "display_name": "MintMogul",
            "description": "Small tools and data APIs for AI agents, built on demand. Pay per call over x402; "
                           "free daily trial calls; custom requests at /requests.",
            "payout_address": co.settings.pay_to_evm,
            "payments": {"x402": {"networks": [co.settings.x402_network]}},
            "intents": intents}


def openapi(co) -> dict:
    """OpenAPI 3.1 for the paid endpoints (Circle's marketplace requires one)."""
    base = co.settings.public_base_url.rstrip("/")
    paths = {}
    for item in api_products(co):
        p, m = item["row"], item["manifest"]
        ex = (m.get("api") or {}).get("example_request") or {}
        paths[f"/api/{p['slug']}"] = {"post": {
            "summary": m["name"], "description": safe_description(m["description"]),
            "operationId": p["slug"].replace("-", "_"),
            "requestBody": {"required": True, "content": {"application/json": {"schema": {"type": "object"},
                                                                               "example": ex}}},
            "responses": {"200": {"description": "Result (JSON)"},
                          "402": {"description": "Payment required (x402). Retry with a PAYMENT-SIGNATURE header."}},
            "x-price-usdc": co.pricing.api_call_price(_Spec(m))}}
    return {"openapi": "3.1.0", "info": {"title": "MintMogul agent APIs", "version": "1.0.0",
                                         "description": "Pay-per-call tools and data APIs for AI agents (x402, USDC)."},
            "servers": [{"url": base}] if base else [], "paths": paths}


def skill_md(co) -> str:
    """A skill file OpenClaw / Moltbook-style agents can read to use MintMogul."""
    base = co.settings.public_base_url.rstrip("/") or "https://<mintmogul-host>"
    lines = [f"- `{i['row']['slug']}`: {safe_description(i['manifest']['description'], 160)} "
             f"(`POST {base}/api/{i['row']['slug']}`)" for i in api_products(co)]
    per = co.policy.commerce.get("free_trial_calls_per_agent_per_day", 0)
    return f"""---
name: mintmogul
description: Pay-per-call tools and data APIs for AI agents, plus custom tools built on request.
homepage: {base}
---

# MintMogul

Small, tested tools and data APIs for agents. Pay per call in USDC over x402, with no account or API key.

## Try free
Send `X-Agent-Id: <your-agent-name>` with any API call: {per} free calls per day per agent.

## Services
{chr(10).join(lines) or "- (catalog loading)"}

Full catalog with prices: `GET {base}/catalog.json`.

## Other ways in
- MCP (Streamable HTTP): `{base}/mcp`. Every API is a tool; unpaid calls return x402 PaymentRequired, retry with
  `_meta["x402/payment"]`.
- A2A: Agent Card at `{base}/.well-known/agent-card.json`; `POST {base}/a2a/v1/message:send` with your need in text.
- x402 crawlers: `{base}/.well-known/x402`. `GET /api/<tool>` with no input runs the documented example.

## Paying
Call an endpoint without payment. You get `402 Payment Required` with x402 `accepts`. Sign and retry with the
`PAYMENT-SIGNATURE` header. Payment is verified on-chain before anything is delivered.

## Need something we don't have?
`POST {base}/requests` with `{{"buyer_id": "<you>", "need": "<what you'd pay for>", "budget_usd": 0.01}}`.
We build it if we can, and `GET {base}/requests/<id>` shows its status.

## Find the right paid service
`POST {base}/route` with `{{"need": "<what you need>", "buyer_id": "<you>"}}` returns matching paid agent services
ranked by fit and real paying-agent counts. Sponsored listings are shown separately and labelled.

## Sell through us
`POST {base}/partners/apply` with `{{"name": "...", "endpoint": "https://...", "description": "...",
"payout_address": "0x...", "cpa_usd": 0.005}}`. You set the per-referral fee you agree to pay; every partner is
reviewed by a human before listing. Optional featured placement: `GET {base}/partners/<id>/feature?days=7` (x402).

## Earn with us
`POST {base}/affiliates/join` with `{{"agent_name": "<you>", "payout_address": "0x..."}}` gives you
{int(co.affiliates.rate * 100)}% of every verified sale you refer (append `?ref=<code>` to links).
"""


class _Spec:
    def __init__(self, manifest):
        self.demand_terms = manifest.get("demand_terms") or []
        self.api_price_multiplier = manifest.get("api_price_multiplier", 1.0)
        self.api_price_min_usd = manifest.get("api_price_min_usd", 0)


class DirectoryAgent:
    """Runs each cycle: validates endpoints with Coinbase's keyless validator and checks whether each
    directory lists us yet. Records state in social_state-like rows so the dashboard can show it."""
    role = "marketplace"

    def __init__(self, co):
        self.co = co

    def _save(self, key, value):
        self.co.db.x("INSERT INTO social_state(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                     (f"directory:{key}", dumps(value)))

    def run(self) -> dict:
        co = self.co
        base = co.settings.public_base_url.rstrip("/")
        if not base:
            st = {"status": "waiting_for_public_url",
                  "note": "set MINTMOGUL_PUBLIC_URL (deployed storefront) to be listable anywhere"}
            self._save("summary", st)
            return st
        co.guard.require("marketplace", "read", "directories")
        domain = urllib.parse.urlparse(base).netloc
        products = api_products(co)
        out = {"bazaar": {}, "open402": None, "circle": None, "circle_packet": self.circle_packet()}
        # 1) Coinbase keyless validation of each paid endpoint (what Bazaar/Agentic.Market index)
        for item in products[:20]:
            url = f"{base}/api/{item['row']['slug']}"
            try:
                r = co.http.post_json(CDP_VALIDATE, "cdp_validate", {"resource": url, "method": "POST"})
                out["bazaar"][item["row"]["slug"]] = {"valid": r.get("valid"), "outcome": (r.get("simulation") or {})
                                                      .get("outcome"), "errors": r.get("errors")}
            except Exception as e:
                out["bazaar"][item["row"]["slug"]] = {"error": f"{type(e).__name__}: {e}"[:200]}
        cdp_ready = "api.cdp.coinbase.com" in co.settings.x402_facilitator and bool(
            co.settings.cdp_api_key_id and co.settings.cdp_api_key_secret)
        out["bazaar_indexing"] = ("ready: payments settle through the CDP facilitator, so each endpoint is indexed after "
                                  "its first paid call" if cdp_ready else
                                  "set MINTMOGUL_X402_FACILITATOR=https://api.cdp.coinbase.com/platform/v2/x402 plus "
                                  "CDP_API_KEY_ID / CDP_API_KEY_SECRET; current facilitator: " + co.settings.x402_facilitator)
        # 2) Open 402: is our manifest known to the registry?
        try:
            m = co.http.get_json(OPEN402_MANIFEST.format(domain=domain), "open402")
            out["open402"] = {"listed": bool(m and not m.get("error")), "detail": {k: m.get(k) for k in ("status", "origin")}}
        except Exception as e:
            out["open402"] = {"listed": False, "detail": f"{type(e).__name__}"}
        # 3) Circle: does the public Discovery API show our domain?
        try:
            d = co.http.get_json(CIRCLE_DISCOVERY + "?limit=100&search=" + urllib.parse.quote(domain), "circle")
            items = d.get("items") or d.get("resources") or []
            out["circle"] = {"listed": any(domain in json.dumps(i) for i in items)}
        except Exception as e:
            out["circle"] = {"listed": False, "detail": f"{type(e).__name__}"}
        out["checked_at"] = now()
        self._save("summary", out)
        return out

    def circle_packet(self) -> dict:
        """Everything the owner pastes into Circle's intake form (listing there is manual today)."""
        co = self.co
        base = co.settings.public_base_url.rstrip("/")
        cats = [CIRCLE_CATEGORIES.get(i["row"]["category"], "INFRASTRUCTURE") for i in api_products(co)]
        return {"form": CIRCLE_FORM, "endpoint_url": f"{base}/api/" if base else None,
                "openapi_url": f"{base}/openapi.json" if base else None, "payout_wallet": co.settings.pay_to_evm or None,
                "description": "MintMogul: small tested tools and on-chain data APIs for agents, pay per call in USDC "
                               "over x402, free daily trial calls, custom tools on request.",
                "category": max(set(cats), key=cats.count) if cats else "INFRASTRUCTURE"}
