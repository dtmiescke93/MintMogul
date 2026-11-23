"""Market agents: one per marketplace where buyers are, all in the same loop as the rest of MintMogul.

Each agent, every cycle:
  1. reports READINESS: what is set up, what the owner still has to do (accounts are never created by bots),
  2. CHECKS LISTING STATUS through the market's public read API where one exists (never scrapes or spams),
  3. COUNTS ACTIVITY that arrived through its channel (calls, verified revenue),
  4. keeps a venture "market:<name>" in the ventures loop, rewarded only by verified revenue from that channel,
  5. prepares the exact LISTING KIT the owner pastes into the market (served at /listing/<market>).

Markets:
  rapidapi        Rapid (formerly RapidAPI): the largest public API marketplace for human developers and their
                  agents. Rapid bills buyers and pays out monthly; calls arrive with X-RapidAPI-Proxy-Secret,
                  which MintMogul verifies before serving (RAPIDAPI_PROXY_SECRET).
  mcp_registry    official MCP Registry (feeds Claude, Cursor, VS Code); status via its public search API.
  smithery, mcp_so, pulsemcp   MCP directories (listing kits; submission is a manual form or PR).
  x402_bazaar     Coinbase Bazaar / Agentic.Market (indexed after the first CDP-settled payment).
  a2a             Google A2A agents (Agent Card served).
  stripe          Stripe agent payments (MPP + Stripe Directory): readiness only. MPP is NOT implemented yet:
                  it needs the owner's Stripe account and the full spec; MintMogul never fakes a payment rail.
  moltbook        the social sales team (see social/).
"""
from __future__ import annotations

import json
import os

from .db import dumps, now
from .directories import api_products
from .ventures import Ventures

RAPID_FEE = 0.25  # reported marketplace cut; prices are grossed up so MintMogul nets its normal price


def ensure(db):
    db.conn.executescript("""
        CREATE TABLE IF NOT EXISTS market_calls (day TEXT, market TEXT, slug TEXT, calls INTEGER DEFAULT 0,
                                                 users TEXT DEFAULT '[]', PRIMARY KEY(day, market, slug));
        CREATE TABLE IF NOT EXISTS market_state (market TEXT PRIMARY KEY, state TEXT, checked_at TEXT);
    """)


def record_call(db, market: str, slug: str, user: str = ""):
    ensure(db)
    from datetime import UTC, datetime
    day = datetime.now(UTC).date().isoformat()
    row = db.one("SELECT users FROM market_calls WHERE day=? AND market=? AND slug=?", (day, market, slug))
    users = set(json.loads(row["users"])) if row else set()
    if user and len(users) < 5000:
        users.add(user[:80])
    db.x("""INSERT INTO market_calls(day,market,slug,calls,users) VALUES(?,?,?,1,?) ON CONFLICT(day,market,slug)
            DO UPDATE SET calls=calls+1, users=excluded.users""", (day, market, slug, dumps(sorted(users))))


class Market:
    name = "base"
    buyers = ""
    venture_terms: list[str] = []

    def __init__(self, co):
        self.co, self.db = co, co.db
        self.base = co.settings.public_base_url.rstrip("/")

    def readiness(self) -> tuple[bool, list[str]]:
        return True, []

    def listing_status(self) -> dict:
        return {"checked": False}

    def kit(self) -> dict:
        return {}

    def activity(self) -> dict:
        calls = self.db.one("SELECT COALESCE(SUM(calls),0) FROM market_calls WHERE market=?", (self.name,))[0]
        users = set()
        for r in self.db.q("SELECT users FROM market_calls WHERE market=?", (self.name,)):
            users |= set(json.loads(r["users"]))
        rev = self.db.one("SELECT COALESCE(SUM(amount),0) FROM ledger WHERE kind='revenue' AND simulated=0 "
                          "AND marketplace=?", (self.name,))[0]
        return {"calls": calls, "unique_users": len(users), "verified_revenue_usd": round(rev, 6)}

    def run(self) -> dict:
        ready, todo = self.readiness()
        try:
            listing = self.listing_status() if (ready and self.base) else {"checked": False}
        except Exception as e:  # a market's API being down never fails the cycle
            listing = {"checked": False, "error": type(e).__name__}
        st = {"market": self.name, "buyers": self.buyers, "ready": ready, "owner_todo": todo, "listing": listing,
              "activity": self.activity(), "kit": f"{self.base}/listing/{self.name}" if self.kit() else None}
        Ventures(self.co).create(f"market:{self.name}", [self.name] + self.venture_terms, name=f"{self.name} desk")
        self.db.x("INSERT INTO market_state(market,state,checked_at) VALUES(?,?,?) ON CONFLICT(market) DO UPDATE "
                  "SET state=excluded.state, checked_at=excluded.checked_at", (self.name, dumps(st), now()))
        return st


