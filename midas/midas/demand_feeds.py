"""Demand feeds: the stores' own public lists of what sells, read from our Fly server (free). Owner, 2026-12-09:
"keep all, add more": more places for popular / high-demand items and out-of-stock inventory.

  Amazon    Best Sellers, Movers & Shakers (biggest 24-h sales-rank gains), Most Wished For, Hot New Releases,
            for EVERY department (CATEGORIES; owner picks which, default all; 8 per run, rotating)                                                        -> signal: bestseller/mover/wished/new
  Walmart   Best Sellers page + a search per focus niche: name, reviews, rating, seller, price and STOCK STATUS
            (out-of-stock items with many reviews = restock leads)                 -> signal: bestseller/oos/instock
  eBay      search per niche with "N sold" counts                                   -> signal: sold
  Etsy      search per niche, listings carrying Etsy's "Bestseller" badge           -> signal: bestseller
  Everyone  Google Trends daily (US) and the Slickdeals front page (what shoppers jump on)  -> signal: trend/deal

A block / CAPTCHA page returns [] for that feed (never worked around). Page text is untrusted data.
"""
import html as _h
import json
import re
import time
import urllib.parse as up
import urllib.request

BLOCKED = re.compile(r"captcha|robot check|are you a robot|verify you are human|unusual traffic|access denied|"
                     r"press (&amp; |and )?hold|pardon our interruption", re.I)
CATEGORIES = {   # every department, as an option (Amazon best-seller slug -> name; the name drives Walmart/eBay/Etsy)
    "amazon-devices": "Amazon Devices", "appliances": "Appliances", "arts-crafts": "Arts, Crafts & Sewing",
    "automotive": "Automotive", "baby-products": "Baby", "beauty": "Beauty & Personal Care",
    "wireless": "Cell Phones & Accessories", "fashion": "Clothing, Shoes & Jewelry", "pc": "Computers & Accessories",
    "electronics": "Electronics", "grocery": "Grocery & Gourmet Food", "handmade": "Handmade",
    "hpc": "Health & Household", "home-garden": "Home & Kitchen", "industrial": "Industrial & Scientific",
    "kitchen": "Kitchen & Dining", "lawn-garden": "Patio, Lawn & Garden", "luggage": "Luggage & Travel Gear",
    "musical-instruments": "Musical Instruments", "office-products": "Office Products", "pet-supplies": "Pet Supplies",
    "photo": "Camera & Photo", "sporting-goods": "Sports & Outdoors", "tools": "Tools & Home Improvement",
    "toys-and-games": "Toys & Games", "videogames": "Video Games", "furniture": "Furniture",
    "home-improvement": "Home Improvement", "smart-home": "Smart Home", "collectibles": "Collectibles & Fine Art"}
AMAZON_CATS = ["home-garden", "kitchen", "sporting-goods", "pet-supplies", "hpc", "tools", "toys-and-games", "beauty"]
AMAZON_LISTS = {"bestsellers": "bestseller", "movers-and-shakers": "mover", "most-wished-for": "wished",
                "new-releases": "new"}
PAUSE = 1.0


class Skipped(Exception):
    pass


def _robots():
    from . import llm
    llm._freebrain()                                   # puts the project root (hq) on the path
    from hq import robots
    return robots


def _host(url):
    return up.urlparse(url).netloc.lower()


def _mark(url, blocked):
    """Owner: never scan sites that block bots. A site that answers with a block page is never read again."""
    if blocked:
        _robots().block(url)


def _get(url, fetch=None):
    if fetch:                                          # tests / injected readers
        if _host(url) in _robots().BLOCKED:
            raise Skipped(_host(url))
        return fetch(url)
    rb = _robots()
    if not rb.allowed(url):                            # blocked before, or robots.txt says no bots here
        raise Skipped(_host(url))
    time.sleep(PAUSE)
    req = urllib.request.Request(url, headers=rb.UA)   # honest name, no browser disguise
    with urllib.request.urlopen(req, timeout=25) as r:      # noqa: S310 public pages robots.txt allows
        return r.read(4_000_000).decode("utf-8", "replace")


def _t(s):
    return re.sub(r"\s+", " ", _h.unescape(re.sub(r"(?s)<[^>]+>", " ", s or ""))).strip()


def _num(s):
    try:
        return int(re.sub(r"[^\d]", "", str(s)) or 0)
    except ValueError:
        return 0


