"""Replica engine: what customers hate about what already sells -> products that fix it, in every MIDAS line.

Built on the Replica skill by Jake Schincariol (MIT, github.com/Jakeschincariol/replica-skill): its review ranker
(every quote exact and linked, thin themes flagged), rebrand sweep, parity and listing checks.

How it fits MIDAS
  1. scout()       rotates through each product line's categories (coloring books, planners, shirts, pet gadgets,
                   courses, AI services, 'we buy houses' companies...), reads public review snippets (Reddit,
                   Trustpilot, Amazon, Etsy, G2, Capterra, App Store) found through search, ranks complaints with
                   category themes, and turns strong, well-sourced ones into opportunities in that line with a FIX
                   BRIEF (what to do differently + linked evidence + an angle).
  2. listings      the fix brief rides on the product: listing copy leads with how OUR product avoids those problems
                   (no claims about other sellers, never their names).
  3. learn()       products that sell credit their fix themes and line; the scout works winning lines first.
  4. own_reviews() our own customers' reviews go through the same ranker -> improvement tasks.
  5. real estate   sellers' complaints about cash-buyer companies (lowballs, pressure, ghosting) become rules the
                   negotiator follows (setting re_seller_pains).
  6. app clones    the full Replica build (Claude Code) only unlocks after $1,000 real revenue, with the owner's yes.
Rules: never fabricate, never copy what a product owns (designs, text, brand), never use a competitor's name.
"""
import json
import re
import time

LINES = {
    "digital_products": ["notion template", "budget spreadsheet", "canva template", "resume template",
                         "lightroom presets", "invoice template"],
    "print_on_demand": ["graphic t-shirt", "custom mug", "tote bag", "sticker pack", "greeting card", "wall art poster"],
    "dropshipping": ["pet water fountain", "posture corrector", "led strip lights", "car phone mount", "portable blender",
                     "massage gun"],
    "online_courses": ["online course", "excel course", "photoshop course"],
    "prompts_and_ai_tools": ["chatgpt prompt pack", "notion template", "canva template"],
    "ai_services": ["logo design service", "resume writing service", "video editing service"],
    "real_estate": ["we buy houses company", "cash home buyer", "real estate wholesaler"],
    "saas_micro_tools": ["Propwire", "PropStream", "DealMachine", "BatchLeads", "InvestorLift", "REsimpli",
                         "Calendly", "Linktree", "Jotform"],
}
SITES = ("reddit.com", "trustpilot.com", "amazon.com", "etsy.com", "g2.com", "capterra.com", "apps.apple.com")
PRICE = {"digital_products": 7, "print_on_demand": 24, "dropshipping": 34,
         "online_courses": 49, "prompts_and_ai_tools": 15, "ai_services": 79, "saas_micro_tools": 29}

EXTRA_THEMES = [
    ("quality", "Cheap materials, breaks or falls apart", [r"\bcheap(ly)?\b", r"\bflimsy\b", r"\bbroke\b", r"\bbroken\b",
                                                            r"\bfell apart\b", r"\bpoor quality\b", r"\bstopped working\b"]),
    ("paper", "Thin paper, ink bleeds through", [r"\bbleeds? through\b", r"\bthin paper\b", r"\bdouble.sided\b",
                                                 r"\bpaper (is|was) thin\b", r"\bmarkers? bleed\b"]),
    ("design_detail", "Designs too detailed, tiny spaces, or too simple", [r"\btoo (detailed|intricate|small|tiny|simple|basic)\b",
                                                                          r"\btiny spaces\b", r"\bblurry\b", r"\bpixelated\b"]),
    ("ink_print", "Hard to print, wastes ink, wrong size", [r"\bwaste(s|d)? ink\b", r"\bdoesn'?t print\b", r"\bwrong size\b",
                                                            r"\bnot printable\b", r"\bletter size\b"]),
    ("fit_shrink", "Runs small, shrinks, print cracks or fades", [r"\bshr(a|u)nk\b", r"\bruns small\b", r"\bcrack(ed|ing)?\b",
                                                                   r"\bfaded?\b", r"\bpeel(ed|ing)?\b"]),
    ("noise_battery", "Loud, weak battery, leaks, hard to clean", [r"\bloud\b", r"\bnoisy\b", r"\bbattery\b",
                                                                     r"\bhard to clean\b", r"\bleak(s|ed|ing)?\b"]),
    ("shipping", "Slow shipping, arrived damaged", [r"\bshipping\b", r"\barrived (damaged|broken|late)\b", r"\bnever arrived\b",
                                                    r"\btook (weeks|forever)\b"]),
    ("not_as_pictured", "Not as pictured, misleading listing", [r"\bnot as (pictured|described|shown)\b", r"\bmisleading\b",
                                                                  r"\blooks nothing like\b"]),
    ("fluff", "Fluff, nothing new, too basic", [r"\bfluff\b", r"\bnothing new\b", r"\btoo basic\b", r"\bfree on youtube\b",
                                                r"\bwaste of (time|money)\b"]),
    ("lowball", "Lowball offers, bait and switch", [r"\blow.?ball\w*\b", r"\bbait and switch\b", r"\bchanged the (price|offer)\b",
                                                    r"\bdropped (the|their) (price|offer)\b", r"\binsulting offer\b"]),
    ("pressure", "Pushy, spam calls and texts", [r"\bpushy\b", r"\bpressure\w*\b", r"\bharass\w*\b", r"\bspam\w*\b",
                                                 r"\bkept calling\b", r"\bnon.?stop (calls|texts)\b"]),
    ("communication", "Ghosted, slow replies, missed deadlines", [r"\bghost(ed)?\b", r"\bnever (heard|responded)\b",
                                                                   r"\bslow to respond\b", r"\bmissed (the )?deadline\b"]),
]
SAAS_UNLOCK = 1000.0


