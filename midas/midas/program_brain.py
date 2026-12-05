"""Program brain: understands every program MIDAS sells through, puts winners where they earn most, and scales.

Each place MIDAS sells (a marketplace, a print-on-demand network, a digital store, an affiliate network, a
dropship supplier, its own site, a social shop, a book platform) is a PROGRAM of some TYPE. A type knows:
    what it sells well     the product lines (avenues) that fit it
    its economics          fee share, payout speed, whether it holds stock, how fast a listing gets traction
    its scaling levers     what to do more of once something wins there (variants, bundles, ads, content...)
    its risks              what gets an account hurt there (duplicates, policy, chargebacks)

Every day:
  1. profile()  every program MIDAS is in or qualifies for, with its type and its REAL measured results
                (orders, revenue and conversion per site from the ledger; a Beta posterior per site, so a site with
                few sales stays uncertain instead of looking perfect or dead).
  2. winners()  products to push: real winners (sales in 14 days) first, then rising ones (trend / best-seller
                matches), then the hunter's best-scoring opportunities that haven't launched yet.
  3. route()    for each winner, the expected profit per sale on every program it fits (price after that program's
                fees and costs x the site's sampled conversion x fit), and lists it on the best programs it isn't on
                yet (through syndicate, which keeps every site's own rules and the owner's yes for public steps).
  4. scale()    pulls each type's levers for its winners, and grows or shrinks MIDAS's own test capacity from its
                real win rate (bounded, never adds ad money: the allocator only spends real profit).

Hard rules, same as the rest of MIDAS: genuine products only, nothing regulated, no public or paid step without the
owner's yes, every site's own rules respected, paid programs only from real profit.
"""
import json
import random
import time

from . import avenues, syndicate

DAY = 86400

# type: lines it sells well, fee share, payout days, traction days, levers in order, risks to respect
TYPES = {
    "marketplace": {"lines": syndicate.PHYSICAL | {"kdp_books"}, "fee": 0.15, "payout": 14, "traction": 21,
                    "levers": ["cross_list", "variants", "price_test", "ads_from_profit", "deals"],
                    "risks": ["no duplicate listings", "category approvals", "keep late-shipment rate under 4%"]},
    "pod_network": {"lines": {"print_on_demand", "white_label"}, "fee": 0.0, "payout": 7, "traction": 14,
                    "levers": ["variants", "spinoff_designs", "cross_list", "mockup_refresh"],
                    "risks": ["no trademarks or copyrighted art", "no duplicate designs"]},
    "digital_store": {"lines": syndicate.DIGITAL, "fee": 0.10, "payout": 7, "traction": 10,
                      "levers": ["bundle", "price_test", "content", "email"],
                      "risks": ["deliver the real file", "no resold PLR without rights"]},
    "affiliate_network": {"lines": {"affiliate", "social_commerce_affiliate"}, "fee": 0.0, "payout": 60, "traction": 30,
                          "levers": ["content", "comparison_pages", "seasonal_pushes"],
                          "risks": ["disclose affiliate links", "no fake reviews", "no brand bidding"]},
    "dropship_supplier": {"lines": {"dropshipping", "b2b_brokerage"}, "fee": 0.05, "payout": 14, "traction": 21,
                          "levers": ["cross_list", "supplier_backup", "price_test", "bundle"],
                          "risks": ["genuine goods only (triple price check)", "real tracking", "eBay: wholesale only"]},
    "own_site": {"lines": set(avenues.AVENUES), "fee": 0.03, "payout": 3, "traction": 30,
                 "levers": ["seo_pages", "email", "bundle", "upsell"],
                 "risks": ["real policies and contact page"]},
    "social_shop": {"lines": syndicate.PHYSICAL | syndicate.DIGITAL | {"kdp_books"}, "fee": 0.06, "payout": 10,
                    "traction": 7, "levers": ["short_video", "content", "creator_samples", "live"],
                    "risks": ["disclosures on ads", "no misleading claims"]},
    "book_platform": {"lines": {"kdp_books"}, "fee": 0.40, "payout": 60, "traction": 45,
                      "levers": ["series", "editions", "a_plus_content", "cross_list"],
                      "risks": ["AI-content disclosure", "no low-content spam", "own art only"]},
}

