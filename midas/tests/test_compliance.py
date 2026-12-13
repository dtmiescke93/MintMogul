"""Store, distributor and program rules: each one checked the way MIDAS applies it."""
import time

from midas import affiliate, connectors, db as dbm, doctor, fulfill, restock, stock

UPC = "012345678905"


def test_purchase_orders_go_out_word_for_word_and_name_only_us_as_seller(tmp_path, monkeypatch):
    from midas import gmail_composio, voice
    monkeypatch.setattr(gmail_composio, "ready", lambda: True)
    monkeypatch.setattr(voice, "public", lambda body, *a, **k: "REWRITTEN")
    seen = {}
    monkeypatch.setattr(gmail_composio, "_send_connect", lambda key, to, subj, body, op: (seen.update(body=body) or (True, "ok")))
    monkeypatch.setenv("COMPOSIO_CONNECT_KEY", "x")
    gmail_composio.send("po@a.com", "PO", "Ship to 1 Main St, qty 2", verbatim=True)
    assert seen["body"] == "Ship to 1 Main St, qty 2"                          # never rewritten
    o = {"title": "Mug", "upc": UPC, "qty": 2, "method": "Standard", "ship_by": time.time()}
    txt = fulfill._po_text(o, {"sku": "K1"}, "NV-1", {"name": "Ann", "address1": "1 Main St", "city": "X", "state": "WI", "zip": "53050"})
    assert "Northvale Supply Co as the seller" in txt and "No invoices, prices, your company name" in txt
    assert "once the carrier has the package" in txt


def test_map_is_never_undercut(tmp_path):
    item = {"upc": UPC, "title": "Mug", "brand": "", "cost": 6, "ship": 2, "stock": 80, "msrp": 0, "map": 29.99}
    wal = {"item_id": "1", "price": 25.0, "stock": "Out of stock", "reviews": 900, "rating": 4.6}
    db = dbm.DB(str(tmp_path / "m.db"))
    ok, why, plan = restock.evaluate(item, wal, db, {"name": "K", "returns": True, "handling_days": 1}, set())
    assert plan["price"] >= 29.99 and plan["floor"] >= 29.99
    assert restock.floor_for(6, 2, 5, 29.99) == 29.99 and restock.floor_for(6, 2, 5, 0) == 15.30


def test_items_need_handling_days_within_walmarts_lag_time(tmp_path):
    item = {"upc": UPC, "title": "Mug", "brand": "", "cost": 6, "ship": 2, "stock": 80, "msrp": 0, "map": 0}
    wal = {"item_id": "1", "price": 25.0, "stock": "Out of stock", "reviews": 900, "rating": 4.6}
    db = dbm.DB(str(tmp_path / "h.db"))
    _, why, _ = restock.evaluate(item, wal, db, {"name": "K", "returns": True}, set())
    assert any("handling days not set" in w for w in why)
    _, why, _ = restock.evaluate(item, wal, db, {"name": "K", "returns": True, "handling_days": 3}, set())
    assert any("lag-time exemption" in w for w in why)


