"""The Board: an independent reviewer for every launch and price change.

Why it exists (lessons from real AI-run shops, e.g. Anthropic's Project Vend):
  * a 'CEO' agent built on the same model shares its blind spots -> the Board is plain rules, not an LLM
  * agents that want to please give away margin -> hard price floors, capped discounts, no freebies
  * marketplaces punish floods of look-alike listings -> publishing quotas + near-duplicate blocking
  * chasing one hot theme is how fads bankrupt you -> concentration cap
It also runs the 'first-dollar sprint': until the first real sale, fastest-to-cash products go first.
Every decision is logged with its reason (module 'board') so the owner can audit it.
"""
import datetime as _dt
import re

from .db import trim_tasks

from . import config

# Days until the first possible sale per avenue (listing review, approvals, payout setup).
TIME_TO_CASH = {"dropshipping": 10, "lead_gen": 14, "freelance_gigs": 3, "ai_services": 5, "saas_micro_tools": 21,
                "b2b_brokerage": 30, "printables_3d_audio": 2, "memberships_newsletters": 30, "service_arbitrage": 7,
                "social_commerce_affiliate": 14, "digital_products": 1, "print_on_demand": 2, "stock_assets": 3, "prompts_and_ai_tools": 1,
                "content_monetization": 30, "online_courses": 7, "affiliate": 21}
# Marketplace publishing quotas. KDP: 2 new titles per format per week, reset Sunday 00:00 UTC (KDP help,
# reported Sep 2026). Others: self-imposed pacing so new shops don't look like spam.
# Printify's shop is connected to Etsy, where every listing costs $0.20: the owner put Etsy on hold (0 a day)
# (owner setting printify_daily_listings changes it).
QUOTAS = {"kdp_paperback": ("week", 2), "etsy": ("day", 8), "printify": ("day", 3), "pinterest": ("day", 15),
          "gumroad": ("day", 5), "tpt": ("day", 5)}
# Minutes of the owner's time each manual step costs (for revenue per human minute).
QUIET_TASKS = {"program", "marketplace_setup", "marketplace_batch", "re_post"}    # suggestions: in the app, never a phone alert
HUMAN_MINUTES = {"kdp_paperback": 12, "ads": 10, "gumroad": 5, "payhip": 5, "tpt": 8, "redbubble": 5, "etsy_activate": 1, "supplier_link": 6, "marketplace_setup": 15, "marketplace_batch": 5, "walmart_offer": 4, "wfs_inbound": 15, "compliance": 15, "program": 10, "re_offer": 10, "re_dispo": 5, "re_post": 3, "reg_contact": 3, "reg_agreement": 15, "re_mail": 5}
MAX_DISCOUNT = 0.15


def _words(t):
    return {w for w in re.findall(r"[a-z0-9]+", (t or "").lower()) if len(w) > 2 and w not in
            ("for", "and", "the", "with", "kids", "book", "books", "pages", "coloring")}


STOP_LEAD = {"the", "a", "an", "my", "cute", "kids", "little", "big", "best", "funny", "easy", "simple", "toddler",
             "preschool", "printable", "coloring", "kawaii", "super", "first"}


def _theme(t):
    """The lead subject of a title ('Unicorn Masks Printable' -> 'unicorn'): what a fad is about."""
    for w in re.findall(r"[a-z]+", (t or "").lower()):
        if w not in STOP_LEAD and len(w) > 2:
            return w[:-1] if w.endswith("s") and len(w) > 4 and not w.endswith("ss") else w
    return ""


def _period_start(kind, now=None):
    now = now or _dt.datetime.now(_dt.timezone.utc).replace(tzinfo=None)
    if kind == "day":
        return now.replace(hour=0, minute=0, second=0, microsecond=0)
    sunday = now - _dt.timedelta(days=(now.weekday() + 1) % 7)       # KDP resets Sunday 00:00 UTC
    return sunday.replace(hour=0, minute=0, second=0, microsecond=0)


def price_floor(avenue, unit_cost=0.0, pages=0):
    """Lowest acceptable price: costs + fees + a real margin. Never sell below this."""
    if avenue == "digital_products":
        return 2.99                                     # Etsy fees + payment fees still leave profit
    fee = 0.065 + 0.03                                  # marketplace + payment fees
    return round(max(unit_cost * 1.25 + 0.5, (unit_cost + 1.0) / (1 - fee)), 2)


def _owner_limits():
    """The owner's own dials (Settings, or Ask MIDAS): biggest automatic cut, and whether the floor applies."""
    try:
        from . import config
        from .db import get_db
        db = get_db()
        return float(config.get(db, "max_discount")), bool(config.get(db, "price_floor_on"))
    except Exception:  # noqa: BLE001
        return MAX_DISCOUNT, True


def check_price(product, new_price, reason="change"):
    """Clamp an automatic price change: never below the floor, never a cut bigger than the owner's max discount."""
    old = float(product.get("price") or new_price)
    floor = price_floor(product.get("avenue"), float(product.get("unit_cost") or 0))
    p = float(new_price)
    notes = []
    cap, floor_on = _owner_limits()
    if p < old * (1 - cap):
        p = round(old * (1 - cap), 2)
        notes.append(f"cut limited to {int(cap * 100)}%")
    if floor_on and p < floor:
        p = floor
        notes.append(f"raised to floor ${floor}")
    return p, notes


