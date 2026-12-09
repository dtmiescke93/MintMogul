"""Listing optimizer: rewrites titles, keywords and tags from real mined buyer searches (demand.py).

Marketplace rules applied:
  * Amazon KDP: 7 backend keyword slots, 50 characters each, no words already in the title, no brand names.
  * Etsy: 13 tags, 20 characters each; title front-loads the best search phrase (140 chars max).
  * Teachers Pay Teachers / Gumroad / Payhip / Shopify: keyword-rich first sentence + tags.
"""
import re

from . import guardrails

STOP = {"a", "an", "the", "and", "or", "for", "of", "with", "to", "in", "on", "book", "books"}


def _clean(ph):
    return re.sub(r"[^a-z0-9 '&-]", "", ph.lower()).strip()


def kdp_keywords(title, phrases, extra=()):
    """7 slots x 50 chars, packed with phrases that add NEW words beyond the title."""
    tw = set(_clean(title).split())
    slots, used = [], set(tw)
    for ph in list(phrases) + list(extra):
        ph = _clean(ph)
        ok, _ = guardrails.check_product(ph, "", avenue="digital_products")
        new = [w for w in ph.split() if w not in used and w not in STOP]
        if not ok or not new:
            continue
        cand = " ".join(new) if len(ph) > 50 else ph
        for i, s in enumerate(slots):          # pack into an existing slot if it fits
            if len(s) + 1 + len(cand) <= 50:
                slots[i] = f"{s} {cand}"
                break
        else:
            if len(slots) < 7:
                slots.append(cand[:50])
        used |= set(new)
        if len(slots) == 7 and all(len(s) > 40 for s in slots):
            break
    return slots


def etsy_tags(phrases, base=()):
    tags = []
    for ph in list(base) + list(phrases):
        ph = _clean(ph)
        if len(ph) > 20:
            ph = " ".join(ph.split()[:3])[:20].strip()
        if ph and ph not in tags and guardrails.check_product(ph, "", avenue="digital_products")[0]:
            tags.append(ph)
        if len(tags) == 13:
            break
    return tags


def optimize(listing, phrases):
    """Return the listing with keyword-optimized fields for every platform (in place + returned)."""
    if not phrases:
        return listing
    title = listing.get("title", "")
    k = listing.get("amazon_kdp")
    if isinstance(k, dict):
        k["keywords"] = kdp_keywords(title, phrases, k.get("keywords", []))
    e = listing.get("etsy_printable")
    if isinstance(e, dict):
        e["tags"] = etsy_tags(phrases, e.get("tags", [])[:4])
        lead = phrases[0].title()
        if lead.lower() not in e.get("title", "").lower():
            e["title"] = f"{lead} | {e.get('title', title)}"[:140]
    t = listing.get("teachers_pay_teachers")
    if isinstance(t, dict):
        t["tags"] = etsy_tags(phrases)[:10]
    listing["seo_phrases"] = phrases[:20]
    return listing
