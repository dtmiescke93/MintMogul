"""Goldloop, one loop: MintMogul (AI-to-AI storefront) + MIDAS (kids' books, Wigglebee Books) + the Goldloop cycle (hq/).

Closed loop: both run forever; if either crashes it is restarted with backoff, and a hung MIDAS dashboard
(no answer for 3 checks) is restarted too. MintMogul keeps the public port (Fly health check /health);
MIDAS serves its dashboard on 8787 (reachable from the internet only when DASHBOARD_PASSWORD is set).
"""
import os
import signal
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MIDAS_PORT = os.environ.get("MIDAS_PORT", "8787")
PROCS = {
    "mintmogul": [sys.executable, "-m", "mintmogul", "run"],
    "midas": [sys.executable, os.path.join(HERE, "midas", "run.py"), "--port", MIDAS_PORT],
}
# MintMogul's own SEO data service (DataForSEO-compatible), only once its login is set. Listens on this machine only:
# OpenSEO, when run beside it, reaches it at http://127.0.0.1:8790.
if os.environ.get("SEODATA_LOGIN") and os.environ.get("SEODATA_PASSWORD"):
    PROCS["seodata"] = [sys.executable, "-m", "hq.seodata.server", "--host", "127.0.0.1",
                        "--port", os.environ.get("SEODATA_PORT", "8790")]
running, restarts, last_start, misses = {}, {}, {}, {"midas": 0}
stop = False


def log(msg):
    print(f"[run_all] {time.strftime('%Y-%m-%d %H:%M:%S')} {msg}", flush=True)


def start(name):
    env = dict(os.environ)
    env.setdefault("MIDAS_DATA", os.path.join(env.get("MINTMOGUL_DATA", "/data"), "midas"))
    if env.get("MINTMOGUL_PUBLIC_URL"):          # MIDAS pages live on the same public address (forwarded by MintMogul)
        env.setdefault("PUBLIC_URL", env["MINTMOGUL_PUBLIC_URL"])
        env.setdefault("SITE_URL", env["MINTMOGUL_PUBLIC_URL"])
    os.makedirs(env["MIDAS_DATA"], exist_ok=True)
    running[name] = subprocess.Popen(PROCS[name], cwd=HERE, env=env)  # noqa: S603 fixed commands defined above
    last_start[name] = time.time()
    log(f"started {name} (pid {running[name].pid})")


def _low_priority():
    try:
        os.nice(10)
    except OSError:
        pass


def midas_alive():
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{MIDAS_PORT}/health", timeout=10).read(256)
        return True
    except urllib.error.HTTPError:
        return True                      # 401 (password) still means it is serving
    except Exception:
        return False


def shutdown(*_):
    global stop
    stop = True
    for p in running.values():
        p.terminate()


HQ_EVERY = int(os.environ.get("HQ_EVERY_SECONDS", "300"))
HQ_TIMEOUT = int(os.environ.get("HQ_TIMEOUT_SECONDS", "1200"))   # a slow first cycle (daily batch) gets time to finish
_hq_last = [0.0]
_hq = {"proc": None, "t0": 0.0}
_HQ_ERR = "/tmp/goldloop_cycle.err"


def company_cycle():
    """The Goldloop cycle (one P&L, growth fund, one event stream). Separate process: a crash can't hurt either engine.
    Runs in the background, so the supervisor keeps watching (and restarting) the two engines while it works."""
    p = _hq["proc"]
    if p is not None:
        if p.poll() is None:
            if time.time() - _hq["t0"] > HQ_TIMEOUT:
                p.kill()
                log(f"Goldloop cycle stopped after {HQ_TIMEOUT}s (still running); next one starts on schedule")
                _hq["proc"] = None
            return
        if p.returncode:
            try:
                err = open(_HQ_ERR).read()[-300:]
            except OSError:
                err = ""
            log(f"Goldloop cycle failed: {err.strip()}")
        _hq["proc"] = None
    if time.time() - _hq_last[0] < HQ_EVERY:
        return
    _hq_last[0] = time.time()
    env = dict(os.environ)
    env.setdefault("MIDAS_DATA", os.path.join(env.get("MINTMOGUL_DATA", "/data"), "midas"))
    try:
        _hq["proc"] = subprocess.Popen([sys.executable, "-m", "hq.loop"], cwd=HERE, env=env,  # noqa: S603 fixed command
                                       stdout=subprocess.DEVNULL, stderr=open(_HQ_ERR, "w"),   # file: a pipe could fill up
                                       preexec_fn=_low_priority)  # background work never starves the web pages
        _hq["t0"] = time.time()
    except Exception as e:
        log(f"Goldloop cycle error: {e}")


def _vault():
    """Knowledge vault on the server volume (seeded from the repo, grows from the daily server scan)."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from hq import vault
        vault.ensure(os.environ.get("MINTMOGUL_DATA", "/data"))
    except Exception as e:
        print("vault:", e)


def main():
    _vault()
    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    for n in PROCS:
        start(n)
    _hq_last[0] = time.time() - HQ_EVERY + 60          # first Goldloop cycle a minute after start
    while not stop:
        time.sleep(15)
        company_cycle()
        for n, p in list(running.items()):
            if stop:
                break
            if p.poll() is not None:
                restarts[n] = restarts.get(n, 0) + 1 if time.time() - last_start[n] < 600 else 1
                wait = min(300, 5 * 2 ** min(restarts[n], 6))
                log(f"{n} exited with code {p.returncode}; restart #{restarts[n]} in {wait}s")
                time.sleep(wait)
                start(n)
        if not stop and time.time() - last_start["midas"] > 90:
            misses["midas"] = 0 if midas_alive() else misses["midas"] + 1
            if misses["midas"] >= 3:
                log("midas dashboard not answering; restarting it")
                running["midas"].kill()
                misses["midas"] = 0
    for p in running.values():
        try:
            p.wait(20)
        except Exception:
            p.kill()


if __name__ == "__main__":
    main()
