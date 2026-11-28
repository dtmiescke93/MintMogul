"""Goldloop sector overseers: one agent per sector, every day, looped into the Goldloop cycle.

Each overseer reads its sector's real numbers, checks them against rules, pulls the few levers it is allowed to
pull alone, and the chief of staff (one free-brain call for all sectors) writes each sector's next moves.
Reports go to the status page, the morning page and the assistant ("sectors" tool).

  sector      watches                                       may do alone (everything else is a recommendation)
  products    ideas, launches, sales by line, each line     nothing (the engine + guardrails act)
              scout's ideas this week (18 line scouts)
  books       builds, KDP quota, quality                    nothing
  affiliate   programs live, affiliate content, clicks      nothing
  channels    videos, approvals, subscribers, payout goals  more videos where audiences grow, fewer where not
  ads         wallet (20% of profit), spend, ROAS           nothing beyond the ad team's own rules
  research    scans, lessons, tool candidates               nothing
  mintmogul   AI-to-AI sales, approvals                     nothing
  money       revenue, profit kept (80%), growth fund       nothing
  freelance   jobs found, proposals, bids, deliveries, pay  nothing (bids/deliveries wait for your yes unless
                                                            you turn on Freelancer.com auto-bid)
Nothing here spends money, publishes, or changes your ad share.
"""
import json
import os
import time
from pathlib import Path


def _jd(v, d=None):
    try:
        return json.loads(v) if isinstance(v, str) else (v if v is not None else d)
    except Exception:
        return d


def _one(mdb, sql, *a):
    return (mdb.one(sql, a) or {})


def collect(mdb, status=None):
    status = status or {}
    day = time.time() - 86400
    week = time.time() - 7 * 86400
    s = {}
    lines = mdb.q("""SELECT p.avenue, COUNT(DISTINCT p.id) products,
                     COALESCE(SUM(CASE WHEN l.kind='revenue' AND l.simulated=0 THEN l.amount END),0) revenue
                     FROM products p LEFT JOIN ledger l ON l.product_id=p.id GROUP BY p.avenue""")
    s["products"] = {"queued_ideas": int(_one(mdb, "SELECT COUNT(*) n FROM opportunities WHERE status='queued'").get("n") or 0),
                     "new_ideas_7d": int(_one(mdb, "SELECT COUNT(*) n FROM opportunities WHERE created>?", week).get("n") or 0)
                     if _has(mdb, "opportunities", "created") else None,
                     "by_line": [dict(r) for r in lines],
                     "hunter_finds_7d": {r["avenue"]: r["n"] for r in mdb.q(
                         "SELECT avenue, COUNT(*) n FROM opportunities WHERE source LIKE 'hunt:%' AND created>? GROUP BY avenue", (week,))},
                     "scout_ideas_7d": {r["avenue"]: r["n"] for r in mdb.q(
                         "SELECT avenue, COUNT(*) n FROM opportunities WHERE source LIKE 'scout:%' AND created>? GROUP BY avenue", (week,))},
                     "lines_selling": len([r for r in lines if r["revenue"] > 0])}
    s["books"] = {"builds_7d": int(_one(mdb, "SELECT COUNT(*) n FROM builds WHERE created>?", week).get("n") or 0)
                  if _has(mdb, "builds", "created") else None,
                  "books_live": int(_one(mdb, "SELECT COUNT(*) n FROM products WHERE avenue='kdp_books' AND status!='killed'").get("n") or 0)}
    try:
        from hq import markets
        mk = markets.status()
    except Exception:
        mk = []
    s["affiliate"] = {"programs_live": [m["name"] for m in mk if m["line"] in ("affiliate", "social_commerce_affiliate") and m["state"] == "live"],
                      "programs_waiting_on_you": [m["name"] for m in mk if m["line"] in ("affiliate", "social_commerce_affiliate") and m["state"] != "live"],
                      "affiliate_products": int(_one(mdb, "SELECT COUNT(*) n FROM products WHERE avenue LIKE '%affiliate%'").get("n") or 0)}
    q = _jd(mdb.get_setting("channel_queue"), []) or []
    try:
        from midas import channels
        prog = channels.progress(mdb)
    except Exception:
        prog = []
    s["channels"] = {"waiting_for_yes": len([i for i in q if i.get("status") == "needs_yes"]),
                     "uploaded_total": len([i for i in q if i.get("status") in ("sent", "uploaded")]),
                     "made_7d": len([i for i in q if i.get("ts", 0) > week]), "audiences": prog}
    w = {}
    try:
        from midas import adteam
        a = adteam.status(mdb)
        w = {"budget_per_day": a.get("budget"), "active_ads": len(a.get("active_ads") or []), "spend": a.get("spend"),
             "sales": a.get("sales")}
    except Exception:
        pass
    try:
        from midas import config
        share = float(config.get(mdb, "reinvest_pct"))
    except Exception:
        share = 0.2
    s["ads"] = {**w, "ad_share_of_profit": share}
    kb = []
    try:
        from hq import learn
        kb = learn.all_lessons()
    except Exception:
        pass
    s["research"] = {"lessons": len(kb), "lessons_7d": len([r for r in kb if r.get("learned", "") >= time.strftime("%Y-%m-%d", time.localtime(week))]),
                     "pending_lessons": len([r for r in kb if r.get("pending")])}
    mm = ((status.get("businesses") or {}).get("mintmogul") or {}).get("pnl") or {}
    s["mintmogul"] = {"revenue": mm.get("revenue", 0), "net_profit": mm.get("net_profit", 0),
                      "up": not ((((status.get("businesses") or {}).get("mintmogul") or {}).get("health") or {}).get("error"))}
    try:
        from hq import freelance
        mmdb = Path(os.environ.get("MINTMOGUL_DATA", "/data")) / "mintmogul.db"
        s["freelance"] = freelance.summary(mmdb) if mmdb.exists() else {"pipeline": {}, "earned": 0}
    except Exception:
        s["freelance"] = {"pipeline": {}, "earned": 0}
    rev24 = float(_one(mdb, "SELECT COALESCE(SUM(amount),0) s FROM ledger WHERE kind='revenue' AND simulated=0 AND ts>?", day).get("s") or 0)
    comp = status.get("company") or {}
    share = s["ads"]["ad_share_of_profit"]
    s["money"] = {"revenue_24h": round(rev24, 2), "real_revenue": comp.get("real_revenue", 0),
                  "real_net_profit": comp.get("real_net_profit", 0), "kept_share": round(1 - float(share), 2),
                  "growth_fund_to_midas": comp.get("growth_fund_to_midas", 0)}
    return s


