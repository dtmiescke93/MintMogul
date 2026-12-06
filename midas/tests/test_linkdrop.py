"""Add a product by link: each link lands in the right store or program, nothing is fetched from Amazon, and
someone else's product must pass the quality bar."""
import json

import pytest

from midas import hub, linkdrop, sales_sync
from midas.db import DB


@pytest.fixture()
def db(tmp_path, monkeypatch):
    from midas import config
    monkeypatch.setattr(config, "SECRETS_PATH", tmp_path / "secrets.json")
    for k in ("GUMROAD_TOKEN", "PRINTIFY_TOKEN", "PRINTIFY_SHOP_ID", "AMAZON_ASSOC_TAG", "EBAY_CAMPAIGN_ID"):
        monkeypatch.delenv(k, raising=False)
    db = DB(str(tmp_path / "l.db"), quiet=True)
    pid = db.insert("products", name="farm coloring", avenue="kdp_books", price=7.99, status="testing")
    db.insert("builds", build_id="b1", token="t1", kind="story_coloring", title="Farm Friends Coloring Book", pages=60,
              dir="", status="ready", product_id=pid, videos="[]", listing=json.dumps({"title": "Farm Friends Coloring Book for Kids"}))
    db.pid = pid
    return db


def no_ai(prompt):
    raise AssertionError("AI should not be needed here")


def _links(db):
    return json.loads(db.one("SELECT listing FROM builds WHERE build_id='b1'")["listing"])["store_links"]


def test_classify_knows_stores_and_refuses_the_rest():
    c = linkdrop.classify("https://www.amazon.com/Farm-Friends-Coloring-Book/dp/B0ABCDEFGH?ref=x")
    assert c["store"] == "Amazon" and c["id"] == "B0ABCDEFGH" and c["title_hint"] == "Farm Friends Coloring Book"
    assert linkdrop.classify("https://northvale.gumroad.com/l/farm")["kind"] == "own"
    assert linkdrop.classify("https://www.walmart.com/ip/Crayons-24/123456")["network"] == "walmart_creator"
    assert "short Amazon link" in linkdrop.classify("https://amzn.to/3xyz")["error"]
    assert linkdrop.classify("http://gumroad.com/l/x")["error"]
    assert "isn't a store" in linkdrop.classify("https://evil.example/l/x")["error"]


def test_own_amazon_book_becomes_its_buy_link_without_touching_amazon(db):
    r = linkdrop.add(db, "https://www.amazon.com/Farm-Friends-Coloring-Book/dp/B0ABCDEFGH", ask=no_ai)
    assert r["ok"] and r["where"] == "book" and r["store"] == "Amazon KDP"
    assert _links(db)["amazon"].endswith("B0ABCDEFGH")


def test_gumroad_link_checked_against_owners_account_and_keeps_amazon_link(db, monkeypatch):
    monkeypatch.setenv("GUMROAD_TOKEN", "tok")
    linkdrop.add(db, "https://www.amazon.com/Farm-Friends-Coloring-Book/dp/B0ABCDEFGH", ask=no_ai)
    prods = {"products": [{"name": "Farm Friends Coloring Book for Kids", "short_url": "https://nv.gumroad.com/l/farmfun",
                           "price": 499, "published": True}]}
    r = linkdrop.add(db, "https://nv.gumroad.com/l/farmfun", get=lambda u: prods, ask=no_ai)
    assert r["ok"] and r["store"] == "Gumroad" and set(_links(db)) == {"shop", "amazon"}
    bad = linkdrop.add(db, "https://other.gumroad.com/l/notmine", get=lambda u: prods, ask=no_ai)
    assert not bad["ok"] and "isn't in your Gumroad account" in bad["error"]
    sales_sync.sync_gumroad(db, [{"id": "s1", "product_name": "Renamed", "product_permalink": "farmfun", "price": 499}])
    assert db.one("SELECT product_id FROM ledger WHERE simulated=0")["product_id"] == db.pid   # sale lands on the book