# A site name -> its type. Anything unknown falls back by keywords in classify().
SITE_TYPE = {
    "Amazon": "marketplace", "Walmart": "marketplace", "eBay": "marketplace", "Target Plus": "marketplace",
    "Etsy": "marketplace", "TikTok Shop": "social_shop", "Facebook & Instagram Shops": "social_shop",
    "Facebook Marketplace (personal, with shipping)": "social_shop", "Pinterest catalog": "social_shop",
    "Google free listings": "own_site", "Shopify": "own_site", "Gumroad / Payhip": "digital_store",
    "Printify to eBay/Amazon/TikTok/Walmart": "pod_network", "Amazon Merch on Demand": "pod_network",
    "Redbubble / TeePublic / Zazzle": "pod_network", "Barnes & Noble Press": "book_platform",
    "Draft2Digital (Apple, Kobo, libraries)": "book_platform", "Teachers Pay Teachers": "digital_store",
    "Creative Fabrica / Creative Market": "digital_store",
}
KEYWORDS = [("affiliate", "affiliate_network"), ("associates", "affiliate_network"), ("partner", "affiliate_network"),
            ("skimlinks", "affiliate_network"), ("printify", "pod_network"), ("printful", "pod_network"),
            ("merch", "pod_network"), ("kdp", "book_platform"), ("press", "book_platform"), ("gumroad", "digital_store"),
            ("payhip", "digital_store"), ("cj ", "dropship_supplier"), ("dropship", "dropship_supplier"),
            ("tiktok", "social_shop"), ("facebook", "social_shop"), ("instagram", "social_shop"),
            ("pinterest", "social_shop"), ("shopify", "own_site"), ("site", "own_site")]


def classify(site, program=""):
    if site in SITE_TYPE:
        return SITE_TYPE[site]
    text = f" {site} {program} ".lower()
    for word, kind in KEYWORDS:
        if word in text:
            return kind
    return "marketplace"


def _site_stats(db, since):
    """Real orders and revenue per site from the ledger (notes read '<site> sale ...')."""
    stats = {}
    try:
        rows = db.q("SELECT amount, note, product_id FROM ledger WHERE kind='revenue' AND simulated=0 AND ts>?", (since,))
    except Exception:
        rows = []
    for r in rows:
        n = (r["note"] or "").lower().split(" sale")[0]
        site = next((v for k, v in syndicate.CHANNEL_NAMES.items() if k in n), "Shopify")
        s = stats.setdefault(site, {"orders": 0, "revenue": 0.0, "products": set()})
        s["orders"] += 1
        s["revenue"] += r["amount"] or 0
        s["products"].add(r["product_id"])
    return stats


def _listed_counts(db):
    """How many live products each site carries (from what syndicate recorded)."""
    counts = {}
    try:
        rows = db.q("SELECT data FROM products WHERE status IN ('live','testing','winner','scaling')")
    except Exception:
        rows = []
    for r in rows:
        try:
            sent = (json.loads(r["data"] or "{}").get("syndicated") or {})
        except Exception:
            sent = {}
        for item in sent.get("auto", []) + [{"site": s} for s in sent.get("assist", []) + sent.get("connect_batch", [])]:
            site = item.get("site") if isinstance(item, dict) else item
            if site:
                counts[site] = counts.get(site, 0) + 1
    return counts


