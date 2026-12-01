"""The Goldloop cycle: one P&L across businesses, growth fund, one sale stream."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "midas"))
sys.path.insert(1, str(ROOT))


def test_company_loop_one_pnl_growth_fund_and_sale_stream(tmp_path, monkeypatch):
    from hq import bus, loop
    from mintmogul.db import DB as MMDB
    monkeypatch.setenv("MIDAS_DATA", str(tmp_path / "midas"))
    (tmp_path / "midas").mkdir()
    mm = MMDB(tmp_path / "mintmogul.db")
    mm.x("INSERT INTO ledger (ts,kind,amount,order_id,product_id,marketplace,simulated,memo) VALUES (1,'revenue',40,NULL,NULL,'x402',0,'API pack')")
    mm.x("INSERT INTO ledger (ts,kind,amount,order_id,product_id,marketplace,simulated,memo) VALUES (1,'revenue',999,NULL,NULL,'x402',1,'paper')")
    sales = []
    monkeypatch.setenv("GOLDLOOP_OUTBOX_DB", str(tmp_path / "outbox.sqlite3"))
    monkeypatch.setattr(bus, "announce_sale", lambda biz, amt, what, event_key=None: sales.append((biz, amt)))
    s = loop.cycle(tmp_path, midas_port=1, mm_port=1)
    assert s["businesses"]["mintmogul"]["pnl"]["revenue"] == 40              # simulated money never counts
    assert s["company"]["growth_fund_to_midas"] == 8                          # 20% of MintMogul's real profit
    assert sales == []                                                        # first run only bookmarks old sales
    mm.x("INSERT INTO ledger (ts,kind,amount,order_id,product_id,marketplace,simulated,memo) VALUES (2,'revenue',10,NULL,NULL,'x402',0,'Data feed')")
    s = loop.cycle(tmp_path, midas_port=1, mm_port=1)
    assert sales == [("MintMogul", 10.0)] and s["company"]["growth_fund_to_midas"] == 10
    loop.cycle(tmp_path, midas_port=1, mm_port=1)
    assert len(sales) == 1                                                    # each sale announced once
    st = json.loads((tmp_path / "hq" / "status.json").read_text())
    assert st["company"]["real_revenue"] == 50 and st["brand"]
    assert len((tmp_path / "hq" / "journal.jsonl").read_text().splitlines()) == 2
    # the growth fund reaches the MIDAS ad wallet (live mode) and ends the "before first sale" state
    from midas import config, engine
    from midas.db import DB
    mdb = DB(tmp_path / "midas" / "midas.db", quiet=True)
    mdb.set_setting("mode", "live")
    w = engine.Engine(mdb).wallet(config.all_settings(mdb))
    assert w["company_fund"] == 10 and w["available"] >= 10 and not w["pre_sale"]