def _blocked(page, marker, url=None):
    b = bool(BLOCKED.search(page[:8000])) and marker not in page
    if url:
        _mark(url, b)
    return b


# ------------------------------------------------------------------------------------------------- Amazon
def amazon_list(kind, cat, fetch=None):
    url = f"https://www.amazon.com/gp/{kind}/{cat}"
    page = _get(url, fetch)
    if _blocked(page, "data-asin", url):
        return []
    out, seen = [], set()
    for m in re.finditer(r'(?s)data-asin="(B0[A-Z0-9]{8})".{0,4000}?alt="([^"]{10,250})"', page):
        if m.group(1) in seen:
            continue
        seen.add(m.group(1))
        out.append({"title": _t(m.group(2)), "id": m.group(1), "rank": len(out) + 1, "store": "amazon",
                    "signal": AMAZON_LISTS[kind], "url": url})
    return out[:50]


def amazon(fetch=None, cats=None, kinds=None):
    out = []
    for kind in kinds or AMAZON_LISTS:
        for cat in cats or AMAZON_CATS:
            try:
                out += amazon_list(kind, cat, fetch)
            except Skipped:
                return out                                   # Amazon blocks bots: not scanned
            except Exception:
                continue
    return out


# ------------------------------------------------------------------------------------------------- Walmart
def _walk(obj, found):
    if isinstance(obj, dict):
        if obj.get("usItemId") and obj.get("name"):
            found.append(obj)
        for v in obj.values():
            _walk(v, found)
    elif isinstance(obj, list):
        for v in obj:
            _walk(v, found)