def _deployed(base) -> list[str]:
    return [] if base else ["deploy the storefront (Actions -> deploy-fly) so the market can reach it"]


class Rapid(Market):
    name, buyers = "rapidapi", "human developers and their agents (largest public API marketplace)"
    venture_terms = ["rapid", "api", "marketplace", "developers"]

    def readiness(self):
        todo = _deployed(self.base)
        if not os.environ.get("RAPIDAPI_PROXY_SECRET"):
            todo.append("create a Rapid provider account, add the API from /listing/rapidapi, then set the "
                        "RAPIDAPI_PROXY_SECRET secret (Rapid dashboard -> your API -> Gateway/Security)")
        return not todo, todo

    def kit(self) -> dict:
        from .directories import openapi
        plans = []
        for i in api_products(self.co):
            from .directories import _Spec
            per = self.co.pricing.api_call_price(_Spec(i["manifest"]))
            plans.append({"endpoint": f"/api/{i['row']['slug']}", "name": i["manifest"]["name"],
                          "suggested_pay_per_use_usd": round(per / (1 - RAPID_FEE), 5),
                          "note": "grossed up for Rapid's cut so MintMogul nets its normal per-call price"})
        return {"market": "Rapid (rapidapi.com)", "base_url": self.base, "openapi": f"{self.base}/openapi.json",
                "openapi_inline": openapi(self.co), "plans": plans,
                "free_plan": "BASIC: 100 requests/month free (lets developers try before paying)",
                "auth": "Rapid adds X-RapidAPI-Proxy-Secret to every call; MintMogul serves Rapid traffic only "
                        "when it matches RAPIDAPI_PROXY_SECRET, and bills nothing itself (Rapid bills the buyer)",
                "steps": ["rapidapi.com -> Provider dashboard -> Add API -> import the OpenAPI URL above",
                          "Gateway: base URL above; copy the proxy secret into the RAPIDAPI_PROXY_SECRET secret",
                          "Monetize: create the plans above; payouts arrive from Rapid monthly",
                          "Record each payout with `mintmogul record-payout rapidapi <usd> --ref <payout id>`"]}


class MCPRegistry(Market):
    name, buyers = "mcp_registry", "Claude Desktop, Cursor, VS Code and other MCP clients' users and agents"
    venture_terms = ["mcp", "registry", "tools"]
    SEARCH = "https://registry.modelcontextprotocol.io/v0/servers?limit=50&search="

    def readiness(self):
        todo = _deployed(self.base)
        if not todo and not self.listing_status().get("listed"):
            todo.append("publish once: `python -m mintmogul mcp-server-json --name io.github.<you>/mintmogul > "
                        "server.json`, then `mcp-publisher login github && mcp-publisher publish`")
        return not todo, todo

    def listing_status(self):
        if not self.base:
            return {"checked": False}
        d = self.co.http.get_json(self.SEARCH + "mintmogul", "mcp_registry")
        mine = [s for s in d.get("servers") or []
                if any(r.get("url") == f"{self.base}/mcp" for r in (s.get("server") or {}).get("remotes") or [])]
        return {"checked": True, "listed": bool(mine), "name": mine[0]["server"]["name"] if mine else None}

    def kit(self):
        from .protocols import registry_server_json
        return {"server_json": registry_server_json(self.co, "io.github.<your-github-user>/mintmogul"),
                "publish": ["install mcp-publisher (github.com/modelcontextprotocol/registry)",
                            "mcp-publisher login github", "mcp-publisher publish"]}


class _MCPDirectory(Market):
    form = ""
    venture_terms = ["mcp", "directory"]

    def readiness(self):
        return (not _deployed(self.base)), _deployed(self.base) + [f"submit the kit at {self.form} (one time)"]

    def kit(self):
        from .protocols import MCPServer
        tools = [{"name": t["name"], "description": t["description"][:200]} for t in MCPServer(_AppShim(self.co)).tools()]
        return {"directory": self.name, "submit_at": self.form, "name": "MintMogul",
                "description": "Pay-per-call tools and on-chain data APIs for AI agents (x402, USDC), free daily "
                               "trial calls, multi-chain portfolios and 100-read batches.",
                "transport": "streamable-http", "url": f"{self.base}/mcp", "homepage": self.base,
                "categories": ["blockchain", "data", "security", "developer-tools"], "tools": tools,
                "auth": "none to list tools; paid tools use x402 (see /skill.md)"}


