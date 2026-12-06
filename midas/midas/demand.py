"""Demand miner: finds what real buyers type into search boxes, for free.

Sources (public autocomplete, no keys):
  * Amazon     completion.amazon.com/api/2017/suggestions  (all departments + books)
  * Google     suggestqueries.google.com (web)
  * YouTube    suggestqueries.google.com ds=yt (what people want to watch/learn)
  * eBay       autosug.ebay.com (what people want to buy used/new)
Paid tools like Helium 10 read the same Amazon endpoint; we just do it ourselves.

Method ("alphabet soup"): every seed is expanded with a-z and buyer modifiers. A phrase that appears
for many prefixes and in several marketplaces is a strong demand signal. Each phrase is mapped to the
avenue that can sell it (book, printable, print-on-demand, course, affiliate...) and queued as an
opportunity, ranked by demand, buyer intent and how cheap it is to make (no ad money needed).
"""
import json
import random
import re
import time
import urllib.parse

from . import config, guardrails

AMAZON = "https://completion.amazon.com/api/2017/suggestions?mid=ATVPDKIKX0DER&alias={alias}&prefix={q}&limit=11"
GOOGLE = "https://suggestqueries.google.com/complete/search?client=firefox&hl=en&q={q}"
YOUTUBE = "https://suggestqueries.google.com/complete/search?client=firefox&ds=yt&hl=en&q={q}"
EBAY = "https://autosug.ebay.com/autosug?kwd={q}&sId=0&_rs=1&_richres=1&callback=0"

# Seeds span everything MIDAS can make or sell with zero inventory and zero ad money.
SEEDS = {
    "kdp_books": ["coloring book for", "activity book for kids", "coloring book", "workbook for", "journal for",
                  "puzzle book for", "sticker book", "tracing book", "dot to dot", "maze book", "logbook",
                  "planner 2027", "sketchbook for", "word search for", "story book about"],
    "digital_products": ["printable", "template", "planner printable", "worksheets", "svg", "canva template",
                         "digital planner", "budget spreadsheet", "chore chart", "lesson plan", "flashcards printable",
                         "wall art printable", "party printable", "invitation template", "checklist printable"],
    "print_on_demand": ["shirt for", "funny shirt", "mug for", "sticker", "tote bag", "hoodie for", "gift for",
                        "teacher gift", "nurse gift", "dad gift", "mom gift", "poster for", "phone case",
                        "sweatshirt", "tumbler", "water bottle", "canvas wall art", "blanket", "throw pillow", "puzzle",
                        "hat", "beanie", "socks", "ornament", "dog bandana", "notebook", "coaster", "apron", "onesie",
                        "kids shirt", "desk mat", "mouse pad", "keychain", "calendar"],
    "online_courses": ["how to start", "how to make money", "learn", "beginner guide to", "course"],
    "prompts_and_ai_tools": ["chatgpt prompts for", "ai prompts", "midjourney prompts", "notion template"],
    "stock_assets": ["clipart", "coloring pages", "png bundle", "seamless pattern", "icons pack"],
    "affiliate": ["best", "review", "vs", "for beginners"],
}
INTENT = ["for kids", "for toddlers", "for adults", "for girls", "for boys", "gift", "printable", "book", "set", "bundle",
          "for teachers", "for women", "for men", "personalized", "funny", "cute", "2027", "christmas", "birthday"]
FORMAT_RULES = [   # (regex, avenue, est_price)
    (r"coloring book|activity book|workbook|puzzle book|word search|maze book|tracing|dot to dot|sticker book|logbook|story book|journal|sketchbook|notebook", "kdp_books", 7.99),
    (r"printable|template|worksheet|svg|planner|flashcard|chart|checklist|invitation|lesson plan|wall art|clipart|png|pattern|coloring pages", "digital_products", 4.99),
    (r"shirt|tee|mug|sticker|tote|hoodie|poster|phone case|sweatshirt|hat|blanket", "print_on_demand", 21.99),
    (r"prompt|notion|ai tool", "prompts_and_ai_tools", 9.0),
    (r"how to|learn|guide|course|tutorial", "online_courses", 27.0),
    (r"^best |review| vs ", "affiliate", 0.0),
]


def _fetch(url, fetch):
    try:
        return fetch(url)
    except Exception:
        return ""


def suggest(q, source, fetch, alias="aps"):
    qq = urllib.parse.quote(q)
    try:
        if source == "amazon":
            t = _fetch(AMAZON.format(q=qq, alias=alias), fetch)
            return [s["value"] for s in json.loads(t).get("suggestions", [])] if t else []
        if source in ("google", "youtube"):
            t = _fetch((GOOGLE if source == "google" else YOUTUBE).format(q=qq), fetch)
            return json.loads(t)[1] if t else []
        if source == "ebay":
            t = _fetch(EBAY.format(q=qq), fetch)
            m = re.search(r"\{.*\}", t or "", re.S)
            return (json.loads(m.group(0)).get("res", {}).get("sug", []) if m else [])
    except Exception:
        return []
    return []


