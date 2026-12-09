"""Known US distributors that dropship (blind, one unit at a time) to customers of Walmart / Amazon / eBay / Etsy
sellers — the exact model we run (no inventory, no retail arbitrage, genuine goods, US suppliers only).
Owner request 2026-12-09. Sources: supplier directories and reviews found that day (TopDawg/Walmart ASP list,
SaleHoo, Doba, Inventory Source, Spark Shipping, Flxpoint, SureDone pages). Entries marked check="confirm" came
from memory/one source: the distributor scouts' triple check (registry + own site + price sanity) runs on every
entry before anything counts, like any lead. Nothing here is applied to or bought from without the owner.

Excluded on purpose: retailers (Home Depot, Costco, Walmart.com: arbitrage, banned), non-US companies (CJ,
Banggood, AliExpress, vidaXL) and case-pack-only wholesalers (we hold no stock).
"""
import json
import time

# kind: platform = many US suppliers behind one account; distributor = one company's own catalog;
#       software = connects any distributor's feed to Walmart/Amazon/eBay (not a supplier itself)
KNOWN = [
    # ---- platforms with a Walmart / Amazon integration (the fastest path)
    ("TopDawg", "topdawg.com", "platform", ["general"], ["Walmart", "Amazon", "eBay", "TikTok Shop"],
     "Walmart Marketplace Approved Solution Provider + Amazon SP-API; 500k products from 3,000+ US suppliers", "ok"),
    ("Doba", "doba.com", "platform", ["general"], ["Walmart", "Amazon", "eBay", "TikTok Shop"],
     "Walmart Marketplace partner integration; ~90% of products in US warehouses; retailer API", "ok"),
    ("Inventory Source (US Direct)", "inventorysource.com", "platform", ["general"], ["Walmart", "Amazon", "eBay"],
     "Feeds from integrated US dropshippers into Walmart/Amazon/eBay; free supplier directory", "ok"),
    ("Wholesale2B", "wholesale2b.com", "platform", ["general"], ["Amazon", "eBay"],
     "1.5M products from 100+ pre-integrated suppliers; API and CSV feeds", "ok"),
    ("GreenDropShip", "greendropship.com", "platform", ["health", "beauty", "grocery"], ["Amazon", "eBay"],
     "Natural/organic health, beauty and grocery; ships from PA, IL, CA", "ok"),
    ("Spocket (US suppliers only)", "spocket.co", "platform", ["general"], ["Amazon", "eBay"],
     "US/EU suppliers; filter to US ship-from only", "confirm"),
    # ---- general merchandise distributors with a dropship program
    ("Kole Imports", "koleimports.com", "distributor", ["general", "home", "toys", "seasonal", "tools"],
     ["Walmart", "Amazon", "eBay"], "Blind shipping, data feed and order API", "ok"),
    ("BryBelly", "brybelly.com", "distributor", ["toys", "games", "home", "party"], ["Amazon", "Walmart", "eBay"],
     "Indiana; dealer account on approval", "ok"),
    ("Sunrise Wholesale", "sunrisewholesalemerchandise.com", "distributor", ["general"], ["Amazon", "eBay"],
     "California; brand-name general goods; blind dropshipping", "ok"),
    ("Costway (dropship program)", "costway.com", "distributor", ["home", "garden", "outdoor", "furniture"],
     ["Amazon", "Walmart", "eBay"], "US warehouses, 2-5 day delivery, blind", "confirm"),
    ("Contarmarket", "contarmarket.com", "distributor", ["general"], ["Amazon", "Walmart", "eBay"],
     "US wholesaler; blind shipping on request", "confirm"),
    ("365 Distributor", "365distributor.com", "distributor", ["general"], ["Amazon", "Walmart", "eBay"],
     "Blind-ship fulfillment of its own products; marketplace-compliant packing", "confirm"),
    # ---- pet (owner: pet supplies from the pet distributor)
    ("Essential Pet Products", "essentialpetproducts.com", "distributor", ["pet"], ["Walmart", "Amazon", "eBay"],
     "No setup/dropship/order fees; blind; US warehouses 3-7 days; connects via Inventory Source", "ok"),
    ("Pet Stores USA", "petstoresusa.com", "distributor", ["pet"], ["Amazon", "Walmart", "eBay"],
     "Ohio; dealer account; blind-shipped pet goods", "ok"),
    ("PetDropshipper", "petdropshipper.com", "distributor", ["pet"], ["Amazon", "eBay"], "Pet dropship", "confirm"),
    ("Phillips Pet Food & Supplies", "phillipspet.com", "distributor", ["pet"], ["Amazon", "Walmart"],
     "Large US pet distributor; ask about its e-commerce dropship program", "confirm"),
    # ---- home & furniture
    ("HomeRoots", "homeroots.co", "distributor", ["furniture", "home", "decor", "lighting"],
     ["Walmart", "Amazon", "eBay"], "Tens of thousands of SKUs from US warehouses; FTP/API feed, order + tracking",
     "ok"),
    ("Coaster Fine Furniture", "coasterfurniture.com", "distributor", ["furniture"], ["Amazon", "Walmart"],
     "Dropship program; integrated with Flxpoint", "confirm"),
    ("Ashley (Ashley Direct)", "ashleyfurniture.com", "distributor", ["furniture"], ["Amazon", "Walmart"],
     "Dropship for authorized e-retailers; integrated with Flxpoint", "confirm"),
    # ---- electronics
    ("D&H Distributing", "dandh.com", "distributor", ["electronics", "housewares", "sports"],
     ["Amazon", "Walmart", "eBay"], "3rd-largest US distributor; dropship + tracking via Sellercloud/Inventory Source",
     "ok"),
    ("Petra Industries", "petra.com", "distributor", ["electronics"], ["Amazon", "eBay", "Walmart"],
     "Electronics, blind shipping", "ok"),
    ("TeleDynamics", "teledynamics.com", "distributor", ["electronics", "office"], ["Amazon", "eBay"],
     "Branded electronics (Panasonic, Cisco...), no minimum, free blind shipping", "ok"),
    ("MegaGoods", "megagoods.com", "distributor", ["electronics"], ["Amazon", "eBay"],
     "California warehouse; $1.50/order handling; blind", "ok"),
    ("Ingram Micro", "ingrammicro.com", "distributor", ["electronics"], ["Amazon", "Walmart", "eBay"],
     "Reseller dropship; integrated with Flxpoint", "confirm"),
    # ---- jewelry & fashion
    ("AV Diamonds", "avdiamonds.com", "distributor", ["jewelry"], ["Amazon", "eBay", "Etsy"],
     "Allows Amazon/eBay/Etsy; blind; next-day ship; needs EIN", "ok"),
    ("Trendsi", "trendsi.com", "distributor", ["fashion"], ["Amazon", "eBay"], "Women's fashion, US warehouses", "ok"),
    # ---- automotive & powersports (eBay Motors / Amazon)
    ("Turn 14 Distribution", "turn14.com", "distributor", ["auto"], ["eBay", "Amazon", "Walmart"],
     "Performance/aftermarket; API with fitment, inventory, orders, tracking; vetting + opening order", "ok"),
    ("Keystone Automotive (LKQ)", "keystoneautomotive.com", "distributor", ["auto", "truck", "rv"],
     ["eBay", "Amazon"], "Dropship program; wholesale application + resale certificate", "ok"),
    ("Meyer Distributing", "meyerdistributing.com", "distributor", ["auto", "wheels", "powersports"],
     ["eBay", "Amazon"], "Direct-ship program, 700+ lines", "ok"),
    ("Motor State Distributing", "motorstate.com", "distributor", ["auto"], ["eBay", "Amazon"],
     "Integrated with Spark Shipping / SureDone", "confirm"),
    ("Parts Unlimited", "parts-unlimited.com", "distributor", ["powersports"], ["eBay", "Amazon"],
     "Integrated with Spark Shipping / SureDone", "confirm"),
    ("Western Power Sports", "wpswps.com", "distributor", ["powersports"], ["eBay", "Amazon"],
     "Integrated with SureDone", "confirm"),
    ("Wheel Pros", "wheelpros.com", "distributor", ["wheels", "auto"], ["eBay", "Amazon"],
     "Integrated with Spark Shipping", "confirm"),
    # ---- beauty / fragrance (category approval needed on Walmart & Amazon)
    ("FragranceNet (dropship)", "fragrancenet.com", "distributor", ["fragrance", "beauty"], ["eBay", "Amazon"],
     "Fragrance dropship program; fragrance is a gated category", "confirm"),
    ("Nandansons", "nandansons.com", "distributor", ["fragrance", "beauty"], ["eBay", "Amazon", "Walmart"],
     "NJ fragrance/beauty wholesaler; ask about dropship", "confirm"),
    # ---- toys & collectibles
    ("Toynk Toys", "toynk.com", "distributor", ["toys", "collectibles"], ["Amazon", "Walmart", "eBay"],
     "US toy wholesaler; ask about dropship", "confirm"),
    # ---- print on demand (made per order, no stock)
    ("Printful", "printful.com", "distributor", ["print-on-demand", "apparel"], ["Etsy", "Amazon", "eBay", "Walmart"],
     "Own US print centers, 2-5 days, per-item price", "ok"),
    ("Printify", "printify.com", "platform", ["print-on-demand", "apparel"], ["Etsy", "eBay", "Walmart"],
     "Already connected (owner's account)", "ok"),
    # ---- software that connects any distributor to the stores (not suppliers)
    ("Flxpoint", "flxpoint.com", "software", ["any"], ["Walmart", "Amazon", "eBay"],
     "Routes orders to the most profitable source; D&H, Petra, Ingram, HomeRoots, Coaster prebuilt", "ok"),
    ("Spark Shipping", "sparkshipping.com", "software", ["any"], ["Walmart", "Amazon", "eBay"],
     "Any feed format (CSV/XML/API/EDI/FTP); Turn 14, Keystone, HomeRoots prebuilt", "ok"),
    ("SureDone", "suredone.com", "software", ["any"], ["Walmart", "Amazon", "eBay"],
     "Auto distributors (Keystone, Meyer, Turn14, WPS...) to eBay/Amazon/Walmart", "ok"),
]

