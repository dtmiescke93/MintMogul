import json

from mintmogul.discovery import Signal, store_signals
from mintmogul.discovery.adapters import X402Bazaar
from mintmogul.rivals import RivalLab
from mintmogul.strategist import Strategist

from .test_social_growth import live_company


def _rival(url, title, price, payers, calls, body=""):
    return Signal("x402_bazaar", url, url, title, body or title, "0xseller", "", "paid_usage",
                  {"unique_payers_30d": payers, "calls_30d": calls, "price_usd": price})


def test_interface_is_captured_from_published_metadata():
    it = {"resource": "https://r.example/api", "accepts": [{"amount": "5000", "payTo": "0xs"}],
          "quality": {"l30DaysUniquePayers": 9, "l30DaysTotalCalls": 90},
          "extensions": {"bazaar": {"info": {"input": {"method": "POST", "body": {"wallet": "0xabc", "chain": "base"}},
                                             "output": {"example": {"balance": "1", "symbol": "USDC"}}}}}}
    m = X402Bazaar.to_signal(it).metrics
    assert m["input_example"] == {"wallet": "0xabc", "chain": "base"} and m["output_fields"] == ["balance", "symbol"]


def test_scan_rank_match_and_act(make_company):
    co = live_company(make_company)
    store_signals(co.db, [
        _rival("https://a.example/portfolio", "Wallet portfolio token balance across chains with usd value", 0.05, 300, 9000),
        _rival("https://b.example/cheap", "Cheap prompt injection attack detection for untrusted agent text security", 0.0005, 50, 4000),
        _rival("https://c.example/weather", "Hyperlocal weather forecast radar storm alerts", 0.01, 40, 2000),
        _rival("https://d.example/wash", "Self test ping", 0.01, 1, 99999),  # one payer: excluded
    ])
    out = RivalLab(co).run()
    rows = {r["url"]: r for r in RivalLab(co).top(50)}
    assert "https://d.example/wash" not in rows
    a = rows["https://a.example/portfolio"]
    assert a["status"] == "covered_cheaper" and a["our_slug"] and any("cheaper" in e for e in a["edge"])
    assert rows["https://b.example/cheap"]["status"] == "covered_pricier"
    w = rows["https://c.example/weather"]["status"]
    assert w.startswith("gap_") and out["gap_filed"] >= 1
    assert co.db.one("SELECT COUNT(*) FROM custom_requests WHERE requester='rival-lab'")[0] >= 1
    # ranked by estimated monthly revenue
    top = RivalLab(co).top(3)
    assert top[0]["est_monthly_usd"] >= top[1]["est_monthly_usd"]
    # a cheaper rival becomes a Strategist price-test proposal
    props = Strategist(co).propose_from_data()
    assert any(p["action"] == "price_test" and "rival" in p["hypothesis"] for p in props)
    # rerun is idempotent: no second build request for the same rival
    n = co.db.one("SELECT COUNT(*) FROM custom_requests WHERE requester='rival-lab'")[0]
    RivalLab(co).run()
    assert co.db.one("SELECT COUNT(*) FROM custom_requests WHERE requester='rival-lab'")[0] == n
    assert json.dumps(out)


def test_daily_build_cap(make_company):
    co = live_company(make_company)
    store_signals(co.db, [_rival(f"https://g{i}.example/x", f"Unique niche service number {i} for zebra herding logistics",
                                 0.01, 10 + i, 100) for i in range(8)])
    out = RivalLab(co).run()
    assert out["gap_filed"] <= 3
