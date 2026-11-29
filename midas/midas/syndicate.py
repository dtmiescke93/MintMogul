"""Sell every product on every site it fits: Amazon, Walmart, eBay, Target Plus, TikTok Shop, Etsy, Google, Meta...

One listing is made once (Shopify / Printify / Gumroad) and then pushed out:
  * marketplace_connect: Shopify Marketplace Connect (free app; first 50 synced orders a month free, then 1%, capped
    at $99/mo) lists Shopify products on Amazon, Walmart, eBay, Target Plus and Etsy. Their orders come back into
    Shopify, so sales_sync books them (credited to the right site) and Shopify's fulfillment apps (Printify, CJ,
    Supliful) ship them. No new code path for money or shipping.
  * printify: Printify publishes a design straight to extra connected shops (eBay, Amazon, Etsy, TikTok Shop,
    Walmart). Set PRINTIFY_EXTRA_SHOPS="ebay:123,tiktok:456" (shop ids from the Printify dashboard).
  * shopify_channel: free Shopify sales channels (TikTok Shop, Facebook & Instagram, Google free listings, Pinterest)
    pick up every product once connected.
  * assist: no upload API. MIDAS prepares files + copy and adds one batched task for the owner.

Rules: digital downloads never go to Amazon / Walmart / eBay (their policies). eBay dropshipping only from wholesale
suppliers. Paid plans (Amazon Professional $39.99/mo) only after real sales; Individual plan ($0.99/item) first.
Nothing public happens without the owner's yes; every site is opt-in once (setup task), then automatic.
"""
import json
import time

PHYSICAL = {"print_on_demand", "dropshipping", "white_label"}
BOOKS = {"kdp_books"}
DIGITAL = {"digital_products", "prompts_and_ai_tools", "online_courses", "stock_assets", "printables_3d_audio",
           "saas_micro_tools"}

SITES = {
    # site: how, lines, setup note, fee note
    "Amazon": ("marketplace_connect", PHYSICAL, "Seller Central, Individual plan first; connect in Marketplace Connect. "
               "Some categories need approval.", "$0.99/item + referral fee (Professional $39.99/mo only after 40+ sales/mo)"),
    "Walmart": ("marketplace_connect", PHYSICAL, "Apply at marketplace.walmart.com (needs a US business ID), then "
                "connect in Marketplace Connect.", "Referral fee only, no monthly fee"),
    "eBay": ("marketplace_connect", PHYSICAL, "Connect in Marketplace Connect. Dropship only from wholesale suppliers.",
             "Free listings each month, final value fee when sold"),
    "Target Plus": ("marketplace_connect", PHYSICAL, "Invite-only: apply, connect in Marketplace Connect once accepted.",
                    "Referral fee"),
    "TikTok Shop": ("shopify_channel", PHYSICAL | {"kdp_books"}, "Add the TikTok sales channel in Shopify.",
                    "Referral fee"),
    "Facebook & Instagram Shops": ("shopify_channel", PHYSICAL | {"kdp_books"},
                                   "Add the Facebook & Instagram channel in Shopify.", "Selling fee per order"),
    "Google free listings": ("shopify_channel", PHYSICAL | DIGITAL | BOOKS,
                             "Add the Google & YouTube channel in Shopify.", "Free"),
    "Pinterest catalog": ("shopify_channel", PHYSICAL | DIGITAL | BOOKS, "Add the Pinterest app in Shopify.", "Free"),
    "Etsy": ("api", PHYSICAL | DIGITAL, "ETSY_* keys (already wired).", "$0.20 listing + fees on sale"),
    "Printify to eBay/Amazon/TikTok/Walmart": ("printify", {"print_on_demand", "white_label"},
                                              "Connect the shops in Printify, set PRINTIFY_EXTRA_SHOPS.",
                                              "Printify bills only when an order comes"),
    "Amazon Merch on Demand": ("assist", {"print_on_demand"}, "Apply at merch.amazon.com (invite).", "Royalty per sale"),
    "Redbubble / TeePublic / Zazzle": ("assist", {"print_on_demand"}, "Free accounts; upload the prepared designs.",
                                       "Free, they pay a margin"),
    "Barnes & Noble Press": ("assist", BOOKS, "Free account; upload the same interior + cover.", "Free"),
    "Draft2Digital (Apple, Kobo, libraries)": ("assist", BOOKS, "Free account for the ebook edition.", "Free"),
    "Teachers Pay Teachers": ("assist", {"digital_products", "online_courses"}, "Free seller account.",
                              "Free plan, fee per sale"),
    "Creative Fabrica / Creative Market": ("assist", {"digital_products", "stock_assets"}, "Apply as a designer.",
                                           "Free, they pay a share"),
    "Gumroad / Payhip": ("api", DIGITAL, "Already wired.", "Fee per sale"),
}


