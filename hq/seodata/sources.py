"""SEOData sources: free, official APIs only (no scraping of Google or anyone else).

    serp(q)                Google results via Gemini Google-Search grounding, then Tavily, then Brave Search API
    wiki_views(q)          monthly Wikipedia pageviews of the best-matching article (Wikimedia REST API)
    related_terms(q)       related phrases: Datamuse API + Wikipedia search + the free brain (e-commerce modifiers)
    youtube_count(q)       YouTube Data API result count (YOUTUBE_API_KEY)
    pagespeed(url, mobile) Google PageSpeed Insights / Lighthouse (PAGESPEED_API_KEY optional)
    page_rank(domains)     Open PageRank domain authority 0-10 (OPENPAGERANK_API_KEY, free)
    ads_volumes(kws)       Google Ads Keyword Planner: real Google volumes (needs Google Ads API credentials)
    dataforseo(path, body) the real DataForSEO, only when keys AND a daily dollar cap are set (off by default)
Every call is counted in the usage ledger; each source keeps its own free-tier cap.
"""
import base64
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

UA = "MintMogul-SEOData/0.1 (+https://github.com/dtmiescke93/MintMogul)"
MARKETPLACES = {"amazon.com", "etsy.com", "ebay.com", "walmart.com", "target.com", "temu.com", "aliexpress.com",
                "redbubble.com", "teepublic.com", "zazzle.com", "pinterest.com", "tiktok.com"}


def env(k, d=""):
    return (os.environ.get(k) or d).strip()


def _get(url, headers=None, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (fixed official API hosts)
        return json.loads(r.read().decode("utf-8", "replace") or "{}")


def _post(url, body, headers=None, timeout=60):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"User-Agent": UA, "Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310
        return json.loads(r.read().decode("utf-8", "replace") or "{}")


def domain_of(url):
    try:
        return (urllib.parse.urlparse(url).hostname or "").lower().removeprefix("www.")
    except Exception:
        return ""


# ------------------------------------------------------------------------------------------------ search results
def brave(q, n=10):
    key = env("BRAVE_API_KEY")
    if not key:
        return []
    try:
        d = _get("https://api.search.brave.com/res/v1/web/search?" + urllib.parse.urlencode({"q": q, "count": n}),
                 {"X-Subscription-Token": key, "Accept": "application/json"})
    except Exception:
        return []
    return [{"title": r.get("title", ""), "url": r.get("url", ""), "snippet": r.get("description", "")}
            for r in (d.get("web") or {}).get("results", []) if r.get("url")]


def serp(q, n=10, store=None):
    """Organic results, best free source first. Each: title, url, snippet, engine."""
    from hq import browser
    for name, fn in (("google", browser.google), ("tavily", browser.tavily), ("brave", brave)):
        try:
            res = fn(q, n)
        except Exception:
            res = []
        if res:
            if store:
                store.count(name)
            for r in res:
                r.setdefault("engine", name)
            return res[:n]
    return []


# ------------------------------------------------------------------------------------------------ demand signals
def wiki_views(q, store=None):
    """(article, average monthly views over 12 months, [12 monthly counts]) or (None, 0, [])."""
    try:
        s = _get("https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
            {"action": "opensearch", "search": q, "limit": 1, "namespace": 0, "format": "json"}))
        title = (s[1] or [None])[0] if isinstance(s, list) and len(s) > 1 else None
        if not title:
            return None, 0, []
        import time as _t
        end = _t.strftime("%Y%m01")
        start = f"{int(end[:4]) - 1}{end[4:]}"
        art = urllib.parse.quote(title.replace(" ", "_"), safe="")
        d = _get(f"https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user/"
                 f"{art}/monthly/{start}/{end}")
        months = [int(i.get("views", 0)) for i in d.get("items", [])][-12:]
        if store:
            store.count("wikipedia")
        return title, (sum(months) // max(1, len(months))), months
    except Exception:
        return None, 0, []


def related_terms(q, limit=40, store=None):
    out = []
    try:
        for w in _get("https://api.datamuse.com/words?" + urllib.parse.urlencode({"ml": q, "max": 25})):
            out.append(w["word"])
        if store:
            store.count("datamuse")
    except Exception:
        pass
    try:
        s = _get("https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
            {"action": "opensearch", "search": q, "limit": 10, "namespace": 0, "format": "json"}))
        out += [t.lower() for t in (s[1] if isinstance(s, list) and len(s) > 1 else [])]
    except Exception:
        pass
    return list(dict.fromkeys(t.strip() for t in out if t and t.strip().lower() != q.lower()))[:limit]


