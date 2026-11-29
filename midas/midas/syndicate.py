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

PHYSICAL = {"print_on_demand", "dropshipping", "white_label", "b2b_brokerage", "kdp_books"}   # anything legal that ships
BOOKS = {"kdp_books"}
DIGITAL = {"digital_products", "prompts_and_ai_tools", "online_courses", "stock_assets", "printables_3d_audio",
           "saas_micro_tools"}

SITES = {
    # site: how, lines, setup note, fee note
    "Amazon": ("direct", PHYSICAL, "Seller Central, Individual plan first; connect in Marketplace Connect. "
               "Some categories need approval.", "$0.99/item + referral fee (Professional $39.99/mo only after 40+ sales/mo)"),
    "Walmart": ("direct", PHYSICAL, "Apply at marketplace.walmart.com (needs a US business ID), then "
                "connect in Marketplace Connect.", "Referral fee only, no monthly fee"),
    "eBay": ("direct", PHYSICAL, "Connect in Marketplace Connect. Dropship only from wholesale suppliers.",
             "Free listings each month, final value fee when sold"),
    "Target Plus": ("marketplace_connect", PHYSICAL, "Invite-only: apply, connect in Marketplace Connect once accepted.",
                    "Referral fee"),
    "TikTok Shop": ("shopify_channel", PHYSICAL | {"kdp_books"}, "Add the TikTok sales channel in Shopify.",
                    "Referral fee"),
    "Facebook & Instagram Shops": ("meta_catalog", PHYSICAL | {"kdp_books"},
                                   "Commerce Manager: create a shop + catalog, set META_CATALOG_ID; then connect "
                                   "Marketplace under Settings > Sales channels.", "No Facebook fee (checkout on our link)"),
    "Facebook Marketplace (personal, with shipping)": ("assist", PHYSICAL | {"kdp_books"},
                                                       "Post the prepared photos + text from the Facebook app; tell "
                                                       "the assistant when it sells.", "10% or $0.80 min per shipped sale"),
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
    # ---- the home stores and automatic routes that already exist
    "Shopify": ("home", PHYSICAL | DIGITAL, "Home store (SHOPIFY_* keys).", "Shopify plan"),
    "Amazon KDP": ("home", BOOKS, "Upload task with files (12 min).", "Royalty per sale"),
    "IngramSpark": ("assist", BOOKS, "Own ISBN; KDP Expanded Distribution off.", "Free upload"),
    "Lulu": ("api", BOOKS, "LULU_* keys print our own shop's book orders.", "Print cost per order"),
    "Walmart gaps (Assortment Growth)": ("api", {"dropshipping", "b2b_brokerage"},
                                        "WALMART_CLIENT_ID / SECRET; gaps sourced from wholesale, your yes per item.",
                                        "Referral fee only"),
    "YouTube": ("n8n", {"content_monetization", "affiliate"}, "n8n workflow 4 posts approved videos.", "Free"),
    "TikTok / Reels / Facebook posts": ("n8n", {"content_monetization", "affiliate", "social_commerce_affiliate"},
                                        "n8n workflow 2.", "Free"),
    "Blog / review site (WordPress)": ("api", {"affiliate", "content_monetization", "lead_gen"},
                                       "WORDPRESS_* keys: SEO + review posts.", "Free"),
    "Own site pages": ("site", {"ai_services", "b2b_brokerage", "service_arbitrage", "saas_micro_tools", "lead_gen",
                                "kdp_books"}, "MIDAS_PUBLIC_URL pages + sitemap + IndexNow.", "Free"),
    "Gumroad Discover": ("api", DIGITAL, "Gumroad products appear in Discover once they sell.", "Fee per sale"),
    "beehiiv / Substack / Whop": ("assist", {"memberships_newsletters", "content_monetization"},
                                  "Issues drafted; you publish (Brevo welcome series runs via n8n).", "Free tiers"),
    # ---- services: drafts only, because these sites ban bots; you send
    "Upwork / Fiverr / Freelancer / Contra / PeoplePerHour": ("drafts", {"freelance_gigs", "ai_services"},
                                                              "Freelance desk finds jobs and drafts proposals; you send.",
                                                              "Platform fee"),
    "LinkedIn / local directories / procurement portals": ("drafts", {"service_arbitrage", "b2b_brokerage", "lead_gen"},
                                                           "Outreach and bids drafted; you send.", "Free"),
    "Google Business guides / lead marketplaces": ("assist", {"lead_gen"}, "Lead pages and lists prepared.", "Varies"),
    # ---- upload sites with no API: prepared files + one daily task
    "Adobe Stock / Envato / Freepik": ("assist", {"stock_assets"}, "Contributor accounts; assets + keywords prepared.",
                                       "They pay a share"),
    "Cults3D / Printables / Pond5": ("assist", {"printables_3d_audio"}, "Free accounts; files + listing prepared.",
                                     "They pay a share"),
    "PromptBase / n8n templates": ("assist", {"prompts_and_ai_tools"}, "Seller accounts; packs prepared.", "Fee per sale"),
    "Udemy / Skillshare": ("assist", {"online_courses"}, "Instructor accounts; course files prepared.", "Revenue share"),
    "Chrome Web Store / Product Hunt / AppSumo": ("assist", {"saas_micro_tools"}, "Developer accounts; listing prepared.",
                                                  "$5 one-time (Chrome) / share"),
    "Amazon storefront / LTK": ("assist", {"social_commerce_affiliate", "affiliate"},
                                "Influencer storefront lists prepared from approved picks.", "Commission"),
}

