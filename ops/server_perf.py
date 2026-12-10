"""Read-only performance + error report run INSIDE the live server. Names and numbers only, never a key or value.

    python3 ops/server_perf.py
"""
import json
import os
import sqlite3
import subprocess
import time
from pathlib import Path

DATA = Path(os.environ.get("MINTMOGUL_DATA", "/data"))
MIDAS = Path(os.environ.get("MIDAS_DATA", DATA / "midas"))
NOW = time.time()
DAY = 86400


def section(t):
    print(f"\n== {t}", flush=True)


def q(db, sql, a=()):
    try:
        c = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=10)
        c.row_factory = sqlite3.Row
        return [dict(r) for r in c.execute(sql, a)]
    except Exception as e:
        return [{"error": f"{type(e).__name__}: {e}"}]


def sh(cmd):
    try:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=30).stdout.strip()  # noqa: S602 fixed
    except Exception as e:
        return f"ERR {e}"


section("Machine")
print("uptime:", sh("uptime"))
print(sh("free -m"))
print(sh("df -h /data | tail -1"))
print("top memory processes:")
print(sh("ps -eo pid,rss,pcpu,etime,args --sort=-rss | head -8 | cut -c1-150"))
print("threads per python process:")
print(sh("for p in $(pgrep -f python); do echo \"$p $(ls /proc/$p/task | wc -l) $(tr '\\0' ' ' < /proc/$p/cmdline | cut -c1-80)\"; done"))

mdb = MIDAS / "midas.db"
if not mdb.exists():
    found = sorted(MIDAS.glob("*.db"))
    mdb = found[0] if found else mdb
section(f"MIDAS steps, last 24h (db {mdb.name}): slowest and failing")
for r in q(mdb, """SELECT name, COUNT(*) runs, SUM(ok) ok, ROUND(AVG(ms)/1000,1) avg_s, ROUND(MAX(ms)/1000,1) max_s,
                   ROUND(SUM(ms)/1000,0) total_s FROM ts_calls WHERE kind='engine' AND ts>? GROUP BY name
                   ORDER BY total_s DESC LIMIT 25""", (NOW - DAY,)):
    print(r)
section("Failing steps (with last error note)")
for r in q(mdb, """SELECT name, COUNT(*) fails, MAX(note) note FROM ts_calls WHERE kind='engine' AND ok=0 AND ts>?
                   GROUP BY name ORDER BY fails DESC LIMIT 15""", (NOW - DAY,)):
    print(r)
section("Other tools (toolsense), last 24h")
for r in q(mdb, """SELECT kind, name, COUNT(*) n, SUM(ok) ok, ROUND(AVG(ms)/1000,2) avg_s FROM ts_calls
                   WHERE kind!='engine' AND ts>? GROUP BY kind, name ORDER BY n DESC LIMIT 25""", (NOW - DAY,)):
    print(r)
section("MIDAS warnings/errors, last 24h (grouped)")
for r in q(mdb, """SELECT level, module, substr(message,1,110) msg, COUNT(*) n, MAX(ts) last FROM events
                   WHERE level IN ('warn','error','heal') AND ts>? GROUP BY level, module, msg ORDER BY n DESC LIMIT 25""",
           (NOW - DAY,)):
    r["last"] = time.strftime("%H:%M", time.gmtime(r.get("last") or 0))
    print(r)
section("Pipeline: what is piling up")
for t, col in (("opportunities", "status"), ("products", "status"), ("builds", "status"), ("creatives", "status")):
    print(t, q(mdb, f"SELECT {col}, COUNT(*) n FROM {t} GROUP BY {col} ORDER BY n DESC"))
print("cycle settings:", q(mdb, "SELECT key, value FROM settings WHERE key IN ('mode','cycle_seconds','_cycle','_paused','allocator')"))
print("engine cycle times (heartbeat gaps) last 24h:",
      q(mdb, "SELECT COUNT(*) cycles FROM events WHERE module='engine' AND ts>?", (NOW - DAY,)))

section("Storefront (MintMogul) jobs, last 24h")
sdb = DATA / "mintmogul.db"
for r in q(sdb, """SELECT job, COUNT(*) n, SUM(status='ok') ok, SUM(status='error') err,
                   ROUND(AVG((julianday(finished_at)-julianday(started_at))*86400),1) avg_s
                   FROM runs WHERE started_at > datetime('now','-1 day') GROUP BY job"""):
    print(r)
