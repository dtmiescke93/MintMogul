"""Where MIDAS sells, in one place. The owner's focus (2026-12-08): Walmart, Amazon, eBay and Etsy only. Every other
selling site is ON HOLD: its code, connections and data stay exactly as they are (backup for later), but the bot does
not list, build or publish for it. Turning one back on = add it to the owner setting `sell_sites` (or edit ON below).

    ON            -> the sites the bot sells on
    HELD          -> sites kept for later, with what each was for
    on(site, db)  -> is this site switched on (owner setting first, then ON)
    label(name)   -> "On hold" text for the dashboard, or None
"""
ON = ("walmart", "amazon", "ebay", "etsy")

HELD = {
    "gumroad": "Gumroad digital products",
    "payhip": "Payhip digital products",
    "lulu": "Lulu print books",
    "shopify": "Shopify store",
    "tiktok": "TikTok Shop",
    "printify_popup": "Printify Pop-Up store",
    "storefront": "Northvale storefront (direct checkout)",
    "youtube": "YouTube / Shorts / Reels channel studio",
    "factory": "Book and video factory (new products from ideas)",
}

# store and channel names used around the code -> the site key above
ALIASES = {"amazon kdp": "amazon", "kdp": "amazon", "amazon_kdp": "amazon", "amazon associates": "amazon",
           "merch on demand": "amazon", "ebay partner network": "ebay", "ebay": "ebay", "etsy": "etsy",
           "walmart": "walmart", "walmart creator": "walmart", "gumroad": "gumroad", "payhip": "payhip", "lulu": "lulu",
           "shopify": "shopify", "tiktok": "tiktok", "tiktok shop": "tiktok", "custom_integration": "printify_popup",
           "printify pop-up store": "printify_popup", "northvale storefront (direct)": "storefront",
           "storefront": "storefront", "youtube": "youtube"}


def key(name):
    n = str(name or "").strip().lower()
    return ALIASES.get(n, n)


def on(site, db=None):
    k = key(site)
    chosen = None
    if db is not None:
        try:
            chosen = db.get_setting("sell_sites")
        except Exception:  # noqa: BLE001
            chosen = None
    return k in (chosen if isinstance(chosen, (list, tuple)) else ON)


def label(name, db=None):
    k = key(name)
    return None if on(k, db) or k not in HELD else "On hold"
