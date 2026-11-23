"""Rival Lab: scan what already sells, then beat it on facts. Rinse and repeat every cycle.

1. SCAN    every x402 Bazaar resource MintMogul has indexed (rotating through the whole index across cycles),
           with its price, 30-day paying agents, calls and published interface (input example, output fields).
           Self-testing / wash volume is excluded.
2. RANK    by estimated monthly revenue (calls x price) and paying agents.
3. MATCH   each rival to MintMogul's catalog by what it does (demand terms).
4. ACT     covered  -> compare price and features; if the rival is cheaper, propose a price test.
           gap      -> file it as a build request built from the rival's PUBLIC interface description (the
                       composer builds on-chain reads immediately; anything else goes to the LLM builder or is
                       recorded as demand). Never copies anyone's code; capped per day.
5. EDGE    advantages are stated only when measurable: lower published price, more chains, batching, free
           trials, MCP access, published uptime, on-chain sales proof. No "100x" claim without a measurement.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from .db import dumps, now
from .directories import _Spec, api_products
from .text import injection_flags, sanitize

MAX_NEW_BUILDS_PER_DAY = 3
MAX_SANE_PRICE = 50.0
# words that appear in almost every listing and say nothing about what a service does
GENERIC = set("""usdc pay paid payment x402 api apis base agent agents data token tokens onchain chain chains
service services tool tools json call calls get fetch query search price prices wallet ai web real time""".split())
COMMON_EDGE = ["free daily trial calls (X-Agent-Id)", "MCP tool + A2A + plain HTTP", "an empty request returns a "
               "real example", "public 7-day uptime at /status.json", "sales verifiable on-chain at /proof/<slug>"]


def ensure(db):
    db.conn.executescript("""CREATE TABLE IF NOT EXISTS rivals (
        url TEXT PRIMARY KEY, title TEXT, seller TEXT, price_usd REAL, payers_30d INTEGER, calls_30d INTEGER,
        est_monthly_usd REAL, terms TEXT, interface TEXT, status TEXT, our_slug TEXT, our_price_usd REAL,
        edge TEXT, request_id INTEGER, first_seen TEXT, updated_at TEXT)""")


class RivalLab:
    role = "learning"

    def __init__(self, co):
        self.co, self.db = co, co.db
        ensure(co.db)

    # ---------------- scan + rank ----------------
    def scan(self, limit: int = 500) -> list[dict]:
        rows = []
        for r in self.db.q("""SELECT url, title, body, author, metrics, terms FROM signals WHERE source='x402_bazaar'
                              AND suspicious=0 AND signal_type='paid_usage'"""):
            m = json.loads(r["metrics"] or "{}")
            price, calls, payers = float(m.get("price_usd") or 0), int(m.get("calls_30d") or 0), int(m.get("unique_payers_30d") or 0)
            if payers < 2 or not 0 < price <= MAX_SANE_PRICE or injection_flags(f"{r['title']} {r['body']}"):
                # >$50/call is almost always a non-USDC asset or a "maximum" amount, not a real price
                continue
            rows.append({"url": r["url"], "title": sanitize(r["title"] or "", 140), "seller": r["author"] or "",
                         "price_usd": price, "payers_30d": payers, "calls_30d": calls,
                         "est_monthly_usd": round(calls * price, 2), "terms": json.loads(r["terms"] or "[]"),
                         "interface": {k: m.get(k) for k in ("method", "input_example", "output_fields") if m.get(k)}})
        rows.sort(key=lambda x: (-x["est_monthly_usd"], -x["payers_30d"]))
        return rows[:limit]

    # ---------------- match ----------------
    def _ours(self):
        out = []
        for i in api_products(self.co):
            m = i["manifest"]
            out.append({"slug": i["row"]["slug"], "terms": set(m.get("demand_terms") or []), "manifest": m,
                        "price": self.co.pricing.api_call_price(_Spec(m))})
        return out

    @staticmethod
    def match(rival_terms, ours) -> dict | None:
        t = set(rival_terms) - GENERIC
        best = max(ours, key=lambda o: len(t & (o["terms"] - GENERIC)), default=None)
        if not best:
            return None
        k = len(t & (best["terms"] - GENERIC))
        return {**best, "confidence": "covered" if k >= 3 else "similar"} if k >= 2 else None

    def edge(self, rival: dict, ours: dict) -> list[str]:
        e = []
        if ours["price"] < rival["price_usd"]:
            e.append(f"{round((1 - ours['price'] / rival['price_usd']) * 100)}% cheaper per call "
                     f"(${ours['price']} vs ${rival['price_usd']} published"
                     + (", similar service, not verified equivalent)" if ours.get("confidence") == "similar" else ")"))
        e += list(ours["manifest"].get("claims") or [])[:3]
        from .revenue import Stats
        st = Stats(self.db).summary().get(ours["slug"], {})
        if st.get("availability_7d") is not None and st["availability_7d"] >= 0.99 and (st.get("calls_7d") or 0) >= 20:
            e.append(f"{st['availability_7d'] * 100:.1f}% measured uptime over 7 days")
        return e + COMMON_EDGE

    # ---------------- act ----------------
    def run(self) -> dict:
        from .autobuild import CustomRequests
        ours = self._ours()
        since = (datetime.now(UTC) - timedelta(days=1)).isoformat()
        filed_today = self.db.one("SELECT COUNT(*) FROM rivals WHERE request_id IS NOT NULL AND updated_at>=?",
                                  (since,))[0]
        counts = {"covered": 0, "we_are_cheaper": 0, "price_gap": 0, "gap_filed": 0, "gap_waiting": 0}
        for r in self.scan():
            prev = self.db.one("SELECT * FROM rivals WHERE url=?", (r["url"],))
            mine = self.match(r["terms"], ours)
            status, slug, price, edge, rid = "gap", None, None, [], prev["request_id"] if prev else None
            if mine:
                slug, price, edge = mine["slug"], mine["price"], self.edge(r, mine)
                # "similar" = keyword overlap only; never treated as proven equivalence (no price war on it)
                status = f"{mine['confidence']}_{'cheaper' if price < r['price_usd'] else 'pricier'}"
                counts["covered"] += 1
                counts["we_are_cheaper" if price < r["price_usd"] else "price_gap"] += 1
            elif rid is None and filed_today < MAX_NEW_BUILDS_PER_DAY:
                need = (f"An API agents already pay for ({r['payers_30d']} paying agents in 30 days at "
                        f"${r['price_usd']}/call): {r['title']}. "
                        + (f"Interface: {json.dumps(r['interface'])[:400]}. " if r["interface"] else "")
                        + "Build a cheaper, reliable version; do not copy anyone's code.")
                try:
                    st = CustomRequests(self.co).submit("rival-lab", need)
                    rid, filed_today = st["id"], filed_today + 1
                    status = f"gap_{st['status']}"
                    counts["gap_filed"] += 1
                except ValueError:
                    status = "gap_unclear"
            else:
                counts["gap_waiting"] += 1
                status = prev["status"] if prev else "gap_queued_next_cycle"
            self.db.x("""INSERT INTO rivals (url,title,seller,price_usd,payers_30d,calls_30d,est_monthly_usd,terms,
                         interface,status,our_slug,our_price_usd,edge,request_id,first_seen,updated_at)
                         VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(url) DO UPDATE SET
                         price_usd=excluded.price_usd, payers_30d=excluded.payers_30d, calls_30d=excluded.calls_30d,
                         est_monthly_usd=excluded.est_monthly_usd, status=excluded.status, our_slug=excluded.our_slug,
                         our_price_usd=excluded.our_price_usd, edge=excluded.edge,
                         request_id=COALESCE(rivals.request_id, excluded.request_id), updated_at=excluded.updated_at""",
                      (r["url"], r["title"], r["seller"], r["price_usd"], r["payers_30d"], r["calls_30d"],
                       r["est_monthly_usd"], dumps(r["terms"][:20]), dumps(r["interface"]), status, slug, price,
                       dumps(edge), rid, now(), now()))
        return {**counts, "top": self.top(5), "market_monthly_usd_tracked": round(self.db.one(
            "SELECT COALESCE(SUM(est_monthly_usd),0) FROM rivals")[0], 2)}

    def top(self, n: int = 20) -> list[dict]:
        return [dict(r) | {"edge": json.loads(r["edge"] or "[]")} for r in self.db.q(
            "SELECT url, title, price_usd, payers_30d, est_monthly_usd, status, our_slug, our_price_usd, edge "
            "FROM rivals ORDER BY est_monthly_usd DESC LIMIT ?", (n,))]

    def price_gaps(self) -> list[dict]:
        """Covered rivals that are cheaper than us: Strategist price-test candidates."""
        return [dict(r) for r in self.db.q(
            "SELECT our_slug, MIN(price_usd) rival_price, MAX(payers_30d) payers FROM rivals "
            "WHERE status='covered_pricier' GROUP BY our_slug")]
