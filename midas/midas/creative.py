"""Ad creative factory: writes every ad itself, multiple angles per platform,
generates image prompts + free AI images (Pollinations, open source models),
and runs every ad through compliance before it can go live."""
import random
import urllib.parse

from . import guardrails, llm

PLATFORMS = ["meta", "tiktok", "pinterest", "google"]
ANGLES = ["pain-point", "transformation", "curiosity", "value-stack", "identity", "time-saver"]

TEMPLATES = {
    "pain-point": ("Still struggling with {pain}?", "{name} fixes it in minutes. Built for {niche}. Instant access."),
    "transformation": ("From chaos to control", "{niche_t}: {name} turns hours of work into a 5-minute routine."),
    "curiosity": ("The {niche} tool nobody talks about", "We packed everything into {name}. See why it's selling."),
    "value-stack": ("Everything you need. One price.", "{name}: done-for-you, ready today, only ${price}."),
    "identity": ("Made for {niche}, by people who get it", "{name} — because you deserve tools that fit how you work."),
    "time-saver": ("Get your weekends back", "{name} handles the boring part so {niche} can focus on what matters."),
}
CTAS = {"meta": "Shop Now", "tiktok": "Get it now", "pinterest": "Learn more", "google": "Buy today"}


def image_url(prompt, w=1080, h=1080):
    q = urllib.parse.quote(prompt[:300])
    return f"https://image.pollinations.ai/prompt/{q}?width={w}&height={h}&nologo=true&seed={random.randint(1, 99999)}"


def generate(product, n=6, offline=False, rng=None):
    name, niche = product["name"], product.get("niche") or "busy people"
    if offline:
        return _finalize(product, _template_creatives(product, n, rng), n)
    prompt = f"""Write {n} high-converting ad_creatives for "{name}" (niche: {niche}, price ${product.get('price', 0)}).
Mix platforms {PLATFORMS} and angles {ANGLES}. Platform-native tone. Honest claims only - no guarantees,
no fake reviews, no income or health claims, no brand names.
Return JSON {{"creatives":[{{"platform":"...","angle":"...","headline":"<=40 chars","body":"<=125 chars",
"cta":"...","image_prompt":"visual scene for an AI image model"}}]}}"""
    data = llm.ask_json(prompt, default={}, job="ad") or {}
    items = data.get("creatives", []) if isinstance(data, dict) else []
    from . import voice
    items = [voice.ad(c) for c in items if isinstance(c, dict)]      # humanizer gate, still inside ad length
    if len(items) < n:
        items += _template_creatives(product, n - len(items), rng)
    return _finalize(product, items, n)


def _finalize(product, items, n):
    name = product["name"]
    is_aff = product["avenue"] == "affiliate"
    out = []
    for c in items[:n]:
        ok, why, body = guardrails.check_ad(c.get("headline", ""), c.get("body", ""), is_aff)
        if not ok:
            continue
        ip = c.get("image_prompt") or f"clean modern product mockup of {name}, studio lighting, ad photography"
        plat = c.get("platform") if c.get("platform") in PLATFORMS else "meta"
        out.append({"platform": plat, "angle": c.get("angle") if c.get("angle") in ANGLES else "value-stack",
                    "headline": c.get("headline", "")[:60], "body": body[:200],
                    "cta": c.get("cta") or CTAS.get(c.get("platform"), "Shop Now"),
                    "image_prompt": ip, "image_url": image_url(ip)})
    return out


HOOKS = ["Stop scrolling if you're one of the {niche}", "Nobody tells {niche} this", "The 5-minute fix for {niche}",
         "What {niche} wish they had sooner", "Built for {niche}. Finally.", "This changed how {niche} work"]


