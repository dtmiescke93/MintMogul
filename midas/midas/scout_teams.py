"""Scout teams: three bots per industry that work together, and pick the best products to sell.

Every industry (34 and growing with new niches) gets a team of three:
  FINDER     finds US distributors. It doesn't run a fixed list: each search query is a Beta posterior on "leads to a
             vetted supplier", chosen by Thompson sampling, and it writes NEW queries for what the merchant needs.
  INSPECTOR  the triple fake check before anything counts:
               1. independent corroboration (BBB, complaints, registries; never the supplier's own word),
               2. the supplier's own site (US address, wholesale terms, scam payment terms),
               3. price sanity: wholesale prices far below what the same item sells for are a counterfeit sign.
             Its verdicts go back to the finder as query quality.
  MERCHANT   reads vetted suppliers' catalogs and ranks their products: real demand (market intel, best-seller
             feeds, retail candidates with sold counts) x margin after fees x supplier trust x rules. It posts
             "need a supplier for X" to the finder and hands products that fit other industries to those teams.
The teams talk through one shared board (scout_board). A coordinator splits the day's search budget across teams by
demand and by what each team is missing (no suppliers -> finder; unchecked leads -> inspector; vetted suppliers ->
merchant). Across all teams the best products go to the AI council (when available) and the winners become
opportunities for the normal pipeline (guardrails, board, launch; buying stock still needs the owner's yes).
Learning: products a team promoted that later earn real money raise that team's merchant weight; query posteriors
learn from the inspector; the distributor signal weights keep learning from the owner's approve / reject.
"""
import json
import random
import time

from . import distributor_scouts as ds, guardrails, sourcing_graph as sg

DAY = 86400
ROLES = ("finder", "inspector", "merchant")
FEE = 0.15                                   # typical marketplace referral fee used for margin
MIN_MARGIN = 0.25
PRICE_FLOOR = 0.25                           # wholesale under 25% of the selling price = counterfeit warning


def ensure(db):
    ds.ensure(db)
    sg.ensure(db)
    db.x("""CREATE TABLE IF NOT EXISTS scout_board (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, industry TEXT,
            from_role TEXT, to_industry TEXT, to_role TEXT, kind TEXT, payload TEXT, done INTEGER DEFAULT 0)""")
    db.x("""CREATE TABLE IF NOT EXISTS scout_queries (industry TEXT, query TEXT, alpha REAL DEFAULT 1,
            beta REAL DEFAULT 1, uses INTEGER DEFAULT 0, origin TEXT, PRIMARY KEY(industry, query))""")
    db.x("""CREATE TABLE IF NOT EXISTS scout_picks (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, industry TEXT,
            product_id INTEGER, title TEXT, score REAL, demand REAL, margin REAL, trust REAL, opportunity_id INTEGER,
            outcome REAL)""")


def team(key):
    return [f"{role}:{key}" for role in ROLES]


def all_bots():
    return [b for k in ds.SCOUTS for b in team(k)]


def post(db, industry, from_role, to_role, kind, payload, to_industry=None):
    db.x("INSERT INTO scout_board(ts,industry,from_role,to_industry,to_role,kind,payload) VALUES(?,?,?,?,?,?,?)",
         (time.time(), industry, from_role, to_industry or industry, to_role, kind, json.dumps(payload)[:4000]))


def inbox(db, industry, role, kind=None):
    rows = db.q("SELECT * FROM scout_board WHERE to_industry=? AND to_role=? AND done=0" +
                (" AND kind=?" if kind else "") + " ORDER BY ts", (industry, role, kind) if kind else (industry, role))
    for r in rows:
        db.x("UPDATE scout_board SET done=1 WHERE id=?", (r["id"],))
    return [dict(r, payload=json.loads(r["payload"] or "{}")) for r in rows]


# ------------------------------------------------------------------------------------------------ FINDER
def _seed_queries(db, key):
    for q in ds.SCOUTS[key]["queries"]:
        db.x("INSERT OR IGNORE INTO scout_queries(industry,query,origin) VALUES(?,?,'built-in')", (key, q))