# Owner's top 10 (2026-12-09): the most notable ones that do EXACTLY our model (single units, blind-shipped to our
# Walmart / Amazon / eBay buyers, stock feed + order/tracking flow, US). Checked first by the scouts.
TOP10 = ["topdawg.com", "doba.com", "dandh.com", "koleimports.com", "homeroots.co", "essentialpetproducts.com",
         "turn14.com", "keystoneautomotive.com", "teledynamics.com", "brybelly.com"]

ASK = ("Before applying, ask each: 1) Walmart / Amazon / eBay resale allowed? 2) blind ship (our packing slip, no "
       "invoice or branding)? 3) inventory + price feed or API with UPC? 4) order + tracking flow (API/FTP/email)? "
       "5) fees (dropship fee per order, minimums)? 6) brand restrictions / MAP?")


def seed(db):
    """Add the known distributors to the distributor scouts' table as leads (idempotent). The scouts' triple check
    then verifies each one like any lead they find themselves."""
    from . import distributor_scouts as ds
    ds.ensure(db)
    now, added = time.time(), 0
    for name, domain, kind, areas, stores, note, check in KNOWN:
        if db.one("SELECT id FROM distributors WHERE domain=?", (domain,)):
            continue
        db.x("""INSERT INTO distributors(name,domain,url,areas,score,us_confirmed,established,evidence,status,found_by,
                notes,first_seen,last_checked,signals,sources,confidence) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
             (name, domain, f"https://{domain}", json.dumps(areas), 60 if domain in TOP10 else 50 if check == "ok" else 40,
              0, None,
              json.dumps({"kind": kind, "stores": stores, "note": note, "source": "owner research 2026-12-09"}),
              "lead", "known_list", f"{note}. {ASK}", now, 0, json.dumps([]), json.dumps([domain]), 1))
        added += 1
    return added


def summary():
    return [{"name": n, "domain": d, "kind": k, "areas": a, "stores": s, "note": note, "check": c}
            for n, d, k, a, s, note, c in KNOWN]