def test_someone_elses_product_goes_to_commission_lane_with_the_bar(db, monkeypatch):
    monkeypatch.setenv("AMAZON_ASSOC_TAG", "northvale-20")
    r = linkdrop.add(db, "https://www.amazon.com/Crayola-Crayons-64/dp/B000HAB4KS", ask=lambda p: {"index": None})
    assert r["ok"] and r["where"] == "commission lane" and r["program"] == "Amazon Associates"
    assert r["approved"] and r["tagged"] and "gift guide" in r["message"]      # the owner's own pick
    row = db.one("SELECT url, status FROM commission_products")
    assert "tag=northvale-20" in row["url"] and row["status"] == "approved"
    fake = linkdrop.add(db, "https://www.amazon.com/Replica-Designer-Bag/dp/B0FAKE0001", ask=lambda p: {"index": None})
    assert not fake["approved"]                                                # hard rules still apply to picks
    assert db.one("SELECT COUNT(*) c FROM products")["c"] == 1


def test_ai_matches_a_differently_named_listing(db):
    r = linkdrop.add(db, "https://www.etsy.com/listing/123456789/barnyard-pals-printable", ask=lambda p: {"index": 0})
    assert r["ok"] and r["where"] == "book" and _links(db)["shop"].startswith("https://www.etsy.com/listing/")


def test_own_listing_without_a_book_becomes_its_own_product(db):
    r = linkdrop.add(db, "https://www.etsy.com/listing/987654321/spooky-halloween-planner", ask=lambda p: {"index": None})
    assert r["ok"] and r["where"] == "product" and r["store"] == "Etsy"
    again = linkdrop.add(db, "https://www.etsy.com/listing/987654321/spooky-halloween-planner", ask=lambda p: {"index": None})
    assert again["product_id"] == r["product_id"]
    items = hub.products(db, 7)["items"]
    assert any(i["name"] == "Spooky Halloween Planner" and i["listed"][0]["store"] == "Etsy" for i in items)


def test_mine_vs_affiliate_override(db):
    assert not linkdrop.add(db, "https://nv.gumroad.com/l/x", kind="affiliate", ask=no_ai)["ok"]
    r = linkdrop.add(db, "https://www.amazon.com/Some-Planner/dp/B0ZZZZZZZZ", kind="mine", title="Some Planner",
                     ask=lambda p: {"index": None})
    assert r["where"] == "product" and r["store"] == "Amazon KDP"
    assert linkdrop.from_text("add this please: https://www.etsy.com/listing/1/x).") == "https://www.etsy.com/listing/1/x"


def test_a_competitors_similar_book_is_not_taken_for_yours(db):
    r = linkdrop.add(db, "https://www.amazon.com/Dinosaur-Coloring-Book-Kids/dp/B0DINO0001", ask=lambda p: {"index": None})
    assert r["where"] == "commission lane" and "amazon" not in _links_or_empty(db)


def _links_or_empty(db):
    return json.loads(db.one("SELECT listing FROM builds WHERE build_id='b1'")["listing"]).get("store_links") or {}


def test_gift_guide_page_links_only_to_tagged_amazon(db, monkeypatch):
    from midas import giftguide
    monkeypatch.setenv("AMAZON_ASSOC_TAG", "northvale-20")
    giftguide._ideas(db, ask=lambda p: {"kids": ["kids art easel", "washable markers", "magnetic tiles", "sticker book"]})
    linkdrop.add(db, "https://www.amazon.com/Crayola-Crayons-64/dp/B000HAB4KS", title="Crayola 64 Crayons",
                 ask=lambda p: {"index": None})
    code, page = giftguide.render(db)
    assert code == 200 and "As an Amazon Associate I earn from qualifying purchases." in page
    assert "Our picks" in page and 'rel="sponsored nofollow"' in page and "$" not in page.split("<h1")[1].split("Stocking")[0]
    url = giftguide.target(db, "kids-0")
    assert url.startswith("https://www.amazon.com/s?k=kids+art+easel") and "tag=northvale-20" in url
    pick = db.one("SELECT id FROM commission_products")["id"]
    assert "tag=northvale-20" in giftguide.target(db, f"p{pick}")
    assert giftguide.target(db, "kids-99") is None and giftguide.target(db, "../evil") is None