def brain_ideas(q, limit=40):
    """Keyword ideas from the free brain, tuned to what MintMogul sells (products, POD, books, digital, gifts)."""
    try:
        from hq import freebrain
        text, _ = freebrain.chat([{"role": "user", "content": (
            f"List {limit} real Google search phrases shoppers type around: \"{q}\". Mix buying phrases (gift, for kids, "
            "for men/women, personalized, cheap, best, near me, bulk/wholesale, printable, sticker, shirt, mug, book, "
            "template) with questions and comparisons. Only phrases people actually search. One per line, lowercase, "
            "no numbering.")}], task="fast", max_tokens=700, private=True)
    except Exception:
        return []
    lines = [re.sub(r"^[\-\d\.\)\s]+", "", x).strip().strip('"').lower() for x in (text or "").splitlines()]
    return [x for x in dict.fromkeys(lines) if 2 < len(x) < 80][:limit]


def youtube_count(q, store=None):
    key = env("YOUTUBE_API_KEY")
    if not key:
        return 0
    try:
        d = _get("https://www.googleapis.com/youtube/v3/search?" + urllib.parse.urlencode(
            {"part": "id", "q": q, "type": "video", "maxResults": 1, "key": key}))
        if store:
            store.count("youtube")
        return int((d.get("pageInfo") or {}).get("totalResults") or 0)
    except Exception:
        return 0


# ------------------------------------------------------------------------------------------------ site + domain
def pagespeed(url, mobile=False, store=None):
    q = urllib.parse.urlencode({"url": url, "strategy": "mobile" if mobile else "desktop"}) + "".join(
        f"&category={c}" for c in ("PERFORMANCE", "ACCESSIBILITY", "BEST_PRACTICES", "SEO"))
    if env("PAGESPEED_API_KEY"):
        q += "&key=" + urllib.parse.quote(env("PAGESPEED_API_KEY"))
    try:
        d = _get("https://www.googleapis.com/pagespeedonline/v5/runPagespeed?" + q, timeout=90)
        if store:
            store.count("pagespeed")
        return d.get("lighthouseResult")
    except Exception:
        return None


def page_rank(domains, store=None):
    """domain -> Open PageRank 0-10 (decimal). Free key at domcop.com/openpagerank."""
    key = env("OPENPAGERANK_API_KEY")
    domains = [d for d in dict.fromkeys(domains) if d][:100]
    if not key or not domains:
        return {}
    try:
        q = "&".join("domains%5B%5D=" + urllib.parse.quote(d) for d in domains)
        d = _get("https://openpagerank.com/api/v1.0/getPageRank?" + q, {"API-OPR": key})
        if store:
            store.count("openpagerank")
        return {r["domain"]: float(r.get("page_rank_decimal") or 0) for r in d.get("response", []) if r.get("domain")}
    except Exception:
        return {}


# ------------------------------------------------------------------------------------------------ exact volumes
def ads_configured():
    return all(env(k) for k in ("GOOGLE_ADS_DEVELOPER_TOKEN", "GOOGLE_ADS_CLIENT_ID", "GOOGLE_ADS_CLIENT_SECRET",
                                "GOOGLE_ADS_REFRESH_TOKEN", "GOOGLE_ADS_CUSTOMER_ID"))


