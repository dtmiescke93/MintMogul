"""Product hunter: live demand signals -> ideas -> scoring (with learned priors) -> compliance.

Signal sources are free and need no keys (Google Trends RSS, Reddit, Hacker News,
Product Hunt); Tavily is used if you add a key. If the network or LLM is down it
falls back to a generator that samples from what the brain has learned works,
so the hunt never stops and gets smarter over time.
"""
import json
import random
import re
import ssl
import urllib.request

from . import avenues, brain, config, guardrails, llm

_ctx = ssl.create_default_context()
UA = {"User-Agent": "Mozilla/5.0 (MIDAS research bot)"}

CITIES = ["Dallas", "Houston", "Phoenix", "Atlanta", "Tampa", "Charlotte", "Denver", "Nashville", "Austin", "Orlando",
          "Las Vegas", "Columbus", "Indianapolis", "Kansas City", "San Antonio", "Raleigh"]
DROP_VARIANTS = ["Pro", "Mini", "2-Pack", "Travel Edition", "Deluxe Set", "Rechargeable", "Foldable"]
REDDIT_SUBS = ["Entrepreneur", "sidehustle", "BuyItForLife", "shutupandtakemymoney", "ecommerce",
               "smallbusiness", "Etsy", "notion", "productivity", "gadgets", "dropship", "AmazonSeller"]
# how each avenue forms a product title
NICHE_MODE = {"digital_products": "niche", "print_on_demand": "niche", "ai_services": "niche", "lead_gen": "city",
              "dropshipping": "variant", "affiliate": "audience", "content_monetization": "audience",
              "saas_micro_tools": "audience", "stock_assets": "variant",
              "prompts_and_ai_tools": "audience", "online_courses": "audience", "memberships_newsletters": "audience",
              "freelance_gigs": "niche", "service_arbitrage": "niche", "b2b_brokerage": "city",
              "social_commerce_affiliate": "variant", "printables_3d_audio": "niche"}
STOP = {"for", "the", "a", "an", "and", "of", "in", "to", "with", "pack", "kit", "bundle", "set"}


def _get(url, timeout=12):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout, context=_ctx) as r:
        return r.read().decode("utf-8", "ignore")


def num(v, default=0.0):
    """Parse whatever an LLM returns for a number: 19, '19.99', '$19.99', '19-29', 'high'."""
    if isinstance(v, bool):
        return default
    if isinstance(v, (int, float)):
        return float(v) if v == v else default
    if isinstance(v, str):
        words = {"low": 0.25, "medium": 0.5, "moderate": 0.5, "high": 0.8, "very high": 0.9}
        if v.strip().lower() in words:
            return words[v.strip().lower()]
        m = re.findall(r"\d+(?:\.\d+)?", v.replace(",", ""))
        if m:
            vals = [float(x) for x in m[:2]]
            return sum(vals) / len(vals)
    return default


def fingerprint(title):
    toks = sorted(t for t in re.findall(r"[a-z0-9]+", title.lower()) if t not in STOP)
    return " ".join(toks)


def signals_google_trends():
    try:
        xml = _get("https://trends.google.com/trending/rss?geo=US")
        titles = re.findall(r"<title>(.*?)</title>", xml)[1:25]
        traffic = re.findall(r"<ht:approx_traffic>(.*?)</ht:approx_traffic>", xml)
        out = []
        for i, t in enumerate(titles):
            n = int(re.sub(r"[^\d]", "", traffic[i] if i < len(traffic) else "1000") or 1000)
            out.append({"term": t, "strength": min(1.0, n / 200000), "source": "google_trends"})
        return out
    except Exception:
        return []


def signals_reddit():
    """Not used: Reddit's robots file bars bots. Reddit demand comes through reddit_hunter (Apify)."""
    out = []
    for sub in random.sample(REDDIT_SUBS, 5):
        try:
            data = json.loads(_get(f"https://www.reddit.com/r/{sub}/top.json?t=week&limit=15"))
            for c in data["data"]["children"]:
                d = c["data"]
                out.append({"term": d["title"][:140], "strength": min(1.0, d.get("score", 0) / 5000), "source": f"reddit/r/{sub}"})
        except Exception:
            continue
    return out


def signals_hn():
    try:
        data = json.loads(_get("https://hn.algolia.com/api/v1/search?tags=show_hn&numericFilters=points>50"))
        return [{"term": h["title"][:140], "strength": min(1.0, h.get("points", 0) / 800), "source": "hackernews"}
                for h in data.get("hits", [])[:15]]
    except Exception:
        return []


def signals_producthunt():
    try:
        titles = re.findall(r"<title>(.*?)</title>", _get("https://www.producthunt.com/feed"))[1:20]
        return [{"term": t, "strength": 0.5, "source": "producthunt"} for t in titles]
    except Exception:
        return []


