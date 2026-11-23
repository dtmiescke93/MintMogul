"""Ventures: self-replicating sales units driven by a reward loop, with goal ladders and verifiable pitches.

A venture is a sales unit that owns one "space" (a product category, a demand theme, the broker, or bounties).
It is rewarded only for REAL money: verified, on-chain, non-self-paid profit attributed to its space.

Reward loop (reinforcement, not a metaphor the agents can act out):
  * reward    every verified $ of profit in a venture's space adds `boost` (1 per $0.01) and raises momentum.
  * momentum  multiplies the venture's priority: its experiments sort first in the Strategist, its space is
              favoured by the composer and sales team. Momentum is capped, and decays 20% every cycle without
              a sale, so a venture must keep earning to stay strong.
  * hunger    rises every cycle without a sale. A hungry venture explores harder: it proposes new experiments
              in adjacent spaces (best untouched opportunities) instead of repeating what failed.
  * goals     cumulative verified revenue ladder: $1k, $2.5k, $5k, $10k, then x2.5 / x2 alternately.
  * cloning   each goal a venture reaches spawns a child venture in the best space nobody covers yet, with the
              same goals and rules (capped by policy `ventures_max`). Clones are internal sales units, never new
              social accounts: they share MintMogul's one Moltbook identity, rate limits and the $0 lock.

Honesty rules that make pitches believable to other agents (and keep MintMogul legal):
  * Every number in a pitch comes from the ledger, payments table or uptime stats, and links to /proof/<slug>,
    where any agent can check recent sales by their on-chain transaction hashes.
  * Demand surge pricing is driven by measured paid demand only, capped at 1.5x, and the reason is stated in
    the `X-Price-Reason` header. MintMogul never claims "high demand" it cannot show.
"""
from __future__ import annotations

import json
import math
from datetime import UTC, datetime, timedelta

from .analytics import own_addresses
from .db import dumps, now
from .text import terms

MOMENTUM_CAP = 10.0
DECAY = 0.8
SURGE_CAP = 1.5


def goal_ladder(n: int) -> list[float]:
    g = [1000.0, 2500.0, 5000.0, 10000.0]
    while len(g) < n:
        g.append(g[-1] * (2.5 if len(g) % 2 == 0 else 2.0))
    return g[:n]


def ensure(db):
    db.conn.executescript("""
        CREATE TABLE IF NOT EXISTS ventures (
            id INTEGER PRIMARY KEY, name TEXT, space TEXT UNIQUE, terms TEXT, parent_id INTEGER, status TEXT,
            boost REAL DEFAULT 0, momentum REAL DEFAULT 0, hunger INTEGER DEFAULT 0, revenue REAL DEFAULT 0,
            goal_index INTEGER DEFAULT 0, ledger_cursor INTEGER DEFAULT 0, created_at TEXT, last_sale_at TEXT);
        CREATE TABLE IF NOT EXISTS venture_events (
            id INTEGER PRIMARY KEY, venture_id INTEGER, ts TEXT, kind TEXT, detail TEXT);
    """)


def _real_sales(db, after_id: int = 0):
    """Real, verified, non-self-paid revenue rows with the product they belong to."""
    own = own_addresses()
    for r in db.q("""SELECT l.id, l.amount, l.marketplace, o.buyer_id, p.slug, p.category, p.manifest FROM ledger l
                     LEFT JOIN orders o ON o.id=l.order_id LEFT JOIN products p ON p.id=l.product_id
                     WHERE l.kind='revenue' AND l.simulated=0 AND l.id>? ORDER BY l.id""", (after_id,)):
        if str(r["buyer_id"] or "").lower() in own:
            continue
        yield r


