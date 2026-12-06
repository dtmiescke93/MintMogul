"""Search-volume engine: Google's own numbers where any exist, a Bayesian estimate everywhere else.

Evidence (all from Google, all free), strongest first:
    planner_exact   Keyword Planner exact volume (Ads API on a spending account, or a CSV export)      sd 0.03
    gsc             Search Console impressions of one of YOUR pages for that query, turned into a       sd 0.12-0.40
                    volume by its average position (page 1 is seen on nearly every search; page 2 on few)
    planner_range   Keyword Planner's range on a non-spending account ("1K-10K"): a hard bound
Model, in log10(monthly searches):
    prior      ridge regression on keyword features (Wikipedia demand, words, intent), refit on all evidence
    neighbors  similar keywords that HAVE evidence (shared words), weighted by similarity
    direct     this keyword's own evidence
  -> precision-weighted fusion of the three, then truncated to the Planner range when one exists.
Output: volume, low/high (one standard deviation), confidence 0-1, and which evidence decided it.
"""
import csv
import io
import json
import math
import re
import time

BUCKETS = [(0, 0), (1, 100), (100, 1000), (1000, 10000), (10000, 100000), (100000, 1000000), (1000000, 10000000)]
SD = {"planner_exact": 0.03, "gsc_top": 0.12, "gsc_page1": 0.2, "gsc_page2": 0.4, "dataforseo": 0.05}
PRIOR = [2.6, 0.55, -0.35, 0.15]
PRIOR_SD = 0.75
TOKEN = re.compile(r"[a-z0-9]+")
STOP = {"a", "an", "the", "for", "of", "to", "and", "in", "on", "with", "my", "your", "at", "by", "from", "is"}


def content_words(kw):
    """Words that narrow a search (stop words like 'for' or 'the' barely change how many people type it)."""
    return max(1, len([w for w in TOKEN.findall((kw or "").lower()) if w not in STOP]))


def ensure(store):
    with store._db() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS evidence (keyword TEXT, source TEXT, volume REAL, sd REAL, features TEXT,
                                                 t REAL, PRIMARY KEY(keyword, source));
            CREATE TABLE IF NOT EXISTS ranges (keyword TEXT PRIMARY KEY, lo INTEGER, hi INTEGER, t REAL);
        """)


def norm(kw):
    return " ".join(TOKEN.findall((kw or "").lower()))


# ------------------------------------------------------------------------------------------------ evidence in
def add_evidence(store, keyword, source, volume, sd, features=None):
    ensure(store)
    kw = norm(keyword)
    if not kw or volume is None or volume < 0:
        return
    with store._db() as db:
        db.execute("INSERT OR REPLACE INTO evidence VALUES (?,?,?,?,?,?)",
                   (kw, source, float(volume), float(sd), json.dumps(features or {}), time.time()))


def attach_features(store, keyword, features):
    """Give evidence rows that lack features (Search Console, CSV imports) the keyword's features, so the prior
    regression can learn from them."""
    ensure(store)
    with store._db() as db:
        db.execute("UPDATE evidence SET features=? WHERE keyword=? AND (features IS NULL OR features='{}')",
                   (json.dumps(features), norm(keyword)))


def add_range(store, keyword, lo, hi):
    ensure(store)
    kw = norm(keyword)
    if kw and hi >= lo >= 0:
        with store._db() as db:
            db.execute("INSERT OR REPLACE INTO ranges VALUES (?,?,?,?)", (kw, int(lo), int(hi), time.time()))


def bucket_of(value):
    """A low-spend account's Planner value -> the range Google actually means."""
    for lo, hi in BUCKETS:
        if lo <= value < hi or (lo == hi == value):
            return lo, hi
    return BUCKETS[-1]


_NUM = re.compile(r"([\d.,]+)\s*([KkMm]?)")


def _num(txt):
    m = _NUM.search(txt or "")
    if not m:
        return None
    n = float(m.group(1).replace(",", ""))
    return int(n * {"k": 1e3, "m": 1e6}.get(m.group(2).lower(), 1))


