"""Self-diagnosis and self-healing.

- Every engine stage runs inside `guard()`: exceptions are caught, logged with
  traceback, counted, and the stage is put on exponential backoff (circuit breaker).
- Repeated failures trigger an LLM diagnosis that proposes a fix; if a recently
  activated skill is the likely culprit it is automatically rolled back.
- Health checks: DB integrity, disk space, LLM reachability, stalled loop.
"""
import shutil
import time
import traceback

from . import llm

STATE = {}          # stage -> {"fails", "until", "last_error", "ok_runs"} for the live engine
LAB_STATES = {}     # separate per lab database, so simulations never affect the live engine
HEARTBEAT = {"ts": time.time(), "cycle": 0}


def _sense(db, stage, ok, t0, out, lab, note=""):
    if lab:
        return
    try:
        from . import toolsense
        toolsense.record(db, "engine", stage, ok, (time.time() - t0) * 1000, toolsense.size_of(out) if ok else 0,
                         note=note)
    except Exception:
        pass


def guard(db, stage, fn, *a, lab=False, **kw):
    table = LAB_STATES.setdefault(id(db), {}) if lab else STATE
    st = table.setdefault(stage, {"fails": 0, "until": 0, "last_error": None, "ok_runs": 0})
    if st["until"] > time.time() and not lab:
        return None
    t0 = time.time()
    if not lab:                                   # alive and working: each stage counts as a heartbeat
        HEARTBEAT.update(ts=t0, stage=stage, stage_ts=t0)
    try:
        out = fn(*a, **kw)
        if not lab:
            HEARTBEAT.update(ts=time.time(), stage=f"after {stage}")
        _sense(db, stage, True, t0, out, lab)
        if st["fails"]:
            db.log("heal", "selfheal", f"stage '{stage}' recovered after {st['fails']} failure(s)")
        st.update(fails=0, until=0, ok_runs=st["ok_runs"] + 1)
        return out
    except Exception as e:
        st["fails"] += 1
        st["last_error"] = f"{type(e).__name__}: {e}"
        _sense(db, stage, False, t0, None, lab, st["last_error"])
        if lab:
            st.setdefault("errors", []).append(f"{stage}: {st['last_error']}\n{traceback.format_exc()[-600:]}")
            return None
        backoff = min(900, 5 * 2 ** min(st["fails"], 7))
        st["until"] = time.time() + backoff
        tb = traceback.format_exc()[-1500:]
        db.log("error", stage, f"{st['last_error']} (retry in {backoff}s)", traceback=tb)
        if st["fails"] in (3, 6, 12):
            diagnose(db, stage, st["last_error"], tb)
        return None


def diagnose(db, stage, error, tb):
    # 1) suspect a recently activated skill
    recent = db.q("SELECT * FROM skills WHERE status='active' ORDER BY updated DESC LIMIT 1")
    if recent and recent[0]["name"] in tb:
        from . import evolve
        evolve.rollback(db, recent[0]["name"], reason=f"suspected cause of '{stage}' failures")
        return
    # 2) ask the LLM for root cause + action
    d = llm.ask_json(f"""diagnose this failure in an autonomous commerce engine.
stage: {stage}
error: {error}
traceback: {tb}
Return JSON {{"cause":"...","fix":"concrete fix","action":"retry|disable_stage|patch_code|check_credentials"}}""",
                     default={"cause": "unknown", "fix": "retry", "action": "retry"})
    db.log("heal", "selfheal", f"diagnosis for '{stage}': {d.get('cause')} -> {d.get('fix')}", diagnosis=d)
    if d.get("action") == "patch_code":
        from . import evolve
        evolve.propose_core_patch(db, stage, error, tb, d.get("fix", ""))


def health(db):
    checks = {}
    try:
        ok = db.one("PRAGMA integrity_check")
        checks["database"] = "ok" if ok and list(ok.values())[0] == "ok" else "degraded"
    except Exception as e:
        checks["database"] = f"error: {e}"
    total, used, free = shutil.disk_usage(".")
    checks["disk_free_gb"] = round(free / 1e9, 1)
    checks["llm"] = llm.status()
    lag = time.time() - HEARTBEAT["ts"]
    try:
        from .engine import _engine
        paused = bool(_engine and _engine.paused)
    except Exception:
        paused = False
    checks["loop"] = "paused" if paused else ("running" if lag < 600 else f"stalled {int(lag)}s")
    checks["stages"] = {k: {"fails": v["fails"], "cooling": v["until"] > time.time(), "last_error": v["last_error"],
                            "ok_runs": v["ok_runs"]} for k, v in STATE.items()}
    bad = sum(1 for v in STATE.values() if v["fails"])
    checks["overall"] = "healthy" if not bad and checks["database"] == "ok" and not checks["loop"].startswith("stalled") \
        else ("degraded" if bad < 3 else "critical")
    return checks


def beat(cycle):
    HEARTBEAT.update(ts=time.time(), cycle=cycle)


def background(level=10):
    """Lower this thread's CPU priority (Linux nice, per thread) so the web pages always get the CPU first.
    The server is a small shared machine: when background work (book builds, videos, the hunter) uses up its CPU
    allowance, everything slows. Programs this thread starts (ffmpeg, kaggle) inherit the lower priority."""
    import os
    import threading
    try:
        os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), level)
    except (AttributeError, OSError, PermissionError):
        pass
