"""Keyword metrics in DataForSEO's shape. Search volume comes from the volume engine (volume.py): Google's own
numbers where they exist (Keyword Planner, Search Console), a Bayesian estimate everywhere else. Every number says
where it came from: keyword_info.volume_source, volume_low / volume_high and confidence.
"""
import math
import re
import time

from . import sources, volume

PRIOR = [2.6, 0.55, -0.35, 0.15]
BUY = re.compile(r"\b(buy|price|cheap|deal|sale|for sale|discount|coupon|shop|order|bulk|wholesale|near me|gift|"
                 r"personalized|custom|sticker|shirt|t-shirt|hoodie|mug|poster|book|printable|template|kit|set|pack)\b")
COMMERCIAL = re.compile(r"\b(best|top|review|reviews|vs|versus|compare|alternative|ideas|for (kids|men|women|him|her|dad|mom))\b")
INFO = re.compile(r"^(how|what|why|when|where|who|can|does|is|are|do)\b|\b(meaning|definition|history|tutorial|guide)\b")


def intent(kw):
    k = kw.lower()
    if BUY.search(k):
        return "transactional"
    if COMMERCIAL.search(k):
        return "commercial"
    if INFO.search(k):
        return "informational"
    return "navigational" if len(k.split()) == 1 and k.isalpha() and k[0:1].isalpha() and len(k) > 12 else "informational"


def _overlap(a, b):
    x, y = set(re.findall(r"[a-z0-9]+", a.lower())), set(re.findall(r"[a-z0-9]+", (b or "").lower()))
    return len(x & y) / max(1, len(x))


def features(kw, store=None, wiki=True):
    title, views, months = sources.wiki_views(kw, store) if wiki else (None, 0, [])
    match = _overlap(kw, title) if title else 0
    eff = views * match if match >= 0.5 else 0
    return {"wiki": eff, "words": volume.content_words(kw), "commercial": int(intent(kw) in ("transactional", "commercial")),
            "months": months if eff else []}


def estimate(kw, f, store=None):
    """(volume, confidence) - kept for callers that only need the number."""
    if store is None:
        from . import core
        store = core.Store()
    e = volume.estimate(store, kw, f)
    return e["volume"], e["confidence"]


def monthly(vol, months):
    """12 months, newest first like DataForSEO; shaped by Wikipedia's seasonality when known."""
    now = time.localtime()
    shape = [m / (sum(months) / len(months)) for m in months] if months and sum(months) else [1.0] * 12
    shape = (shape + [1.0] * 12)[:12]
    out, y, m = [], now.tm_year, now.tm_mon
    for i in range(12):
        m -= 1
        if m == 0:
            m, y = 12, y - 1
        out.append({"year": y, "month": m, "search_volume": int(vol * shape[-1 - i])})
    return out


def competition_from(kw, serp_items=None):
    """Paid competition 0-1 and level. With search results: share of marketplace / shop results; else from intent."""
    it = intent(kw)
    if serp_items:
        shops = sum(1 for r in serp_items if sources.domain_of(r.get("url", "")) in sources.MARKETPLACES
                    or "/product" in r.get("url", "") or "/shop" in r.get("url", ""))
        comp = min(1.0, 0.2 + shops / max(1, len(serp_items)))
    else:
        comp = {"transactional": 0.7, "commercial": 0.5, "informational": 0.15, "navigational": 0.3}[it]
    level = "HIGH" if comp >= 0.66 else "MEDIUM" if comp >= 0.33 else "LOW"
    return round(comp, 2), level


def difficulty(vol, serp_items=None, ranks=None):
    """0-100. From the top results' domain strength when known (Open PageRank x10), else from volume."""
    if serp_items and ranks:
        pr = [ranks.get(sources.domain_of(r.get("url", "")), 0) for r in serp_items[:10]]
        if any(pr):
            return int(min(100, round(sum(pr) / len(pr) * 10)))
    return int(min(100, round(16 * math.log10(vol + 1))))


