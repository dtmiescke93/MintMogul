"""Store approvals (owner 2026-12-21): nothing is refused for good because of a store's rule. What needs a store's
approval waits off that store, the owner is told, and it lists by itself once he says it's approved."""
import io
import pathlib
import urllib.error

import pytest

from midas import agent, approvals, connectors, db as dbm, notify, params, restock, stock

SUP = {"name": "K", "feed_url": "https://k.example/f.csv", "returns": True, "handling_days": 1, "ship": 4.0,
       "marketplaces": ["walmart", "ebay", "amazon"], "ship_from_zip": "53050"}
UPC = "012345678905"


def item(title="Nike Elite Crew Socks 3 Pack", brand="Nike, Inc.", upc=UPC, **k):
    return dict({"upc": upc, "title": title, "brand": brand, "cost": 6.0, "ship": 4.0, "stock": 80, "msrp": 0, "map": 0,
                 "supplier": "K"}, **k)


class WIO:
    def configured(self): return True
    def lookup(self, upc):
        return {"found": True, "in_stock": False, "price": 39.99, "reviews": 900, "rating": 4.6, "item_id": "1",
                "title": "Walmart name", "description": "d", "image": ""}


class WM:
    errors = None
    def __init__(self): self.offers = []
    def configured(self): return True
    def offer_match(self, sku, upc, price, qty, **k): self.offers.append(upc); return {"feed_id": f"F{len(self.offers)}"}
    def set_inventory(self, sku, q): pass
    def feed_status(self, fid):
        if not self.errors:
            return {"feedStatus": "PROCESSED", "itemsFailed": 0}
        return {"feedStatus": "PROCESSED", "itemsFailed": 1, "itemDetails": {"itemIngestionStatus": [
            {"ingestionErrors": {"ingestionError": [{"description": self.errors}]}}]}}


class EB:
    fail = None
    def __init__(self): self.listed = []
    def configured(self): return True
    def ensure_location(self, s): return "loc"
    def list_by_upc(self, sku, upc, *a, **k):
        if self.fail:
            raise urllib.error.HTTPError("https://api.ebay.com", 400, "Bad Request", {}, io.BytesIO(self.fail.encode()))
        self.listed.append(upc); return {"offer_id": "O1", "listing_id": "L1"}
    def set_quantities(self, rows): pass


class AM:
    limits, reply = [], {}
    def __init__(self): self.offers = []
    def configured(self): return True
    def asin_for_upc(self, upc): return "B0TEST"
    def restrictions(self, asin): return self.limits
    def create_offer(self, sku, asin, *a, **k): self.offers.append(asin); return self.reply
    def set_quantity(self, *a, **k): pass


@pytest.fixture
def w(tmp_path, monkeypatch):
    db = dbm.DB(str(tmp_path / "a.db"), quiet=True)
    db.set_setting("suppliers", [SUP])
    pings = []
    monkeypatch.setattr(notify, "send", lambda title, msg, *a, **k: pings.append(f"{title}: {msg}") or True)
    wm, eb, am = WM(), EB(), AM()
    monkeypatch.setattr(connectors, "get", lambda n: {"walmart": wm, "ebay": eb, "amazon_sp": am}.get(n))
    monkeypatch.setattr(agent, "get_db", lambda: db)
    return type("W", (), dict(db=db, pings=pings, wm=wm, eb=eb, am=am))


def go(w, *items):
    feeds = {"K": list(items) or [item()]}
    stock.refresh(w.db, feeds)
    restock.tick(w.db, wm=w.wm, feeds=feeds, wio=WIO())
    restock.verify(w.db, wm=w.wm)
    restock.cross_list(w.db, eb=w.eb, am=w.am)


def rows(w):
    return {(r["store"], r["name"]): r for r in approvals.view(w.db)["items"]}


def target(w, upc=UPC):
    return next(t for t in w.db.get_setting("restock_targets") if t["upc"] == upc)


def test_a_gated_brand_waits_and_tells_the_owner_once(w):
    go(w); go(w)
    assert w.wm.offers == [] and w.eb.listed == []
    assert rows(w)[("walmart", "nike")]["status"] == "waiting" and rows(w)[("ebay", "nike")]["n"] == 1
    assert len(w.pings) == 1 and "nike" in w.pings[0].lower()
    tasks = [t for t in w.db.get_setting("_human_tasks") if not t["done"]]
    assert len(tasks) == 1 and "Nike" in tasks[0]["title"]


def test_other_stores_still_sell_it_while_one_waits(w):
    go(w)
    assert w.am.offers == ["B0TEST"] and target(w)["amazon_sku"]       # Amazon itself said no approval is needed


def test_many_brands_make_one_message(w):
    go(w, item(), item("LEGO Classic Bricks", "The LEGO Group", "036000291452"), item("Bose Speaker", "Bose", "070847811169"))
    assert len(w.pings) == 1 and all(b in w.pings[0] for b in ("Nike", "Lego", "Bose"))


