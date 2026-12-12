"""Owner dashboard data: real and practice money never mix, every store shows, traffic in/out is counted honestly,
Buy links only go where the owner saved them."""
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from midas import hub, sales_sync, server, traffic
from midas.db import DB


def _product(db, n, title, url=""):
    return db.insert("products", name=title, avenue="digital_products", price=7.99, status="testing", channel="manual",
                     listing_url=url)


@pytest.fixture()
def db(tmp_path):
    db = DB(str(tmp_path / "h.db"), quiet=True)
    pid = _product(db, 0, "Farm Budget Planner", "https://northvale.gumroad.com/l/farm")
    _product(db, 1, "Winter Meal Planner")
    sales_sync.record_sale(db, "Farm Budget Planner", 15.98, 2, "gumroad", product_id=pid, sale_id="g1")
    db.book(0, "revenue", 999.0, simulated=True, note="practice")
    return db


def test_traffic_counts_people_not_bots_and_names_sources(db):
    page = "/p/farm-budget-planner"
    assert traffic.record_view(db, page, "https://www.pinterest.com/pin/1", "Mozilla/5.0 (iPhone)") == "Pinterest"
    assert traffic.record_view(db, page, "", "Mozilla/5.0") == "Direct / bookmarks"
    assert traffic.record_view(db, page, "https://x.example/", "Mozilla/5.0", utm_source="tiktok") == "TikTok"
    assert traffic.record_view(db, page, "https://mintmogul.fly.dev/p/", "Mozilla/5.0", own_host="mintmogul.fly.dev") == "Your site"
    assert traffic.record_view(db, page, "https://www.google.com/", "Googlebot/2.1") is None
    traffic.record_out(db, page, "Gumroad", "Mozilla/5.0")
    s = traffic.summary(db, 7)
    assert s["visits"] == 3 and s["clicks"] == 1 and s["page_out"][page] == {"Gumroad": 1}
    assert traffic.store_of("https://www.amazon.com/dp/B0CXYZ1234") == "Amazon"


def test_overview_keeps_real_and_practice_apart_and_lists_every_store(db):
    real = hub.overview(db, 7, real=True)
    assert real["totals"]["revenue"] == 15.98 and real["totals"]["orders"] == 2
    names = [s["store"] for s in real["stores"]]
    assert sorted(names) == sorted(hub.FOCUS)                     # owner: the four marketplaces + Gumroad, Payhip
    assert names[0] == "Gumroad"                                   # money first (the $15.98 sale)
    assert real["totals"]["revenue"] == 15.98                    # money from on-hold sites still counts in totals
    assert real["sales"][0]["store"] == "Gumroad"
    assert all(l["store"] in hub.FOCUS for l in real["series"]["lines"])
    practice = hub.overview(db, 7, real=False)
    assert practice["totals"]["revenue"] == 999.0                # practice money only in practice view


def test_products_show_where_each_is_listed(db):
    p = hub.products(db, 7, real=True)
    farm = next(i for i in p["items"] if i["name"].startswith("Farm"))
    winter = next(i for i in p["items"] if i["name"].startswith("Winter"))
    assert {li["store"] for li in farm["listed"]} == {"Gumroad"} and farm["orders"] == 2
    assert winter["status"] == "Not listed yet" and p["counts"]["unlisted"] >= 1
    assert hub.product(db, farm["key"], 7)["name"].startswith("Farm")
    assert hub.product(db, "p:999999")["error"]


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


def test_old_book_pages_are_gone_and_the_dashboard_needs_sign_in(srv, db):
    assert _get(srv + "/books/farm-friends-coloring-book")[0] != 200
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
