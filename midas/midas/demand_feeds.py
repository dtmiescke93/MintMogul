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

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/131.0 Safari/537.36", "Accept-Language": "en-US,en;q=0.9"}
BLOCKED = re.compile(r"captcha|robot check|are you a robot|verify you are human|unusual traffic|access denied|"
                     r"press (&amp; |and )?hold", re.I)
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
HEALTH = {}        # host -> {"fails": n, "until": ts}; loaded/saved by research_teams (setting feed_health)


class Skipped(Exception):
    pass


def _host(url):
    return up.urlparse(url).netloc.lower()


def _mark(url, blocked):
    """Owner: skip what blocks us, keep what works. A blocked site rests 6 h x times blocked in a row (max 48 h),
    then gets tried again; one good read clears it."""
    h = _host(url)
    if blocked:
        f = HEALTH.get(h, {}).get("fails", 0) + 1
        HEALTH[h] = {"fails": f, "until": time.time() + min(48, 6 * f) * 3600}
    elif h in HEALTH:
        HEALTH.pop(h, None)


def _get(url, fetch=None):
    if HEALTH.get(_host(url), {}).get("until", 0) > time.time():
        raise Skipped(_host(url))
    if fetch:
        return fetch(url)
    time.sleep(PAUSE)
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=25) as r:      # noqa: S310 fixed public store pages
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
                return out                                   # Amazon is resting: skip the rest this run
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
    _mark(url, not m)
    if not m:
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
def trends(fetch=None):
    out = []
    for url, sig in (("https://trends.google.com/trending/rss?geo=US", "trend"),
                     ("https://slickdeals.net/newsearch.php?mode=frontpage&searcharea=deals&searchin=first&rss=1",
                      "deal")):
        try:
            page = _get(url, fetch)
        except Exception:
            continue
        for t in re.findall(r"(?s)<item>.*?<title>(.*?)</title>", page)[:40]:
            out.append({"title": _t(re.sub(r"<!\[CDATA\[|\]\]>", "", t)), "store": "all", "signal": sig, "url": url})
    return out


def collect(store, niches, fetch=None, cats=None):
    """Every demand feed for one store. -> [{title, store, signal, ...}] (empty when a site blocks us).
    cats: Amazon category slugs for this run (the research teams rotate through every chosen category)."""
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