class Board:
    def __init__(self, db):
        self.db = db

    def log(self, msg, level="info"):
        self.db.log(level, "board", msg)

    # ------------------------------------------------------------------ launches
    def review_launch(self, opp):
        """-> (approved: bool, reasons: list, adjustments: dict)"""
        s = config.all_settings(self.db)
        title = opp["title"]
        reasons, adj = [], {}
        live = self.db.q("SELECT name, avenue FROM products WHERE status IN ('testing','winner','scaling')")
        # 1. near-duplicates of something already live
        w = _words(title)
        for p in live:
            pw = _words(p["name"])
            if w and pw and len(w & pw) / len(w | pw) >= .8 and p["avenue"] == opp["avenue"]:
                return False, [f"near-duplicate of live product '{p['name'][:60]}'"], adj
        # 2. concentration cap: no theme may take more than X% of the live catalog
        cap = float(s.get("theme_cap_pct", 0.35))
        if len(live) >= 6:
            th = _theme(title)
            same = sum(1 for p in live if _theme(p["name"]) == th)
            if (same + 1) / (len(live) + 1) > cap:
                return False, [f"theme '{th}' would exceed {int(cap * 100)}% of the catalog (fad risk)"], adj
        # 3. price floor
        floor = price_floor(opp["avenue"], float(opp.get("est_cost") or 0))
        if (opp.get("est_price") or 0) and opp["est_price"] < floor and opp["avenue"] != "affiliate":
            adj["est_price"] = floor
            reasons.append(f"price raised to floor ${floor}")
        # 4. publishing quota (where the product would be listed)
        market = self.market_for(opp)
        if market and not self.quota_ok(market):
            return False, [f"{market} daily publishing limit reached (spam protection) - retry tomorrow"], adj
        return True, reasons, adj

    def market_for(self, opp):
        return {"digital_products": "etsy", "print_on_demand": "printify"}.get(opp["avenue"])

    def used(self, market):
        kind, _ = QUOTAS[market]
        import calendar
        start = calendar.timegm(_period_start(kind).timetuple())      # UTC, regardless of the computer's time zone
        return self.db.one("SELECT COUNT(*) c FROM events WHERE module='board' AND message LIKE ? AND ts >= ?",
                           (f"PUBLISH {market}%", start))["c"]

    def limit(self, market):
        if market == "printify":
            try:
                v = self.db.get_setting("printify_daily_listings")
                if v not in (None, ""):
                    return max(0, int(v))
            except (TypeError, ValueError):
                pass
        return QUOTAS[market][1]

    def quota_ok(self, market):
        return market not in QUOTAS or self.used(market) < self.limit(market)

    def record_publish(self, market, title):
        self.log(f"PUBLISH {market}: {title[:80]}")

    def next_kdp_slot(self):
        """Upload date for the next KDP paperback: fills each week's 2 slots in order."""
        slots = self.db.get_setting("_kdp_slots") or []
        week = _period_start("week")
        k = 0
        while True:
            day = (week + _dt.timedelta(days=7 * k)).date().isoformat()
            if sum(1 for x in slots if x == day) < QUOTAS["kdp_paperback"][1]:
                slots.append(day)
                self.db.set_setting("_kdp_slots", slots[-200:])
                return day
            k += 1

    # ------------------------------------------------------------------ sprint
    def _revenue(self):
        sim = 0 if config.get(self.db, "mode") == "live" else 1
        return self.db.one("SELECT COALESCE(SUM(amount),0) r FROM ledger WHERE kind='revenue' AND simulated=?", (sim,))["r"]

    def sprint_active(self):
        """Fast-cash first until real traction (sprint_until_usd of revenue), then the full mix takes over."""
        rev = self._revenue()
        return rev < float(config.get(self.db, "sprint_until_usd") or 100) and config.get(self.db, "first_dollar_sprint") is not False

    def priority(self, opp):
        """Launch order score. In the first-dollar sprint, speed to cash dominates."""
        base = float(opp.get("score") or 0)
        if not self.sprint_active():
            return base
        days = TIME_TO_CASH.get(opp["avenue"], 10)
        return base * (1.0 / (1 + days / 4)) + (0.25 if opp.get("source") == "multiplier" else 0)

    # ------------------------------------------------------------------ owner's time
    def add_human_task(self, kind, title):
        with self.db.lock:
            tasks = self.db.get_setting("_human_tasks") or []
            tasks.append({"kind": kind, "title": title[:90], "minutes": HUMAN_MINUTES.get(kind, 5), "done": False})
            self.db.set_setting("_human_tasks", trim_tasks(tasks))
        if not getattr(self, "lab", False) and kind not in QUIET_TASKS:
            try:
                from . import config as _cfg, notify
                if _cfg.get(self.db, "mode") != "live":
                    raise RuntimeError("simulation: no phone pings")
                notify.send("MIDAS needs you (~%d min)" % HUMAN_MINUTES.get(kind, 5), title[:200], 3, ("clipboard",))
                from . import n8n
                n8n.emit("task", {"kind": kind, "title": title, "minutes": HUMAN_MINUTES.get(kind, 5)})
            except Exception:
                pass

    def human_stats(self):
        tasks = self.db.get_setting("_human_tasks") or []
        mins = sum(t["minutes"] for t in tasks if t.get("done"))
        todo = [t for t in tasks if not t.get("done")]
        rev = self._revenue()
        return {"minutes_spent": mins, "open_tasks": len(todo), "minutes_waiting": sum(t["minutes"] for t in todo),
                "revenue_per_human_minute": round(rev / mins, 2) if mins else None, "next": todo[:10]}
