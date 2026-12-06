"""Always-on runtime for a container host (Render, Fly.io, Koyeb, a VPS): one process that
serves the storefront and schedules work, so nothing depends on GitHub Actions or a phone.

  storefront ........ continuous (WSGI; waitress if installed)
  business cycle .... every MINTMOGUL_CYCLE_MINUTES (default 60)
  social team tick .. every MINTMOGUL_SOCIAL_MINUTES (default 10); outward actions only if policy allows
"""
from __future__ import annotations

import json
import os
import signal
import threading
import time
import traceback

from .agents import CEO, Company
from .db import dumps, now
from .server import App


def _serve(app, host, port):
    try:
        from waitress import serve
        serve(app, host=host, port=port, threads=32, channel_timeout=60)  # spare workers: health checks never queue
    except ImportError:
        from socketserver import ThreadingMixIn
        from wsgiref.simple_server import WSGIServer, make_server

        class Threaded(ThreadingMixIn, WSGIServer):
            daemon_threads = True
        make_server(host, port, app, server_class=Threaded).serve_forever()


class Scheduler:
    def __init__(self, co: Company, cycle_minutes: float = 60, social_minutes: float = 10, clock=time.time):
        self.co, self.clock = co, clock
        self.jobs = {"cycle": (cycle_minutes * 60, self.cycle), "social": (social_minutes * 60, self.social)}
        self.last = {k: 0.0 for k in self.jobs}
        self.stop = threading.Event()
        self.lock = threading.Lock()  # one job at a time against the shared DB

    def cycle(self):
        return CEO(self.co).run_cycle()

    def social(self):
        from .social.team import Director
        return Director(self.co).tick()

    def run_due(self) -> dict:
        out = {}
        for name, (every, fn) in self.jobs.items():
            if self.clock() - self.last[name] >= every:
                self.last[name] = self.clock()
                with self.lock:
                    run_id = self.co.db.x("INSERT INTO runs (job, started_at, status) VALUES (?,?, 'running')", (name, now()))
                    try:
                        res = fn()
                        status = "ok"
                    except Exception as e:  # a failing job never kills the runtime
                        res, status = {"error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-600:]}, "error"
                    self.co.db.x("UPDATE runs SET status=?, finished_at=?, summary=? WHERE id=?",
                                 (status, now(), dumps(res)[:20000], run_id))
                    out[name] = status
        return out

    def loop(self, tick_seconds: float = 30):
        while not self.stop.is_set():
            try:
                self.run_due()
            except Exception:  # e.g. a busy database: log it and try again next tick, never let the loop die
                print(f"[runtime] tick failed, retrying: {traceback.format_exc()[-400:]}", flush=True)
            self.stop.wait(tick_seconds)


def main():
    co = Company()
    sched = Scheduler(co, float(os.environ.get("MINTMOGUL_CYCLE_MINUTES", 60)),
                      float(os.environ.get("MINTMOGUL_SOCIAL_MINUTES", 10)))

    def _stop(*_):
        sched.stop.set()
        raise SystemExit(0)
    signal.signal(signal.SIGTERM, _stop)
    threading.Thread(target=sched.loop, daemon=True).start()
    port = int(os.environ.get("PORT", 8080))
    print(json.dumps({"mintmogul": "running", "port": port, "policy_sha256": co.policy.sha256}), flush=True)
    _serve(App(co), "0.0.0.0", port)  # noqa: S104 - container must listen on all interfaces  # nosec B104
