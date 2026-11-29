"""The daily internet scan, run on Goldloop's own server (spawned by hq/loop.py once a day).

1) 18 line scouts scan the internet  2) 36 product hunters  3) learn from the queued videos  4) tool hunt (Mondays).
Everything is saved to the server vault (hq/vault.py). Replaces the old GitHub Actions scout.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from hq import vault

ROOT = Path(__file__).resolve().parents[1]


def main():
    v = vault.ensure()
    lock = v / ".scan_running"
    if lock.exists() and time.time() - lock.stat().st_mtime < 4 * 3600:
        return
    lock.write_text(str(time.time()))
    env = dict(os.environ, GOLDLOOP_KNOWLEDGE=str(v))
    done = {}
    try:
        for name, cmd in (("scout", ["-m", "hq.scout", "all"]), ("hunters", ["-m", "hq.hunters"]),
                          ("learn", ["-m", "hq.learn", "--queue", str(v / "queue.txt")])):
            try:
                r = subprocess.run([sys.executable, *cmd], cwd=str(ROOT), env=env, timeout=3 * 3600,  # noqa: S603 fixed modules
                                   capture_output=True, text=True)
                done[name] = "ok" if r.returncode == 0 else f"exit {r.returncode}"
            except Exception as e:
                done[name] = f"failed: {e}"[:200]
        (v / "scans").mkdir(exist_ok=True)
        (v / "scans" / "last_run.json").write_text(json.dumps({"ts": time.time(), "steps": done}))
    finally:
        lock.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