def test_approving_lists_it_by_itself(w):
    go(w)
    rid = rows(w)[("walmart", "nike")]["id"]
    assert approvals.decide(w.db, rid, "approved")["ok"]
    go(w)
    assert w.wm.offers == [UPC] and w.eb.listed == []                   # eBay is its own yes
    assert approvals.decide(w.db, rows(w)[("ebay", "nike")]["id"], "approved")["ok"]
    go(w)
    assert w.eb.listed == [UPC]
    assert not [t for t in w.db.get_setting("_human_tasks") if not t["done"]]


def test_applied_waits_quietly_and_skip_keeps_it_off_that_store(w):
    go(w)
    approvals.decide(w.db, rows(w)[("walmart", "nike")]["id"], "applied")
    approvals.decide(w.db, rows(w)[("ebay", "nike")]["id"], "skip")
    go(w)
    assert w.wm.offers == [] and w.eb.listed == [] and len(w.pings) == 1
    assert rows(w)[("walmart", "nike")]["status"] == "applied"


def test_walmart_asking_for_approval_becomes_a_request_and_reopens_if_it_still_says_no(w):
    w.wm.errors = "This item requires category approval. Submit compliance documentation."
    lamp = item("Raid Bug Spray", "Raid")
    go(w, lamp)
    (r,) = [x for x in approvals.view(w.db)["items"] if x["store"] == "walmart"]
    assert target(w)["status"] == "approval" and "category approval" in r["reason"] and len(w.pings) == 1
    go(w, lamp)
    assert len(w.wm.offers) == 1                                        # never sent again while it waits
    approvals.decide(w.db, r["id"], "approved")
    go(w, lamp)
    assert len(w.wm.offers) == 2 and rows(w)[("walmart", r["name"])]["status"] == "waiting" and len(w.pings) == 2


def test_an_ordinary_rejection_isnt_an_approval(w):
    w.wm.errors = "Invalid GTIN: checksum failed"
    go(w, item("Desk Lamp", "Acme"))
    assert target(w)["status"] == "error" and not approvals.view(w.db)["items"]


def test_ebays_real_reason_is_read_from_its_answer(w):
    w.eb.fail = '{"errors":[{"message":"You need approval to list this brand."}]}'
    go(w, item("Acme Watch", "Acme"))
    assert "approval" in rows(w)[("ebay", "acme")]["reason"]
    w.eb.fail = None
    approvals.decide(w.db, rows(w)[("ebay", "acme")]["id"], "approved")
    go(w, item("Acme Watch", "Acme"))
    assert w.eb.listed == [UPC]


def test_amazon_says_which_items_need_approval_and_where_to_apply(w):
    w.am.limits = [{"code": "APPROVAL_REQUIRED", "message": "You need approval to list in this brand.", "link": "https://sellercentral.amazon.com/hz/approvalrequest?asin=B0TEST"}]
    go(w, item("Acme Lamp", "Acme"))
    r = rows(w)[("amazon", "acme")]
    assert w.am.offers == [] and r["status"] == "waiting" and r["link"].endswith("asin=B0TEST")


def test_an_item_amazon_never_allows_is_noted_not_asked(w):
    w.am.limits = [{"code": "NOT_ELIGIBLE", "message": "You are not eligible to list this product.", "link": ""}]
    go(w, item("Acme Lamp", "Acme"))
    assert w.am.offers == [] and rows(w)[("amazon", "Acme Lamp")]["status"] == "refused" and w.pings == []


def test_an_offer_amazon_refuses_is_never_counted_as_listed(w):
    w.am.reply = {"status": "INVALID", "issues": [{"severity": "ERROR", "message": "price missing"}]}
    go(w, item("Acme Lamp", "Acme"))
    assert not target(w).get("amazon_sku") and "price missing" in target(w)["amazon_error"]


def test_a_reminder_after_a_week(w):
    go(w)
    w.db.x("UPDATE approvals SET notified=notified-8*86400")
    approvals.flush(w.db)
    approvals.flush(w.db)
    assert len(w.pings) == 2


def test_ask_midas_can_list_and_decide(w):
    go(w)
    assert len(agent.t_approvals()["items"]) == 2
    assert agent.t_approvals("approved", brand="Nike", store="walmart")["ok"]
    assert rows(w)[("walmart", "nike")]["status"] == "approved" and rows(w)[("ebay", "nike")]["status"] == "waiting"
    assert "error" in agent.t_approvals("approved", brand="Zzz")
    assert agent.only_reads("approvals", {}) and not agent.only_reads("approvals", {"action": "approved"})


def test_the_picker_keys_reach_the_server_and_are_asked_for(tmp_path):
    wf = (pathlib.Path(__file__).resolve().parents[2] / ".github/workflows/deploy-fly.yml").read_text()
    for k in ("WALMART_IO_CONSUMER_ID", "WALMART_IO_PRIVATE_KEY", "WALMART_IO_KEY_VERSION", "WALMART_IO_PUBLISHER_ID"):
        assert f"{k}: ${{{{ secrets.{k} }}}}" in wf and wf.count(k) >= 3
    assert any("WALMART_IO_CONSUMER_ID" in c["fix"] for c in params.setup_checks(dbm.DB(str(tmp_path / "p.db"), quiet=True)))