def test_ebay_listings_use_the_warehouse_location_its_handling_time_and_only_the_distributors_photo(tmp_path, monkeypatch):
    from midas import sellsites
    monkeypatch.setattr(sellsites, "on", lambda *a, **k: True)
    db = dbm.DB(str(tmp_path / "e.db"))
    sup = {"name": "K", "marketplaces": ["walmart", "ebay", "amazon"], "handling_days": 2}
    db.set_setting("suppliers", [sup])
    stock.refresh(db, {"K": [{"upc": UPC, "stock": 60, "cost": 5, "ship": 3}]})
    db.set_setting("restock_targets", [{"upc": UPC, "sku": f"rs-{UPC}", "status": "listed", "feed_ok": True, "qty": 5,
                                        "price": 20, "title": "Mug", "supplier": "K", "image": "https://i5.walmartimages.com/x.jpg",
                                        "supplier_image": ""}])
    calls = {}

    class EB:
        def configured(self): return True
        def ensure_location(self, s): return None if not s.get("ship_from_zip") else "nv-k-91761"
        def policy_for_handling(self, d): calls["handling"] = d; return f"P{d}"
        def list_by_upc(self, sku, upc, title, price, qty, image=None, description="", **kw):
            calls.update(image=image, **kw); return {"offer_id": "O", "listing_id": "L"}

    class AM:
        def configured(self): return True
        def asin_for_upc(self, upc): return "B0X"
        def create_offer(self, sku, asin, price, qty, **kw): calls["lead"] = kw.get("lead_days"); return {}
    restock.cross_list(db, eb=EB(), am=AM())
    t = db.get_setting("restock_targets")[0]
    assert not t.get("ebay_offer") and "item location" in t["ebay_error"] and calls["lead"] == 2
    db.set_setting("suppliers", [dict(sup, ship_from_city="Ontario", ship_from_state="CA", ship_from_zip="91761")])
    t["ebay_err_ts"] = 0
    db.set_setting("restock_targets", [t])
    restock.cross_list(db, eb=EB(), am=AM())
    assert calls["location_key"] == "nv-k-91761" and calls["fulfillment_policy"] == "P2" and calls["image"] is None


def test_etsy_gets_the_ai_note_and_no_ai_guides(monkeypatch):
    sent = {}
    monkeypatch.setattr(connectors, "_form", lambda m, u, h, d: (sent.update(d) or {"listing_id": 1}))
    monkeypatch.setattr(connectors, "_multipart", lambda *a, **k: {})
    e = connectors.Etsy()
    assert "skipped" in e.create_listing({"avenue": "digital_products", "name": "Sourdough Recipe Guide"},
                                         {"title": "Sourdough recipe guide", "description": "x", "files": {"pdf": __file__}})
    e.create_listing({"avenue": "digital_products", "name": "JSON Diff Tool", "price": 9},
                     {"title": "JSON diff tool", "description": "Compares files.", "files": {"pdf": __file__}})
    assert sent["description"].endswith("created with the help of AI tools.")


def test_amazon_affiliate_links_never_go_in_email():
    t = "See https://www.amazon.com/dp/B0X?tag=nv-20 \n\nAs an Amazon Associate I earn from qualifying purchases."
    assert affiliate.untag_amazon(t).strip() == "See https://www.amazon.com/dp/B0X"


def test_near_a_stores_limit_new_listings_pause_until_healthy(tmp_path):
    db = dbm.DB(str(tmp_path / "s.db"))
    fulfill.ensure(db)
    now = time.time()
    for i in range(40):
        st, note = ("cancelled", "no supplier stock before the ship-by time") if i < 1 else ("confirmed", "")
        db.x("INSERT INTO orders(channel, order_id, line_id, upc, title, qty, price, status, note, created, updated, "
             "ship_by, shipped_ts) VALUES ('walmart', ?, '1', ?, 'x', 1, 20, ?, ?, ?, ?, ?, ?)",
             (f"P{i}", UPC, st, note, now, now, now + 86400, now if st == "confirmed" else 0))
    doctor.tick(db, stores={})
    assert "walmart" in db.get_setting("_hold_new")                          # 2.5% cancels > 75% of 2%
    assert restock.tick(db, wm=type("W", (), {"configured": lambda s: True})(), feeds={})["held"]


def test_outreach_email_needs_a_postal_address(tmp_path, monkeypatch):
    from midas import re_desk
    db = dbm.DB(str(tmp_path / "r.db"))
    monkeypatch.delenv("BUSINESS_ADDRESS", raising=False)
    monkeypatch.setattr("midas.config.secret", lambda k, d=None: None)
    db.set_setting("re_outbox", [{"id": "a", "deal": 1, "to": "x@y.com", "channel": "email", "subject": "Hi", "body": "Offer",
                                  "files": [], "kind": "offer", "status": "ready", "ts": 0}])
    out = []
    re_desk.send(db, "a", smtp=out.append)
    assert out == [] and "BUSINESS_ADDRESS" in db.get_setting("re_outbox")[0]["error"]
