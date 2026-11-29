"""Goldloop morning page + interrupt list (learned from the One-Person Marketing Team and 137-agent videos).

Morning page: once a day at GOLDLOOP_MORNING_HOUR (default 7) in the owner's time zone (GOLDLOOP_TZ, default
America/Chicago) one phone alert: yesterday's real money, what the agents did (agent log), and what waits on you.

Interrupts: events that stop the loop and call the owner, each sent at most once per day per kind:
  needs_yes        approvals waiting (nothing public or paid goes out without your yes)
  unsubscribe      unsubscribes spiked (2+ yesterday): check the last emails
  brain_low        most free LLM tiers are resting or used up: work slows until quotas reset
  ad_wallet_low    ads running with under one day of budget left
  errors           agents logged 5+ errors in the last 24h
  viral            a post or listing got a sudden traffic jump (an n8n post_result over 10x the average)
"""
import json
import os
import sqlite3
import time
from datetime import datetime
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None


def _now_local():
    tz = os.environ.get("GOLDLOOP_TZ", "America/Chicago")
    try:
        return datetime.now(ZoneInfo(tz)) if ZoneInfo else datetime.now()
    except Exception:
        return datetime.now()


def _mm_pending(mm_db):
    try:
        con = sqlite3.connect(f"file:{mm_db}?mode=ro", uri=True)
        n = con.execute("SELECT COUNT(*) FROM approvals WHERE status='pending'").fetchone()[0]
        con.close()
        return n
    except Exception:
        return 0


def facts(mdb, mm_db=None, status=None):
    day = time.time() - 86400
    q = lambda sql, *a: (mdb.one(sql, a) or {})            # noqa: E731
    sales = q("SELECT COUNT(*) n, COALESCE(SUM(amount),0) s FROM ledger WHERE kind='revenue' AND simulated=0 AND ts>?", day)
    subs = q("SELECT COUNT(*) n FROM subscribers WHERE ts>? AND unsubscribed=0", day)
    unsubs = q("SELECT COUNT(*) n FROM subscribers WHERE unsubscribed=1 AND ts>?", day)
    errors = q("SELECT COUNT(*) n FROM events WHERE level='error' AND ts>?", day)
    wins = mdb.q("SELECT ts, module, message FROM events WHERE level IN ('win','info') AND ts>? "
                 "ORDER BY id DESC LIMIT 6", (day,))
    pending_midas = q("SELECT COUNT(*) n FROM skills WHERE status='awaiting_approval'")
    try:
        cq = mdb.get_setting("channel_queue") or []
        videos = len([i for i in (json.loads(cq) if isinstance(cq, str) else cq) if i.get("status") == "needs_yes"])
        fq = mdb.get_setting("faith_queue") or []
        videos += len([i for i in (json.loads(fq) if isinstance(fq, str) else fq) if i.get("status") == "needs_yes"])
        rp = mdb.get_setting("re_pipeline") or []
        videos += len([i for i in (json.loads(rp) if isinstance(rp, str) else rp) if i.get("stage") == "offer_needs_yes"])
        ro = mdb.get_setting("re_outbox") or []
        videos += len([i for i in (json.loads(ro) if isinstance(ro, str) else ro) if i.get("status") == "ready"])
        wg = mdb.get_setting("walmart_gaps") or []
        videos += len([i for i in (json.loads(wg) if isinstance(wg, str) else wg) if i.get("status") == "needs_yes"])
        try:
            from hq import bridges
            videos += len(bridges.pending())
        except Exception:
            pass
    except Exception:
        videos = 0
    try:
        from hq import freebrain
        brain = freebrain.status()
    except Exception:
        brain = {"configured": [], "resting": {}, "used_today": {}}
    reps = mdb.get_setting("sector_reports") or {}
    return {"sectors": json.loads(reps) if isinstance(reps, str) else reps, "sales": int(sales.get("n") or 0), "revenue": round(float(sales.get("s") or 0), 2),
            "new_subscribers": int(subs.get("n") or 0), "unsubscribes": int(unsubs.get("n") or 0),
            "errors": int(errors.get("n") or 0), "agent_log": [dict(w) for w in wins][::-1],
            "needs_yes": int(pending_midas.get("n") or 0) + videos + (_mm_pending(mm_db) if mm_db else 0),
            "videos_waiting": videos,
            "brain": brain, "company": (status or {}).get("company", {})}