def parse_planner_volume(cell):
    """'1K – 10K' -> (1000, 10000, False); '2,400' -> (2400, 2400, True); '' -> None."""
    cell = (cell or "").strip()
    if not cell or cell in ("-", "--"):
        return None
    parts = re.split(r"\s*[–—-]\s*", cell)
    if len(parts) == 2 and _num(parts[0]) is not None and _num(parts[1]) is not None:
        return _num(parts[0]), _num(parts[1]), False
    n = _num(cell)
    return (n, n, True) if n is not None else None


def import_planner_csv(store, data):
    """Keyword Planner 'Download keyword ideas' export (UTF-16 tab-separated, or UTF-8 CSV). Exact numbers become
    evidence; ranges become bounds. Returns counts."""
    if isinstance(data, bytes):
        text = data.decode("utf-16") if data[:2] in (b"\xff\xfe", b"\xfe\xff") else data.decode("utf-8-sig", "replace")
    else:
        text = data
    lines = text.splitlines()
    start = next((i for i, ln in enumerate(lines) if ln.lower().startswith("keyword")
                  and "avg. monthly searches" in ln.lower()), 0)
    body = "\n".join(lines[start:])
    dialect = "excel-tab" if "\t" in lines[start] else "excel"
    exact = ranged = 0
    for row in csv.DictReader(io.StringIO(body), dialect=dialect):
        kw = row.get("Keyword") or row.get("keyword") or ""
        vol = next((v for k, v in row.items() if k and k.lower().startswith("avg. monthly searches")), None)
        got = parse_planner_volume(vol)
        if not kw or not got:
            continue
        lo, hi, is_exact = got
        if is_exact:
            add_evidence(store, kw, "planner_exact", lo, SD["planner_exact"])
            exact += 1
        else:
            add_range(store, kw, lo, hi)
            ranged += 1
    return {"exact": exact, "ranges": ranged}


def gsc_to_volume(impressions_30d, position):
    """Search Console impressions (30 days) at an average position -> (monthly searches, sd, source) or None.
    Page 1 (pos <= 10) is shown on almost every search for the query; page 2 is seen on roughly 6% of them."""
    if impressions_30d <= 0 or position <= 0:
        return None
    if position <= 3:
        return impressions_30d, SD["gsc_top"], "gsc"
    if position <= 10:
        return impressions_30d / 0.9, SD["gsc_page1"], "gsc"
    if position <= 20:
        return impressions_30d / 0.06, SD["gsc_page2"], "gsc"
    return None


def add_gsc_rows(store, rows, days):
    """rows: [{'query', 'impressions', 'position'}] over `days` days. Returns how many became evidence."""
    n = 0
    for r in rows:
        got = gsc_to_volume(float(r.get("impressions") or 0) * 30 / max(1, days), float(r.get("position") or 0))
        if got:
            vol, sd, _ = got
            add_evidence(store, r.get("query", ""), "gsc", vol, sd)
            n += 1
    return n


# ------------------------------------------------------------------------------------------------ model
def _evidence(store):
    ensure(store)
    with store._db() as db:
        rows = db.execute("SELECT keyword, source, volume, sd, features FROM evidence").fetchall()
    best = {}
    for r in rows:                                      # per keyword keep the most precise evidence
        if r["keyword"] not in best or r["sd"] < best[r["keyword"]]["sd"]:
            best[r["keyword"]] = {"volume": r["volume"], "sd": r["sd"], "source": r["source"],
                                  "features": json.loads(r["features"] or "{}")}
    return best


def _x(f):
    return [1.0, math.log10((f.get("wiki") or 0) + 1), (f.get("words") or 1) - 1, f.get("commercial") or 0]


def fit_prior(store, ev=None):
    """Weighted ridge regression toward PRIOR on every keyword with evidence and features."""
    ev = ev if ev is not None else _evidence(store)
    rows = [(e["features"], e["volume"], e["sd"]) for e in ev.values() if e["features"]]
    if len(rows) < 12:
        return PRIOR
    try:
        import numpy as np
        X = np.array([_x(f) for f, _, _ in rows])
        y = np.array([math.log10(v + 1) for _, v, _ in rows])
        w = np.array([1 / (sd ** 2 + 0.05) for _, _, sd in rows])
        lam = 4.0 * w.mean()
        A = X.T @ (X * w[:, None]) + lam * np.eye(4)
        return [float(c) for c in np.linalg.solve(A, X.T @ (w * y) + lam * np.array(PRIOR))]
    except Exception:
        return PRIOR