ALIASES = {"Etsy (printable PDF)": "Etsy", "Facebook Shops": "Facebook & Instagram Shops", "Google Shopping (free)": "Google free listings",
           "Amazon Merch": "Amazon Merch on Demand", "Redbubble": "Redbubble / TeePublic / Zazzle",
           "TeePublic": "Redbubble / TeePublic / Zazzle", "Zazzle": "Redbubble / TeePublic / Zazzle",
           "Spring": "Redbubble / TeePublic / Zazzle", "Gumroad": "Gumroad / Payhip", "Payhip": "Gumroad / Payhip",
           "Creative Market": "Creative Fabrica / Creative Market", "Barnes & Noble Press": "Barnes & Noble Press",
           "Draft2Digital": "Draft2Digital (Apple, Kobo, libraries)", "Lulu Bookstore": "Lulu", "Shopify (Lulu print)": "Lulu",
           "Review site": "Blog / review site (WordPress)", "Blog": "Blog / review site (WordPress)",
           "Pinterest": "Pinterest catalog", "TikTok": "TikTok / Reels / Facebook posts",
           "beehiiv": "beehiiv / Substack / Whop", "Substack": "beehiiv / Substack / Whop", "Whop": "beehiiv / Substack / Whop",
           "Own site": "Own site pages", "Local landing pages": "Own site pages",
           "Fiverr": "Upwork / Fiverr / Freelancer / Contra / PeoplePerHour", "Upwork": "Upwork / Fiverr / Freelancer / Contra / PeoplePerHour",
           "Contra": "Upwork / Fiverr / Freelancer / Contra / PeoplePerHour",
           "PeoplePerHour": "Upwork / Fiverr / Freelancer / Contra / PeoplePerHour",
           "LinkedIn": "LinkedIn / local directories / procurement portals",
           "Local directories": "LinkedIn / local directories / procurement portals",
           "Procurement portals": "LinkedIn / local directories / procurement portals",
           "Google Business guides": "Google Business guides / lead marketplaces",
           "Lead marketplaces": "Google Business guides / lead marketplaces",
           "Adobe Stock": "Adobe Stock / Envato / Freepik", "Envato": "Adobe Stock / Envato / Freepik",
           "Freepik": "Adobe Stock / Envato / Freepik", "Cults3D": "Cults3D / Printables / Pond5",
           "Printables": "Cults3D / Printables / Pond5", "Pond5": "Cults3D / Printables / Pond5",
           "PromptBase": "PromptBase / n8n templates", "n8n templates": "PromptBase / n8n templates",
           "Udemy": "Udemy / Skillshare", "Skillshare": "Udemy / Skillshare",
           "Chrome Web Store": "Chrome Web Store / Product Hunt / AppSumo",
           "Product Hunt": "Chrome Web Store / Product Hunt / AppSumo", "AppSumo": "Chrome Web Store / Product Hunt / AppSumo",
           "Amazon storefront": "Amazon storefront / LTK", "LTK": "Amazon storefront / LTK"}


def route(name):
    """The SITES entry a marketplace name from any line's list goes through (None = not wired)."""
    return name if name in SITES else ALIASES.get(name)


# Legal goods some marketplaces still refuse by their own rules: those stay on our own store (and sites that allow them).
MARKETPLACE_REFUSES = {"Amazon": ("cbd", "vape", "nicotine", "tobacco", "kratom", "firearm", "ammo", "ammunition", "gambling",
                                  "adult content", "fireworks"),
                       "Walmart": ("cbd", "vape", "nicotine", "tobacco", "kratom", "firearm", "ammo", "ammunition", "gambling",
                                   "adult toy", "sex toy", "adult content", "fireworks"),
                       "eBay": ("vape", "nicotine", "tobacco", "kratom", "firearm", "ammo", "ammunition", "adult content",
                                "fireworks", "cbd"),
                       "Target Plus": ("cbd", "vape", "nicotine", "tobacco", "kratom", "firearm", "ammo", "ammunition",
                                       "adult toy", "sex toy", "adult content", "gambling", "fireworks"),
                       "TikTok Shop": ("cbd", "vape", "nicotine", "tobacco", "kratom", "firearm", "ammo", "knife", "adult toy",
                                       "sex toy", "adult content", "gambling", "fireworks", "supplement")}


