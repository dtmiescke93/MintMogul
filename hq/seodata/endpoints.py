"""SEOData endpoints: the DataForSEO v3 paths OpenSEO (and MIDAS) call, answered from free official sources.

Strong (real data): SERP organic, SERP competitors, keyword metrics (exact with Keyword Planner), keyword ideas,
Lighthouse audits, domain strength. Thin without paid data: backlink lists, ranked keywords of other domains, local
packs, business listings, LLM-mention databases. Those answer with an honest empty result, or go to the real
DataForSEO when the owner set keys and a daily dollar cap (SEODATA_DAILY_USD_CAP, default 0 = never).
"""
import time
from concurrent.futures import ThreadPoolExecutor

from . import core, metrics, sources

TTL = {"keywords": 30 * 86400, "serp": 86400, "backlinks": 7 * 86400, "lighthouse": 86400, "domain": 7 * 86400}
POOL = ThreadPoolExecutor(max_workers=8)
FALLBACK_PATHS = ("/v3/backlinks/backlinks/", "/v3/backlinks/referring_domains/", "/v3/backlinks/domain_pages_summary/",
                  "/v3/backlinks/history/", "/v3/dataforseo_labs/google/ranked_keywords/",
                  "/v3/dataforseo_labs/google/relevant_pages/", "/v3/business_data/", "/v3/ai_optimization/",
                  "/v3/serp/google/maps/", "/v3/serp/google/local_finder/", "/v3/serp/google/ai_mode/")


def _loc(t):
    return int(t.get("location_code") or 2840), str(t.get("language_code") or "en")


def _exact(keywords, loc, lang, store):
    return sources.ads_volumes(keywords, loc, lang, store) if sources.ads_configured() else {}


def _kd_many(keywords, loc, lang, store, wiki=True):
    keywords = [k.strip().lower() for k in dict.fromkeys(keywords) if k and k.strip()]
    exact = _exact(keywords, loc, lang, store)
    jobs = [POOL.submit(metrics.keyword_data, k, loc, lang, store, exact.get(k), None, None, wiki) for k in keywords]
    return [j.result() for j in jobs]


def _ideas(seed, limit, store):
    words = sources.related_terms(seed, 40, store) + sources.brain_ideas(seed, 40)
    return [w for w in dict.fromkeys(words) if w != seed][:limit]


# ------------------------------------------------------------------------------------------------ Labs
def keyword_overview(t, store):
    loc, lang = _loc(t)
    return [{"se_type": "google", "location_code": loc, "language_code": lang, "total_count": len(t.get("keywords") or []),
             "items_count": len(t.get("keywords") or []), "items": _kd_many(t.get("keywords") or [], loc, lang, store)}]


def keyword_suggestions(t, store):
    loc, lang = _loc(t)
    seed = str(t.get("keyword") or "").lower().strip()
    limit = int(t.get("limit") or 100)
    seed_words = set(seed.split())
    ideas = [w for w in _ideas(seed, limit * 2, store) if seed_words & set(w.split())][:limit]
    items = _kd_many(ideas, loc, lang, store, wiki=len(ideas) <= 30)
    return [{"se_type": "google", "seed_keyword": seed, "location_code": loc, "language_code": lang,
             "seed_keyword_data": metrics.keyword_data(seed, loc, lang, store, _exact([seed], loc, lang, store).get(seed))
             if t.get("include_seed_keyword") else None,
             "total_count": len(items), "items_count": len(items), "items": items}]


def keyword_ideas(t, store):
    loc, lang = _loc(t)
    seed = str((t.get("keywords") or [""])[0]).lower()
    ideas = _ideas(seed, int(t.get("limit") or 100), store)
    items = _kd_many(ideas, loc, lang, store, wiki=len(ideas) <= 30)
    return [{"se_type": "google", "seed_keywords": t.get("keywords"), "location_code": loc, "language_code": lang,
             "total_count": len(items), "items_count": len(items), "items": items}]