def keyword_data(kw, location_code=2840, language="en", store=None, exact=None, serp_items=None, ranks=None, wiki=True):
    """One keyword in DataForSEO Labs shape (keyword_info / keyword_properties / search_intent_info)."""
    kw = kw.strip().lower()
    if store is None:
        from . import core
        store = core.Store()
    f = features(kw, store, wiki=wiki)
    feats = {k: f[k] for k in ("wiki", "words", "commercial")}
    if exact and exact.get("limited"):                   # a non-spending account: Google's number is a range
        lo, hi = volume.bucket_of(exact["search_volume"])
        volume.add_range(store, kw, lo, hi)
    elif exact:
        volume.add_evidence(store, kw, "planner_exact", exact["search_volume"], volume.SD["planner_exact"], feats)
    else:
        volume.attach_features(store, kw, feats)
    est = volume.estimate(store, kw, feats)
    vol, conf, src = est["volume"], est["confidence"], est["source"]
    if exact and not exact.get("limited"):
        comp = (exact.get("competition_index") or 0) / 100
        level = exact.get("competition") or "LOW"
        cpc = exact.get("cpc")
        months = exact.get("monthly_searches") or monthly(vol, f["months"])
    else:
        comp, level = competition_from(kw, serp_items)
        if exact:
            comp = max(comp, (exact.get("competition_index") or 0) / 100)
            cpc = exact.get("cpc") or round(0.15 + 1.6 * comp, 2)
        else:
            cpc = (round(0.15 + 1.6 * comp, 2) if intent(kw) in ("transactional", "commercial")
                   else round(0.05 + 0.4 * comp, 2))
        months = monthly(vol, f["months"])
    kd = difficulty(vol, serp_items, ranks)
    info = {"se_type": "google", "last_updated_time": time.strftime("%Y-%m-%d %H:%M:%S +00:00"), "competition": comp,
            "competition_level": level, "cpc": cpc, "search_volume": vol, "low_top_of_page_bid": None,
            "high_top_of_page_bid": None, "categories": None, "monthly_searches": months,
            "search_volume_trend": _trend(months), "volume_source": src, "confidence": conf,
            "volume_low": est["low"], "volume_high": est["high"], "volume_evidence": est["parts"]}
    return {"se_type": "google", "keyword": kw, "location_code": location_code, "language_code": language,
            "keyword_info": info, "keyword_info_normalized_with_clickstream": None,
            "keyword_properties": {"se_type": "google", "core_keyword": None, "keyword_difficulty": kd,
                                   "detected_language": language, "is_another_language": False},
            "search_intent_info": {"se_type": "google", "main_intent": intent(kw), "foreign_intent": None},
            "avg_backlinks_info": None, "serp_info": None}


def _trend(months):
    def pct(a, b):
        return int(round((a - b) / b * 100)) if b else 0
    if len(months) < 12:
        return {"monthly": 0, "quarterly": 0, "yearly": 0}
    return {"monthly": pct(months[0]["search_volume"], months[1]["search_volume"]),
            "quarterly": pct(months[0]["search_volume"], months[3]["search_volume"]),
            "yearly": pct(months[0]["search_volume"], months[11]["search_volume"])}


def ads_item(kd):
    """Labs keyword_data -> Google Ads endpoint item shape."""
    i = kd["keyword_info"]
    return {"keyword": kd["keyword"], "spell": None, "location_code": kd["location_code"],
            "language_code": kd["language_code"], "search_partners": False, "competition": i["competition_level"],
            "competition_index": int(round((i["competition"] or 0) * 100)), "search_volume": i["search_volume"],
            "low_top_of_page_bid": None, "high_top_of_page_bid": None, "cpc": i["cpc"],
            "monthly_searches": i["monthly_searches"], "volume_source": i["volume_source"]}
