"""Every sale lands in the right store, on the right product, exactly once; refunds come back out; the storefront's own
checkout shows in the dashboard; real sales are read in every mode."""
import json
import sqlite3

import pytest

from midas import connectors, hub, sales_sync, server
from midas.db import DB


@pytest.fixture()
def db(tmp_path):
    db = DB(str(tmp_path / "s.db"), quiet=True)
    pid = db.insert("products", name="kids coloring farm animals v2", avenue="kdp_books", price=9.99, status="testing")
    db.insert("builds", build_id="b1", token="t1", kind="story_coloring", title="Farm Friends Coloring Book", pages=60,
              dir="", status="ready", product_id=pid, videos="[]",
              listing=json.dumps({"title": "Farm Friends: A Big Coloring Book for Kids 4-8"}))
    server.save_store_links(db, "b1", shop_url="https://northvale.gumroad.com/l/farmfun")
    db.pid = pid
    return db


def _real(db):
    return [dict(r) for r in db.q("SELECT amount, note, product_id FROM ledger WHERE simulated=0 ORDER BY id")]


def test_gumroad_pages_through_every_sale():
    pages = {None: {"sales": [{"id": f"a{i}"} for i in range(10)], "next_page_key": "k2"},
             "k2": {"sales": [{"id": "b1"}, {"id": "b2"}]}}
    seen = []

    def get(url):
        key = url.split("page_key=")[1] if "page_key=" in url else None
        seen.append(key)
        return pages[key]
    out = connectors.Gumroad().sales_since("2026-11-01", get=get)
    assert len(out) == 12 and seen == [None, "k2"]


def test_gumroad_sale_lands_on_the_book_by_listing_title_and_link(db):
    n = sales_sync.sync_gumroad(db, [
        {"id": "s1", "product_name": "Farm Friends: A Big Coloring Book for Kids 4-8", "price": 999, "quantity": 1},
        {"id": "s2", "product_name": "Totally renamed on Gumroad", "product_permalink": "farmfun", "price": 999},
    ])
    rows = _real(db)
    assert n == 2 and [r["product_id"] for r in rows] == [db.pid, db.pid]
    assert all(r["note"].startswith("gumroad sale") for r in rows)
    assert hub.overview(db, 7)["sources"][0]["store"] == "Gumroad"


def test_gumroad_never_double_books_and_skips_refunds_tests_disputes(db):
    sales = [{"id": "s1", "product_name": "Farm Friends Coloring Book", "price": 500},
             {"id": "r1", "product_name": "Farm Friends Coloring Book", "price": 500, "refunded": True},
             {"id": "c1", "product_name": "Farm Friends Coloring Book", "price": 500, "chargedback": True},
             {"id": "d1", "product_name": "Farm Friends Coloring Book", "price": 500, "disputed": True},
             {"id": "t1", "product_name": "Farm Friends Coloring Book", "price": 500, "test": True}]
    assert sales_sync.sync_gumroad(db, sales) == 1
    assert sales_sync.sync_gumroad(db, sales) == 0              # the next sync sees the same sales: nothing new
    assert sum(r["amount"] for r in _real(db)) == 5.0


def test_refund_after_booking_comes_back_out_once(db):
    sales_sync.sync_gumroad(db, [{"id": "s1", "product_name": "Farm Friends Coloring Book", "price": 999}])
    refunded = [{"id": "s1", "product_name": "Farm Friends Coloring Book", "price": 999, "refunded": True}]
    sales_sync.sync_gumroad(db, refunded)
    sales_sync.sync_gumroad(db, refunded)
    assert [r["amount"] for r in _real(db)] == [9.99, -9.99]
    o = hub.overview(db, 7)
    g = next(s for s in o["sources"] if s["store"] == "Gumroad")
    assert g["revenue"] == 0 and o["totals"]["orders"] == 1
    assert db.one("SELECT revenue FROM products WHERE id=?", (db.pid,))["revenue"] == 0


def test_kdp_report_goes_to_amazon_kdp_and_reexport_books_only_the_change(db):
    csv1 = b"Royalty Date,Title,ASIN,Marketplace,Net Units Sold,Royalty,Currency\n2026-11,Farm Friends Coloring Book,B0X,Amazon.com,2,5.50,USD\n" \
           b"2026-11,Farm Friends Coloring Book,B0X,Amazon.co.uk,1,2.00,GBP\n"
    r = sales_sync.import_report(db, csv1, "kdp.csv")
    assert r["store"] == "kdp" and r["booked"] == 1 and r["skipped_currency"] == 1
    csv2 = csv1.replace(b",2,5.50,", b",3,8.25,")
    sales_sync.import_report(db, csv2, "kdp-later.csv")
    sales_sync.import_report(db, csv2, "kdp-later.csv")
    assert sum(r["amount"] for r in _real(db)) == 8.25
    k = next(s for s in hub.overview(db, 7)["sources"] if s["store"] == "Amazon KDP")
    assert k["revenue"] == 8.25


def test_associates_report_and_hand_entries_go_to_the_right_place(db, tmp_path):
    from midas import commissions
    rep = b"Name,Earnings\nCrayola 64 Crayons,1.20\n"
    commissions.import_report(db, "amazon_associates", rep, "fee-earnings.csv")
    sales_sync.record_sale(db, "Farm Friends Coloring Book", 4.0, 1, "kdp")
    names = {s["store"]: s["revenue"] for s in hub.overview(db, 7)["sources"]}
    assert names["Amazon Associates"] == 1.2 and names["Amazon KDP"] == 4.0


def test_storefront_checkout_money_shows_as_its_own_store(db, tmp_path, monkeypatch):
    p = tmp_path / "mm"
    p.mkdir()
    con = sqlite3.connect(p / "mintmogul.db")
    con.executescript("""CREATE TABLE products (id INTEGER PRIMARY KEY, slug TEXT);
        CREATE TABLE ledger (id INTEGER PRIMARY KEY, ts TEXT, kind TEXT, amount REAL, order_id INTEGER, product_id INTEGER,
                             marketplace TEXT, simulated INTEGER NOT NULL, memo TEXT);
        INSERT INTO products VALUES (1, 'csv-cleaner-api');""")
    from datetime import UTC, datetime
    t = datetime.now(UTC).isoformat(timespec="seconds")
    con.executemany("INSERT INTO ledger (ts,kind,amount,product_id,simulated,memo) VALUES (?,?,?,?,?,?)",
                    [(t, "revenue", 3.0, 1, 0, "payment 0x1"), (t, "marketplace_fee", -0.1, 1, 0, "fee"),
                     (t, "revenue", 50.0, 1, 1, "paper")])
    con.commit()
    con.close()
    monkeypatch.setenv("MINTMOGUL_DATA", str(p))
    o = hub.overview(db, 7)
    sf = next(s for s in o["sources"] if s["store"] == "Northvale storefront (direct)")
    assert sf["revenue"] == 3.0 and o["totals"]["costs"] == 0.1              # paper money never shows as real
    assert any(s["store"] == "Northvale storefront (direct)" for s in o["sales"])


def test_sales_are_read_even_in_practice_mode(db, monkeypatch, tmp_path):
    from midas import engine as eng
    calls = []
    monkeypatch.setattr(sales_sync, "sync", lambda d: calls.append(1) or 0)
    e = eng.Engine.__new__(eng.Engine)
    e.db, e.lab = db, False
    src = open(eng.__file__).read()
    assert src.index('g("sales", sales_sync.sync, db)') < src.index('if not self.lab and s["mode"] == "live":')
