"""Experiment lab: Bayesian A/B/n tests for prices, titles, thumbnails and ad copy.

  - Each variant's conversion rate is a Beta posterior (impressions -> orders). The objective is REVENUE per view
    (conversion x price) for price tests, conversion for everything else, so a cheaper price only wins if it
    brings in more money, not just more orders.
  - Traffic goes to variants by Thompson sampling (the likely-better one gets more traffic while still learning).
  - P(best) is estimated by Monte Carlo. A winner is called at >= 95% with enough data, or the best mean wins
    when the test hits its time limit. Price variants below the minimum profit margin are refused up front.
  - Winners are recorded and announced; applying a new price to a live listing stays an owner/channel step.
"""
import json
import random
import time

MIN_VIEWS_PER_VARIANT = 200
P_WIN = 0.95
MAX_DAYS = 21


def ensure(db):
    db.x("""CREATE TABLE IF NOT EXISTS experiments (id INTEGER PRIMARY KEY AUTOINCREMENT, product_id INTEGER, kind TEXT,
            variants TEXT, stats TEXT, status TEXT DEFAULT 'running', winner INTEGER DEFAULT -1, created REAL, decided REAL DEFAULT 0,
            note TEXT DEFAULT '')""")


def create(db, product_id, kind, variants, unit_cost=0.0, min_margin=0.25):
    """variants: list of values (prices as numbers, or strings for titles/copy). Returns the experiment row."""
    ensure(db)
    if kind not in ("price", "title", "ad_copy", "thumbnail"):
        raise ValueError("kind must be price, title, ad_copy or thumbnail")
    if len(variants) < 2:
        raise ValueError("need at least two variants")
    if kind == "price":
        bad = [v for v in variants if float(v) <= 0 or (float(v) - unit_cost) / float(v) < min_margin]
        if bad:
            raise ValueError(f"price variants under the {int(min_margin * 100)}% minimum margin: {bad}")
    stats = [{"views": 0, "orders": 0, "revenue": 0.0} for _ in variants]
    eid = db.x("INSERT INTO experiments(product_id,kind,variants,stats,created) VALUES(?,?,?,?,?)",
               (product_id, kind, json.dumps(variants), json.dumps(stats), time.time()))
    return db.one("SELECT * FROM experiments WHERE id=?", (eid,))


def _value(e, i):
    return float(json.loads(e["variants"])[i]) if e["kind"] == "price" else 1.0


def choose(db, eid, rng=None):
    """Which variant to show next (Thompson sampling on revenue per view)."""
    rng = rng or random
    e = db.one("SELECT * FROM experiments WHERE id=?", (eid,))
    if e["status"] != "running":
        return max(0, e["winner"])
    st = json.loads(e["stats"])
    draws = [rng.betavariate(1 + s["orders"], 1 + max(0, s["views"] - s["orders"])) * _value(e, i) for i, s in enumerate(st)]
    return draws.index(max(draws))


def record(db, eid, i, views=0, orders=0, revenue=0.0):
    e = db.one("SELECT * FROM experiments WHERE id=?", (eid,))
    st = json.loads(e["stats"])
    st[i]["views"] += int(views)
    st[i]["orders"] += int(orders)
    st[i]["revenue"] += float(revenue)
    db.x("UPDATE experiments SET stats=? WHERE id=?", (json.dumps(st), eid))


def p_best(e, samples=4000, rng=None):
    rng = rng or random.Random(7)
    st = json.loads(e["stats"])
    wins = [0] * len(st)
    for _ in range(samples):
        d = [rng.betavariate(1 + s["orders"], 1 + max(0, s["views"] - s["orders"])) * _value(e, i) for i, s in enumerate(st)]
        wins[d.index(max(d))] += 1
    return [w / samples for w in wins]


def evaluate(db, eid, now=None):
    e = db.one("SELECT * FROM experiments WHERE id=?", (eid,))
    if e["status"] != "running":
        return e
    now = now or time.time()
    st = json.loads(e["stats"])
    pb = p_best(e)
    best = pb.index(max(pb))
    enough = all(s["views"] >= MIN_VIEWS_PER_VARIANT for s in st)
    timed_out = now - e["created"] > MAX_DAYS * 86400
    if (enough and pb[best] >= P_WIN) or timed_out:
        means = [(1 + s["orders"]) / (2 + s["views"]) * _value(e, i) for i, s in enumerate(st)]
        win = best if not timed_out or (enough and pb[best] >= P_WIN) else means.index(max(means))
        val = json.loads(e["variants"])[win]
        note = (f"winner: {val!r} (P(best)={pb[win]:.0%})" if not timed_out else
                f"time limit: best so far {val!r} (P(best)={pb[win]:.0%})")
        db.x("UPDATE experiments SET status='decided',winner=?,decided=?,note=? WHERE id=?", (win, now, note, eid))
        try:
            db.log("info", "experiments", f"experiment {eid} ({e['kind']}, product {e['product_id']}): {note}")
        except Exception:
            pass
    return db.one("SELECT * FROM experiments WHERE id=?", (eid,))


def run(db):
    ensure(db)
    return [dict(evaluate(db, r["id"]), p_best=p_best(r)) for r in db.q("SELECT * FROM experiments WHERE status='running'")]
