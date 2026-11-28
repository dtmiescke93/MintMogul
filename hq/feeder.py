"""Goldloop loop feeder (from the One-Person Marketing Team video): what worked becomes what's next.

Once a day, from REAL results only (simulated sales never count):
  winning themes   niches in ANY product line (books, digital, POD, affiliate, SaaS...) ranked by real revenue
  winning angles   ad/post angles ranked by a smoothed sales+click rate (paid + organic results)
  hunting focus    what the video hunter and the internet scanner should look for next
Then it acts inside MIDAS:
  - queued book ideas that match a winning theme move up (score +0.1, max 0.95), so the factory builds them first
  - the plan is saved as setting "goldloop_next" (read by the ad team, the status brief, the scout)
Nothing is spent and nothing is published here: it only re-orders work the guardrails already approved.
"""
import json
import re
import time


def _jd(s):
    try:
        return json.loads(s) if isinstance(s, str) else (s or {})
    except Exception:
        return {}


def plan(mdb):
    real = mdb.q("""SELECT p.id, p.name, p.niche, p.avenue, COALESCE(SUM(l.amount),0) rev, COUNT(l.id) n
                    FROM products p JOIN ledger l ON l.product_id=p.id
                    WHERE l.kind='revenue' AND l.simulated=0 GROUP BY p.id ORDER BY rev DESC""")
    themes = {}
    for r in real:
        t = (r["niche"] or r["name"] or "").lower().replace(" coloring book for kids", "").strip()
        if t:
            th = themes.setdefault((r["avenue"], t), {"theme": t, "avenue": r["avenue"], "revenue": 0.0, "orders": 0})
            th["revenue"] += float(r["rev"])
            th["orders"] += int(r["n"])
    st = _jd(mdb.get_setting("_adteam"))
    angles = []
    for name, a in (st.get("angles") or {}).items():
        impr, clicks, sales = float(a.get("impr", 0)), float(a.get("clicks", 0)), float(a.get("sales", 0))
        if impr < 50 and not sales:
            continue                                            # too little evidence to rank
        score = (sales * 40 + clicks + 1) / (impr + 100)       # smoothed: a few lucky clicks can't win
        angles.append({"angle": name, "score": round(score, 5), "sales": sales, "clicks": round(clicks), "impressions": round(impr)})
    angles.sort(key=lambda a: -a["score"])
    top_themes = sorted(themes.values(), key=lambda t: (-t["revenue"], -t["orders"]))[:5]
    label = lambda a: str(a or "").replace("_", " ")                 # noqa: E731
    focus = [f"{t['theme']} {label(t['avenue'])} how to sell more" for t in top_themes[:3]] or \
        ["what sells online right now", "side hustle products that sell 2026"]
    focus += [f"{label(a['angle'])} ad angle that converts" for a in angles[:2]]
    # product lines ranked by real revenue: the scout scans these first, the rest rotate daily
    by_line = {}
    for t in themes.values():
        by_line[t["avenue"]] = by_line.get(t["avenue"], 0) + t["revenue"]
    lines = [a for a, _ in sorted(by_line.items(), key=lambda x: -x[1]) if a]
    try:
        from hq import seasons
        coming = [e for e in seasons.phase() if e["phase"] in ("prepare", "promote", "last call")][:2]
        focus += [f"{e['event'].lower()} {e['lines'][0].replace('_', ' ')} ideas" for e in coming]
        season = {"events": coming, "market": seasons.market_notes()}
    except Exception:
        season = {}
    return {"ts": time.time(), "themes": top_themes, "angles": angles[:5], "hunt": focus, "avenues": lines[:4], "season": season,
            "evidence": {"real_sales": sum(t["orders"] for t in top_themes), "angles_ranked": len(angles)}}


def run(mdb, force=False):
    """Daily. Returns the plan (or None if it already ran today)."""
    today = time.strftime("%Y-%m-%d")
    if not force and mdb.get_setting("goldloop_feeder_day") == today:
        return None
    p = plan(mdb)
    boosted = []
    for t in p["themes"]:
        words = [w for w in re.findall(r"[a-z]+", t["theme"]) if len(w) > 2]
        if not words:
            continue
        for o in mdb.q("SELECT id, title, score FROM opportunities WHERE status='queued'"):
            if any(w in o["title"].lower() for w in words) and (o["score"] or 0) < .95:
                mdb.x("UPDATE opportunities SET score=? WHERE id=?", (round(min(.95, (o["score"] or 0) + .1), 2), o["id"]))
                boosted.append(o["title"])
    if boosted:
        mdb.log("info", "feeder", f"moved up {len(boosted)} idea(s) that match what sells: " + ", ".join(boosted)[:250])
    p["boosted"] = boosted
    mdb.set_setting("goldloop_next", json.dumps(p))
    mdb.set_setting("goldloop_feeder_day", today)
    return p
