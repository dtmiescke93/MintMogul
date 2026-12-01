"""Every seller program on every marketplace, used the moment MIDAS qualifies for it.

Each program: (marketplace, name, what it does, cost, unlock, how, where MIDAS uses it).
  unlock: a condition on real numbers (sites switched on, real sales, trademark, WFS/FBA items, account age).
  how:    auto     - Walmart/eBay/Amazon grant it from performance; MIDAS just tracks the metrics.
          api      - MIDAS uses it through an API once keys are set.
          setup    - one Seller Center switch / enrollment: one task for the owner, then it runs.
          wallet   - costs money (ads, Vine units, deals fees): only from the ad wallet, i.e. real profit.
Nothing public or paid happens without the owner's yes; free enrollments are one task each.
"""
import time

ALWAYS = lambda m: True


def _on(site):
    return lambda m: site in m["on"]


def _sales(site, n):
    return lambda m: site in m["on"] and m["sales"].get(site, 0) >= n


def _brand(site):
    return lambda m: site in m["on"] and m["trademark"]


def _real(n):
    return lambda m: m["real_revenue"] >= n


# These programs require the seller to buy, own, import or warehouse inventory. The owner chose to USE
# warehousing (Walmart WFS with a capped stock budget; see walmart_gaps), so they are allowed by default.
# Setting "inventory_free_only" = true switches to supplier-direct-only and hides them.
def _excluded(db, name):
    return name in INVENTORY_PROGRAMS and str(db.get_setting("inventory_free_only") or "").lower() in ("1", "true", "yes", "on")


INVENTORY_PROGRAMS = {
    "Fulfillment by Amazon (FBA)",
    "Multi-Channel Fulfillment (MCF)",
    "Walmart Fulfillment Services (WFS)",
    "Multichannel Solutions",
    "Cross Border: Imports",
    "Amazon Warehousing & Distribution (AWD)",
    "Global Logistics",
    "WFS Multichannel Solutions",
    "Fulfilled by TikTok",
}