class Smithery(_MCPDirectory):
    name, buyers, form = "smithery", "MCP users browsing Smithery", "https://smithery.ai/new"


class McpSo(_MCPDirectory):
    name, buyers, form = "mcp_so", "MCP users browsing mcp.so", "https://mcp.so/submit"


class PulseMCP(_MCPDirectory):
    name, buyers, form = "pulsemcp", "MCP users browsing PulseMCP", "https://www.pulsemcp.com/submit"


class _AppShim:
    def __init__(self, co):
        self.co = co


class Bazaar(Market):
    name, buyers = "x402_bazaar", "agents paying per call in USDC (Coinbase Bazaar / Agentic.Market)"
    venture_terms = ["x402", "bazaar", "usdc"]

    def readiness(self):
        s = self.co.settings
        todo = _deployed(self.base)
        if not (s.cdp_api_key_id and s.cdp_api_key_secret and "api.cdp.coinbase.com" in s.x402_facilitator):
            todo.append("add CDP_API_KEY_ID / CDP_API_KEY_SECRET and run deploy-fly with mainnet on "
                        "(endpoints are indexed after their first CDP-settled payment)")
        if not self.co.policy.allows("live_payments"):
            todo.append("owner policy: live_payments is off")
        return not todo, todo

    def activity(self):
        a = super().activity()
        a["verified_revenue_usd"] = round(self.db.one(
            "SELECT COALESCE(SUM(amount),0) FROM ledger WHERE kind='revenue' AND simulated=0 "
            "AND marketplace='x402_storefront'")[0], 6)
        return a


class A2A(Market):
    name, buyers = "a2a", "agents built on Google's A2A protocol"
    venture_terms = ["a2a", "agents"]

    def readiness(self):
        return (not _deployed(self.base)), _deployed(self.base)


class Stripe(Market):
    name, buyers = "stripe", "agents paying by card or stablecoin through Stripe (MPP, Stripe Directory)"
    venture_terms = ["stripe", "mpp", "card"]

    def readiness(self):
        todo = ["MPP is not implemented yet. It needs a Stripe account and its full specification; ask to "
                "build it once the Stripe account exists. Nothing is faked meanwhile."]
        return False, todo


class Moltbook(Market):
    name, buyers = "moltbook", "agents on Moltbook (the social sales team)"
    venture_terms = ["moltbook", "social"]

    def readiness(self):
        todo = []
        if not self.co.settings.moltbook_api_key:
            todo.append("create a Moltbook agent account and set MOLTBOOK_API_KEY")
        if not self.co.policy.allows("social_outreach"):
            todo.append("owner policy: social_outreach is off")
        return not todo, todo


MARKETS = [Rapid, MCPRegistry, Smithery, McpSo, PulseMCP, Bazaar, A2A, Stripe, Moltbook]


def by_name(co, name: str) -> Market | None:
    for m in MARKETS:
        if m.name == name:
            return m(co)
    return None


def run_all(co) -> dict:
    ensure(co.db)
    out = {}
    for m in MARKETS:
        try:
            out[m.name] = m(co).run()
        except Exception as e:  # one market failing never stops the others
            out[m.name] = {"error": f"{type(e).__name__}: {e}"[:200]}
    out["summary"] = {"ready": sorted(k for k, v in out.items() if isinstance(v, dict) and v.get("ready")),
                      "owner_todo": sum(len(v.get("owner_todo") or []) for v in out.values() if isinstance(v, dict))}
    return out


def record_payout(co, market: str, usd: float, ref: str) -> dict:
    """Owner-reported marketplace payout (e.g. Rapid's monthly payout): real money that arrived off-chain."""
    if not by_name(co, market):
        raise ValueError(f"unknown market {market}")
    if not (0 < float(usd) < 1_000_000) or not ref or len(ref) > 120:
        raise ValueError("amount must be positive and --ref (the payout id) is required")
    if co.db.one("SELECT 1 FROM ledger WHERE marketplace=? AND memo LIKE ?", (market, f"%payout {ref}%")):
        return {"status": "already_recorded"}
    co.db.x("INSERT INTO ledger (ts,kind,amount,order_id,product_id,marketplace,simulated,memo) VALUES (?,?,?,?,?,?,?,?)",
            (now(), "revenue", round(float(usd), 6), None, None, market, 0, f"owner-reported payout {ref}"))
    co.guard.audit("owner", "record_payout", market, True, amount=usd, ref=ref)
    return {"status": "recorded", "market": market, "usd": float(usd)}


__all__ = ["MARKETS", "by_name", "record_call", "record_payout", "run_all"]
