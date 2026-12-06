"""MIDAS marketing team: five agents that run paid ads the way top small-budget media buyers do.

  Strategist      picks WHICH books to advertise (real sales > organic clicks > score; must be built and listed)
                  and WHICH angles fit the season and what has already worked
  CreativeDirector writes and assembles the ads from the book's REAL assets (mockups, colored example, video)
                  using proven hook formulas; every ad shows the actual product
  Compliance      Meta policy + kids-product rules + guardrails: talks to parents, no claims, no fake urgency
  MediaBuyer      one pooled campaign (Advantage campaign budget), one broad ad set, 3-6 ads; budget from the wallet
                  (starter money or sales profit); protects the learning phase; places it on Meta if connected,
                  otherwise hands the owner a ready-to-paste ad kit
  Analyst         reads results per ad, books real spend, pauses losers, scales winners within the rules, and
                  feeds every result back into what the Strategist and CreativeDirector choose next time

The Director runs them in order once per cycle (only real changes happen at most once a day) and writes a brief.
Money rules are enforced in code, not by an LLM: the Board's wallet cap, max +20 % budget per 48 h, no edits during
learning, and kill rules based on each book's own break-even cost per sale.
"""
import json
import math
import time
from datetime import datetime, timezone

from . import config, connectors, guardrails, stats

# ----------------------------------------------------------------------------------------------- the playbook
# What consistently works for small budgets on Meta (2025-2026 consensus of platform docs + practitioners), as rules.
PLAYBOOK = {
    "structure": "1 campaign with Advantage campaign budget -> 1 broad ad set (US adults 25-54, Advantage+ audience "
                 "and placements) -> 3-6 ads. Few ad sets on a small budget, or none of them ever learns.",
    "learning": "No edits for 72 h after launch or after a change; budget changes max +20 % per 48 h.",
    "kill": "Pause an ad after it spends 2x the book's break-even cost per sale with no sale, or CTR < 0.6 % after "
            "1,500 impressions. Keep at least 2 ads running; replace each loser with a new angle.",
    "scale": "Raise the campaign budget 20 % every 48 h while cost per sale < 70 % of profit per sale and the wallet allows.",
    "creative": "Hook in the first 2 seconds; show the real pages and a colored example; say ages and page count; one "
                "clear reason to buy (gift, screen-free time, travel, rainy day, calm bedtime); real product only.",
    "audience": "Speak to parents, grandparents, teachers and gift givers. Never target or address children.",
    "objective": "Sales when the shop has a pixel (Shopify); traffic optimized for landing-page views for Amazon/Etsy links.",
    "season": "Nov-Dec: gift angle first and expect higher costs; Jan: new-year routines; Jun-Aug: summer and travel; "
              "Aug-Sep: back to school; Oct: Halloween.",
}

ANGLES = {
    "gift": ("The gift they'll actually use", "A {pages}-page {theme} coloring book kids {ages} love. Big, bold, easy pages. A perfect stocking stuffer."),
    "screen_free": ("Screen-free time that works", "{pages} big, easy {theme} pages for ages {ages}. Hand them crayons, get a calm hour back."),
    "travel": ("Your secret weapon for car rides", "Pack this {theme} coloring book: {pages} simple pages for ages {ages}. Quiet trips, happy kids."),
    "rainy_day": ("Rainy day? Sorted.", "{pages} bold {theme} pages kids {ages} can color all by themselves."),
    "bedtime": ("A calm wind-down before bed", "Simple, cozy {theme} pages for ages {ages}. Color, relax, sleep."),
    "character": ("Meet {hero}!", "Follow {hero} through {pages} {theme} adventures made for little hands (ages {ages})."),
    "fine_motor": ("Big pages for little hands", "Thick lines and big spaces, made for ages {ages}. {pages} {theme} pages."),
    "back_to_school": ("Ready, set, color!", "{pages} {theme} pages for ages {ages}: a fun way to ease into the school routine."),
}
SEASON_ANGLES = {11: ["gift", "screen_free", "character"], 12: ["gift", "travel", "character"], 1: ["screen_free", "bedtime", "rainy_day"],
                 2: ["rainy_day", "screen_free", "character"], 3: ["rainy_day", "fine_motor", "character"], 4: ["screen_free", "travel", "character"],
                 5: ["travel", "screen_free", "character"], 6: ["travel", "screen_free", "rainy_day"], 7: ["travel", "rainy_day", "character"],
                 8: ["back_to_school", "travel", "screen_free"], 9: ["back_to_school", "bedtime", "fine_motor"], 10: ["screen_free", "character", "gift"]}

