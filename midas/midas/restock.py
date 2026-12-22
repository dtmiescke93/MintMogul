"""Restock finder: Walmart listings that are OUT OF STOCK, matched by UPC to distributor stock, offered by us.
Also in-stock TOP SELLERS (Walmart's high-demand list, or many well-rated reviews): we join the page at its current
price.
A supplier marked `list_all` (default for any supplier with "pet" in its name, e.g. Essential Pet Products) lists its whole
catalog wherever Walmart has the page, in stock or not, with the same $5 minimum and $3-under pricing.

The owner's plan (2026-12-08): find out-of-stock items on Walmart, get the same product from a US distributor at
wholesale, and put our offer on the existing Walmart page so shoppers can buy it again. 5-10 (or more) at a time.

Official data only, never scraping:
  * Supplier side: each distributor's own product feed (CSV or JSON: UPC, title, brand, wholesale cost, stock).
  * Walmart side: the affiliate Product Lookup API (walmart.io, by UPC: "Available" / "Not available", price, MSRP)
    and the seller Item Search API (is the page live at all).
  * Listing: offer setup by match (MP_ITEM_MATCH) onto the existing page + inventory from the supplier's stock.

Rules every target must pass:
  * exact same product (UPC match), supplier has >= min_stock units, supplier allows Walmart and takes returns
    (Walmart requires a returns path), brand not on the gated list, profit after Walmart's referral fee and the
    supplier's shipping >= $5, or >= $2.50 for a high-demand item the supplier has 100+ of while Walmart is
    out or nearly out (highest profit lists first), price never above the item's MSRP / Walmart
    reference price. Price (owner 2026-12-10): $2 under the competition on the page; with no competitor, $2 under
    the store's own price (Walmart's price / MSRP); less only if $2 would leave no profit.
  * Walmart only while it's switched on (sellsites); eBay and Amazon reuse the same matches once their seller
    connections are in.

    suppliers(db)        -> configured supplier feeds (owner setting `suppliers`)
    load_feed(sup, get)  -> [{upc, title, brand, cost, stock, ship, supplier}]
    evaluate(item, wal)  -> (ok, reasons, plan) for one supplier item against Walmart's status
    scan(db, ...)        -> new targets (queued), the best first
    tick(db, ...)        -> scan + list every queued target on Walmart (no cap; `restock_batch` > 0 caps)
    sync(db, ...)        -> keep listed offers' stock in line with the supplier; pull when the supplier runs low
    market(db, wm)       -> every 90 min: re-read each listed page's price; stay `undercut` ($2) under the competition
    autotune(db, wm)     -> weekly per listing, from real orders: -$1 for an unsold top seller, back up when it sells
"""
import csv
import functools
import io
import json
import threading
import re
import time

# One lock for the target list (kept in one setting): the engine, the console and the assistant can all touch it, so
# every read-modify-write holds this, and no update is lost at scale.
_LOCK = threading.RLock()


def _locked(fn):
    @functools.wraps(fn)
    def run(*a, **k):
        with _LOCK:
            return fn(*a, **k)
    return run

REFERRAL = 0.15             # Walmart's referral fee is 6-15% by category: plan with the top
MIN_PROFIT = 5.00           # every sale clears at least $5 after Walmart's fee, the item and shipping...
MIN_PROFIT_SCARCE = 2.50    # ...or $2.50 when demand is high, the supplier has plenty, and Walmart is out or nearly out
RX_ONLY = ("prescription", " rx", "antibiotic")      # illegal to sell without a pharmacy license
LARGE_STOCK = 100           # supplier units that count as "large inventory"
MIN_MARGIN = 0.0
SWEET_LO, SWEET_HI = 15.0, 50.0   # price band listed first
UNDERCUT = 2.0              # owner 2026-12-10: every listing $2 under the competition, or $2 under the store's own price
REPRICE_GAP = 86400         # anti-churn: one price change per listing per day at most
MIN_PRICE_MOVE = 1.00       # ignore competitor moves under $1
MAX_STEP = 0.15             # one change moves the price at most 15%
REPRICE_DAILY_MAX = 300     # price changes a day across the whole store
SELLING_WELL = 3            # sales in a week that earn a $1 price raise
MAX_EXTRA_CUT = 3.0         # auto-repricing never goes more than this below the starting price
MIN_REVIEWS = 200           # an in-stock page counts as a top seller with this many reviews...
MIN_RATING = 4.0            # ...at this rating or better (or it's on Walmart's own high-demand list)
MIN_STOCK = 10              # supplier units before we offer it
WALMART_MAX_LAG = 1          # handling days Walmart allows without a lag-time exemption (raise if Walmart granted one)
QUEUE_MAX = 5000            # targets kept (queued + listed)
MAX_OFFER_QTY = 10          # never show Walmart more than this (or the supplier's stock minus a buffer)
BUFFER = 3

# Brands that restrict resellers or often file IP complaints on Walmart / Amazon: skipped unless the owner has a
# brand approval (owner setting `brand_approved`).
GATED = {"apple", "nike", "adidas", "pantene", "samsung", "sony", "lego", "disney", "bose", "beats", "dyson", "yeti",
         "stanley", "under armour", "north face", "the north face", "gucci", "louis vuitton", "rolex", "pandora",
         "olaplex", "cerave", "neutrogena", "olay", "gillette", "oral-b", "crest", "colgate", "loreal", "l'oreal",
         "maybelline", "nintendo", "playstation", "xbox", "microsoft", "hp", "canon", "nikon", "gopro", "fitbit",
         "garmin", "ray-ban", "oakley", "hydro flask", "owala", "lululemon", "the ordinary", "mattel", "hasbro"}
LOOSE_REVIEWS, LOOSE_RATING = 25, 4.0   # research proof by words alone also needs this on Walmart's own page
REJECT_DAYS = 7              # a rejected item is looked up again after this (at once if a hunter proves demand)


def gated_brand(item):
    """The restricted brand this item belongs to, however it's written ("Nike, Inc.", "The LEGO Group", or no brand
    field and a title starting with the brand), or None."""
    b = re.sub(r"[^a-z0-9' -]", " ", str(item.get("brand") or "").lower()).strip()
    if b:
        return next((g for g in sorted(GATED, key=len, reverse=True) if re.search(rf"(?<!\w){re.escape(g)}(?!\w)", b)), None)
    t = str(item.get("title") or "").lower()
    return next((g for g in sorted(GATED, key=len, reverse=True) if re.match(rf"(?:genuine |new )?{re.escape(g)}(?!\w)(?! (?:slicer|corer|peeler|cider|pie|sauce|butter|tree|wood))", t)), None)