P = [
    # ------------------------------------------------------------------ Amazon
    ("Amazon", "Individual selling plan", "sell with no monthly fee ($0.99/item)", "per sale", _on("Amazon"), "setup", "syndicate"),
    ("Amazon", "Professional plan", "bulk listing, ads, Brand Registry tools", "$39.99/mo", _sales("Amazon", 40), "setup", "syndicate"),
    ("Amazon", "New seller incentives", "credits and bonuses for new sellers", "free", _on("Amazon"), "setup", "treasury"),
    ("Amazon", "Fulfillment by Amazon (FBA)", "Amazon stores, packs and ships with Prime", "fees per unit", _sales("Amazon", 5), "setup", "walmart_gaps-style stock buys"),
    ("Amazon", "Multi-Channel Fulfillment (MCF)", "FBA stock ships orders from Shopify/eBay/Walmart too", "fees per order", _sales("Amazon", 5), "setup", "syndicate"),
    ("Amazon", "Seller Fulfilled Prime", "Prime badge while the supplier ships", "free", _sales("Amazon", 100), "auto", "syndicate"),
    ("Amazon", "Buy with Prime", "Prime checkout on our own Shopify store", "fees per order", _sales("Amazon", 5), "setup", "site"),
    ("Amazon", "Brand Registry", "A+ Content, Brand Store, protection for our own brand", "free", _brand("Amazon"), "setup", "white_label"),
    ("Amazon", "IP Accelerator", "vetted lawyers file our trademark faster (unlocks Brand Registry)", "lawyer fee", _real(500), "wallet", "white_label"),
    ("Amazon", "A+ Content", "rich images and comparison charts on listings", "free", _brand("Amazon"), "setup", "creative"),
    ("Amazon", "Brand Store", "free branded storefront page on Amazon", "free", _brand("Amazon"), "setup", "creative"),
    ("Amazon", "Brand Analytics", "search terms and what shoppers buy together", "free", _brand("Amazon"), "api", "scanner"),
    ("Amazon", "Amazon Vine", "trusted reviewers get free units and post reviews", "free units", _brand("Amazon"), "wallet", "board"),
    ("Amazon", "Subscribe & Save", "repeat deliveries for consumables", "discount you fund", _sales("Amazon", 20), "setup", "pricing"),
    ("Amazon", "Transparency", "codes that stop counterfeits of our brand", "per code", _brand("Amazon"), "wallet", "white_label"),
    ("Amazon", "Amazon Handmade", "handmade goods storefront", "15% referral, no monthly", _on("Amazon"), "setup", "print_on_demand"),
    ("Amazon", "Amazon Business", "sell to businesses (bulk/quantity pricing)", "free", _sales("Amazon", 10), "setup", "b2b_brokerage"),
    ("Amazon", "Global Selling / FBA Export", "list in other Amazon countries", "free to list", _sales("Amazon", 50), "setup", "syndicate"),
    ("Amazon", "Amazon Renewed", "certified refurbished goods", "approval", _sales("Amazon", 50), "setup", "dropshipping"),
    ("Amazon", "Coupons, Lightning Deals, Prime Day deals", "deal badges and deal pages", "fee per deal", _sales("Amazon", 20), "wallet", "pricing"),
    ("Amazon", "Amazon Ads (Sponsored Products/Brands)", "paid ads on Amazon search", "ad spend", _sales("Amazon", 1), "wallet", "adteam"),
    ("Amazon", "Merch on Demand", "Amazon prints our designs on shirts, no stock", "royalty", _on("Amazon"), "setup", "print_on_demand"),
    ("Amazon", "Kindle Direct Publishing", "books (paperback, ebook, hardcover)", "royalty", ALWAYS, "setup", "faith/kdp"),
    ("Amazon", "Amazon Associates + Influencer storefront", "commissions on links and a storefront", "free", ALWAYS, "setup", "affiliate"),
    # ------------------------------------------------------------------ Walmart
    ("Walmart", "Marketplace seller account", "sell on Walmart.com, no monthly fee", "referral fee", _on("Walmart"), "setup", "syndicate"),
    ("Walmart", "New-Seller Savings", "referral and WFS fee discounts for new sellers", "free", _on("Walmart"), "setup", "treasury"),
    ("Walmart", "Assortment Growth / Customer Favorites", "in-demand and out-of-stock items to add; fee perks", "free", _on("Walmart"), "api", "walmart_gaps"),
    ("Walmart", "Walmart Fulfillment Services (WFS)", "Walmart stores and ships our stock, 2-day tag", "fees per unit", _on("Walmart"), "api", "walmart_gaps"),
    ("Walmart", "WFS restock recommendations", "reorder before running out", "free", _on("Walmart"), "api", "walmart_gaps"),
    ("Walmart", "Multichannel Solutions", "WFS stock ships our Shopify/other orders", "fees per order", _sales("Walmart", 5), "setup", "syndicate"),
    ("Walmart", "Backorder program", "list items that return to stock within 30 days", "free", _sales("Walmart", 1), "setup", "walmart_gaps"),
    ("Walmart", "Repricer", "automatic prices to win the Buy Box", "free", _on("Walmart"), "setup", "pricing"),
    ("Walmart", "Pro Seller badge", "badge + $50/mo search-ad credit from good metrics", "free", _sales("Walmart", 1), "auto", "risk_guard metrics"),
    ("Walmart", "Brand Portal", "control our brand's listings, brand shop, authorized sellers", "free", _brand("Walmart"), "setup", "white_label"),
    ("Walmart", "Review Syndication", "bring our reviews from other sites", "free", _sales("Walmart", 1), "setup", "syndicate"),
    ("Walmart", "Post-Purchase Reviews", "reward buyers for reviews", "reward cost", _sales("Walmart", 10), "wallet", "board"),
    ("Walmart", "Deals, strikethrough promos, promo codes", "deal placements and discounts", "discount you fund", _sales("Walmart", 5), "wallet", "pricing"),
    ("Walmart", "Walmart Connect (search ads)", "paid ads on Walmart search", "ad spend", _sales("Walmart", 1), "wallet", "adteam"),
    ("Walmart", "Walmart Restored", "refurbished goods", "approval", _sales("Walmart", 50), "setup", "dropshipping"),
    ("Walmart", "Cross Border: Imports", "import stock from China/Vietnam/India", "freight", _real(2000), "wallet", "walmart_gaps"),
    ("Walmart", "Success Hub suggestions", "listing quality fixes", "free", _on("Walmart"), "api", "seo"),
    ("Walmart", "Walmart Creator", "affiliate commissions on Walmart links", "free", ALWAYS, "setup", "affiliate"),
    # ------------------------------------------------------------------ eBay
    ("eBay", "eBay Stores", "storefront + more free listings", "monthly plan", _sales("eBay", 20), "setup", "syndicate"),
    ("eBay", "Top Rated Seller / Top Rated Plus", "search boost, fee discount, protections", "free", _sales("eBay", 100), "auto", "risk_guard metrics"),
    ("eBay", "eBay International Shipping", "ship to eBay's US hub; eBay handles customs", "free", _on("eBay"), "setup", "syndicate"),
    ("eBay", "Authenticity Guarantee", "eBay verifies sneakers, watches, handbags, trading cards", "free to seller", _on("eBay"), "setup", "dropshipping (brand resale)"),
    ("eBay", "Refurbished program", "certified refurbished conditions", "approval", _sales("eBay", 50), "setup", "dropshipping"),
    ("eBay", "eBay Live", "live-stream selling", "free", _sales("eBay", 20), "setup", "channels"),
    ("eBay", "Markdown sales, coupons, volume pricing, Best Offer", "discounts and offers", "discount you fund", _on("eBay"), "setup", "pricing"),
    ("eBay", "Promoted Listings", "paid placement", "ad fee on sale", _sales("eBay", 1), "wallet", "adteam"),
    ("eBay", "Terapeak (Seller Hub research)", "what sold, for how much, sell-through", "free", _on("eBay"), "setup", "scanner"),
    ("eBay", "eBay Partner Network", "affiliate commissions on eBay links", "free", ALWAYS, "setup", "affiliate"),
    # ------------------------------------------------------------------ Facebook / Meta
    ("Facebook", "Commerce Manager shop + catalog", "products in the Facebook & Instagram Shop (checkout on our link)", "free",
     ALWAYS, "setup", "syndicate (meta_catalog)"),
    ("Facebook", "Marketplace as a sales channel", "catalog items show on Facebook Marketplace", "free",
     ALWAYS, "setup", "syndicate (meta_catalog)"),
    ("Facebook", "Marketplace shipping + checkout (personal profile)", "ship anywhere in the US, Facebook takes payment",
     "10% or $0.80 min per sale", ALWAYS, "setup", "marketplace_sale + Printify draft orders"),
    ("Facebook", "Meta AI listing drafts", "photo in, Meta AI drafts the listing and a local price", "free", ALWAYS, "setup",
     "syndicate (assist)"),
    ("Facebook", "Boosted Marketplace listings / Meta ads", "paid reach", "ad spend", _sales("Facebook & Instagram Shops", 1),
     "wallet", "adteam"),
    # ------------------------------------------------------------------ Target Plus, TikTok Shop, Etsy, Shopify
    ("Target Plus", "Target Plus application", "invite-only Target.com marketplace", "referral fee", _real(10000), "setup", "syndicate"),
    ("TikTok Shop", "TikTok Shop seller + new seller incentives", "sell in videos and LIVE", "referral fee", _on("TikTok Shop"), "setup", "syndicate"),
    ("TikTok Shop", "TikTok Shop Affiliate (creators sell for us)", "creators post our products for a commission", "commission on sale", _on("TikTok Shop"), "setup", "social_commerce_affiliate"),
    ("TikTok Shop", "Fulfilled by TikTok", "TikTok stores and ships", "fees per unit", _sales("TikTok Shop", 20), "setup", "syndicate"),
    ("TikTok Shop", "TikTok Shop ads (GMV Max)", "paid boosts", "ad spend", _sales("TikTok Shop", 1), "wallet", "adteam"),
    ("Etsy", "Star Seller", "badge from fast replies and shipping", "free", _sales("Etsy", 5), "auto", "risk_guard metrics"),
    ("Etsy", "Offsite Ads", "Etsy advertises us, fee only on sale", "fee on sale", _on("Etsy"), "auto", "syndicate"),
    ("Etsy", "Etsy Ads", "paid placement on Etsy", "ad spend", _sales("Etsy", 1), "wallet", "adteam"),
    ("Etsy", "Share & Save", "lower fees on sales from our own links", "free", _on("Etsy"), "setup", "organic"),
    ("Shopify", "Marketplace Connect", "one listing to Amazon, Walmart, eBay, Target Plus, Etsy", "free first 50 orders/mo", ALWAYS, "setup", "syndicate"),
    ("Shopify", "Shopify Collective", "sell other Shopify brands' goods, they ship", "free", ALWAYS, "setup", "dropshipping"),
    ("Shopify", "Free sales channels (TikTok, Meta, Google, Pinterest)", "every product shows everywhere", "free", ALWAYS, "setup", "syndicate"),
    # Additional high-value programs and integrations discovered in the ecosystem audit.
    ("Amazon", "Selling Partner API (SP-API)", "seller-authorized catalog, inventory, orders, fees and reports", "free API access; seller fees may apply", _on("Amazon"), "api", "scanner / syndicate"),
    ("Amazon", "Product Opportunity Explorer", "first-party demand, unmet needs, search and purchase trends in Seller Central", "Professional seller account required", _on("Amazon"), "setup", "scanner"),
    ("Amazon", "Amazon Warehousing & Distribution (AWD)", "bulk storage and replenishment for Amazon and other channels", "storage and fulfillment fees", _sales("Amazon", 5), "setup", "walmart_gaps-style stock planning"),
    ("Amazon", "Global Logistics", "move supplier inventory into Amazon fulfillment networks", "freight and service fees", _sales("Amazon", 20), "setup", "supplier sourcing"),
    ("Walmart", "Walmart 1P Supplier APIs", "supplier item setup, cost feeds, purchase orders and DSV operations", "supplier approval required", ALWAYS, "setup", "b2b_brokerage"),
    ("Walmart", "Walmart Approved Solution Provider", "build seller software using authorized Marketplace APIs", "application and approval", ALWAYS, "setup", "software revenue"),
    ("Walmart", "Walmart Open Call", "pitch eligible U.S.-made products to Walmart and Sam's Club buyers", "free application; eligibility applies", ALWAYS, "setup", "b2b_brokerage"),
    ("Walmart", "Supplier Academy / Grow with US", "prepare emerging brands and manufacturers for retail supply", "program eligibility applies", ALWAYS, "setup", "supplier discovery"),
    ("Walmart", "WFS Multichannel Solutions", "fulfill orders from eligible non-Walmart sales channels", "fulfillment fees", _sales("Walmart", 5), "setup", "syndicate"),
    ("eBay", "Buy / Browse APIs", "search fixed-price listings and compare catalog offers", "developer terms and usage limits apply", _on("eBay"), "api", "scanner"),
    ("eBay", "Sell APIs", "seller-authorized inventory, listing, order and fulfillment workflows", "seller account and OAuth authorization", _on("eBay"), "api", "syndicate"),
    ("Impact.com affiliate network", "Merchant partner programs", "discover direct retailer, DTC and SaaS affiliate partnerships", "free application; commission varies", ALWAYS, "setup", "affiliate"),
    ("CJ Affiliate network", "Advertiser programs and product feeds", "access approved merchant offers and catalog feeds", "free publisher application; approval varies", ALWAYS, "setup", "affiliate / scanner"),
    ("Awin affiliate network", "Retail and DTC advertiser programs", "discover and monetize approved merchant relationships", "publisher terms and approval apply", ALWAYS, "setup", "affiliate"),
    ("Rakuten Advertising", "Retail affiliate programs", "earn referral commissions from approved advertisers", "publisher approval applies", ALWAYS, "setup", "affiliate"),
    ("FlexOffers", "Retail and specialist affiliate programs", "access merchant campaigns across many product categories", "publisher approval applies", ALWAYS, "setup", "affiliate"),
    ("AvantLink", "Outdoor and specialist retail affiliate programs", "discover niche outdoor, sporting and equipment merchants", "publisher approval applies", ALWAYS, "setup", "affiliate"),
    ("Partnerize", "Retail and brand partnership programs", "manage affiliate and partner relationships", "publisher approval applies", ALWAYS, "setup", "affiliate"),
    ("PartnerStack", "B2B SaaS partner programs", "recurring software referral and reseller opportunities", "publisher approval applies", ALWAYS, "setup", "affiliate / b2b_brokerage"),
    ("Skimlinks", "Commerce content monetization", "convert eligible merchant links into affiliate links", "publisher approval and terms apply", ALWAYS, "setup", "affiliate"),
    ("Sovrn Commerce", "Commerce affiliate monetization", "monetize eligible product links across publisher content", "publisher approval and terms apply", ALWAYS, "setup", "affiliate"),
]


