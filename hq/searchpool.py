"""Search pool: every free search API MintMogul has a key for, used as one big shared allowance.

    search(q, n)              results [{title, url, snippet, engine}] from the provider with the most free room left
    cached(q, n)              True when a fresh cached answer exists (costs nothing)
    allowance_today(share)    searches this caller may use today: free room left this month / days left x share
    status()                  each provider: configured, monthly cap, used this month

Providers (official APIs only, never scraped):
    google  Gemini Google-Search grounding  GOOGLE_SEARCH_API_KEY   4,500/mo (its own counter in hq.browser)
    tavily  Tavily                           TAVILY_API_KEY          1,000/mo free
    brave   Brave Search API                 BRAVE_API_KEY           ~1,000/mo (monthly free credit)
    serper  Serper (Google results)          SERPER_API_KEY          2,500 free once; 300/mo by default
    exa     Exa                              EXA_API_KEY             1,000/mo by default (free credit)
    jina    Jina search                      JINA_API_KEY            500/mo by default (free tokens)
Caps can be changed with SEARCH_CAP_<NAME> (e.g. SEARCH_CAP_SERPER=2500). Answers are cached for 14 days
(SEARCH_CACHE_DAYS), so the same question asked again by any bot is free.
"""
import calendar
import hashlib
import json
import os
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

UA = "MintMogul-search/1.0 (+https://github.com/dtmiescke93/MintMogul)"
CAPS = {"google": 4500, "tavily": 1000, "brave": 1000, "serper": 300, "exa": 1000, "jina": 500}
KEYS = {"google": "GOOGLE_SEARCH_API_KEY", "tavily": "TAVILY_API_KEY", "brave": "BRAVE_API_KEY",
        "serper": "SERPER_API_KEY", "exa": "EXA_API_KEY", "jina": "JINA_API_KEY"}
_lock = threading.Lock()


def _env(k, d=""):
    return (os.environ.get(k) or d).strip()


def _state_path():
    d = Path(_env("SEARCHPOOL_DIR") or Path(_env("MINTMOGUL_DATA", "/tmp")) / "searchpool")
    d.mkdir(parents=True, exist_ok=True)
    return d


def _load(name, default):
    p = _state_path() / name
    try:
        return json.loads(p.read_text())
    except Exception:
        return default


def _save(name, data):
    p = _state_path() / name
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data))
    tmp.replace(p)


def _month():
    return time.strftime("%Y-%m")


def cap(name):
    try:
        return int(_env(f"SEARCH_CAP_{name.upper()}", str(CAPS[name])))
    except ValueError:
        return CAPS[name]


def used(name):
    return int(_load("usage.json", {}).get(_month(), {}).get(name, 0))


def _count(name):
    with _lock:
        u = _load("usage.json", {})
        m = u.setdefault(_month(), {})
        m[name] = m.get(name, 0) + 1
        _save("usage.json", {_month(): m})


def configured():
    return [p for p in CAPS if _env(KEYS[p])]


def room(name):
    return max(0, cap(name) - used(name))


