"""The real store connection code, end to end, against fake store servers that enforce the stores' documented rules."""
import json
import time
import urllib.request

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from fake_stores import World
from midas import approvals, config, connectors, db as dbm, fulfill, restock, sales_sync, sellsites, stock, topsources

LAMP, FAN = "012345678905", "036000291452"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PEM = KEY.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
SECRETS = {"WALMART_CLIENT_ID": "a", "WALMART_CLIENT_SECRET": "b", "WALMART_IO_CONSUMER_ID": "c", "WALMART_IO_PRIVATE_KEY": PEM.replace("\n", "\\n"),
           "EBAY_CLIENT_ID": "e", "EBAY_CLIENT_SECRET": "f", "EBAY_REFRESH_TOKEN": "g", "EBAY_FULFILLMENT_POLICY": "BASE", "EBAY_PAYMENT_POLICY": "PP",
           "EBAY_RETURN_POLICY": "RP", "EBAY_LOCATION_KEY": "home", "AMAZON_SP_CLIENT_ID": "h", "AMAZON_SP_CLIENT_SECRET": "i",
           "AMAZON_SP_REFRESH_TOKEN": "j", "AMAZON_SELLER_ID": "SELLER"}
SUP = {"name": "K", "feed_url": "https://dist.example/feed.csv", "format": "csv", "returns": True, "handling_days": 1, "ship": 4.0, "order_email": "po@dist.example",
       "marketplaces": ["walmart", "ebay", "amazon"], "ship_from_city": "Mayville", "ship_from_state": "WI", "ship_from_zip": "53050"}


@pytest.fixture
def w(tmp_path, monkeypatch):
    world = World({LAMP: dict(title="Black Metal Desk Lamp", brand="Acme", cost=9.0, stock=60, price=39.99, reviews=900),
                   FAN: dict(title="Blue Tower Fan 32 inch", brand="", cost=12.0, stock=45, price=49.99, reviews=700)}, KEY.public_key())
    monkeypatch.setattr(urllib.request, "urlopen", world.urlopen)
    monkeypatch.setattr(config, "secret", lambda k, *a: SECRETS.get(k, ""))
    monkeypatch.setattr(sellsites, "on", lambda *a, **k: True)
    monkeypatch.setattr(time, "sleep", lambda s: None)
    for c in (connectors.Walmart, connectors.EBay, connectors.AmazonSP):
        c._tok = (None, 0)
    eb = connectors.get("ebay")
    for a in ("_locs", "_pols", "_aspect_cache"):
        eb.__dict__.pop(a, None)
    connectors.get("amazon_sp").__dict__.clear()
    topsources.EBAY_TOKEN.clear() if hasattr(topsources.EBAY_TOKEN, "clear") else None
    topsources.EBAY_TOKEN.update(tok=None, exp=0)
    world.db = dbm.DB(str(tmp_path / "a.db"), quiet=True)
    world.db.set_setting("suppliers", [SUP])
    world.mail = []
    return world


def list_all(w):
    stock.refresh(w.db)
    restock.tick(w.db)
    restock.verify(w.db)
    restock.cross_list(w.db)
    stock.push(w.db)


def targets(w):
    return {t["upc"]: t for t in w.db.get_setting("restock_targets")}


def orders(w, search=lambda *a, **k: (False, None)):
    return fulfill.tick(w.db, mail=lambda to, s, b: (w.mail.append((to, s, b)) or True, "id"), search=search)


def test_items_list_on_all_three_stores_through_the_real_apis(w):
    list_all(w)
    t = targets(w)
    assert all(x["status"] == "listed" and x.get("feed_ok") for x in t.values()), t
    assert set(w.eb["live"]) == set(w.az["listings"]) == {f"rs-{LAMP}", f"rs-{FAN}"}, (t[LAMP].get("ebay_error"), t[LAMP].get("amazon_error"))
    assert w.wm["lag"][f"rs-{LAMP}"] == 1 and w.az["listings"][f"rs-{LAMP}"]["lead"] == 1
    asp = w.eb["items"][f"rs-{LAMP}"]["product"]["aspects"]
    assert asp["Brand"] == ["Acme"] and asp["Color"] == ["Black"]                 # read from the name, never made up
    shown = w.wm["inv"][f"rs-{LAMP}"] + w.eb["items"][f"rs-{LAMP}"]["availability"]["shipToLocationAvailability"]["quantity"] + w.az["listings"][f"rs-{LAMP}"]["qty"]
    assert 0 < shown <= 60 - stock._rules()[1]
    assert not [b for b in w.bad if b[2] != 404 and "location" not in b[1]], w.bad


