from midas.db import DB
from midas import programs


def test_program_tracker_exposes_supported_non_auction_programs():
    db = DB(":memory:", quiet=True)
    rows = programs.status(db)
    assert rows
    assert any(row["site"] == "Amazon" and row["program"] == "Amazon Associates + Influencer storefront" for row in rows)
    assert any(row["site"] == "Walmart" and row["program"] == "New-Seller Savings" for row in rows)
    assert any(row["site"] == "eBay" and row["program"] == "eBay Partner Network" for row in rows)
    assert any(row["program"] == "Product Opportunity Explorer" for row in rows)
    assert any(row["program"] == "Walmart Open Call" for row in rows)
    assert any(row["program"] == "Walmart 1P Supplier APIs" for row in rows)
    assert any(row["site"] == "Impact.com affiliate network" for row in rows)
    assert any(row["site"] == "PartnerStack" for row in rows)
    assert all({"site", "program", "what", "cost", "how", "used_by", "qualifies", "asked"} <= set(row) for row in rows)
    db.close()


def test_program_tracker_does_not_include_auction_programs():
    db = DB(":memory:", quiet=True)
    rows = programs.status(db)
    searchable = " ".join(
        f"{row['site']} {row['program']} {row['what']}".lower()
        for row in rows
    )
    assert "whatnot" not in searchable
    assert "auction" not in searchable
    db.close()
