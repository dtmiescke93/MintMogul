"""Winner amplifier: finds the top sellers and markets them HARD.

Who gets amplified
  hero     our own proven winners: real revenue in the last 14 days, ranked by sales velocity (last 7 days count double)
  rising   market top-sellers we carry: our live products that match a strong multi-source trend (market intel
           opportunity >= 0.45, stage rising/peak/evergreen) or a marketplace best-seller in the product pipeline
           (100+ sales in 30 days)

What "hard" means
  - extra posts every day for every amplified product (heroes 3/day, rising 2/day), each with a different hook,
    through the publisher, so they also go out on Facebook / Instagram / X / TikTok where those are switched on
  - captions from the council when an AI is up (several models, judged, compliance-checked), else proven templates
  - heroes jump the queue for the ad team and get an ad-copy experiment (council copy vs current copy)
  - your phone gets a ping when a new hero appears

What it never does
  - spend money: paid ads stay under the ad team's existing caps (wallet, +20 % per 48 h, starter limit before real
    sales); amplification only changes WHICH products get the posts and ad slots
  - post the same caption twice, or exceed its daily post ceiling (setting amplifier_max_posts, default 10)
"""
import json
import random
import time

from . import config

DAY = 86400
POSTS = {"hero": 3, "rising": 2}
HOOK_ANGLES = ["best seller", "gift idea", "problem it solves", "what buyers say", "limited season", "how people use it"]


def _overlap(a, b):
    from .market_intel import _tokens
    ta, tb = set(_tokens(a)), set(_tokens(b))
    return len(ta & tb) / max(1, min(len(ta), len(tb))) if ta and tb else 0.0


def find(db, now=None):
    now = now or time.time()
    out = {}
    try:
        rows = db.q("""SELECT p.id, p.name, p.niche,
                         SUM(CASE WHEN l.ts>? THEN l.amount ELSE 0 END) r7, SUM(l.amount) r14, COUNT(*) n
                       FROM ledger l JOIN products p ON p.id=l.product_id
                       WHERE l.kind='revenue' AND l.simulated=0 AND l.ts>? AND p.status!='killed'
                       GROUP BY p.id""", (now - 7 * DAY, now - 14 * DAY))
    except Exception:
        rows = []
    for r in sorted(rows, key=lambda r: -(r["r14"] + r["r7"]))[:8]:
        out[r["id"]] = {"tier": "hero", "name": r["name"], "why": f"${r['r14']:.0f} real sales in 14 days ({r['n']} orders)",
                        "velocity": round(r["r14"] + r["r7"], 2)}
    try:
        live = db.q("SELECT id,name,niche FROM products WHERE status IN ('live','testing','winner','scaling') LIMIT 2000")
    except Exception:
        live = []
    try:
        topics = db.q("""SELECT label,topic,opportunity,stage FROM intel_topics WHERE opportunity>=0.45
                         AND stage IN ('rising','peak','evergreen','emerging') ORDER BY opportunity DESC LIMIT 30""")
    except Exception:
        topics = []
    try:
        best = db.q("""SELECT title,sold_30d FROM retail_candidates WHERE sold_30d>=100
                       AND status NOT IN ('rejected','closed') ORDER BY sold_30d DESC LIMIT 50""")
    except Exception:
        best = []
    for p in live:
        if p["id"] in out:
            continue
        text = f"{p['name']} {p['niche'] or ''}"
        t = next((t for t in topics if _overlap(text, t["label"]) >= 0.6), None)
        b = next((b for b in best if _overlap(text, b["title"]) >= 0.6), None)
        if t or b:
            why = (f"matches {t['stage']} trend '{t['label']}' (opportunity {t['opportunity']})" if t else
                   f"marketplace best-seller ({b['sold_30d']} sold in 30 days)")
            out[p["id"]] = {"tier": "rising", "name": p["name"], "why": why,
                            "velocity": (t["opportunity"] if t else 0) + (min(1.0, b["sold_30d"] / 500) if b else 0)}
    return out


def _caption(db, p, angle, rng):
    try:
        from . import council
        if council.available():
            got = council.ad_copy(db, dict(p), angle.replace(" ", "_"), p["name"][:40], f"{p['name']} — {angle}")
            if got:
                return got["headline"], got["body"]
    except Exception:
        pass
    from . import organic
    return organic.write_content(dict(p), "pinterest", rng)


def run(db, live=True, now=None, rng=None, publish=True):
    now = now or time.time()
    rng = rng or random.Random()
    found = find(db, now)
    prev = db.get_setting("amplified") or {}
    new_heroes = [v["name"] for k, v in found.items() if v["tier"] == "hero" and str(k) not in prev]
    db.set_setting("amplified", {str(k): {"tier": v["tier"], "since": prev.get(str(k), {}).get("since", now), "why": v["why"]}
                                 for k, v in found.items()})
    if new_heroes:
        try:
            from . import notify
            notify.send("New best seller", "Amplifying: " + ", ".join(new_heroes[:3]), tags=("rocket",))
        except Exception:
            pass
    cap = int(db.get_setting("amplifier_max_posts") or 10)
    today = time.strftime("%Y-%m-%d", time.gmtime(now))
    used = (db.get_setting("amplifier_posts") or {}).get(today, 0)
    made = 0
    for pid, v in sorted(found.items(), key=lambda kv: (kv[1]["tier"] != "hero", -kv[1]["velocity"])):
        p = db.one("SELECT * FROM products WHERE id=?", (pid,))
        if not p:
            continue
        posted = {r["title"] for r in db.q("SELECT title FROM content WHERE product_id=? AND ts>?", (pid, now - 30 * DAY))} \
            if _has_ts(db) else {r["title"] for r in db.q("SELECT title FROM content WHERE product_id=?", (pid,))}
        for angle in rng.sample(HOOK_ANGLES, min(POSTS[v["tier"]], len(HOOK_ANGLES))):
            if used + made >= cap:
                break
            title, body = _caption(db, p, angle, rng)
            if title in posted:
                continue
            posted.add(title)
            cid = db.insert("content", ts=now, cycle=0, product_id=pid, channel="pinterest", marketplace="", title=title[:150],
                            body=body[:3000], status="ready" if live else "simulated")
            made += 1
            if live and publish:
                try:
                    from . import publisher
                    publisher.publish(db, cid)
                except Exception:
                    pass
        if v["tier"] == "hero" and live:
            _ad_experiment(db, p)
    db.set_setting("amplifier_posts", {today: used + made})
    return {"amplified": {str(k): v for k, v in found.items()}, "posts_made": made, "new_heroes": new_heroes}


def _has_ts(db):
    try:
        return any(r["name"] == "ts" for r in db.q("PRAGMA table_info(content)"))
    except Exception:
        return False


def _ad_experiment(db, p):
    """Council copy vs the current template copy, decided by the experiment lab (one per hero)."""
    try:
        from . import experiments, council
        experiments.ensure(db)
        if db.one("SELECT id FROM experiments WHERE product_id=? AND kind='ad_copy' AND status='running'", (p["id"],)):
            return
        if not council.available():
            return
        better = council.ad_copy(db, dict(p), "best_seller", p["name"][:40], "")
        if better:
            experiments.create(db, p["id"], "ad_copy", [p["name"][:40], better["headline"]])
    except Exception:
        pass


def boost(db):
    """Product ids the ad team should put first (heroes, then rising)."""
    a = db.get_setting("amplified") or {}
    return {int(k): (2 if v.get("tier") == "hero" else 1) for k, v in a.items()}