def allowed_on(site, text):
    t = (text or "").lower()
    return not any(w in t for w in MARKETPLACE_REFUSES.get(site, ()))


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
    lines = {r["avenue"] for r in db.q("SELECT DISTINCT avenue FROM products WHERE status IN ('testing','winner','scaling','live')")}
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
        if how in ("home", "api", "n8n", "site"):            # handled by their own code paths already
            continue
        if not allowed_on(site, f"{product.get('name', '')} {product.get('niche', '')}"):
            continue                                         # legal, but this site's rules refuse it
        if how == "printify":
            sent["auto"] += _printify_extra(product, listing)
        elif site not in on:
            continue
        elif how == "meta_catalog":
            sent[_meta(db, product, listing)].append(site)
        elif how == "shopify_channel":
            from . import connectors
            if connectors.get("shopify").configured():
                sent["auto"].append({"site": site, "via": "Shopify channel"})
            elif site == "TikTok Shop":
                sent["assist"].append(site)                    # until Shopify: post from TikTok Shop Seller Center
            # Meta / Google / Pinterest catalogs wait for Shopify (Pinterest pins already run via its own API)
        elif how == "direct":
            sent[_direct(db, site, product, listing)].append(site)
        elif how == "marketplace_connect":
            sent["connect_batch"].append(site)
        elif how in ("assist", "drafts"):
            sent["assist"].append(site)
    if sent["connect_batch"] or sent["assist"]:
        q = db.get_setting("_syndicate_queue") or []
        q.append({"product_id": product["id"], "name": product["name"], "connect": sent["connect_batch"],
                  "assist": sent["assist"], "ts": time.time()})
        db.set_setting("_syndicate_queue", q[-500:])
    d["syndicated"] = sent
    db.update("products", product["id"], data=d)
    return sent


def _meta(db, product, listing):
    """Put the product in the Meta catalog, linked to where it can be bought (eBay > Etsy > our page)."""
    from . import config, connectors
    c = connectors.get("meta_catalog")
    d = product.get("data")
    d = json.loads(d) if isinstance(d, str) else dict(d or {})
    link = ((d.get("listed_on") or {}).get("eBay") or {}).get("url") or product.get("listing_url") or ""
    if not str(link).startswith("http"):
        base = (config.secret("PUBLIC_URL") or "").rstrip("/")
        link = f"{base}/p/{product['id']}" if base else ""
    imgs = [u for u in (listing.get("images") or []) if str(u).startswith("http")]
    if c and c.configured() and link and imgs:
        try:
            c.upsert(product, link, imgs[0], listing.get("description", ""))
            return "auto"
        except Exception as e:
            db.log("warn", "syndicate", f"meta catalog failed for #{product['id']}: {e}")
    return "assist"


DIRECT = {"eBay": "ebay", "Walmart": "walmart", "Amazon": "amazon_sp"}


def _direct(db, site, product, listing):
    """List straight on the marketplace's own API (no Shopify). Falls back to Marketplace Connect if Shopify is
    connected, else to a prepared listing the owner posts from the site's seller app. Returns the bucket used."""
    from . import config, connectors
    c = connectors.get(DIRECT[site])
    d = product.get("data")
    d = json.loads(d) if isinstance(d, str) else dict(d or {})
    gtin, asin = d.get("gtin") or (d.get("walmart_gap") or {}).get("gtin"), d.get("asin")
    if c and c.configured():
        try:
            sku = f"ml-{product['id']}"
            if site == "eBay":
                r = c.create_listing(product, listing)
            elif site == "Walmart" and gtin:
                r = c.offer_match(sku, gtin, product.get("price") or 0)
            elif site == "Amazon" and asin:
                r = c.create_offer(sku, asin, product.get("price") or 0)
            else:
                r = None                                       # own product with no barcode: full setup by hand
            if r:
                d.setdefault("listed_on", {})[site] = r
                db.update("products", product["id"], data=d)
                return "auto"
        except Exception as e:
            db.log("warn", "syndicate", f"{site} direct listing failed for #{product['id']}: {e}")
    if connectors.get("shopify") and connectors.get("shopify").configured() and "Shopify" in _sites_on(db):
        return "connect_batch"
    return "assist"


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
                 "google": "Google free listings", "etsy": "Etsy", "pinterest": "Pinterest catalog", "web": "Shopify", "fb": "Facebook & Instagram Shops"}


def site_from_source(source):
    """Shopify order sourceName / channel handle -> the site name used for learning ('which site sells what')."""
    s = (source or "").lower()
    return next((v for k, v in CHANNEL_NAMES.items() if k in s), "Shopify")
