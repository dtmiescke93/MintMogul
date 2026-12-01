"""Kids trend radar.

Watches what kids and parents are talking about (Google Trends, parenting/teacher communities,
optional Tavily search) plus the seasonal calendar, and turns every trend into the *generic*
theme underneath it. A hit superhero film -> "superheroes"; a viral ocean movie -> "under the sea";
a trending animal -> that animal. Brand and character names are only used to RECOGNISE a trend:
they never reach a title, a page or an ad (guardrails block them), because the books use MIDAS's
own original characters.
"""
import json
import re
import time

THEME_KEYWORDS = {
    "superheroes": ["superhero", "super hero", "hero", "marvel", "avengers", "spider", "batman", "superman", "justice league", "caped"],
    "dinosaurs": ["dinosaur", "dino", "t-rex", "trex", "jurassic", "raptor", "fossil"],
    "unicorns": ["unicorn", "rainbow", "sparkle"],
    "princesses": ["princess", "royal", "castle", "frozen", "disney princess", "queen", "tiara"],
    "mermaids": ["mermaid", "little mermaid", "moana", "sea princess"],
    "under the sea": ["ocean", "shark", "octopus", "whale", "nemo", "sea creatures", "aquarium", "finding"],
    "space": ["space", "rocket", "planet", "moon landing", "solar system", "eclipse", "nasa", "galaxy"],
    "astronauts": ["astronaut", "artemis", "spacewalk"],
    "puppies and kitties": ["puppy", "puppies", "kitten", "kitty", "paw patrol", "bluey", "dog show", "pet"],
    "farm friends": ["farm", "tractor", "barn", "cow", "pig", "sheep"],
    "forest friends": ["woodland", "forest", "fox", "bear", "owl", "camping"],
    "fairies": ["fairy", "fairies", "pixie", "tinker"],
    "dragons": ["dragon", "how to train", "wings of fire"],
    "knights and dragons": ["knight", "medieval", "renaissance faire"],
    "pirates": ["pirate", "treasure", "ship"],
    "robots": ["robot", "ai", "transformer", "wall-e", "lego robot"],
    "capybaras": ["capybara"],
    "axolotls": ["axolotl"],
    "jungle friends": ["jungle", "safari", "lion king", "monkey", "zoo", "elephant"],
    "winter fun": ["snow", "winter", "christmas", "snowman", "holiday", "penguin"],
    "birthday party": ["birthday", "party"],
    "community helpers": ["firefighter", "fire truck", "police", "doctor", "chef", "community helpers"],
    "ballet": ["ballet", "ballerina", "nutcracker", "dance"],
    "the three little pigs": ["three little pigs"],
    "the tortoise and the hare": ["tortoise and the hare"],
    "goldie and the three bears": ["goldilocks"],
}
KID_CONTEXT = ["kid", "child", "toddler", "preschool", "kindergarten", "family", "movie", "cartoon", "toy", "show",
               "parents", "son", "daughter", "classroom", "birthday", "baby"]
SUBREDDITS = ["Parenting", "toddlers", "Mommit", "daddit", "Teachers", "ScienceBasedParenting"]


def map_to_theme(text):
    t = (text or "").lower()
    best, hits = None, 0
    for theme, words in THEME_KEYWORDS.items():
        h = sum(1 for w in words if re.search(rf"\b{re.escape(w)}", t))
        if h > hits:
            best, hits = theme, h
    return best


def seasonal(month=None):
    from .stories import SEASONAL
    m = month or time.localtime().tm_mon
    nxt = m % 12 + 1
    return SEASONAL.get(m, []) + SEASONAL.get(nxt, [])   # this month and next (books take time to sell)


def gather(fetch=None):
    """Collect raw kid-related signals. fetch(url) -> text; injectable for tests/offline."""
    from .. import scanner
    fetch = fetch or scanner._get
    signals = []
    try:
        xml = fetch("https://trends.google.com/trending/rss?geo=US")
        for t in re.findall(r"<title>(.*?)</title>", xml)[1:40]:
            signals.append({"text": t, "source": "google_trends", "weight": 1.0})
    except Exception:
        pass
    for sub in SUBREDDITS:
        try:
            data = json.loads(fetch(f"https://www.reddit.com/r/{sub}/top.json?t=week&limit=40"))
            for c in data["data"]["children"]:
                d = c["data"]
                signals.append({"text": d.get("title", "") + " " + d.get("selftext", "")[:300], "source": f"reddit/r/{sub}",
                                "weight": min(3.0, 0.5 + d.get("score", 0) / 2000)})
        except Exception:
            continue
    try:
        for s in scanner.signals_tavily("what are kids obsessed with right now toys movies characters trend"):
            signals.append({"text": s["term"], "source": "tavily", "weight": 1.5})
    except Exception:
        pass
    return signals


def radar(db=None, fetch=None, signals=None):
    """Score every theme from live signals + season. Returns sorted list and stores it."""
    signals = signals if signals is not None else gather(fetch)
    scores, evidence = {}, {}
    for s in signals:
        t = s["text"].lower()
        theme = map_to_theme(t)
        if not theme:
            continue
        kid = s["source"].startswith("reddit") or any(k in t for k in KID_CONTEXT)
        w = s["weight"] * (1.0 if kid else 0.35)
        scores[theme] = scores.get(theme, 0) + w
        evidence.setdefault(theme, []).append(s["source"])
    for i, th in enumerate(seasonal()):
        # Seasonality is a prior, not a substitute for stronger observed demand.
        scores[th] = scores.get(th, 0) + (0.75 if i < 2 else 0.35)
        evidence.setdefault(th, []).append("season")
    for th in ("puppies and kitties", "dinosaurs", "princesses", "unicorns", "superheroes"):   # evergreen best-sellers
        scores[th] = scores.get(th, 0) + 0.6
        evidence.setdefault(th, []).append("evergreen")
    ranked = sorted(({"theme": k, "score": round(v, 2), "sources": sorted(set(evidence[k]))[:6]} for k, v in scores.items()),
                    key=lambda x: -x["score"])
    if db is not None:
        prev = {t["theme"]: t["score"] for t in (db.get_setting("_kid_trends") or {}).get("ranked", [])}
        for r in ranked:
            r["rising"] = r["score"] > prev.get(r["theme"], 0) * 1.3 + 0.5
        db.set_setting("_kid_trends", {"ts": time.time(), "ranked": ranked, "signals": len(signals)})
    return ranked


def to_opportunities(db, ranked, top=4, age_bands=((2, "toddlers"), (5, "kids ages 3-6"), (7, "kids ages 4-8"))):
    """Queue story coloring books for the hottest themes (printed via KDP/Lulu + printable PDF)."""
    from .. import guardrails
    added = 0
    for r in ranked[:top]:
        th = r["theme"]
        for age, label in age_bands:
            title = f"{th.title()} Coloring Book for {label.title()}"
            ok, _ = guardrails.check_product(title, "parents of toddlers" if age <= 3 else "parents", avenue="kdp_books")
            if not ok or db.one("SELECT id FROM opportunities WHERE lower(title)=lower(?)", (title,)):
                continue
            score = min(0.97, 0.62 + r["score"] / 20 + (0.08 if r.get("rising") else 0))
            db.insert("opportunities", title=title, avenue="kdp_books", niche="parents of toddlers" if age <= 3 else "parents",
                      source="kids-trend-radar", score=score, est_price=7.99, status="queued",
                      reason=f"trending kids theme ({', '.join(r['sources'][:3])}) - original characters", data={"age": age, "theme": th})
            added += 1
    return added
