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

Fully looped and self-learning (learn() runs before every route/scale):
  * every push (product -> site) and every lever pulled is recorded with the revenue baseline before it;
  * once the program type's traction window has passed, the result is measured from the ledger and teaches:
      - how well each product LINE sells on each SITE (Beta posterior per line x site, shrunk toward the site),
      - which LEVERS actually lift sales on each program TYPE (Beta posterior; levers are then chosen by
        Thompson sampling instead of a fixed order),
      - each type's real traction time (days from listing to first sale);
  * self-evolving policy: the brain's own settings (how hard it discounts slow programs, how many programs per
    winner, when a new program is worth joining, how much it explores, how fast test capacity grows or shrinks) form
    a GENOME. Every 14 days the running genome is scored on real profit per day, a mutated challenger takes the next
    window, and the better one is kept (bounded, every version stored, revertible).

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


GENOME_DEFAULT = {"speed_weight": 1.0, "per_item": 3, "join_bar": 1.25, "explore": 0.10, "cap_up": 1.25,
                  "cap_down": 0.80}
GENOME_BOUNDS = {"speed_weight": (0.3, 2.0), "per_item": (1, 6), "join_bar": (1.0, 2.5), "explore": (0.0, 0.3),
                 "cap_up": (1.05, 1.6), "cap_down": (0.6, 0.95)}
EVOLVE_DAYS = 14


def ensure(db):
    db.x("""CREATE TABLE IF NOT EXISTS pb_actions (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, product_id INTEGER,
            site TEXT, ptype TEXT, avenue TEXT, action TEXT, lever TEXT, baseline REAL, window_days INTEGER,
            evaluated INTEGER DEFAULT 0, outcome REAL, sold INTEGER, first_sale_days REAL)""")
    db.x("""CREATE TABLE IF NOT EXISTS pb_genome (id INTEGER PRIMARY KEY AUTOINCREMENT, started REAL, ended REAL,
            genome TEXT, profit_per_day REAL, status TEXT)""")


def _rev(db, pid, start, end, site=None):
    """Real revenue for a product in [start, end), optionally only from one site (ledger notes name the site)."""
    try:
        rows = db.q("SELECT amount, note, ts FROM ledger WHERE kind='revenue' AND simulated=0 AND product_id=? "
                    "AND ts>=? AND ts<?", (pid, start, end))
    except Exception:
        return 0.0, None
    total, first = 0.0, None
    for r in rows:
        if site and syndicate.site_from_source((r["note"] or "").split(" sale")[0]) != site:
            continue
        total += r["amount"] or 0
        first = r["ts"] if first is None else min(first, r["ts"])
    return total, first


def record(db, product_id, site, ptype, avenue, action, lever="", now=None):
    ensure(db)
    now = now or time.time()
    window = max(7, min(45, learned_traction(db).get(ptype, TYPES[ptype]["traction"])))
    base, _ = _rev(db, product_id, now - window * DAY, now, site if action == "push" else None)
    db.x("""INSERT INTO pb_actions(ts,product_id,site,ptype,avenue,action,lever,baseline,window_days)
            VALUES(?,?,?,?,?,?,?,?,?)""", (now, product_id, site, ptype, avenue, action, lever, base, window))


def observe(db, now=None):
    """Measure every action whose window has passed. Returns how many were graded."""
    ensure(db)
    now = now or time.time()
    graded = 0
    for a in db.q("SELECT * FROM pb_actions WHERE evaluated=0 AND ts + window_days*86400 <= ?", (now,)):
        end = a["ts"] + a["window_days"] * DAY
        after, first = _rev(db, a["product_id"], a["ts"], end, a["site"] if a["action"] == "push" else None)
        outcome = after - (a["baseline"] or 0)
        db.x("UPDATE pb_actions SET evaluated=1, outcome=?, sold=?, first_sale_days=? WHERE id=?",
             (round(outcome, 2), int(after > 0), round((first - a["ts"]) / DAY, 1) if first else None, a["id"]))
        graded += 1
    return graded