class Ventures:
    def __init__(self, co):
        self.co, self.db = co, co.db
        ensure(co.db)
        self.max = int(co.policy.autonomy.get("ventures_max", 16))

    # ---------------- structure ----------------
    def _event(self, vid, kind, **detail):
        self.db.x("INSERT INTO venture_events (venture_id,ts,kind,detail) VALUES (?,?,?,?)", (vid, now(), kind, dumps(detail)))

    def create(self, space: str, terms_: list[str], parent_id: int | None = None, name: str | None = None) -> int | None:
        if self.db.one("SELECT COUNT(*) FROM ventures WHERE status='active'")[0] >= self.max:
            return None
        if self.db.one("SELECT 1 FROM ventures WHERE space=?", (space,)):
            return None
        cursor = self.db.one("SELECT COALESCE(MAX(id),0) FROM ledger")[0] if parent_id else 0
        vid = self.db.x("""INSERT INTO ventures (name,space,terms,parent_id,status,created_at,ledger_cursor)
                           VALUES (?,?,?,?,'active',?,?)""", (name or f"{space} desk", space, dumps(terms_[:20]),
                                                             parent_id, now(), cursor))
        self._event(vid, "created", space=space, parent=parent_id)
        return vid

    def seed(self) -> list[int]:
        """Start one venture per existing product category, plus the broker; more come only from cloning."""
        out = []
        for r in self.db.q("SELECT DISTINCT category FROM products WHERE status='validated'"):
            t = [r["category"]] + [x for x in r["category"].split("-") if len(x) > 2]
            v = self.create(r["category"], t)
            if v:
                out.append(v)
        v = self.create("broker", ["broker", "route", "partner", "referral"], name="broker desk")
        if v:
            out.append(v)
        return out

    def space_of(self, sale) -> str | None:
        if sale["marketplace"] == "broker":
            return "broker"
        if sale["marketplace"] and sale["marketplace"] not in ("x402_storefront", "paper") and self.db.one(
                "SELECT 1 FROM ventures WHERE space=? AND status='active'", (f"market:{sale['marketplace']}",)):
            return f"market:{sale['marketplace']}"  # e.g. a Rapid payout rewards the Rapid desk
        if sale["category"] and self.db.one("SELECT 1 FROM ventures WHERE space=? AND status='active'", (sale["category"],)):
            return sale["category"]
        st = set(json.loads(sale["manifest"] or "{}").get("demand_terms") or []) if sale["manifest"] else set()
        best, score = None, 0
        for v in self.db.q("SELECT space, terms FROM ventures WHERE status='active'"):
            s = len(st & set(json.loads(v["terms"])))
            if s > score:
                best, score = v["space"], s
        return best

    # ---------------- the reward loop ----------------
    def tick(self) -> dict:
        if not self.db.one("SELECT 1 FROM ventures"):
            self.seed()
        rewarded, cloned = [], []
        for v in self.db.q("SELECT * FROM ventures WHERE status='active' ORDER BY id"):
            earned, last_id = 0.0, v["ledger_cursor"]
            for s in _real_sales(self.db, v["ledger_cursor"]):
                last_id = max(last_id, s["id"])
                if self.space_of(s) == v["space"]:
                    earned += float(s["amount"])  # $0 running cost: revenue ~ profit
            if earned > 0:
                boost = round(earned * 100, 2)  # 1 boost per cent of verified profit
                mom = min(MOMENTUM_CAP, v["momentum"] + 1 + math.log1p(boost))
                self.db.x("""UPDATE ventures SET boost=boost+?, momentum=?, hunger=0, revenue=revenue+?, last_sale_at=?,
                             ledger_cursor=? WHERE id=?""", (boost, mom, earned, now(), last_id, v["id"]))
                self._event(v["id"], "reward", earned_usd=round(earned, 6), boost=boost, momentum=round(mom, 2))
                rewarded.append({"venture": v["space"], "earned_usd": round(earned, 6), "momentum": round(mom, 2)})
            else:
                self.db.x("UPDATE ventures SET momentum=momentum*?, hunger=hunger+1, ledger_cursor=? WHERE id=?",
                          (DECAY, last_id, v["id"]))
            cloned += self._check_goals(v["id"])
        return {"rewarded": rewarded, "cloned": cloned, "ventures": self.board()}

    def _check_goals(self, vid: int) -> list[dict]:
        out = []
        while True:
            v = self.db.one("SELECT * FROM ventures WHERE id=?", (vid,))
            goal = goal_ladder(v["goal_index"] + 1)[-1]
            if v["revenue"] < goal:
                return out
            self.db.x("UPDATE ventures SET goal_index=goal_index+1 WHERE id=?", (vid,))
            self._event(vid, "goal_reached", goal_usd=goal)
            space = self.next_space()
            child = self.create(space[0], space[1], parent_id=vid) if space else None
            out.append({"venture": v["space"], "goal_usd": goal, "clone": space[0] if child else None})

    def next_space(self) -> tuple[str, list[str]] | None:
        """Best opportunity no active venture covers (by score, paid payers first)."""
        covered = [set(json.loads(v["terms"])) | {v["space"]} for v in self.db.q("SELECT space, terms FROM ventures")]
        for o in self.db.q("SELECT * FROM opportunities ORDER BY paid_payers_30d DESC, score DESC LIMIT 50"):
            t = json.loads(o["terms"] or "[]")[:8]
            key = (o["category"] or "") if o["category"] and not any(o["category"] in c for c in covered) else None
            if key is None and t and not any(len(set(t[:3]) & c) >= 2 for c in covered):
                key = "-".join(t[:2])
            if key:
                return key, [key] + t
        return None

    # ---------------- what the rest of the company reads ----------------
    def weight_for(self, text_terms) -> float:
        """Priority multiplier for work in a venture's space: momentum for winners, curiosity for the hungry."""
        tt = set(text_terms or [])
        best = 1.0
        for v in self.db.q("SELECT * FROM ventures WHERE status='active'"):
            if len(tt & (set(json.loads(v["terms"])) | {v["space"]})) == 0:
                continue
            w = 1.0 + v["momentum"] + (0.5 if v["hunger"] >= 6 else 0.0)  # starving ventures explore harder
            best = max(best, w)
        return best

    def board(self) -> list[dict]:
        out = []
        for v in self.db.q("SELECT * FROM ventures ORDER BY momentum DESC, revenue DESC"):
            nxt = goal_ladder(v["goal_index"] + 1)[-1]
            out.append({"id": v["id"], "space": v["space"], "status": v["status"], "revenue_usd": round(v["revenue"], 4),
                        "next_goal_usd": nxt, "progress": round(v["revenue"] / nxt, 6), "boost": v["boost"],
                        "momentum": round(v["momentum"], 2), "hunger": v["hunger"], "parent": v["parent_id"]})
        return out


