"""Every website the real estate teams use to find PROPERTIES and BUYERS, and how MIDAS uses each one.

access:
  open    official free data/API MIDAS reads directly (re_sources: Socrata, ArcGIS, Redfin)
  search  MIDAS finds the site's public listings through search results (site:domain ...); it never scrapes the site
  export  the owner downloads a free export with their own account; MIDAS imports the CSV (re_hunt.import_csv)
  account the owner posts / bids / messages with their own login; MIDAS prepares the exact text and files
  paid    paid API, used only when the owner adds a key (real profit pays for it)
"""
import re
import time

# (name, domain, kind, access, cost, what MIDAS does with it, search terms for 'search' access)
PROPERTY_SITES = [
    # free property data + lead lists
    ("Propwire", "propwire.com", "property data, absentee, vacant, tax liens, pre-foreclosure, cash buyers", "export",
     "free (skip trace ~10c)", "owner exports lists; MIDAS imports leads and cash buyers", ""),
    ("County open data (Socrata)", "api.us.socrata.com", "code violations, vacant, tax delinquent, sales", "open", "free",
     "read daily", ""),
    ("County GIS (ArcGIS Hub)", "hub.arcgis.com", "parcels, owners, tax foreclosure, sheriff sales", "open", "free", "read daily", ""),
    ("Redfin Data Center", "redfin.com/news/data-center", "market stats for every metro", "open", "free", "market scoring", ""),
    ("Public records requests", "city / county offices", "code violations, tax delinquent, probate", "account", "free",
     "monthly request e-mails drafted", ""),
    # government / agency REO
    ("HUD Homestore", "hudhomestore.gov", "HUD-owned homes (REO)", "search", "free", "REO leads; investor bids after the owner-occupant period", "HUD home"),
    ("Fannie Mae HomePath", "homepath.fanniemae.com", "Fannie Mae REO", "search", "free", "REO leads", "HomePath property"),
    ("Freddie Mac HomeSteps", "homesteps.com", "Freddie Mac REO", "search", "free", "REO leads", "HomeSteps"),
    ("USDA properties", "properties.sc.egov.usda.gov", "USDA REO (rural)", "search", "free", "REO leads", "USDA property for sale"),
    ("GSA real property", "realestatesales.gov", "federal surplus real estate", "search", "free", "auction leads", "property auction"),
    ("US Treasury auctions", "treasury.gov", "seized property auctions", "search", "free", "auction leads", "real property auction"),
    # auctions / foreclosures
    ("Auction.com", "auction.com", "foreclosure + REO auctions", "search", "free account to bid", "auction leads + comps", "foreclosure auction"),
    ("Hubzu", "hubzu.com", "REO + short sale auctions", "search", "free account", "auction leads", "auction"),
    ("Xome", "xome.com", "foreclosure + REO auctions", "search", "free account", "auction leads", "auction"),
    ("RealtyBid / ServiceLink", "realtybid.com", "bank-owned auctions", "search", "free account", "auction leads", "auction"),
    ("Williams & Williams", "williamsauction.com", "real estate auctions", "search", "free account", "auction leads", "auction"),
    ("Bid4Assets", "bid4assets.com", "county tax-defaulted land sales", "search", "free account", "tax-sale leads", "tax sale"),
    ("GovEase", "govease.com", "county tax lien / deed sales", "search", "free account", "tax-sale leads", "tax sale"),
    ("LGBS tax sales", "taxsales.lgbs.com", "Texas & others tax sales", "search", "free", "tax-sale leads", "tax sale"),
    ("Foreclosure.com", "foreclosure.com", "pre-foreclosure, auction, REO, tax", "search", "paid for details", "lead discovery", "pre-foreclosure"),
    ("Equator", "equator.com", "bank REO + short sales", "search", "free", "REO leads", "foreclosure"),
    ("PublicNoticeAds / state press notices", "publicnoticeads.com", "foreclosure + probate legal notices", "search", "free",
     "pre-foreclosure + probate leads", "notice of sale foreclosure"),
    # listings (FSBO, stale, ugly) -- search results only, never scraped
    ("Zillow (FSBO, 90+ days, keywords)", "zillow.com", "for sale by owner, stale and fixer-upper listings", "search", "free",
     "agent and owner offers", "fixer upper"),
    ("Realtor.com", "realtor.com", "stale / price-reduced listings", "search", "free", "agent offers", "price reduced fixer upper"),
    ("Redfin listings", "redfin.com", "stale listings", "search", "free", "agent offers", "fixer upper"),
    ("ForSaleByOwner.com", "forsalebyowner.com", "FSBO homes", "search", "free", "owner offers", "for sale by owner"),
    ("FSBO.com", "fsbo.com", "FSBO homes", "search", "free", "owner offers", "for sale by owner"),
    ("Craigslist (real estate by owner)", "craigslist.org", "FSBO + 'must sell'", "search", "free", "owner offers", "real estate by owner"),
    ("Facebook Marketplace (property)", "facebook.com/marketplace", "FSBO + 'cash only' homes", "account", "free",
     "owner checks saved searches; MIDAS drafts the message", ""),
    # land / commercial / other types
    ("LandWatch / Land.com", "landwatch.com", "land, lots, farms", "search", "free", "land leads", "land for sale owner"),
    ("LoopNet", "loopnet.com", "commercial listings", "search", "free", "commercial leads", "price reduced"),
    ("Crexi", "crexi.com", "commercial listings + auctions", "search", "free account", "commercial leads", "auction"),
    ("MHVillage", "mhvillage.com", "mobile homes", "search", "free", "mobile home leads", "for sale by owner"),
    # paid data (only with a key)
    ("PropStream", "propstream.com", "nationwide data, lists, comps", "paid", "~$99/mo", "list pulls when funded", ""),
    ("BatchLeads / BatchData API", "batchdata.com", "lists + skip tracing API", "paid", "from ~$77/mo", "API when BATCHDATA_API_KEY set", ""),
    ("DealMachine", "dealmachine.com", "driving for dollars, lists", "paid", "from $99/mo", "owner app if funded", ""),
    ("PropertyRadar", "propertyradar.com", "lists, pre-foreclosure (strong in West)", "paid", "paid", "when funded", ""),
    ("ATTOM API", "attomdata.com", "property, sales, foreclosure API", "paid", "paid", "API when ATTOM_API_KEY set", ""),
    ("RealEstateAPI", "realestateapi.com", "property + owner API", "paid", "paid", "API when REAPI_KEY set", ""),
    ("Tracerfy", "tracerfy.com", "low-cost skip tracing", "paid", "pennies per trace", "phone/email for owners when funded", ""),
]