def related_keywords(t, store):
    loc, lang = _loc(t)
    seed = str(t.get("keyword") or "").lower()
    ideas = _ideas(seed, int(t.get("limit") or 100), store)
    items = [{"se_type": "google", "keyword_data": kd, "depth": 1, "related_keywords": None}
             for kd in _kd_many(ideas, loc, lang, store, wiki=len(ideas) <= 30)]
    return [{"se_type": "google", "seed_keyword": seed, "location_code": loc, "language_code": lang,
             "total_count": len(items), "items_count": len(items), "items": items}]


def _strength(domains, store):
    return sources.page_rank(domains, store)


def domain_rank_overview(t, store):
    loc, lang = _loc(t)
    target = sources.domain_of("https://" + str(t.get("target") or "").removeprefix("https://").removeprefix("http://"))
    pr = _strength([target], store).get(target, 0.0)
    count = int(10 ** (0.45 * pr + 0.5)) if pr else 0              # estimated ranking keywords from domain strength
    etv = round(count * 2.5, 1)
    organic = {"pos_1": 0, "pos_2_3": 0, "pos_4_10": 0, "etv": etv, "count": count, "estimated_paid_traffic_cost": 0,
               "is_new": 0, "is_up": 0, "is_down": 0, "is_lost": 0, "estimate": True}
    return [{"se_type": "google", "target": target, "location_code": loc, "language_code": lang, "total_count": 1,
             "items_count": 1, "items": [{"se_type": "google", "location_code": loc, "language_code": lang,
                                          "metrics": {"organic": organic, "paid": {"etv": 0, "count": 0}}}]}]