def plan(avenue):
    """Every site a product of this line can be sold on, with how it gets there."""
    return [{"site": s, "how": v[0], "setup": v[2], "fees": v[3]} for s, v in SITES.items() if avenue in v[1]]


def _sites_on(db):
    """Sites the owner has switched on (setup done). Saved as setting 'marketplaces_on': ['Amazon', 'eBay', ...]."""
    return set(db.get_setting("marketplaces_on") or [])


def setup_tasks(db, board=None):
    """One-time setup task per site that fits a line MIDAS is selling and isn't switched on yet."""
    from .board import Board
    board = board or Board(db)
    lines = {r["avenue"] for r in db.all("SELECT DISTINCT avenue FROM products WHERE status IN ('testing','winner','scaling','live')")}
    done = set(db.get_setting("_marketplace_setup_asked") or [])
    added = []
    for site, (how, fits, setup, fees) in SITES.items():
        if site in done or site in _sites_on(db) or how == "api" or not (fits & lines):
            continue
        board.add_human_task("marketplace_setup", f"Set up {site}: {setup}"[:90])
        done.add(site)
        added.append(site)
    db.set_setting("_marketplace_setup_asked", sorted(done))
    return added


def _printify_extra(product, listing):
    """Publish a Printify design to the extra connected shops (eBay, Amazon, TikTok, Walmart)."""
    from . import config, connectors
    pf = connectors.get("printify")
    spec = config.secret("PRINTIFY_EXTRA_SHOPS") or ""
    out = []
    if not (pf and pf.configured() and spec):
        return out
    for part in spec.split(","):
        if ":" not in part:
            continue
        site, shop = (x.strip() for x in part.split(":", 1))
        try:
            r = pf.create_listing(product, listing, shop=shop)      # same design, another connected shop
            out.append({"site": site, "id": r.get("external_id")})
        except Exception as e:
            out.append({"site": site, "error": str(e)[:120]})
    return out


def after_live(db, product, listing):
    """Called once a product is listed in its home store. Pushes it to every switched-on site it fits."""
    av = product["avenue"]
    on = _sites_on(db)
    d = json.loads(product.get("data") or "{}") if isinstance(product.get("data"), str) else dict(product.get("data") or {})
    sent = {"auto": [], "connect_batch": [], "assist": [], "ts": time.time()}
    for p in plan(av):
        site, how = p["site"], p["how"]
        if how == "printify":
            sent["auto"] += _printify_extra(product, listing)
        elif site not in on:
            continue
        elif how == "shopify_channel":
            sent["auto"].append({"site": site, "via": "Shopify channel"})
        elif how == "marketplace_connect":
            sent["connect_batch"].append(site)
        elif how == "assist":
            sent["assist"].append(site)
    if sent["connect_batch"] or sent["assist"]:
        q = db.get_setting("_syndicate_queue") or []
        q.append({"product_id": product["id"], "name": product["name"], "connect": sent["connect_batch"],
                  "assist": sent["assist"], "ts": time.time()})
        db.set_setting("_syndicate_queue", q[-500:])
    d["syndicated"] = sent
    db.update("products", product["id"], data=d)
    return sent


def daily_batch(db, board=None):
    """One task a day, not one per product: 'select these N items in Marketplace Connect and list them'."""
    from .board import Board
    q = db.get_setting("_syndicate_queue") or []
    if not q:
        return None
    board = board or Board(db)
    sites = sorted({s for i in q for s in i["connect"]})
    hand = sorted({s for i in q for s in i["assist"]})
    if sites:
        board.add_human_task("marketplace_batch", f"Marketplace Connect: list {len(q)} new items on {', '.join(sites)}")
    if hand:
        board.add_human_task("marketplace_batch", f"Upload {len(q)} prepared items to {', '.join(hand)}")
    db.set_setting("_syndicate_queue", [])
    return {"items": len(q), "sites": sites, "assist": hand}


CHANNEL_NAMES = {"amazon": "Amazon", "walmart": "Walmart", "ebay": "eBay", "target": "Target Plus",
                 "tiktok": "TikTok Shop", "facebook": "Facebook & Instagram Shops", "instagram": "Facebook & Instagram Shops",
                 "google": "Google free listings", "etsy": "Etsy", "pinterest": "Pinterest catalog", "web": "Shopify"}


def site_from_source(source):
    """Shopify order sourceName / channel handle -> the site name used for learning ('which site sells what')."""
    s = (source or "").lower()
    return next((v for k, v in CHANNEL_NAMES.items() if k in s), "Shopify")
