import pytest

from mintmogul.bounties import BountyScout, amount_of
from mintmogul.ventures import Ventures, evidence, goal_ladder, pitch_line, surge

ADDR = "0x" + "77" * 20


def _sale(co, product_id, amount, buyer="0xbuyer", key=None, tx=None):
    import uuid
    key = key or uuid.uuid4().hex
    oid = co.db.x("INSERT INTO orders (order_key,product_id,buyer_id,amount_due,status,simulated,created_at) "
                  "VALUES (?,?,?,?,'delivered',0,datetime('now'))", (key, product_id, buyer, amount))
    co.db.x("INSERT INTO payments (order_id,provider,tx_ref,amount,status,simulated,network) "
            "VALUES (?,'x402',?,?,'verified',0,'base')", (oid, tx or "0x" + key[:32].ljust(64, "0"), amount))
    co.db.x("INSERT INTO ledger (ts,kind,amount,order_id,product_id,marketplace,simulated) "
            "VALUES (datetime('now'),'revenue',?,?,?,'x402_storefront',0)", (amount, oid, product_id))
    return oid


def test_goal_ladder():
    assert goal_ladder(6) == [1000, 2500, 5000, 10000, 25000, 50000]


def test_reward_only_for_real_money_then_clone_on_goal(built, monkeypatch):
    co = built
    monkeypatch.setenv("MINTMOGUL_OWN_ADDRESSES", ADDR)
    v = Ventures(co)
    v.tick()  # seeds one venture per category + broker
    board = {b["space"]: b for b in v.board()}
    p = co.db.one("SELECT id, category FROM products WHERE status='validated' ORDER BY id LIMIT 1")
    assert p["category"] in board and "broker" in board
    _sale(co, p["id"], 5.0, buyer=ADDR)  # our own wallet: never rewarded
    v.tick()
    me = {b["space"]: b for b in v.board()}[p["category"]]
    assert me["revenue_usd"] == 0 and me["hunger"] == 2 and me["momentum"] == 0
    _sale(co, p["id"], 0.5)
    v.tick()
    me = {b["space"]: b for b in v.board()}[p["category"]]
    assert me["revenue_usd"] == 0.5 and me["boost"] == 50 and me["momentum"] > 1 and me["hunger"] == 0
    assert v.weight_for([p["category"]]) == pytest.approx(1 + me["momentum"], abs=0.01)
    # decay without sales
    v.tick()
    assert {b["space"]: b for b in v.board()}[p["category"]]["momentum"] < me["momentum"]
    # reaching the $1,000 goal clones a venture into an uncovered space
    co.db.x("INSERT INTO opportunities (cluster_key,title,category,terms,paid_payers_30d,score) "
            "VALUES ('k1','gas oracle','gas-data','[\"gas\",\"oracle\",\"fees\"]',40,9)")
    n = len(v.board())
    _sale(co, p["id"], 1000.0)
    res = v.tick()
    assert res["cloned"] and res["cloned"][0]["goal_usd"] == 1000 and len(v.board()) == n + 1
    child = [b for b in v.board() if b["parent"]][0]
    assert child["revenue_usd"] == 0 and child["next_goal_usd"] == 1000  # same goals, fresh start


def test_clone_cap(built, monkeypatch):
    co = built
    v = Ventures(co)
    v.max = 1
    v.tick()
    assert len([b for b in v.board() if b["status"] == "active"]) == 1


def test_evidence_and_pitch_only_state_verified_numbers(built, monkeypatch):
    co = built
    monkeypatch.setenv("MINTMOGUL_OWN_ADDRESSES", ADDR)
    p = co.db.one("SELECT id, slug FROM products WHERE status='validated' ORDER BY id LIMIT 1")
    assert pitch_line(co, p["slug"]) == ""  # nothing proven: no claim at all
    for i in range(3):
        _sale(co, p["id"], 0.01, buyer=f"0xa{i}")
    _sale(co, p["id"], 0.01, buyer=ADDR)
    e = evidence(co, p["slug"])
    assert e["paid_calls"] == 3 and e["unique_payers"] == 3 and len(e["recent_transactions"]) == 3
    assert "3 paid calls from 3 agents" in pitch_line(co, p["slug"])


def test_surge_needs_measured_demand(built):
    co = built
    p = co.db.one("SELECT id, slug FROM products WHERE status='validated' ORDER BY id LIMIT 1")
    assert surge(co, p["slug"]) == (1.0, "")
    for i in range(4):  # older baseline
        oid = _sale(co, p["id"], 0.01, buyer=f"0xold{i}")
        co.db.x("UPDATE orders SET created_at=datetime('now','-5 days') WHERE id=?", (oid,))
    for i in range(12):
        _sale(co, p["id"], 0.01, buyer=f"0xnew{i}")
    m, why = surge(co, p["slug"])
    assert 1.0 < m <= 1.5 and "12 paid calls in 24h" in why


def test_bounty_parsing_and_owner_queue(co):
    assert amount_of("Fix bug ($250)", "💎 Bounty", "") == 250 and amount_of("no money") is None
    assert amount_of("$1,500 reward") == 1500

    class FakeHttp:
        def get_json(self, url, source, **kw):
            return {"items": [{"html_url": "https://github.com/o/r/issues/1", "title": "Add parser $300",
                               "labels": [{"name": "💎 Bounty"}], "repository_url": "https://api.github.com/repos/o/r",
                               "body": "", "updated_at": "2026-11-20T00:00:00Z"}]}
    co.http = FakeHttp()
    assert BountyScout(co).run()["status"] == "disabled"  # owner rule: no data collected from GitHub
    assert co.db.one("SELECT COUNT(*) FROM bounties")[0] == 0


def test_http_client_refuses_github_hosts(co):
    import pytest

    from mintmogul.http import Http
    for url in ("https://api.github.com/search/issues?q=x", "https://raw.githubusercontent.com/a/b/c",
                "https://github.com/a/b"):
        with pytest.raises(PermissionError):
            Http(co.db).request("GET", url, "test")