# ---------------- honest, verifiable sales evidence ----------------
def evidence(co, slug: str, days: int = 7) -> dict:
    db, own = co.db, own_addresses()
    since = (datetime.now(UTC) - timedelta(days=days)).isoformat()
    rows = [r for r in db.q("""SELECT o.buyer_id, pay.tx_ref, pay.network, o.amount_due, o.created_at FROM orders o
                               JOIN products p ON p.id=o.product_id JOIN payments pay ON pay.order_id=o.id
                               WHERE p.slug=? AND o.simulated=0 AND pay.status='verified' AND o.created_at>=?
                               ORDER BY o.id DESC""", (slug, since)) if str(r["buyer_id"] or "").lower() not in own]
    from .revenue import Stats
    st = Stats(db).summary(days).get(slug, {})
    return {"slug": slug, "window_days": days, "paid_calls": len(rows),
            "unique_payers": len({r["buyer_id"] for r in rows}),
            "availability": st.get("availability_7d"), "avg_latency_ms": st.get("avg_latency_ms"),
            "recent_transactions": [{"tx": r["tx_ref"], "network": r["network"], "usd": r["amount_due"]} for r in rows[:20]],
            "note": "self-payments excluded; every transaction is checkable on-chain"}


def pitch_line(co, slug: str) -> str:
    """One believable sentence: only verified numbers, with the link that proves them. Empty if no proof yet."""
    e = evidence(co, slug)
    base = co.settings.public_base_url.rstrip("/")
    bits = []
    if e["paid_calls"] >= 3:
        bits.append(f"{e['paid_calls']} paid calls from {e['unique_payers']} agents this week")
    if e["availability"] is not None and e["availability"] >= 0.99:
        bits.append(f"{e['availability'] * 100:.1f}% uptime")
    if not bits:
        return ""
    return "Track record: " + ", ".join(bits) + (f" (verify on-chain: {base}/proof/{slug})" if base else "") + "."


def surge(co, slug: str) -> tuple[float, str]:
    """Demand-based price multiplier from MEASURED paid demand: last 24h vs. the 7-day daily average."""
    db, own = co.db, own_addresses()
    day = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    week = (datetime.now(UTC) - timedelta(days=7)).isoformat()

    def paid(since):
        return sum(1 for r in db.q("""SELECT o.buyer_id FROM orders o JOIN products p ON p.id=o.product_id
                                      WHERE p.slug=? AND o.simulated=0 AND o.status IN ('paid','delivered')
                                      AND o.created_at>=?""", (slug, since))
                   if str(r["buyer_id"] or "").lower() not in own)
    last, weekly = paid(day), paid(week)
    avg = weekly / 7
    if last < 5 or avg <= 0 or last <= avg * 1.25:
        return 1.0, ""
    m = min(SURGE_CAP, round(1 + 0.25 * math.log2(last / avg), 3))
    return m, f"demand surge: {last} paid calls in 24h vs {avg:.1f}/day average this week"


__all__ = ["Ventures", "evidence", "goal_ladder", "pitch_line", "surge", "terms"]