def _has(mdb, table, col):
    try:
        return any(r[1] == col for r in mdb.conn.execute(f"PRAGMA table_info({table})"))
    except Exception:
        return False


def check(s):
    """Rule-based flags per sector (no AI needed)."""
    f = {k: [] for k in s}
    p = s["products"]
    if p["queued_ideas"] < 5:
        f["products"].append("Idea queue is low: the scout should run (Actions > Goldloop scout).")
    try:
        from hq.scout import LINE_SCOUTS
        quiet = [LINE_SCOUTS[a][0] for a in LINE_SCOUTS if not p.get("scout_ideas_7d", {}).get(a)]
        cold = [LINE_SCOUTS[a][0].replace(" Scout", "") for a in LINE_SCOUTS if not p.get("hunter_finds_7d", {}).get(a)]
        if p.get("hunter_finds_7d") and cold:
            f["products"].append(f"{len(cold)} line(s) where both product hunters found nothing this week: " + ", ".join(cold[:4]))
        if p.get("scout_ideas_7d") and quiet:
            f["products"].append(f"{len(quiet)} line scout(s) found nothing this week: " + ", ".join(quiet[:4]))
    except Exception:
        pass
    if p["by_line"] and not p["lines_selling"]:
        f["products"].append("No product line has a real sale yet: keep everything on free channels.")
    if (s["books"].get("builds_7d") or 0) == 0:
        f["books"].append("No book built this week.")
    if s["affiliate"]["programs_waiting_on_you"] and not s["affiliate"]["programs_live"]:
        f["affiliate"].append("No affiliate program connected yet: join Amazon Associates first (AMAZON_ASSOC_TAG).")
    c = s["channels"]
    if c["waiting_for_yes"] >= 5:
        f["channels"].append(f"{c['waiting_for_yes']} videos wait for your yes; new videos pause until you look.")
    if not c["audiences"]:
        f["channels"].append("No subscriber numbers yet: add YOUTUBE_API_KEY and each channel's youtube_channel_id.")
    for a in c["audiences"]:
        best = max(a["programs"], key=lambda g: g["pct"], default=None)
        if best and best["pct"] >= 100:
            f["channels"].append(f"{a['channel']} on {a['platform']} qualifies for {best['program']}: apply now.")
        elif best:
            f["channels"].append(f"{a['channel']} {a['platform']}: {best['pct']}% of {best['program']} ({a['growth_7d']:+} this week).")
    fp = s.get("freelance", {}).get("pipeline", {})
    if fp.get("needs_yes", 0) >= 5:
        f["freelance"].append(f"{fp['needs_yes']} freelance proposals wait for your yes (MintMogul approvals).")
    if fp.get("send_yourself"):
        f["freelance"].append(f"{fp['send_yourself']} approved proposals are ready for you to paste on their site.")
    if fp.get("deliver_now"):
        f["freelance"].append(f"{fp['deliver_now']} approved deliveries are ready to send to clients.")
    if not os.environ.get("FREELANCER_OAUTH_TOKEN"):
        f["freelance"].append("Add FREELANCER_OAUTH_TOKEN so approved Freelancer.com bids go out by themselves.")
    if s["research"]["pending_lessons"]:
        f["research"].append(f"{s['research']['pending_lessons']} lessons wait for a free AI brain: add a GEMINI_API_KEY.")
    if not s["mintmogul"]["up"]:
        f["mintmogul"].append("MintMogul is not answering its health check.")
    return f