def _search(q, n=8):
    try:
        from hq import browser
        return browser.search(q, n)
    except Exception:
        return []


def collect_reviews(subject, search=None):
    """Public review snippets, copied exactly, each with its link (what the ranker requires)."""
    search = search or _search
    rows, seen = [], set()
    for site in SITES:
        for h in search(f"site:{site} {subject} review complaints", 6):
            url, text = h.get("url") or h.get("link") or "", (h.get("snippet") or "").strip()
            if not re.match(r"^https?://", url) or len(text) < 30 or text.lower() in seen:
                continue
            seen.add(text.lower())
            m = re.search(r"\b([1-5])(?:\.0)?\s*(?:/\s*5|out of 5|stars?)\b", text)
            rows.append({"line": len(rows) + 2, "source": site.split(".")[0], "url": url, "date": None,
                         "rating": float(m.group(1)) if m else None, "text": text})
    return rows


MIN_ROWS = 6                  # review snippets a category needs before its complaints are trusted


def reddit_rows(db, subject):
    """Complaints the Reddit buyer hunter saved (exact sentence + link) about products matching this category."""
    from .ad_spy import catalog, words
    want = words(subject)
    titles = {u: w for u, _, w in catalog(db)}
    out = []
    for upc, pains in (db.get_setting("reddit_pains") or {}).items():
        w = titles.get(upc, set())
        if len(want & w) < max(2, -(-len(want) * 2 // 3)):
            continue
        for p in pains:
            out.append({"line": 0, "source": "reddit", "url": p.get("url", ""), "date": None, "rating": None,
                        "text": p.get("text", "")})
    return [r for r in out if r["url"].startswith("https://") and len(r["text"]) >= 20]


def analyse(rows):
    from .replica_tools import reviews as R
    themes, req = R.load_themes()
    themes = themes + [{"id": i, "label": l, "kind": "complaint", "patterns": [re.compile(p, re.I) for p in ps]}
                       for i, l, ps in EXTRA_THEMES]
    return R.analyse(rows, themes, req)


def _real_revenue(db):
    return db.one("SELECT COALESCE(SUM(amount),0) s FROM ledger WHERE kind='revenue' AND simulated=0")["s"]


def _pairs(db):
    """Every (line, category); app clones only after real revenue; lines that already sold come first."""
    wins = db.get_setting("replica_wins") or {}
    out = [(line, c) for line, cats in LINES.items() for c in cats
           if not (line == "saas_micro_tools" and _real_revenue(db) < SAAS_UNLOCK)]
    out.sort(key=lambda p: -float(wins.get(f"line:{p[0]}", 0)))
    return out


def _brief(line, cat, res):
    strong = [t for t in res["themes"] if t["kind"] == "complaint" and not t["thin"]][:4]
    if not strong:
        return None
    return {"line": line, "category": cat, "fixes": [t["label"] for t in strong], "theme_ids": [t["id"] for t in strong],
            "evidence": [{"theme": t["label"], "count": t["count"], "sources": t["sources"], "quotes": t["quotes"][:2]}
                         for t in strong],
            "requests": [r["quote"] for r in res.get("requests", [])[:3]], "reviews": res["reviews"], "sources": res["sources"],
            "angle": f"{cat} made to avoid what buyers complain about most: {strong[0]['label'].lower()}"}


def scout(db, per_run=3, search=None):
    """Rotate through the lines' categories; strong, well-sourced complaints become opportunities with a fix brief."""
    pairs = _pairs(db)
    cur = int(db.get_setting("replica_cursor") or 0)
    batch = [pairs[(cur + i) % len(pairs)] for i in range(min(per_run, len(pairs)))] if pairs else []
    db.set_setting("replica_cursor", cur + len(batch))
    made = []
    for line, cat in batch:
        rows = collect_reviews(cat, search)
        rows += [dict(r, line=len(rows) + i + 2) for i, r in enumerate(reddit_rows(db, cat))]   # buyer hunter's finds
        if len(rows) < MIN_ROWS:
            continue
        b = _brief(line, cat, analyse(rows))
        if not b:
            continue
        if line == "real_estate":                      # seller pains -> negotiator + letter rules, not a product
            pains = db.get_setting("re_seller_pains") or {}
            for e in b["evidence"]:
                pains[e["theme"]] = {"count": e["count"], "sources": e["sources"], "ts": time.time()}
            db.set_setting("re_seller_pains", pains)
            continue
        generic = cat if line != "saas_micro_tools" else "real estate investor tool"
        title = f"{generic.title()} that fixes: {b['fixes'][0]}"[:120]
        if db.one("SELECT id FROM opportunities WHERE title=?", (title,)):
            continue
        oid = db.insert("opportunities", title=title, avenue=line, niche=generic, source="replica",
                        score=min(.92, .55 + .06 * len(b["fixes"])), est_price=PRICE.get(line, 29), status="queued",
                        data=json.dumps({"fix_brief": b}))
        made.append(oid)
        db.log("info", "replica", f"#{oid} {title}: {b['reviews']} reviews, {len(b['sources'])} sources")
    return {"opportunities": made}


def fix_brief(product):
    d = product.get("data")
    d = json.loads(d) if isinstance(d, str) else (d or {})
    return d.get("fix_brief")


def listing_lines(product):
    b = fix_brief(product)
    if not b:
        return ""
    return ("\nLead the description with how this product avoids these common problems (describe OUR product only, no "
            "claims about other sellers, no brand names): " + "; ".join(b["fixes"]))


def learn(db):
    """Fix themes and lines that turned into real sales get weighted up."""
    wins = db.get_setting("replica_wins") or {}
    for p in db.q("SELECT p.id, p.avenue, p.data, COALESCE(SUM(l.amount),0) rev FROM products p LEFT JOIN ledger l "
                  "ON l.product_id=p.id AND l.kind='revenue' AND l.simulated=0 GROUP BY p.id"):
        b = fix_brief(p)
        if not b or not p["rev"]:
            continue
        for t in b.get("theme_ids", []) + [f"line:{p['avenue']}"]:
            wins[t] = max(float(wins.get(t, 0)), float(p["rev"]))
    db.set_setting("replica_wins", wins)
    return wins


def own_reviews(db, csv_text):
    """Our own customers' reviews (CSV source,url,date,rating,text) -> what to fix, as tasks."""
    import csv
    import io
    from .board import Board
    rows = [{"line": i + 2, "source": r.get("source", ""), "url": r.get("url", ""), "date": None,
             "rating": float(r["rating"]) if (r.get("rating") or "").strip() else None, "text": r.get("text", "")}
            for i, r in enumerate(csv.DictReader(io.StringIO(csv_text))) if r.get("url") and r.get("text")]
    res = analyse(rows)
    for t in [t for t in res["themes"] if t["kind"] == "complaint"][:3]:
        Board(db).add_human_task("replica_fix", f"Our customers: {t['label']} ({t['count']} reviews): fix next version")
    return res


def build_task(db, opp_id):
    """App clones only: the Replica steps for Claude Code, after real revenue and the owner's yes."""
    from .board import Board
    if _real_revenue(db) < SAAS_UNLOCK:
        return {"error": f"app clones unlock after ${SAAS_UNLOCK:,.0f} real revenue"}
    o = db.one("SELECT * FROM opportunities WHERE id=?", (opp_id,))
    if not o:
        return {"error": "no such opportunity"}
    b = (json.loads(o.get("data") or "{}") or {}).get("fix_brief") or {}
    Board(db).add_human_task("replica_build", f"Claude Code: Replica build '{o['title'][:40]}'")
    return {"steps": ["/replica-plan (recon, architect, design, entrepreneur)", "/replica-build (build, backend, test, diff)",
                      "/replica-ship (brand, launch, deploy)"], "fixes": b.get("fixes"), "evidence": b.get("evidence", [])[:3],
            "rule": "features only; rebrand; sweep clean before deploy"}


def preflight(path, avoid, domains=(), colors=()):
    from .replica_tools import sweep
    hits = sweep.sweep(path, avoid=[a for a in avoid if a], domains=list(domains), colors=list(colors))
    return not hits, hits[:20]


def lint_listing(listing, avoid):
    from .replica_tools import listing as L
    return L.lint(listing, avoid=avoid)