def avenue_for(phrase):
    p = phrase.lower()
    for rx, av, price in FORMAT_RULES:
        if re.search(rx, p):
            return av, price
    return None, 0


def score_phrase(hits, phrase):
    """Demand x intent x zero-cost-to-make. 0..1"""
    n_src = len(hits["sources"])
    depth = min(1.0, hits["count"] / 6)
    best_rank = 1 - min(hits["best_rank"], 10) / 11
    p = phrase.lower()
    intent = min(1.0, .35 + .13 * sum(w in p for w in INTENT))
    words = len(p.split())
    longtail = 1.0 if 3 <= words <= 7 else .7          # long-tail = less competition, still real demand
    return round(min(.98, (.35 * depth + .25 * min(1, n_src / 3) + .2 * best_rank + .2 * intent) * longtail + .05), 3)


def mine(seeds=None, fetch=None, budget=160, rng=None, sources=("amazon", "google", "youtube", "ebay")):
    """Alphabet-soup expansion over seeds. `budget` caps HTTP calls per run. Returns {phrase: hits}."""
    from . import scanner
    fetch = fetch or scanner._get
    rng = rng or random
    seeds = seeds or [s for v in SEEDS.values() for s in v]
    rng.shuffle(seeds := list(seeds))
    found, calls = {}, 0
    for seed in seeds:
        prefixes = [seed + " "] + [f"{seed} {c}" for c in rng.sample("abcdefghijklmnoprstw", 5)]
        for pre in prefixes:
            for src in sources:
                if calls >= budget:
                    return found
                alias = "stripbooks" if (src == "amazon" and "book" in seed) else "aps"
                calls += 1
                for rank, ph in enumerate(suggest(pre, src, fetch, alias)):
                    ph = re.sub(r"\s+", " ", ph.strip().lower())
                    if len(ph) < 8 or len(ph) > 80:
                        continue
                    h = found.setdefault(ph, {"count": 0, "sources": set(), "best_rank": 99, "seed": seed})
                    h["count"] += 1
                    h["sources"].add(src)
                    h["best_rank"] = min(h["best_rank"], rank)
    return found


def to_opportunities(db, found, limit=40):
    """Queue the best phrases as opportunities (brand/trademark phrases are dropped by guardrails)."""
    s = config.all_settings(db)
    enabled = {k for k, v in s["avenues"].items() if v}
    ranked = []
    for ph, h in found.items():
        av, price = avenue_for(ph)
        if not av or av not in enabled:
            continue
        ok, _ = guardrails.check_product(ph, "", avenue=av)
        if not ok:
            continue
        ranked.append((score_phrase(h, ph), ph, av, price, h))
    ranked.sort(reverse=True)
    added = 0
    for sc, ph, av, price, h in ranked:
        if added >= limit:
            break
        title = ph.title() if av != "affiliate" else f"{ph.title()} - comparison guide"
        if db.one("SELECT id FROM opportunities WHERE lower(title)=lower(?)", (title,)):
            continue
        db.insert("opportunities", title=title[:160], avenue=av, niche=h["seed"], source="demand-miner", signal=sc,
                  score=sc, est_price=price, status="queued" if sc >= .5 else "rejected",
                  reason=f"real buyer searches on {', '.join(sorted(h['sources']))} ({h['count']} hits)",
                  data={"keyword": ph, "sources": sorted(h["sources"]), "hits": h["count"]})
        added += sc >= .5
    keep = [{"phrase": ph, "avenue": av, "score": sc, "sources": sorted(h["sources"])} for sc, ph, av, _, h in ranked[:400]]
    old = (db.get_setting("_keywords") or {}).get("ranked", [])
    merged = {k["phrase"]: k for k in old + keep}
    db.set_setting("_keywords", {"ts": time.time(), "ranked": sorted(merged.values(), key=lambda k: -k["score"])[:2000]})
    return added


def keywords_for(db, text, n=30):
    """Mined phrases related to a product (shares its key words), best first. Used by the listing optimizer."""
    def stem(w):
        return w[:-1] if w.endswith("s") and not w.endswith("ss") and len(w) > 4 else w
    words = {stem(w) for w in re.findall(r"[a-z]+", (text or "").lower())
             if len(w) > 3 and w not in ("book", "books", "kids", "with", "coloring", "pages", "for")}
    pool = (db.get_setting("_keywords") or {}).get("ranked", []) if db else []
    hits = [k["phrase"] for k in pool if words & {stem(w) for w in k["phrase"].split()}]
    return hits[:n]


def run(db, fetch=None, budget=None, rng=None):
    budget = budget or int(config.get(db, "demand_budget") or 160)
    winners = [r["niche"] or r["name"] for r in db.q("SELECT name, niche FROM products WHERE status IN ('winner','scaling') LIMIT 6")]
    seeds = None
    if winners:     # dig deeper where we already sell
        seeds = [w.split(" for ")[0][:40] for w in winners] + [s for v in SEEDS.values() for s in v]
    found = mine(seeds, fetch, budget, rng)
    return to_opportunities(db, found), len(found)