PACK_RE = re.compile(r"(?:pack of|set of|case of|box of)\s*(\d{1,3})\b|\b(\d{1,3})\s*-?\s*(?:pack|packs|pk|count|ct|pcs|pc|piece|pieces|rolls)\b", re.I)


def _packs(t):
    return {int(a or b) for a, b in PACK_RE.findall(str(t or ""))}


def same_item(ours, theirs, brand=""):
    """Is the store's page for this UPC really the distributor's item? UPCs get reused and mistyped. -> why not, or None.
    Only clear mismatches count: nothing in common at all, or two different pack sizes. Short feed names pass."""
    word = lambda t: {w for w in re.findall(r"[a-z]{3,}", str(t or "").lower()) if w not in ("the", "and", "with", "for", "inch", "pack", "set", "new")}  # noqa: E731
    a, b = word(ours), word(theirs)
    like = lambda x, y: x[:4] == y[:4] or (len(x) == 3 and y.startswith(x[:2]) and x[-1] in y)       # noqa: E731  (blk ~ black)
    if len(a) >= 3 and len(b) >= 3 and not any(like(x, y) or like(y, x) for x in a for y in b) \
            and not (brand and str(brand).lower() in str(theirs).lower()):
        return f"the page for this UPC is a different product ({str(theirs)[:60]})"
    p, q = _packs(ours), _packs(theirs)
    if p and q and not p & q:
        return f"different pack size (distributor {max(p)}, store page {max(q)})"
    return None


def sales_fit(db, item, days=60):
    """How much an item looks like what really sold lately, on any store (shared words + brand; 0 = nothing alike)."""
    now = time.time()
    try:
        mark = db.one("SELECT COUNT(*) n, MAX(id) m FROM orders")
    except Exception:  # noqa: BLE001 - no orders table yet
        return 0
    mark = (mark["n"], mark["m"])
    c = getattr(db, "_sales_fit", None)
    if not c or c[0] != mark or now - c[2] > 3600:
        names = {str(t.get("upc")): f"{t.get('title') or ''} {t.get('brand') or ''}" for t in db.get_setting("restock_targets") or []}
        words = {}
        for r in db.q("SELECT upc, title, qty FROM orders WHERE created>? AND status<>'cancelled' AND COALESCE(simulated,0)=0", (now - days * 86400,)):
            for x in set(re.findall(r"[a-z]{4,}", (names.get(str(r["upc"])) or str(r["title"] or "")).lower())):
                words[x] = words.get(x, 0) + int(r["qty"] or 1)
        db._sales_fit = c = (mark, words, now)
    hit = [c[1][x] for x in set(re.findall(r"[a-z]{4,}", f"{item.get('title') or ''} {item.get('brand') or ''}".lower())) if x in c[1]]
    return sum(hit) if len(hit) >= 2 else 0


def blocked(db, item):
    """Tobacco or firearm the owner hasn't approved by UPC -> why, else None."""
    from . import guardrails
    if str(item.get("upc")) in {str(u) for u in ((db.get_setting("restricted_approved") if db else None) or [])}:
        return None
    return guardrails.resale_block(f"{item.get('title') or ''} {item.get('walmart_title') or ''}")


FIELD_ALIASES = {
    "upc": ("upc", "upc_code", "gtin", "barcode", "ean", "UPC", "GTIN"),
    "title": ("title", "name", "product_name", "item_name", "Title", "Name", "description"),
    "description": ("long_description", "product_description", "description", "short_description", "features",
                    "Description", "Long Description"),
    "image": ("image", "image_url", "main_image", "image1", "picture", "Image", "Image URL"),
    "brand": ("brand", "manufacturer", "brand_name", "Brand", "Manufacturer"),
    "cost": ("cost", "wholesale", "wholesale_price", "price", "dropship_price", "your_price", "Cost", "Price"),
    "stock": ("stock", "qty", "quantity", "inventory", "available", "qty_available", "Stock", "Quantity"),
    "ship": ("ship", "shipping", "shipping_cost", "dropship_fee", "Shipping"),
    "msrp": ("msrp", "retail", "retail_price", "MSRP", "list_price"),
    "map": ("map", "MAP", "map_price", "min_advertised_price", "minimum_advertised_price", "umap", "UMAP"),
}


def _plain(html):
    """Walmart's own description text with its HTML tags and entities removed (words unchanged)."""
    import html as _h
    return " ".join(_h.unescape(re.sub(r"<[^>]+>", " ", str(html or ""))).split())[:4000]


def source_text(t):
    """The exact product name and description to list with: Walmart's catalog text when Walmart has the item,
    else the distributor's own. Never written or reworded by MIDAS (owner rule 2026-12-12)."""
    title = t.get("walmart_title") or t.get("title") or ""
    desc = t.get("description") or t.get("walmart_description") or title
    return title, desc


def fit_title(title, n=80):
    """Shorten a real title to a store's length limit at a word break; never adds or changes words."""
    title = " ".join(str(title).split())
    if len(title) <= n:
        return title
    cut = title[:n + 1].rsplit(" ", 1)[0].rstrip(" ,-/|(")
    return cut or title[:n]


def _f(v, d=0.0):
    try:
        return float(str(v).replace("$", "").replace(",", "").strip() or d)
    except (TypeError, ValueError):
        return d


def _pick(row, field):
    low = {str(k).strip().lower(): v for k, v in row.items()}       # column names in any case
    for k in FIELD_ALIASES[field]:
        v = low.get(k.lower())
        if v not in (None, ""):
            return v
    return None


def _check_ok(d):
    """GS1 check digit (UPC-A, EAN-13, GTIN-14): a typo'd or made-up code never matches a Walmart page."""
    body, chk = d[:-1], int(d[-1])
    total = sum(int(c) * (3 if i % 2 == 0 else 1) for i, c in enumerate(reversed(body)))
    return (10 - total % 10) % 10 == chk


def upc_norm(v):
    d = "".join(ch for ch in str(v or "") if ch.isdigit())
    if not 8 <= len(d) <= 14 or len(d.lstrip("0")) < 6 or not _check_ok(d):
        return ""
    return d.lstrip("0").zfill(12) if len(d.lstrip("0")) <= 12 else d.lstrip("0")


def suppliers(db):
    """Owner setting `suppliers`: [{name, feed_url, format: csv|json, auth_secret?, ship?, returns, marketplaces,
    min_stock?, order_email?}]. Added once the owner has an approved distributor account."""
    return [s for s in (db.get_setting("suppliers") or []) if s.get("feed_url")]