def _ads_token():
    body = urllib.parse.urlencode({"client_id": env("GOOGLE_ADS_CLIENT_ID"), "client_secret": env("GOOGLE_ADS_CLIENT_SECRET"),
                                   "refresh_token": env("GOOGLE_ADS_REFRESH_TOKEN"), "grant_type": "refresh_token"}).encode()
    req = urllib.request.Request("https://oauth2.googleapis.com/token", data=body, method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310
        return json.loads(r.read())["access_token"]


def ads_volumes(keywords, location_code=2840, language="en", store=None):
    """Real Google search volumes from Keyword Planner (free with a Google Ads account + API developer token).
    keyword -> {search_volume, competition (LOW/MEDIUM/HIGH), competition_index 0-100, cpc, monthly_searches}."""
    if not ads_configured() or not keywords:
        return {}
    cid = env("GOOGLE_ADS_CUSTOMER_ID").replace("-", "")
    try:
        tok = _ads_token()
        d = _post(f"https://googleads.googleapis.com/v21/customers/{cid}:generateKeywordHistoricalMetrics",
                  {"keywords": list(keywords)[:1000], "geoTargetConstants": [f"geoTargetConstants/{location_code}"],
                   "language": f"languageConstants/{1000 if language == 'en' else 1003}",
                   "keywordPlanNetwork": "GOOGLE_SEARCH"},
                  {"Authorization": f"Bearer {tok}", "developer-token": env("GOOGLE_ADS_DEVELOPER_TOKEN"),
                   **({"login-customer-id": env("GOOGLE_ADS_LOGIN_CUSTOMER_ID")} if env("GOOGLE_ADS_LOGIN_CUSTOMER_ID") else {})})
        if store:
            store.count("google_ads")
    except Exception:
        return {}
    months = {m: i + 1 for i, m in enumerate(["JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE", "JULY", "AUGUST",
                                             "SEPTEMBER", "OCTOBER", "NOVEMBER", "DECEMBER"])}
    out = {}
    vals = [int((r.get("keywordMetrics") or {}).get("avgMonthlySearches") or 0) for r in d.get("results", [])]
    mode = env("GOOGLE_ADS_LIMITED_DATA", "auto").lower()
    # A non-spending account gets bucketed numbers. Say so with GOOGLE_ADS_LIMITED_DATA=1, or let "auto" spot it
    # (5+ keywords that are all exact powers of ten).
    limited = mode in ("1", "true", "yes", "on") or (mode == "auto" and len(vals) >= 5 and all(
        v in (0, 10, 100, 1000, 10000, 100000, 1000000) for v in vals))
    for r in d.get("results", []):
        m = r.get("keywordMetrics") or {}
        low, high = int(m.get("lowTopOfPageBidMicros") or 0), int(m.get("highTopOfPageBidMicros") or 0)
        out[r.get("text", "").lower()] = {
            "search_volume": int(m.get("avgMonthlySearches") or 0),
            "limited": limited,
            "competition": (m.get("competition") or "UNSPECIFIED").replace("UNSPECIFIED", "LOW"),
            "competition_index": int(m.get("competitionIndex") or 0),
            "cpc": round((low + high) / 2 / 1e6, 2) if high else None,
            "monthly_searches": [{"year": int(x.get("year") or 0), "month": months.get(x.get("month"), 0),
                                  "search_volume": int(x.get("monthlySearches") or 0)} for x in m.get("monthlySearchVolumes", [])],
        }
    return out


# ------------------------------------------------------------------------------------------------ Search Console
def gsc_configured():
    return all(env(k) for k in ("GSC_CLIENT_ID", "GSC_CLIENT_SECRET", "GSC_REFRESH_TOKEN"))


def _google_token(client_id, secret, refresh):
    body = urllib.parse.urlencode({"client_id": client_id, "client_secret": secret, "refresh_token": refresh,
                                   "grant_type": "refresh_token"}).encode()
    req = urllib.request.Request("https://oauth2.googleapis.com/token", data=body, method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310
        return json.loads(r.read())["access_token"]


def gsc_sites(token):
    d = _get("https://www.googleapis.com/webmasters/v3/sites", {"Authorization": f"Bearer {token}"})
    return [s["siteUrl"] for s in d.get("siteEntry", []) if s.get("permissionLevel") != "siteUnverifiedUser"]


def gsc_queries(days=28, store=None, row_limit=25000):
    """Every verified site's queries for the last `days` days: [{'query', 'impressions', 'clicks', 'position', 'site'}].
    Read-only scope (webmasters.readonly). Sites: GSC_SITES (comma list) or every site the account can see."""
    if not gsc_configured():
        return []
    import time as _t
    try:
        tok = _google_token(env("GSC_CLIENT_ID"), env("GSC_CLIENT_SECRET"), env("GSC_REFRESH_TOKEN"))
        sites = [x.strip() for x in env("GSC_SITES").split(",") if x.strip()] or gsc_sites(tok)
    except Exception:
        return []
    end = _t.strftime("%Y-%m-%d", _t.gmtime(_t.time() - 3 * 86400))       # Search Console lags ~2-3 days
    start = _t.strftime("%Y-%m-%d", _t.gmtime(_t.time() - (days + 3) * 86400))
    out = []
    for site in sites[:20]:
        try:
            d = _post("https://www.googleapis.com/webmasters/v3/sites/" + urllib.parse.quote(site, safe="") +
                      "/searchAnalytics/query",
                      {"startDate": start, "endDate": end, "dimensions": ["query"], "rowLimit": row_limit,
                       "dataState": "final"}, {"Authorization": f"Bearer {tok}"})
            if store:
                store.count("search_console")
        except Exception:
            continue
        for r in d.get("rows", []):
            out.append({"query": (r.get("keys") or [""])[0], "impressions": r.get("impressions", 0),
                        "clicks": r.get("clicks", 0), "position": r.get("position", 0), "site": site})
    return out


# ------------------------------------------------------------------------------------------------ paid fallback
def dataforseo(path, body, store=None):
    """The real DataForSEO, only with DATAFORSEO_LOGIN/PASSWORD AND SEODATA_DAILY_USD_CAP > 0 (default 0 = off)."""
    login, pw = env("DATAFORSEO_LOGIN"), env("DATAFORSEO_PASSWORD")
    cap = float(env("SEODATA_DAILY_USD_CAP", "0") or 0)
    if not (login and pw and cap > 0 and store):
        return None
    _, spent = store.used("dataforseo")
    if spent >= cap:
        return None
    auth = base64.b64encode(f"{login}:{pw}".encode()).decode()
    try:
        d = _post("https://api.dataforseo.com" + path, body, {"Authorization": f"Basic {auth}"}, timeout=90)
    except Exception:
        return None
    store.count("dataforseo", usd=float(d.get("cost") or 0))
    return d