def test_a_sale_on_every_store_is_ordered_shipped_and_confirmed(w):
    list_all(w)
    s = f"rs-{LAMP}"
    w.sell_walmart("WPO1", s, 2); w.sell_ebay("EB1", s); w.sell_amazon("AZ1", s, 3)
    w.sell_walmart("WPO2", f"rs-{FAN}")
    orders(w)
    rows = {r["order_id"]: dict(r) for r in w.db.q("SELECT * FROM orders")}
    assert {k: (r["status"], r["qty"]) for k, r in rows.items()} == {"WPO1": ("ordered", 2), "EB1": ("ordered", 1), "AZ1": ("ordered", 3), "WPO2": ("ordered", 1)}
    price = w.az["listings"][s]["price"]
    assert rows["AZ1"]["price"] == round(price * 3, 2) and rows["WPO1"]["price"] == round(w.wm["price"][s] * 2, 2)
    assert json.loads(rows["AZ1"]["ship_to"])["address1"] == "7 Ash St" and set(w.wm["acked"]) == {"WPO1", "WPO2"}
    assert len(w.mail) == 4 and all(m[0] == "po@dist.example" for m in w.mail)
    num = dict(WPO1="1Z999AA10123456784", EB1="1Z999AA10123456793", AZ1="1Z999AA10123456800", WPO2="1Z999AA10123456819")
    for k, r in rows.items():
        fulfill.add_tracking(w.db, r["id"], "UPS", num[k])
    orders(w)
    assert {r["status"] for r in w.db.q("SELECT status FROM orders")} == {"confirmed"}, [dict(r)["note"] for r in w.db.q("SELECT note FROM orders")]
    assert len(w.wm["shipped"]) == 2 and len(w.eb["shipped"]) == 1 and len(w.az["shipped"]) == 1
    assert w.az["shipped"][0][1]["packageDetail"]["orderItems"] == [{"orderItemId": "AZ1-1", "quantity": 3}]


def test_an_unlisted_carrier_is_named_for_amazon(w):
    list_all(w)
    w.sell_amazon("AZ1", f"rs-{LAMP}")
    connectors.get("amazon_sp").ship("AZ1", ["AZ1-1"], "Spee-Dee", "SP123456789")
    d = w.az["shipped"][0][1]["packageDetail"]
    assert d["carrierCode"] == "Other" and d["carrierName"] == "Spee-Dee"


def test_a_refused_ebay_listing_works_on_the_second_try(w):
    w.eb["refuse"][f"rs-{LAMP}"] = "You need approval to list this brand."
    list_all(w)
    assert f"rs-{LAMP}" not in w.eb["live"]
    r = next(x for x in approvals.view(w.db)["items"] if x["store"] == "ebay")
    w.eb["refuse"].clear()
    approvals.decide(w.db, r["id"], "approved")
    restock.cross_list(w.db)
    assert f"rs-{LAMP}" in w.eb["live"] and len([o for o in w.eb["offers"].values() if o["sku"] == f"rs-{LAMP}"]) == 1


def test_a_store_that_refuses_a_quantity_is_noticed(w):
    list_all(w)
    w.eb["refuse"][f"rs-{LAMP}"] = "Listing is locked"
    with pytest.raises(Exception, match="locked"):
        connectors.get("ebay").set_quantities([{"sku": f"rs-{LAMP}", "offer_id": "OF1", "quantity": 0}, {"sku": f"rs-{FAN}", "quantity": 3}])
    assert w.eb["items"][f"rs-{FAN}"]["availability"]["shipToLocationAvailability"]["quantity"] == 3       # the good ones still went through
    w.az["refuse_patch"].add(f"rs-{LAMP}")
    with pytest.raises(Exception, match="quantity refused"):
        connectors.get("amazon_sp").set_quantity(f"rs-{LAMP}", 0)


def test_stock_running_out_takes_every_store_to_zero(w):
    list_all(w)
    w.items[LAMP]["stock"] = 0
    stock.refresh(w.db)
    stock.push(w.db)
    s = f"rs-{LAMP}"
    assert (w.wm["inv"][s], w.eb["items"][s]["availability"]["shipToLocationAvailability"]["quantity"], w.az["listings"][s]["qty"]) == (0, 0, 0)


