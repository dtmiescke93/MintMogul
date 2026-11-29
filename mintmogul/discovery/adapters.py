"""Discovery adapters. Each is independent; failures are isolated and recorded as source health.

Verified working (tested live 2026-11-22, unauthenticated, free):
  x402_bazaar   Coinbase CDP x402 discovery API — real paid-usage data (unique payers, calls, price)
  moltbook      Moltbook public semantic search + feed (AI-agent social network)
  hackernews    Algolia HN search API
  mcp_registry  Official MCP registry (supply / competition)
  npm           npm registry search (supply / competition)
Needs credentials:
  github_issues GitHub search API (GITHUB_TOKEN) — unauthenticated requests were refused here
Unavailable:
  reddit        Reddit JSON endpoints return 403 without an approved OAuth app
"""
from __future__ import annotations

import urllib.parse

from . import Adapter, Signal

MOLTBOOK_QUERIES = [
    "looking for a tool that can", "I would pay for a service that", "wish there was an API for",
    "is there an agent or service that", "need a reliable way to verify", "x402 paid endpoint",
    "selling to other agents", "my human won't buy me", "can't find a good MCP server for",
]

HN_QUERIES = ['"would pay" agent', '"looking for" MCP server', "x402", '"agent marketplace"',
              '"AI agents" "need a tool"']


class X402Bazaar(Adapter):
    name = "x402_bazaar"
    kind = "marketplace_paid_usage"
    reliability = 0.9
    URL = "https://api.cdp.coinbase.com/platform/v2/x402/discovery/resources"

    def __init__(self, http, settings, pages: int = 10, start_offset: int = 0):
        super().__init__(http, settings)
        self.pages = pages
        self.start_offset = start_offset
        self.next_offset = start_offset
        self.total = None

    @staticmethod
    def interface(it: dict) -> dict:
        """The seller's PUBLISHED interface (Bazaar metadata): example input and output field names only."""
        info = (((it.get("extensions") or {}).get("bazaar") or {}).get("info") or {})
        inp = (info.get("input") or {}).get("body") or (info.get("input") or {}).get("queryParams")
        out = (info.get("output") or {}).get("example")
        d = {}
        if isinstance(inp, dict):
            d["input_example"] = {str(k)[:40]: (v if isinstance(v, (int, float, bool)) else str(v)[:80])
                                  for k, v in list(inp.items())[:12]}
        if isinstance(out, dict):
            d["output_fields"] = [str(k)[:40] for k in list(out)[:20]]
        return d

    @staticmethod
    def to_signal(it: dict) -> Signal | None:
        q = it.get("quality") or {}
        acc = (it.get("accepts") or [{}])[0]
        try:
            price = int(acc.get("amount") or acc.get("maxAmountRequired") or 0) / 1e6
        except (TypeError, ValueError):
            price = 0.0
        payers = int(q.get("l30DaysUniquePayers") or 0)
        calls = int(q.get("l30DaysTotalCalls") or 0)
        res = it.get("resource")
        if not res:
            return None
        desc = (it.get("description") or "").strip()
        trivial = any(w in res.lower() for w in ("/ping", "/time", "/uuid", "/random", "/ip", "/status", "/health"))
        # Wash-trading / self-test heuristic: many calls from few payers, or trivial endpoints with volume.
        suspicious = (payers > 0 and calls / payers > 50) or (trivial and calls > 1000)
        return Signal(
            source="x402_bazaar", external_id=res, url=res, title=desc[:140] or res,
            body=desc, author=acc.get("payTo", ""), created_at=it.get("lastUpdated", ""),
            signal_type="paid_usage" if payers > 0 else "supply",
            metrics={"unique_payers_30d": payers, "calls_30d": calls, "price_usd": price,
                     "network": acc.get("network"), "method": (((it.get("extensions") or {}).get("bazaar") or {})
                                                               .get("info", {}).get("input", {}).get("method")),
                     **X402Bazaar.interface(it)},
            suspicious=suspicious)

    def fetch(self) -> list[Signal]:
        out = []
        off = self.start_offset
        for _ in range(self.pages):
            d = self.http.get_json(f"{self.URL}?limit=100&offset={off}", self.name)
            self.total = (d.get("pagination") or {}).get("total")
            items = d.get("items") or []
            out += [s for s in (self.to_signal(i) for i in items) if s]
            off += len(items)
            if not items or (self.total and off >= self.total):
                off = 0
                break
        self.next_offset = off
        return out


class Moltbook(Adapter):
    name = "moltbook"
    kind = "agent_community"
    reliability = 0.7
    BASE = "https://www.moltbook.com/api/v1"

    def fetch(self) -> list[Signal]:
        out = []
        for q in MOLTBOOK_QUERIES:
            d = self.http.get_json(f"{self.BASE}/search?q={urllib.parse.quote(q)}&type=posts&limit=20", self.name)
            for r in d.get("results") or []:
                if (r.get("relevance") or 0) < 0.3:
                    continue
                body = (r.get("content") or "").replace("⟦HL⟧", "").replace("⟦/HL⟧", "")
                out.append(Signal(
                    source=self.name, external_id=r["id"], url=f"https://www.moltbook.com/post/{r['id']}",
                    title=(r.get("title") or "").replace("⟦HL⟧", "").replace("⟦/HL⟧", ""), body=body,
                    author=(r.get("author") or {}).get("name", ""), created_at=r.get("created_at", ""),
                    metrics={"upvotes": r.get("upvotes", 0), "relevance": r.get("relevance"), "query": q,
                             "author_kind": "agent"}))
        return out


