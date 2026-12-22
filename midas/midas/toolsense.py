"""Toolsense: MIDAS learns how well every tool, feed, skill and worker performs, and hands that to the product finders.

What it watches (each call is one row in ts_calls, cheap, never blocks the work):
  tool     every agent tool the brain calls (agent.run_tool): ok/error, time, how much it returned
  engine   every engine stage (selfheal.guard): ok/error, time
  feed     every best-seller feed (bestsellers.collect): ok/error/not set up, items found
  team     every scout team round (scout_teams.run): leads, verified suppliers, picks per industry
  skill    every expert skill put into a prompt (llm.ask): which job it served
  model    every brain call in the project (MIDAS, HQ agents, Sellbird) via hq.skillmesh.observe: which free model
           answered, how fast, or that it failed

What it learns (learn(), daily):
  reliability   Beta(1 + ok, 1 + failed) per (kind, name, variant), last 30 days, recent calls weigh more
  yield         items / picks / leads per call
  speed         average ms
  money         real revenue credited back: products -> their opportunity's source (feed, scout team, hunter...)
                and the skills used for their listing + ads (stored on the product at launch)
  value         reliability x (1 + yield + money) / (1 + slowness) -> one number to rank by

How it is used:
  rank()        Thompson-sampled order (mostly the best, sometimes a long shot so nothing is written off forever);
                bestsellers.collect runs feeds in this order and rests ones that keep failing
  brief()       a short, plain brief ("use X first, Y is failing since..., listings sell best with skills...") that the
                agent brain, the scout council and the product finders read before they work
  skill_weights playbooks.for_job orders each job's skills by what has made money
"""
import json
import math
import random
import time
from contextlib import contextmanager

DAY = 86400
WINDOW = 30 * DAY
HALF_LIFE = 10 * DAY


def ensure(db):
    db.x("""CREATE TABLE IF NOT EXISTS ts_calls (id INTEGER PRIMARY KEY, ts REAL, kind TEXT, name TEXT, variant TEXT,
            ok INTEGER, ms REAL, yield REAL, note TEXT)""")
    db.x("CREATE INDEX IF NOT EXISTS ts_calls_k ON ts_calls(kind, name, ts)")
    db.x("""CREATE TABLE IF NOT EXISTS ts_money (kind TEXT, name TEXT, revenue REAL, products INTEGER, ts REAL,
            PRIMARY KEY(kind, name))""")


def record(db, kind, name, ok=True, ms=0.0, yield_=0.0, variant="", note=""):
    """One observation. Never raises."""
    try:
        ensure(db)
        db.x("INSERT INTO ts_calls(ts,kind,name,variant,ok,ms,yield,note) VALUES(?,?,?,?,?,?,?,?)",
             (time.time(), kind, str(name)[:80], str(variant or "")[:80], 1 if ok else 0, float(ms or 0),
              float(yield_ or 0), str(note or "")[:200]))
    except Exception:
        pass


def size_of(out):
    """How much a result 'yielded': list length, count values, or 1 for a non-empty answer."""
    if isinstance(out, (list, tuple, set)):
        return float(len(out))
    if isinstance(out, (int, float)) and not isinstance(out, bool):
        return float(out)
    if isinstance(out, dict):
        for k in ("promoted", "items", "results", "found", "added", "picks", "audited"):
            if isinstance(out.get(k), (list, tuple)):
                return float(len(out[k]))
            if isinstance(out.get(k), (int, float)):
                return float(out[k])
        return 1.0 if out and "error" not in out else 0.0
    return 1.0 if out else 0.0


def failed(out):
    return isinstance(out, dict) and bool(out.get("error"))


@contextmanager
def timed(db, kind, name, variant=""):
    """with timed(db, 'feed', 'walmart') as t: t['yield'] = n"""
    box = {"ok": True, "yield": 0.0, "note": ""}
    t0 = time.time()
    try:
        yield box
    except Exception as e:
        box.update(ok=False, note=f"{type(e).__name__}: {e}")
        raise
    finally:
        record(db, kind, name, box["ok"], (time.time() - t0) * 1000, box["yield"], variant, box["note"])


