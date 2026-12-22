"""Walmart, eBay, Amazon, walmart.io and a distributor's feed as fake HTTP servers that enforce the stores' own rules
(official docs, checked 2026-12-21; Amazon requests are validated against Amazon's published schemas in specs/amazon.json).
MIDAS's real connector code talks to them: only urllib.request.urlopen is replaced."""
import base64
import io
import json
import pathlib
import re
import time
import urllib.error
import urllib.parse

from jsonschema import Draft4Validator

SPEC = json.loads((pathlib.Path(__file__).parent / "specs" / "amazon.json").read_text())


def check(group, name, data):
    s = {**SPEC[group], "$ref": f"#/definitions/{name}"}
    errs = [f"{'/'.join(map(str, e.path))}: {e.message[:140]}" for e in Draft4Validator(s).iter_errors(data)]
    assert not errs, f"{name}: {errs[:4]}"


class Resp(io.BytesIO):
    status = 200
    headers = {}
    def __enter__(self): return self
    def __exit__(self, *a): return False


class World:
    def __init__(self, items, pub=None):
        self.items = items                       # upc -> dict(title, brand, cost, stock, price, reviews)
        self.pub = pub                           # walmart.io public key: signatures are really checked
        self.calls, self.bad = [], []
        self.page, self.bucket = 1, None         # one order a page: pagination is always used; bucket: Amazon's real rate limit
        self.wm = dict(feeds={}, inv={}, price={}, lag={}, orders=[], acked=[], shipped=[], cancelled=[], unpublished={})
        self.eb = dict(items={}, offers={}, live={}, orders=[], shipped=[], refuse={}, policies={}, locations={})
        self.az = dict(listings={}, orders=[], shipped=[], refuse_patch=set(), limits={}, searches=0)

    # ------------------------------------------------------------ plumbing
    def urlopen(self, req, *a, **k):
        url = req if isinstance(req, str) else req.full_url
        method = "GET" if isinstance(req, str) else req.get_method()
        h = {} if isinstance(req, str) else {x.lower(): v for x, v in req.header_items()}
        raw = None if isinstance(req, str) else req.data
        u = urllib.parse.urlparse(url)
        q = {x: v[0] for x, v in urllib.parse.parse_qs(u.query, keep_blank_values=True).items()}
        self.calls.append((method, u.netloc + u.path))
        try:
            body = json.loads(raw) if raw and "json" in h.get("content-type", "") else (raw or b"").decode()
        except ValueError:
            body = raw
        fn = {"marketplace.walmartapis.com": self.walmart, "developer.api.walmart.com": self.walmart_io, "api.ebay.com": self.ebay,
              "sellingpartnerapi-na.amazon.com": self.amazon, "api.amazon.com": self.lwa, "dist.example": self.feed}.get(u.netloc)
        if not fn:
            raise urllib.error.URLError(f"no such host in the fake world: {u.netloc}")
        code, out = fn(method, u.path, q, h, body)
        if code >= 400:
            self.bad.append((method, u.path, code, out))
            raise urllib.error.HTTPError(url, code, "refused", {}, io.BytesIO(json.dumps(out).encode()))
        r = Resp(out.encode() if isinstance(out, str) else json.dumps(out).encode() if out is not None else b"")
        r.status = code
        return r

    def feed(self, m, p, q, h, b):
        rows = ["upc,title,brand,cost,stock,msrp"]
        rows += [f"{u},{i['title']},{i['brand']},{i['cost']},{i['stock']}," for u, i in self.items.items()]
        return 200, "\n".join(rows)

    def walmart_io(self, m, p, q, h, b):
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding
        msg = f"{h['wm_consumer.id']}\n{h['wm_consumer.intimestamp']}\n{h['wm_sec.key_version']}\n".encode()
        self.pub.verify(base64.b64decode(h["wm_sec.auth_signature"]), msg, padding.PKCS1v15(), hashes.SHA256())
        if p.endswith("/search"):
            return 200, {"items": []}
        i = self.items.get(q.get("upc"))
        if not i:
            return 404, {"errors": [{"code": 4002, "message": "Invalid itemId"}]}
        return 200, {"items": [{"itemId": 100 + len(i["title"]), "name": i["title"] + " (Walmart)", "salePrice": i["price"], "msrp": 0,
                                "upc": q["upc"], "stock": i.get("wm_stock", "Not available"), "numReviews": i["reviews"], "customerRating": "4.6",
                                "longDescription": "&lt;p&gt;From Walmart&lt;/p&gt;", "largeImage": "https://i5.walmartimages.com/x.jpg"}]}

    # ------------------------------------------------------------ Walmart Marketplace
    def walmart(self, m, p, q, h, b):
        w = self.wm
        if p == "/v3/token":
            assert h["authorization"].startswith("Basic ") and "grant_type=client_credentials" in b
            return 200, {"access_token": "WT", "expires_in": 900}
        if h.get("wm_sec.access_token") != "WT" or not h.get("wm_qos.correlation_id") or not h.get("wm_svc.name"):
            return 401, {"error": [{"code": "UNAUTHORIZED"}]}
        if p == "/v3/feeds":
            fid = f"FEED{len(w['feeds'])}"
            errs = []
            if q["feedType"] == "MP_ITEM_MATCH":
                hd, it = b["MPItemFeedHeader"], b["MPItem"][0]["Item"]
                if (hd.get("sellingChannel"), hd.get("version"), hd.get("locale")) != ("mpsetupbymatch", "4.2", "en"):
                    errs.append("'sellingChannel' must be 'mpsetupbymatch'")
                for k in ("sku", "condition", "price", "ShippingWeight", "productIdentifiers"):
                    if k not in it:
                        errs.append(f"{k} is required")
                pid = it["productIdentifiers"]
                if pid["productIdType"] != "GTIN" or not re.fullmatch(r"\d{14}", pid["productId"]):
                    errs.append("invalid GTIN")
                if not errs:
                    w["price"][it["sku"]] = it["price"]
                    w["inv"].setdefault(it["sku"], 0)
            elif q["feedType"] == "lagtime":
                assert b["LagTimeHeader"]["version"] == "1.0"
                for x in b["lagTime"]:
                    w["lag"][x["sku"]] = x["fulfillmentLagTime"]
            else:
                return 400, {"error": [{"description": f"feedType {q['feedType']}"}]}
            w["feeds"][fid] = errs
            return 200, {"feedId": fid}
        if p.startswith("/v3/feeds/"):
            errs = w["feeds"][p.rsplit("/", 1)[1]]
            return 200, {"feedStatus": "PROCESSED", "itemsReceived": 1, "itemsFailed": int(bool(errs)), "itemDetails": {"itemIngestionStatus": [
                {"ingestionStatus": "DATA_ERROR" if errs else "SUCCESS", "ingestionErrors": {"ingestionError": [
                    {"type": "DATA_ERROR", "description": e} for e in errs] or None}}]}}
        if p == "/v3/inventory":
            if m == "PUT":
                w["inv"][q["sku"]] = b["quantity"]["amount"]
            elif q["sku"] not in w["inv"]:
                return 404, {"errors": [{"code": "CONTENT_NOT_FOUND"}]}
            return 200, {"sku": q["sku"], "quantity": {"unit": "EACH", "amount": w["inv"][q["sku"]]}}
        if p == "/v3/price":
            w["price"][b["sku"]] = b["pricing"][0]["currentPrice"]["amount"]
            return 200, {"sku": b["sku"], "message": "ok"}
        if p.startswith("/v3/items/") and m == "GET" and "search" not in p:
            sku = urllib.parse.unquote(p.rsplit("/", 1)[1])
            why = w["unpublished"].get(sku)
            return 200, {"ItemResponse": [{"mart": "WALMART_US", "sku": sku, "lifecycleStatus": "ACTIVE",
                         "publishedStatus": "UNPUBLISHED" if why else "PUBLISHED", **({"unpublishedReasons": {"reason": [why]}} if why else {})}], "totalItems": 1}
        if p == "/v3/orders":
            page = int(q.get("page", 0))
            os_ = w["orders"][page * self.page:(page + 1) * self.page]
            meta = {"totalCount": len(w["orders"]), "limit": self.page}
            if (page + 1) * self.page < len(w["orders"]):
                meta["nextCursor"] = f"?limit=1&hasMoreElements=true&page={page + 1}"
            return 200, {"list": {"meta": meta, "elements": {"order": os_}}}
        r = re.fullmatch(r"/v3/orders/([^/]+)/(acknowledge|shipping|cancel)", p)
        if r:
            o = next(x for x in w["orders"] if x["purchaseOrderId"] == r[1])
            if r[2] == "acknowledge":
                w["acked"].append(r[1])
                new = "Acknowledged"
                lines = [l["lineNumber"] for l in o["orderLines"]["orderLine"]]
            else:
                ls = b["orderShipment" if r[2] == "shipping" else "orderCancellation"]["orderLines"]["orderLine"]
                new, lines = ("Shipped" if r[2] == "shipping" else "Cancelled"), [l["lineNumber"] for l in ls]
                for l in ls:
                    s = l["orderLineStatuses"]["orderLineStatus"][0]
                    assert s["status"] == new and isinstance(s["statusQuantity"]["amount"], str)
                    if new == "Shipped":
                        t = s["trackingInfo"]
                        assert t["methodCode"] in ("Standard", "Express", "OneDay", "Freight", "WhiteGlove", "Value"), t["methodCode"]
                        assert t["trackingNumber"] and t["shipDateTime"] > 1e12 and (t["carrierName"].get("carrier") or t["carrierName"].get("otherCarrier"))
                w["shipped" if new == "Shipped" else "cancelled"].append((r[1], ls))
            for l in o["orderLines"]["orderLine"]:
                if l["lineNumber"] in lines:
                    l["orderLineStatuses"]["orderLineStatus"][0]["status"] = new
            return 200, {"order": o}
        if "recommendations" in p:
            return 200, {"payload": []}
        return 404, {"error": [{"description": f"{m} {p}"}]}

    def sell_walmart(self, po, sku, qty=1):
        self.wm["inv"][sku] -= qty
        self.wm["orders"].append({"purchaseOrderId": po, "customerOrderId": "C" + po, "orderDate": int(time.time() * 1000), "shippingInfo": {
            "phone": "2625550100", "estimatedShipDate": int((time.time() + 2 * 86400) * 1000), "methodCode": "Value", "postalAddress": {
                "name": "Ann Lee", "address1": "9 Oak St", "address2": None, "city": "Horicon", "state": "WI", "postalCode": "53032", "country": "USA"}},
            "orderLines": {"orderLine": [{"lineNumber": "1", "item": {"productName": self.items.get(sku[3:], {}).get("title", "x"), "sku": sku}, "charges": {"charge": [
                {"chargeType": "PRODUCT", "chargeAmount": {"currency": "USD", "amount": round(self.wm["price"][sku] * qty, 2)}, "tax": {"taxAmount": {"amount": 1.5}}}]},
                "orderLineQuantity": {"unitOfMeasurement": "EACH", "amount": str(qty)}, "orderLineStatuses": {"orderLineStatus": [
                    {"status": "Created", "statusQuantity": {"unitOfMeasurement": "EACH", "amount": str(qty)}}]}}]}})

    # ------------------------------------------------------------ eBay Sell APIs
    def ebay(self, m, p, q, h, b):
        e = self.eb
        if p == "/identity/v1/oauth2/token":
            f = dict(urllib.parse.parse_qsl(b))
            return 200, {"access_token": "APP" if f["grant_type"] == "client_credentials" else "USER", "expires_in": 7200}
        tok = h.get("authorization", "")
        if p.startswith("/commerce/taxonomy/"):
            if tok != "Bearer APP":              # the seller sign-in has only sell.* permissions
                return 403, {"errors": [{"errorId": 1100, "message": "Access denied: Insufficient permissions to fulfill the request."}]}
            if "aspects" in p:
                return 200, {"aspects": [{"localizedAspectName": n, "aspectConstraint": {"aspectRequired": r, "aspectMode": mode},
                                          "aspectValues": [{"localizedValue": v} for v in vals]} for n, r, mode, vals in (
                    ("Brand", True, "FREE_TEXT", []), ("Color", True, "FREE_TEXT", ["Red", "Black", "Blue"]), ("Room", False, "FREE_TEXT", []))]}
            return 200, {"categorySuggestions": [{"category": {"categoryId": "112581", "categoryName": "Lamps"}}]}
        if p.startswith("/buy/browse/"):
            return (200, {"itemSummaries": [], "total": 0}) if tok == "Bearer APP" else (401, {"errors": [{"errorId": 1001}]})
        if tok != "Bearer USER":
            return 401, {"errors": [{"errorId": 1001, "message": "Invalid access token"}]}
        inv = "/sell/inventory/v1"
        if m in ("PUT", "POST") and (p.startswith(inv + "/inventory_item") or p == inv + "/offer" or re.fullmatch(inv + r"/offer/\w+", p)) \
                and h.get("content-language") != "en-US":
            return 400, {"errors": [{"errorId": 25709, "message": "Invalid value for header Content-Language."}]}
        if p.startswith(inv + "/location/"):
            k = p.rsplit("/", 1)[1]
            assert len(k) <= 36
            if k in e["locations"]:
                return 409, {"errors": [{"errorId": 25803, "message": "merchantLocationKey already exists."}]}
            e["locations"][k] = b
            return 204, None
        if p.startswith("/sell/account/v1/fulfillment_policy"):
            if m == "POST":
                e["policies"]["P2"] = b
                return 201, {"fulfillmentPolicyId": "P2"}
            if p.endswith("/BASE"):
                return 200, {"fulfillmentPolicyId": "BASE", "name": "base", "marketplaceId": "EBAY_US", "handlingTime": {"value": 3, "unit": "DAY"},
                             "categoryTypes": [{"name": "ALL_EXCLUDING_MOTORS_VEHICLES"}], "shippingOptions": []}
            return 200, {"fulfillmentPolicies": [], "total": 0}
        if p.startswith(inv + "/inventory_item/"):
            sku = urllib.parse.unquote(p.rsplit("/", 1)[1])
            if m == "GET":
                return (200, e["items"][sku]) if sku in e["items"] else (404, {"errors": [{"errorId": 25710}]})
            assert len(b["product"]["title"]) <= 80 and b["condition"] == "NEW"
            e["items"][sku] = b
            return 204, None
        if p == inv + "/offer" and m == "GET":
            hit = [o for o in e["offers"].values() if o["sku"] == q["sku"]]
            return (200, {"offers": hit, "total": len(hit)}) if hit else (404, {"errors": [{"errorId": 25713, "message": "This Offer is not available."}]})
        if p == inv + "/offer":
            old = next((o for o in e["offers"].values() if o["sku"] == b["sku"]), None)
            if old:
                return 400, {"errors": [{"errorId": 25002, "message": "Offer entity already exists.", "parameters": [{"name": "offerId", "value": old["offerId"]}]}]}
            oid = f"OF{len(e['offers']) + 1}"
            e["offers"][oid] = {**b, "offerId": oid, "status": "UNPUBLISHED"}
            return 201, {"offerId": oid}
        r = re.fullmatch(inv + r"/offer/(\w+)(/publish)?", p)
        if r:
            o = e["offers"][r[1]]
            if m == "PUT":
                e["offers"][r[1]] = {**b, "offerId": r[1], "sku": o["sku"], "marketplaceId": o["marketplaceId"], "status": o["status"]}
                return 200, {"offerId": r[1]}
            asp = (e["items"][o["sku"]]["product"].get("aspects")) or {}
            for need in ("Brand", "Color"):
                if not asp.get(need):
                    return 400, {"errors": [{"errorId": 25002, "message": f"A user error has occurred. The item specific {need} is missing."}]}
            assert o["merchantLocationKey"] in e["locations"] and all(o["listingPolicies"].values()) and o["categoryId"]
            if e["refuse"].get(o["sku"]):
                return 400, {"errors": [{"errorId": 25019, "message": e["refuse"][o["sku"]]}]}
            o["status"] = "PUBLISHED"
            e["live"][o["sku"]] = f"L{r[1]}"
            return 200, {"listingId": f"L{r[1]}"}
        if p == inv + "/bulk_update_price_quantity":
            out = []
            for x in b["requests"]:
                if x["sku"] in e["refuse"]:
                    out.append({"sku": x["sku"], "statusCode": 400, "errors": [{"errorId": 25002, "message": e["refuse"][x["sku"]]}]})
                    continue
                e["items"][x["sku"]]["availability"]["shipToLocationAvailability"]["quantity"] = x["shipToLocationAvailability"]["quantity"]
                for of in x.get("offers", []):
                    e["offers"][of["offerId"]]["availableQuantity"] = of["availableQuantity"]
                out.append({"sku": x["sku"], "statusCode": 200, "errors": []})
            return (207 if any(x["statusCode"] != 200 for x in out) else 200), {"responses": out}
        if p == "/sell/fulfillment/v1/order":
            f = q["filter"]
            os_ = e["orders"]
            if "orderfulfillmentstatus" in f:
                os_ = [o for o in os_ if o["orderFulfillmentStatus"] in ("NOT_STARTED", "IN_PROGRESS")]
            else:
                assert re.match(r"(creationdate|lastmodifieddate):\[\d{4}-\d\d-\d\dT[\d:]+\.\d{3}Z\.\.\]", f), f
                k = "creationDate" if f.startswith("creation") else "lastModifiedDate"
                os_ = [o for o in os_ if o[k] >= f.split("[")[1].split("..")[0]]
            return 200, {"orders": os_, "total": len(os_)}
        r = re.fullmatch(r"/sell/fulfillment/v1/order/([^/]+)/shipping_fulfillment", p)
        if r:
            assert b["shippingCarrierCode"] and b["trackingNumber"].isalnum() and b["lineItems"][0]["quantity"] >= 1
            e["shipped"].append((r[1], b))
            next(o for o in e["orders"] if o["orderId"] == r[1])["orderFulfillmentStatus"] = "FULFILLED"
            return 201, None
        return 404, {"errors": [{"message": f"{m} {p}"}]}

    def sell_ebay(self, oid, sku, qty=1, paid="PAID", when=None):
        it, of = self.eb["items"][sku], next(o for o in self.eb["offers"].values() if o["sku"] == sku)
        it["availability"]["shipToLocationAvailability"]["quantity"] -= qty
        pr = float(of["pricingSummary"]["price"]["value"])
        ts = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(when or time.time()))
        self.eb["orders"].append({"orderId": oid, "creationDate": ts, "lastModifiedDate": ts, "orderPaymentStatus": paid, "orderFulfillmentStatus": "NOT_STARTED",
            "cancelStatus": {"cancelState": "NONE_REQUESTED"}, "pricingSummary": {"priceSubtotal": {"value": f"{pr * qty:.2f}"}, "total": {"value": f"{pr * qty + 9:.2f}"}},
            "fulfillmentStartInstructions": [{"shippingStep": {"shipTo": {"fullName": "Bo Ray", "primaryPhone": {"phoneNumber": "2625550111"}, "contactAddress": {
                "addressLine1": "4 Elm St", "city": "Mayville", "stateOrProvince": "WI", "postalCode": "53050", "countryCode": "US"}}, "shippingServiceCode": "UPSGround"}}],
            "lineItems": [{"lineItemId": oid + "-1", "sku": sku, "title": self.items.get(sku[3:], {}).get("title", "x"), "quantity": qty, "lineItemCost": {"value": f"{pr * qty:.2f}"},
                           "lineItemFulfillmentStatus": "NOT_STARTED", "lineItemFulfillmentInstructions": {
                               "shipByDate": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() + 2 * 86400))}}]})

    # ------------------------------------------------------------ Amazon SP-API
    def lwa(self, m, p, q, h, b):
        assert dict(urllib.parse.parse_qsl(b))["grant_type"] == "refresh_token"
        return 200, {"access_token": "AT", "expires_in": 3600}

    def amazon(self, m, p, q, h, b):
        z = self.az
        if h.get("x-amz-access-token") != "AT":
            return 403, {"errors": [{"code": "Unauthorized"}]}
        if p == "/orders/2026-01-01/orders":
            z["searches"] += 1
            if self.bucket is not None:              # burst 20, refill 0.0056 a second
                left, at = self.bucket
                left = min(20.0, left + (time.time() - at) * 0.0056)
                self.bucket = (left - 1, time.time()) if left >= 1 else (left, time.time())
            if left < 1 if self.bucket is not None else z["searches"] > 20:
                return 429, {"errors": [{"code": "QuotaExceeded"}]}
            assert q.get("marketplaceIds") == "ATVPDKIKX0DER" and (q.get("createdAfter") or q.get("lastUpdatedAfter") or q.get("paginationToken"))
            assert "createdAfter" not in q or "lastUpdatedAfter" not in q
            st = set((q.get("fulfillmentStatuses") or "").split(",")) - {""}
            assert st <= {"PENDING_AVAILABILITY", "PENDING", "UNSHIPPED", "PARTIALLY_SHIPPED", "SHIPPED", "CANCELLED", "UNFULFILLABLE"}
            assert set(q["includedData"].split(",")) <= {"BUYER", "RECIPIENT", "PROCEEDS", "CANCELLATION", "FULFILLMENT"}
            assert int(q.get("maxResultsPerPage", 100)) <= 100
            hit = [o for o in z["orders"] if not st or o["fulfillment"]["fulfillmentStatus"] in st]
            if q.get("lastUpdatedAfter"):
                hit = [o for o in hit if o["lastUpdatedTime"] >= q["lastUpdatedAfter"]]
            i = int(q.get("paginationToken", 0))
            out = {"orders": hit[i:i + self.page], "pagination": {"nextToken": str(i + self.page)} if i + self.page < len(hit) else {}}
            check("orders", "SearchOrdersResponse", out)
            return 200, out
        if p.startswith("/orders/v0/orders/") and p.endswith("/shipmentConfirmation"):
            check("ship", "ConfirmShipmentRequest", b)
            d = b["packageDetail"]
            assert d["packageReferenceId"].isdigit() and int(d["packageReferenceId"]) > 0
            assert d["carrierCode"] != "Other" or d.get("carrierName")
            z["shipped"].append((p.split("/")[4], b))
            o = next(x for x in z["orders"] if x["orderId"] == p.split("/")[4])
            o["fulfillment"]["fulfillmentStatus"] = "SHIPPED"
            return 204, None
        if p.startswith("/orders/v0/"):
            return 410, {"errors": [{"code": "Gone", "message": "Orders API v0 operations were removed on March 27, 2027"}]}
        if p == "/listings/2021-08-01/restrictions":
            assert q["sellerId"] == "SELLER" and q["conditionType"] == "new_new"
            return 200, {"restrictions": z["limits"].get(q["asin"], [])}
        if p == "/catalog/2022-04-01/items":
            assert q["identifiersType"] == "UPC"
            return 200, {"numberOfResults": 1, "items": [{"asin": "B" + q["identifiers"][:9]}]}
        r = re.fullmatch(r"/listings/2021-08-01/items/SELLER/(.+)", p)
        if r:
            sku = urllib.parse.unquote(r[1])
            if m == "GET":
                l = z["listings"].get(sku)
                if not l:
                    return 404, {"errors": [{"code": "NOT_FOUND"}]}
                now = "2026-12-21T00:00:00Z"
                inc = q.get("includedData", "summaries").split(",")
                out = {"sku": sku}
                if "summaries" in inc:
                    out["summaries"] = [{"marketplaceId": "ATVPDKIKX0DER", "productType": "PRODUCT", "createdDate": now, "lastUpdatedDate": now,
                                         "status": [] if l.get("issue") else ["BUYABLE", "DISCOVERABLE"]}]
                if "issues" in inc:
                    out["issues"] = [{"code": "1", "message": l["issue"], "severity": "ERROR", "categories": []}] if l.get("issue") else []
                if "fulfillmentAvailability" in inc:
                    out["fulfillmentAvailability"] = [{"fulfillmentChannelCode": "DEFAULT", "quantity": l["qty"]}]
                check("listing", "Item", out)
                return 200, out
            if m == "PUT":
                check("listing", "ListingsItemPutRequest", b)
                a = b["attributes"]
                fa = a["fulfillment_availability"][0]
                assert b["requirements"] == "LISTING_OFFER_ONLY" and a["merchant_suggested_asin"][0]["value"].startswith("B")
                z["listings"][sku] = {"qty": fa["quantity"], "lead": fa.get("lead_time_to_ship_max_days"),
                                      "price": a["purchasable_offer"][0]["our_price"][0]["schedule"][0]["value_with_tax"]}
            else:
                check("listing", "ListingsItemPatchRequest", b)
                if sku in z["refuse_patch"]:
                    return 200, {"sku": sku, "status": "INVALID", "submissionId": "s", "issues": [{"code": "9", "message": "quantity refused", "severity": "ERROR", "categories": []}]}
                for x in b["patches"]:
                    if x["path"].endswith("fulfillment_availability"):
                        z["listings"][sku].update(qty=x["value"][0]["quantity"], lead=x["value"][0].get("lead_time_to_ship_max_days"))
                    else:
                        z["listings"][sku]["price"] = x["value"][0]["our_price"][0]["schedule"][0]["value_with_tax"]
            return 200, {"sku": sku, "status": "ACCEPTED", "submissionId": "s", "issues": []}
        return 404, {"errors": [{"code": f"{m} {p}"}]}

    def sell_amazon(self, oid, sku, qty=1, status="UNSHIPPED"):
        l = self.az["listings"][sku]
        l["qty"] -= qty
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        usd = lambda x: {"amount": f"{x:.2f}", "currencyCode": "USD"}      # noqa: E731
        self.az["orders"].append({"orderId": oid, "createdTime": now, "lastUpdatedTime": now, "salesChannel": {"channelName": "AMAZON", "marketplaceId": "ATVPDKIKX0DER"},
            "recipient": {"deliveryAddress": {"name": "Cy Fox", "addressLine1": "7 Ash St", "city": "Theresa", "stateOrRegion": "WI", "postalCode": "53091", "countryCode": "US"}},
            "proceeds": {"grandTotal": usd(l["price"] * qty * 1.055)},
            "fulfillment": {"fulfillmentStatus": status, "fulfilledBy": "MERCHANT", "fulfillmentServiceLevel": "STANDARD", "shipByWindow": {
                "latestDateTime": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 2 * 86400))}},
            "orderItems": [{"orderItemId": oid + "-1", "quantityOrdered": qty, "product": {"asin": "B0", "title": self.items.get(sku[3:], {}).get("title", "x"), "sellerSku": sku, "price": {"unitPrice": usd(l["price"])}},
                            "proceeds": {"proceedsTotal": usd(l["price"] * qty * 1.055), "breakdowns": [{"type": "ITEM", "subtotal": usd(l["price"] * qty)}, {"type": "TAX", "subtotal": usd(l["price"] * qty * .055)}]},
                            "fulfillment": {"quantityFulfilled": 0, "quantityUnfulfilled": qty}}]})