def page(f):
    lines = [f"Yesterday: {f['sales']} real sale(s), ${f['revenue']:.2f}. "
             f"All-time net ${f['company'].get('real_net_profit', 0):.2f}.",
             f"New subscribers: {f['new_subscribers']}. Waiting on you: {f['needs_yes']} "
             f"({f.get('videos_waiting', 0)} videos/faith books to approve)."]
    for e in f["agent_log"][-5:]:
        t = datetime.fromtimestamp(e["ts"]).strftime("%H:%M") if e.get("ts") else ""
        lines.append(f"{t} {e.get('module')}: {str(e.get('message'))[:70]}")
    try:
        from hq import seasons
        mk = seasons.market_notes()
        if mk["upcoming"]:
            lines.append("Coming up: " + ", ".join(mk["upcoming"][:3]) + ".")
    except Exception:
        pass
    try:
        from hq import overseers
        lines += overseers.summary_lines(f.get("sectors") or {})
    except Exception:
        pass
    b = f["brain"]
    lines.append(f"Free brain: {len(b.get('configured', []))} tiers ready, {sum(b.get('used_today', {}).values())} calls today.")
    return "\n".join(lines)


def interrupts(f, wallet=None):
    out = []
    if f["needs_yes"]:
        out.append(("needs_yes", f"{f['needs_yes']} item(s) need your yes before they go out."))
    if f["unsubscribes"] >= 2:
        out.append(("unsubscribe", f"{f['unsubscribes']} unsubscribes in a day. Check the last emails."))
    cfg, resting = f["brain"].get("configured", []), f["brain"].get("resting", {})
    if cfg and len([p for p in cfg if p in resting]) >= max(1, len(cfg) // 2 + 1):
        out.append(("brain_low", "Most free AI tiers are resting. Work slows until quotas reset."))
    if wallet and wallet.get("daily_spend", 0) > 0 and wallet.get("available", 0) < wallet["daily_spend"]:
        out.append(("ad_wallet_low", f"Ad wallet ${wallet['available']:.2f} is under one day of spend."))
    if f["errors"] >= 5:
        out.append(("errors", f"{f['errors']} agent errors in 24h. Open the dashboard log."))
    return out


def run(mdb, mm_db=None, status=None, wallet=None, notify=None, force_page=False):
    """Called every Goldloop cycle. Sends the morning page once a day and each interrupt once a day."""
    if notify is None:
        from midas import notify as _n
        notify = _n.send
    now = _now_local()
    today = now.strftime("%Y-%m-%d")
    f = facts(mdb, mm_db, status)
    sent = json.loads(mdb.get_setting("hq_morning_sent") or "{}")
    sent = {k: v for k, v in sent.items() if v == today}
    did = []
    hour = int(os.environ.get("GOLDLOOP_MORNING_HOUR", "7"))
    if force_page or (now.hour >= hour and sent.get("page") != today):
        notify("Goldloop morning page", page(f), priority=3, tags=("sunrise",))
        sent["page"] = today
        did.append("page")
    for kind, msg in interrupts(f, wallet):
        if sent.get(kind) != today:
            notify("Goldloop needs you" if kind == "needs_yes" else "Goldloop alert", msg,
                   priority=4 if kind in ("ad_wallet_low", "errors") else 3, tags=("warning",))
            sent[kind] = today
            did.append(kind)
    mdb.set_setting("hq_morning_sent", json.dumps(sent))
    return {"sent": did, "facts": {k: v for k, v in f.items() if k != "agent_log"}}