def test_sales_are_booked_at_the_item_price_once_even_if_paid_later(w):
    list_all(w)
    s = f"rs-{LAMP}"
    w.sell_walmart("WPO1", s); w.sell_amazon("AZ1", s, 2, status="PENDING"); w.sell_ebay("EB1", s, paid="PENDING", when=time.time() - 3 * 3600)
    sales_sync.sync(w.db)
    amt = lambda: {r["c"]: round(r["s"], 2) for r in w.db.q("SELECT substr(note, 1, instr(note, ' ')-1) c, SUM(amount) s FROM ledger WHERE kind='revenue' AND simulated=0 GROUP BY c")}  # noqa: E731
    assert set(amt()) == {"walmart"}, amt()
    later = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    w.az["orders"][0]["fulfillment"]["fulfillmentStatus"] = "UNSHIPPED"; w.az["orders"][0]["lastUpdatedTime"] = later
    w.eb["orders"][0].update(orderPaymentStatus="PAID", lastModifiedDate=later.replace("Z", ".000Z"))
    connectors.get("amazon_sp").__dict__.clear()                                 # half an hour later
    sales_sync.sync(w.db); sales_sync.sync(w.db)
    got = amt()
    assert got["amazon"] == round(w.az["listings"][s]["price"] * 2, 2) and got["ebay"] == round(float(next(o for o in w.eb["offers"].values() if o["sku"] == s)["pricingSummary"]["price"]["value"]), 2), got


def test_amazon_calls_stay_inside_its_hourly_limit(w):
    list_all(w)
    w.az["searches"] = 0
    for _ in range(12):                                                           # one hour: orders every 5 min, sales every 10
        connectors.get("amazon_sp").open_orders("2026-12-01T00:00:00Z")
    for _ in range(6):
        connectors.get("amazon_sp").sales_since("2026-12-01T00:00:00Z")
    assert w.az["searches"] <= 15


def test_amazon_cancelled_lines_and_buyer_requests_are_seen(w):
    list_all(w)
    for o in ("A1", "A2", "A3"):
        w.sell_amazon(o, f"rs-{LAMP}")
    w.az["orders"][0]["fulfillment"]["fulfillmentStatus"] = "CANCELLED"
    w.az["orders"][1]["orderItems"][0]["cancellation"] = {"cancellationRequest": {"requester": "BUYER", "cancelReason": "changed mind"}}
    out = {o["order_id"]: o for o in connectors.get("amazon_sp").open_orders("2026-12-01T00:00:00Z")}
    assert out["A1"]["cancelled"] and out["A2"]["cancel_requested"] and not out["A3"]["cancelled"] and not out["A3"]["cancel_requested"]


def test_a_listing_the_store_accepted_but_doesnt_show_is_reported(w):
    list_all(w)
    w.wm["unpublished"][f"rs-{LAMP}"] = "Category requires approval documentation"
    w.az["listings"][f"rs-{FAN}"]["issue"] = "The image is missing"
    restock.confirm_live(w.db, force=True)
    t = targets(w)
    assert t[LAMP]["live"]["walmart"] != "ok" and t[FAN]["live"]["walmart"] == "ok" and "image" in t[FAN]["live"]["amazon"]
    assert any(r["store"] == "walmart" for r in approvals.view(w.db)["items"])
    assert any("image" in x["title"] for x in w.db.get_setting("_human_tasks"))
    n = len(w.db.get_setting("_human_tasks"))
    restock.confirm_live(w.db, force=True)
    assert len(w.db.get_setting("_human_tasks")) == n                             # told once


def test_a_timed_out_order_email_is_never_sent_to_a_second_distributor(w):
    """The email may have gone out before the connection dropped: checking is the owner's, re-sending could ship twice."""
    w.db.set_setting("suppliers", [SUP, dict(SUP, name="B", order_email="po@b.example")])
    list_all(w)
    w.sell_walmart("WPO1", f"rs-{LAMP}")
    tried = []
    fulfill.tick(w.db, mail=lambda to, s, b: (tried.append(to) or False, "Composio Gmail error: The read operation timed out"), search=lambda *a, **k: (False, None))
    fulfill.tick(w.db, mail=lambda to, s, b: (tried.append(to) or False, "Composio Gmail error: The read operation timed out"), search=lambda *a, **k: (False, None))
    r = w.db.one("SELECT status, note FROM orders")
    assert len(tried) == 1 and r["status"] == "ordered" and "not confirmed" in r["note"]


