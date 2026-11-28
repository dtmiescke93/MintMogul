#!/usr/bin/env python3
"""MIDAS — Autonomous Commerce Engine.

    python3 run.py                 # engine + dashboard on http://localhost:8787
    python3 run.py --port 9000
    python3 run.py --fast          # 10-second cycles (watch it learn quickly)
    python3 run.py --cycles 50     # headless: run 50 cycles and print a report
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from midas.db import get_db          # noqa: E402
from midas.engine import get_engine  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8787)
    ap.add_argument("--host", default=None, help="default 127.0.0.1 (0.0.0.0 if DASHBOARD_PASSWORD is set)")
    ap.add_argument("--lab", action="store_true", help="run a Monte Carlo strategy comparison and exit")
    ap.add_argument("--tune", type=int, default=0, help="auto-tune parameters with N trials and exit")
    ap.add_argument("--fast", action="store_true")
    ap.add_argument("--cycles", type=int, default=0)
    a = ap.parse_args()
    db = get_db()
    if a.fast:
        db.set_setting("cycle_seconds", 10)
    if a.lab or a.tune:
        from midas import lab
        if a.lab:
            res = lab.compare({"Bayesian bandit (v2)": {"allocator": "bandit"}, "Simple rules (v1)": {"allocator": "rules"}},
                              seeds=12, cycles=90, cap=float(__import__("midas.config", fromlist=["x"]).get(db, "total_daily_ad_cap")))
            for k, v in res.items():
                print(f"{k:24} median ${v['median_profit']:>9,.0f}  worst ${v['worst']:>9,.0f}  losing runs {v['losing_runs']}/{v['runs']}  "
                      f"drawdown ${v['median_drawdown']:,.0f}  errors {v['errors']}")
        else:
            r = lab.autotune(db, trials=a.tune, apply=True, progress=lambda p, s="": print(f"  {p:.0%} {s}", flush=True))
            print("applied" if r["applied"] else "kept current settings", r["best"]["params"])
        return
    eng = get_engine()
    if a.cycles:
        for _ in range(a.cycles):
            eng.tick()
        from midas.server import overview
        o = overview()
        m = o["money"]
        print(f"\ncycles={o['cycle']} revenue=${m['revenue']} spend=${m['spend']} profit=${m['profit']} "
              f"products={o['counts']}")
        return
    eng.start()
    from midas.server import serve
    serve(a.host, a.port)


if __name__ == "__main__":
    main()
