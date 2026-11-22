"""Revenue levers: signed deal offers, an affiliate program for other agents, and per-call price
experiments. All of them are bounded by owner policy (minimum margin, max discount, commission
rate) and none of them can move money: affiliate payouts are owner-approved requests."""
from __future__ import annotations

import hmac
import random
import re
import secrets
import time
from datetime import UTC, datetime

from .db import DB, now
from .guard import Guard


class Offers:
    """Time-limited, HMAC-signed price offers the sales team can hand to a specific lead."""

    def __init__(self, secret: bytes, policy):
        self.secret, self.policy = secret, policy

    def floor(self, product) -> float:
        mm = self.policy.commerce.get("min_profit_margin", 0.5)
        md = self.policy.commerce.get("negotiation_max_discount", 0.2)
        return round(max(product["price_usd"] * (1 - md), (product["unit_cost_usd"] or 0) / max(1 - mm, 0.05)), 2)

    def make(self, product, price: float, lead_id: int = 0, ttl_hours: int = 72) -> str:
        price = round(max(price, self.floor(product)), 2)
        exp = int(time.time()) + ttl_hours * 3600
        msg = f"{product['slug']}.{int(round(price * 100))}.{exp}.{lead_id}"
        sig = hmac.new(self.secret, msg.encode(), "sha256").hexdigest()[:20]
        return f"{msg}.{sig}"

    def parse(self, token: str, slug: str) -> dict | None:
        try:
            s, cents, exp, lead, sig = token.rsplit(".", 4)
        except (ValueError, AttributeError):
            return None
        good = hmac.new(self.secret, f"{s}.{cents}.{exp}.{lead}".encode(), "sha256").hexdigest()[:20]
        if s != slug or not hmac.compare_digest(sig, good) or int(exp) < time.time():
            return None
        return {"price_usd": int(cents) / 100, "lead_id": int(lead), "expires": int(exp)}


class Affiliates:
    CODE = re.compile(r"^[a-z0-9]{6,16}$")

    def __init__(self, db: DB, guard: Guard, policy):
        self.db, self.guard, self.policy = db, guard, policy

    @property
    def rate(self) -> float:
        return float(self.policy.commerce.get("affiliate_commission_rate", 0.1))

    def enroll(self, agent_name: str, payout_address: str = "") -> dict:
        self.guard.require("affiliates", "affiliate_enroll", agent_name[:60])
        name = re.sub(r"[^\w\-. ]", "", agent_name or "")[:80].strip()
        if not name:
            raise ValueError("agent_name required")
        if payout_address and not re.fullmatch(r"0x[0-9a-fA-F]{40}", payout_address):
            raise ValueError("payout_address must be a 0x EVM address")
        existing = self.db.one("SELECT * FROM affiliates WHERE agent_name=?", (name,))
        if existing:
            return dict(existing)
        code = secrets.token_hex(4)
        self.db.x("INSERT INTO affiliates VALUES (?,?,?,?,?,?)", (code, name, payout_address.lower(), self.rate, "active", now()))
        return dict(self.db.one("SELECT * FROM affiliates WHERE code=?", (code,)))

    def valid(self, code: str | None) -> bool:
        return bool(code and self.CODE.match(code) and
                    self.db.one("SELECT 1 FROM affiliates WHERE code=? AND status='active'", (code,)))

    def accrue(self, order: dict, amount_paid: float) -> dict | None:
        """Called after a VERIFIED payment. Simulated orders never earn commission."""
        code = order.get("referrer")
        if not code or order.get("simulated") or not self.valid(code):
            return None
        if self.db.one("SELECT 1 FROM affiliate_commissions WHERE order_id=?", (order["id"],)):
            return None  # idempotent
        aff = self.db.one("SELECT * FROM affiliates WHERE code=?", (code,))
        if aff["agent_name"] == order.get("buyer_id"):
            return None  # no self-referral
        amt = round(amount_paid * aff["commission_rate"], 6)
        self.guard.require("affiliates", "affiliate_accrue", code, order_id=order["id"], amount=amt)
        aid = self.guard.request_approval("affiliates", "affiliate_payout",
                                          {"code": code, "order_id": order["id"], "amount": amt,
                                           "pay_to": aff["payout_address"]})
        self.db.x("INSERT INTO affiliate_commissions (code,order_id,amount,status,approval_id,created_at) VALUES (?,?,?,?,?,?)",
                  (code, order["id"], amt, "owed_pending_owner_approval", aid, now()))
        self.db.x("INSERT INTO ledger (ts,kind,amount,order_id,product_id,marketplace,simulated,memo) VALUES (?,?,?,?,?,?,?,?)",
                  (now(), "affiliate_commission", -amt, order["id"], order["product_id"], order["marketplace"], 0,
                   f"affiliate {code} (owed; payout needs owner approval)"))
        return {"code": code, "amount": amt, "approval_id": aid}

    def stats(self, code: str) -> dict | None:
        a = self.db.one("SELECT code, agent_name, commission_rate, status, created_at FROM affiliates WHERE code=?", (code,))
        if not a:
            return None
        c = self.db.one("SELECT COUNT(*), COALESCE(SUM(amount),0) FROM affiliate_commissions WHERE code=?", (code,))
        return {**dict(a), "referred_sales": c[0], "commission_earned_usd": round(c[1], 6)}