def load_feed(sup, get=None):
    """One supplier's catalog -> normalized items. `get(url, headers)` returns text (CSV) or a parsed list (JSON)."""
    from . import config
    h = {}
    if sup.get("auth_secret"):
        h["Authorization"] = f"Bearer {config.secret(sup['auth_secret'])}"
    if get is None:
        import urllib.request
        from .connectors import _ctx

        def get(url, headers):
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60, context=_ctx) as r:
                return r.read().decode("utf-8", "replace")
    raw = get(sup["feed_url"], h)
    if isinstance(raw, str) and (sup.get("format") or "csv") == "csv":
        rows = list(csv.DictReader(io.StringIO(raw)))
    else:
        rows = json.loads(raw) if isinstance(raw, str) else raw
        if isinstance(rows, dict):
            rows = rows.get("products") or rows.get("items") or rows.get("data") or []
    out = []
    for r in rows:
        upc = upc_norm(_pick(r, "upc"))
        if not upc:
            continue
        title = " ".join(str(_pick(r, "title") or "").split())
        desc = " ".join(str(_pick(r, "description") or "").split())
        out.append({"upc": upc, "title": title[:200], "brand": str(_pick(r, "brand") or ""),
                    "description": "" if desc == title else desc[:4000], "image": str(_pick(r, "image") or ""),
                    "cost": _f(_pick(r, "cost")), "stock": int(_f(_pick(r, "stock"))),
                    "ship": _f(_pick(r, "ship"), sup.get("ship", 6.0)), "msrp": _f(_pick(r, "msrp")),
                    "map": _f(_pick(r, "map")),
                    "supplier": sup["name"]})
    return out


class WalmartIO:
    """Walmart's affiliate Product Lookup API (walmart.io): stock status and price by UPC. Needs the owner's
    walmart.io consumer id + private key (Walmart Creator / affiliate approval)."""
    URL = "https://developer.api.walmart.com/api-proxy/service/affil/product/v2/items"

    def configured(self):
        from . import config
        return bool(config.secret("WALMART_IO_CONSUMER_ID") and config.secret("WALMART_IO_PRIVATE_KEY"))

    def _headers(self):
        import base64
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding
        from . import config
        cid = config.secret("WALMART_IO_CONSUMER_ID")
        ver = config.secret("WALMART_IO_KEY_VERSION") or "1"
        ts = str(int(time.time() * 1000))
        key = serialization.load_pem_private_key(config.secret("WALMART_IO_PRIVATE_KEY").replace("\\n", "\n").encode(), None)
        sig = key.sign(f"{cid}\n{ts}\n{ver}\n".encode(), padding.PKCS1v15(), hashes.SHA256())
        return {"WM_CONSUMER.ID": cid, "WM_CONSUMER.INTIMESTAMP": ts, "WM_SEC.KEY_VERSION": ver,
                "WM_SEC.AUTH_SIGNATURE": base64.b64encode(sig).decode(), "Accept": "application/json"}

    def lookup(self, upc, get=None):
        """-> {found, in_stock, price, msrp, item_id, title} for one UPC."""
        import urllib.parse
        from . import config
        from .connectors import _req
        q = {"upc": upc}
        if config.secret("WALMART_IO_PUBLISHER_ID"):
            q["publisherId"] = config.secret("WALMART_IO_PUBLISHER_ID")
        r = (get or (lambda u, h: _req("GET", u, h)))(self.URL + "?" + urllib.parse.urlencode(q), self._headers()) or {}
        items = r.get("items") or []
        if not items:
            return {"found": False}
        it = items[0]
        st = str(it.get("stock") or "").strip().lower()
        return {"found": True, "in_stock": st not in ("", "not available", "out of stock"),
                "low_stock": st in ("limited supply", "last few items", "low stock", "limited"),
                "price": _f(it.get("salePrice")), "msrp": _f(it.get("msrp")), "item_id": it.get("itemId"),
                "title": it.get("name") or "", "reviews": int(_f(it.get("numReviews"))),
                "rating": _f(it.get("customerRating")),
                "description": _plain(it.get("longDescription") or it.get("shortDescription") or ""),
                "image": it.get("largeImage") or it.get("mediumImage") or ""}


    def search(self, query, n=25, get=None):
        """Keyword search (walmart.io affiliate Search API) -> [{title, price, reviews, rating, in_stock, seller}]."""
        import urllib.parse
        from . import config
        from .connectors import _req
        q = {"query": query, "numItems": min(25, n)}
        if config.secret("WALMART_IO_PUBLISHER_ID"):
            q["publisherId"] = config.secret("WALMART_IO_PUBLISHER_ID")
        url = self.URL.rsplit("/", 1)[0] + "/search?" + urllib.parse.urlencode(q)
        r = (get or (lambda u, h: _req("GET", u, h)))(url, self._headers()) or {}
        return [{"title": it.get("name") or "", "price": _f(it.get("salePrice")), "reviews": int(_f(it.get("numReviews"))),
                 "rating": _f(it.get("customerRating")), "seller": it.get("sellerInfo") or "Walmart",
                 "in_stock": str(it.get("stock") or "").lower() not in ("", "not available", "out of stock"),
                 "upc": it.get("upc") or ""} for it in r.get("items") or []]


def high_demand(wal, hot=()):
    """In-stock pages worth joining: Walmart lists the item as a high-demand / Customer Favorite recommendation, or
    shoppers buy it a lot (many reviews, well rated). -> (bool, reason)"""
    if wal.get("upc") in hot or str(wal.get("item_id") or "") in hot:
        return True, "Walmart's high-demand list"
    if wal.get("reviews", 0) >= MIN_REVIEWS and wal.get("rating", 0) >= MIN_RATING:
        return True, f"top seller ({wal['reviews']} reviews, {wal['rating']:.1f} stars)"
    return False, f"not enough demand ({wal.get('reviews', 0)} reviews)"


def _hot_set(wm):
    """GTINs / item ids from Walmart's Assortment Growth recommendations (official high-demand list)."""
    out = set()
    try:
        for r in (wm.recommendations(limit=500) if wm and hasattr(wm, "recommendations") else []) or []:
            for k in ("gtin", "upc", "itemId", "item_id", "productId"):
                v = r.get(k) if isinstance(r, dict) else None
                if v:
                    out.add(upc_norm(v) or str(v))
    except Exception:  # noqa: BLE001
        pass
    return out