def serp_competitors(t, store):
    loc, lang = _loc(t)
    agg = {}
    for kw in (t.get("keywords") or [])[:10]:
        for i, r in enumerate(sources.serp(kw, 10, store)):
            d = sources.domain_of(r["url"])
            a = agg.setdefault(d, {"positions": [], "keywords": set()})
            a["positions"].append(i + 1)
            a["keywords"].add(kw)
    items = []
    for d, a in agg.items():
        pos = sorted(a["positions"])
        items.append({"se_type": "google", "domain": d, "avg_position": round(sum(pos) / len(pos), 2),
                      "median_position": pos[len(pos) // 2], "rating": len(pos), "etv": None,
                      "keywords_count": len(a["keywords"]),
                      "visibility": round(sum(1 / p for p in pos) / max(1, len(t.get("keywords") or [])), 4)})
    items.sort(key=lambda x: -x["visibility"])
    lim = int(t.get("limit") or 100)
    return [{"se_type": "google", "seed_keywords": t.get("keywords"), "location_code": loc, "language_code": lang,
             "total_count": len(items), "items_count": min(lim, len(items)), "items": items[:lim]}]


def ranked_keywords(t, store):
    loc, lang = _loc(t)
    return [{"se_type": "google", "target": t.get("target"), "location_code": loc, "language_code": lang,
             "total_count": 0, "items_count": 0, "items": [], "metrics": None}]


# ------------------------------------------------------------------------------------------------ Google Ads data
def ads_search_volume(t, store):
    loc, lang = _loc(t)
    return [metrics.ads_item(kd) for kd in _kd_many(t.get("keywords") or [], loc, lang, store)]


def ads_keywords_for_keywords(t, store):
    loc, lang = _loc(t)
    seeds = t.get("keywords") or []
    ideas = []
    for s in seeds[:5]:
        ideas += _ideas(str(s).lower(), 80, store)
    kds = _kd_many(list(seeds) + ideas, loc, lang, store, wiki=len(ideas) <= 30)
    return sorted((metrics.ads_item(k) for k in kds), key=lambda x: -(x["search_volume"] or 0))


# ------------------------------------------------------------------------------------------------ SERP
def serp_items(keyword, depth, store):
    res = sources.serp(keyword, min(int(depth or 10), 20), store)
    items = []
    for i, r in enumerate(res):
        d = sources.domain_of(r["url"])
        items.append({"type": "organic", "rank_group": i + 1, "rank_absolute": i + 1, "position": "left",
                      "xpath": None, "domain": d, "title": r.get("title"), "url": r["url"],
                      "breadcrumb": f"https://{d}", "description": r.get("snippet"), "is_featured_snippet": False,
                      "is_malicious": False, "is_web_story": False, "etv": None, "estimated_paid_traffic_cost": None,
                      "rank_changes": None, "backlinks_info": None, "source_engine": r.get("engine")})
    return items


def serp_live(t, store):
    loc, lang = _loc(t)
    kw = str(t.get("keyword") or "")
    items = serp_items(kw, t.get("depth") or 10, store)
    return [{"keyword": kw, "type": "organic", "se_domain": "google.com", "location_code": loc, "language_code": lang,
             "check_url": "https://www.google.com/search?q=" + kw.replace(" ", "+"), "datetime": time.strftime(
                 "%Y-%m-%d %H:%M:%S +00:00"), "spell": None, "refinement_chips": None,
             "item_types": ["organic"], "se_results_count": 0, "items_count": len(items), "items": items}]


# ------------------------------------------------------------------------------------------------ backlinks
def backlinks_summary(t, store):
    target = sources.domain_of("https://" + str(t.get("target") or "").removeprefix("https://").removeprefix("http://"))
    pr = _strength([target], store).get(target, 0.0)
    rd = int(10 ** (0.55 * pr)) if pr else 0
    return [{"target": target, "first_seen": None, "lost_date": None, "rank": int(round(pr * 100)),
             "backlinks": rd * 12, "backlinks_spam_score": 0, "crawled_pages": None,
             "info": {"server": None, "cms": None, "platform_type": None, "ip_address": None, "country": None,
                      "is_ip": False, "target_spam_score": 0},
             "internal_links_count": None, "external_links_count": None, "broken_backlinks": 0, "broken_pages": 0,
             "referring_domains": rd, "referring_domains_nofollow": None, "referring_main_domains": rd,
             "referring_ips": None, "referring_subnets": None, "referring_pages": rd * 8,
             "new_backlinks": 0, "lost_backlinks": 0, "new_referring_domains": 0, "lost_referring_domains": 0,
             "estimate": True, "source": "openpagerank" if pr else "none"}]


def empty_list(t, store):
    return [{"target": t.get("target"), "total_count": 0, "items_count": 0, "items": []}]


# ------------------------------------------------------------------------------------------------ audits + account
def lighthouse(t, store):
    lhr = sources.pagespeed(str(t.get("url") or ""), bool(t.get("for_mobile")), store)
    return [lhr] if lhr else None


def user_data(t, store):
    return [{"login": "mintmogul", "timezone": "UTC", "rates": {}, "money": {
        "total": 0, "balance": 1000000, "limits": {}, "statistics": {"day": store.usage_today(), "minute": {}}},
        "price": {}, "backlinks_subscription_expiry_date": None, "llm_mentions_subscription_expiry_date": None}]


def locations_and_languages(t, store):
    return [{**loc, "location_code_parent": None, "available_languages": [
        {**lng, "available_sources": ["google"], "keywords": 1, "serps": 1} for lng in core.LANGUAGES]}
        for loc in core.LOCATIONS]


def serp_locations(t, store):
    return [{**loc, "location_code_parent": None} for loc in core.LOCATIONS]


def languages(t, store):
    return list(core.LANGUAGES)


# path -> (handler, cache group or None)
ROUTES = {
    "/v3/dataforseo_labs/google/keyword_overview/live": (keyword_overview, "keywords"),
    "/v3/dataforseo_labs/google/keyword_suggestions/live": (keyword_suggestions, "keywords"),
    "/v3/dataforseo_labs/google/keyword_ideas/live": (keyword_ideas, "keywords"),
    "/v3/dataforseo_labs/google/related_keywords/live": (related_keywords, "keywords"),
    "/v3/dataforseo_labs/google/domain_rank_overview/live": (domain_rank_overview, "domain"),
    "/v3/dataforseo_labs/google/serp_competitors/live": (serp_competitors, "serp"),
    "/v3/dataforseo_labs/google/ranked_keywords/live": (ranked_keywords, "domain"),
    "/v3/dataforseo_labs/google/relevant_pages/live": (ranked_keywords, "domain"),
    "/v3/dataforseo_labs/locations_and_languages": (locations_and_languages, None),
    "/v3/keywords_data/google_ads/search_volume/live": (ads_search_volume, "keywords"),
    "/v3/keywords_data/google_ads/keywords_for_keywords/live": (ads_keywords_for_keywords, "keywords"),
    "/v3/keywords_data/google_ads/languages": (languages, None),
    "/v3/serp/google/organic/live/advanced": (serp_live, "serp"),
    "/v3/serp/google/locations": (serp_locations, None),
    "/v3/serp/google/languages": (languages, None),
    "/v3/backlinks/summary/live": (backlinks_summary, "backlinks"),
    "/v3/backlinks/backlinks/live": (empty_list, "backlinks"),
    "/v3/backlinks/referring_domains/live": (empty_list, "backlinks"),
    "/v3/backlinks/domain_pages_summary/live": (empty_list, "backlinks"),
    "/v3/backlinks/history/live": (empty_list, "backlinks"),
    "/v3/on_page/lighthouse/live/json": (lighthouse, "lighthouse"),
    "/v3/appendix/user_data": (user_data, None),
}


def sync(store=None, days=28):
    """Pull Google's own numbers into the volume engine: Search Console queries of every verified site."""
    from . import volume
    store = store or core.Store()
    rows = sources.gsc_queries(days, store)
    learned = volume.add_gsc_rows(store, rows, days)
    return {"search_console_rows": len(rows), "became_evidence": learned}


def planner_import(t, store):
    """POST /v3/mintmogul/planner_import [{"csv": "<Keyword Planner export text>"}] -> counts."""
    from . import volume
    return [volume.import_planner_csv(store, str(t.get("csv") or ""))]


ROUTES["/v3/mintmogul/planner_import"] = (planner_import, None)


def handle(method, path, body, store=None):
    """One DataForSEO-style request -> response dict. Never raises."""
    started = time.time()
    store = store or core.Store()
    path = "/" + path.strip("/")
    if not path.startswith("/v3/"):
        path = "/v3" + path
    # queued SERP tasks: answered at once and stored, then fetched by id
    if path == "/v3/serp/google/organic/task_post":
        tasks = []
        for t in body or []:
            res = serp_live(t, store)
            tk = core.task(path, t, None, core.CREATED, "Task Created.", started)
            store.save_task(tk["id"], path, t, res)
            tasks.append(tk)
        return core.envelope(tasks, started)
    if path.startswith("/v3/serp/google/organic/task_get/advanced/"):
        tid = path.rsplit("/", 1)[-1]
        saved = store.load_task(tid)
        if not saved:
            return core.envelope([core.task(path, {}, None, core.NOT_FOUND, "Task Not Found.", started)], started)
        tk = core.task(path, saved["data"], saved["result"], started=started)
        tk["id"] = tid
        return core.envelope([tk], started)
    route = ROUTES.get(path)
    if route is None and path.startswith(FALLBACK_PATHS):
        paid = sources.dataforseo(path, body, store)
        if paid:
            return paid
        route = (empty_list, None)
    if route is None:
        paid = sources.dataforseo(path, body, store) if method == "POST" else None
        return paid or core.error(core.NOT_FOUND, "Not Found.", started)
    fn, group = route
    tasks = []
    for t in (body if isinstance(body, list) and body else [{}]):
        key = core.cache_key(path, t)
        result = store.get(key, TTL[group]) if group else None
        if result is None:
            try:
                result = fn(t, store)
            except Exception as e:                        # never take the dashboard down: report on the task
                tasks.append(core.task(path, t, None, core.INTERNAL, f"Internal Error. {type(e).__name__}", started))
                continue
            if group and result:
                store.put(key, result)
        if result is None:
            tasks.append(core.task(path, t, None, 50402, "Target page took too long to respond.", started))
        else:
            tasks.append(core.task(path, t, result, started=started))
    return core.envelope(tasks, started)