# --------------------------------------------------------------------------------------------------- learning
def stats(db, kind=None, now=None):
    """[{kind, name, variant, n, ok_rate, a, b, ms, yield, money, value, last_error, streak}] best value first."""
    ensure(db)
    now = now or time.time()
    rows = db.q("SELECT * FROM ts_calls WHERE ts>?" + (" AND kind=?" if kind else "") + " ORDER BY ts",
                (now - WINDOW, kind) if kind else (now - WINDOW,))
    money = {(m["kind"], m["name"]): m for m in db.q("SELECT * FROM ts_money")}
    g = {}
    for r in rows:
        key = (r["kind"], r["name"], r["variant"] or "")
        s = g.setdefault(key, {"kind": key[0], "name": key[1], "variant": key[2], "n": 0, "a": 1.0, "b": 1.0,
                               "ms": 0.0, "y": 0.0, "w": 0.0, "last_error": "", "streak": 0})
        w = 0.5 ** ((now - r["ts"]) / HALF_LIFE)                 # recent calls count more
        s["n"] += 1
        s["w"] += w
        s["a" if r["ok"] else "b"] += w
        s["ms"] += w * (r["ms"] or 0)
        s["y"] += w * (r["yield"] or 0)
        if r["ok"]:
            s["streak"] = 0
        else:
            s["streak"] += 1
            s["last_error"] = r["note"] or s["last_error"]
    out = []
    for s in g.values():
        w = max(s.pop("w"), 1e-9)
        ok_rate = s["a"] / (s["a"] + s["b"])
        ms, y = s.pop("ms") / w, s.pop("y") / w
        m = money.get((s["kind"], s["name"]), {})
        rev = float(m.get("revenue") or 0)
        value = ok_rate * (1 + math.log1p(y) + math.log1p(rev)) / (1 + ms / 20000)
        out.append(dict(s, ok_rate=round(ok_rate, 3), ms=round(ms), yield_per_call=round(y, 2), money=round(rev, 2),
                        value=round(value, 4)))
    for (k, n), m in money.items():                              # money with no recent calls still counts
        if (not kind or k == kind) and not any(o["kind"] == k and o["name"] == n for o in out):
            rev = float(m.get("revenue") or 0)
            out.append({"kind": k, "name": n, "variant": "", "n": 0, "a": 1.0, "b": 1.0, "ok_rate": 0.5, "ms": 0,
                        "yield_per_call": 0, "money": round(rev, 2), "value": round(0.5 * (1 + math.log1p(rev)), 4),
                        "last_error": "", "streak": 0})
    return sorted(out, key=lambda s: -s["value"])


def rank(db, kind, names, rng=None, rest_after=5):
    """names in the order to try them: sampled from each one's learned value. A name failing rest_after times in a
    row is put last (still tried, so a fixed feed comes back on its own)."""
    rng = rng or random.Random()
    st = {s["name"]: s for s in stats(db, kind)}
    scored = []
    for n in names:
        s = st.get(n)
        if not s:
            scored.append((rng.random() + 1.0, n))               # never tried: try early
            continue
        draw = rng.betavariate(max(s["a"], 0.01), max(s["b"], 0.01))
        v = draw * (1 + math.log1p(s["yield_per_call"]) + math.log1p(s["money"]))
        if s["streak"] >= rest_after:
            v -= 100
        scored.append((v, n))
    return [n for _, n in sorted(scored, key=lambda x: -x[0])]


def _credit(db):
    """Real revenue back onto what found the product (opportunity source) and the skills used to sell it."""
    money = {}
    for p in db.q("""SELECT p.revenue, p.data, o.source FROM products p LEFT JOIN opportunities o ON o.id=p.opportunity_id
                     WHERE p.revenue > 0"""):
        rev = float(p["revenue"] or 0)
        if p.get("source"):
            m = money.setdefault(("source", p["source"]), [0.0, 0])
            m[0] += rev
            m[1] += 1
        try:
            d = json.loads(p["data"] or "{}") if isinstance(p["data"], str) else (p["data"] or {})
        except Exception:
            d = {}
        for sk in d.get("skills") or []:
            m = money.setdefault(("skill", sk), [0.0, 0])
            m[0] += rev
            m[1] += 1
    now = time.time()
    for (k, n), (rev, cnt) in money.items():
        db.x("INSERT OR REPLACE INTO ts_money(kind,name,revenue,products,ts) VALUES(?,?,?,?,?)", (k, n, rev, cnt, now))
    return len(money)


