"""Where the real estate teams get houses, sellers, buyers, comps and market numbers. Free, official, keyless first.

  1. Socrata Discovery API (api.us.socrata.com/api/catalog/v1): searches hundreds of city/county/state open-data
     portals for datasets (code violations, vacant buildings, tax delinquency, foreclosures, property sales, parcels),
     then reads rows with SODA (https://{domain}/resource/{id}.json).
  2. ArcGIS Hub Search API (hub.arcgis.com/api/search/v1): county GIS open data (parcels with owner + mailing address,
     tax-delinquent and tax-foreclosure layers, sheriff sales), rows read from each FeatureServer layer /query.
  3. Redfin Data Center (public S3 TSV): metro market tracker (median sale price, days on market, inventory, price
     drops) for the MarketScout; every market scored the same way.
  4. Web search fallback (county recorder / clerk / public-notice sites, HUD Homestore, HomePath, HomeSteps).
  5. Paid data (ATTOM_API_KEY / BATCHDATA_API_KEY) only if the owner sets a key (real profit pays for it).
Owner contact = owner of record + mailing address from public parcel records only. Never phone scraping.
"""
import gzip
import io
import json
import re
import time
import urllib.parse
import urllib.request

UA = {"User-Agent": "MIDAS-research/1.0 (public records)"}
LEAD_QUERIES = {"code violation": "code violations", "vacant": "vacant buildings", "tax delinquent": "tax delinquent",
                "pre-foreclosure notice": "foreclosure", "tax foreclosure": "tax foreclosure", "sheriff sale": "sheriff sale",
                "probate": "probate", "condemned": "unsafe buildings demolition",
                "tax forfeited land": "tax forfeited land", "land bank": "land bank properties",
                "surplus property": "surplus property for sale", "vacant commercial building": "vacant commercial",
                "commercial code violation": "commercial building violations", "apartment code violations": "rental inspections"}


def _get(url, timeout=30, raw=False):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        b = r.read()
    return b if raw else json.loads(b.decode("utf-8", "replace"))


def _field(row, *hints, exclude=()):
    for k, v in row.items():
        kl = k.lower()
        if any(h in kl for h in hints) and not any(x in kl for x in exclude) and isinstance(v, (str, int, float)) and str(v).strip():
            return str(v).strip()
    return None


def _norm(row, lead_type, source):
    """Any public-record row -> our property record (address, owner, mailing address, facts)."""
    flat = {}
    for k, v in row.items():
        if isinstance(v, dict):                    # Socrata location objects / ArcGIS attributes
            for k2, v2 in v.items():
                flat[f"{k}_{k2}"] = v2
        else:
            flat[k] = v
    addr = _field(flat, "site_address", "property_address", "situs", "prop_addr", "address", "addr", "location_address",
                  exclude=("mail", "owner", "email"))
    if not addr or len(addr) < 6:
        return None
    return {"address": addr.title(), "city": (_field(flat, "city", "municipality", exclude=("mail",)) or "").title(),
            "state": (_field(flat, "state", exclude=("mail",)) or "").upper()[:2], "zip": _field(flat, "zip", exclude=("mail",)),
            "type": lead_type, "source": source,
            "owner": _field(flat, "owner", "taxpayer", exclude=("mail", "address")),
            "mailing_address": _field(flat, "mail", "owner_address", "taxpayer_address"),
            "facts": {k: flat[k] for k in list(flat)[:12] if isinstance(flat[k], (str, int, float))}}


# ----------------------------------------------------------------------------------------------- Socrata
def socrata_datasets(query, state=None, limit=10, get=_get):
    q = query + (f" {state}" if state else "")
    j = get("https://api.us.socrata.com/api/catalog/v1?" + urllib.parse.urlencode(
        {"q": q, "only": "dataset", "limit": limit}))
    return [{"domain": r["metadata"]["domain"], "id": r["resource"]["id"], "name": r["resource"]["name"],
             "updated": r["resource"].get("data_updated_at")} for r in j.get("results", [])]