def profile(db, now=None):
    """Every program MIDAS is in (switched on) or can use now, with its type, economics and real results."""
    now = now or time.time()
    on = set(db.get_setting("marketplaces_on") or [])
    stats = _site_stats(db, now - 30 * DAY)
    listed = _listed_counts(db)
    sites = set(syndicate.SITES) | on | set(stats)
    out = {}
    for site in sorted(sites):
        kind = classify(site)
        t = TYPES[kind]
        s = stats.get(site, {"orders": 0, "revenue": 0.0, "products": set()})
        n_listed = max(listed.get(site, 0), len(s["products"]))
        out[site] = {"type": kind, "joined": site in on or site in stats or site == "Shopify",
                     "fee": t["fee"], "payout_days": t["payout"], "traction_days": t["traction"],
                     "levers": t["levers"], "risks": t["risks"],
                     "lines": sorted(set(syndicate.SITES[site][1] if site in syndicate.SITES else t["lines"])
                                     & set(avenues.AVENUES)),
                     "orders_30d": s["orders"], "revenue_30d": round(s["revenue"], 2), "listed": n_listed,
                     # Beta(orders + 1, listed-without-orders + 3): conversion of a listing into a selling listing
                     "alpha": len(s["products"]) + 1, "beta": max(0, n_listed - len(s["products"])) + 3}
    return out


def winners(db, now=None, limit=12):
    """Products worth pushing: real winners, then rising, then the hunter's best unlaunched opportunities."""
    from . import amplifier
    now = now or time.time()
    found = []
    try:
        amp = amplifier.find(db, now)
    except Exception:
        amp = {}
    ids = [pid for pid, a in sorted(amp.items(), key=lambda kv: (kv[1]["tier"] != "hero", -kv[1]["velocity"]))]
    for pid in ids:
        p = db.one("SELECT * FROM products WHERE id=?", (pid,))
        if p:
            found.append({"kind": "product", "id": pid, "tier": amp[pid]["tier"], "why": amp[pid]["why"], **_econ(p)})
    try:
        opps = db.q("""SELECT * FROM opportunities WHERE status IN ('queued','validating') AND score>=0.7
                       ORDER BY score DESC LIMIT ?""", (limit,))
    except Exception:
        opps = []
    for o in opps:
        found.append({"kind": "opportunity", "id": o["id"], "tier": "candidate", "why": f"hunter score {o['score']:.2f}",
                      "name": o["title"], "avenue": o["avenue"], "niche": o["niche"] or "",
                      "price": o["est_price"] or 19, "unit_cost": o["est_cost"] or 0})
    return found[:limit]


def _econ(p):
    return {"name": p["name"], "avenue": p["avenue"], "niche": p["niche"] or "", "price": p["price"] or 0,
            "unit_cost": p["unit_cost"] or 0}


def expected_profit(item, site, prog, rng=None):
    """Profit per listing-day on this program: (price x (1-fee) - cost) x sampled conversion, discounted by how long
    the program takes to pay and to get traction. 0 when the line doesn't fit or the site refuses the product."""
    rng = rng or random
    if item["avenue"] not in prog["lines"] or not syndicate.allowed_on(site, f"{item['name']} {item['niche']}"):
        return 0.0
    margin = item["price"] * (1 - prog["fee"]) - item["unit_cost"]
    if margin <= 0:
        return 0.0
    conv = rng.betavariate(prog["alpha"], prog["beta"])
    speed = 1.0 / (1 + prog["payout_days"] / 30) / (1 + prog["traction_days"] / 30)
    return round(margin * conv * speed, 4)


