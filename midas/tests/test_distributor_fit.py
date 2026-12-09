from midas import distributor_fit as fit
from midas import known_distributors as kd
from midas.db import DB

PAGE = ("Kole Imports dropship program: we ship single units directly to your customer. All orders ship blind with "
        "your packing slip. Sell on Amazon, eBay and Walmart. Download our inventory feed in CSV with UPC codes. "
        "Orders via API and tracking is returned automatically. A $2 dropship fee applies. To apply you need a "
        "resale certificate and your EIN. Kole Imports is located in Los Angeles, California with US warehouses.")


def _ask(prompt):
    q = lambda v, quote: {"value": v, "answer": quote, "quote": quote, "source": "https://koleimports.com/dropship"}
    return {"answers": {
        "us_based": q("yes", "located in Los Angeles, California with US warehouses"),
        "single_unit_dropship": q("yes", "we ship single units directly to your customer"),
        "blind_ship": q("yes", "All orders ship blind with your packing slip"),
        "marketplaces": q("yes", "Sell on Amazon, eBay and Walmart"),
        "feed": q("yes", "Download our inventory feed in CSV with UPC codes"),
        "orders_tracking": q("yes", "Orders via API and tracking is returned automatically"),
        "fees": q("yes", "A $2 dropship fee applies"),
        "brand_restrictions": q("unknown", ""),
        "apply_requirements": q("yes", "To apply you need a resale certificate and your EIN")},
        "apply_url": "https://koleimports.com/dropship"}


def test_fit_check_needs_real_quotes_and_flags_paperwork(tmp_path):
    db = DB(str(tmp_path / "m.db"))
    kd.seed(db)
    r = fit.check(db, "Kole Imports", "koleimports.com", search=lambda q: [{"url": "https://koleimports.com/dropship",
                                                                          "content": PAGE}],
                  read=lambda urls, q, d=None: {}, ask=_ask)
    assert r["verdict"] == "fits" and r["missing"] == [] and set(r["needs"]) == {"ein", "resale_cert"}
    b = fit.board(db)
    assert b["items"][0]["verdict"] == "fits" and not b["items"][0]["ready"]
    db.set_setting("owner_paperwork", {"ein": True, "resale_cert": True})
    assert fit.board(db)["items"][0]["ready"]


def test_made_up_answers_are_unknown_and_no_means_no(tmp_path):
    db = DB(str(tmp_path / "m.db"))

    def liar(prompt):
        a = _ask(prompt)
        a["answers"]["blind_ship"]["quote"] = "we always blind ship everything forever"   # not in the page
        a["answers"]["marketplaces"] = {"value": "no", "answer": "x", "quote": "Sell on Amazon, eBay and Walmart"}
        return a
    r = fit.check(db, "Kole Imports", "koleimports.com", search=lambda q: [{"url": "https://koleimports.com/x",
                                                                          "content": PAGE}],
                  read=lambda urls, q, d=None: {}, ask=liar)
    assert r["answers"]["blind_ship"]["value"] == "unknown" and r["verdict"] == "no"


def test_queue_puts_owner_top10_first(tmp_path):
    db = DB(str(tmp_path / "m.db"))
    kd.seed(db)
    assert {r["domain"] for r in fit._queue(db, 10)} == set(kd.TOP10)