def socrata_rows(domain, dataset_id, limit=50, get=_get):
    return get(f"https://{domain}/resource/{dataset_id}.json?" + urllib.parse.urlencode({"$limit": limit, "$order": ":updated_at DESC"}))


# ------------------------------------------------------------------------------------------------ ArcGIS
def arcgis_datasets(query, limit=10, get=_get):
    j = get("https://hub.arcgis.com/api/search/v1/collections/dataset/items?" + urllib.parse.urlencode({"q": query, "limit": limit}))
    out = []
    for f in j.get("features", []):
        p = f.get("properties", {})
        url = p.get("url") or ""
        if "FeatureServer" in url or "MapServer" in url:
            out.append({"url": url, "name": p.get("title") or p.get("name"), "id": f.get("id")})
    return out


def arcgis_rows(layer_url, limit=50, get=_get):
    url = layer_url if re.search(r"/(FeatureServer|MapServer)/\d+$", layer_url) else layer_url.rstrip("/") + "/0"
    j = get(url + "/query?" + urllib.parse.urlencode({"where": "1=1", "outFields": "*", "resultRecordCount": limit,
                                                      "returnGeometry": "false", "f": "json"}))
    return [f.get("attributes", {}) for f in j.get("features", [])]


# ----------------------------------------------------------------------------------------------- leads
def leads(market, max_rows=60, get=_get):
    """Public-record leads for a market from open data (Socrata + ArcGIS). Property facts only."""
    city, st = market.get("city", ""), market.get("state", "")
    out = []
    for lead_type, q in LEAD_QUERIES.items():
        try:
            for ds in socrata_datasets(f"{city} {q}", st, 4, get):
                for row in socrata_rows(ds["domain"], ds["id"], 25, get):
                    p = _norm(row, lead_type, f"https://{ds['domain']}/d/{ds['id']}")
                    if p:
                        p["state"] = p["state"] or st
                        p["city"] = p["city"] or city
                        out.append(p)
        except Exception:
            pass
        try:
            for ds in arcgis_datasets(f"{city} {st} {q}", 3, get):
                for row in arcgis_rows(ds["url"], 25, get):
                    p = _norm(row, lead_type, ds["url"])
                    if p:
                        p["state"] = p["state"] or st
                        p["city"] = p["city"] or city
                        out.append(p)
        except Exception:
            pass
        if len(out) >= max_rows:
            break
    seen, uniq = set(), []
    for p in out:
        k = p["address"].lower()
        if k not in seen:
            seen.add(k)
            uniq.append(p)
    return uniq[:max_rows]


def owner_of_record(prop, get=_get):
    """Owner + mailing address from the county parcel layer (public record), if the lead didn't already carry it."""
    if prop.get("owner"):
        return {"owner": prop["owner"], "mailing_address": prop.get("mailing_address"), "source": prop.get("source")}
    try:
        for ds in arcgis_datasets(f"{prop.get('city', '')} {prop.get('state', '')} parcels owner", 3, get):
            num = (re.match(r"\d+", prop["address"]) or [None])[0]
            if not num:
                break
            url = ds["url"] if re.search(r"/\d+$", ds["url"]) else ds["url"].rstrip("/") + "/0"
            street = prop["address"].split(" ", 1)[1][:20].upper().replace("'", "''") if " " in prop["address"] else ""
            for f in get(url + "/query?" + urllib.parse.urlencode({
                    "where": f"UPPER(SITE_ADDR) LIKE '{num} {street}%' OR UPPER(ADDRESS) LIKE '{num} {street}%'",
                    "outFields": "*", "returnGeometry": "false", "resultRecordCount": 1, "f": "json"})).get("features", []):
                a = f.get("attributes", {})
                own = _field(a, "owner", "taxpayer", exclude=("mail", "address"))
                if own:
                    return {"owner": own, "mailing_address": _field(a, "mail", "owner_address"), "source": ds["url"]}
    except Exception:
        pass
    return {"owner": None, "mailing_address": None, "source": None}