def signals_tavily(query="trending products to sell online this week"):
    key = config.secret("TAVILY_API_KEY")
    if not key:
        return []
    try:
        req = urllib.request.Request("https://api.tavily.com/search", method="POST",
                                     data=json.dumps({"api_key": key, "query": query, "max_results": 10}).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20, context=_ctx) as r:
            data = json.loads(r.read())
        return [{"term": x["title"][:140], "strength": 0.6, "source": "tavily"} for x in data.get("results", [])]
    except Exception:
        return []


def gather_signals():
    sigs = []
    for fn in (signals_google_trends, signals_hn, signals_producthunt, signals_tavily):
        sigs.extend(fn())
    return sigs


# ---------------------------------------------------------------------------
def ideate_llm(signals, enabled, n, learned_hint=""):
    sig_txt = "\n".join(f"- [{s['source']}] {s['term']}" for s in signals[:40]) or "- (no live signals)"
    prompt = f"""You are a ruthless product-research AI. From these live demand signals, propose {n} products
to sell online with ZERO upfront money and NO inventory. Allowed avenues: {", ".join(enabled)}.
Signals:
{sig_txt}
{learned_hint}
Think across EVERYTHING sellable online: physical goods (dropship / print-on-demand), digital files, books,
stock assets, prompts, courses, newsletters, software, freelance services, service arbitrage, B2B sourcing
commissions, affiliate and social-commerce commissions, lead generation.
Rules: legal only. Never another company's brand or character on a product we make; genuine branded goods are fine to resell. No health or income claims. Regulated goods are OK if legal (they get a compliance step).
Prefer fast-to-launch, high-margin, proven-demand items in specific niches.
Return JSON: {{"ideas":[{{"title":"...","avenue":"<one of allowed>","niche":"...","price":<usd number>,
"unit_cost":<usd number>,"competition":<0-1>,"why":"one sentence on demand evidence"}}]}}"""
    data = llm.ask_json(prompt, default={})
    ideas = data.get("ideas", []) if isinstance(data, dict) else []
    out = []
    for i in ideas:
        if not isinstance(i, dict) or i.get("avenue") not in enabled or not str(i.get("title", "")).strip():
            continue
        out.append({"title": str(i["title"]).strip()[:150], "avenue": i["avenue"], "niche": str(i.get("niche") or "")[:60],
                    "price": num(i.get("price")), "unit_cost": num(i.get("unit_cost")),
                    "competition": max(0.0, min(1.0, num(i.get("competition"), 0.5))),
                    "why": str(i.get("why") or "")[:200], "source": "llm"})
    return out


def ideate_generator(db, signals, enabled, n, rng):
    """Brain-guided generator: Thompson-samples avenues, niches and product types by what has won."""
    ideas = []
    hot = [s["term"] for s in signals if len(s["term"]) < 40][:10]
    for _ in range(n):
        av = brain.thompson_pick(db, "avenue", enabled, rng)
        prof = avenues.AVENUES[av]
        ptype = brain.thompson_pick(db, "ptype", [t.lower() for t in prof["types"]], rng).title()
        mode = NICHE_MODE.get(av, "niche")
        if mode == "city":
            niche = rng.choice(CITIES)
            title = f"{ptype} in {niche}"
        elif mode == "variant":
            niche = ""
            title = f"{ptype} {rng.choice(DROP_VARIANTS)}"
        elif mode == "audience":
            niche = brain.thompson_pick(db, "niche", avenues.NICHES, rng)
            title = f"{ptype} ({niche.title()})"
        else:
            niche = brain.thompson_pick(db, "niche", avenues.NICHES, rng)
            title = f"{ptype} for {niche.title()}"
        if hot and rng.random() < 0.15:
            title += f" - {rng.choice(hot)} angle"
        lo, hi = prof["price"]
        ideas.append({"title": title, "avenue": av, "niche": niche, "price": round(rng.uniform(lo, hi)) if hi else 0,
                      "unit_cost": prof["unit_cost"], "competition": round(rng.uniform(0.2, 0.9), 2),
                      "why": "sampled from learned winners + evergreen demand", "source": "generator"})
    return ideas