BUYER_SITES = [
    ("County recorder / open-data sales", "county records", "LLCs and companies buying repeatedly = cash buyers", "open", "free",
     "found daily (re_sources.cash_buyers)"),
    ("Propwire cash buyers filter", "propwire.com", "cash buyers, absentee owners, multi-property owners", "export", "free",
     "owner exports, MIDAS imports buyers"),
    ("InvestorLift", "investorlift.com", "marketplace of verified cash buyers", "account", "demo / paid",
     "deal listing text + photos prepared for posting"),
    ("Connected Investors", "connectedinvestors.com", "investor network + deal posts", "account", "free tier", "deal post prepared"),
    ("BiggerPockets (forums + marketplace)", "biggerpockets.com", "investors by market", "account", "free tier",
     "deal post prepared; relationships"),
    ("Facebook investor groups", "facebook.com/groups", "local cash buyer and wholesale groups", "account", "free",
     "deal post prepared for each group"),
    ("Facebook Marketplace", "facebook.com/marketplace", "investors + end buyers", "account", "free", "listing text prepared"),
    ("Craigslist (real estate)", "craigslist.org", "local investors + end buyers", "account", "small fee per post in some areas",
     "ad text prepared"),
    ("REIA meetings (National REIA directory)", "nationalreia.org", "local investor clubs", "search", "free", "groups found by market"),
    ("Meetup investor groups", "meetup.com", "local investor meetups", "search", "free", "groups found by market"),
    ("'We buy houses' companies", "google search", "local cash buying companies", "search", "free", "added to buyer list"),
    ("Home builders (Zillow builders / new construction)", "zillow.com/home-builders", "builders who buy lots", "search", "free",
     "added to buyer list (land deals)"),
    ("Hard money lenders", "search", "they know every active flipper", "search", "free", "relationship: ask for buyer intros"),
    ("Investor-friendly agents", "search", "agents with investor clients", "search", "free", "deal sheet to agents"),
    ("Property managers", "search", "landlord clients who buy rentals", "search", "free", "deal sheet to managers"),
    ("Roofstock / rental marketplaces", "roofstock.com", "rental buyers (tenant-occupied)", "account", "fees", "for rentals"),
    ("Discord / Slack creative-finance groups", "discord", "SubTo-style buyers", "account", "varies", "deal post prepared"),
    ("Own buyer sign-up page", "MIDAS site", "buyers join the list themselves", "open", "free", "every deal e-mailed to them"),
]