def _sim(a, b):
    x, y = set(a.split()), set(b.split())
    return len(x & y) / max(1, len(x | y))


def neighbors(kw, ev, k=8):
    """log10 volume from similar keywords with evidence, adjusted for length differences. (mean, sd) or None."""
    cands = sorted(((s, k2) for k2 in ev if k2 != kw and (s := _sim(kw, k2)) >= 0.34), reverse=True)[:k]
    if not cands:
        return None
    n_kw = content_words(kw)
    vals, ws = [], []
    for s, k2 in cands:
        e = ev[k2]
        adj = math.log10(e["volume"] + 1) + PRIOR[2] * (n_kw - content_words(k2))  # longer phrase -> fewer searches
        vals.append(adj)
        ws.append(s ** 2 / (e["sd"] ** 2 + 0.05))
    mean = sum(v * w for v, w in zip(vals, ws)) / sum(ws)
    spread = math.sqrt(sum(w * (v - mean) ** 2 for v, w in zip(vals, ws)) / sum(ws))
    sd = max(0.25, 0.55 - 0.3 * max(s for s, _ in cands)) + spread / 2
    return mean, sd


def _range(store, kw):
    ensure(store)
    with store._db() as db:
        r = db.execute("SELECT lo, hi FROM ranges WHERE keyword=?", (kw,)).fetchone()
    return (r["lo"], r["hi"]) if r else None


def _truncate(mu, sd, lo, hi):
    """Median of a normal(mu, sd) truncated to [lo, hi] (log space)."""
    def cdf(x):
        return 0.5 * (1 + math.erf((x - mu) / (sd * math.sqrt(2))))
    a, b = cdf(lo), cdf(hi)
    if b - a < 1e-9:
        return lo if mu < lo else hi
    target = a + (b - a) / 2
    left, right = lo, hi
    for _ in range(60):
        mid = (left + right) / 2
        if cdf(mid) < target:
            left = mid
        else:
            right = mid
    return (left + right) / 2


def estimate(store, keyword, features, ev=None, coef=None):
    """-> {volume, low, high, confidence, source, parts}"""
    kw = norm(keyword)
    ev = ev if ev is not None else _evidence(store)
    coef = coef or fit_prior(store, ev)
    parts = []
    x = _x(features)
    parts.append(("prior", sum(c * v for c, v in zip(coef, x)), PRIOR_SD - (0.15 if features.get("wiki") else 0)))
    nb = neighbors(kw, ev)
    if nb:
        parts.append(("neighbors", nb[0], nb[1]))
    if kw in ev:
        e = ev[kw]
        parts.append((e["source"], math.log10(e["volume"] + 1), e["sd"]))
    if kw in ev and ev[kw]["sd"] <= 0.05:                # Google's exact number: use it as is
        mu, sd = math.log10(ev[kw]["volume"] + 1), ev[kw]["sd"]
    else:
        prec = [1 / sd ** 2 for _, _, sd in parts]
        mu = sum(m * p for (_, m, _), p in zip(parts, prec)) / sum(prec)
        sd = math.sqrt(1 / sum(prec))
    rng = _range(store, kw)
    if rng:
        lo, hi = math.log10(rng[0] + 1), math.log10(rng[1] + 1)
        mu = _truncate(mu, sd, lo, hi)
        sd = min(sd, (hi - lo) / 3.5 if hi > lo else 0.01)
        parts.append(("planner_range", None, None))
    vol = max(0, 10 ** mu - 1)
    low, high = max(0, 10 ** (mu - sd) - 1), 10 ** (mu + sd) - 1
    decided = max(parts[:-1] if rng else parts, key=lambda p: 1 / p[2] ** 2 if p[2] else 0)[0]

    def r(v):
        return int(round(v, -1 if v < 1000 else -2)) if v >= 10 else int(round(v))
    return {"volume": r(vol), "low": r(low), "high": r(high), "confidence": round(max(0.05, min(1.0, 1 - sd / 0.8)), 2),
            "source": decided if decided in SD or decided in ("gsc", "planner_exact") else
            ("planner_range" if rng else "estimate"), "parts": [p[0] for p in parts]}
