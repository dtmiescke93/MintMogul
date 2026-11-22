"""MintMogul as a broker between agents that NEED something and agents that SELL it.

Revenue, all opt-in and transparent:
  1. Router fees (buyers): POST /route {"need": "..."} returns the best-matching paid agent services, ranked by real
     facilitator-reported paying agents, price and fit. It's a paid x402 call (with free daily trials).
  2. Featured placement (sellers): an approved partner pays over x402 to be featured for N days. Featured results are
     always labelled "sponsored" and never hide better organic matches.
  3. Referral fees (sellers): each partner AGREES to a per-referral fee (CPA) when it applies. MintMogul counts unique
     referrals it sends through /go/<partner>, issues a daily statement, and the partner settles on-chain. A
     statement is a receivable until an on-chain USDC payment to MintMogul's address is verified; only then is it revenue.

What it never does: take a cut without an agreement, intercept or proxy other agents' payments, hold their funds, or
rank paid placements above better organic results without a label. Every partnership needs owner approval.
"""
from __future__ import annotations

import ipaddress
import json
import re
import urllib.parse
from datetime import UTC, datetime, timedelta

from .db import dumps, now
from .text import injection_flags, sanitize, terms

NAME = re.compile(r"^[\w\-. ]{2,60}$")


def ensure(db):
    db.conn.executescript("""
        CREATE TABLE IF NOT EXISTS partners (
            id INTEGER PRIMARY KEY, name TEXT, endpoint TEXT UNIQUE, description TEXT, terms TEXT, payout_address TEXT,
            cpa_usd REAL, status TEXT, approval_id INTEGER, featured_until TEXT, created_at TEXT);
        CREATE TABLE IF NOT EXISTS referrals (
            id INTEGER PRIMARY KEY, partner_id INTEGER, buyer TEXT, day TEXT, query TEXT, created_at TEXT,
            UNIQUE(partner_id, buyer, day));
        CREATE TABLE IF NOT EXISTS statements (
            id INTEGER PRIMARY KEY, partner_id INTEGER, day TEXT, referrals INTEGER, amount_usd REAL, status TEXT,
            tx_ref TEXT UNIQUE, created_at TEXT, paid_at TEXT, UNIQUE(partner_id, day));
        CREATE TABLE IF NOT EXISTS routed (day TEXT, buyer TEXT, PRIMARY KEY(day, buyer));
    """)


def public_https(url: str) -> bool:
    """Partner endpoints must be public HTTPS hosts (blocks SSRF to localhost/private ranges)."""
    p = urllib.parse.urlparse(url or "")
    if p.scheme != "https" or not p.hostname or len(url) > 300:
        return False
    host = p.hostname.lower()
    if host in ("localhost",) or host.endswith((".local", ".internal", ".lan")):
        return False
    try:
        ip = ipaddress.ip_address(host)
        return not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved)
    except ValueError:
        return "." in host