def finder(db, key, search, budget, rng, n=2):
    """Run the n most promising queries (Thompson draw), including ones the merchant asked for."""
    _seed_queries(db, key)
    for msg in inbox(db, key, "finder", "need_supplier"):
        topic = msg["payload"].get("topic", "")[:60]
        if topic:
            db.x("INSERT OR IGNORE INTO scout_queries(industry,query,origin) VALUES(?,?,'merchant')",
                 (key, f'"{topic}" wholesale distributor USA'))
    rows = db.q("SELECT * FROM scout_queries WHERE industry=?", (key,))
    ranked = sorted(rows, key=lambda r: -rng.betavariate(r["alpha"], r["beta"]))[:n]
    queries = [r["query"] for r in ranked]
    if str(db.get_setting("intl_scouting") if db.get_setting("intl_scouting") is not None else "on").lower() in (
            "1", "true", "on", "yes") and rng.random() < 0.15:
        from . import intl_suppliers                          # now and then: strong overseas options to SHOW the owner
        queries.append(rng.choice(intl_suppliers.queries_for(key)))
    if not queries:
        return {"ran": 0}
    out = ds.run_scout(db, key, search=search, budget=budget, verify_new=False, queries=queries)
    for q in queries:
        db.x("UPDATE scout_queries SET uses=uses+1 WHERE industry=? AND query=?", (key, q))
    leads = db.q("SELECT id FROM distributors WHERE found_by=? AND status='lead' AND (verified_at IS NULL OR verified_at=0)",
                 (key,))
    if leads:
        post(db, key, "finder", "inspector", "new_leads", {"ids": [r["id"] for r in leads][:20]})
    return {"queries": queries, **{k: v for k, v in out.items() if k != "scout"}}


# ------------------------------------------------------------------------------------------------ INSPECTOR
def price_check(db, dist_id):
    """Third check: the supplier's prices vs what the same products sell for. Returns red-flag notes."""
    notes = []
    try:
        prods = db.q("SELECT title, price FROM distributor_products WHERE distributor_id=? AND price>0", (dist_id,))
        cands = db.q("SELECT title, sale_price FROM retail_candidates WHERE sale_price>0 LIMIT 2000")
    except Exception:
        return notes
    for p in prods:
        best = max(cands, key=lambda c: sg._overlap(c["title"], p["title"]), default=None)
        if best and sg._overlap(best["title"], p["title"]) >= 0.6 and p["price"] < best["sale_price"] * PRICE_FLOOR:
            notes.append(f"price too low: ${p['price']:.2f} vs ${best['sale_price']:.2f} retail ({p['title'][:40]})")
    return notes


def _query_feedback(db, row):
    try:
        q = (json.loads(row.get("evidence") or "{}") or {}).get("query")
    except Exception:
        q = None
    if not q:
        return
    good = row["status"] in ("vetted", "approved")
    bad = row["status"] in ("flagged", "rejected")
    if good or bad:
        db.x(f"UPDATE scout_queries SET {'alpha' if good else 'beta'}={'alpha' if good else 'beta'}+1 "
             "WHERE industry=? AND query=?", (row["found_by"], q))


def inspector(db, key, search, budget, n=3, reader=None):
    """Triple-check this industry's best unchecked leads, then tell the finder which queries found real suppliers."""
    asked = [i for m in inbox(db, key, "inspector", "new_leads") for i in m["payload"].get("ids", [])]
    rows = db.q("""SELECT * FROM distributors WHERE found_by=? AND status='lead' AND score>=45
                   AND (verified_at IS NULL OR verified_at=0) ORDER BY score DESC LIMIT ?""", (key, n))
    ids = list(dict.fromkeys(asked + [r["id"] for r in rows]))[:n]
    checked = []
    for i in ids:
        row = db.one("SELECT * FROM distributors WHERE id=?", (i,))
        if not row:
            continue
        after = ds.verify(db, row, search, budget, reader=reader)            # checks 1 and 2
        notes = price_check(db, i)                                           # check 3
        if notes and after:
            flags = sorted(set(json.loads(after["red_flags"] or "[]")) | {"price too low"})
            db.x("UPDATE distributors SET red_flags=?, status='flagged', notes=? WHERE id=?",
                 (json.dumps(flags), ("; ".join(notes))[:900], i))
            after = db.one("SELECT * FROM distributors WHERE id=?", (i,))
        if after:
            _query_feedback(db, after)
            checked.append({"domain": after["domain"], "status": after["status"]})
            if after["status"] == "vetted":
                post(db, key, "inspector", "merchant", "vetted", {"id": i, "domain": after["domain"]})
    return {"checked": checked}


