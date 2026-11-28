"""The Lab: Monte Carlo simulation, strategy comparison and self-tuning.

Runs the real engine code (same decisions, allocator, creatives, skills) against
many randomised simulated markets in throwaway in-memory databases. Used to:
  - stress-test the system and surface crashes (every stage error is collected)
  - compare strategies (e.g. Bayesian bandit vs simple rules)
  - auto-tune the engine's own parameters by random search, scoring each
    candidate on median profit with a penalty for drawdown and losing runs
Nothing here touches your real data.
"""
import random
import statistics as st
import threading
import time

from . import config, selfheal
from .db import DB

TUNABLE = {
    "kill_after_spend": (12.0, 45.0),
    "winner_roas": (1.3, 2.6),
    "kill_confidence": (0.7, 0.95),
    "win_confidence": (0.6, 0.92),
    "explore_share": (0.15, 0.55),
    "scale_step": (0.15, 0.6),
    "max_active_tests": (6, 20),
    "default_test_budget": (3.0, 9.0),
    "reinvest_pct": (0.3, 1.0),
    "launch_per_cycle": (2, 10),
}

STATUS = {"running": False, "progress": 0.0, "stage": "", "result": None, "started": None}


def run_one(overrides=None, cycles=60, seed=0, cap=50.0):
    from .engine import Engine
    db = DB(":memory:", quiet=True)
    base = {"total_daily_ad_cap": cap, "evolve_enabled": False, "mode": "simulation"}
    base.update(overrides or {})
    eng = Engine(db=db, lab=True, seed=seed, overrides=base)
    random.seed(seed)
    curve, peak, dd = [], 0.0, 0.0
    for _ in range(cycles):
        eng.tick()
        p = db.one("SELECT COALESCE(SUM(amount),0) p FROM ledger")["p"]
        curve.append(round(p, 2))
        peak = max(peak, p)
        dd = max(dd, peak - p)
    m = db.one("""SELECT COALESCE(SUM(CASE WHEN kind='revenue' THEN amount END),0) rev,
                  COALESCE(-SUM(CASE WHEN kind='ad_spend' THEN amount END),0) spend FROM ledger""")
    tested = db.one("SELECT COUNT(*) c FROM products")["c"]
    wins = db.one("SELECT COUNT(*) c FROM products WHERE data LIKE '%\"learned\": \"win\"%'")["c"]
    over_cap = db.one("SELECT COUNT(*) c FROM (SELECT cycle, -SUM(amount) s FROM ledger WHERE kind='ad_spend' "
                      "GROUP BY cycle HAVING s > ?)", (cap * 1.6 + 5,))["c"]
    run_rate = (curve[-1] - curve[-11]) / 10 if len(curve) > 11 else 0
    errors = [e for v in selfheal.LAB_STATES.get(id(db), {}).values() for e in v.get("errors", [])]
    selfheal.LAB_STATES.pop(id(db), None)
    db.conn.close()
    return {"seed": seed, "profit": curve[-1] if curve else 0, "revenue": round(m["rev"], 2), "spend": round(m["spend"], 2),
            "max_drawdown": round(dd, 2), "tested": tested, "wins": wins, "win_rate": round(wins / tested, 3) if tested else 0,
            "run_rate": round(run_rate, 2), "curve": curve, "errors": errors, "over_cap_cycles": over_cap}


def summarize(runs):
    pr = [r["profit"] for r in runs]
    return {"runs": len(runs), "median_profit": round(st.median(pr), 2), "mean_profit": round(st.mean(pr), 2),
            "p10_profit": round(sorted(pr)[max(0, int(len(pr) * 0.1))], 2), "best": round(max(pr), 2), "worst": round(min(pr), 2),
            "losing_runs": sum(p < 0 for p in pr), "median_drawdown": round(st.median(r["max_drawdown"] for r in runs), 2),
            "median_run_rate": round(st.median(r["run_rate"] for r in runs), 2),
            "mean_spend": round(st.mean(r["spend"] for r in runs), 2), "win_rate": round(st.mean(r["win_rate"] for r in runs), 3),
            "errors": sum(len(r["errors"]) for r in runs), "over_cap_cycles": sum(r["over_cap_cycles"] for r in runs),
            "profits": pr}


def objective(sm):
    """Robust score: median profit, punished for downside and drawdown."""
    return sm["median_profit"] + 0.5 * sm["p10_profit"] - 0.5 * sm["median_drawdown"] - 40 * sm["losing_runs"]