def metrics(db):
    """Real numbers only: which sites are on, real sales per site (from the ledger), revenue, trademark."""
    from .syndicate import CHANNEL_NAMES
    sales = {}
    for r in db.q("SELECT note FROM ledger WHERE kind='revenue' AND simulated=0"):
        n = (r["note"] or "").lower().split(" sale")[0]
        site = next((v for k, v in CHANNEL_NAMES.items() if k in n), None)
        if site:
            sales[site] = sales.get(site, 0) + 1
    real = db.one("SELECT COALESCE(SUM(amount),0) s FROM ledger WHERE kind='revenue' AND simulated=0")["s"]
    spent = db.one("SELECT COALESCE(SUM(amount),0) s FROM ledger WHERE kind='ad_spend' AND simulated=0")["s"]
    return {"on": set(db.get_setting("marketplaces_on") or []), "sales": sales, "real_revenue": real,
            "wallet": max(0.0, 0.2 * real - abs(spent)), "trademark": bool(db.get_setting("trademark"))}


def daily(db, board=None):
    """Ask for each program the moment MIDAS qualifies (one task each, once). Paid ones need ad-wallet money."""
    from .board import Board
    board = board or Board(db)
    m = metrics(db)
    asked = set(db.get_setting("_programs_asked") or [])
    wallet = m["wallet"]                                     # 20% of real sales minus real ad spend
    new = []
    for site, name, what, cost, unlock, how, used_by in P:
        key = f"{site}: {name}"
        if key in asked or _excluded(db, name) or how in ("auto", "api") or not unlock(m):
            continue
        if how == "wallet" and wallet <= 0:
            continue                                          # paid programs only from real profit
        board.add_human_task("program", f"{key} ({cost}): {what}"[:90])
        asked.add(key)
        new.append(key)
    db.set_setting("_programs_asked", sorted(asked))
    return {"asked": new}


def status(db):
    """Every program, whether MIDAS qualifies yet, and what it's waiting for."""
    m = metrics(db)
    asked = set(db.get_setting("_programs_asked") or [])
    return [{
        "site": s, "program": n, "what": w, "cost": c, "how": h, "used_by": u,
        "qualifies": bool(f(m)) and not _excluded(db, n),
        "uses_owned_inventory": n in INVENTORY_PROGRAMS,
        "ineligibility_reason": (
            "Requires seller-owned inventory; hidden because inventory_free_only is on"
            if _excluded(db, n) else ""
        ),
        "asked": f"{s}: {n}" in asked,
    } for s, n, w, c, f, h, u in P]
