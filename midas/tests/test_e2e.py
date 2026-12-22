"""The whole selling cycle end to end (fake Walmart, eBay, Amazon, distributor, Gmail): every rule holds."""
import e2e_cycle
from midas import restock, sellsites


def test_the_whole_cycle_has_no_flaws(monkeypatch):
    monkeypatch.setattr(sellsites, "on", lambda *a, **k: True)
    monkeypatch.setattr(restock, "_hot_set", lambda wm: set())
    e2e_cycle.PROBLEMS.clear()
    e2e_cycle.mails.clear()
    e2e_cycle.replies.clear()
    assert e2e_cycle.run() == []


def test_one_gmail_search_covers_every_recent_order(tmp_path):
    import time
    from midas import db as dbm, fulfill
    db = dbm.DB(str(tmp_path / "b.db"))
    db.set_setting("suppliers", [{"name": "K", "order_email": "po@k.com"}])
    fulfill.ensure(db)
    for i in range(1, 6):
        db.x("INSERT INTO orders(channel, order_id, line_id, upc, title, qty, price, status, supplier, supplier_order, "
             "ship_to, placed_ts, created, updated) VALUES ('walmart', ?, '1', '012345678905', 'x', 1, 20, 'ordered', 'K', ?, "
             "'{}', ?, ?, ?)", (f"P{i}", f"NV-{i}", time.time(), time.time(), time.time()))
    calls = []

    def search(tool, args):
        calls.append(args["query"])
        return True, {"messages": [{"subject": "Re: Purchase order NV-3", "messageText": "UPS 1Z999AA10123456784"},
                                   {"subject": "Re: Purchase order NV-12", "messageText": "nothing yet"}]}
    r = fulfill.track(db, search=search)
    assert len(calls) == 1 and r["tracking"] == 1
    assert db.one("SELECT tracking FROM orders WHERE id=3")["tracking"] == "1Z999AA10123456784"