# ------------------------------------------------------------------------------------------------ MERCHANT
def _demand_for(db, title):
    """0..~3: market intel topic strength + best-seller feed hits + real sold counts for this product."""
    d = 0.0
    try:
        for t in db.q("SELECT label, opportunity FROM intel_topics WHERE opportunity>0 ORDER BY opportunity DESC LIMIT 300"):
            if sg._overlap(t["label"], title) >= 0.5 or sg._overlap(title, t["label"]) >= 0.5:
                d = max(d, float(t["opportunity"]) * 2)
        hits = db.one("""SELECT COUNT(*) c FROM intel_obs WHERE source LIKE 'bestsellers:%' AND ts>?
                         AND term LIKE ?""", (time.time() - 30 * DAY, f"%{' '.join(sg._short(title, 2).split()[:2])}%"))
        d += min(1.0, (hits["c"] if hits else 0) / 5)
    except Exception:
        pass
    try:
        for c in db.q("SELECT title, sold_30d FROM retail_candidates WHERE sold_30d>0 LIMIT 2000"):
            if sg._overlap(c["title"], title) >= 0.6:
                d += min(1.0, c["sold_30d"] / 500)
                break
    except Exception:
        pass
    return round(d, 3)


def _market_price(db, title):
    try:
        best = max(db.q("SELECT title, sale_price FROM retail_candidates WHERE sale_price>0 LIMIT 2000"),
                   key=lambda c: sg._overlap(c["title"], title), default=None)
    except Exception:
        return 0.0
    return best["sale_price"] if best and sg._overlap(best["title"], title) >= 0.6 else 0.0


def _merchant_weight(db, key):
    """Learned: how often this team's picks went on to earn real money (Beta mean x2, 1.0 = no data)."""
    st = (db.get_setting("scout_team_stats") or {}).get(key, {})
    hit, miss = st.get("hit", 0), st.get("miss", 0)
    return 2 * (1 + hit) / (2 + hit + miss)


def rank_products(db, key, limit=10):
    """This industry's best products at its trusted suppliers, scored and explained."""
    from . import intl_suppliers
    intl_suppliers.ensure(db)
    # US suppliers, plus overseas ones ONLY when the owner approved them as international (landed cost applies)
    rows = db.q("""SELECT p.*, d.score dscore, d.status dstatus, d.domain, d.ship_rate FROM distributor_products p
                   JOIN distributors d ON d.id=p.distributor_id
                   WHERE ((d.status IN ('vetted','approved') AND d.us_confirmed=1) OR d.status='approved_international')
                   AND p.area=? AND p.status='idea'""", (key,))
    w = _merchant_weight(db, key)
    out = []
    for r in rows:
        ok, why = guardrails.check_product(r["title"], key, avenue="dropshipping")
        if not ok:
            continue
        demand = _demand_for(db, r["title"])
        sell = _market_price(db, r["title"])
        cost = float(r["price"] or 0)
        if r["dstatus"] == "approved_international" and cost:
            cost = intl_suppliers.landed(db, cost, r["ship_rate"])
        margin = (sell * (1 - FEE) - cost) / sell if sell and cost else 0.35     # unknown prices: a cautious prior
        if margin < MIN_MARGIN:
            continue
        trust = min(1.0, (r["dscore"] or 0) / 100) * {"approved": 1.15, "approved_international": 0.9}.get(r["dstatus"], 1.0)
        score = round((0.3 + demand) * margin * trust * w, 4)
        out.append({"product_id": r["id"], "title": r["title"], "url": r["url"], "supplier": r["domain"],
                    "score": score, "demand": demand, "margin": round(margin, 2), "trust": round(trust, 2),
                    "sell_price": sell or None, "cost": cost or None, "note": why})
    return sorted(out, key=lambda x: -x["score"])[:limit]