STATE_KEY = "_adteam"
MIN_ADS, MAX_ADS = 2, 6
LEARN_H, STEP_H, STEP = 72, 48, 0.20


def _state(db):
    return db.get_setting(STATE_KEY) or {"campaign": None, "ads": [], "angles": {}, "briefs": [], "budget": 0.0,
                                         "last_change": 0, "last_run": 0}


def _save(db, st):
    st["briefs"] = st["briefs"][-30:]
    db.set_setting(STATE_KEY, st)


def _jd(p):
    d = p.get("data")
    return json.loads(d or "{}") if isinstance(d, str) else (d or {})


def breakeven_cpa(p):
    """Most a sale may cost in ads before it loses money = gross profit per order."""
    return round(max(0.5, stats.unit_economics(p)), 2)


# ----------------------------------------------------------------------------------------------- agents
class Strategist:
    def pick_books(self, db, n=3):
        rows = db.q("""SELECT p.*, b.build_id, b.listing, b.pages, b.videos FROM products p
                       JOIN builds b ON b.product_id = p.id
                       WHERE p.status IN ('testing','winner','scaling') AND COALESCE(p.listing_url,'') != ''""")
        real = {r["product_id"]: r["s"] for r in db.q(
            "SELECT product_id, SUM(amount) s FROM ledger WHERE kind='revenue' AND simulated=0 GROUP BY product_id")}

        try:                                               # the amplifier's heroes / rising stars go first
            from . import amplifier
            amp = amplifier.boost(db)
        except Exception:
            amp = {}

        def rank(p):
            clicks = sum(v.get("clicks", 0) for v in _jd(p).get("org_stats", {}).values())
            return (real.get(p["id"], 0), amp.get(p["id"], 0), clicks, p.get("score") or 0)
        seen, out = set(), []
        for p in sorted(rows, key=rank, reverse=True):
            if p["id"] not in seen:
                seen.add(p["id"])
                out.append(p)
        return out[:n]

    def pick_angles(self, st, month, k=2):
        """Season first, then Thompson-style: angles that produced sales (or clicks) get picked more."""
        import random
        base = SEASON_ANGLES.get(month, ["screen_free", "gift", "character"])
        day = datetime.now(timezone.utc).day
        late_gift = month == 12 and day > 17                  # paperbacks won't arrive before Christmas anymore
        learned = st.get("angles", {})

        def draw(a):
            r = learned.get(a, {})
            return random.betavariate(1 + r.get("sales", 0) * 5 + r.get("clicks", 0) * .05,
                                      1 + r.get("impr", 0) / 2000) + (.15 if a in base else 0)
        pool = [a for a in ANGLES if not (late_gift and a == "gift")]
        return sorted(pool, key=draw, reverse=True)[:k]


class CreativeDirector:
    def make(self, book, angle):
        lst = json.loads(book["listing"] or "{}") if isinstance(book["listing"], str) else (book["listing"] or {})
        ages = lst.get("ages") or [3, 8]
        hero = (lst.get("cast") or [{}])[0].get("name") if lst.get("cast") else None
        if angle == "character" and not hero:
            angle = "screen_free"
        head, body = ANGLES[angle]
        theme = (lst.get("theme") or book.get("niche") or "fun").lower()
        f = dict(pages=book.get("pages") or 30, theme=theme, ages=f"{ages[0]}-{ages[1]}", hero=hero or "")
        mockups = lst.get("mockups") or []
        image = next((m for m in ("mockup_colored.png", "mockup_book.png", "mockup_inside.png") if m in mockups), "cover_front.png")
        vids = json.loads(book["videos"] or "[]") if isinstance(book.get("videos"), str) else (book.get("videos") or [])
        video = next((v["file"] for v in vids if v.get("ratio") in ("4:5", "1:1", "9:16")), None)
        headline, text = head.format(**f)[:40], body.format(**f)[:200]
        exp = None
        if getattr(self, "db", None) is not None:       # a running ad-copy experiment picks the headline
            try:
                from . import experiments
                experiments.ensure(self.db)
                row = self.db.one("SELECT * FROM experiments WHERE product_id=? AND kind='ad_copy' AND status='running'",
                                  (book["id"],))
                if row:
                    idx = experiments.choose(self.db, row["id"])
                    headline = str(json.loads(row["variants"])[idx])[:40]
                    exp = [row["id"], idx]
            except Exception:
                exp = None
        if exp is None and getattr(self, "db", None) is not None:   # the council tries to beat the template copy
            try:
                from . import council
                if council.available() and self.db.get_setting("ad_copy_council") is not False:
                    better = council.ad_copy(self.db, book, angle, headline, text)
                    if better:
                        headline, text = better["headline"], better["body"]
            except Exception:
                pass
        return {"product_id": book["id"], "build_id": book["build_id"], "angle": angle, "exp": exp,
                "headline": headline, "body": text,
                "image": f"/files/{book['build_id']}/{image}", "video": f"/files/{book['build_id']}/{video}" if video else None,
                "link": book["listing_url"], "cta": "SHOP_NOW", "title": book["name"]}