def evaluate(item, wal, db=None, sup=None, hot=()):
    """One supplier item vs Walmart's page -> (ok, reasons, plan). plan: {price, qty, profit, margin, why}."""
    from . import guardrails
    why = []
    sup = sup or {}
    brand = (item.get("brand") or "").strip().lower()
    approved = {b.lower() for b in ((db.get_setting("brand_approved") if db else None) or [])}
    if not wal.get("found"):
        why.append("not on Walmart (a new page needs full item setup; skipped here)")
    kind, reason = "restock", "Walmart page out of stock; supplier has it"
    ok_d, d_why = high_demand(dict(wal, upc=item["upc"]), hot)
    hunted = _hunt_proof(item, db)
    if not ok_d and hunted:
        ok_d, d_why = True, PROOF[hunted]
    if not ok_d and wal.get("reviews", 0) >= LOOSE_REVIEWS and wal.get("rating", 0) >= LOOSE_RATING and \
            _research_popular(item["title"], db):                 # words alone prove a type, so buyers must rate this one
        ok_d, d_why = True, PROOF.get(_proof(item["title"], db), "research: popular, high-demand product")
    scarce = wal.get("found") and (not wal.get("in_stock") or wal.get("low_stock"))
    min_profit = MIN_PROFIT_SCARCE if (ok_d and scarce and item["stock"] >= LARGE_STOCK) else MIN_PROFIT
    if wal.get("found") and not ok_d:                    # owner: only popular, high-demand products, everywhere
        why.append(f"not a popular high-demand product ({d_why})")
    if wal.get("found") and wal.get("in_stock"):
        kind, reason = "topseller", f"in stock but high demand: {d_why}"
    elif ok_d:
        reason = f"Walmart page out of stock, high demand ({d_why}); supplier has it"
    from . import stock as _stock
    if item["stock"] < _stock.min_for(sup):
        why.append(f"supplier has only {item['stock']} units")
    if "walmart" not in [m.lower() for m in sup.get("marketplaces", ["walmart"])]:
        why.append("supplier doesn't allow Walmart")
    if not sup.get("returns", False):
        why.append("supplier doesn't take returns (Walmart needs a returns path)")
    hd = sup.get("handling_days")
    if hd in (None, ""):
        why.append("supplier's handling days not set (needed for the store's ship-by promise)")
    elif int(hd) > WALMART_MAX_LAG:
        why.append(f"supplier needs {hd} handling days; Walmart allows {WALMART_MAX_LAG} without a lag-time exemption")
    gate = gated_brand(item)
    if gate and gate not in approved and brand not in approved:
        why.append(f"gated brand ({gate}): needs brand approval")
    if not item.get("cost") or item["cost"] <= 0:
        why.append("no wholesale cost in the distributor's feed (would sell at a loss)")
    wrong = same_item(item["title"], wal.get("title"), item.get("brand")) if wal.get("title") else None
    if wrong:
        why.append(wrong)
    stop = blocked(db, dict(item, walmart_title=wal.get("title")))
    if stop:
        why.append(stop)
    if any(w in item["title"].lower() for w in RX_ONLY):
        why.append("restricted (prescription medicine: needs a pharmacy license)")
    ok_g, g_why = guardrails.check_product(item["title"], "", avenue="walmart_gap")
    if not ok_g:
        why.append(f"not allowed: {g_why}")
    ref = max(wal.get("price") or 0, 0) or item.get("msrp") or 0
    ceiling = min(x for x in (wal.get("msrp"), item.get("msrp"), ref) if x) if any((wal.get("msrp"), item.get("msrp"), ref)) else 0
    if not ceiling:
        why.append("no reference price (Walmart or MSRP)")
        return False, why, None
    # Owner 2026-12-10: `undercut` dollars (default $2) under the competition's price; out of stock (no competitor)
    # $2 under the store's own price (Walmart's price / MSRP). Never above that, and less of a cut only when $2 would
    # leave no profit (matching the price at worst).
    cur = min(ceiling, wal.get("price") or ceiling) if kind == "topseller" else ceiling
    cut = float((db.get_setting("undercut") if db else None) or UNDERCUT)
    floor = floor_for(item["cost"], item["ship"], min_profit, item.get("map"))   # keeps the minimum and the MAP
    price = round(max(cur - cut, min(cur, floor)), 2)
    if item.get("map") and price < item["map"]:
        price = round(item["map"], 2)          # never advertised under the brand's minimum advertised price
    profit = round(price * (1 - REFERRAL) - item["cost"] - item["ship"], 2)
    margin = round(profit / price, 3) if price else 0
    if profit < min_profit or margin < MIN_MARGIN:
        why.append(f"profit ${profit:.2f} under the ${min_profit:.2f} minimum")
    note = guardrails.resale_note(item["title"])
    if note:
        reason += f"; heads-up: {note}"
    qty = max(0, min(MAX_OFFER_QTY, item["stock"] - BUFFER))
    floor = floor_for(item["cost"], item["ship"], min_profit, item.get("map"))
    plan = {"price": price, "qty": qty, "profit": profit, "margin": margin, "ceiling": round(ceiling, 2),
            "floor": floor, "min_profit": min_profit, "start_price": price, "cost": item["cost"], "ship": item["ship"],
            "msrp_cap": min([x for x in (wal.get("msrp"), item.get("msrp")) if x] or [0]) or None,
            "comp": (wal.get("price") or None) if kind == "topseller" else None, "bump": 0.0,
            "kind": kind, "why": reason, "walmart_pick": d_why == "Walmart's high-demand list",
            "research_pick": _research_hit(item["title"], db),
            "sweet_spot": SWEET_LO <= price <= SWEET_HI}
    return not why, why, plan


def _research_popular(title, db):
    try:
        from . import research_teams
        return research_teams.popular(title, db) if db else False
    except Exception:
        return False


PROOF = {"ad_spy": "competitors keep advertising it (ad spy: long-running ads, many versions)",
         "reddit_buyers": "people keep asking to buy it on Reddit",
         "walmart_oos": "out of stock on Walmart with many good reviews"}


def _hunt_proof(item, db):
    """'ad_spy' / 'reddit_buyers' when a hunter proved demand for this exact UPC (never by loose words)."""
    try:
        from . import ad_spy
        p = ad_spy.proven(db, item.get("upc")) if db else None
        return p if p in PROOF else None
    except Exception:
        return None


def _proof(title, db):
    try:
        from . import research_teams
        return research_teams.proof(title, db) if db else None
    except Exception:
        return None


def _research_hit(title, db):
    try:
        from . import research_teams
        return research_teams.matches(title, db) if db else False
    except Exception:
        return False


def handling(db, t):
    """Business days from order to carrier for this item: its distributor's handling days (2 if unknown)."""
    sup = {x["name"]: x for x in db.get_setting("suppliers") or []}.get(t.get("supplier") or "", {})
    try:
        return int(sup.get("handling_days") if sup.get("handling_days") not in (None, "") else 2)
    except (TypeError, ValueError):
        return 2