# ------------------------------------------------------------------ the right item, a live source, and learning from sales
def test_a_wrong_upc_never_lists_the_wrong_product(w):
    look = restock.same_item
    assert look("Stainless Steel Water Bottle 32oz Blue", "Acme Stainless Steel Water Bottle, 32 oz, Blue") is None
    assert look("LAMP-DESK BLK MTL", "Mainstays 18 inch Black Metal Desk Lamp") is None                       # short feed names are fine
    assert "different" in look("Cordless Power Drill Driver Kit", "Fresh Lavender Scented Shower Gel")
    assert "pack" in look("Paper Towels Rolls 6 pack", "Bounty Paper Towels, 12 Count Rolls")
    w.items[LAMP]["title"] = "Black Metal Desk Lamp"
    real = w.walmart_io
    w.walmart_io = lambda *a: (lambda c, o: (c, {**o, "items": [dict(o["items"][0], name="Fresh Lavender Scented Shower Gel")]} if c == 200 else o))(*real(*a))
    list_all(w)
    assert not w.wm["feeds"]


def test_amazon_uses_the_page_that_matches_not_just_the_first(w, monkeypatch):
    am = connectors.get("amazon_sp")
    monkeypatch.setattr(connectors, "_req", lambda *a, **k: {"items": [
        {"asin": "B2PACK", "summaries": [{"itemName": "Black Metal Desk Lamp, 2 Pack"}]}, {"asin": "BONE", "summaries": [{"itemName": "Black Metal Desk Lamp"}]}]})
    assert am.asin_for_upc(LAMP, "Black Metal Desk Lamp") == "BONE"
    monkeypatch.setattr(connectors, "_req", lambda *a, **k: {"items": [{"asin": "BX", "summaries": [{"itemName": "Fresh Lavender Shower Gel Bottle"}]}]})
    assert am.asin_for_upc(LAMP, "Black Metal Desk Lamp") is None


def test_stock_never_goes_up_while_new_costs_havent_been_checked(w):
    list_all(w)
    s = f"rs-{LAMP}"
    before = w.wm["inv"][s]
    w.items[LAMP].update(stock=300, cost=30.0)
    import threading
    held, done = threading.Event(), threading.Event()

    def job():
        with restock._LOCK:
            held.set(); done.wait(20)
    threading.Thread(target=job, daemon=True).start(); held.wait(5)
    stock_wait, stock.LOCK_WAIT = stock.LOCK_WAIT, 0.05
    try:
        w.db.x("UPDATE supplier_stock SET ts=ts-7200")
        stock.tick(w.db)
        assert w.wm["inv"][s] <= before
    finally:
        done.set(); stock.LOCK_WAIT = stock_wait


def test_a_price_that_waited_days_is_worked_out_again_before_listing(w):
    stock.refresh(w.db)
    restock.scan(w.db)
    ts = w.db.get_setting("restock_targets")
    for t in ts:
        t.update(ts=time.time() - 3 * 86400, price=5.0)
    w.db.set_setting("restock_targets", ts)
    restock.tick(w.db)
    assert w.wm["price"][f"rs-{LAMP}"] > 30


def test_what_sells_is_looked_for_first(w):
    list_all(w)
    w.sell_ebay("EB1", f"rs-{LAMP}")
    orders(w)
    assert restock.sales_fit(w.db, {"title": "White Metal Desk Lamp", "brand": "Other"}) > restock.sales_fit(w.db, {"title": "Garden Hose 50 ft", "brand": "Z"}) == 0
    restock.autotune(w.db, connectors.get("walmart"))
    assert targets(w)[LAMP]["week_sales"] == 1                                    # an eBay sale counts for the shared price too


def test_a_gap_item_only_lists_with_a_distributor_feed_behind_it(w):
    from midas import agent, walmart_gaps
    gap = {"id": "g1", "title": "Mystery Gadget", "gtin": "999999999993", "price": 30, "brand": "", "status": "needs_yes", "units": 0, "brand_check": False,
           "best_source": {"source": "CJ", "cost": 5, "ship": 6, "mode": "seller", "url": "cj:1"}}
    w.db.set_setting("walmart_gaps", [gap])
    walmart_gaps.decide(w.db, "g1", True)
    assert not w.wm["feeds"] and any("Mystery" in t["title"] for t in w.db.get_setting("_human_tasks"))