class Compliance:
    CHECKS = [("speaks to children", r"\byou kids\b|\bhey kids\b|\bask your (mom|dad|parents)\b"),
              ("fake urgency", r"\bonly \d+ left\b|\blast chance\b|\bending tonight\b"),
              ("results claim", r"\bproven\b|\bguarantee|\bboosts? (iq|brain)|\bclinically\b|\btherapy\b|\badhd\b|\bautism\b")]

    def review(self, ad):
        import re
        ok, why, body = guardrails.check_ad(ad["headline"], ad["body"])
        if not ok:
            return False, why
        txt = f"{ad['headline']} {ad['body']}".lower()
        for name, pat in self.CHECKS:
            if re.search(pat, txt):
                return False, name
        if not ad.get("image") or "/files/" not in ad["image"]:
            return False, "ad must show the real product"
        if not ad.get("link"):
            return False, "no listing link"
        return True, "ok"


class MediaBuyer:
    def daily_budget(self, db, st, engine=None):
        """What the campaign may spend per day: wallet-limited, learning-protected, +20 % steps."""
        s = config.all_settings(db)
        cap = engine.effective_cap(s) if engine else min(s["total_daily_ad_cap"], 3.0)
        if engine and s["funding_mode"] == "bootstrap":     # runway: money must last 3+ days or Meta never learns
            cap = min(cap, engine.wallet(s)["available"] / 3)
        cur = st.get("budget") or 0
        if cur <= 0:
            return round(min(cap, max(1.0, float(s.get("starter_daily_max") or 3))), 2)
        return round(min(cap, cur), 2)

    def place(self, db, st, ads, budget):
        """New ads go into the ONE existing campaign/ad set; the campaign is created only the first time."""
        meta = connectors.get("meta_ads")
        if not (meta and meta.configured() and hasattr(meta, "pooled_launch")):
            return None
        resolve = lambda url: _local_file(db, url)
        activate = bool(config.get(db, "ads_auto_activate"))
        if st.get("campaign"):
            ids = meta.add_ads(st["campaign"]["adset_id"], ads, resolve, activate)
        else:
            r = meta.pooled_launch(ads, budget, resolve, activate, objective=config.get(db, "ads_objective") or "traffic")
            st["campaign"] = {k: r[k] for k in ("campaign_id", "adset_id")}
            ids = r["ad_ids"]
        for a, ad_id in zip(ads, ids):
            a["ad_id"] = ad_id
        return "meta"


