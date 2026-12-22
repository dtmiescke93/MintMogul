"""Live connectors to stores, suppliers and ad platforms.

Every connector is optional. Unconfigured ones are skipped and the engine keeps
running in simulation for that channel. Each call is wrapped by selfheal's
circuit breaker, so a failing platform can't take the system down.
"""
import json
import ssl
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import config

_ctx = ssl.create_default_context()


class Refused(RuntimeError):
    """A store answered 200/207 but refused some items: {sku: its reason}. The others went through."""
    def __init__(self, failed):
        self.failed = failed
        super().__init__("; ".join(f"{k}: {v}" for k, v in list(failed.items())[:5]))


def _with_reason(e):
    """The store's own words (in the answer's body) added to "HTTP Error 400", and still readable by the caller."""
    import io
    try:
        body = e.read() or b""
    except Exception:  # noqa: BLE001
        return e
    e.fp = e.file = io.BytesIO(body)
    e.read = e.fp.read
    if body:
        e.msg = f"{e.msg}: {' '.join(body.decode('utf-8', 'ignore').split())[:600]}"
    return e


def _req(method, url, headers=None, body=None, timeout=30, tries=4):
    """JSON request. At volume the stores throttle: HTTP 429 is retried for any method (the request was refused, not
    done), and 5xx / timeouts only for reads (a repeated write could act twice). Waits honour Retry-After."""
    import time as _t
    import urllib.error
    data = json.dumps(body).encode() if body is not None else None
    for n in range(tries):
        req = urllib.request.Request(url, data=data, method=method,
                                     headers={"Content-Type": "application/json", **(headers or {})})
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=_ctx) as r:
                txt = r.read().decode()
                return json.loads(txt) if txt else {}
        except urllib.error.HTTPError as e:
            again = e.code == 429 or (e.code >= 500 and method == "GET")
            if not again or n == tries - 1:
                raise _with_reason(e) from None
            wait = e.headers.get("Retry-After") if e.headers else None
            _t.sleep(min(30.0, float(wait)) if wait and str(wait).replace(".", "").isdigit() else 2 ** n)
        except (urllib.error.URLError, TimeoutError):
            if method != "GET" or n == tries - 1:
                raise
            _t.sleep(2 ** n)


class Connector:
    name = "base"
    kind = "store"
    keys = []

    def configured(self):
        return all(config.secret(k) for k in self.keys)

    def info(self):
        return {"name": self.name, "kind": self.kind, "configured": self.configured(), "keys": self.keys}


# ---------------------------------------------------------------- stores ----
class Shopify(Connector):
    name, kind, keys = "shopify", "store", ["SHOPIFY_STORE", "SHOPIFY_TOKEN"]

    def _gql(self, query, variables=None):
        store = config.secret("SHOPIFY_STORE").replace("https://", "").rstrip("/")
        return _req("POST", f"https://{store}/admin/api/2025-01/graphql.json",
                    {"X-Shopify-Access-Token": config.secret("SHOPIFY_TOKEN")},
                    {"query": query, "variables": variables or {}})

    def create_listing(self, product, listing):
        q = """mutation($input: ProductInput!){ productCreate(input:$input){ product{ id handle onlineStoreUrl } userErrors{ message } } }"""
        r = self._gql(q, {"input": {"title": listing["title"], "descriptionHtml": listing["description"],
                                    "tags": listing.get("tags", []), "status": "ACTIVE"}})
        p = r["data"]["productCreate"]["product"]
        return {"external_id": p["id"], "url": p.get("onlineStoreUrl") or f"/products/{p['handle']}"}

    def sales_since(self, iso_ts):
        q = """query($q:String){ orders(first:100, query:$q){ nodes{ id sourceName totalPriceSet{ shopMoney{ amount } }
               lineItems(first:10){ nodes{ title quantity } } } } }"""
        r = self._gql(q, {"q": f"created_at:>{iso_ts}"})
        return r["data"]["orders"]["nodes"]


class Gumroad(Connector):
    name, kind, keys = "gumroad", "store", ["GUMROAD_TOKEN"]

    def sales_since(self, date_ymd, max_pages=30, get=None):
        """Every sale after date_ymd. Gumroad answers 10 per page; follow next_page_key so none are missed."""
        t = config.secret("GUMROAD_TOKEN")
        get = get or (lambda url: _req("GET", url))
        out, key = [], None
        for _ in range(max_pages):
            url = f"https://api.gumroad.com/v2/sales?access_token={t}&after={date_ymd}" + (f"&page_key={key}" if key else "")
            r = get(url) or {}
            out += r.get("sales", []) or []
            key = r.get("next_page_key")
            if not key:
                break
        return out

    def create_listing(self, product, listing):
        # Gumroad's public API doesn't allow creating products; the engine packages the
        # file + copy and puts it in the Launch Queue for a 30-second manual publish.
        return {"external_id": None, "url": None, "manual": True}