def act(mdb, s):
    """The only levers overseers pull alone."""
    done = {k: [] for k in s}
    try:
        from midas import channels
        channels.fetch_youtube_stats(mdb)
        done["channels"] += channels.tune_cadence(mdb)
    except Exception as e:
        mdb.log("warn", "overseers", f"channels: {e}")
    return done


def chief_of_staff(s, flags):
    try:
        from hq import freebrain, seasons
        season = seasons.market_notes()
    except Exception:
        return {}
    ask = ("You are Goldloop's chief of staff. For each sector give up to 2 concrete next moves for THIS week that "
           "raise real income (more products that sell, more subscribers and views, better affiliate earnings), using "
           "only free tools unless money already came in. Respect: ads get 20% of profit, nothing public without the "
           "owner's yes, no copyrighted or real-person content. JSON {\"sector\": [\"move\", \"move\"], ...} for sectors "
           + ", ".join(s) + f".\n\nSEASON: {json.dumps(season)}\nNUMBERS: {json.dumps(s, default=str)[:9000]}\n"
           f"FLAGS: {json.dumps(flags)}")
    try:
        from hq import playbooks
        pb = playbooks.advice("marketing loops growth plan", "marketingskills", chars=1200)
        ask = (pb + "\n\n" + ask) if pb else ask
    except Exception:
        pass
    out = freebrain.ask_json(ask, task="smart", default={}, private=True) or {}
    return {k: [str(x)[:200] for x in v][:2] for k, v in out.items() if k in s and isinstance(v, list)}


def run(mdb, status=None, force=False):
    today = time.strftime("%Y-%m-%d")
    if not force and _jd(mdb.get_setting("overseers_day"), "") == today:
        return _jd(mdb.get_setting("sector_reports"), {}) or {}
    s = collect(mdb, status)
    did = act(mdb, s)
    flags = check(s)
    moves = chief_of_staff(s, flags)
    rep = {"day": today, "sectors": {k: {"numbers": s[k], "flags": flags.get(k, []), "did": did.get(k, []),
                                         "next": moves.get(k, [])} for k in s}}
    mdb.set_setting("sector_reports", rep)
    mdb.set_setting("overseers_day", today)
    n = sum(len(v["flags"]) for v in rep["sectors"].values())
    mdb.log("info", "overseers", f"8 sector reports written, {n} flag(s)")
    return rep


def summary_lines(rep, k=4):
    out = []
    for name, v in (rep.get("sectors") or {}).items():
        msg = (v["did"] or v["flags"] or v["next"] or [None])[0]
        if msg:
            out.append(f"{name}: {msg}")
    return out[:k]