class Analyst:
    """Reads results, attributes sales, and decides. Amazon/Etsy can't report purchases back to Meta (no pixel), so
    the Analyst also counts REAL sales of each advertised book above its pre-ad baseline and credits them to that
    book's ads by link clicks. Losers are judged by probability (Beta-Bernoulli on CTR), not one noisy number."""

    @staticmethod
    def attributed_sales(db, st, now):
        out = {}
        by_book = {}
        for a in st["ads"]:
            by_book.setdefault(a["product_id"], []).append(a)
        for pid, ads in by_book.items():
            start = min(a.get("created", now) for a in ads)
            before = db.one("""SELECT COUNT(*) n FROM ledger WHERE product_id=? AND kind='revenue' AND simulated=0
                               AND ts BETWEEN ? AND ?""", (pid, start - 14 * 86400, start))["n"]
            during = db.one("""SELECT COUNT(*) n FROM ledger WHERE product_id=? AND kind='revenue' AND simulated=0
                               AND ts >= ?""", (pid, start))["n"]
            days = max(1.0, (now - start) / 86400)
            lift = max(0.0, during - before / 14 * days)             # sales above what free marketing already did
            clicks = sum(a.get("clicks", 0) for a in ads) or len(ads)
            for a in ads:
                out[id(a)] = lift * ((a.get("clicks", 0) or 1) / clicks)
        return out

    @staticmethod
    def p_best(ads, draws=3000):
        """Probability each ad has the best click-through rate (Thompson draws on Beta posteriors)."""
        import random
        rng = random.Random(7)
        wins = [0] * len(ads)
        for _ in range(draws):
            v = [rng.betavariate(1 + a.get("clicks", 0), 1 + max(0, a.get("impressions", 0) - a.get("clicks", 0))) for a in ads]
            wins[v.index(max(v))] += 1
        return [w / draws for w in wins]

    def review(self, db, st, now):
        """Read per-ad results (Meta when connected), book real spend, decide pause/scale. Returns decisions."""
        meta = connectors.get("meta_ads")
        rows = {}
        if st.get("campaign") and meta and meta.configured() and hasattr(meta, "ad_insights"):
            try:
                rows = meta.ad_insights(st["campaign"]["campaign_id"])
            except Exception as e:
                db.log("warn", "adteam", f"could not read ad results: {e}")
        live = config.get(db, "mode") == "live"
        decisions = []
        for a in st["ads"]:
            r = rows.get(a.get("ad_id"), {})
            new_spend = max(0.0, float(r.get("spend", 0)) - a.get("spend", 0))
            if new_spend and live:
                db.book(a["product_id"], "ad_spend", -round(new_spend, 2), False, note=f"Meta ad '{a['headline'][:30]}'")
            for k in ("spend", "impressions", "clicks", "purchases", "frequency"):
                if k in r:
                    a[k] = float(r[k])
            if r:                                              # daily history -> fatigue detection
                a.setdefault("hist", []).append([now, a.get("impressions", 0), a.get("clicks", 0)])
                a["hist"] = a["hist"][-30:]
            ang = st["angles"].setdefault(a["angle"], {"impr": 0, "clicks": 0, "sales": 0, "spend": 0})
            for k, src in (("impr", "impressions"), ("clicks", "clicks"), ("spend", "spend")):
                ang[k] = ang.get(k, 0) + max(0.0, float(r.get(src, 0)) - a.get("_seen_" + src, 0))
                a["_seen_" + src] = float(r.get(src, 0) or a.get("_seen_" + src, 0))
        attr = self.attributed_sales(db, st, now)
        for a in st["ads"]:
            est = max(a.get("purchases", 0), attr.get(id(a), 0))
            gain = max(0.0, est - a.get("sales_est", 0))
            a["sales_est"] = est
            if a.get("exp"):                                   # the experiment lab learns from live ad results
                try:
                    from . import experiments
                    dv = max(0, int(a.get("impressions", 0)) - int(a.get("_exp_views", 0)))
                    do = max(0, int(est) - int(a.get("_exp_orders", 0)))
                    if dv or do:
                        experiments.record(db, a["exp"][0], a["exp"][1], views=dv, orders=do)
                        a["_exp_views"], a["_exp_orders"] = int(a.get("impressions", 0)), int(est)
                except Exception:
                    pass
            st["angles"][a["angle"]]["sales"] = st["angles"][a["angle"]].get("sales", 0) + gain
        active = [a for a in st["ads"] if a.get("status", "active") == "active"]
        mature = [a for a in active if now - a.get("created", now) >= LEARN_H * 3600]
        pb = dict(zip(map(id, mature), self.p_best(mature))) if len(mature) >= 3 else {}
        for a in mature:                                       # ads still learning are left alone
            be = a.get("breakeven", 2.5)
            ctr = a.get("clicks", 0) / a["impressions"] if a.get("impressions") else None
            if a.get("sales_est", 0) < .5 and a.get("spend", 0) >= 2 * be:
                decisions.append(("pause", a, f"spent ${a['spend']:.2f} (2x break-even ${be}) with no sale"))
            elif ctr is not None and a.get("impressions", 0) >= 1500 and (ctr < .004 or pb.get(id(a), 1) < .03):
                decisions.append(("pause", a, f"CTR {ctr:.2%}: {pb.get(id(a), 0):.0%} chance of being the best ad"))
            elif self.fatigued(a):
                decisions.append(("pause", a, f"creative fatigue (seen {a.get('frequency', 0):.1f}x per person, CTR down)"))
        # losers are always paused (they burn money); the CreativeDirector refills the slots in the same pass
        spent = sum(a.get("spend", 0) for a in st["ads"])
        sales = sum(a.get("sales_est", 0) for a in st["ads"])
        if sales >= 1 and spent / sales < .7 * min(a.get("breakeven", 2.5) for a in st["ads"]) and \
                now - st.get("last_change", 0) >= STEP_H * 3600:
            decisions.append(("scale", None, f"cost per sale ${spent / sales:.2f} is under 70 % of profit per sale"))
        return decisions

    @staticmethod
    def fatigued(a):
        h = a.get("hist") or []
        if a.get("frequency", 0) < 3.5 or len(h) < 6:
            return False

        def ctr(rows):
            di = rows[-1][1] - rows[0][1]
            return (rows[-1][2] - rows[0][2]) / di if di > 0 else None
        early, late = ctr(h[:4]), ctr(h[-4:])
        return bool(early and late is not None and late < .65 * early)