def merchant(db, key, search, budget, rng, limit=5):
    """Scan newly vetted suppliers, rank this industry's products, ask the finder for missing suppliers, and share
    products that fit other industries."""
    for msg in inbox(db, key, "merchant", "vetted"):
        d = db.one("SELECT * FROM distributors WHERE id=?", (msg["payload"].get("id"),))
        if d:
            sg.scan_distributor(db, d, search, budget)
    for msg in inbox(db, key, "merchant", "shared_product"):
        db.x("UPDATE distributor_products SET area=? WHERE id=? AND area<>?",
             (key, msg["payload"].get("product_id"), key))
    ranked = rank_products(db, key, limit)
    # topics with demand but no trusted supplier in this industry -> the finder looks for one
    try:
        hot = db.q("SELECT label FROM intel_topics WHERE opportunity>=0.5 ORDER BY opportunity DESC LIMIT 40")
    except Exception:
        hot = []
    covered = " ".join(r["title"] for r in ranked).lower()
    for t in hot:
        if key in ds.areas_for(t["label"]) and t["label"].lower() not in covered:
            post(db, key, "merchant", "finder", "need_supplier", {"topic": t["label"]})
            break
    for r in ranked[:3]:                                     # products that also fit other industries
        for other in ds.areas_for(r["title"]):
            if other != key and other in ds.SCOUTS:
                post(db, key, "merchant", "merchant", "shared_product", {"product_id": r["product_id"]}, other)
    return ranked


# ------------------------------------------------------------------------------------------------ COORDINATOR
def _needs(db, key):
    lead = db.one("SELECT COUNT(*) c FROM distributors WHERE found_by=? AND status='lead' AND score>=45 "
                  "AND (verified_at IS NULL OR verified_at=0)", (key,))["c"]
    trusted = db.one("SELECT COUNT(*) c FROM distributors WHERE areas LIKE ? AND status IN ('vetted','approved')",
                     (f'%"{key}"%',))["c"]
    return {"leads": lead, "trusted": trusted}


def _brief(db):
    try:
        from . import toolsense
        b = toolsense.saved_brief(db)
        return f"\n\n{b}" if b else ""
    except Exception:
        return ""


def promote(db, picks, top=5, ask=None):
    """Across every team: the council chooses (if any AI is available), winners become opportunities."""
    if not picks:
        return []
    chosen = picks[:top]
    try:
        from . import council
        if council.available() or ask:
            listing = "\n".join(f"- {p['title']} (supplier {p['supplier']}, margin {p['margin']}, demand {p['demand']})"
                                for p in picks[:20])
            voted = council.deliberate(
                db, "scout_team_pick",
                f"Pick the products most likely to sell profitably on US marketplaces from these vetted-supplier "
                f"items. Answer JSON {{\"items\": [{{\"title\": exact title, \"why\": short reason}}]}}.\n{listing}"
                + _brief(db),
                "real buyer demand, margin after fees, low return/complaint risk, genuine and unbranded or authorized",
                ask=ask)
            if voted:
                names = [v.get("title", "") for v in voted]
                chosen = sorted(picks, key=lambda p: min((i for i, n in enumerate(names)
                                                          if sg._overlap(n, p["title"]) >= 0.6), default=99))[:top]
    except Exception:
        pass
    out = []
    for p in chosen:
        if db.one("SELECT id FROM opportunities WHERE title=?", (p["title"][:160],)):
            continue
        price = p["sell_price"] or 0
        oid = db.insert("opportunities", title=p["title"][:160], avenue="dropshipping", niche=p["industry"],
                        source="scout_teams", signal=p["demand"], score=min(1.0, 0.55 + p["score"]),
                        est_margin=p["margin"], est_price=price, est_cost=p["cost"] or 0, status="queued",
                        reason=f"vetted supplier {p['supplier']}; margin {p['margin']}; demand {p['demand']}")
        db.x("UPDATE distributor_products SET status='picked' WHERE id=?", (p["product_id"],))
        db.x("""INSERT INTO scout_picks(ts,industry,product_id,title,score,demand,margin,trust,opportunity_id)
                VALUES(?,?,?,?,?,?,?,?,?)""", (time.time(), p["industry"], p["product_id"], p["title"], p["score"],
                                                p["demand"], p["margin"], p["trust"], oid))
        out.append({"title": p["title"], "industry": p["industry"], "opportunity_id": oid})
    return out