def _multipart(url, headers, fields, files, method="POST", timeout=120):
    """files: {field: (filename, bytes, content_type)}"""
    import uuid
    b = uuid.uuid4().hex
    parts = []
    for k, v in fields.items():
        parts.append(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    for k, (fn, data, ct) in files.items():
        parts.append(f'--{b}\r\nContent-Disposition: form-data; name="{k}"; filename="{fn}"\r\nContent-Type: {ct}\r\n\r\n'.encode()
                     + data + b"\r\n")
    body = b"".join(parts) + f"--{b}--\r\n".encode()
    req = urllib.request.Request(url, data=body, method=method,
                                 headers={**headers, "Content-Type": f"multipart/form-data; boundary={b}"})
    with urllib.request.urlopen(req, timeout=timeout, context=_ctx) as r:
        txt = r.read().decode()
        return json.loads(txt) if txt else {}


def _form(method, url, headers, fields, timeout=30):
    data = urllib.parse.urlencode(fields, doseq=True).encode()
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={**headers, "Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=timeout, context=_ctx) as r:
        txt = r.read().decode()
        return json.loads(txt) if txt else {}


class Etsy(Connector):
    """Etsy Open API v3: digital-download listings (files MIDAS made).
    createDraftListing -> uploadListingImage -> uploadListingFile -> type=download.
    Listings stay DRAFT (free) unless ETSY_AUTO_ACTIVATE=1, because Etsy charges a listing fee on activation."""
    name, kind, keys = "etsy", "store", ["ETSY_API_KEY", "ETSY_TOKEN", "ETSY_SHOP_ID", "ETSY_TAXONOMY_ID"]
    B = "https://api.etsy.com/v3/application"

    # Etsy Creativity Standards (Oct 2026): AI-made functional guides (recipes, patterns, instructions, how-tos) are not
    # allowed; any AI use must be disclosed in the listing.
    GUIDE_WORDS = ("recipe", "pattern", "instruction", "how to", "how-to", "tutorial", "guide", "step-by-step",
                   "step by step", "manual", "course", "lesson", "blueprint", "plans for")
    AI_NOTE = "\n\nAbout this item: it was created with the help of AI tools."

    def create_listing(self, product, listing):
        files = listing.get("files") or {}
        if product.get("avenue") != "digital_products" or not files.get("pdf"):
            return {}
        text = f"{product.get('name', '')} {listing.get('title', '')} {product.get('niche', '')}".lower()
        if any(w in text for w in self.GUIDE_WORDS):
            return {"skipped": "Etsy doesn't allow AI-made guides, recipes, patterns or instructions"}
        listing = dict(listing, description=(listing.get("description") or "")[:5000 - len(self.AI_NOTE)] + self.AI_NOTE)
        h = {"x-api-key": config.secret("ETSY_API_KEY"), "Authorization": f"Bearer {config.secret('ETSY_TOKEN')}"}
        shop = config.secret("ETSY_SHOP_ID")
        r = _form("POST", f"{self.B}/shops/{shop}/listings", h, {
            "quantity": 999, "title": listing["title"][:140], "description": listing["description"][:5000],
            "price": f"{float(product['price']):.2f}", "who_made": "i_did", "when_made": "made_to_order",
            "taxonomy_id": config.secret("ETSY_TAXONOMY_ID"), "type": "download", "is_supply": "false",
            "tags": ",".join((listing.get("tags") or [])[:13])})
        lid = r["listing_id"]
        if files.get("image"):
            _multipart(f"{self.B}/shops/{shop}/listings/{lid}/images", h, {}, {"image": ("cover.png", open(files["image"], "rb").read(), "image/png")})
        _multipart(f"{self.B}/shops/{shop}/listings/{lid}/files", h, {"name": Path(files["pdf"]).name},
                   {"file": (Path(files["pdf"]).name, open(files["pdf"], "rb").read(), "application/pdf")})
        if config.secret("ETSY_AUTO_ACTIVATE") == "1":
            _form("PATCH", f"{self.B}/shops/{shop}/listings/{lid}", h, {"state": "active"})
        return {"external_id": lid, "url": f"https://www.etsy.com/listing/{lid}",
                "manual": config.secret("ETSY_AUTO_ACTIVATE") != "1"}

    def sales_since(self, unix_ts):
        """Paid receipts since a time (Etsy v3 shop receipts). Each: receipt_id, title, amount, qty."""
        h = {"x-api-key": config.secret("ETSY_API_KEY"), "Authorization": f"Bearer {config.secret('ETSY_TOKEN')}"}
        r = _req("GET", f"https://openapi.etsy.com/v3/application/shops/{config.secret('ETSY_SHOP_ID')}/receipts"
                 f"?was_paid=true&min_created={int(unix_ts)}&limit=100", h)
        out = []
        for rc in r.get("results", []):
            tx = rc.get("transactions") or [{}]
            g = rc.get("grandtotal") or {}
            out.append({"receipt_id": rc.get("receipt_id"), "title": tx[0].get("title", ""),
                        "amount": (g.get("amount") or 0) / (g.get("divisor") or 100),
                        "qty": sum(int(t.get("quantity", 1)) for t in tx) or 1})
        return out


class Printify(Connector):
    name, kind, keys = "printify", "supplier", ["PRINTIFY_TOKEN", "PRINTIFY_SHOP_ID"]
    BLUEPRINTS = {"tee": 6, "tote": 553, "sticker": 400, "card": 1094}   # card = greeting cards, envelopes included      # overridable: PRINTIFY_BLUEPRINT_TEE etc.

    @staticmethod
    def us_provider(h, blueprint_id, fallback=None, get=None):  # noqa: D417
        """A print provider located in the US for this blueprint (the owner sources from the US). Raises when the
        blueprint has none, so nothing is ever printed abroad by default."""
        get = get or (lambda url: _req("GET", url, h))
        provs = get(f"https://api.printify.com/v1/catalog/blueprints/{blueprint_id}/print_providers.json") or []
        us = [p for p in provs if str(((p.get("location") or {}).get("country")) or "").upper() in ("US", "USA")]
        if not us:
            raise ValueError(f"no US print provider for Printify blueprint {blueprint_id}")
        ids = [p["id"] for p in us]
        return fallback if fallback in ids else ids[0]

    HELD = ("etsy", "disconnected", "")       # Etsy is on hold by the owner; a disconnected store sells nowhere

    def sell_shop(self, get):
        """The Printify store to list in: PRINTIFY_SHOP_ID if its marketplace is on, else the first store connected to
        one that is (eBay, Walmart, TikTok Shop...). None when every store is on hold or unconnected."""
        try:
            shops = get("https://api.printify.com/v1/shops.json") or []
        except Exception:  # noqa: BLE001
            return config.secret("PRINTIFY_SHOP_ID") or None
        live = [x for x in shops if str(x.get("sales_channel") or "").lower() not in self.HELD]
        ok = [str(x["id"]) for x in live]
        want = str(config.secret("PRINTIFY_SHOP_ID") or "")
        brand = [str(x["id"]) for x in live if "northvale" in str(x.get("title") or "").lower()]  # the owner's brand
        return want if want in ok else (brand or ok or [None])[0]

    def create_listing(self, product, listing, image_url=None, blueprint_id=None, provider_id=None, shop=None, get=None,
                       post=None, put=None, workdir=None):
        """Make the product in the owner's Printify shop: any product type Printify offers (podcatalog), printed in
        the US, priced to always leave a profit over Printify's cost, then published to the shop's store."""
        import base64
        import tempfile
        from . import guardrails, podcatalog
        h = {"Authorization": f"Bearer {config.secret('PRINTIFY_TOKEN')}"}
        get = get or (lambda url: _req("GET", url, h))
        post = post or (lambda url, body: _req("POST", url, h, body))
        put = put or (lambda url, body: _req("PUT", url, h, body))
        shop = shop or self.sell_shop(get)
        if not shop:
            raise ValueError("no Printify store is connected to a marketplace that's on (Etsy is on hold): in "
                             "Printify, connect a store to eBay")
        fmt = (listing.get("files") or {}).get("format")
        kind = (podcatalog.kind_of(product["name"]) or (fmt if fmt in podcatalog.KINDS else None)
                or podcatalog.kind_of(listing.get("title")) or podcatalog.GENERIC_KIND)   # the idea says what it is
        pinned_bp = config.secret(f"PRINTIFY_BLUEPRINT_{kind.upper()}")
        if blueprint_id or pinned_bp:
            blueprint_id = int(blueprint_id or pinned_bp)
            pinned = config.secret(f"PRINTIFY_PROVIDER_{kind.upper()}")
            provider_id = int(pinned) if pinned else self.us_provider(h, blueprint_id, provider_id, get=get)
        else:
            blueprint_id, provider_id, _ = podcatalog.pick(kind, get)
        local = (listing.get("files") or {}).get("merch")
        if not local and not image_url:                 # an idea with no art yet: a clean typography design
            phrase = podcatalog.phrase_for(product["name"])
            if not guardrails.check_product(phrase, "", avenue="print_on_demand")[0]:
                phrase = " ".join(product["name"].split()[:5])
            local = podcatalog.design(phrase, Path(workdir or tempfile.gettempdir()) / f"design_{product['id']}.png")
        up = ({"file_name": "design.png", "contents": base64.b64encode(open(local, "rb").read()).decode()} if local
              else {"file_name": "design.png", "url": image_url})
        img = post("https://api.printify.com/v1/uploads/images.json", up)
        variants = get(f"https://api.printify.com/v1/catalog/blueprints/{blueprint_id}/print_providers/{provider_id}/variants.json")
        vs = variants.get("variants", []) if isinstance(variants, dict) else []
        if not vs:
            raise ValueError(f"Printify has no variants for blueprint {blueprint_id}")
        pos = ((vs[0].get("placeholders") or [{}])[0].get("position")) or "front"
        vids = [v["id"] for v in vs if any(pl.get("position") == pos for pl in (v.get("placeholders") or [{"position": pos}]))][:100]
        price = float(product.get("price") or 0) or podcatalog.price_for(kind)
        body = {"title": listing["title"], "description": listing["description"], "blueprint_id": blueprint_id,
                "print_provider_id": provider_id,
                "variants": [{"id": v, "price": int(round(price * 100)), "is_enabled": True} for v in vids],
                "print_areas": [{"variant_ids": vids, "placeholders": [{"position": pos, "images": [
                    {"id": img["id"], "x": 0.5, "y": 0.5, "scale": 1, "angle": 0}]}]}]}
        p = post(f"https://api.printify.com/v1/shops/{shop}/products.json", body)
        low = [v for v in (p.get("variants") or []) if v.get("cost") and v.get("price", 0) < podcatalog.floor_price(v["cost"]) * 100]
        if low:                                         # never sell below Printify's cost plus a real profit
            fix = {v["id"]: int(round(podcatalog.floor_price(v["cost"]) * 100)) for v in low}
            put(f"https://api.printify.com/v1/shops/{shop}/products/{p['id']}.json",
                {"variants": [{"id": v["id"], "price": fix.get(v["id"], v.get("price")), "is_enabled": v.get("is_enabled", True)}
                              for v in p.get("variants") or [] if v["id"] in vids]})
        published = True
        try:
            post(f"https://api.printify.com/v1/shops/{shop}/products/{p['id']}/publish.json",
                 {"title": True, "description": True, "images": True, "variants": True, "tags": True})
        except Exception:  # noqa: BLE001  (some store types publish from Printify's own screen)
            published = False
        return {"external_id": p["id"], "url": None, "kind": kind, "blueprint_id": blueprint_id, "published": published,
                "repriced": len(low)}

    def order(self, printify_product_id, address, quantity=1, external_id=None):
        """Manual order for a sale made elsewhere (Facebook Marketplace, in person). Created as a DRAFT: the owner
        presses 'send to production' in Printify, which charges the Printify balance (the sale already paid for it)."""
        h = {"Authorization": f"Bearer {config.secret('PRINTIFY_TOKEN')}"}
        shop = config.secret("PRINTIFY_SHOP_ID")
        p = _req("GET", f"https://api.printify.com/v1/shops/{shop}/products/{printify_product_id}.json", h)
        vid = next((v["id"] for v in p.get("variants", []) if v.get("is_enabled")), None)
        body = {"external_id": external_id or f"fb-{int(__import__('time').time())}", "line_items": [
            {"product_id": printify_product_id, "variant_id": vid, "quantity": int(quantity)}],
            "shipping_method": 1, "send_shipping_notification": False, "address_to": address}
        return _req("POST", f"https://api.printify.com/v1/shops/{shop}/orders.json", h, body)


class MetaCatalog(Connector):
    """Meta Commerce Manager catalog (Graph API items_batch): products show in the Facebook & Instagram Shop and,
    once Marketplace is connected as a sales channel in Commerce Manager, on Facebook Marketplace. Since Sept 2025
    checkout happens on the seller's own page, so each item links to where it sells (eBay, Etsy, our own page)."""
    name, kind, keys = "meta_catalog", "marketplace", ["META_ACCESS_TOKEN", "META_CATALOG_ID"]

    def upsert(self, product, link, image_url, description=""):
        G = "https://graph.facebook.com/" + (config.secret("META_API_VERSION") or "v23.0")
        item = {"id": f"ml-{product['id']}", "title": product["name"][:150], "description": (description or product["name"])[:5000],
                "availability": "in stock", "condition": "new", "price": f"{float(product.get('price') or 0):.2f} USD",
                "link": link, "image_link": image_url, "brand": config.secret("STORE_BRAND") or config.secret("BRAND_NAME") or "Wigglebee"}
        data = urllib.parse.urlencode({"access_token": config.secret("META_ACCESS_TOKEN"), "item_type": "PRODUCT_ITEM",
                                       "allow_upsert": "true",
                                       "requests": json.dumps([{"method": "UPDATE", "data": item}])}).encode()
        req = urllib.request.Request(f"{G}/{config.secret('META_CATALOG_ID')}/items_batch", data=data, method="POST")
        with urllib.request.urlopen(req, timeout=30, context=_ctx) as r:
            return json.loads(r.read())


# ------------------------------------------------------------------- ads ----
class MetaAds(Connector):
    name, kind, keys = "meta_ads", "ads", ["META_ACCESS_TOKEN", "META_AD_ACCOUNT", "META_PAGE_ID"]
    G = "https://graph.facebook.com/" + (config.secret("META_API_VERSION") or "v23.0")

    def _p(self, path, params):
        params["access_token"] = config.secret("META_ACCESS_TOKEN")
        url = f"{self.G}/{path}"
        data = urllib.parse.urlencode({k: (json.dumps(v) if isinstance(v, (dict, list)) else v)
                                       for k, v in params.items()}).encode()
        req = urllib.request.Request(url, data=data, method="POST")
        with urllib.request.urlopen(req, timeout=30, context=_ctx) as r:
            return json.loads(r.read())

    def launch(self, product, creative, daily_budget, link, activate=False):
        acct = "act_" + config.secret("META_AD_ACCOUNT").replace("act_", "")
        status = "ACTIVE" if activate else "PAUSED"
        camp = self._p(f"{acct}/campaigns", {"name": f"MIDAS | {product['name'][:40]}", "objective": "OUTCOME_SALES",
                                             "status": status, "special_ad_categories": []})
        adset = self._p(f"{acct}/adsets", {
            "name": f"MIDAS test {product['id']}", "campaign_id": camp["id"], "daily_budget": int(daily_budget * 100),
            "billing_event": "IMPRESSIONS", "optimization_goal": "LINK_CLICKS", "bid_strategy": "LOWEST_COST_WITHOUT_CAP",
            "targeting": {"geo_locations": {"countries": ["US"]}, "age_min": 21}, "status": status})
        crt = self._p(f"{acct}/adcreatives", {"name": creative["headline"], "object_story_spec": {
            "page_id": config.secret("META_PAGE_ID"),
            "link_data": {"link": link, "message": creative["body"], "name": creative["headline"],
                          "picture": creative["image_url"], "call_to_action": {"type": "SHOP_NOW"}}}})
        ad = self._p(f"{acct}/ads", {"name": creative["headline"], "adset_id": adset["id"],
                                     "creative": {"creative_id": crt["id"]}, "status": status})
        return {"campaign_id": camp["id"], "adset_id": adset["id"], "ad_id": ad["id"], "status": status}

    def set_budget(self, adset_id, daily_budget):
        return self._p(adset_id, {"daily_budget": int(daily_budget * 100)})

    # ---- pooled structure used by the marketing team (adteam.py)
    def _acct(self):
        return "act_" + config.secret("META_AD_ACCOUNT").replace("act_", "")

    def upload_image(self, path):
        import base64
        with open(path, "rb") as f:
            r = self._p(f"{self._acct()}/adimages", {"bytes": base64.b64encode(f.read()).decode()})
        return next(iter(r["images"].values()))["hash"]

    def pooled_launch(self, ads, daily_budget, resolve, activate=False, objective="traffic"):
        """1 campaign (Advantage campaign budget) -> 1 broad ad set -> many ads, one shared budget."""
        status = "ACTIVE" if activate else "PAUSED"
        sales = objective == "sales" and config.secret("META_PIXEL_ID")
        camp = self._p(f"{self._acct()}/campaigns", {
            "name": "MIDAS | Wigglebee Books", "objective": "OUTCOME_SALES" if sales else "OUTCOME_TRAFFIC", "status": status,
            "special_ad_categories": [], "daily_budget": int(daily_budget * 100), "bid_strategy": "LOWEST_COST_WITHOUT_CAP"})
        adset = {"name": "MIDAS broad US 25-54", "campaign_id": camp["id"], "billing_event": "IMPRESSIONS", "status": status,
                 "optimization_goal": "OFFSITE_CONVERSIONS" if sales else "LANDING_PAGE_VIEWS",
                 "targeting": {"geo_locations": {"countries": ["US"]}, "age_min": 25, "age_max": 54,
                               "targeting_automation": {"advantage_audience": 1}}}
        if sales:
            adset["promoted_object"] = {"pixel_id": config.secret("META_PIXEL_ID"), "custom_event_type": "PURCHASE"}
        aset = self._p(f"{self._acct()}/adsets", adset)
        return {"campaign_id": camp["id"], "adset_id": aset["id"], "ad_ids": self.add_ads(aset["id"], ads, resolve, activate)}

    def add_ads(self, adset_id, ads, resolve, activate=False):
        ids = []
        for a in ads:
            path = resolve(a["image"])
            if not path:
                ids.append(None)
                continue
            crt = self._p(f"{self._acct()}/adcreatives", {"name": a["headline"], "object_story_spec": {
                "page_id": config.secret("META_PAGE_ID"),
                "link_data": {"link": a["link"], "message": a["body"], "name": a["headline"], "image_hash": self.upload_image(path),
                              "call_to_action": {"type": a.get("cta", "SHOP_NOW"), "value": {"link": a["link"]}}}}})
            ad = self._p(f"{self._acct()}/ads", {"name": f"{a['angle']} | {a['title'][:30]}", "adset_id": adset_id,
                                                 "creative": {"creative_id": crt["id"]}, "status": "ACTIVE" if activate else "PAUSED"})
            ids.append(ad["id"])
        return ids

    def set_status(self, obj_id, status):
        return self._p(obj_id, {"status": status})

    def set_campaign_budget(self, campaign_id, daily_budget):
        return self._p(campaign_id, {"daily_budget": int(daily_budget * 100)})

    def ad_insights(self, campaign_id):
        """Lifetime results per ad -> {ad_id: {spend, impressions, clicks, purchases}}."""
        t = config.secret("META_ACCESS_TOKEN")
        url = (f"{self.G}/{campaign_id}/insights?level=ad&date_preset=maximum&fields=ad_id,spend,impressions,"
               f"inline_link_clicks,frequency,actions&access_token={t}")
        out = {}
        for r in _req("GET", url).get("data", []):
            out[r["ad_id"]] = {"spend": float(r.get("spend", 0) or 0), "impressions": int(r.get("impressions", 0) or 0),
                               "frequency": float(r.get("frequency", 0) or 0),
                               "clicks": int(r.get("inline_link_clicks", 0) or 0),
                               "purchases": sum(int(float(a["value"])) for a in r.get("actions", [])
                                                if a.get("action_type") in ("purchase", "offsite_conversion.fb_pixel_purchase"))}
        return out

    def insights(self, campaign_id):
        t = config.secret("META_ACCESS_TOKEN")
        url = f"{self.G}/{campaign_id}/insights?fields=spend,impressions,clicks,actions,action_values&date_preset=today&access_token={t}"
        return _req("GET", url).get("data", [])


class TikTokAds(Connector):
    name, kind, keys = "tiktok_ads", "ads", ["TIKTOK_ACCESS_TOKEN", "TIKTOK_ADVERTISER_ID"]


class PinterestAds(Connector):
    name, kind, keys = "pinterest", "ads", ["PINTEREST_TOKEN"]


class Amazon(Connector):
    name, kind, keys = "amazon_associates", "affiliate", ["AMAZON_ASSOC_TAG"]

    def link(self, asin):
        return f"https://www.amazon.com/dp/{asin}?tag={config.secret('AMAZON_ASSOC_TAG')}"


class EBayPartner(Connector):
    """eBay Partner Network (free): commission on eBay links. midas.affiliate tags every ebay.com/itm link."""
    name, kind, keys = "ebay_partner", "affiliate", ["EBAY_CAMPAIGN_ID"]

    def link(self, item_url):
        from . import affiliate
        return affiliate.tag_url(item_url)[0]


class ClickBank(Connector):
    name, kind, keys = "clickbank", "affiliate", ["CLICKBANK_KEY"]


class CJDropship(Connector):
    name, kind, keys = "cj_dropshipping", "supplier", ["CJ_DROPSHIP_KEY"]

    def search(self, keyword):
        tok = _req("POST", "https://developers.cjdropshipping.com/api2.0/v1/authentication/getAccessToken", {},
                   {"apiKey": config.secret("CJ_DROPSHIP_KEY")})["data"]["accessToken"]
        # US warehouse stock only (countryCode=US): the owner sources from the US.
        r = _req("GET", f"https://developers.cjdropshipping.com/api2.0/v1/product/list?productNameEn={urllib.parse.quote(keyword)}&pageSize=10&countryCode=US",
                 {"CJ-Access-Token": tok})
        return r.get("data", {}).get("list", [])


# Carriers Walmart takes by name; any other goes as otherCarrier (with its tracking URL), or Walmart refuses it.
AMAZON_CARRIERS = ("UPS", "USPS", "FedEx", "DHL", "OnTrac")      # any other goes as "Other" with its name
WALMART_CARRIERS = ("UPS", "USPS", "FedEx", "DHL", "OnTrac")


class Walmart(Connector):
    """Walmart Marketplace (seller account + API keys from Seller Center > Developer Portal). No monthly fee."""
    name, kind, keys = "walmart", "marketplace", ["WALMART_CLIENT_ID", "WALMART_CLIENT_SECRET"]
    API = "https://marketplace.walmartapis.com/v3"
    _tok = (None, 0)

    def _h(self):
        import base64, time as _t, uuid
        tok, exp = Walmart._tok
        if not tok or _t.time() > exp:
            basic = base64.b64encode(f"{config.secret('WALMART_CLIENT_ID')}:{config.secret('WALMART_CLIENT_SECRET')}".encode()).decode()
            req = urllib.request.Request(self.API + "/token", data=b"grant_type=client_credentials", method="POST", headers={
                "Authorization": f"Basic {basic}", "Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json",
                "WM_SVC.NAME": "Walmart Marketplace", "WM_QOS.CORRELATION_ID": str(uuid.uuid4())})
            with urllib.request.urlopen(req, timeout=30, context=_ctx) as r:
                j = json.loads(r.read())
            tok, exp = j["access_token"], _t.time() + int(j.get("expires_in", 900)) - 60
            Walmart._tok = (tok, exp)
        return {"WM_SEC.ACCESS_TOKEN": tok, "WM_SVC.NAME": "Walmart Marketplace", "Accept": "application/json",
                "WM_QOS.CORRELATION_ID": str(uuid.uuid4())}

    def offer_match(self, sku, gtin, price, quantity=5, weight_lb=1.0):
        """Offer setup by match (feedType MP_ITEM_MATCH): sell an item Walmart already carries, by its GTIN/UPC."""
        body = {"MPItemFeedHeader": {"version": "4.2", "sellingChannel": "mpsetupbymatch", "processMode": "REPLACE",
                                     "locale": "en", "subset": "EXTERNAL"},
                "MPItem": [{"Item": {"sku": sku, "condition": "New", "price": round(float(price), 2),
                                     "productIdentifiers": {"productIdType": "GTIN", "productId": str(gtin).zfill(14)},
                                     "ShippingWeight": float(weight_lb)}}]}
        r = _req("POST", self.API + "/feeds?feedType=MP_ITEM_MATCH", self._h(), body)
        return {"feed_id": r.get("feedId"), "sku": sku, "quantity": quantity}

    def feed_status(self, feed_id):
        return _req("GET", self.API + f"/feeds/{feed_id}?includeDetails=true", self._h())

    def live_state(self, sku):
        """Is the accepted offer really on the site? -> ("ok" | "wait" | "problem", why). Processed isn't published."""
        r = _req("GET", self.API + f"/items/{urllib.parse.quote(str(sku), safe='')}", self._h()) or {}
        it = r.get("ItemResponse") or {}
        it = (it[0] if it else {}) if isinstance(it, list) else it
        st = str(it.get("publishedStatus") or "").upper()
        why = it.get("unpublishedReasons") or {}
        why = why.get("reason") if isinstance(why, dict) else why
        why = "; ".join(map(str, why)) if isinstance(why, list) else str(why or "")
        if st == "PUBLISHED":
            return "ok", ""
        return ("problem", why or st.replace("_", " ").lower()) if st in ("UNPUBLISHED", "SYSTEM_PROBLEM", "SYSTEM_ERROR") else ("wait", st.lower())

    def set_inventory(self, sku, quantity):
        """How many we can sell right now (the supplier's stock, minus a buffer). 0 = not buyable."""
        return _req("PUT", self.API + f"/inventory?sku={urllib.parse.quote(str(sku))}", self._h(),
                    {"sku": str(sku), "quantity": {"unit": "EACH", "amount": int(quantity)}})

    def set_lag_time(self, sku, days):
        """Fulfillment lag time for one item (bulk lag time feed): the days the distributor needs to hand it to the
        carrier, so Walmart's ship-by and delivery promise are ones we can keep."""
        r = _req("POST", self.API + "/feeds?feedType=lagtime", self._h(), {
            "LagTimeHeader": {"version": "1.0"}, "lagTime": [{"sku": str(sku), "fulfillmentLagTime": int(days)}]})
        return {"feed_id": (r or {}).get("feedId")}

    def get_inventory(self, sku):
        """How many Walmart is showing buyers right now for this SKU (None if Walmart doesn't know it)."""
        r = _req("GET", self.API + f"/inventory?sku={urllib.parse.quote(str(sku))}", self._h()) or {}
        q = (r.get("quantity") or {}).get("amount")
        return None if q is None else int(q)

    def set_price(self, sku, price):
        """Change one offer's price (PUT /price)."""
        return _req("PUT", self.API + "/price", self._h(),
                    {"sku": sku, "pricing": [{"currentPriceType": "BASE",
                                              "currentPrice": {"currency": "USD", "amount": round(float(price), 2)}}]})

    def item_search(self, upc):
        """Walmart catalog by UPC: the live page, if any (Item Search returns published items only)."""
        r = _req("GET", self.API + f"/items/walmart/search?upc={urllib.parse.quote(str(upc))}", self._h())
        return (r.get("items") or [None])[0]

    def recommendations(self, limit=50):
        """Assortment Growth: Customer Favorites, new high-demand items and gaps in what's available."""
        r = _req("POST", self.API + "/growth/assortment/recommendations", self._h(),
                 {"recommendationType": "ITEM", "meta": {"limit": int(limit)}})
        return r.get("payload") or r.get("recommendations") or r.get("items") or r.get("data") or []

    def restock(self, limit=30):
        """WFS restock recommendations (our own items about to run out or out of stock)."""
        r = _req("GET", self.API + f"/wfs/recommendation/restock?limit={int(limit)}", self._h())
        return r.get("payload") or r.get("items") or r.get("data") or []

    # ---- orders (fulfillment): new orders in, acknowledge, ship with tracking, cancel a line we can't fill
    def open_orders(self, since_iso, max_pages=20):
        """Orders waiting for us (status Created/Acknowledged), every page. Each line keeps its lineNumber."""
        out, url = [], self.API + f"/orders?createdStartDate={urllib.parse.quote(since_iso)}&limit=200&productInfo=false"
        for _ in range(max_pages):
            r = _req("GET", url, self._h())
            lst = r.get("list") or {}
            for o in ((lst.get("elements") or {}).get("order")) or []:
                ship = (o.get("shippingInfo") or {})
                addr = ship.get("postalAddress") or {}
                for ln in ((o.get("orderLines") or {}).get("orderLine")) or []:
                    stl = (((ln.get("orderLineStatuses") or {}).get("orderLineStatus")) or [{}])
                    sts = [x.get("status", "") for x in stl]
                    open_q = sum(int(float(((x.get("statusQuantity") or {}).get("amount")) or 0)) for x in stl
                                 if x.get("status") in ("Created", "Acknowledged"))
                    if "Created" in sts or "Acknowledged" in sts:
                        st = "Created" if "Created" in sts else "Acknowledged"   # partly cancelled: the rest still ships
                    else:
                        st = "Cancelled" if "Cancelled" in sts else (sts[0] if sts else "")
                    if st not in ("Created", "Acknowledged", "Cancelled"):
                        continue
                    price = sum(float(c.get("chargeAmount", {}).get("amount", 0)) for c in ((ln.get("charges") or {}).get("charge") or [])
                                if c.get("chargeType") == "PRODUCT")
                    out.append({"channel": "walmart", "order_id": o.get("purchaseOrderId"), "line_id": str(ln.get("lineNumber")),
                                "sku": (ln.get("item") or {}).get("sku"), "title": (ln.get("item") or {}).get("productName", ""),
                                "qty": open_q or int(float(((ln.get("orderLineQuantity") or {}).get("amount")) or 1)), "price": price,
                                "ship_by": ship.get("estimatedShipDate"), "method": ship.get("methodCode", "Standard"),
                                "ship_to": {"name": addr.get("name"), "address1": addr.get("address1"), "address2": addr.get("address2"),
                                            "city": addr.get("city"), "state": addr.get("state"), "zip": addr.get("postalCode"),
                                            "country": addr.get("country") or "USA", "phone": ship.get("phone")},
                                "status_at_store": st, "cancelled": st == "Cancelled"})
            nxt = ((lst.get("meta") or {}).get("nextCursor"))
            if not nxt:
                break
            url = self.API + "/orders" + (nxt if nxt.startswith("?") else "?" + nxt)
        return out

    def acknowledge(self, po):
        return _req("POST", self.API + f"/orders/{urllib.parse.quote(str(po))}/acknowledge", self._h(), {})

    def ship(self, po, line_ids, carrier, tracking, method="Standard", url=None, qty_by_line=None):
        lines = [{"lineNumber": str(n), "orderLineStatuses": {"orderLineStatus": [{"status": "Shipped",
                  "statusQuantity": {"unitOfMeasurement": "EACH", "amount": str(int((qty_by_line or {}).get(n, 1)))},
                  "trackingInfo": {"shipDateTime": int(__import__("time").time() * 1000), "methodCode": method,
                                   "carrierName": ({"carrier": carrier} if carrier in WALMART_CARRIERS
                                                   else {"otherCarrier": carrier}), "trackingNumber": tracking,
                                   **({"trackingURL": url} if url else {})}}]}} for n in line_ids]
        return _req("POST", self.API + f"/orders/{urllib.parse.quote(str(po))}/shipping", self._h(),
                    {"orderShipment": {"orderLines": {"orderLine": lines}}})

    def cancel(self, po, line_ids, reason="SELLER_CANCEL_OUT_OF_STOCK", qty_by_line=None):
        lines = [{"lineNumber": str(n), "orderLineStatuses": {"orderLineStatus": [{"status": "Cancelled",
                  "cancellationReason": reason, "statusQuantity": {"unitOfMeasurement": "EACH",
                  "amount": str(int((qty_by_line or {}).get(n, 1)))}}]}} for n in line_ids]
        return _req("POST", self.API + f"/orders/{urllib.parse.quote(str(po))}/cancel", self._h(),
                    {"orderCancellation": {"orderLines": {"orderLine": lines}}})

    def sales_since(self, iso_ts, max_pages=50):
        """Every order since then, every page (200 a page), so nothing is missed at high volume."""
        orders, url = [], self.API + f"/orders?createdStartDate={urllib.parse.quote(iso_ts)}&limit=200"
        for _ in range(max_pages):
            r = _req("GET", url, self._h())
            lst = r.get("list") or {}
            orders += ((lst.get("elements") or {}).get("order")) or []
            nxt = (lst.get("meta") or {}).get("nextCursor")
            if not nxt:
                break
            url = self.API + "/orders" + (nxt if nxt.startswith("?") else "?" + nxt)
        out = []
        for o in orders:
            lines = [l for l in ((o.get("orderLines") or {}).get("orderLine")) or []      # cancelled lines aren't sales
                     if "Cancelled" not in [x.get("status") for x in ((l.get("orderLineStatuses") or {}).get("orderLineStatus") or [])]]
            if not lines:
                continue
            amt = sum(float(c.get("chargeAmount", {}).get("amount", 0)) for l in lines
                      for c in ((l.get("charges") or {}).get("charge") or []) if c.get("chargeType") == "PRODUCT")
            title = (lines[0].get("item") or {}).get("productName", "") if lines else ""
            skus = [(l.get("item") or {}).get("sku") for l in lines if (l.get("item") or {}).get("sku")]
            units = sum(int(float(((l.get("orderLineQuantity") or {}).get("amount")) or 1)) for l in lines)
            per = {str(l.get("lineNumber")): sum(float(c.get("chargeAmount", {}).get("amount", 0))
                                                   for c in ((l.get("charges") or {}).get("charge") or [])
                                                   if c.get("chargeType") == "PRODUCT") for l in lines}
            back = sum(abs(float(((c.get("charge") or {}).get("chargeAmount") or {}).get("amount") or 0)) for l in lines
                       for c in (((l.get("refund") or {}).get("refundCharges") or {}).get("refundCharge") or [])
                       if (c.get("charge") or {}).get("chargeType") == "PRODUCT")
            out.append({"id": o.get("purchaseOrderId"), "title": title, "amount": amt, "qty": units or 1, **({"refunded": back} if back else {}),
                        "skus": skus, "lines": per})
        return out


def _form_token(url, basic_id, basic_secret, form):
    """OAuth token request with a form body (eBay, Amazon LWA)."""
    import base64
    data = urllib.parse.urlencode(form).encode()
    h = {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"}
    if basic_id:
        h["Authorization"] = "Basic " + base64.b64encode(f"{basic_id}:{basic_secret}".encode()).decode()
    with urllib.request.urlopen(urllib.request.Request(url, data=data, method="POST", headers=h), timeout=30, context=_ctx) as r:
        return json.loads(r.read())


class EBay(Connector):
    """eBay Sell APIs (free): Inventory API lists, Fulfillment API reads orders. Business policies are set once in
    Seller Hub; their ids go in EBAY_*_POLICY, the ship-from location key in EBAY_LOCATION_KEY."""
    name, kind, keys = "ebay", "marketplace", ["EBAY_CLIENT_ID", "EBAY_CLIENT_SECRET", "EBAY_REFRESH_TOKEN",
                                               "EBAY_FULFILLMENT_POLICY", "EBAY_PAYMENT_POLICY", "EBAY_RETURN_POLICY",
                                               "EBAY_LOCATION_KEY"]
    LOGIN = ("EBAY_CLIENT_ID", "EBAY_CLIENT_SECRET", "EBAY_REFRESH_TOKEN")   # the only three the owner copies by hand
    API = "https://api.ebay.com"
    _tok = (None, 0)

    def _h(self):
        import time as _t
        tok, exp = EBay._tok
        if not tok or _t.time() > exp:
            j = _form_token(self.API + "/identity/v1/oauth2/token", config.secret("EBAY_CLIENT_ID"),
                            config.secret("EBAY_CLIENT_SECRET"),
                            {"grant_type": "refresh_token", "refresh_token": config.secret("EBAY_REFRESH_TOKEN"),
                             "scope": "https://api.ebay.com/oauth/api_scope/sell.inventory "
                                      "https://api.ebay.com/oauth/api_scope/sell.fulfillment "
                                      "https://api.ebay.com/oauth/api_scope/sell.account"})
            tok, exp = j["access_token"], _t.time() + int(j.get("expires_in", 7200)) - 60
            EBay._tok = (tok, exp)
        return {"Authorization": f"Bearer {tok}", "Content-Language": "en-US", "Accept": "application/json"}

    def _taxo(self, path):
        """eBay's category tree. It takes the app's own token, never the seller sign-in (that has only sell.* rights)."""
        from . import topsources
        return _req("GET", self.API + "/commerce/taxonomy/v1/category_tree/0/" + path,
                    {"Authorization": f"Bearer {topsources._ebay_token()}", "Accept": "application/json"}) or {}

    def _category(self, title):
        hit = (self._taxo("get_category_suggestions?q=" + urllib.parse.quote(title[:60])).get("categorySuggestions") or [{}])[0]
        return (hit.get("category") or {}).get("categoryId")

    def _aspects(self, cat, title, description, brand):
        """The item specifics eBay requires in this category, only from what the name/description says ("Black" -> Color).
        What isn't stated is "Does Not Apply" (eBay's own wording), never invented."""
        import re as _re
        cache = self.__dict__.setdefault("_aspect_cache", {})
        if cat and cat not in cache:
            try:
                cache[cat] = self._taxo(f"get_item_aspects_for_category?category_id={cat}").get("aspects") or []
            except Exception:  # noqa: BLE001
                return {"Brand": [str(brand or "Does Not Apply")[:65]]}
        out, text = {"Brand": [str(brand or "Does Not Apply")[:65]]}, f"{title} {description or ''}".lower()
        for a in cache.get(cat) or []:
            n, c = a.get("localizedAspectName"), a.get("aspectConstraint") or {}
            if not c.get("aspectRequired") or n in out:
                continue
            vals = sorted((v.get("localizedValue") or "" for v in a.get("aspectValues") or []), key=len, reverse=True)
            hit = next((v for v in vals if len(v) > 1 and _re.search(rf"(?<!\w){_re.escape(v.lower())}(?!\w)", text)), None)
            if hit:
                out[n] = [hit]
            elif c.get("aspectMode") != "SELECTION_ONLY":
                out[n] = ["Does Not Apply"]
        return out

    def _offer(self, body):
        """Create the offer, or update the one a refused try left behind (eBay keeps one offer per SKU). -> offerId"""
        h = self._h()
        try:
            return _req("POST", self.API + "/sell/inventory/v1/offer", h, body)["offerId"]
        except urllib.error.HTTPError as e:
            if e.code != 400 or "already exists" not in str(e).lower():
                raise
        got = (_req("GET", self.API + f"/sell/inventory/v1/offer?sku={urllib.parse.quote(body['sku'])}&marketplace_id=EBAY_US", h) or {}).get("offers")
        if not got:
            raise RuntimeError("eBay says the offer exists but doesn't return it")
        oid = got[0]["offerId"]
        _req("PUT", self.API + f"/sell/inventory/v1/offer/{oid}", h, {k: v for k, v in body.items() if k not in ("sku", "marketplaceId", "format")})
        return oid

    def create_listing(self, product, listing, quantity=5):
        sku = f"ml-{product['id']}"
        h = self._h()
        title = (listing.get("title") or product["name"])[:80]
        cat = self._category(title)
        imgs = [u for u in (listing.get("images") or []) if str(u).startswith("http")][:12]
        _req("PUT", self.API + f"/sell/inventory/v1/inventory_item/{sku}", h, {
            "availability": {"shipToLocationAvailability": {"quantity": int(quantity)}}, "condition": "NEW",
            "product": {"title": title, "description": listing.get("description", "")[:4000], "imageUrls": imgs,
                        "aspects": self._aspects(cat, title, listing.get("description", ""), config.secret("BRAND_NAME"))}})
        oid = self._offer({
            "sku": sku, "marketplaceId": "EBAY_US", "format": "FIXED_PRICE", "availableQuantity": int(quantity),
            "categoryId": cat, "listingDescription": listing.get("description", "")[:4000],
            "merchantLocationKey": config.secret("EBAY_LOCATION_KEY"),
            "listingPolicies": {"fulfillmentPolicyId": config.secret("EBAY_FULFILLMENT_POLICY"),
                                "paymentPolicyId": config.secret("EBAY_PAYMENT_POLICY"),
                                "returnPolicyId": config.secret("EBAY_RETURN_POLICY")},
            "pricingSummary": {"price": {"value": f"{float(product['price']):.2f}", "currency": "USD"}}})
        pub = _req("POST", self.API + f"/sell/inventory/v1/offer/{oid}/publish", h, {})
        lid = pub.get("listingId")
        return {"external_id": lid, "url": f"https://www.ebay.com/itm/{lid}" if lid else None}

    def setup(self, address=None, req=None):
        """One-time setup after the owner adds the 3 login keys: opt in to business policies, read the policy ids the
        owner made in Seller Hub, and create the ship-from location from BUSINESS_ADDRESS. Saves the ids so the
        owner never copies them. Creates no policy (shipping / returns terms are the owner's call) and lists nothing.
        Returns {"done": [...], "todo": [...]}."""
        import re as _re
        req = req or _req
        if not all(config.secret(k) for k in self.LOGIN):
            return {"done": [], "todo": ["add EBAY_CLIENT_ID, EBAY_CLIENT_SECRET, EBAY_RUNAME as GitHub secrets, then "
                                         "open /ebay/connect?key=<dashboard password> and sign in to eBay"]}
        h, done, todo, save = self._h(), [], [], {}
        acct = self.API + "/sell/account/v1"
        try:
            req("POST", acct + "/program/opt_in", h, {"programType": "SELLING_POLICY_MANAGEMENT"})
            done.append("business policies switched on")
        except Exception as e:  # noqa: BLE001 - already opted in answers with an error too
            done.append(f"business policies: {str(e)[:60]}")
        for kind, key in (("fulfillment", "EBAY_FULFILLMENT_POLICY"), ("payment", "EBAY_PAYMENT_POLICY"),
                          ("return", "EBAY_RETURN_POLICY")):
            if config.secret(key):
                continue
            try:
                lst = req("GET", acct + f"/{kind}_policy?marketplace_id=EBAY_US", h).get(f"{kind}Policies") or []
            except Exception:  # noqa: BLE001
                lst = []
            if lst:
                save[key] = lst[0].get(f"{kind}PolicyId")
                done.append(f"{kind} policy found: {lst[0].get('name', '')}")
            else:
                todo.append(f"create a {kind} policy in eBay Seller Hub > Account > Business policies")
        if not config.secret("EBAY_LOCATION_KEY"):
            addr = address or config.secret("BUSINESS_ADDRESS") or ""
            m = _re.search(r"([A-Za-z .'-]+),\s*([A-Z]{2})\s+(\d{5})", addr)
            if not m:
                todo.append("set BUSINESS_ADDRESS like '123 Main St, Mayville, WI 53050' for the ship-from location")
            else:
                key = "midas-home"
                try:
                    req("POST", self.API + f"/sell/inventory/v1/location/{key}", h, {
                        "location": {"address": {"city": m.group(1).strip().split(",")[-1].strip(),
                                                 "stateOrProvince": m.group(2), "postalCode": m.group(3),
                                                 "country": "US"}},
                        "locationTypes": ["WAREHOUSE"], "name": (config.secret("STORE_BRAND") or "MIDAS") + " ship-from", "merchantLocationStatus": "ENABLED"})
                    done.append("ship-from location created")
                except Exception as e:  # noqa: BLE001 - it may already exist
                    done.append(f"ship-from location: {str(e)[:60]}")
                save["EBAY_LOCATION_KEY"] = key
        if save:
            config.save_secrets(save)
        return {"done": done, "todo": todo, "ready": self.configured()}

    def open_orders(self, since_iso=None, max_pages=20):
        """Paid orders not shipped yet, every page."""
        out, off = [], 0
        for _ in range(max_pages):
            r = _req("GET", self.API + "/sell/fulfillment/v1/order?limit=200&offset=" + str(off) + "&filter="
                     + urllib.parse.quote("orderfulfillmentstatus:{NOT_STARTED|IN_PROGRESS}"), self._h())
            for o in r.get("orders", []):
                cst = (o.get("cancelStatus") or {}).get("cancelState")
                cancelled = cst == "CANCELED"          # finished. IN_PROGRESS is only the buyer asking: held, owner told
                asked = cst not in (None, "NONE_REQUESTED", "CANCELED")   # IN_PROGRESS (or any open request)
                if not cancelled and o.get("orderPaymentStatus") not in ("PAID", None):
                    continue                     # payment not cleared (e.g. eCheck pending, failed): never ship it
                st = ((o.get("fulfillmentStartInstructions") or [{}])[0].get("shippingStep") or {})
                to = st.get("shipTo") or {}
                ad = to.get("contactAddress") or {}
                for li in o.get("lineItems") or []:
                    if li.get("lineItemFulfillmentStatus") == "FULFILLED" and not cancelled:
                        continue                 # this line already shipped (order partly shipped)
                    out.append({"channel": "ebay", "order_id": o.get("orderId"), "line_id": li.get("lineItemId"), "cancelled": cancelled,
                                "cancel_requested": asked,
                                "sku": li.get("sku"), "title": li.get("title", ""), "qty": int(li.get("quantity", 1)),
                                "price": float((li.get("lineItemCost") or {}).get("value", 0)),
                                "ship_by": (li.get("lineItemFulfillmentInstructions") or {}).get("shipByDate"),
                                "method": st.get("shippingServiceCode") or "Standard",
                                "ship_to": {"name": to.get("fullName"), "address1": ad.get("addressLine1"), "address2": ad.get("addressLine2"),
                                            "city": ad.get("city"), "state": ad.get("stateOrProvince"), "zip": ad.get("postalCode"),
                                            "country": ad.get("countryCode") or "US", "phone": (to.get("primaryPhone") or {}).get("phoneNumber")}})
            off += 200
            if off >= int(r.get("total", 0) or 0):
                break
        return out

    def ship(self, order_id, line_ids, carrier, tracking, qty_by_line=None, **_):
        import time as _t
        return _req("POST", self.API + f"/sell/fulfillment/v1/order/{order_id}/shipping_fulfillment", self._h(), {
            "lineItems": [{"lineItemId": l, "quantity": int((qty_by_line or {}).get(l, 1))} for l in line_ids],
            "shippedDate": _t.strftime("%Y-%m-%dT%H:%M:%S.000Z", _t.gmtime()),
            "shippingCarrierCode": carrier.upper().replace(" ", "_"), "trackingNumber": tracking})

    def get_quantity(self, sku):
        """The quantity eBay has for this SKU (inventory item), None if unknown."""
        r = _req("GET", self.API + f"/sell/inventory/v1/inventory_item/{urllib.parse.quote(str(sku))}", self._h()) or {}
        q = ((r.get("availability") or {}).get("shipToLocationAvailability") or {}).get("quantity")
        return None if q is None else int(q)

    def set_quantities(self, items):
        """[{sku, offer_id?, quantity, price?}] in batches of 25 (bulk_update_price_quantity)."""
        done, failed = 0, {}
        for i in range(0, len(items), 25):
            reqs = []
            for it in items[i:i + 25]:
                r = {"sku": it["sku"], "shipToLocationAvailability": {"quantity": int(it["quantity"])}}
                if it.get("offer_id"):
                    r["offers"] = [{"offerId": it["offer_id"], "availableQuantity": int(it["quantity"]),
                                    **({"price": {"value": f"{float(it['price']):.2f}", "currency": "USD"}} if it.get("price") else {})}]
                reqs.append(r)
            r = _req("POST", self.API + "/sell/inventory/v1/bulk_update_price_quantity", self._h(), {"requests": reqs}) or {}
            for x in r.get("responses") or []:               # 200/207 even when some were refused: each has its own status
                if int(x.get("statusCode") or 200) >= 400:
                    failed[x.get("sku") or x.get("offerId")] = "; ".join(str(y.get("message")) for y in x.get("errors") or []) or "refused"
            done += len(reqs)
        if failed:
            raise Refused(failed)
        return done

    def ensure_location(self, sup):
        """eBay's item location must be where the item ships from: one inventory location per distributor warehouse
        (city, state, ZIP), made once. -> location key, or None if the distributor's ships-from isn't set."""
        city, st, z = (str(sup.get(k) or "").strip() for k in ("ship_from_city", "ship_from_state", "ship_from_zip"))
        if not (city and st and z):
            return None
        key = "nv-" + "".join(ch for ch in f"{sup.get('name', '')}-{z}".lower() if ch.isalnum() or ch == "-")[:30]
        done = getattr(self, "_locs", None) or set()
        if key not in done:
            try:
                _req("POST", self.API + f"/sell/inventory/v1/location/{key}", self._h(), {
                    "location": {"address": {"city": city, "stateOrProvince": st, "postalCode": z, "country": "US"}},
                    "locationTypes": ["WAREHOUSE"], "name": f"{sup.get('name', '')} warehouse"[:100],
                    "merchantLocationStatus": "ENABLED"})
            except Exception as e:  # noqa: BLE001
                if "409" not in str(e) and "already" not in str(e).lower():   # made before: fine
                    raise
            done.add(key)
            self._locs = done
        return key

    def policy_for_handling(self, days):
        """A shipping (fulfillment) policy whose handling time is the distributor's: the owner's base policy copied
        once per handling time. -> policy id (the base policy if it already has that handling time)."""
        base_id = config.secret("EBAY_FULFILLMENT_POLICY")
        cache = getattr(self, "_pols", None) or {}
        if days in cache:
            return cache[days]
        base = _req("GET", self.API + f"/sell/account/v1/fulfillment_policy/{base_id}", self._h()) or {}
        if int(((base.get("handlingTime") or {}).get("value")) or -1) == int(days):
            cache[days] = base_id
        else:
            name = f"MIDAS {int(days)} day handling"
            have = _req("GET", self.API + "/sell/account/v1/fulfillment_policy?marketplace_id=EBAY_US", self._h()) or {}
            hit = next((p for p in have.get("fulfillmentPolicies") or [] if p.get("name") == name), None)
            if hit:
                cache[days] = hit["fulfillmentPolicyId"]
            else:
                body = {k: v for k, v in base.items() if k not in ("fulfillmentPolicyId", "warnings")}
                body.update(name=name, handlingTime={"value": int(days), "unit": "DAY"})
                cache[days] = (_req("POST", self.API + "/sell/account/v1/fulfillment_policy", self._h(), body) or {}).get(
                    "fulfillmentPolicyId") or base_id
        self._pols = cache
        return cache[days]

    def list_by_upc(self, sku, upc, title, price, quantity, image=None, description="", location_key=None,
                    fulfillment_policy=None, brand=""):
        """A restock match on eBay: inventory item by UPC (eBay fills catalog details), offer, publish.
        image: only the distributor's own (with no image eBay's catalog photo for that UPC is used)."""
        h = self._h()
        cat = self._category(title)
        prod = {"title": title[:80], "upc": [str(upc)], "description": (description or title)[:4000],
                "aspects": self._aspects(cat, title, description, brand)}
        if image:
            prod["imageUrls"] = [image]
        _req("PUT", self.API + f"/sell/inventory/v1/inventory_item/{urllib.parse.quote(sku)}", h, {
            "availability": {"shipToLocationAvailability": {"quantity": int(quantity)}}, "condition": "NEW", "product": prod})
        oid = self._offer({
            "sku": sku, "marketplaceId": "EBAY_US", "format": "FIXED_PRICE", "availableQuantity": int(quantity), "categoryId": cat,
            "merchantLocationKey": location_key or config.secret("EBAY_LOCATION_KEY"),
            "listingPolicies": {"fulfillmentPolicyId": fulfillment_policy or config.secret("EBAY_FULFILLMENT_POLICY"),
                                "paymentPolicyId": config.secret("EBAY_PAYMENT_POLICY"), "returnPolicyId": config.secret("EBAY_RETURN_POLICY")},
            "pricingSummary": {"price": {"value": f"{float(price):.2f}", "currency": "USD"}}})
        pub = _req("POST", self.API + f"/sell/inventory/v1/offer/{oid}/publish", h, {})
        return {"offer_id": oid, "listing_id": pub.get("listingId")}

    def sales_since(self, iso_ts, max_pages=50):
        # by last change, not creation: an order paid hours later is seen when the payment clears
        orders, off = [], 0
        for _ in range(max_pages):
            r = _req("GET", self.API + f"/sell/fulfillment/v1/order?limit=200&offset={off}&filter="
                     + urllib.parse.quote(f"lastmodifieddate:[{iso_ts}..]"), self._h())
            orders += r.get("orders", [])
            off += 200
            if off >= int(r.get("total", 0) or 0):
                break
        out = []
        for o in orders:
            if o.get("orderPaymentStatus") not in ("PAID", "PARTIALLY_REFUNDED", "FULLY_REFUNDED", None) or \
                    (o.get("cancelStatus") or {}).get("cancelState") == "CANCELED":
                continue                         # unpaid or cancelled: not a sale
            li = o.get("lineItems") or [{}]
            back = sum(float((r.get("amount") or {}).get("value") or 0) for r in (o.get("paymentSummary") or {}).get("refunds") or []
                       if r.get("refundStatus") != "FAILED")
            out.append({"refunded": back, "skus": [x.get("sku") for x in li if x.get("sku")],"id": o.get("orderId"), "title": li[0].get("title", ""),
                        "amount": float((o.get("pricingSummary") or {}).get("priceSubtotal", {}).get("value", 0)),
                        "qty": sum(int(x.get("quantity", 1)) for x in li) or 1,
                        "lines": {x.get("lineItemId"): float((x.get("lineItemCost") or {}).get("value", 0))
                                  for x in li if x.get("lineItemId")}})
        return out


class AmazonSP(Connector):
    """Amazon Selling Partner API. Needs a Professional selling account ($39.99/mo), so MIDAS only uses it after
    40+ Amazon sales a month; before that, Amazon listings are prepared for the owner to post in the Seller app."""
    name, kind, keys = "amazon_sp", "marketplace", ["AMAZON_SP_CLIENT_ID", "AMAZON_SP_CLIENT_SECRET",
                                                    "AMAZON_SP_REFRESH_TOKEN", "AMAZON_SELLER_ID"]
    API = "https://sellingpartnerapi-na.amazon.com"
    MKT = "ATVPDKIKX0DER"
    _tok = (None, 0)

    def _h(self):
        import time as _t
        tok, exp = AmazonSP._tok
        if not tok or _t.time() > exp:
            j = _form_token("https://api.amazon.com/auth/o2/token", None, None, {
                "grant_type": "refresh_token", "refresh_token": config.secret("AMAZON_SP_REFRESH_TOKEN"),
                "client_id": config.secret("AMAZON_SP_CLIENT_ID"), "client_secret": config.secret("AMAZON_SP_CLIENT_SECRET")})
            tok, exp = j["access_token"], _t.time() + int(j.get("expires_in", 3600)) - 60
            AmazonSP._tok = (tok, exp)
        return {"x-amz-access-token": tok, "Accept": "application/json"}

    @staticmethod
    def _avail(quantity, lead_days=None):
        a = {"fulfillment_channel_code": "DEFAULT", "quantity": int(quantity)}
        if lead_days is not None:                   # handling time: the distributor's days to the carrier
            a["lead_time_to_ship_max_days"] = int(lead_days)
        return [a]

    def create_offer(self, sku, asin, price, quantity=5, product_type="PRODUCT", lead_days=None):
        """Sell on an existing Amazon product page (offer only, matched by ASIN)."""
        body = {"productType": product_type, "requirements": "LISTING_OFFER_ONLY", "attributes": {
            "condition_type": [{"value": "new_new", "marketplace_id": self.MKT}],
            "merchant_suggested_asin": [{"value": asin, "marketplace_id": self.MKT}],
            "purchasable_offer": [{"currency": "USD", "marketplace_id": self.MKT,
                                   "our_price": [{"schedule": [{"value_with_tax": round(float(price), 2)}]}]}],
            "fulfillment_availability": self._avail(quantity, lead_days)}}
        r = _req("PUT", self.API + f"/listings/2021-08-01/items/{config.secret('AMAZON_SELLER_ID')}/{urllib.parse.quote(sku)}"
                 f"?marketplaceIds={self.MKT}", self._h(), body)
        return {"external_id": sku, "status": r.get("status"), "issues": r.get("issues", [])}

    def restrictions(self, asin):
        """Amazon's own check before listing: [] = we may sell it, else [{code, message, link}] (Listings Restrictions API)."""
        r = _req("GET", self.API + f"/listings/2021-08-01/restrictions?asin={urllib.parse.quote(str(asin))}&conditionType=new_new"
                 f"&sellerId={config.secret('AMAZON_SELLER_ID')}&marketplaceIds={self.MKT}&reasonLocale=en_US", self._h()) or {}
        return [{"code": x.get("reasonCode") or "", "message": x.get("message") or "",
                 "link": next((k.get("resource") for k in x.get("links") or [] if k.get("resource")), "")}
                for d in r.get("restrictions") or [] for x in d.get("reasons") or [{}]]

    def asin_for_upc(self, upc, title=""):
        """Amazon's page for this UPC. One UPC can have several (packs, bundles, mistakes): the one that is this item, or None."""
        r = _req("GET", self.API + f"/catalog/2022-04-01/items?identifiers={urllib.parse.quote(str(upc))}&identifiersType=UPC"
                 f"&marketplaceIds={self.MKT}&includedData=summaries", self._h())
        items = r.get("items") or []
        if title:
            from .restock import same_item
            name = lambda i: ((i.get("summaries") or [{}])[0]).get("itemName") or ""       # noqa: E731
            items = [i for i in items if not (name(i) and same_item(title, name(i)))]
            packs = __import__("midas.restock", fromlist=["x"])._packs
            items.sort(key=lambda i: packs(name(i)) != packs(title))                       # same pack size first
        return (items or [{}])[0].get("asin")

    def get_quantity(self, sku):
        """The quantity Amazon shows for this SKU (merchant-fulfilled), None if unknown."""
        r = _req("GET", self.API + f"/listings/2021-08-01/items/{config.secret('AMAZON_SELLER_ID')}/{urllib.parse.quote(sku)}"
                 f"?marketplaceIds={self.MKT}&includedData=fulfillmentAvailability", self._h()) or {}
        fa = r.get("fulfillmentAvailability") or []
        return int(fa[0].get("quantity") or 0) if fa else None

    def set_quantity(self, sku, quantity, price=None, lead_days=None):
        patches = [{"op": "replace", "path": "/attributes/fulfillment_availability",
                    "value": self._avail(quantity, lead_days)}]
        if price:
            patches.append({"op": "replace", "path": "/attributes/purchasable_offer", "value": [{"currency": "USD",
                            "marketplace_id": self.MKT, "our_price": [{"schedule": [{"value_with_tax": round(float(price), 2)}]}]}]})
        r = _req("PATCH", self.API + f"/listings/2021-08-01/items/{config.secret('AMAZON_SELLER_ID')}/{urllib.parse.quote(sku)}"
                 f"?marketplaceIds={self.MKT}", self._h(), {"productType": "PRODUCT", "patches": patches}) or {}
        if str(r.get("status") or "").upper() == "INVALID":            # answered 200, but nothing was changed
            raise Refused({sku: "; ".join(str(i.get("message")) for i in r.get("issues") or []) or "Amazon refused the update"})
        return r

    def live_state(self, sku):
        """Is the accepted offer really buyable? -> ("ok" | "wait" | "problem", why)."""
        r = _req("GET", self.API + f"/listings/2021-08-01/items/{config.secret('AMAZON_SELLER_ID')}/{urllib.parse.quote(sku)}"
                 f"?marketplaceIds={self.MKT}&includedData=summaries,issues", self._h()) or {}
        if "BUYABLE" in ((r.get("summaries") or [{}])[0].get("status") or []):
            return "ok", ""
        why = "; ".join(str(i.get("message")) for i in r.get("issues") or [] if i.get("severity") == "ERROR")
        return ("problem", why) if why else ("wait", "not buyable yet")

    # Orders API v2026-01-01 (Amazon removes the v0 order calls on 2027-03-27): items, prices and addresses in one call.
    # Amazon allows about 20 searches an hour, so sales are searched at most every 25 minutes.
    def _search(self, max_pages=20, **params):
        out, tok = [], None
        for _ in range(max_pages):
            q = dict(params, marketplaceIds=self.MKT, fulfilledBy="MERCHANT", maxResultsPerPage=100,
                     includedData="RECIPIENT,PROCEEDS,FULFILLMENT,CANCELLATION", **({"paginationToken": tok} if tok else {}))
            try:
                r = _req("GET", self.API + "/orders/2026-01-01/orders?" + urllib.parse.urlencode(q, safe=",:"), self._h()) or {}
            except urllib.error.HTTPError as e:
                if e.code == 429 and out:
                    break                         # what we have is kept; the rest comes with the next pass
                raise
            out += r.get("orders") or []
            tok = (r.get("pagination") or {}).get("nextToken")
            if not tok:
                break
        return out

    @staticmethod
    def _line_total(it):
        """What the buyer paid for this line's goods (no tax, no shipping)."""
        for b in (it.get("proceeds") or {}).get("breakdowns") or []:
            if b.get("type") == "ITEM":
                return float((b.get("subtotal") or {}).get("amount") or 0)
        unit = (((it.get("product") or {}).get("price") or {}).get("unitPrice") or {}).get("amount") or 0
        return round(float(unit) * int(it.get("quantityOrdered") or 1), 2)

    def open_orders(self, since_iso, max_pages=20, known=None):
        """Our unshipped orders with their items and ship-to address, and cancelled ones (whole or single items)."""
        out = []
        for o in self._search(max_pages, createdAfter=since_iso, fulfillmentStatuses="UNSHIPPED,PARTIALLY_SHIPPED,CANCELLED"):
            f = o.get("fulfillment") or {}
            ad = (o.get("recipient") or {}).get("deliveryAddress") or {}
            for it in o.get("orderItems") or []:
                p, fi, cx = it.get("product") or {}, it.get("fulfillment") or {}, it.get("cancellation") or {}
                cancelled = f.get("fulfillmentStatus") == "CANCELLED" or bool(cx.get("cancellationExecution"))
                left = int(fi["quantityUnfulfilled"] if fi.get("quantityUnfulfilled") is not None else it.get("quantityOrdered") or 1)
                if left <= 0 and not cancelled:
                    continue                     # this item already shipped
                asked = (cx.get("cancellationRequest") or {}).get("requester") == "BUYER"
                out.append({"channel": "amazon", "order_id": o.get("orderId"), "line_id": it.get("orderItemId"), "sku": p.get("sellerSku"),
                            "cancelled": cancelled, "cancel_requested": asked and not cancelled, "title": p.get("title") or "", "qty": max(1, left),
                            "price": self._line_total(it), "ship_by": (f.get("shipByWindow") or {}).get("latestDateTime"),
                            "method": str(f.get("fulfillmentServiceLevel") or "Standard").capitalize(),
                            "ship_to": {"name": ad.get("name"), "address1": ad.get("addressLine1"), "address2": ad.get("addressLine2"),
                                        "city": ad.get("city"), "state": ad.get("stateOrRegion"), "zip": ad.get("postalCode"),
                                        "country": ad.get("countryCode") or "US", "phone": ad.get("phone")}})
        return out

    def ship(self, order_id, line_ids, carrier, tracking, qty_by_line=None, **_):
        import time as _t
        return _req("POST", self.API + f"/orders/v0/orders/{order_id}/shipmentConfirmation", self._h(), {
            "marketplaceId": self.MKT, "packageDetail": {
                **({} if carrier in AMAZON_CARRIERS else {"carrierName": carrier}),
                "packageReferenceId": str(int(__import__("hashlib").md5(str(tracking).encode()).hexdigest()[:8], 16) % 10**8 + 1),
                "carrierCode": carrier if carrier in AMAZON_CARRIERS else "Other", "trackingNumber": tracking,
            "shipDate": _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime()),
            "orderItems": [{"orderItemId": l, "quantity": int((qty_by_line or {}).get(l, 1))} for l in line_ids]}})

    def sales_since(self, iso_ts, max_pages=10):
        """Paid orders changed since then (a pending one is seen once it's paid), at the item price."""
        import time as _t
        at, rows = self.__dict__.get("_sales") or (0, [])
        if _t.time() - at < 25 * 60:
            return rows                          # sales_sync asks with an hour of overlap, so nothing is missed
        rows = []
        for o in self._search(max_pages, lastUpdatedAfter=iso_ts, fulfillmentStatuses="UNSHIPPED,PARTIALLY_SHIPPED,SHIPPED"):
            its = [i for i in o.get("orderItems") or [] if not (i.get("cancellation") or {}).get("cancellationExecution")]
            if its:
                per = {i.get("orderItemId"): self._line_total(i) for i in its}
                rows.append({"id": o.get("orderId"), "title": (its[0].get("product") or {}).get("title") or "",
                             "skus": [(i.get("product") or {}).get("sellerSku") for i in its if (i.get("product") or {}).get("sellerSku")],
                             "qty": sum(int(i.get("quantityOrdered") or 1) for i in its), "amount": round(sum(per.values()), 2), "lines": per})
        self._sales = (_t.time(), rows)
        return rows


ALL = [Shopify(), Etsy(), Gumroad(), Printify(), MetaAds(), TikTokAds(), PinterestAds(), Amazon(), EBayPartner(), ClickBank(), CJDropship(), Walmart(), EBay(), AmazonSP(), MetaCatalog()]


def get(name):
    return next((c for c in ALL if c.name == name), None)


def any_live(kind):
    return [c for c in ALL if c.kind == kind and c.configured()]