def _template_creatives(product, n, rng=None, platform=None, angle=None):
    rng = rng or random
    name, niche = product["name"], product.get("niche") or "busy people"
    pain = rng.choice(["wasting hours", "disorganization", "overwhelm", "doing it the hard way"])
    res = []
    off = rng.randrange(len(ANGLES))
    for i in range(n):
        angle_i = angle or ANGLES[(i + off) % len(ANGLES)]
        plat = platform or PLATFORMS[(i + off) % len(PLATFORMS)]
        h, b = TEMPLATES[angle_i]
        if rng.random() < 0.4:
            h = rng.choice(HOOKS)
        fmt = dict(name=name, niche=niche, niche_t=niche.title(), price=product.get("price", 0), pain=pain)
        res.append({"platform": plat, "angle": angle_i, "headline": h.format(**fmt)[:60], "body": b.format(**fmt),
                    "cta": CTAS[plat],
                    "image_prompt": f"scroll-stopping {plat} ad visual for {name}, for {niche}, bold, high contrast, lifestyle"})
    return res


RESALE = {"dropshipping", "b2b_brokerage", "affiliate", "social_commerce_affiliate", "walmart_gap"}


def source_listing(product):
    """Goods made by someone else keep their real name and description: Walmart's catalog text or the
    distributor's own, word for word (owner rule 2026-12-12). Nothing is written or reworded."""
    d = product.get("data") or {}
    if isinstance(d, str):
        import json as _j
        try:
            d = _j.loads(d or "{}")
        except ValueError:
            d = {}
    src = d.get("walmart_gap") or d.get("source") or {}
    title = src.get("walmart_title") or src.get("title") or product["name"]
    desc = src.get("description") or src.get("walmart_description") or d.get("source_description") or title
    return {"title": title, "description": desc, "source_text": True,
            "tags": [w for w in title.lower().split() if len(w) > 3][:13]}


def listing_copy(product, offline=False):
    """Store listing: title, description, tags. Own products: LLM with template fallback. Resold goods: the
    source's exact text (source_listing)."""
    if product.get("avenue") in RESALE or product.get("niche") == "walmart_gap":
        return source_listing(product)
    d = None
    prompt = f"""Write a store listing for "{product['name']}" for {product.get('niche')}. Avenue: {product['avenue']}.
Return JSON {{"title":"<=80 chars, SEO","description":"benefit-led, 120-200 words, honest","tags":["13 tags"]}}"""
    try:
        from .replica import listing_lines
        prompt += listing_lines(product)
    except Exception:
        pass
    if not offline:
        d = llm.ask_json(prompt, default=None, job="listing")
    if isinstance(d, dict) and d.get("title"):
        from . import voice
        return voice.listing(d)                                       # humanizer gate on the description
    return {"title": product["name"][:80],
            "description": f"{product['name']} is built for {product.get('niche')}. Instant, practical and ready to use. "
                           f"Everything is laid out so you can start today without any setup.",
            "tags": [w for w in product["name"].lower().split() if len(w) > 3][:13]}


def breed(product, parents, n=2, offline=False, rng=None):
    """Evolve new ads from the best performers: keep the winning platform + angle,
    rewrite the hook. Returns creatives with parent_id/generation set."""
    rng = rng or random
    kids = []
    for i in range(n):
        par = parents[i % len(parents)]
        child = None
        if not offline:
            d = llm.ask_json(f"""This ad is our top performer for "{product['name']}" ({par['platform']}, {par['angle']} angle):
headline: {par['headline']}\nbody: {par['body']}
Write ONE new variant that keeps what works but tests a sharper hook. Honest claims only.
Return JSON {{"headline":"<=40 chars","body":"<=125 chars","image_prompt":"..."}}""", default=None)
            if isinstance(d, dict) and d.get("headline"):
                child = {"platform": par["platform"], "angle": par["angle"], **{k: d.get(k, "") for k in ("headline", "body", "image_prompt")}}
        if not child:
            child = _template_creatives(product, 1, rng, platform=par["platform"], angle=par["angle"])[0]
        fin = _finalize(product, [child], 1)
        if fin:
            fin[0]["parent_id"] = par["id"]
            fin[0]["generation"] = (par.get("generation") or 1) + 1
            kids.append(fin[0])
    return kids
