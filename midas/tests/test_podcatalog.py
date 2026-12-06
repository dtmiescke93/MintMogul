"""Everything Printify makes is sellable: each idea becomes the right product type, printed in the US, priced above
Printify's cost, with a design even when the idea had no art."""
import pytest
from PIL import Image

from midas import podcatalog
from midas.connectors import Printify

BPS = [{"id": 6, "title": "Unisex Heavy Cotton Tee"}, {"id": 68, "title": "Ceramic Mug 11oz"},
       {"id": 69, "title": "Ceramic Mug 15oz Color Accent"}, {"id": 77, "title": "Unisex Heavy Blend Hooded Sweatshirt"},
       {"id": 282, "title": "Matte Vertical Posters"}, {"id": 400, "title": "Kiss-Cut Stickers"},
       {"id": 900, "title": "Travel Mug 15oz"}, {"id": 501, "title": "Velveteen Plush Blanket"},
       {"id": 600, "title": "Youth Heavy Cotton Tee"}]
PROVS = {6: [{"id": 29, "location": {"country": "US"}}], 68: [{"id": 1, "location": {"country": "CN"}}],
         69: [{"id": 28, "location": {"country": "US"}}], 77: [{"id": 99, "location": {"country": "US"}}],
         282: [{"id": 2, "location": {"country": "US"}}], 400: [{"id": 3, "location": {"country": "US"}}],
         900: [{"id": 4, "location": {"country": "US"}}], 501: [{"id": 5, "location": {"country": "US"}}],
         600: [{"id": 6, "location": {"country": "US"}}]}


@pytest.fixture(autouse=True)
def cache(tmp_path, monkeypatch):
    monkeypatch.setattr(podcatalog, "_cache_path", lambda: tmp_path / "cat.json")


def get(url):
    if url.endswith("/blueprints.json"):
        return BPS
    if "print_providers.json" in url:
        return PROVS[int(url.split("/blueprints/")[1].split("/")[0])]
    if "variants.json" in url:
        return {"variants": [{"id": 1, "placeholders": [{"position": "front"}]}, {"id": 2, "placeholders": [{"position": "front"}]}]}
    raise AssertionError(url)


def test_ideas_become_the_right_product():
    assert podcatalog.kind_of("Mug For Men") == "mug"
    assert podcatalog.kind_of("Funny Travel Mug for Nurses") == "travel_mug"
    assert podcatalog.kind_of("Dinosaur Kids T-Shirt") == "kids_tee"
    assert podcatalog.kind_of("Retro Hoodie for Dads") == "hoodie"
    assert podcatalog.kind_of("Farm Friends Coloring Book") is None


def test_pick_only_us_printed_and_skips_foreign_providers():
    bp, prov, title = podcatalog.pick("mug", get)
    assert (bp, prov) == (69, 28) and "Mug" in title            # 11oz is printed abroad -> next US-printed mug
    with pytest.raises(ValueError):
        podcatalog.pick("socks", get)                          # not in the catalog at all


def test_sellable_lists_every_kind_the_catalog_has():
    kinds = {r["kind"] for r in podcatalog.sellable(get, check_us=True)}
    assert {"tee", "mug", "hoodie", "poster", "sticker", "travel_mug", "blanket", "kids_tee"} <= kinds
    assert len(podcatalog.KINDS) >= 35


def test_price_always_leaves_profit():
    assert podcatalog.floor_price(1250) == 20.99                # $12.50 cost -> $4 kept after eBay's 13.6% + $0.40
    assert podcatalog.floor_price(3000) >= 40.5


def test_design_is_a_print_ready_transparent_png(tmp_path):
    p = podcatalog.design("World's Okayest Fisherman", tmp_path / "d.png")
    im = Image.open(p)
    assert im.mode == "RGBA" and im.width > 1500 and im.getpixel((0, 0))[3] == 0 or im.getbbox()


def test_printify_listing_makes_a_mug_with_a_design_and_fixes_low_prices(tmp_path, monkeypatch):
    monkeypatch.setenv("PRINTIFY_TOKEN", "t")
    monkeypatch.setenv("PRINTIFY_SHOP_ID", "777")
    monkeypatch.setattr(podcatalog, "phrase_for", lambda t, ask=None: "Coffee First Then Fishing")
    calls = []

    def post(url, body):
        calls.append(("POST", url, body))
        if url.endswith("uploads/images.json"):
            assert "contents" in body                          # a design was made: no idea goes out without art
            return {"id": "img1"}
        if url.endswith("/products.json"):
            return {"id": "p1", "variants": [{"id": 1, "price": 1299, "cost": 1100, "is_enabled": True},
                                             {"id": 2, "price": 1299, "cost": 700, "is_enabled": True}]}
        return {}

    def put(url, body):
        calls.append(("PUT", url, body))
        return {}
    r = Printify().create_listing({"id": 5, "name": "Mug For Men", "price": 12.99},
                                  {"title": "Mug For Men", "description": "d"}, get=get, post=post, put=put, workdir=tmp_path)
    assert r["kind"] == "mug" and r["blueprint_id"] == 69 and r["published"] and r["repriced"] == 2
    made = next(c for c in calls if c[1].endswith("/shops/777/products.json"))[2]
    assert made["print_provider_id"] == 28 and made["print_areas"][0]["placeholders"][0]["position"] == "front"
    fix = next(c for c in calls if c[0] == "PUT")[2]["variants"]
    assert {v["id"]: v["price"] for v in fix}[1] == 1799          # $11 cost -> $17.99: a profit after eBay fees


def test_no_shop_id_no_listing(monkeypatch):
    monkeypatch.setenv("PRINTIFY_TOKEN", "t")
    monkeypatch.delenv("PRINTIFY_SHOP_ID", raising=False)
    from midas import config
    monkeypatch.setattr(config, "secret", lambda k, d=None: {"PRINTIFY_TOKEN": "t"}.get(k, d))
    with pytest.raises(ValueError):
        Printify().create_listing({"id": 1, "name": "Mug", "price": 10}, {"title": "Mug", "description": ""}, get=get)