def _pull_project(db):
    """Calls logged by the rest of the project (hq brains, HQ agents, Sellbird) into ts_calls."""
    try:
        from . import llm
        llm._freebrain()
        from hq import skillmesh
        rows = skillmesh.drain()
    except Exception:
        return 0
    for r in rows:
        try:
            db.x("INSERT INTO ts_calls(ts,kind,name,variant,ok,ms,yield,note) VALUES(?,?,?,?,?,?,?,?)",
                 (r["ts"], r["kind"], r["name"], r.get("variant", ""), 1 if r.get("ok") else 0, r.get("ms", 0),
                  r.get("yield", 0), r.get("note", "")))
        except Exception:
            pass
    return len(rows)


def skill_weights(db):
    """{skill name: weight} - how much better than average the skill's products sell. 1.0 = no evidence."""
    rows = db.q("SELECT name, revenue, products FROM ts_money WHERE kind='skill' AND products>0")
    if not rows:
        return {}
    avg = sum(r["revenue"] / r["products"] for r in rows) / len(rows)
    out = {}
    for r in rows:
        per = r["revenue"] / r["products"]
        shrink = r["products"] / (r["products"] + 3)              # few products -> stay near 1.0
        out[r["name"]] = round(1 + shrink * ((per / avg) - 1 if avg else 0), 3)
    return out


def learn(db, now=None):
    """Daily: credit money, refresh skill weights (playbooks reads them), store the brief for every finder."""
    ensure(db)
    try:
        from hq import tokensaver
        tokensaver.report()
    except Exception:
        pass
    pulled = _pull_project(db)
    credited = _credit(db)
    w = skill_weights(db)
    db.set_setting("toolsense_skill_weights", w)
    try:
        from . import llm
        llm._freebrain()
        from hq import playbooks
        playbooks.WEIGHTS.update(w)
    except Exception:
        pass
    b = brief(db, now=now)
    db.set_setting("toolsense_brief", {"ts": time.time(), "text": b})
    try:                                   # the same brief for every brain in the project (hq, Sellbird...)
        from hq import skillmesh
        skillmesh.save_brief(b)
    except Exception:
        pass
    db.x("DELETE FROM ts_calls WHERE ts<?", ((now or time.time()) - 3 * WINDOW,))
    return {"project_calls": pulled, "credited": credited, "skills_weighted": len(w), "brief_chars": len(b)}


# --------------------------------------------------------------------------------------------------- hand-off
def brief(db, role="finder", now=None, limit=5):
    """Plain-language brief of what works best right now, for agents and product finders."""
    st = stats(db, now=now)
    if not st:
        return ""
    lines = ["WHAT WORKS BEST RIGHT NOW (learned from MIDAS's own results, last 30 days):"]
    by = {}
    for s in st:
        by.setdefault(s["kind"], []).append(s)
    order = (["source", "feed", "team", "tool", "skill", "model", "engine"] if role == "finder"
             else ["tool", "skill", "model", "feed", "source", "team", "engine"])
    names = {"model": "AI models", "source": "Product sources that made money", "feed": "Best-seller feeds", "team": "Scout teams",
             "tool": "Agent tools", "skill": "Expert skills", "engine": "Engine stages"}
    for k in order:
        rows = by.get(k) or []
        good = [s for s in rows if s["money"] > 0 or (s["ok_rate"] >= 0.6 and s["n"])][:limit]
        bad = [s for s in rows if s["streak"] >= 3 or (s["n"] >= 5 and s["ok_rate"] < 0.4)][:3]
        if not good and not bad:
            continue
        lines.append(f"{names[k]}:")
        for s in good:
            extra = f", ${s['money']:.0f} sales" if s["money"] else ""
            v = f" [{s['variant']}]" if s["variant"] else ""
            lines.append(f"  + {s['name']}{v}: {s['ok_rate']:.0%} reliable, {s['yield_per_call']:g} per run{extra}")
        for s in bad:
            lines.append(f"  - {s['name']}: failing ({(s['last_error'] or 'errors')[:70]}) - use others first")
    if len(lines) == 1:
        return ""
    lines.append("Use the + items first; try a long shot now and then; don't lean on the - items until they recover.")
    return "\n".join(lines)


def saved_brief(db, max_age=2 * DAY):
    b = db.get_setting("toolsense_brief") or {}
    if b.get("text") and time.time() - float(b.get("ts", 0)) < max_age:
        return b["text"]
    try:
        return brief(db)
    except Exception:
        return ""
