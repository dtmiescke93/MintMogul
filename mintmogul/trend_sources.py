"""Every free, public, keyless trend source MintMogul can lawfully read: one request per source per cycle.

Each source is an independent discovery adapter (own health and reliability, failures isolated). Items become
`trend` signals: market and cultural momentum, never purchase intent. `trend_radar()` finds themes that several
INDEPENDENT sources agree on, which is the strongest trend evidence there is.

Live-verified 2026-11-22 (HTTP 200, no key). Not usable: Reddit (403 without OAuth), OpenSea (API key),
Magic Eden popular (empty), Reservoir (offline), Bluesky authenticated endpoint (401; the public one is used).
RSS feeds are parsed with a regex for <title>/<link>, never a full XML parser, so hostile XML can't do harm.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from datetime import UTC, datetime, timedelta

from .discovery import Adapter, Signal
from .text import terms

# Common words that trend everywhere and mean nothing on their own.
GENERIC = set("""change show list back file context loop build model image chain collection first last best good great
time year years week today people world thing things work works working make makes made using used user users data
code test tests help need want like just more most much many some other every year video photo post posts news day
days game games play live life love home free full real right left high part case point open close start end run
runs running based new old big small long short line lines level type types value values number numbers page pages
version update updates feature features release review reviews issue issues error errors question answer guide""".split())
TITLE = re.compile(r"<title>(?:<!\[CDATA\[)?([^<\]]{2,200})", re.I)


ITEM = re.compile(r"<(item|entry)\b[\s\S]{0,20000}?</\1>", re.I)


def _rss_titles(raw: str) -> list[str]:
    """Titles of <item>/<entry> elements only (never the feed's own title)."""
    out = []
    for m in ITEM.finditer(raw or ""):
        t = TITLE.search(m.group(0))
        if t:
            out.append(t.group(1).strip())
    return out


# name, kind, url, format, extractor(data) -> list[(id, title, body, metrics)]
SOURCES = [
    ("dexscreener_boosts", "crypto_tokens", "https://api.dexscreener.com/token-boosts/top/v1", "json",
     lambda d: [(x.get("tokenAddress", ""), (x.get("description") or "")[:140], x.get("chainId", ""),
                 {"boost": x.get("totalAmount"), "chain": x.get("chainId")}) for x in d[:30]]),
    ("coinpaprika_tickers", "crypto_market", "https://api.coinpaprika.com/v1/tickers?limit=100", "json",
     lambda d: [(x["id"], x["name"], x.get("symbol", ""), {"rank": x.get("rank"), "chg_24h": ((x.get("quotes") or {})
                 .get("USD") or {}).get("percent_change_24h")}) for x in sorted(d, key=lambda x: -abs(
                 ((x.get("quotes") or {}).get("USD") or {}).get("percent_change_24h") or 0))[:20]]),
    ("sketchfab_staffpicks", "3d_art", "https://api.sketchfab.com/v3/models?sort_by=-publishedAt&staffpicked=true&count=24",
     "json", lambda d: [(x["uid"], x.get("name", ""), " ".join(t.get("name", "") for t in x.get("tags", [])[:10]),
                         {"likes": x.get("likeCount"), "views": x.get("viewCount")}) for x in d.get("results", [])]),
    ("polyhaven_models", "3d_assets", "https://api.polyhaven.com/assets?type=models", "json",
     lambda d: [(k, v.get("name", k), " ".join((v.get("tags") or [])[:8] + (v.get("categories") or [])[:4]),
                 {"downloads": v.get("download_count")}) for k, v in sorted(d.items(), key=lambda kv: -(kv[1].get(
                     "date_published") or 0))[:30]]),
    ("huggingface_models", "ai_models", "https://huggingface.co/api/models?sort=trendingScore&limit=30", "json",
     lambda d: [(x["id"], x["id"].split("/")[-1].replace("-", " "), x.get("pipeline_tag") or "",
                 {"trending": x.get("trendingScore"), "likes": x.get("likes")}) for x in d]),
    ("huggingface_spaces", "ai_apps", "https://huggingface.co/api/spaces?sort=trendingScore&limit=30", "json",
     lambda d: [(x["id"], x["id"].split("/")[-1].replace("-", " "), " ".join(x.get("tags") or [])[:200],
                 {"trending": x.get("trendingScore"), "likes": x.get("likes")}) for x in d]),
    ("hn_frontpage", "tech_news", "https://hn.algolia.com/api/v1/search?tags=front_page&hitsPerPage=30", "json",
     lambda d: [(x["objectID"], x.get("title") or "", x.get("url") or "", {"points": x.get("points")})
                for x in d.get("hits", [])]),
    ("devto_top", "dev_articles", "https://dev.to/api/articles?top=7&per_page=30", "json",
     lambda d: [(str(x["id"]), x.get("title", ""), " ".join(x.get("tag_list") or []),
                 {"reactions": x.get("public_reactions_count")}) for x in d]),
    ("stackoverflow_hot", "dev_questions", "https://api.stackexchange.com/2.3/questions?order=desc&sort=hot&site=stackoverflow&pagesize=30",
     "json", lambda d: [(str(x["question_id"]), x.get("title", ""), " ".join(x.get("tags") or []),
                         {"score": x.get("score")}) for x in d.get("items", [])]),
    ("npm_mcp", "agent_tools", "https://registry.npmjs.org/-/v1/search?text=keywords:mcp&popularity=1.0&size=30", "json",
     lambda d: [(o["package"]["name"], o["package"]["name"], o["package"].get("description") or "",
                 {"weekly": (o.get("downloads") or {}).get("weekly")}) for o in d.get("objects", [])]),
    ("mastodon_tags", "social", "https://mastodon.social/api/v1/trends/tags?limit=20", "json",
     lambda d: [(x["name"], x["name"], "", {"uses": sum(int(h.get("uses", 0)) for h in x.get("history", [])[:2])})
                for x in d]),
    ("mastodon_links", "social_news", "https://mastodon.social/api/v1/trends/links?limit=20", "json",
     lambda d: [(x.get("url", ""), x.get("title", ""), (x.get("description") or "")[:300], {}) for x in d]),
    ("bluesky_topics", "social", "https://public.api.bsky.app/xrpc/app.bsky.unspecced.getTrendingTopics", "json",
     lambda d: [(x.get("topic", ""), x.get("topic", ""), x.get("description") or "", {})
                for x in (d.get("topics") or []) + (d.get("suggested") or [])][:30]),
    ("lemmy_hot", "social", "https://lemmy.world/api/v3/post/list?sort=Hot&limit=30", "json",
     lambda d: [(str(p["post"]["id"]), p["post"].get("name", ""), (p.get("community") or {}).get("name", ""),
                 {"score": (p.get("counts") or {}).get("score")}) for p in d.get("posts", [])]),
    ("wikipedia_top", "public_interest", None, "json",
     lambda d: [(a["article"], a["article"].replace("_", " "), "", {"views": a.get("views")})
                for a in ((d.get("items") or [{}])[0].get("articles") or [])[2:40]]),
    ("google_trends_us", "public_interest", "https://trends.google.com/trending/rss?geo=US", "rss",
     lambda raw: [(t, t, "", {}) for t in _rss_titles(raw)[:30]]),
    ("producthunt", "products", "https://www.producthunt.com/feed", "rss",
     lambda raw: [(t, t, "", {}) for t in _rss_titles(raw)[:30]]),
    ("deezer_chart", "music", "https://api.deezer.com/chart", "json",
     lambda d: [(str(x["id"]), x.get("title", ""), (x.get("artist") or {}).get("name", ""), {"rank": x.get("position")})
                for x in (d.get("tracks") or {}).get("data", [])[:20]]),
]


def _wikipedia_url() -> str:
    day = datetime.now(UTC) - timedelta(days=2)  # pageview rollups lag ~1 day
    return f"https://wikimedia.org/api/rest_v1/metrics/pageviews/top/en.wikipedia/all-access/{day:%Y/%m/%d}"


def make_adapter(name: str, kind: str, url: str | None, fmt: str, extract):
    class _TrendSource(Adapter):
        reliability = 0.6

        def fetch(self) -> list[Signal]:
            u = url or _wikipedia_url()
            if fmt == "rss":
                _, _, raw = self.http.request("GET", u, self.name, headers={"Accept": "application/rss+xml, */*"})
                data = raw.decode("utf-8", "replace")
            else:
                data = self.http.get_json(u, self.name)
            out = []
            for i, (ext_id, title, body, metrics) in enumerate(extract(data)):
                if not title:
                    continue
                out.append(Signal(self.name, f"{datetime.now(UTC):%Y%m%d}:{ext_id}"[:200], u, str(title)[:200],
                                  str(body)[:1000], author=self.name, signal_type="trend",
                                  metrics={"kind": kind, "rank": i + 1, **{k: v for k, v in metrics.items() if v is not None}}))
            return out
    _TrendSource.name, _TrendSource.kind = name, kind
    _TrendSource.__name__ = f"Trend_{name}"
    return _TrendSource


TREND_ADAPTERS = [make_adapter(*s) for s in SOURCES]


def trend_radar(db, days: int = 3, min_sources: int = 2, limit: int = 25) -> list[dict]:
    """Themes trending on several INDEPENDENT sources at once (cross-source agreement)."""
    since = (datetime.now(UTC) - timedelta(days=days)).isoformat()
    by_term: dict[str, set] = {}
    hits = Counter()
    for r in db.q("SELECT source, title, body FROM signals WHERE signal_type='trend' AND fetched_at>=?", (since,)):
        for t in set(terms(f"{r['title']} {r['body']}", 8)):
            if len(t) < 4 or t.isdigit() or t in GENERIC:
                continue
            by_term.setdefault(t, set()).add(r["source"])
            hits[t] += 1
    out = [{"term": t, "sources": sorted(s), "n_sources": len(s), "mentions": hits[t]}
           for t, s in by_term.items() if len(s) >= min_sources]
    return sorted(out, key=lambda x: (-x["n_sources"], -x["mentions"]))[:limit]


def export(db) -> str:
    return json.dumps(trend_radar(db), indent=2)
