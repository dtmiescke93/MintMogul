"""Live connectors to stores, suppliers and ad platforms.

Every connector is optional. Unconfigured ones are skipped and the engine keeps
running in simulation for that channel. Each call is wrapped by selfheal's
circuit breaker, so a failing platform can't take the system down.
"""
import json
import ssl
import urllib.parse
import urllib.request
from pathlib import Path

from . import config

_ctx = ssl.create_default_context()


def _req(method, url, headers=None, body=None, timeout=30):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout, context=_ctx) as r:
        txt = r.read().decode()
        return json.loads(txt) if txt else {}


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

    def sales_since(self, date_ymd):
        t = config.secret("GUMROAD_TOKEN")
        return _req("GET", f"https://api.gumroad.com/v2/sales?access_token={t}&after={date_ymd}").get("sales", [])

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
    """Etsy Open API v3: digital-download listings (printables, classroom packs, bundles).
    createDraftListing -> uploadListingImage -> uploadListingFile -> type=download.
    Listings stay DRAFT (free) unless ETSY_AUTO_ACTIVATE=1, because Etsy charges a listing fee on activation."""
    name, kind, keys = "etsy", "store", ["ETSY_API_KEY", "ETSY_TOKEN", "ETSY_SHOP_ID", "ETSY_TAXONOMY_ID"]
    B = "https://api.etsy.com/v3/application"

    def create_listing(self, product, listing):
        files = listing.get("files") or {}
        if product.get("avenue") != "digital_products" or not files.get("pdf"):
            return {}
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
    BLUEPRINTS = {"tee": 6, "tote": 553, "sticker": 400}      # overridable: PRINTIFY_BLUEPRINT_TEE etc.

    def create_listing(self, product, listing, image_url=None, blueprint_id=None, provider_id=99, shop=None):
        import base64
        h = {"Authorization": f"Bearer {config.secret('PRINTIFY_TOKEN')}"}
        shop = shop or config.secret("PRINTIFY_SHOP_ID")
        fmt = (listing.get("files") or {}).get("format") or "tee"
        blueprint_id = blueprint_id or int(config.secret(f"PRINTIFY_BLUEPRINT_{fmt.upper()}") or self.BLUEPRINTS.get(fmt, 6))
        provider_id = int(config.secret(f"PRINTIFY_PROVIDER_{fmt.upper()}") or provider_id)
        local = (listing.get("files") or {}).get("merch")
        up = ({"file_name": "design.png", "contents": base64.b64encode(open(local, "rb").read()).decode()} if local
              else {"file_name": "design.png", "url": image_url})
        img = _req("POST", "https://api.printify.com/v1/uploads/images.json", h, up)
        variants = _req("GET", f"https://api.printify.com/v1/catalog/blueprints/{blueprint_id}/print_providers/{provider_id}/variants.json", h)
        vids = [v["id"] for v in variants.get("variants", [])[:10]]
        body = {"title": listing["title"], "description": listing["description"], "blueprint_id": blueprint_id,
                "print_provider_id": provider_id,
                "variants": [{"id": v, "price": int(product["price"] * 100), "is_enabled": True} for v in vids],
                "print_areas": [{"variant_ids": vids, "placeholders": [{"position": "front", "images": [
                    {"id": img["id"], "x": 0.5, "y": 0.5, "scale": 1, "angle": 0}]}]}]}
        p = _req("POST", f"https://api.printify.com/v1/shops/{shop}/products.json", h, body)
        _req("POST", f"https://api.printify.com/v1/shops/{shop}/products/{p['id']}/publish.json", h,
             {"title": True, "description": True, "images": True, "variants": True, "tags": True})
        return {"external_id": p["id"], "url": None}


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


class ClickBank(Connector):
    name, kind, keys = "clickbank", "affiliate", ["CLICKBANK_KEY"]


class CJDropship(Connector):
    name, kind, keys = "cj_dropshipping", "supplier", ["CJ_DROPSHIP_KEY"]

    def search(self, keyword):
        tok = _req("POST", "https://developers.cjdropshipping.com/api2.0/v1/authentication/getAccessToken", {},
                   {"apiKey": config.secret("CJ_DROPSHIP_KEY")})["data"]["accessToken"]
        r = _req("GET", f"https://developers.cjdropshipping.com/api2.0/v1/product/list?productNameEn={urllib.parse.quote(keyword)}&pageSize=10",
                 {"CJ-Access-Token": tok})
        return r.get("data", {}).get("list", [])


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

    def recommendations(self, limit=50):
        """Assortment Growth: Customer Favorites, new high-demand items and gaps in what's available."""
        r = _req("POST", self.API + "/growth/assortment/recommendations", self._h(),
                 {"recommendationType": "ITEM", "meta": {"limit": int(limit)}})
        return r.get("payload") or r.get("recommendations") or r.get("items") or r.get("data") or []

    def restock(self, limit=30):
        """WFS restock recommendations (our own items about to run out or out of stock)."""
        r = _req("GET", self.API + f"/wfs/recommendation/restock?limit={int(limit)}", self._h())
        return r.get("payload") or r.get("items") or r.get("data") or []

    def sales_since(self, iso_ts):
        r = _req("GET", self.API + f"/orders?createdStartDate={urllib.parse.quote(iso_ts)}&limit=100", self._h())
        orders = (((r.get("list") or {}).get("elements") or {}).get("order")) or []
        out = []
        for o in orders:
            lines = ((o.get("orderLines") or {}).get("orderLine")) or []
            amt = sum(float(c.get("chargeAmount", {}).get("amount", 0)) for l in lines
                      for c in ((l.get("charges") or {}).get("charge") or []) if c.get("chargeType") == "PRODUCT")
            title = (lines[0].get("item") or {}).get("productName", "") if lines else ""
            out.append({"id": o.get("purchaseOrderId"), "title": title, "amount": amt, "qty": len(lines) or 1})
        return out


ALL = [Shopify(), Etsy(), Gumroad(), Printify(), MetaAds(), TikTokAds(), PinterestAds(), Amazon(), ClickBank(), CJDropship(), Walmart()]


def get(name):
    return next((c for c in ALL if c.name == name), None)


def any_live(kind):
    return [c for c in ALL if c.kind == kind and c.configured()]