def walmart_page(url, signal, fetch=None, niche=None):
    page = _get(url, fetch)
    m = re.search(r'(?s)<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page)
    if not m:
        _mark(url, bool(BLOCKED.search(page[:8000])))
        return []
    found = []
    try:
        _walk(json.loads(m.group(1)), found)
    except ValueError:
        return []
    out, seen = [], set()
    for it in found:
        iid = str(it.get("usItemId"))
        if iid in seen:
            continue
        seen.add(iid)
        av = str(it.get("availabilityStatusV2", {}).get("value") if isinstance(it.get("availabilityStatusV2"), dict)
                 else it.get("availabilityStatus") or it.get("availabilityStatusDisplayValue") or "").upper()
        pi = it.get("priceInfo") if isinstance(it.get("priceInfo"), dict) else {}
        price = it.get("price") if isinstance(it.get("price"), (int, float)) else (pi.get("currentPrice") or {}).get("price")
        oos = "OUT" in av or "UNAVAILABLE" in av
        out.append({"title": _t(it.get("name")), "id": iid, "rank": len(out) + 1, "store": "walmart",
                    "signal": "oos" if oos else signal, "out_of_stock": oos,
                    "reviews": _num(it.get("numberOfReviews") or it.get("reviewCount")),
                    "rating": float(it.get("averageRating") or 0), "seller": it.get("sellerName") or "",
                    "price": float(price) if isinstance(price, (int, float)) else None, "url": url, "niche": niche})
    return out


def walmart(niches, fetch=None):
    out = []
    try:
        out += walmart_page("https://www.walmart.com/shop/best-sellers", "bestseller", fetch)
    except Exception:
        pass
    for n in niches:
        try:
            out += walmart_page("https://www.walmart.com/search?" + up.urlencode({"q": n}), "instock", fetch, n)
        except Exception:
            continue
    return out


# ------------------------------------------------------------------------------------------------- eBay
def ebay(niches, fetch=None):
    out = []
    for n in niches:
        url = "https://www.ebay.com/sch/i.html?" + up.urlencode({"_nkw": n, "LH_ItemCondition": "1000", "_ipg": "60"})
        try:
            page = _get(url, fetch)
        except Exception:
            continue
        if _blocked(page, "s-item", url) and "s-card" not in page:
            continue
        for blk in re.split(r'<li[^>]+class="s-(?:item|card)[ "]', page)[1:]:
            title = re.search(r'(?s)role="heading"[^>]*>(.*?)</', blk) or re.search(
                r'(?s)class="s-(?:item|card)__title"[^>]*>(.*?)</div>', blk)
            sold = re.search(r"([\d,]+)\+?\s*sold", _t(blk), re.I)
            if title and sold and "Shop on eBay" not in title.group(1):
                out.append({"title": _t(title.group(1))[:200], "store": "ebay", "signal": "sold",
                            "sold": _num(sold.group(1)), "url": url})
    return sorted(out, key=lambda x: -x["sold"])[:80]


# ------------------------------------------------------------------------------------------------- Etsy
def etsy(niches, fetch=None):
    out = []
    for n in niches:
        url = "https://www.etsy.com/search?" + up.urlencode({"q": n})
        try:
            page = _get(url, fetch)
        except Exception:
            continue
        if _blocked(page, "listing-link", url):
            continue
        for blk in re.split(r'data-listing-id="', page)[1:]:
            if "Bestseller" not in blk[:6000]:
                continue
            t = re.search(r'title="([^"]{10,250})"', blk[:6000])
            if t:
                out.append({"title": _t(t.group(1)), "store": "etsy", "signal": "bestseller", "url": url})
    return out[:60]


# ------------------------------------------------------------------------------------------------- everyone
RSS = [   # public feeds of what's trending / selling (feeds are published for machines; robots.txt still checked)
    ("https://trends.google.com/trending/rss?geo=US", "trend"),
    ("https://slickdeals.net/newsearch.php?mode=frontpage&searcharea=deals&searchin=first&rss=1", "deal"),
    ("https://www.dealnews.com/?rss=1", "deal"),
    ("https://www.bensbargains.com/rss.php", "deal"),
    ("https://www.reddit.com/r/deals/top/.rss?t=week", "deal"),
    ("https://www.reddit.com/r/BuyItForLife/top/.rss?t=week", "trend"),
    ("https://www.reddit.com/r/AmazonTopRated/top/.rss?t=week", "trend"),
    ("https://www.retailmenot.com/blog/feed", "deal"),
    # --- owner 2026-12-09: 50+ research resources. Trend / product-discovery feeds ("trend" counts as list evidence)
    ("https://explodingtopics.com/blog/feed", "trend"),
    ("https://www.trendhunter.com/rss", "trend"),
    ("https://www.producthunt.com/feed", "trend"),
    ("https://www.reddit.com/r/shutupandtakemymoney/top/.rss?t=week", "trend"),
    ("https://www.reddit.com/r/gadgets/top/.rss?t=week", "trend"),
    ("https://www.reddit.com/r/HomeImprovement/top/.rss?t=week", "trend"),
    ("https://www.reddit.com/r/Cooking/top/.rss?t=week", "trend"),
    ("https://www.reddit.com/r/dogs/top/.rss?t=week", "trend"),
    ("https://www.reddit.com/r/BuyItForLife/new/.rss", "trend"),
    ("https://9to5toys.com/feed/", "deal"),
    ("https://www.engadget.com/rss.xml", "news"),
    ("https://techcrunch.com/category/commerce/feed/", "news"),
    ("https://www.theverge.com/rss/index.xml", "news"),
    # seller communities: what sells, what's restricted, what's changing
    ("https://www.reddit.com/r/FulfillmentByAmazon/top/.rss?t=week", "news"),
    ("https://www.reddit.com/r/AmazonSeller/top/.rss?t=week", "news"),
    ("https://www.reddit.com/r/Etsy/top/.rss?t=week", "news"),
    ("https://www.reddit.com/r/EtsySellers/top/.rss?t=week", "news"),
    ("https://www.reddit.com/r/Flipping/top/.rss?t=week", "sold"),
    ("https://www.reddit.com/r/Ebay/top/.rss?t=week", "news"),
    ("https://www.reddit.com/r/ecommerce/top/.rss?t=week", "news"),
    ("https://www.reddit.com/r/dropship/top/.rss?t=week", "news"),
    ("https://www.reddit.com/r/WalmartSellers/top/.rss?t=week", "news"),
    # marketplace + retail industry news
    ("https://www.marketplacepulse.com/feed", "news"),
    ("https://www.modernretail.co/feed/", "news"),
    ("https://www.retaildive.com/feeds/news/", "news"),
    ("https://www.digitalcommerce360.com/feed/", "news"),
    ("https://www.practicalecommerce.com/feed", "news"),
    ("https://www.ecommercebytes.com/feed/", "news"),
    ("https://tamebay.com/feed", "news"),
    ("https://www.retailtouchpoints.com/feed", "news"),
    ("https://retailwire.com/feed/", "news"),
    ("https://www.glossy.co/feed/", "news"),
    ("https://www.pymnts.com/feed/", "news"),
    ("https://www.supplychaindive.com/feeds/news/", "news"),
    ("https://www.grocerydive.com/feeds/news/", "news"),
    ("https://www.cnbc.com/id/10000116/device/rss/rss.html", "news"),
    # category trade press (what's new in each department)
    ("https://www.beautyindependent.com/feed/", "news"),
    ("https://toybook.com/feed/", "news"),
    ("https://www.petproductnews.com/rss/", "news"),
    ("https://www.petfoodindustry.com/rss", "news"),
    ("https://www.homeworldbusiness.com/feed/", "news"),
    ("https://www.outdoorretailer.com/feed/", "news"),
    ("https://www.twice.com/feed", "news"),
    # seller tools' research blogs
    ("https://www.junglescout.com/feed/", "news"),
    ("https://www.helium10.com/blog/feed/", "news"),
    ("https://www.sellerapp.com/blog/feed/", "news"),
    ("https://www.shopify.com/blog/feed", "news"),
    ("https://www.bigcommerce.com/blog/feed/", "news"),
    ("https://www.repricerexpress.com/feed/", "news"),
    # the stores' own newsrooms
    ("https://corporate.walmart.com/news/rss", "news"),
    ("https://www.aboutamazon.com/news/rss", "news"),
    ("https://www.ebayinc.com/stories/news/feed/", "news"),
    ("https://www.etsy.com/news/rss", "news"),
    # legacy store best-seller feeds (kept only if the store's robots.txt still lets bots read them)
    ("https://www.amazon.com/gp/rss/bestsellers/kitchen", "bestseller"),
    ("https://www.amazon.com/gp/rss/movers-and-shakers/home-garden", "mover"),
    ("https://www.amazon.com/gp/rss/new-releases/toys-and-games", "new"),
    ("https://camelcamelcamel.com/top_drops/feed?bn=&t=daily", "deal"),
]

# The MOST NOTABLE research resources (owner, 2026-12-09): the best-known, most-cited sources sellers and journalists
# rely on. Read in full EVERY run (not rotated), and a page from one of these backing a product counts double.
# robots.txt checked 2026-12-09: Marketplace Pulse, SmartScout, Exploding Topics and Jungle Scout allow bots.
NOTABLE = {
    "marketplacepulse.com": "https://www.marketplacepulse.com/articles",       # data on Amazon/Walmart/eBay/Etsy sellers
    "smartscout.com": "https://www.smartscout.com/blog",                        # Amazon + Walmart marketplace data
    "explodingtopics.com": "https://explodingtopics.com/blog/trending-products",  # products trending before they peak
    "junglescout.com": "https://www.junglescout.com/resources/articles/",       # Amazon demand data, consumer trends
    "helium10.com": "https://www.helium10.com/blog/",                           # Amazon/Walmart seller research
    "similarweb.com": "https://www.similarweb.com/blog/ecommerce/",             # traffic + retail insights
    "ecommercebytes.com": "https://www.ecommercebytes.com/",                    # the eBay / Etsy seller newsroom
    "modernretail.co": "https://www.modernretail.co/",                          # DTC brands and retail moves
    "marketplace.walmart.com": "https://marketplace.walmart.com/news/",          # Walmart's own seller news
    "trends.google.com": "https://trends.google.com/trending/rss?geo=US",       # what America searches now
}

# Pages (not feeds) worth reading in full: seller guides, trend reports and the stores' own selling resources.
# A slice is read every run (rotating), alongside what search finds; robots.txt is checked for each.
RESOURCE_PAGES = [
    "https://marketplacelearn.walmart.com/guides", "https://marketplace.walmart.com/news/",
    "https://sell.amazon.com/blog", "https://www.ebay.com/sellercenter/resources/seller-updates",
    "https://www.etsy.com/seller-handbook", "https://www.marketplacepulse.com/articles",
    "https://explodingtopics.com/blog/trending-products", "https://www.junglescout.com/resources/articles/",
    "https://www.helium10.com/blog/", "https://www.shopify.com/blog/trending-products",
    "https://www.nrf.com/research-insights", "https://www.census.gov/retail/index.html",
    "https://trends.pinterest.com/", "https://www.thinkwithgoogle.com/consumer-insights/",
    "https://www.etsy.com/trends", "https://www.ebay.com/trending",
]

# Every source the research may use, with a sample of the exact kind of URL it reads. preflight() checks each
# one BEFORE a run: only sources whose robots.txt lets bots in (and that haven't blocked us) are scanned.
SOURCES = {
    "amazon_lists": "https://www.amazon.com/gp/bestsellers/kitchen",
    "amazon_movers": "https://www.amazon.com/gp/movers-and-shakers/kitchen",
    "walmart_best": "https://www.walmart.com/shop/best-sellers",
    "walmart_search": "https://www.walmart.com/search?q=air+fryer",
    "ebay_search": "https://www.ebay.com/sch/i.html?_nkw=air+fryer",
    "etsy_search": "https://www.etsy.com/search?q=mug",
    "google": "https://www.google.com/search?q=best+sellers",
    "bing": "https://www.bing.com/search?q=best+sellers",
    "duckduckgo": "https://html.duckduckgo.com/html/?q=best+sellers",
    "mojeek": "https://www.mojeek.com/search?q=best+sellers",
}
for _u, _ in RSS:
    _n = "rss_" + up.urlparse(_u).netloc.replace("www.", "").split(".")[0] + (
        "_" + _u.split("/r/")[1].split("/")[0].lower() if "/r/" in _u else "")
    while _n in SOURCES:
        _n += "+"
    SOURCES[_n] = _u
for _nh, _u in NOTABLE.items():
    SOURCES["notable_" + _nh.split(".")[0]] = _u
for _u in RESOURCE_PAGES:
    _n = "page_" + up.urlparse(_u).netloc.replace("www.", "").split(".")[0]
    while _n in SOURCES:
        _n += "+"
    SOURCES[_n] = _u


def preflight(load=None, extra=None):
    """Scan BEFORE the scan: which sources allow bots right now. extra: useful sites found by past runs.
    -> {name: {"url", "ok", "why"}}"""
    rb = _robots()
    out = {}
    for name, url in {**SOURCES, **(extra or {})}.items():
        h = _host(url)
        if h in rb.BLOCKED:
            out[name] = {"url": url, "ok": False, "why": "showed a block page before"}
            continue
        try:
            ok = rb.allowed(url, load=load)
        except Exception:
            ok = False
        out[name] = {"url": url, "ok": ok, "why": "robots.txt allows bots" if ok else
                     ("robots.txt unreachable (retried next run)" if rb.unreachable(url) or h not in rb._cache
                       else "robots.txt says no bots")}
    return out


def source_ok(scan_map, name):
    """No map (tests / first run) = let the per-page robots check decide."""
    return True if not scan_map or name not in scan_map else scan_map[name]["ok"]


def trends(fetch=None):
    out = []
    for url, sig in RSS:
        try:
            page = _get(url, fetch)
        except Exception:
            continue
        for t in (re.findall(r"(?s)<item>.*?<title>(.*?)</title>", page) or
                  re.findall(r"(?s)<entry>.*?<title[^>]*>(.*?)</title>", page))[:40]:
            out.append({"title": _t(re.sub(r"<!\[CDATA\[|\]\]>", "", t)), "store": "all", "signal": sig, "url": url})
    return out


STORE_SOURCES = {"amazon": ["amazon_lists", "amazon_movers"], "walmart": ["walmart_best", "walmart_search"],
                 "ebay": ["ebay_search"], "etsy": ["etsy_search"]}


def collect(store, niches, fetch=None, cats=None, scan_map=None):
    """Every demand feed for one store. -> [{title, store, signal, ...}] (empty when a site blocks us).
    cats: Amazon category slugs for this run (the research teams rotate through every chosen category).
    scan_map: preflight() result; a store whose pages don't allow bots isn't touched at all."""
    if not any(source_ok(scan_map, n) for n in STORE_SOURCES.get(store, [])):
        return []
    if store == "amazon":
        return amazon(fetch, cats=cats)
    if store == "walmart":
        return walmart(niches, fetch)
    if store == "ebay":
        return ebay(niches, fetch)
    if store == "etsy":
        return etsy(niches, fetch)
    return []


def restock_leads(items, min_reviews=200, min_rating=4.0):
    """Walmart items that are OUT OF STOCK yet have many good reviews: proven demand, empty shelf."""
    return sorted(({"title": x["title"], "item_id": x.get("id"), "reviews": x["reviews"], "rating": x["rating"],
                    "price": x.get("price")}
                   for x in items if x.get("store") == "walmart" and x.get("out_of_stock")
                   and x.get("reviews", 0) >= min_reviews and x.get("rating", 0) >= min_rating),
                  key=lambda x: -x["reviews"])[:100]