def fit_posteriors(db):
    """(avenue, site) -> [alpha, beta] from graded pushes; levers: (ptype, lever) -> [alpha, beta] (lift > 0)."""
    ensure(db)
    fit, lev = {}, {}
    for r in db.q("SELECT avenue, site, sold FROM pb_actions WHERE evaluated=1 AND action='push'"):
        ab = fit.setdefault((r["avenue"], r["site"]), [1, 1])
        ab[0 if r["sold"] else 1] += 1
    for r in db.q("SELECT ptype, lever, outcome FROM pb_actions WHERE evaluated=1 AND action='lever'"):
        ab = lev.setdefault((r["ptype"], r["lever"]), [1, 1])
        ab[0 if (r["outcome"] or 0) > 0 else 1] += 1
    return fit, lev


def learned_traction(db):
    """Median days to first sale per program type, from pushes that sold (needs 3+)."""
    try:
        rows = db.q("SELECT ptype, first_sale_days FROM pb_actions WHERE sold=1 AND first_sale_days IS NOT NULL")
    except Exception:
        return {}
    by = {}
    for r in rows:
        by.setdefault(r["ptype"], []).append(r["first_sale_days"])
    return {k: sorted(v)[len(v) // 2] for k, v in by.items() if len(v) >= 3}


def genome(db):
    g = dict(GENOME_DEFAULT)
    g.update(db.get_setting("program_brain_genome") or {})
    return g


def _mutate(g, rng):
    out = dict(g)
    for k, (lo, hi) in GENOME_BOUNDS.items():
        if rng.random() < 0.5:
            span = (hi - lo) * 0.15
            v = out[k] + rng.uniform(-span, span)
            out[k] = int(round(min(hi, max(lo, v)))) if isinstance(GENOME_DEFAULT[k], int) else round(min(hi, max(lo, v)), 3)
    return out


def _profit_per_day(db, start, end):
    try:
        rev = db.one("SELECT COALESCE(SUM(amount),0) s FROM ledger WHERE kind='revenue' AND simulated=0 AND ts>=? AND ts<?",
                     (start, end))["s"]
        cost = db.one("""SELECT COALESCE(SUM(ABS(amount)),0) s FROM ledger WHERE kind IN ('ad_spend','cogs','fee')
                         AND simulated=0 AND ts>=? AND ts<?""", (start, end))["s"]
    except Exception:
        return 0.0
    return (rev - cost) / max(1.0, (end - start) / DAY)


def evolve(db, now=None, rng=None):
    """Every EVOLVE_DAYS: score the running genome on real profit/day, keep the better of it and the last champion,
    then start a mutated challenger. Returns what happened."""
    ensure(db)
    now = now or time.time()
    rng = rng or random.Random()
    cur = db.one("SELECT * FROM pb_genome WHERE status='running' ORDER BY id DESC LIMIT 1")
    if not cur:
        db.x("INSERT INTO pb_genome(started,genome,status) VALUES(?,?, 'running')", (now, json.dumps(genome(db))))
        return {"started": genome(db)}
    if now - cur["started"] < EVOLVE_DAYS * DAY:
        return {"running": json.loads(cur["genome"]), "days": round((now - cur["started"]) / DAY, 1)}
    score = round(_profit_per_day(db, cur["started"], now), 4)
    db.x("UPDATE pb_genome SET ended=?, profit_per_day=?, status='scored' WHERE id=?", (now, score, cur["id"]))
    champ = db.one("SELECT * FROM pb_genome WHERE status='champion' ORDER BY id DESC LIMIT 1")
    if not champ or score >= (champ["profit_per_day"] or 0):
        if champ:
            db.x("UPDATE pb_genome SET status='retired' WHERE id=?", (champ["id"],))
        db.x("UPDATE pb_genome SET status='champion' WHERE id=?", (cur["id"],))
        best, kept = json.loads(cur["genome"]), "challenger"
    else:
        best, kept = json.loads(champ["genome"]), "champion"
    nxt = _mutate(best, rng)
    db.set_setting("program_brain_genome", nxt)
    db.x("INSERT INTO pb_genome(started,genome,status) VALUES(?,?, 'running')", (now, json.dumps(nxt)))
    return {"scored": score, "kept": kept, "next": nxt}


def choose_levers(db, ptypes, rng, n=4):
    """Levers for these program types, ordered by a Thompson draw from what lifted sales before."""
    _, lev = fit_posteriors(db)
    cands = {}
    for k in ptypes:
        for i, lv in enumerate(TYPES[k]["levers"]):
            a, b = lev.get((k, lv), [1, 1])
            prior = 1.0 - i * 0.05                       # untested: keep the hand-written order as a mild prior
            cands[(k, lv)] = max(cands.get((k, lv), 0), rng.betavariate(a, b) * prior)
    return [kv for kv, _ in sorted(cands.items(), key=lambda kv: -kv[1])][:n]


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
    traction = learned_traction(db)
    sites = set(syndicate.SITES) | on | set(stats)
    out = {}
    for site in sorted(sites):
        kind = classify(site)
        t = TYPES[kind]
        s = stats.get(site, {"orders": 0, "revenue": 0.0, "products": set()})
        n_listed = max(listed.get(site, 0), len(s["products"]))
        out[site] = {"type": kind, "joined": site in on or site in stats or site == "Shopify",
                     "fee": t["fee"], "payout_days": t["payout"], "traction_days": traction.get(kind, t["traction"]),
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


def expected_profit(item, site, prog, rng=None, learned=None, gen=None):
    """Profit per listing-day on this program: (price x (1-fee) - cost) x sampled conversion, discounted by how long
    the program takes to pay and to get traction. 0 when the line doesn't fit or the site refuses the product."""
    rng = rng or random
    if item["avenue"] not in prog["lines"] or not syndicate.allowed_on(site, f"{item['name']} {item['niche']}"):
        return 0.0
    margin = item["price"] * (1 - prog["fee"]) - item["unit_cost"]
    if margin <= 0:
        return 0.0
    fa, fb = (learned or {}).get((item["avenue"], site), [1, 1])
    conv = rng.betavariate(prog["alpha"] + fa - 1, prog["beta"] + fb - 1)     # site prior + this line's own record
    w = (gen or GENOME_DEFAULT)["speed_weight"]
    speed = (1.0 / (1 + prog["payout_days"] / 30) / (1 + prog["traction_days"] / 30)) ** w
    return round(margin * conv * speed, 4)


def route(db, live=True, now=None, rng=None, per_item=None):
    """List each winner on its best programs it isn't on yet. Joined sites go out now (syndicate); a program not
    joined yet becomes ONE owner task when it would earn more than the best joined one."""
    rng = rng or random.Random()
    now = now or time.time()
    gen = genome(db)
    per_item = per_item or int(gen["per_item"])
    learned, _ = fit_posteriors(db)
    progs = profile(db, now)
    actions, asks = [], {}
    for item in winners(db, now):
        ranked = sorted(((expected_profit(item, s, p, rng, learned, gen), s) for s, p in progs.items()), reverse=True)
        ranked = [(v, s) for v, s in ranked if v > 0][:per_item + 2]
        if rng.random() < gen["explore"]:                     # explore: one fitting joined site outside the top picks
            spare = [s for s, p in progs.items() if p["joined"] and s not in {x for _, x in ranked}
                     and expected_profit(item, s, p, rng, learned, gen) > 0]
            if spare:
                ranked.append((0.0001, rng.choice(spare)))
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
                for site in todo:
                    record(db, p["id"], site, progs[site]["type"], p["avenue"], "push", now=now)
                actions.append({"product": p["name"], "pushed_to": todo, "result": {k: v for k, v in sent.items() if k != "ts"}})
            elif todo:
                actions.append({"product": item["name"], "would_push_to": todo})
        for v, s in ranked:
            if not progs[s]["joined"] and v > best_joined * gen["join_bar"]:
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


def scale(db, live=True, now=None, rng=None):
    """Pull each type's levers for its winners (best-learned first), and size MIDAS's own test capacity from its
    real win rate."""
    from . import amplifier, config
    now = now or time.time()
    rng = rng or random.Random()
    gen = genome(db)
    progs = profile(db, now)
    done = []
    for item in winners(db, now):
        if item["kind"] != "product" or item["tier"] != "hero":
            continue
        kinds = {progs[s]["type"] for s in progs if progs[s]["joined"] and item["avenue"] in progs[s]["lines"]}
        picked = choose_levers(db, kinds, rng, n=2)           # best-learned levers first (Thompson sampling)
        pulled = []
        for ptype, lever in picked:
            if _recent_lever(db, item["id"], lever, now):
                continue                                       # one pull per lever per window, so results stay readable
            if live and _pull(db, item, lever, now):
                record(db, item["id"], "", ptype, item["avenue"], "lever", lever, now=now)
                pulled.append(lever)
        done.append({"product": item["name"], "pulled": pulled, "considered": [lv for _, lv in picked]})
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
            cap = min(200, int(cap * gen["cap_up"]) + 1)
        elif rate < 0.02:
            cap = max(10, int(cap * gen["cap_down"]))
    if live and cap != s["max_active_tests"]:
        db.set_setting("max_active_tests", cap)
    return {"levers": done, "max_active_tests": cap, "win_rate_60d": round(won / tried, 3) if tried else None}


SPINOFF_LEVERS = {"variants", "spinoff_designs", "bundle", "series", "editions", "mockup_refresh"}
AMPLIFIER_LEVERS = {"content", "short_video", "seasonal_pushes", "comparison_pages", "seo_pages"}
OWNER_LEVERS = {"deals", "creator_samples", "live", "a_plus_content", "supplier_backup", "upsell", "email"}


def _recent_lever(db, pid, lever, now):
    ensure(db)
    row = db.one("SELECT MAX(ts) t FROM pb_actions WHERE product_id=? AND lever=?", (pid, lever))
    return bool(row and row["t"] and now - row["t"] < 14 * DAY)


def _pull(db, item, lever, now):
    """Do one lever for one winner. Returns True when something was actually done (or asked of the owner)."""
    from . import amplifier
    try:
        if lever in SPINOFF_LEVERS:
            return bool(amplifier.spinoffs(db, item["id"], now))
        if lever == "price_test":
            from . import experiments
            p = item["price"]
            experiments.create(db, item["id"], "price", [p, round(p * 1.15, 2)], unit_cost=item["unit_cost"])
            return True
        if lever in AMPLIFIER_LEVERS:
            heroes = set((db.get_setting("amplified") or {}).keys())
            return str(item["id"]) in heroes or item["id"] in heroes    # the amplifier's daily posts carry it
        if lever == "ads_from_profit":
            return True                                         # the allocator funds it from real profit only
        if lever in OWNER_LEVERS:
            from .board import Board
            Board(db).add_human_task("lever", f"{lever.replace('_', ' ')} for winner '{item['name'][:40]}'"[:90])
            return True
    except Exception:
        return False
    return False


def learn(db, now=None, rng=None):
    """The loop's learning step: grade finished actions, then evolve the policy genome."""
    graded = observe(db, now)
    return {"graded": graded, "evolution": evolve(db, now, rng), "traction": learned_traction(db)}


def run(db, live=True, now=None, rng=None):
    learned = learn(db, now, rng) if live else {}
    out = {"learn": learned, "route": route(db, live, now, rng), "scale": scale(db, live, now, rng)}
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
            "last_run": db.get_setting("program_brain_last"), "genome": genome(db),
            "learned_levers": {f"{k[0]}:{k[1]}": v for k, v in fit_posteriors(db)[1].items()}}