# ----------------------------------------------------------------------------------------------- the director
def run(db, engine=None, force=False):
    """One marketing-team pass. Cheap to call every cycle; real changes at most once a day unless forced."""
    st = _state(db)
    now = time.time()
    if not force and now - st.get("last_run", 0) < 20 * 3600:
        return {"skipped": "ran in the last 20 h"}
    st["last_run"] = now
    s = config.all_settings(db)
    brief = {"ts": now, "steps": []}
    log = brief["steps"].append

    # 1. Analyst: results first, so every other decision uses them
    decisions = Analyst().review(db, st, now)
    meta = connectors.get("meta_ads")
    for kind, ad, why in decisions:
        if kind in ("pause", "replace") and ad:
            ad["status"] = "paused"
            if meta and meta.configured() and ad.get("ad_id") and hasattr(meta, "set_status"):
                try:
                    meta.set_status(ad["ad_id"], "PAUSED")
                except Exception as e:
                    db.log("warn", "adteam", f"pause failed: {e}")
            log(f"Analyst paused '{ad['headline']}': {why}")
        elif kind == "scale":
            new = round(st["budget"] * (1 + STEP), 2)
            cap = engine.effective_cap(s) if engine else st["budget"]
            if new <= cap:
                st["budget"], st["last_change"] = new, now
                if st.get("campaign") and meta and meta.configured() and hasattr(meta, "set_campaign_budget"):
                    meta.set_campaign_budget(st["campaign"]["campaign_id"], new)
                log(f"Analyst scaled the campaign to ${new}/day: {why}")

    # 2. Strategist: which books, which angles
    books = Strategist().pick_books(db)
    if not books:
        log("Strategist: no built + listed book yet. Ads wait until a book is live with a listing link.")
        st["briefs"].append(brief)
        _save(db, st)
        return brief
    month = datetime.now(timezone.utc).month
    active = [a for a in st["ads"] if a.get("status", "active") == "active"]
    need = max(0, min(MAX_ADS, max(3, len(books) * 2)) - len(active))
    have = {(a["product_id"], a["angle"]) for a in st["ads"]}

    # 3. CreativeDirector + Compliance: fill empty slots with new, compliant ads (new angles for paused ones)
    new_ads, cd, comp = [], CreativeDirector(), Compliance()
    cd.db = db                                              # lets the council write better copy (when an AI is up)
    for b in books:
        for ang in Strategist().pick_angles(st, month, k=3):
            if len(new_ads) >= need:
                break
            if (b["id"], ang) in have:
                continue
            ad = cd.make(b, ang)
            ok, why = comp.review(ad)
            if not ok:
                log(f"Compliance rejected a '{ang}' ad for '{b['name'][:40]}': {why}")
                continue
            ad.update(status="active", created=now, breakeven=breakeven_cpa(b), spend=0, impressions=0, clicks=0, purchases=0)
            new_ads.append(ad)
            have.add((b["id"], ang))
    log(f"Strategist backed {len(books)} book(s): " + ", ".join(b["name"][:40] for b in books))
    if new_ads:
        log(f"CreativeDirector made {len(new_ads)} new ad(s): " + ", ".join(f"{a['angle']} ({a['title'][:25]})" for a in new_ads))

    # 4. MediaBuyer: budget (wallet + Board limits) and placement
    mb = MediaBuyer()
    budget = mb.daily_budget(db, st, engine)
    if new_ads:                                          # every compliant ad also feeds free posting (n8n / organic)
        lib = {(a["product_id"], a["angle"]): a for a in st.get("library", [])}
        lib.update({(a["product_id"], a["angle"]): a for a in new_ads})
        st["library"] = list(lib.values())[-60:]
    if budget <= 0:
        log("MediaBuyer: the ad wallet is empty. Free marketing keeps going; ads resume after the next real sale "
            "(or set Starter ad money).")
    elif new_ads:
        st["ads"] += new_ads
        st["budget"] = st["budget"] or budget
        where = mb.place(db, st, [a for a in st["ads"] if a["status"] == "active" and not a.get("ad_id")], st["budget"])
        if where:
            log(f"MediaBuyer placed the campaign on Meta at ${st['budget']}/day (one budget shared by all ads).")
        else:
            st["kit"] = kit(st)
            log(f"MediaBuyer prepared a ready-to-paste ad kit (${st['budget']}/day). Connect Meta ads to let MIDAS place it.")
            try:
                from .board import Board
                b = Board(db)
                b.lab = bool(engine and engine.lab)
                b.add_human_task("ads", f"Place MIDAS's ad campaign in Meta Ads Manager (${st['budget']}/day, "
                                        f"{len([a for a in st['ads'] if a['status'] == 'active'])} ads) - see Marketing -> Ad team")
            except Exception:
                pass
    if now - st.get("last_digest", 0) >= 7 * 86400 and st["ads"] and not (engine and engine.lab):
        st["last_digest"] = now
        spent = sum(a.get("spend", 0) for a in st["ads"])
        sales = sum(a.get("sales_est", 0) for a in st["ads"])
        top = max(st["ads"], key=lambda a: (a.get("sales_est", 0), a.get("clicks", 0)))
        msg = (f"Spend ${spent:.2f}, about {sales:.0f} sales from ads"
               + (f" (${spent / sales:.2f} each)" if sales >= 1 else "") + f". Best ad: '{top['headline']}' ({top['angle']}).")
        log("Weekly digest: " + msg)
        try:
            from . import notify
            if config.get(db, "mode") == "live":
                notify.send("MIDAS ads: your week", msg, 3, ("bar_chart",))
        except Exception:
            pass
    st["briefs"].append(brief)
    _save(db, st)
    db.log("info", "adteam", " | ".join(brief["steps"])[:900])
    try:
        from . import n8n
        n8n.emit("ad_brief", {"steps": brief["steps"], "budget": st.get("budget")})
    except Exception:
        pass
    return brief