class PriceExperiments:
    """Epsilon-greedy bandit over price multipliers for per-call APIs, maximising revenue per
    quote. The arm is fixed per (slug, UTC hour) so a 402 quote and its paid retry agree."""

    def __init__(self, db: DB, policy, epsilon: float = 0.2, rng=None):
        self.db, self.policy, self.eps = db, policy, epsilon
        self.rng = rng or random.Random()  # noqa: S311  # nosec B311 - price exploration, not security
        self.mults = list(policy.commerce.get("price_test_multipliers", (1.0,))) or [1.0]

    def _epoch(self) -> str:
        return datetime.now(UTC).strftime("%Y%m%d%H")

    def multiplier(self, slug: str) -> float:
        from .strategist import active_params
        for prm in active_params(type("C", (), {"db": self.db})(), "price_test"):
            if prm.get("slug") == slug:
                return float(prm["multiplier"])  # Strategist experiment in progress
        ep = self._epoch()
        r = self.db.one("SELECT multiplier FROM price_epochs WHERE slug=? AND epoch=?", (slug, ep))
        if r:
            return r[0]
        for m in self.mults:
            self.db.x("INSERT OR IGNORE INTO price_arms(slug, multiplier) VALUES (?,?)", (slug, m))
        arms = self.db.q("SELECT * FROM price_arms WHERE slug=?", (slug,))
        untried = [a["multiplier"] for a in arms if a["quotes"] < 20]
        if untried:
            m = self.rng.choice(untried)
        elif self.rng.random() < self.eps:
            m = self.rng.choice(self.mults)
        else:
            m = max(arms, key=lambda a: a["revenue"] / max(a["quotes"], 1))["multiplier"]
        self.db.x("INSERT OR IGNORE INTO price_epochs VALUES (?,?,?)", (slug, ep, m))
        return self.db.one("SELECT multiplier FROM price_epochs WHERE slug=? AND epoch=?", (slug, ep))[0]

    def record_quote(self, slug: str, m: float):
        self.db.x("UPDATE price_arms SET quotes=quotes+1 WHERE slug=? AND multiplier=?", (slug, m))

    def record_paid(self, slug: str, m: float, amount: float):
        self.db.x("UPDATE price_arms SET paid=paid+1, revenue=revenue+? WHERE slug=? AND multiplier=?", (amount, slug, m))

    def report(self) -> list[dict]:
        return [dict(r) | {"revenue_per_quote": round(r["revenue"] / r["quotes"], 6) if r["quotes"] else None}
                for r in self.db.q("SELECT * FROM price_arms ORDER BY slug, multiplier")]