def floor_for(cost, ship, min_profit, map_price=0):
    """Lowest price allowed: keeps the minimum profit after the store's fee, and never under the brand's MAP."""
    f = -(-((float(cost or 0) + float(ship or 0) + float(min_profit)) / (1 - REFERRAL)) * 100 // 1) / 100
    return round(max(f, float(map_price or 0)), 2)


def _on_a_store(t):
    return t.get("status") in ("listed", "error") or bool(t.get("ebay_offer") or t.get("amazon_sku") or t.get("sku"))


def rank(t):
    """Listing order: queued first; Walmart's own high-demand picks (Assortment Growth / Customer Favorites); then
    what the research teams found selling; then the $15-$50 sweet spot (fewer price wars); then highest profit."""
    return (t.get("status") != "queued", not t.get("walmart_pick"), not t.get("research_pick"),
            not t.get("sweet_spot"), -t.get("profit", 0))


@_locked
def scan(db, feeds=None, wio=None, limit=None, wm=None):
    """Every configured supplier's catalog against Walmart: new targets, best profit first.

    Checks up to `restock_scan_limit` items a run (default 300; runs every 90 minutes, 16 runs about Walmart's
    daily lookup allowance) and stops early if Walmart says to slow down (HTTP 429)."""
    from . import sellsites
    if not sellsites.on("walmart", db):
        return {"skipped": "Walmart is on hold"}
    wio = wio or WalmartIO()
    if not wio.configured():
        return {"skipped": "needs walmart.io keys (WALMART_IO_CONSUMER_ID / WALMART_IO_PRIVATE_KEY)"}
    sups = {s["name"]: s for s in suppliers(db)}
    if feeds is None:                          # one broken feed must not stop the others
        feeds = {}
        for n, sp in sups.items():
            try:
                feeds[n] = load_feed(sp)
            except Exception as e:  # noqa: BLE001
                db.log("warn", "restock", f"{n}'s feed didn't load for the scan: {str(e)[:100]}")
    hot = _hot_set(wm)
    q = db.get_setting("restock_targets") or []
    now = time.time()
    q = [t for t in q if _on_a_store(t) or t.get("status") != "queued" or now - (t.get("ts") or 0) < 86400]   # an old price is worked out again
    seen = {t["upc"] for t in q}
    rej = {u: r for u, r in (db.get_setting("restock_rejects") or {}).items() if now - r["ts"] < REJECT_DAYS * 86400}
    proven = {u for u in rej if _hunt_proof({"upc": u}, db)}      # a hunter proved demand since: look again now
    limit = int(limit or db.get_setting("restock_scan_limit") or 300)
    checked = added = 0
    throttled = False
    for name, items in feeds.items():
        if throttled:
            break
        for it in sorted(items, key=lambda x: (x["upc"] not in proven, -sales_fit(db, x), -x["stock"])):
            if checked >= limit:
                break
            if it["upc"] in seen or it["stock"] < MIN_STOCK or (it["upc"] in rej and it["upc"] not in proven):
                continue
            checked += 1
            try:
                wal = wio.lookup(it["upc"])
            except Exception as e:  # noqa: BLE001
                if "429" in str(e):
                    throttled = True
                    db.log("info", "restock", "Walmart lookup limit reached; picking up the rest next run")
                    break
                db.log("warn", "restock", f"lookup failed for {it['upc']}: {str(e)[:120]}")
                continue
            ok, why, plan = evaluate(it, wal, db, sups.get(name, {}), hot)
            seen.add(it["upc"])
            if not ok and plan and len(why) == 1 and why[0].startswith("gated brand"):
                ok = True                       # everything else passed: it goes through store approval (approvals.py)
            if ok:
                q.append({**it, "walmart_item_id": wal.get("item_id"), "walmart_title": wal.get("title") or "",
                          "walmart_description": wal.get("description") or "",
                          "supplier_image": it.get("image") or "", "image": it.get("image") or wal.get("image") or "",
                          **plan, "status": "queued", "ts": time.time()})
                added += 1
                rej.pop(it["upc"], None)
            else:                               # remembered, so the next runs reach the rest of the catalog
                rej[it["upc"]] = {"title": it["title"][:160], "ts": now, "why": "; ".join(why)[:160],
                                  "hunt": len(why) == 1 and "not a popular" in why[0]}   # only demand was missing
    db.set_setting("restock_rejects", dict(sorted(rej.items(), key=lambda x: -x[1]["ts"])[:20000]))
    q.sort(key=rank)
    live = [t for t in q if _on_a_store(t)]     # a live listing is never dropped from tracking (its stock must follow)
    rest = [t for t in q if not _on_a_store(t)][:max(0, QUEUE_MAX - len(live))]
    db.set_setting("restock_targets", sorted(live + rest, key=rank))
    db.log("info", "restock", f"checked {checked} supplier items; {added} to list (out-of-stock pages + in-stock top sellers)")
    return {"checked": checked, "added": added}


@_locked
def tick(db, wm=None, batch=None, **kw):
    """Scan, then list every queued target on Walmart, best profit first (offer by match + stock).

    No daily cap: everything that passed the checks goes up. Owner setting `restock_batch` (> 0) caps a run."""
    from . import approvals, connectors, sellsites
    if not sellsites.on("walmart", db):
        return {"skipped": "Walmart is on hold"}
    wm = wm or connectors.get("walmart")
    if not (wm and wm.configured()):
        return {"skipped": "needs Walmart seller keys (WALMART_CLIENT_ID / WALMART_CLIENT_SECRET)"}
    res = scan(db, wm=wm, **kw)
    if "walmart" in (db.get_setting("_hold_new") or {}):
        return {**(res if isinstance(res, dict) else {}), "listed": 0,
                "held": "new Walmart listings paused: account health near Walmart's limit (self-check)"}
    batch = int(batch or db.get_setting("restock_batch") or 0)
    q = db.get_setting("restock_targets") or []
    todo = [t for t in q if t["status"] == "queued"]
    listed = []
    for t in (todo[:batch] if batch > 0 else todo):
        sku = f"rs-{t['upc']}"
        if blocked(db, t):                       # queued before the rule existed
            t["status"], t["why"] = "blocked", blocked(db, t)
            continue
        if approvals.hold(db, t, "walmart"):     # waits for Walmart's approval; the other stores aren't held up
            t["status"] = "approval"
            eb = connectors.get("ebay")
            if eb and eb.configured() and sellsites.on("ebay", db):
                approvals.hold(db, t, "ebay")    # asked together, so the owner gets one alert per brand
            continue
        try:
            r = wm.offer_match(sku, t["upc"], t["price"], t["qty"])
            if hasattr(wm, "set_inventory"):
                wm.set_inventory(sku, t["qty"])
            lag = handling(db, t)
            if hasattr(wm, "set_lag_time"):
                try:                          # the store's ship-by promise matches what the distributor can do
                    wm.set_lag_time(sku, lag)
                    t["lag"] = lag
                except Exception as e:  # noqa: BLE001
                    t["lag_error"] = str(e)[:120]
            t.update(status="listed", sku=sku, feed_id=(r or {}).get("feed_id"), listed_ts=time.time())
            listed.append(t["title"][:40])
        except Exception as e:  # noqa: BLE001
            msg = approvals.text_of(e)
            t.update(status="error", error=msg[:200])
            if approvals.is_needed(msg, getattr(e, "code", None)) and "429" not in str(e):
                approvals.request(db, "walmart", t, msg)
                t["status"] = "approval"
            if "429" in str(e):  # Walmart says slow down: the rest stay queued for the next run
                t.update(status="queued")
                break
    db.set_setting("restock_targets", q)
    approvals.flush(db)
    if listed:
        db.log("info", "restock", f"listed {len(listed)} on Walmart: {'; '.join(listed)}")
    return {**(res if isinstance(res, dict) else {}), "listed": len(listed)}


@_locked
def sync(db, wm=None, feeds=None):
    """Every few hours: our listed offers follow the supplier's stock; below the minimum they go to 0 (no oversell)."""
    from . import connectors
    wm = wm or connectors.get("walmart")
    q = db.get_setting("restock_targets") or []
    live = [t for t in q if t["status"] == "listed"]
    if not live or not (wm and wm.configured() and hasattr(wm, "set_inventory")):
        return {"synced": 0}
    from . import stock
    stock.refresh(db, feeds)                 # every distributor's feed (a failing one can't break the others)
    stock.cost_guard(db, {"walmart": wm})    # a cost rise lifts the price floor (and the price) before selling more
    st = stock._stores()
    st["walmart"] = wm
    r = stock.push(db, stores=st)            # every store: distributor stock - reserved, split, lowering first
    n = r["lowered"] + r["raised"]
    m = market(db, wm)
    tuned = autotune(db, wm)
    return {"synced": n, "repriced": m.get("repriced", 0) + tuned.get("repriced", 0)}


def _apply_price(db, wm, t, new, now, why="price"):
    """The only place prices change. Guards so Walmart never sees us churn prices:
      * at most one change per listing per day (REPRICE_GAP); competitor moves under $1 are ignored (market) and
        our own moves under 10 cents are skipped;
      * one move is at most 15% of the current price (big gaps close over several days);
      * at most REPRICE_DAILY_MAX changes a day across the whole store (owner setting `reprice_daily_max`).
    -> True if the price changed."""
    price = t["price"]
    if abs(new - price) < 0.10:
        return False
    if now - (t.get("price_change_ts") or 0) < REPRICE_GAP:
        return False
    day = time.strftime("%Y-%m-%d", time.gmtime(now))
    used = db.get_setting("reprice_day") or {}
    count = used.get("n", 0) if used.get("day") == day else 0
    if count >= int(db.get_setting("reprice_daily_max") or REPRICE_DAILY_MAX):
        return False
    step = price * MAX_STEP
    new = round(min(price + step, max(price - step, new)), 2)
    new = round(max(t.get("floor", 0), new), 2)
    if new == price:
        return False
    try:
        wm.set_price(t["sku"], new)
    except Exception as e:  # noqa: BLE001
        db.log("warn", "restock", f"price update failed for {t['sku']}: {str(e)[:120]}")
        return False
    db.set_setting("reprice_day", {"day": day, "n": count + 1})
    db.log("info", "restock", f"{why} {t['title'][:40]} ${price:.2f} -> ${new:.2f}")
    t["price"], t["price_change_ts"] = new, now
    _push_others(db, [t])                                       # the same price on eBay and Amazon
    t["profit"] = round(new * (1 - REFERRAL) - t.get("cost", 0) - t.get("ship", 0), 2)
    return True


def _push_others(db, targets):
    """Quantity + price of these Walmart offers, copied to their eBay and Amazon twins (batched)."""
    if not targets:
        return
    from . import connectors, stock
    eb, am = connectors.get("ebay"), connectors.get("amazon_sp")
    stock.ensure(db)
    planned = {(r["upc"], r["channel"]): r["qty"] for r in db.q("SELECT upc, channel, qty FROM store_qty WHERE qty IS NOT NULL")}
    q = lambda t, ch: int(planned.get((str(t["upc"]), ch)) or 0)   # each store's own share (stock.py), never Walmart's
    try:
        rows = [{"sku": t["sku"], "offer_id": t["ebay_offer"], "quantity": q(t, "ebay"), "price": t["price"]} for t in targets if t.get("ebay_offer")]
        if rows and eb and eb.configured():
            eb.set_quantities(rows)
    except Exception as e:  # noqa: BLE001
        db.log("warn", "restock", f"eBay stock/price update failed: {str(e)[:120]}")
    for t in targets:
        if t.get("amazon_sku") and am and am.configured():
            try:
                am.set_quantity(t["amazon_sku"], q(t, "amazon"), t["price"], lead_days=handling(db, t))
            except Exception as e:  # noqa: BLE001
                db.log("warn", "restock", f"Amazon stock/price update failed for {t['sku']}: {str(e)[:100]}")


@_locked
def verify(db, wm=None):
    """Walmart takes offers through a feed that can still fail after we sent it (wrong UPC, brand rules...).
    Each new offer's feed is checked: it stays listed only once Walmart accepted it; a rejection says why."""
    from . import approvals, connectors
    wm = wm or connectors.get("walmart")
    q = db.get_setting("restock_targets") or []
    todo = [t for t in q if t.get("status") == "listed" and t.get("feed_id") and not t.get("feed_ok")][:50]
    if not todo or not (wm and wm.configured() and hasattr(wm, "feed_status")):
        return {"checked": 0}
    ok = bad = 0
    for t in todo:
        try:
            r = wm.feed_status(t["feed_id"])
        except Exception as e:  # noqa: BLE001
            db.log("warn", "restock", f"feed check {t['feed_id']}: {str(e)[:100]}")
            continue
        st = str(r.get("feedStatus") or "").upper()
        if st in ("RECEIVED", "INPROGRESS", ""):
            continue
        errs = [e for it in ((r.get("itemDetails") or {}).get("itemIngestionStatus") or []) for e in
                ((it.get("ingestionErrors") or {}).get("ingestionError") or [])]
        if st == "PROCESSED" and not errs and int(r.get("itemsFailed") or 0) == 0:
            t["feed_ok"] = True
            ok += 1
        else:
            msg = "; ".join(str(e.get("description") or e)[:200] for e in errs[:3]) or st
            t.update(status="error", error="Walmart rejected the offer: " + msg[:240])
            if approvals.is_needed(msg):          # a rule he can get approval for, not a mistake in the offer
                approvals.request(db, "walmart", t, msg)
                t["status"] = "approval"
            bad += 1
    db.set_setting("restock_targets", q)
    approvals.flush(db)
    if ok or bad:
        db.log("info" if not bad else "warn", "restock", f"Walmart accepted {ok} offer{'s' if ok != 1 else ''}" + (f", rejected {bad}" if bad else ""))
    return {"accepted": ok, "rejected": bad}


LIVE_EVERY = 6 * 3600


def confirm_live(db, stores=None, force=False, limit=60):
    """Accepted isn't live: a store can take an offer and then not show it (missing data, a rule, an account limit).
    Every listed offer is read back from Walmart and Amazon until it's live, then daily; a problem is told once, and an
    approval rule becomes an approval request. (eBay publishes at once or refuses, so its answer is already final.)"""
    from . import approvals, connectors, stock
    from .doctor import _task
    now, found = time.time(), {}
    todo = []
    for t in sorted(db.get_setting("restock_targets") or [], key=lambda t: t.get("live_ts") or 0):
        lv = t.get("live") or {}
        chans = [c for c in stock._channels(t) if c != "ebay"]
        wait = 86400 if chans and all(lv.get(c) == "ok" for c in chans) else LIVE_EVERY
        if chans and (force or now - (t.get("live_ts") or 0) > wait) and now - (t.get("listed_ts") or 0) > (0 if stores or force else 3600):
            todo.append((t, chans))
    for t, chans in todo[:limit]:
        for ch in chans:
            c = (stores or {}).get(ch) or connectors.get({"walmart": "walmart", "amazon": "amazon_sp"}[ch])
            if not (c and c.configured() and hasattr(c, "live_state")):
                continue
            try:
                st, why = c.live_state(t.get("sku") or f"rs-{t['upc']}")
            except Exception as e:  # noqa: BLE001
                db.log("info", "restock", f"live check of {t['title'][:40]} on {ch}: {str(e)[:120]}")
                continue
            found.setdefault(str(t["upc"]), {})[ch] = "ok" if st == "ok" else (why or st)[:200]
            if st == "problem":
                if approvals.is_needed(why):
                    approvals.request(db, ch, t, why)
                else:
                    _task(db, f"live:{ch}:{t['upc']}", f"{approvals.LABEL[ch]} accepted {t['title'][:45]} but isn't showing it: {why[:80]}", "listing")
    if found:
        def put(ts):
            for t in ts:
                if str(t.get("upc")) in found:
                    t["live"] = {**(t.get("live") or {}), **found[str(t["upc"])]}
                    t["live_ts"] = now
        stock.with_targets(db, put)
        approvals.flush(db)
    return {"checked": len(found), "problems": sum(1 for v in found.values() for x in v.values() if x != "ok")}


def _share(db, t, new):
    """What a store that's about to list this item may show: its part of the split, never the whole stock."""
    from . import stock
    chans = list(dict.fromkeys(stock._channels(t) + [new]))
    return stock.shares(db, t["upc"], chans)[0].get(new, 0)     # 0 where no distributor allows that store


def _asin(am, t):
    try:
        return am.asin_for_upc(t["upc"], t.get("title") or "")
    except TypeError:
        return am.asin_for_upc(t["upc"])


@_locked
def cross_list(db, limit=50, eb=None, am=None):
    """Accepted Walmart matches also go on eBay and Amazon (same SKU rs-<UPC>, same price, same stock).
    So do items waiting for Walmart's approval: one store's rule never holds up the others."""
    from . import approvals, connectors, sellsites
    eb = eb or connectors.get("ebay")
    am = am or connectors.get("amazon_sp")
    q = db.get_setting("restock_targets") or []
    done = {"ebay": 0, "amazon": 0}
    now = time.time()

    def _due(t, ch):          # a failed try is retried every 6 hours, 5 tries at most, then it waits for the owner
        return not t.get(f"{ch}_error") or (t.get(f"{ch}_tries", 0) < 5 and now - t.get(f"{ch}_err_ts", 0) > 6 * 3600)

    def _fail(t, ch, msg):
        text = approvals.text_of(msg)
        if isinstance(msg, Exception) and approvals.is_needed(text, getattr(msg, "code", None)):
            approvals.request(db, ch, t, text)
        msg = text
        t.update({f"{ch}_error": str(msg)[:160], f"{ch}_err_ts": now, f"{ch}_tries": t.get(f"{ch}_tries", 0) + 1})

    def _amazon_limits(t, asin):
        """Amazon's own answer on whether we may list this item (its restrictions check). -> True when it may not."""
        lim = am.restrictions(asin) if hasattr(am, "restrictions") else []
        if lim:
            need = next((x for x in lim if x.get("code") == "APPROVAL_REQUIRED"), None)
            x = need or lim[0]
            approvals.request(db, "amazon", t, x.get("message") or x.get("code") or "restricted", x.get("link") or "", refused=not need)
        return bool(lim)

    for t in [t for t in q if (t.get("status") == "listed" and t.get("feed_ok") or t.get("status") == "approval") and t.get("qty", 0) > 0
              and not blocked(db, t)][:limit]:
        t.setdefault("sku", f"rs-{t['upc']}")
        if not t.get("ebay_offer") and _share(db, t, "ebay") <= 0 and not t.get("amazon_sku") and _share(db, t, "amazon") <= 0:
            continue                         # too little stock to split onto another store
        held = db.get_setting("_hold_new") or {}
        if eb and eb.configured() and sellsites.on("ebay", db) and not t.get("ebay_offer") and _due(t, "ebay") \
                and "ebay" not in held and not approvals.hold(db, t, "ebay") \
                and _share(db, t, "ebay") > 0:          # never list where the distributor doesn't allow it or can't cover
            ti, de = source_text(t)
            if not ti:
                _fail(t, "ebay", "no product name from Walmart or the distributor; not listed")
            else:
                try:
                    sup = {x["name"]: x for x in db.get_setting("suppliers") or []}.get(t.get("supplier") or "", {})
                    loc = eb.ensure_location(sup) if hasattr(eb, "ensure_location") else None
                    if hasattr(eb, "ensure_location") and not loc:
                        raise RuntimeError("add the distributor's ships-from city, state and ZIP (eBay's item location rule)")
                    pol = eb.policy_for_handling(handling(db, t)) if hasattr(eb, "policy_for_handling") else None
                    r = eb.list_by_upc(t["sku"], t["upc"], fit_title(ti), t["price"], _share(db, t, "ebay"),
                                       t.get("supplier_image") or None, de, location_key=loc, fulfillment_policy=pol,
                                       brand=t.get("brand") or "")
                    t.update(ebay_offer=r["offer_id"], ebay_listing=r.get("listing_id"), ebay_error=None)
                    done["ebay"] += 1
                except Exception as e:  # noqa: BLE001
                    _fail(t, "ebay", e)
        if am and am.configured() and sellsites.on("amazon", db) and not t.get("amazon_sku") and _due(t, "amazon") \
                and "amazon" not in held and not (approvals.hold(db, t, "amazon") and now - t.get("amazon_ask_ts", 0) < 86400) \
                and _share(db, t, "amazon") > 0:
            try:          # offer on Amazon's existing page: Amazon's own title and description, nothing written by us
                asin = _asin(am, t)
                if not asin:
                    _fail(t, "amazon", "no matching Amazon page for this UPC")
                elif _amazon_limits(t, asin):         # asked again once a day: the day Amazon opens it up, it lists
                    t["amazon_ask_ts"] = now
                else:
                    approvals.cleared(db, "amazon", t)
                    r = am.create_offer(t["sku"], asin, t["price"], _share(db, t, "amazon"), lead_days=handling(db, t)) or {}
                    if str(r.get("status") or "").upper() == "INVALID":     # refused: never counted as listed
                        raise RuntimeError("Amazon refused the offer: " + ("; ".join(
                            str(i.get("message")) for i in r.get("issues") or [] if i.get("severity") == "ERROR")[:300] or "no reason given"))
                    t.update(amazon_sku=t["sku"], asin=asin, amazon_error=None)
                    done["amazon"] += 1
            except Exception as e:  # noqa: BLE001
                _fail(t, "amazon", e)
    db.set_setting("restock_targets", q)
    approvals.flush(db)
    if done["ebay"] or done["amazon"]:
        from . import stock
        stock.push(db, upcs=[t["upc"] for t in q if t.get("ebay_offer") or t.get("amazon_sku")])   # re-split
        db.log("info", "restock", f"cross-listed: {done['ebay']} on eBay, {done['amazon']} on Amazon")
    return done


def _cut(db):
    return float((db.get_setting("undercut") if db else None) or UNDERCUT)


def price_for(t, cut=UNDERCUT):
    """A listing's price from the market + its own sales history (bump):
    competitor on the page -> their price - cut; no competitor -> the store's price (Walmart's / MSRP) - cut.
    Sales tuning can only go lower (never above the $2-under price, owner 2026-12-10); never below the profit floor."""
    cap = t.get("msrp_cap") or float("inf")
    comp = t.get("comp")
    ceiling = min(cap, comp) if comp else min(cap, t.get("ceiling") or t["price"])
    bump = max(-MAX_EXTRA_CUT, min(0.0, t.get("bump", 0.0)))
    base = ceiling - cut
    return round(max(t.get("floor", 0), min(ceiling, base + bump)), 2)


@_locked
def market(db, wm, wio=None, limit=None, now=None):
    """Every 90 min: re-read each listed page's price from Walmart (oldest-checked first) so prices follow the market.
    A price that isn't ours is the competition: we go `undercut` under it, climbing when they raise and following when
    they drop (never under our minimum). When the shown price is ours we're the cheapest and can't see sellers above
    us, so the last competitor price stands and weekly sales raises (autotune) do the climbing."""
    now = now or time.time()
    wio = wio or WalmartIO()
    q = db.get_setting("restock_targets") or []
    live = sorted([t for t in q if t["status"] == "listed"], key=lambda t: t.get("market_ts", 0))
    if not live or not wio.configured() or not hasattr(wm, "set_price"):
        return {"repriced": 0}
    cut, n = _cut(db), 0
    for t in live[:int(limit or db.get_setting("restock_scan_limit") or 300)]:
        try:
            wal = wio.lookup(t["upc"])
        except Exception as e:  # noqa: BLE001
            if "429" in str(e):
                break
            continue
        t["market_ts"] = now
        shown = wal.get("price") if wal.get("found") else None
        if shown and wal.get("in_stock") and abs(shown - t["price"]) > 0.01 and \
                abs(shown - (t.get("comp") or 0)) >= MIN_PRICE_MOVE:   # competitor moves under $1 are noise
            t["comp"] = shown                     # someone else holds the page's price
            if t.get("kind") == "restock":
                t["kind"] = "topseller"           # out-of-stock page got a new seller: compete for it
        if wal.get("msrp"):
            t["msrp_cap"] = min(t.get("msrp_cap") or wal["msrp"], wal["msrp"])
        if _apply_price(db, wm, t, price_for(t, cut), now, "market price"):
            n += 1
    db.set_setting("restock_targets", q)
    return {"repriced": n}


@_locked
def autotune(db, wm, now=None):
    """The bot adjusts prices on its own, once a week per listing, from real Walmart orders:
      * selling well (>= SELLING_WELL sales that week): +$1 back up after an earlier cut, never above $2 under (owner 2026-12-10);
      * an in-stock top seller with no sales that week: -$1 to win the sale, never below the $5 / $2.50 minimum-profit floor and
        never more than MAX_EXTRA_CUT below where it started.
    Out-of-stock pages with no sales are left alone (no one is cheaper; a lower price wouldn't help)."""
    now = now or time.time()
    q = db.get_setting("restock_targets") or []
    live = [t for t in q if t["status"] == "listed"]
    if not live or not hasattr(wm, "set_price"):
        return {"repriced": 0}
    last = db.get_setting("restock_orders_ts") or (now - 7 * 86400)
    try:
        orders = wm.sales_since(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(last))) \
            if hasattr(wm, "sales_since") else []
    except Exception as e:  # noqa: BLE001
        db.log("warn", "restock", f"order read failed: {str(e)[:120]}")
        orders = []
    by_sku = {}
    for o in orders or []:
        for sku in o.get("skus") or []:
            by_sku[sku] = by_sku.get(sku, 0) + 1
    try:                                       # one price everywhere, so eBay and Amazon sales count as well
        for r in db.q("SELECT sku, COUNT(*) n FROM orders WHERE channel<>'walmart' AND created>? AND status<>'cancelled' GROUP BY sku", (last,)):
            by_sku[r["sku"]] = by_sku.get(r["sku"], 0) + int(r["n"])
    except Exception:  # noqa: BLE001 - no orders table yet
        pass
    db.set_setting("restock_orders_ts", now)
    n = 0
    for t in live:
        t["week_sales"] = t.get("week_sales", 0) + by_sku.get(t["sku"], 0)
        t["sold"] = t.get("sold", 0) + by_sku.get(t["sku"], 0)
        since = t.get("price_ts") or t.get("listed_ts") or now
        if now - since < 7 * 86400:
            continue
        price = t["price"]
        if t["week_sales"] >= SELLING_WELL:
            t["bump"] = min(_cut(db), t.get("bump", 0.0) + 1)
        elif t["week_sales"] == 0 and t.get("kind") == "topseller":
            t["bump"] = max(-MAX_EXTRA_CUT, t.get("bump", 0.0) - 1)
        new = price_for(t, _cut(db)) if "floor" in t else price
        t["price_ts"], t["week_sales"] = now, 0
        if new != price and _apply_price(db, wm, t, new, now, "repriced"):
            n += 1
    db.set_setting("restock_targets", q)
    return {"repriced": n}