def route(db, live=True, now=None, rng=None, per_item=3):
    """List each winner on its best programs it isn't on yet. Joined sites go out now (syndicate); a program not
    joined yet becomes ONE owner task when it would earn more than the best joined one."""
    rng = rng or random.Random()
    progs = profile(db, now)
    actions, asks = [], {}
    for item in winners(db, now):
        ranked = sorted(((expected_profit(item, s, p, rng), s) for s, p in progs.items()), reverse=True)
        ranked = [(v, s) for v, s in ranked if v > 0][:per_item + 2]
        best_joined = max((v for v, s in ranked if progs[s]["joined"]), default=0.0)
        if item["kind"] == "product":
            p = db.one("SELECT * FROM products WHERE id=?", (item["id"],))
            d = json.loads(p["data"] or "{}") if p else {}
            done = {x.get("site") if isinstance(x, dict) else x
                    for x in (d.get("syndicated") or {}).get("auto", [])} | set(
                (d.get("syndicated") or {}).get("assist", [])) | set((d.get("syndicated") or {}).get("connect_batch", []))
            todo = [s for v, s in ranked if progs[s]["joined"] and s not in done][:per_item]
            if todo and live and p:
                listing = d.get("listing") or {"title": p["name"], "tags": []}
                sent = syndicate.after_live(db, dict(p), listing)
                actions.append({"product": p["name"], "pushed_to": todo, "result": {k: v for k, v in sent.items() if k != "ts"}})
            elif todo:
                actions.append({"product": item["name"], "would_push_to": todo})
        for v, s in ranked:
            if not progs[s]["joined"] and v > best_joined * 1.25:
                asks.setdefault(s, []).append(item["name"])
    if live and asks:
        from .board import Board
        b = Board(db)
        asked = set(db.get_setting("_program_brain_asked") or [])
        for site, names in asks.items():
            if site in asked:
                continue
            b.add_human_task("program", f"Join {site}: it would earn most for {len(names)} winner(s), e.g. {names[0][:40]}"[:90])
            asked.add(site)
        db.set_setting("_program_brain_asked", sorted(asked))
    return {"actions": actions, "join_suggestions": {s: len(n) for s, n in asks.items()}}


def scale(db, live=True, now=None):
    """Pull each type's levers for its winners, and size MIDAS's own test capacity from its real win rate."""
    from . import amplifier, config
    now = now or time.time()
    progs = profile(db, now)
    done = []
    for item in winners(db, now):
        if item["kind"] != "product" or item["tier"] != "hero":
            continue
        kinds = {progs[s]["type"] for s in progs if progs[s]["joined"] and item["avenue"] in progs[s]["lines"]}
        levers = []
        for k in kinds:
            levers += [lv for lv in TYPES[k]["levers"] if lv not in levers]
        if live and ("variants" in levers or "spinoff_designs" in levers or "bundle" in levers):
            try:
                amplifier.spinoffs(db, item["id"], now)        # variants / sibling designs / bundles, once per 14 days
            except Exception:
                pass
        done.append({"product": item["name"], "levers": levers[:6]})
    # Test capacity follows the real win rate over 60 days: more shots when winners come, fewer when they don't.
    s = config.all_settings(db)
    try:
        tried = db.one("SELECT COUNT(*) c FROM products WHERE created>?", (now - 60 * DAY,))["c"]
        won = db.one("""SELECT COUNT(DISTINCT product_id) c FROM ledger WHERE kind='revenue' AND simulated=0
                        AND ts>?""", (now - 60 * DAY,))["c"]
    except Exception:
        tried = won = 0
    cap = s["max_active_tests"]
    if tried >= 20:
        rate = won / tried
        if rate >= 0.10:
            cap = min(200, int(cap * 1.25) + 1)
        elif rate < 0.02:
            cap = max(10, int(cap * 0.8))
    if live and cap != s["max_active_tests"]:
        db.set_setting("max_active_tests", cap)
    return {"levers": done, "max_active_tests": cap, "win_rate_60d": round(won / tried, 3) if tried else None}


def run(db, live=True, now=None, rng=None):
    out = {"route": route(db, live, now, rng), "scale": scale(db, live, now)}
    db.set_setting("program_brain_last", {"ts": time.time(), "summary": {
        "pushed": len(out["route"]["actions"]), "join_suggestions": out["route"]["join_suggestions"],
        "max_active_tests": out["scale"]["max_active_tests"]}})
    return out


def summary(db):
    progs = profile(db)
    joined = {s: p for s, p in progs.items() if p["joined"]}
    return {"joined": {s: {"type": p["type"], "orders_30d": p["orders_30d"], "revenue_30d": p["revenue_30d"],
                           "levers": p["levers"][:3]} for s, p in joined.items()},
            "available": sorted(s for s, p in progs.items() if not p["joined"]),
            "winners": [{"name": w["name"], "tier": w["tier"], "why": w["why"]} for w in winners(db)],
            "last_run": db.get_setting("program_brain_last")}
