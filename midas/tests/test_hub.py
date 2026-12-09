"""Owner dashboard data: real and practice money never mix, every store shows, traffic in/out is counted honestly,
Buy links only go where the owner saved them."""
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest
from PIL import Image, ImageDraw

from midas import hub, sales_sync, server, traffic
from midas.db import DB


def _book(db, tmp_path, n, title):
    d = tmp_path / f"book{n}"
    d.mkdir()
    Image.new("RGB", (1275, 1650), (230, 200, 100)).save(d / "cover_front.png")
    for i in range(1, 4):
        pg = Image.new("L", (1275, 1650), 255)
        ImageDraw.Draw(pg).rectangle((200, 300, 1000, 1300), outline=0, width=12)
        pg.save(d / f"page_{i:02d}.png")
    pid = db.insert("products", name=title, avenue="kdp_books", price=7.99, status="testing", channel="manual")
    db.insert("builds", build_id=f"b{n}", token=f"t{n}", kind="story_coloring", title=title, pages=60, dir=str(d),
              status="ready", product_id=pid, videos="[]", listing=json.dumps({"amazon_kdp": {"list_price_usd": 7.99}}))
    return pid


@pytest.fixture()
def db(tmp_path):
    db = DB(str(tmp_path / "h.db"), quiet=True)
    _book(db, tmp_path, 0, "Farm Friends Coloring Book")
    _book(db, tmp_path, 1, "Winter Fun Activity Book")
    server.save_store_links(db, "b0", shop_url="https://northvale.gumroad.com/l/farm")
    sales_sync.record_sale(db, "Farm Friends Coloring Book", 15.98, 2, "gumroad", sale_id="g1")
    db.book(0, "revenue", 999.0, simulated=True, note="practice")
    return db


def test_traffic_counts_people_not_bots_and_names_sources(db):
    page = "/books/farm-friends-coloring-book"
    assert traffic.record_view(db, page, "https://www.pinterest.com/pin/1", "Mozilla/5.0 (iPhone)") == "Pinterest"
    assert traffic.record_view(db, page, "", "Mozilla/5.0") == "Direct / bookmarks"
    assert traffic.record_view(db, page, "https://x.example/", "Mozilla/5.0", utm_source="tiktok") == "TikTok"
    assert traffic.record_view(db, page, "https://mintmogul.fly.dev/books/", "Mozilla/5.0", own_host="mintmogul.fly.dev") == "Your site"
    assert traffic.record_view(db, page, "https://www.google.com/", "Googlebot/2.1") is None
    traffic.record_out(db, page, "Gumroad", "Mozilla/5.0")
    s = traffic.summary(db, 7)
    assert s["visits"] == 3 and s["clicks"] == 1 and s["page_out"][page] == {"Gumroad": 1}
    assert traffic.store_of("https://www.amazon.com/dp/B0CXYZ1234") == "Amazon"


def test_overview_keeps_real_and_practice_apart_and_lists_every_store(db):
    real = hub.overview(db, 7, real=True)
    assert real["totals"]["revenue"] == 15.98 and real["totals"]["orders"] == 2
    names = [s["store"] for s in real["stores"]]
    for must in ("Gumroad", "Amazon KDP", "Northvale store", "Amazon Associates", "eBay", "Etsy", "Walmart"):
        assert must in names                                     # every store shows, set up or not
    g = next(s for s in real["stores"] if s["store"] == "Gumroad")
    assert g["status"] == "On hold" and g["listings"] == 1 and g["orders"] == 2 and g["revenue"] == 15.98  # owner's focus: 4 sites
    assert real["sales"][0]["store"] == "Gumroad"
    assert any("finished book" in n["title"] for n in real["needs"])  # Winter Fun is finished but not listed
    practice = hub.overview(db, 7, real=False)
    assert practice["totals"]["revenue"] == 999.0                # practice money only in practice view


def test_products_show_where_each_is_listed(db):
    p = hub.products(db, 7, real=True)
    farm = next(i for i in p["items"] if i["name"].startswith("Farm"))
    winter = next(i for i in p["items"] if i["name"].startswith("Winter"))
    assert {li["store"] for li in farm["listed"]} == {"Gumroad", "Northvale store"} and farm["orders"] == 2
    assert winter["status"] == "Not listed yet" and p["counts"]["unlisted"] >= 1
    assert hub.product(db, farm["key"], 7)["name"].startswith("Farm")
    assert hub.product(db, "b:nope")["error"]


@pytest.fixture()
def srv(db, monkeypatch):
    monkeypatch.setattr(server, "get_db", lambda: db)
    monkeypatch.setattr(server, "_dashboard_password", lambda: "correct-horse-battery-staple")
    h = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=h.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{h.server_address[1]}"
    h.shutdown()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _get(url, ua="Mozilla/5.0", ref=""):
    req = urllib.request.Request(url, headers={"User-Agent": ua, **({"Referer": ref} if ref else {})})
    try:
        r = urllib.request.build_opener(_NoRedirect).open(req, timeout=10)
        return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def test_store_page_and_buy_button_are_counted_and_safe(srv, db):
    code, _, html = _get(srv + "/books/farm-friends-coloring-book", ref="https://www.pinterest.com/pin/2")
    assert code == 200 and b'href="/out/t0/shop"' in html and b"Get the printable PDF" in html
    code, hd, _ = _get(srv + "/out/t0/shop")
    assert code == 302 and hd["Location"] == "https://northvale.gumroad.com/l/farm"
    assert _get(srv + "/out/t0/somewhere")[0] == 404 and _get(srv + "/out/t1/shop")[0] == 404   # no saved link -> nothing
    s = traffic.summary(db, 7)
    assert s["visits"] == 1 and s["clicks"] == 1
    assert _get(srv + "/classic.html")[0] == 303                                             # advanced page needs sign-in
    assert _get(srv + "/api/hub/overview")[0] == 401


def test_assistant_lists_plugins_and_connectors_without_values(monkeypatch):
    from midas import hub
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-secret-value")
    a = hub.assistant()
    names = {t["name"] for t in a["tools"]}
    assert {"store_stats", "store_research", "next_winners", "distributor_fit", "restock"} <= names
    c = {x["name"]: x for x in a["connectors"]["items"]}
    assert c["OpenRouter"]["connected"] and "sk-secret-value" not in str(a)