def property_sites(access=None):
    return [dict(zip(("name", "domain", "kind", "access", "cost", "use", "terms"), s)) for s in PROPERTY_SITES
            if access is None or s[3] == access]


def buyer_sites(access=None):
    return [dict(zip(("name", "domain", "kind", "access", "cost", "use"), s)) for s in BUYER_SITES
            if access is None or s[3] == access]


def _lead_type(name, kind):
    k = kind.lower()
    for word, t in (("tax", "tax sale"), ("reo", "bank-owned (REO)"), ("auction", "auction"), ("fsbo", "for sale by owner"),
                    ("by owner", "for sale by owner"), ("pre-foreclosure", "pre-foreclosure notice"), ("probate", "probate"),
                    ("land", "land"), ("commercial", "commercial"), ("mobile", "mobile home"), ("stale", "stale/ugly listing")):
        if word in k:
            return t
    return "listing"


def discover(db, market, per_day=8, search=None):
    """Rotate through every 'search' property site, a few a day per market, and turn results into leads."""
    from .re_hunt import _addr, _price
    from .realestate import _search
    search = search or _search
    sites = property_sites("search")
    cur = int(db.get_setting("re_sites_cursor") or 0)
    batch = [sites[(cur + i) % len(sites)] for i in range(min(per_day, len(sites)))]
    db.set_setting("re_sites_cursor", cur + len(batch))
    leads, seen = [], set()
    for s in batch:
        q = f"site:{s['domain'].split('/')[0]} {market.get('city', '')} {market.get('state', '')} {s['terms']}".strip()
        for h in search(q, 8):
            txt = f"{h.get('title', '')} {h.get('snippet', '')}"
            a = _addr(txt)
            if not a or a.lower() in seen:
                continue
            seen.add(a.lower())
            leads.append({"address": a, "city": market.get("city", ""), "state": market.get("state", ""),
                          "type": _lead_type(s["name"], s["kind"]), "list_price": _price(txt), "source": h.get("url", ""),
                          "site": s["name"], "facts": txt[:300],
                          "listed": s["name"].split(" ")[0] in ("Zillow", "Realtor.com", "Redfin", "LoopNet", "Crexi")})
    return leads


def buyer_groups(db, market, search=None):
    """REIA clubs, meetups, hard money lenders, investor agents, property managers in a market -> buyer list."""
    from .realestate import _search, add_buyer
    search = search or _search
    added = 0
    for q, kind in ((f"{market['city']} {market['state']} real estate investors association", "REIA club"),
                    (f"site:meetup.com {market['city']} real estate investors", "investor meetup"),
                    (f"{market['city']} {market['state']} hard money lender fix and flip", "hard money lender (buyer intros)"),
                    (f"{market['city']} {market['state']} investor friendly real estate agent", "investor agent"),
                    (f"{market['city']} {market['state']} property management company rentals", "property manager")):
        for h in search(q, 5):
            name = re.split(r"[|\-–:]", h.get("title", ""))[0].strip()[:80]
            if len(name) > 3:
                before = len(db.get_setting("re_buyers") or [])
                add_buyer(db, name, h.get("url", ""), kind, source="search")
                added += len(db.get_setting("re_buyers") or []) - before
    return added


def dispo_posts(db, deal, cfg, price):
    """One ready-to-post listing per buyer platform the owner uses (account access). Owner posts with their login."""
    from .re_desk import _money, queue
    u = deal.get("underwriting") or {}
    text = (f"OFF-MARKET {(deal.get('ptype') or 'property').replace('_', ' ').upper()} | {deal.get('city', '')}, {deal['state']}\n"
            f"Assignment price: {_money(price)} | Est. ARV {_money(u.get('arv'))} | Est. repairs {_money(u.get('repairs'))}\n"
            f"Nearby sales median: {_money((deal.get('valuation') or {}).get('comps_median'))}\n"
            "Contract assignment; buyer closes at title. Proof of funds required. Message for address, photos and access.\n"
            + ((deal.get("dispo") or {}).get("notice") or ""))
    on = set(db.get_setting("re_buyer_platforms") or [s["name"] for s in buyer_sites("account")])
    n = 0
    for s in buyer_sites("account"):
        if s["name"] in on and queue(db, deal, s["name"], "post", f"Post deal on {s['name']}: {deal.get('city', '')}",
                                     text, [], "dispo_post"):
            n += 1
    return n