def montecarlo(overrides=None, seeds=8, cycles=60, cap=50.0, seed0=1000, progress=None):
    runs = []
    for i in range(seeds):
        runs.append(run_one(overrides, cycles, seed0 + i, cap))
        if progress:
            progress((i + 1) / seeds)
    return summarize(runs), runs


def compare(strategies, seeds=8, cycles=60, cap=50.0):
    out = {}
    for name, ov in strategies.items():
        out[name] = montecarlo(ov, seeds, cycles, cap)[0]
    return out


def autotune(db_live, trials=12, seeds=6, cycles=60, apply=False, progress=None):
    s = config.all_settings(db_live)
    cap = s["total_daily_ad_cap"]
    current = {k: s[k] for k in TUNABLE}
    current["allocator"] = s["allocator"]
    current["funding_mode"] = s["funding_mode"]
    rng = random.Random(int(time.time()))
    total = trials + 1
    base_sm, _ = montecarlo(current, seeds, cycles, cap)
    best = {"params": current, "summary": base_sm, "score": objective(base_sm), "label": "current settings"}
    tried = [best]
    if progress:
        progress(1 / total, "baseline")
    for t in range(trials):
        cand = dict(current)
        for k, (lo, hi) in TUNABLE.items():
            if rng.random() < 0.6:
                centre = best["params"][k]
                width = (hi - lo) * 0.35
                v = min(hi, max(lo, rng.uniform(centre - width, centre + width)))
                cand[k] = int(round(v)) if isinstance(lo, int) else round(v, 2)
        sm, _ = montecarlo(cand, seeds, cycles, cap)
        entry = {"params": cand, "summary": sm, "score": objective(sm), "label": f"trial {t + 1}"}
        tried.append(entry)
        if entry["score"] > best["score"]:
            best = entry
        if progress:
            progress((t + 2) / total, f"trial {t + 1}/{trials}")
    improved = best["label"] != "current settings"
    applied = False
    if apply and improved and best["score"] > tried[0]["score"] * 1.05 + 10:
        for k, v in best["params"].items():
            if k in TUNABLE:
                config.set(db_live, k, v)
        applied = True
        db_live.log("evolve", "lab", f"auto-tune applied new parameters (score {tried[0]['score']:.0f} -> {best['score']:.0f})")
    for e in tried:
        e["summary"] = {k: v for k, v in e["summary"].items() if k != "profits"}
    return {"baseline": tried[0], "best": best, "trials": sorted(tried, key=lambda e: -e["score"])[:8],
            "improved": improved, "applied": applied}


def run_async(kind, db_live, **kw):
    """Run a lab job in the background for the dashboard."""
    if STATUS["running"]:
        return False

    def prog(p, stage=""):
        STATUS["progress"] = round(p, 3)
        STATUS["stage"] = stage

    def job():
        STATUS.update(running=True, progress=0.0, stage="starting", result=None, started=time.time())
        try:
            if kind == "compare":
                s = config.all_settings(db_live)
                cur = {k: s[k] for k in TUNABLE}
                res = {}
                strategies = {"Bayesian bandit (MIDAS v2)": {**cur, "allocator": "bandit"},
                              "Simple rules (v1)": {**cur, "allocator": "rules"}}
                for i, (name, ov) in enumerate(strategies.items()):
                    sm, runs = montecarlo(ov, kw.get("seeds", 8), kw.get("cycles", 60), s["total_daily_ad_cap"],
                                          progress=lambda p, i=i: prog((i + p) / len(strategies), name))
                    sm["curve"] = [round(st.median(c), 2) for c in zip(*[r["curve"] for r in runs])]
                    res[name] = sm
                STATUS["result"] = {"kind": "compare", "data": res, "ts": time.time()}
            else:
                res = autotune(db_live, kw.get("trials", 10), kw.get("seeds", 6), kw.get("cycles", 60),
                               apply=kw.get("apply", False), progress=prog)
                STATUS["result"] = {"kind": "tune", "data": res, "ts": time.time()}
            db_live.set_setting("_lab_last", STATUS["result"])
            db_live.log("info", "lab", f"lab {kind} finished")
        except Exception as e:
            STATUS["result"] = {"kind": "error", "error": f"{type(e).__name__}: {e}"}
            db_live.log("error", "lab", f"lab {kind} failed: {e}")
        finally:
            STATUS["running"] = False
            STATUS["progress"] = 1.0

    threading.Thread(target=job, daemon=True, name="midas-lab").start()
    return True