# ------------------------------------------------------------------------------------------------ providers
def _get(url, headers=None, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 fixed API hosts
        return json.loads(r.read().decode("utf-8", "replace") or "{}")


def _post(url, body, headers=None, timeout=30):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"User-Agent": UA, "Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310
        return json.loads(r.read().decode("utf-8", "replace") or "{}")


def _google(q, n):
    from hq import browser
    return browser.google(q, n)


def _tavily(q, n):
    from hq import browser
    return browser.tavily(q, n)


def _brave(q, n):
    d = _get("https://api.search.brave.com/res/v1/web/search?" + urllib.parse.urlencode({"q": q, "count": n}),
             {"X-Subscription-Token": _env("BRAVE_API_KEY"), "Accept": "application/json"})
    return [{"title": r.get("title", ""), "url": r.get("url", ""), "snippet": r.get("description", "")}
            for r in (d.get("web") or {}).get("results", [])]


def _serper(q, n):
    d = _post("https://google.serper.dev/search", {"q": q, "num": n}, {"X-API-KEY": _env("SERPER_API_KEY")})
    return [{"title": r.get("title", ""), "url": r.get("link", ""), "snippet": r.get("snippet", "")}
            for r in d.get("organic", [])]


def _exa(q, n):
    d = _post("https://api.exa.ai/search", {"query": q, "numResults": n, "contents": {"text": {"maxCharacters": 300}}},
              {"x-api-key": _env("EXA_API_KEY")})
    return [{"title": r.get("title") or "", "url": r.get("url", ""), "snippet": (r.get("text") or "")[:300]}
            for r in d.get("results", [])]


def _jina(q, n):
    d = _get("https://s.jina.ai/?" + urllib.parse.urlencode({"q": q}),
             {"Authorization": f"Bearer {_env('JINA_API_KEY')}", "Accept": "application/json",
              "X-Respond-With": "no-content"})
    return [{"title": r.get("title", ""), "url": r.get("url", ""), "snippet": r.get("description", "")}
            for r in (d.get("data") or [])][:n]


FN = {"google": _google, "tavily": _tavily, "brave": _brave, "serper": _serper, "exa": _exa, "jina": _jina}


# ------------------------------------------------------------------------------------------------ pool
def _key(q, n):
    return hashlib.sha256(f"{q.strip().lower()}|{n}".encode()).hexdigest()


def _cache_days():
    try:
        return float(_env("SEARCH_CACHE_DAYS", "14"))
    except ValueError:
        return 14.0


def cached(q, n=8):
    hit = _load("cache.json", {}).get(_key(q, n))
    return bool(hit and time.time() - hit["t"] < _cache_days() * 86400)


def search(q, n=8, fn=None):
    """Cached answer, else the configured provider with the most free room this month. Never raises."""
    k = _key(q, n)
    cache = _load("cache.json", {})
    hit = cache.get(k)
    if hit and time.time() - hit["t"] < _cache_days() * 86400:
        return hit["r"]
    fns = fn or FN
    order = sorted((p for p in configured() if room(p) > 0 and p in fns), key=lambda p: (-room(p) / max(1, cap(p)), -room(p)))
    for p in order:
        try:
            res = [dict(r, engine=r.get("engine") or p) for r in (fns[p](q, n) or []) if r.get("url")]
        except Exception:
            res = []
        if p != "google":                      # hq.browser.google keeps its own monthly counter
            _count(p)
        elif res:
            _count(p)
        if res:
            with _lock:
                cache = _load("cache.json", {})
                cache[k] = {"t": time.time(), "r": res[:n]}
                old = time.time() - _cache_days() * 86400     # expired answers are dead weight on disk
                cache = {kk: v for kk, v in cache.items() if v.get("t", 0) > old}
                if len(cache) > 20000:                       # keep the newest 15,000
                    cache = dict(sorted(cache.items(), key=lambda kv: kv[1]["t"])[-15000:])
                _save("cache.json", cache)
            return res[:n]
    return []


def search_every(q, n=8, fn=None):
    """Owner: use every search option. Asks EVERY configured provider that still has free room this month (cached
    answers reused for free). -> {provider: [results]}"""
    fns = fn or FN
    cache = _load("cache.json", {})
    out = {}
    for p in [p for p in configured() if p in fns]:
        k = _key(f"{p}|{q}", n)
        hit = cache.get(k)
        if hit and time.time() - hit["t"] < _cache_days() * 86400:
            out[p] = hit["r"]
            continue
        if room(p) <= 0:
            out[p] = []
            continue
        try:
            res = [dict(r, engine=r.get("engine") or p) for r in (fns[p](q, n) or []) if r.get("url")]
        except Exception:
            res = []
        if p != "google" or res:
            _count(p)
        out[p] = res[:n]
        if res:
            with _lock:
                c = _load("cache.json", {})
                c[k] = {"t": time.time(), "r": res[:n]}
                _save("cache.json", c)
    return out


def allowance_today(share=1.0):
    """Free searches the caller may use today so the month's free room lasts to month-end."""
    today = time.localtime()
    days_left = calendar.monthrange(today.tm_year, today.tm_mon)[1] - today.tm_mday + 1
    free = sum(room(p) for p in configured())
    return int(free / max(1, days_left) * share)


def status():
    return {p: {"configured": bool(_env(KEYS[p])), "cap": cap(p), "used": used(p), "room": room(p)} for p in CAPS}