def score(idea, signal_strength, aggression, learned=1.0, rng=None):
    rng = rng or random
    prof = avenues.AVENUES[idea["avenue"]]
    price = num(idea.get("price")) or sum(prof["price"]) / 2 or 1
    cost = num(idea.get("unit_cost")) or prof["unit_cost"]
    if prof.get("cost_pct"):
        cost = max(cost, price * prof["cost_pct"])   # subcontracted delivery scales with price
    if "commission" in prof:
        margin = sum(prof["commission"]) / 2
        price, cost = price * margin, 0
    elif idea["avenue"] == "content_monetization":
        margin, price = 0.55, 0
    else:
        margin = max(0.0, (price - cost - price * prof["fee_pct"]) / price) if price else 0
    comp = max(0.0, min(1.0, num(idea.get("competition"), 0.5)))
    epc = price * prof["base_cvr"] * margin if price else 0.02
    roas_proxy = (epc / prof["base_cpc"]) if prof["base_cpc"] else 1.2
    fitv = prof.get("fit", {})
    organic_reach = (sorted(fitv.values())[-3:] and sum(sorted(fitv.values())[-3:]) / 3) if fitv else 0.4
    s = (0.22 * min(1.0, roas_proxy / 2.5) + 0.18 * margin + 0.15 * signal_strength
         + 0.12 * (1 - comp) + 0.13 * prof["speed"] + 0.20 * organic_reach)
    s *= (0.8 + 0.4 * aggression) * learned
    s += rng.uniform(-0.03, 0.03)
    return round(min(1.0, max(0.0, s)), 3), round(margin, 3), round(price, 2), round(cost, 2)


def hunt(db, n=None, offline=False, rng=None):
    """One full hunt. Returns number of new queued opportunities."""
    rng = rng or random
    s = config.all_settings(db)
    enabled = [k for k, v in s["avenues"].items() if v]
    if not enabled:
        db.log("warn", "hunter", "every avenue is switched off in Settings - nothing to hunt")
        return 0
    n = n or int(8 + 22 * s["aggression"])
    signals = [] if offline else gather_signals()
    if not offline:                                   # multi-source, de-faded trends + analyst concepts
        try:
            from . import market_intel
            signals += market_intel.signals_for_hunter(db)
        except Exception:
            pass
    if not offline:
        db.log("info", "hunter", f"gathered {len(signals)} live demand signals",
               sources=sorted({x['source'] for x in signals}))
    ideas = []
    if not offline:
        top = brain.summary(db).get("ptype", [])[:5]
        hint = ("Products like these have been WINNING for us, find more in this vein: " +
                ", ".join(t["key"] for t in top if t["lift"] > 1.1)) if top else ""
        ideas = []
        try:                                          # the council: several models, grounded, judged, critiqued
            from . import council
            if council.available():
                ideas = council.ideate(db, signals, enabled, n, hint)
        except Exception:
            ideas = []
        if len(ideas) < n // 2:
            ideas += ideate_llm(signals, enabled, n - len(ideas), hint)
    if len(ideas) < n // 2:
        ideas += ideate_generator(db, signals, enabled, n - len(ideas), rng)
    seen = {fingerprint(r["title"]) for r in db.q("SELECT title FROM opportunities ORDER BY id DESC LIMIT 4000")}
    seen |= {fingerprint(r["name"]) for r in db.q("SELECT name FROM products")}
    avg_sig = (sum(x["strength"] for x in signals) / len(signals)) if signals else 0.3
    threshold = 0.55 - 0.15 * s["aggression"]
    queued = 0
    for idea in ideas:
        fp = fingerprint(idea["title"])
        if fp in seen:
            continue
        seen.add(fp)
        ok, why = guardrails.check_product(idea["title"], idea.get("niche", ""), avenue=idea["avenue"])
        # Branded resale may be lawful, but a raw LLM idea is not proof of genuine,
        # authorized stock. Do not queue it until supplier evidence is verified.
        if ok and "brand goods:" in why:
            ok = False
            why = "brand resale held until genuine stock and an authorized/legitimate supplier are verified"
        lf = brain.lift(db, {"avenue": idea["avenue"], "niche": idea.get("niche"), "title": idea["title"],
                             "est_price": idea.get("price")})
        sc, margin, price, cost = score(idea, avg_sig, s["aggression"], lf, rng)
        status = "queued" if (ok and sc >= threshold) else "rejected"
        reason = idea.get("why", "") if ok else why
        if ok and sc < threshold:
            reason = f"score {sc} below bar {round(threshold, 2)}"
        elif ok and abs(lf - 1) > 0.05:
            reason += f" (learned lift x{lf:.2f})"
        db.insert("opportunities", title=idea["title"][:160], avenue=idea["avenue"], niche=idea.get("niche", ""),
                  source=idea.get("source", "llm"), signal=avg_sig, score=sc, est_margin=margin, est_price=price,
                  est_cost=cost, competition=num(idea.get("competition"), 0.5), status=status, reason=reason[:300])
        queued += status == "queued"
    prune(db)
    db.log("info", "hunter", f"hunt complete: {len(ideas)} ideas, {queued} queued for launch")
    return queued


def prune(db, keep=300):
    """Keep the queue fresh: only the best `keep` stay queued, the rest expire."""
    db.x("""UPDATE opportunities SET status='expired' WHERE status='queued' AND id NOT IN
            (SELECT id FROM opportunities WHERE status='queued' ORDER BY score DESC LIMIT ?)""", (keep,))
