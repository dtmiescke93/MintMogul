"""One treasury for everything Goldloop runs.

Each engine keeps its own books (they stay the source of truth). The treasury reads them, adds them into one REAL
profit-and-loss, and runs the growth fund: a share of each business's REAL net profit is made available to grow the
others. Today that means MintMogul profit can pay for MIDAS ads and paid AI art (MintMogul sells to AI agents and needs
no ads). Same money rule as everywhere: only real, verified profit; never simulated money; never more than was earned.
"""
import json
import time
from pathlib import Path


def mintmogul_pnl(db_path):
    from mintmogul.analytics import finance
    from mintmogul.db import DB
    if not Path(db_path).exists():
        return None
    r = finance(DB(db_path))["real"]
    return {"revenue": round(r["verified_revenue"], 2), "net_profit": round(r["net_profit"], 2), "orders": r["orders"],
            "customers": r.get("customers", 0)}


def midas_pnl(mdb):
    r = mdb.one("""SELECT COALESCE(SUM(CASE WHEN kind='revenue' THEN amount END),0) rev,
                          COALESCE(SUM(amount),0) net, COUNT(CASE WHEN kind='revenue' THEN 1 END) n
                   FROM ledger WHERE simulated=0""")
    return {"revenue": round(r["rev"], 2), "net_profit": round(r["net"], 2), "orders": r["n"]}


def growth_fund(mdb, mm, pct, journal: Path):
    """Credit MIDAS with pct of MintMogul's real net profit (cumulative, never decreases, never negative)."""
    target = round(max(0.0, (mm or {}).get("net_profit", 0)) * pct, 2)
    have = float(mdb.get_setting("hq_credit_usd") or 0)
    if target > have:
        mdb.set_setting("hq_credit_usd", target)
        journal.parent.mkdir(parents=True, exist_ok=True)
        with journal.open("a") as f:
            f.write(json.dumps({"ts": time.time(), "from": "mintmogul", "to": "midas", "amount": round(target - have, 2),
                                "cumulative": target, "rule": f"{pct:.0%} of MintMogul real net profit"}) + "\n")
        mdb.log("win", "hq", f"growth fund: +${target - have:.2f} from MintMogul profit is now available for MIDAS ads/AI")
    return target