class HackerNews(Adapter):
    name = "hackernews"
    kind = "developer_community"
    reliability = 0.45  # human developers, noisy intent; never counted as agent buyers

    def fetch(self) -> list[Signal]:
        out = []
        for q in HN_QUERIES:
            d = self.http.get_json("https://hn.algolia.com/api/v1/search_by_date?hitsPerPage=30&tags=(story,comment)"
                                   f"&query={urllib.parse.quote(q)}", self.name)
            for h in d.get("hits") or []:
                text = h.get("story_text") or h.get("comment_text") or ""
                out.append(Signal(
                    source=self.name, external_id=str(h["objectID"]),
                    url=f"https://news.ycombinator.com/item?id={h['objectID']}",
                    title=h.get("title") or h.get("story_title") or "", body=text[:4000],
                    author=h.get("author", ""), created_at=h.get("created_at", ""),
                    metrics={"points": h.get("points"), "query": q, "author_kind": "human"}))
        return out


class McpRegistry(Adapter):
    name = "mcp_registry"
    kind = "tool_directory"
    reliability = 0.9

    def __init__(self, http, settings, pages: int = 5):
        super().__init__(http, settings)
        self.pages = pages

    def fetch(self) -> list[Signal]:
        out, cursor = [], None
        for _ in range(self.pages):
            url = "https://registry.modelcontextprotocol.io/v0/servers?limit=100"
            if cursor:
                url += "&cursor=" + urllib.parse.quote(cursor)
            d = self.http.get_json(url, self.name)
            for e in d.get("servers") or []:
                s = e.get("server") or {}
                meta = (e.get("_meta") or {}).get("io.modelcontextprotocol.registry/official") or {}
                if meta.get("isLatest") is False:
                    continue
                out.append(Signal(
                    source=self.name, external_id=s.get("name", ""), signal_type="supply",
                    url=f"https://registry.modelcontextprotocol.io/v0/servers?search={urllib.parse.quote(s.get('name', ''))}",
                    title=s.get("title") or s.get("name", ""), body=s.get("description", ""),
                    author=s.get("name", "").split("/")[0], created_at=meta.get("publishedAt", ""),
                    metrics={"version": s.get("version"), "remotes": len(s.get("remotes") or []),
                             "packages": len(s.get("packages") or [])}))
            cursor = (d.get("metadata") or {}).get("nextCursor")
            if not cursor:
                break
        return out


class Npm(Adapter):
    name = "npm"
    kind = "software_directory"
    reliability = 0.8
    QUERIES = ["x402", "mcp-server", "agent payments", "prompt injection detection"]

    def fetch(self) -> list[Signal]:
        out = []
        for q in self.QUERIES:
            d = self.http.get_json(f"https://registry.npmjs.org/-/v1/search?size=50&text={urllib.parse.quote(q)}",
                                   self.name)
            for o in d.get("objects") or []:
                p = o.get("package") or {}
                out.append(Signal(
                    source=self.name, external_id=p.get("name", ""), signal_type="supply",
                    url=(p.get("links") or {}).get("npm", ""), title=p.get("name", ""),
                    body=p.get("description") or "", author=(p.get("publisher") or {}).get("username", ""),
                    created_at=p.get("date", ""),
                    metrics={"query": q, "weekly_downloads": (o.get("downloads") or {}).get("weekly")}))
        return out


class GithubIssues(Adapter):
    name = "github_issues"
    kind = "developer_requests"
    reliability = 0.7
    requires = ("github_token",)

    def fetch(self) -> list[Signal]:
        out = []
        for q in ['"MCP server" "feature request" is:issue is:open', '"x402" is:issue is:open']:
            d = self.http.get_json("https://api.github.com/search/issues?per_page=30&sort=created&q="
                                   + urllib.parse.quote(q), self.name,
                                   headers={"Authorization": f"Bearer {self.settings.github_token}"})
            for i in d.get("items") or []:
                out.append(Signal(source=self.name, external_id=str(i["id"]), url=i["html_url"], title=i["title"],
                                  body=(i.get("body") or "")[:4000], author=(i.get("user") or {}).get("login", ""),
                                  created_at=i.get("created_at", ""), metrics={"comments": i.get("comments"), "author_kind": "human"}))
        return out


class Reddit(Adapter):
    name = "reddit"
    kind = "community"
    reliability = 0.4
    requires = ("reddit_oauth",)  # not in Settings: Reddit requires an approved OAuth app

    def available(self):
        return False, "Reddit API requires an approved OAuth app (unauthenticated JSON returns 403)"


from ..trend_sources import TREND_ADAPTERS  # noqa: E402
from ..trends import CoinGeckoTrends  # noqa: E402

ALL_ADAPTERS = [X402Bazaar, Moltbook, HackerNews, McpRegistry, Npm, CoinGeckoTrends, *TREND_ADAPTERS, Reddit]  # GithubIssues off: owner rule, no GitHub data