for r in q(sdb, """SELECT job, substr(summary,1,200) s FROM runs WHERE status='error' ORDER BY id DESC LIMIT 5"""):
    print("error:", r)

section("AI brain usage + health")
try:
    st = json.loads((DATA / "freebrain.json").read_text())
    print("usage:", st.get("usage"))
    print("resting:", {p: round(h.get("until", 0) - NOW) for p, h in st.get("health", {}).items() if h.get("until", 0) > NOW})
    slow = []
    for p, ms in st.get("model_stats", {}).items():
        for m, d in ms.items():
            slow.append((p, m, d.get("ok"), d.get("fail"), d.get("ms")))
    print("models (provider, model, ok, fail, avg ms):")
    for x in sorted(slow, key=lambda x: -(x[2] or 0))[:20]:
        print("  ", x)
except Exception as e:
    print("brain state:", e)
try:
    tc = q(MIDAS / "tokensaver.db", "SELECT COUNT(*) n FROM answers") if (MIDAS / "tokensaver.db").exists() else "none"
    print("answer cache entries:", tc)
except Exception as e:
    print("cache:", e)

section("Disk by folder (MB)")
print(sh("du -sm /data/* /data/midas/* 2>/dev/null | sort -rn | head -15"))


section("Dashboard speed (read-only)")
print("loadavg:", sh("cat /proc/loadavg"), "| cpus:", os.cpu_count())
print(sh("top -bn1 | head -15"))
import sys, urllib.request
ROOT = Path("/app") if Path("/app/midas").exists() else Path.cwd()
sys.path[:0] = [str(ROOT), str(ROOT / "midas")]
KEY = os.environ.get("MIDAS_DASHBOARD_PASSWORD") or os.environ.get("DASHBOARD_PASSWORD") or ""   # never printed
for p in ("/", "/hub.js", "/midas.css", "/nova.js", "/api/hub/overview?view=real&days=7", "/api/hub/flow?view=real&days=7",
          "/api/hub/overview?days=30&view=real", "/api/hub/products?view=real&days=7", "/api/hub/overview?view=real&days=7"):
    t = time.time()
    try:
        req = urllib.request.Request(f"http://127.0.0.1:8787{p}", headers={"X-Midas-Key": KEY, "Accept-Encoding": "gzip"})
        with urllib.request.urlopen(req, timeout=30) as r:
            n = len(r.read()); code = r.status
    except Exception as e:  # 401/redirect still tells us the time
        n, code = 0, getattr(e, "code", type(e).__name__)
    print(f"GET {p}: {code} {n}B {time.time()-t:.2f}s")
t = time.time()
try:
    req = urllib.request.Request("http://127.0.0.1:8787/api/hub/stream", headers={"X-Midas-Key": KEY})
    with urllib.request.urlopen(req, timeout=15) as r:
        first = r.read(40)
    print(f"stream: first bytes in {time.time()-t:.2f}s: {first[:20]!r}")
except Exception as e:
    print(f"stream: {type(e).__name__} after {time.time()-t:.2f}s")
try:
    from midas import hub
    dbs = sorted(MIDAS.glob("*.db"), key=lambda p: p.stat().st_size, reverse=True)
    print("dbs:", [(p.name, round(p.stat().st_size / 1e6, 1)) for p in dbs[:5]])
    c = sqlite3.connect(f"file:{dbs[0]}?mode=ro", uri=True, timeout=10); c.row_factory = sqlite3.Row
    for name, fn in (("overview", lambda: hub.overview(c)), ("brain", lambda: hub.brain(c)), ("stores", lambda: hub.stores(c))):
        t = time.time()
        try:
            r = fn(); print(f"hub.{name}: {time.time()-t:.2f}s, {len(json.dumps(r, default=str))//1024}KB")
        except Exception as e:
            print(f"hub.{name}: {time.time()-t:.2f}s ERROR {type(e).__name__}: {str(e)[:160]}")
except Exception as e:
    print("hub timing skipped:", type(e).__name__, str(e)[:160])