def sales(market, get=_get, limit=200):
    """Recent recorded sales (deed transfers / assessor sales) -> comps and cash buyers."""
    rows = []
    for q in ("property sales", "deed transfers", "real estate sales"):
        try:
            for ds in socrata_datasets(f"{market.get('city', '')} {q}", market.get("state"), 3, get):
                for r in socrata_rows(ds["domain"], ds["id"], limit // 3, get):
                    price = _field(r, "price", "amount", "consideration", "sale_amt")
                    try:
                        price = float(re.sub(r"[^\d.]", "", price)) if price else None
                    except ValueError:
                        price = None
                    rows.append({"address": _field(r, "address", "location", exclude=("mail",)),
                                 "buyer": _field(r, "grantee", "buyer", "new_owner", "owner"),
                                 "price": price, "date": _field(r, "date", "recorded"), "zip": _field(r, "zip")})
        except Exception:
            pass
    return [r for r in rows if r["address"] and r["price"]]


def cash_buyers(market, get=_get):
    """Repeat buyers in recorded sales whose names are companies (LLC/INC/LP/TRUST) = likely cash investors."""
    counts = {}
    for s in sales(market, get):
        b = (s.get("buyer") or "").upper()
        if re.search(r"\b(LLC|L\.L\.C|INC|LP|LTD|TRUST|HOLDINGS|PROPERTIES|CAPITAL|INVESTMENTS?)\b", b):
            c = counts.setdefault(b, {"name": b.title(), "deals": 0, "spent": 0.0, "market": f"{market.get('city')}, {market.get('state')}"})
            c["deals"] += 1
            c["spent"] += s["price"]
    return sorted(counts.values(), key=lambda c: -c["deals"])


def comps(prop, market, get=_get):
    """Recorded sales near the property (same zip first) for the Underwriter."""
    s = sales(market, get)
    z = prop.get("zip")
    near = [x for x in s if z and x.get("zip") == z] or s
    return sorted(near, key=lambda x: x.get("date") or "", reverse=True)[:12]


# ----------------------------------------------------------------------------------------------- Redfin
REDFIN_METRO = "https://redfin-public-data.s3.us-west-2.amazonaws.com/redfin_market_tracker/redfin_metro_market_tracker.tsv000.gz"


def redfin_markets(get=_get, cache=None):
    """Latest month per metro: median sale price, days on market, inventory, price drops, sold above list."""
    if cache is not None and cache.get("ts", 0) > time.time() - 7 * 86400:
        return cache["markets"]
    raw = get(REDFIN_METRO, timeout=120, raw=True)
    text = gzip.GzipFile(fileobj=io.BytesIO(raw)).read().decode("utf-8", "replace") if raw[:2] == b"\x1f\x8b" else raw.decode()
    lines = text.splitlines()
    head = [h.strip('"').lower() for h in lines[0].split("\t")]
    ix = {h: i for i, h in enumerate(head)}
    latest = {}
    for ln in lines[1:]:
        c = [x.strip('"') for x in ln.split("\t")]
        if len(c) != len(head) or c[ix.get("property_type", 0)] not in ("All Residential", ""):
            continue
        reg, per = c[ix["region"]], c[ix["period_end"]]
        if reg not in latest or per > latest[reg]["period_end"]:
            def f(k):
                try:
                    return float(c[ix[k]])
                except (KeyError, ValueError):
                    return None
            latest[reg] = {"region": reg, "state": c[ix.get("state_code", ix.get("state", 0))], "period_end": per,
                           "median_sale_price": f("median_sale_price"), "days_on_market": f("median_dom"),
                           "inventory": f("inventory"), "price_drops": f("price_drops"), "homes_sold": f("homes_sold"),
                           "sold_above_list": f("sold_above_list")}
    out = list(latest.values())
    if cache is not None:
        cache.update(ts=time.time(), markets=out)
    return out


def score_market(m):
    """Same formula for every market: room for discounts (price drops, longer DOM, inventory) + enough sales to
    exit + a price band where cash buyers operate. 0..1. No demographic inputs, ever."""
    def clip(x, lo, hi):
        return 0.0 if x is None else max(0.0, min(1.0, (x - lo) / (hi - lo)))
    price = m.get("median_sale_price")
    band = 1.0 if price and 90_000 <= price <= 350_000 else (0.5 if price and price <= 500_000 else 0.2)
    return round(0.3 * clip(m.get("days_on_market"), 15, 90) + 0.25 * clip(m.get("price_drops"), 0.05, 0.4)
                 + 0.2 * clip(m.get("homes_sold"), 100, 3000) + 0.25 * band, 3)


# ------------------------------------------------------------------------------------- valuation picture
def _addr_key(a):
    a = (a or "").upper()
    a = re.sub(r"\b(STREET|ST\.?)\b", "ST", a)
    a = re.sub(r"\b(AVENUE|AVE\.?)\b", "AVE", a)
    a = re.sub(r"\b(ROAD|RD\.?)\b", "RD", a)
    a = re.sub(r"\b(DRIVE|DR\.?)\b", "DR", a)
    return re.sub(r"[^A-Z0-9 ]", "", a).split(" APT")[0].strip()


def property_history(prop, market, get=_get):
    """This property's own past recorded sales (same address), newest first."""
    k = _addr_key(prop.get("address"))
    return sorted([s for s in sales(market, get) if _addr_key(s["address"]) == k], key=lambda s: s.get("date") or "", reverse=True)


def area_values(prop, get=_get):
    """Assessed / market values of parcels around it (same zip, else same street) from the county parcel layer."""
    vals = []
    try:
        for ds in arcgis_datasets(f"{prop.get('city', '')} {prop.get('state', '')} parcels assessed value", 2, get):
            url = ds["url"] if re.search(r"/\d+$", ds["url"]) else ds["url"].rstrip("/") + "/0"
            z = prop.get("zip")
            where = f"ZIP='{z}' OR ZIPCODE='{z}' OR ZIP5='{z}'" if z else "1=1"
            for f in get(url + "/query?" + urllib.parse.urlencode({"where": where, "outFields": "*", "returnGeometry": "false",
                                                                   "resultRecordCount": 300, "f": "json"})).get("features", []):
                v = _field(f.get("attributes", {}), "market_value", "total_value", "assessed", "appraised", "totval", "fair_market")
                try:
                    v = float(re.sub(r"[^\d.]", "", v)) if v else 0
                except ValueError:
                    v = 0
                if v > 1000:
                    vals.append(v)
            if vals:
                break
    except Exception:
        pass
    vals.sort()
    return {"n": len(vals), "median": vals[len(vals) // 2] if vals else None,
            "p25": vals[len(vals) // 4] if vals else None, "p75": vals[3 * len(vals) // 4] if vals else None}


def market_now(prop, cache=None, get=_get):
    """Where the local market is now: metro median price, year-over-year change, days on market, price drops."""
    try:
        rows = redfin_markets(get=get, cache=cache)
    except Exception:
        return {}
    city, st = (prop.get("city") or "").lower(), (prop.get("state") or "").upper()
    m = next((r for r in rows if r.get("state") == st and city and city in r["region"].lower()), None) or \
        next((r for r in rows if r.get("state") == st), None)
    return m or {}


def valuation(prop, market, cache=None, get=_get):
    """Everything the Underwriter and the auditor compare against: own history, nearby sold comps, area values, market."""
    c = comps(prop, market, get)
    prices = sorted(x["price"] for x in c if x.get("price"))
    return {"history": property_history(prop, market, get)[:5], "comps": c,
            "comps_median": prices[len(prices) // 2] if prices else None, "comps_n": len(prices),
            "area_values": area_values(prop, get), "market_now": market_now(prop, cache, get)}
