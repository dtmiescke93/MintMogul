"""The Goldloop cycle. Run by ops/run_all.py every 5 minutes (or `python -m hq.loop --once`)."""
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "midas"):                    # `midas` must resolve to midas/midas (the package)
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from hq import brand, bus, treasury                # noqa: E402


def _health(url):
    try:
        return json.loads(urllib.request.urlopen(url, timeout=8).read() or b"{}") or {"ok": True}  # noqa: S310 fixed http://127.0.0.1 URL
    except Exception as e:
        return {"error": type(e).__name__}


def cycle(data_dir=None, midas_port=None, mm_port=None):
    from midas.db import DB
    data = Path(data_dir or os.environ.get("MINTMOGUL_DATA", "/data"))
    mm_db = data / "mintmogul.db"
    mdb = DB(Path(os.environ.get("MIDAS_DATA") or data / "midas") / "midas.db", quiet=True)
    pct = float(os.environ.get("HQ_GROWTH_FUND_PCT", "0.2"))
    mm = None
    try:
        mm = treasury.mintmogul_pnl(mm_db)
    except Exception as e:
        mdb.log("warn", "hq", f"could not read MintMogul books: {e}")
    md = treasury.midas_pnl(mdb)
    credit = treasury.growth_fund(mdb, mm, pct, data / "hq" / "journal.jsonl")
    # one event stream: MintMogul's real sales announced like MIDAS's
    last = int(mdb.get_setting("hq_mm_last_sale") or 0)
    if mm_db.exists():
        try:
            for s in bus.new_mintmogul_sales(mm_db, last):
                if last:                              # first run only sets the bookmark (no flood of old sales)
                    bus.announce_sale("MintMogul", float(s["amount"]), s["memo"] or "sale", event_key="mintmogul:ledger:" + str(s["id"]))
                last = max(last, s["id"])
            mdb.set_setting("hq_mm_last_sale", last or 1)
        except Exception as e:
            mdb.log("warn", "hq", f"MintMogul sale feed: {e}")
    try:
        bus.dispatch_pending(limit=25)
    except Exception as e:
        mdb.log("warn", "hq", f"Goldloop event relay: {e}")
    total_rev = round((mm or {}).get("revenue", 0) + md["revenue"], 2)
    total_net = round((mm or {}).get("net_profit", 0) + md["net_profit"], 2)
    status = {"brand": brand.name(), "ts": time.time(),
              "company": {"real_revenue": total_rev, "real_net_profit": total_net,
                          "growth_fund_to_midas": credit, "growth_fund_pct": pct},
              "businesses": {
                  "mintmogul": {**brand.BUSINESSES["mintmogul"], "pnl": mm,
                                "health": _health(f"http://127.0.0.1:{mm_port or os.environ.get('PORT', '8080')}/health")},
                  "midas": {**brand.BUSINESSES["midas"], "pnl": md,
                            "health": _health(f"http://127.0.0.1:{midas_port or os.environ.get('MIDAS_PORT', '8787')}/health")}}}
    status["event_outbox"] = bus.outbox.stats()
    try:
        from hq.commerce_targets import snapshot as commerce_targets_snapshot
        status["commerce_integration_catalog"] = commerce_targets_snapshot(mdb)
    except Exception as e:
        mdb.log("warn", "hq", f"commerce integration catalog: {e}")
    try:
        from hq.adapter_contract import AdapterRuntime
        status["adapter_runtime"] = AdapterRuntime().audit_summary()
    except Exception as e:
        mdb.log("warn", "hq", f"adapter runtime status: {e}")
    try:
        from hq.integrations import IntegrationRegistry
        status["integrations"] = IntegrationRegistry().summary()
    except Exception as e:
        mdb.log("warn", "hq", f"integration registry status: {e}")
    try:                                              # one Goldloop view of the complete MIDAS retail lifecycle
        from midas import commerce_loop
        status["commerce"] = commerce_loop.snapshot(mdb)
    except Exception as e:
        mdb.log("warn", "hq", f"commerce pipeline snapshot: {e}")
    try:                                              # what worked becomes what's next (daily)
        from hq import feeder
        nxt = feeder.run(mdb)
        if nxt:
            status["next"] = {k: nxt[k] for k in ("themes", "angles", "hunt", "boosted")}
    except Exception as e:
        mdb.log("warn", "hq", f"loop feeder: {e}")
    try:                                              # 8 sector overseers (daily) + chief of staff
        from hq import overseers
        rep = overseers.run(mdb, status)
        status["sectors"] = {k: {"flags": v["flags"], "did": v["did"], "next": v["next"]} for k, v in rep.get("sectors", {}).items()}
    except Exception as e:
        mdb.log("warn", "hq", f"overseers: {e}")
    try:                                              # daily internet scan on THIS server (not GitHub), after 11:00 UTC
        import subprocess
        from hq import vault
        vault.ensure(data)
        last = float(mdb.get_setting("hq_scan_last") or 0)
        if (os.environ.get("DAILY_SCAN", "on").lower() not in ("0", "off", "false") and time.gmtime().tm_hour >= 11
                and time.strftime("%Y-%m-%d", time.gmtime(last)) != time.strftime("%Y-%m-%d", time.gmtime())):
            subprocess.Popen([sys.executable, "-m", "hq.daily_scan"], cwd=str(ROOT),  # noqa: S603 fixed module
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            mdb.set_setting("hq_scan_last", time.time())
    except Exception as e:
        mdb.log("warn", "hq", f"daily scan: {e}")
    try:                                              # MintMogul freelance desk: every 2 hours, in the background
        import subprocess
        last = float(mdb.get_setting("hq_freelance_last") or 0)
        if mm_db.exists() and os.environ.get("FREELANCE", "on").lower() not in ("0", "off", "false") and time.time() - last > 7200:
            subprocess.Popen([sys.executable, "-m", "hq.freelance"], cwd=str(ROOT),  # noqa: S603 fixed module
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            mdb.set_setting("hq_freelance_last", time.time())
        from hq import freelance
        status["freelance"] = freelance.summary(mm_db) if mm_db.exists() else {}
    except Exception as e:
        mdb.log("warn", "hq", f"freelance: {e}")
    try:                                              # AI channels: render today's videos in the background
        import subprocess
        lock = Path(os.environ.get("MIDAS_DATA") or data / "midas") / "channels" / ".running"
        if os.environ.get("CHANNELS", "on").lower() not in ("0", "off", "false") and not lock.exists():
            subprocess.Popen([sys.executable, "-m", "midas.channels"], cwd=str(ROOT / "midas"),  # noqa: S603 fixed module
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except Exception as e:
        mdb.log("warn", "hq", f"channels: {e}")
    try:                                              # new lessons from GitHub reach the agents without a redeploy
        from hq import sync
        n = sync.pull(data)
        if n:
            status["lessons_synced"] = n
    except Exception as e:
        mdb.log("warn", "hq", f"lesson sync: {e}")
    try:                                              # morning page + interrupt list (owner's phone)
        from hq import morning
        status["morning"] = morning.run(mdb, mm_db if mm_db.exists() else None, status)["sent"]
    except Exception as e:
        mdb.log("warn", "hq", f"morning page: {e}")
    try:
        from hq import markets, seasons
        status["markets"] = markets.status()
        status["season"] = seasons.market_notes()
    except Exception:
        pass
    try:
        from hq import freebrain
        status["brain"] = freebrain.status()
    except Exception:
        pass
    out = data / "hq" / "status.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(status, indent=1))
    tmp.replace(out)
    return status


if __name__ == "__main__":
    print(json.dumps(cycle(), indent=1))