def _local_file(db, url):
    """/files/<build_id>/<file> -> path on disk (only inside that build's folder)."""
    from pathlib import Path
    try:
        _, _, bid, name = url.split("/", 3)
        b = db.one("SELECT dir FROM builds WHERE build_id=?", (bid,))
        p = (Path(b["dir"]) / name).resolve()
        return str(p) if b and p.is_relative_to(Path(b["dir"]).resolve()) and p.exists() else None
    except Exception:
        return None


def kit(st):
    """Everything the owner needs to build the campaign by hand on a phone, in the right structure."""
    active = [a for a in st["ads"] if a.get("status", "active") == "active"]
    return {"how": [
        "Meta Ads Manager -> Create -> Sales (or Traffic if your link is Amazon/Etsy).",
        f"Turn ON Advantage campaign budget: ${st['budget']}/day.",
        "One ad set: United States, ages 25-54, Advantage+ audience ON, Advantage+ placements ON.",
        f"Add these {len(active)} ads (image or video, text, link) to that one ad set. Publish.",
        "Don't touch it for 3 days. MIDAS tells you what to pause or scale after that."],
        "ads": [{k: a.get(k) for k in ("title", "angle", "headline", "body", "image", "video", "link")} for a in active],
        "playbook": PLAYBOOK}


def status(db):
    st = _state(db)
    active = [a for a in st["ads"] if a.get("status", "active") == "active"]
    spend = sum(a.get("spend", 0) for a in st["ads"])
    sales = sum(a.get("sales_est", a.get("purchases", 0)) for a in st["ads"])
    return {"budget": st.get("budget", 0), "placed_on": "meta" if st.get("campaign") else ("kit" if st.get("kit") else None),
            "active_ads": active, "paused": len(st["ads"]) - len(active), "spend": round(spend, 2), "sales": int(sales),
            "cost_per_sale": round(spend / sales, 2) if sales else None, "angles": st.get("angles", {}),
            "briefs": st.get("briefs", [])[-5:], "kit": st.get("kit"), "playbook": PLAYBOOK,
            "math_ok": all(math.isfinite(a.get("spend", 0)) for a in st["ads"])}