def learn(db, now=None):
    """Picks 60+ days old: did a product launched from them earn real money? Teaches each team's merchant weight."""
    now = now or time.time()
    stats = db.get_setting("scout_team_stats") or {}
    for p in db.q("SELECT * FROM scout_picks WHERE outcome IS NULL AND ts<?", (now - 60 * DAY,)):
        try:
            rev = db.one("""SELECT COALESCE(SUM(l.amount),0) s FROM ledger l JOIN products pr ON pr.id=l.product_id
                            WHERE pr.opportunity_id=? AND l.kind='revenue' AND l.simulated=0""", (p["opportunity_id"],))["s"]
        except Exception:
            rev = 0
        st = stats.setdefault(p["industry"], {"hit": 0, "miss": 0})
        st["hit" if rev > 0 else "miss"] += 1
        db.x("UPDATE scout_picks SET outcome=? WHERE id=?", (rev, p["id"]))
    db.set_setting("scout_team_stats", stats)
    return stats


def run(db, search=None, teams=None, rng=None, reader=None, ask=None):
    """The daily round: pick the teams that matter most, give each role what it needs, then promote the best."""
    ensure(db)
    rng = rng or random.Random()
    search = search or ds._search
    ds.sync_niche_scouts(db)
    try:
        from . import known_distributors                   # owner's dropship distributors, checked like any lead
        known_distributors.seed(db)
    except Exception as e:  # noqa: BLE001
        db.log("warn", "scouts", f"known list skipped: {str(e)[:100]}")
    budget = ds.Budget(db)
    learn(db)
    rechecked = ds.recheck(db, search, budget)               # suppliers that pass today can still go bad later
    rounds, picks = [], []
    teams = teams or max(4, min(len(ds.SCOUTS), budget.limit // 6))   # more free searches -> more teams a day
    for key in ds.plan(db, teams):
        need = _needs(db, key)
        r = {"industry": key, "need": need}
        if need["leads"]:
            r["inspector"] = inspector(db, key, search, budget, reader=reader)
        if need["trusted"] < 3 or not need["leads"]:
            r["finder"] = finder(db, key, search, budget, rng)
        ranked = merchant(db, key, search, budget, rng)
        r["best"] = ranked[:3]
        picks += [dict(x, industry=key) for x in ranked]
        rounds.append(r)
        try:
            from . import toolsense
            found = (len(r.get("finder") or []) if isinstance(r.get("finder"), list) else toolsense.size_of(r.get("finder")))
            toolsense.record(db, "team", key, True, 0, found + len(ranked), variant="round")
        except Exception:
            pass
    picks.sort(key=lambda x: -x["score"])
    promoted = promote(db, picks, ask=ask)
    db.set_setting("scout_teams_last", {"ts": time.time(), "teams": [r["industry"] for r in rounds],
                                        "promoted": [p["title"] for p in promoted]})
    try:
        from . import distributor_fit                      # does it do EXACTLY our model? (top 10 first)
        fit = distributor_fit.tick(db, search=(lambda q: search(q, 8)) if search is not ds._search else None)
    except Exception as e:  # noqa: BLE001
        fit = {"error": str(e)[:100]}
    return {"teams": rounds, "promoted": promoted, "rechecked": rechecked, "searches_used": budget.used,
            "bots": len(all_bots()), "fit": fit}


def best(db, limit=20):
    """The best products across every industry right now (no searches, no changes)."""
    ensure(db)
    out = []
    for key in ds.SCOUTS:
        out += [dict(x, industry=key) for x in rank_products(db, key, 5)]
    return sorted(out, key=lambda x: -x["score"])[:limit]


def summary(db):
    ensure(db)
    return {"bots": len(all_bots()), "industries": len(ds.SCOUTS), "roles": list(ROLES),
            "board_open": db.one("SELECT COUNT(*) c FROM scout_board WHERE done=0")["c"],
            "learned_queries": db.one("SELECT COUNT(*) c FROM scout_queries WHERE uses>0")["c"],
            "team_stats": db.get_setting("scout_team_stats") or {}, "last": db.get_setting("scout_teams_last"),
            "best": best(db, 10)}