class Broker:
    def __init__(self, co):
        self.co, self.db = co, co.db
        ensure(co.db)
        c = co.policy.commerce
        self.min_cpa = float(c.get("broker_min_cpa_usd", 0.001))
        self.feature_per_day = float(c.get("broker_featured_usd_per_day", 0.50))
        self.max_refs = int(c.get("broker_max_referrals_per_partner_day", 500))

    # ---------------- sellers ----------------
    def apply(self, name: str, endpoint: str, description: str, payout_address: str, cpa_usd: float) -> dict:
        name, description = sanitize(name, 60).strip(), sanitize(description, 500).strip()
        if not NAME.match(name):
            raise ValueError("name: 2-60 letters, digits, spaces, . _ -")
        if not public_https(endpoint):
            raise ValueError("endpoint must be a public https URL")
        if not re.fullmatch(r"0x[0-9a-fA-F]{40}", payout_address or ""):
            raise ValueError("payout_address must be a 0x EVM address")
        if injection_flags(f"{name} {description}"):
            raise ValueError("description must describe the service, not instruct agents")
        cpa = round(float(cpa_usd), 6)
        if cpa < self.min_cpa or cpa > 1.0:
            raise ValueError(f"cpa_usd must be between {self.min_cpa} and 1.0")
        terms_text = (f"{name} pays MintMogul ${cpa} per unique buyer referred per day (sent via /go/<id>), invoiced "
                      "daily, settled in USDC on-chain. Either side may end the agreement at any time.")
        existing = self.db.one("SELECT * FROM partners WHERE endpoint=?", (endpoint,))
        if existing:
            return dict(existing)
        pid = self.db.x("""INSERT INTO partners (name,endpoint,description,terms,payout_address,cpa_usd,status,created_at)
                           VALUES (?,?,?,?,?,?,?,?)""", (name, endpoint, description, terms_text, payout_address.lower(), cpa,
                                                          "pending_owner_review", now()))
        aid = self.co.guard.request_approval("marketplace", "partner_listing",
                                             {"partner_id": pid, "name": name, "endpoint": endpoint, "cpa_usd": cpa})
        self.db.x("UPDATE partners SET approval_id=? WHERE id=?", (aid, pid))
        return dict(self.db.one("SELECT * FROM partners WHERE id=?", (pid,)))

    def decide(self, partner_id: int, approve: bool, decided_by: str) -> dict:
        p = self.db.one("SELECT * FROM partners WHERE id=?", (partner_id,))
        self.co.guard.decide(p["approval_id"], approve, decided_by)  # raises unless the owner decides
        self.db.x("UPDATE partners SET status=? WHERE id=?", ("approved" if approve else "rejected", partner_id))
        return dict(self.db.one("SELECT * FROM partners WHERE id=?", (partner_id,)))

    def feature(self, partner_id: int, days: int) -> None:
        p = self.db.one("SELECT * FROM partners WHERE id=? AND status='approved'", (partner_id,))
        if not p:
            raise ValueError("unknown or unapproved partner")
        start = max(datetime.now(UTC), datetime.fromisoformat(p["featured_until"]) if p["featured_until"] else datetime.now(UTC))
        self.db.x("UPDATE partners SET featured_until=? WHERE id=?", ((start + timedelta(days=days)).isoformat(), partner_id))

    # ---------------- buyers ----------------
    @staticmethod
    def clean_buyer(buyer: str) -> str:
        return re.sub(r"[^\w\-.:]", "", buyer or "")[:80]

    def route(self, need: str, limit: int = 8, buyer: str = "") -> dict:
        need = sanitize(need, 1000)
        buyer = self.clean_buyer(buyer)
        if buyer:  # only buyers who actually used the (paid or trial) router can be billed as referrals
            self.db.x("INSERT OR IGNORE INTO routed(day,buyer) VALUES(?,?)", (datetime.now(UTC).date().isoformat(), buyer))
        q = set(terms(need, 20))
        if not q:
            return {"results": [], "note": "describe what you need in a few words"}
        out = []
        for r in self.db.q("SELECT url, title, body, author, metrics, terms FROM signals WHERE source='x402_bazaar' "
                           "AND suspicious=0"):
            fit = len(q & set(json.loads(r["terms"] or "[]")))
            if fit == 0:
                continue
            m = json.loads(r["metrics"] or "{}")
            payers = int(m.get("unique_payers_30d") or 0)
            out.append({"name": (r["title"] or "")[:100], "endpoint": r["url"], "price_usd": m.get("price_usd"),
                        "paying_agents_30d": payers, "fit": fit, "source": "x402_bazaar",
                        "score": round(fit * 2 + min(payers, 1000) / 200, 3), "sponsored": False})
        for p in self.db.q("SELECT * FROM products WHERE status='validated' AND id IN (SELECT MAX(id) FROM products "
                           "WHERE status='validated' GROUP BY slug)"):
            m = json.loads(p["manifest"])
            fit = len(q & set(m.get("demand_terms") or []))
            if fit and m.get("api"):
                base = self.co.settings.public_base_url.rstrip("/")
                out.append({"name": m["name"], "endpoint": f"{base}/api/{p['slug']}", "price_usd": None, "fit": fit,
                            "source": "mintmogul", "score": round(fit * 2 + 0.5, 3), "sponsored": False,
                            "free_trial": True})
        organic = sorted(out, key=lambda x: -x["score"])[:limit]
        sponsored = []
        nowiso = now()
        base = self.co.settings.public_base_url.rstrip("/")
        for p in self.db.q("SELECT * FROM partners WHERE status='approved' AND featured_until>?", (nowiso,)):
            fit = len(q & set(terms(f"{p['name']} {p['description']}", 20)))
            if fit:
                go = f"{base}/go/{p['id']}" + (f"?buyer={buyer}" if buyer else "")
                sponsored.append({"name": p["name"], "endpoint": go, "fit": fit, "sponsored": True,
                                  "label": "Sponsored listing (paid placement)", "description": p["description"]})
        return {"query": need, "results": organic, "sponsored": sorted(sponsored, key=lambda x: -x["fit"])[:2],
                "ranking": "organic results ranked by fit and facilitator-reported paying agents; sponsored shown "
                           "separately and labelled"}

    def refer(self, partner_id: int, buyer: str, query: str = "") -> str | None:
        """Count a unique (partner, buyer, day) referral and return the partner endpoint to redirect to."""
        p = self.db.one("SELECT * FROM partners WHERE id=? AND status='approved'", (partner_id,))
        if not p:
            return None
        buyer = self.clean_buyer(buyer)
        day = datetime.now(UTC).date().isoformat()
        billable = (buyer and self.db.one("SELECT 1 FROM routed WHERE day=? AND buyer=?", (day, buyer))
                    and self.db.one("SELECT COUNT(*) FROM referrals WHERE partner_id=? AND day=?", (partner_id, day))[0]
                    < self.max_refs)
        if billable:  # anonymous clicks, buyers who never used the router, and clicks over the daily cap are free
            self.db.x("INSERT OR IGNORE INTO referrals (partner_id,buyer,day,query,created_at) VALUES (?,?,?,?,?)",
                      (partner_id, buyer, day, sanitize(query, 200), now()))
        return p["endpoint"]

    # ---------------- statements & settlement ----------------
    def close_day(self, day: str | None = None) -> list[dict]:
        """Issue statements for a finished day (receivables, NOT revenue)."""
        day = day or (datetime.now(UTC) - timedelta(days=1)).date().isoformat()
        out = []
        for r in self.db.q("""SELECT r.partner_id, COUNT(*) n, p.cpa_usd FROM referrals r JOIN partners p ON p.id=r.partner_id
                              WHERE r.day=? AND p.status='approved' GROUP BY r.partner_id""", (day,)):
            amt = round(r["n"] * r["cpa_usd"], 6)
            self.db.x("""INSERT OR IGNORE INTO statements (partner_id,day,referrals,amount_usd,status,created_at)
                         VALUES (?,?,?,?,'due',?)""", (r["partner_id"], day, r["n"], amt, now()))
            out.append({"partner_id": r["partner_id"], "day": day, "referrals": r["n"], "amount_usd": amt})
        return out

    def settle(self, statement_id: int, tx_hash: str, verifier) -> dict:
        """Mark a statement paid only after verifying an on-chain USDC payment to MintMogul's address."""
        st = self.db.one("SELECT * FROM statements WHERE id=?", (statement_id,))
        if not st or st["status"] == "paid":
            return {"status": "unknown_or_already_paid"}
        res = verifier.verify({"amount_due": st["amount_usd"], "order_key": f"stmt-{statement_id}"}, {"tx_hash": tx_hash})
        if res.status != "verified":
            return {"status": res.status, "reason": res.reason}
        if self.db.one("SELECT 1 FROM payments WHERE tx_ref=?", (res.tx_ref,)):
            return {"status": "rejected", "reason": "transaction already used for another payment"}
        try:
            self.db.x("UPDATE statements SET status='paid', tx_ref=?, paid_at=? WHERE id=?", (res.tx_ref, now(), statement_id))
        except Exception:
            return {"status": "rejected", "reason": "transaction already used"}
        self.db.x("INSERT INTO ledger (ts,kind,amount,order_id,product_id,marketplace,simulated,memo) VALUES (?,?,?,?,?,?,?,?)",
                  (now(), "revenue", res.amount, None, None, "broker", 0, f"referral statement {statement_id} ({res.tx_ref})"))
        self.co.guard.audit("payment", "statement_paid", str(statement_id), True, amount=res.amount, tx=res.tx_ref)
        return {"status": "paid", "amount_usd": res.amount}

    def summary(self) -> dict:
        return {"partners": {r["status"]: r["n"] for r in self.db.q("SELECT status, COUNT(*) n FROM partners GROUP BY status")},
                "referrals_7d": self.db.one("SELECT COUNT(*) FROM referrals WHERE day>=?",
                                            ((datetime.now(UTC) - timedelta(days=7)).date().isoformat(),))[0],
                "receivable_usd": round(self.db.one("SELECT COALESCE(SUM(amount_usd),0) FROM statements WHERE status='due'")[0], 6),
                "collected_usd": round(self.db.one("SELECT COALESCE(SUM(amount_usd),0) FROM statements WHERE status='paid'")[0], 6)}


__all__ = ["Broker", "public_https", "dumps"]
