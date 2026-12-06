"""Everything Printify can make, as options MIDAS can sell: apparel, drinkware, wall art, home, accessories, stationery,
kids and pets. The catalog comes from Printify's own API (every product type, refreshed weekly) and only product types
with a print provider located in the US are used (the owner sources from the US).

    kind_of(title)          -> which product kind an idea is ('mug', 'hoodie', 'poster'...), or None
    pick(kind, get)         -> (blueprint_id, provider_id) for that kind: a US provider, never abroad
    sellable(get)           -> every kind with a US-printed product type, for the dashboard and the agent
    design(text, path)      -> a clean, print-ready typography design (transparent PNG) when an idea has no art
    floor_price(cost)       -> a price that always leaves a profit over Printify's cost

Nothing here publishes anything; Printify.create_listing does that, and only in the owner's own shop.
"""
import json
import re
import time
from pathlib import Path

# kind -> (words that mean it in an idea's title, words to find it in Printify's catalog, starting price, group)
KINDS = {
    "tee": (("t-shirt", "tshirt", "tee", "shirt"), ("unisex heavy cotton tee", "unisex jersey short sleeve tee", "tee"), 22.99, "Apparel"),
    "kids_tee": (("kids shirt", "kids t-shirt", "kids tee", "youth tee", "toddler tee", "toddler shirt"), ("youth", "kids", "toddler short sleeve tee"), 19.99, "Kids"),
    "baby_bodysuit": (("onesie", "bodysuit", "baby shirt"), ("infant", "baby", "bodysuit"), 19.99, "Kids"),
    "long_sleeve": (("long sleeve",), ("long sleeve tee",), 27.99, "Apparel"),
    "hoodie": (("hoodie", "hooded"), ("heavy blend hooded sweatshirt", "hoodie"), 39.99, "Apparel"),
    "sweatshirt": (("sweatshirt", "crewneck", "pullover"), ("heavy blend crewneck sweatshirt", "crewneck sweatshirt"), 34.99, "Apparel"),
    "tank": (("tank top", "tank"), ("tank top",), 22.99, "Apparel"),
    "hat": (("hat", "cap", "trucker"), ("dad hat", "trucker", "cap"), 24.99, "Accessories"),
    "beanie": (("beanie",), ("beanie",), 22.99, "Accessories"),
    "socks": (("socks",), ("socks",), 15.99, "Apparel"),
    "mug": (("mug", "coffee cup"), ("ceramic mug", "mug 11oz", "mug"), 16.99, "Drinkware"),
    "travel_mug": (("travel mug",), ("travel mug",), 24.99, "Drinkware"),
    "tumbler": (("tumbler",), ("tumbler 20oz", "skinny tumbler", "tumbler"), 27.99, "Drinkware"),
    "water_bottle": (("water bottle", "bottle"), ("stainless steel water bottle", "water bottle"), 26.99, "Drinkware"),
    "poster": (("poster", "print", "wall art"), ("matte vertical posters", "poster"), 17.99, "Wall art"),
    "canvas": (("canvas",), ("canvas gallery wraps", "canvas"), 39.99, "Wall art"),
    "framed_poster": (("framed",), ("framed vertical poster", "framed"), 49.99, "Wall art"),
    "pillow": (("pillow", "cushion"), ("spun polyester square pillow", "pillow"), 24.99, "Home"),
    "blanket": (("blanket", "throw"), ("velveteen plush blanket", "blanket"), 44.99, "Home"),
    "towel": (("towel",), ("beach towel", "towel"), 29.99, "Home"),
    "coffee": (("whole bean coffee", "ground coffee", "coffee beans", "coffee 12 oz"), ("coffee", "whole bean", "ground coffee"), 19.99, "Coffee"),
    "candle": (("candle", "soy candle", "scented candle"), ("scented candle", "soy candle", "candle"), 24.99, "Home"),
    "ornament": (("ornament",), ("ceramic ornament", "ornament"), 14.99, "Home"),
    "coaster": (("coaster",), ("coaster",), 12.99, "Home"),
    "puzzle": (("puzzle", "jigsaw"), ("jigsaw puzzle", "puzzle"), 29.99, "Kids"),
    "phone_case": (("phone case", "iphone case", "case for iphone"), ("tough case", "phone case", "case"), 22.99, "Accessories"),
    "tote": (("tote", "tote bag"), ("tote bag",), 19.99, "Accessories"),
    "backpack": (("backpack",), ("backpack",), 49.99, "Accessories"),
    "sticker": (("sticker", "decal"), ("kiss-cut stickers", "sticker"), 4.99, "Stationery"),
    "notebook": (("notebook", "journal"), ("spiral notebook", "hardcover journal", "notebook", "journal"), 16.99, "Stationery"),
    "card": (("greeting card", "card"), ("greeting card", "card"), 6.99, "Stationery"),
    "postcard": (("postcard",), ("postcard",), 4.99, "Stationery"),
    "mouse_pad": (("mouse pad", "mousepad"), ("mouse pad",), 14.99, "Accessories"),
    "desk_mat": (("desk mat",), ("desk mat",), 29.99, "Accessories"),
    "laptop_sleeve": (("laptop sleeve",), ("laptop sleeve",), 29.99, "Accessories"),
    "keychain": (("keychain", "key chain"), ("keychain", "key ring"), 9.99, "Accessories"),
    "magnet": (("magnet",), ("magnet",), 7.99, "Home"),
    "apron": (("apron",), ("apron",), 26.99, "Home"),
    "pet_bandana": (("dog bandana", "pet bandana", "bandana"), ("pet bandana", "bandana"), 15.99, "Pets"),
    "pet_bowl": (("dog bowl", "pet bowl", "cat bowl"), ("pet bowl",), 22.99, "Pets"),
    "pet_bed": (("dog bed", "pet bed", "cat bed"), ("pet bed",), 49.99, "Pets"),
    "pet_tag": (("pet tag", "dog tag", "id tag"), ("pet tag",), 14.99, "Pets"),
    "bookmark": (("bookmark",), ("bookmark",), 6.99, "Stationery"),
    "calendar": (("calendar",), ("calendar",), 24.99, "Stationery"),
}
GENERIC_KIND = "tee"
WEEK = 7 * 86400


def _cache_path():
    from .db import DB_PATH
    return Path(DB_PATH).parent / "printify_catalog.json"


def _load():
    try:
        return json.loads(_cache_path().read_text())
    except (OSError, ValueError):
        return {"ts": 0, "blueprints": [], "us": {}}


def _save(c):
    try:
        p = _cache_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(c))
    except OSError:
        pass


def catalog(get, force=False):
    """Every product type Printify offers [{id, title, brand}], cached for a week."""
    c = _load()
    if force or not c["blueprints"] or time.time() - c["ts"] > WEEK:
        bps = get("https://api.printify.com/v1/catalog/blueprints.json") or []
        if bps:
            c = {"ts": time.time(), "blueprints": [{"id": b["id"], "title": b.get("title", ""), "brand": b.get("brand", "")}
                                                   for b in bps if b.get("id")], "us": c.get("us", {})}
            _save(c)
    return c


def kind_of(title):
    """The product kind an idea is about, by its words (longest match wins: 'travel mug' beats 'mug')."""
    t = " " + re.sub(r"[^a-z0-9 -]+", " ", (title or "").lower()) + " "
    best, blen = None, 0
    for kind, (words, _, _, _) in KINDS.items():
        for w in words:
            if f" {w} " in t or f" {w}s " in t:
                if len(w) > blen:
                    best, blen = kind, len(w)
    return best


def _candidates(blueprints, kind):
    _, terms, _, _ = KINDS[kind]
    seen, out = set(), []
    for term in terms:                    # the first (most specific) term wins; shortest title = the plain version
        hits = sorted((b for b in blueprints if term in b["title"].lower() and b["id"] not in seen),
                      key=lambda b: len(b["title"]))
        for b in hits[:6]:
            seen.add(b["id"])
            out.append(b)
    return out


def _us_provider(get, bp_id, cache):
    key = str(bp_id)
    if key in cache:
        return cache[key] or None
    provs = get(f"https://api.printify.com/v1/catalog/blueprints/{bp_id}/print_providers.json") or []
    us = [p["id"] for p in provs if str(((p.get("location") or {}).get("country")) or "").upper() in ("US", "USA")]
    cache[key] = us[0] if us else 0
    return cache[key] or None


def pick(kind, get):
    """(blueprint_id, provider_id, blueprint title) for a kind, printed in the US. Raises when none is."""
    kind = kind if kind in KINDS else GENERIC_KIND
    c = catalog(get)
    for b in _candidates(c["blueprints"], kind)[:8]:
        prov = _us_provider(get, b["id"], c["us"])
        if prov:
            _save(c)
            return b["id"], prov, b["title"]
    _save(c)
    raise ValueError(f"no US-printed Printify product for '{kind}'")


def sellable(get, check_us=False):
    """[{kind, group, price, blueprint}] for every kind Printify's catalog has (US provider checked when asked)."""
    c = catalog(get)
    out = []
    for kind, (_, _, price, group) in KINDS.items():
        cands = _candidates(c["blueprints"], kind)
        if not cands:
            continue
        row = {"kind": kind, "group": group, "price": price, "blueprint": cands[0]["title"]}
        if check_us:
            try:
                row["blueprint"] = pick(kind, get)[2]
            except ValueError:
                continue
        out.append(row)
    return out


def price_for(kind):
    return KINDS.get(kind, KINDS[GENERIC_KIND])[2]


def floor_price(cost_cents, margin=0.25, min_profit=4.0, fee=0.136, per_order=0.40):
    """Lowest price that still leaves a real profit after Printify's cost AND the marketplace's cut (eBay: 13.6% +
    $0.40 an order; Etsy's is lower): at least +25% of cost and $4 kept, ending in .99."""
    import math
    cost = (cost_cents or 0) / 100
    keep = max(cost * margin, min_profit)
    return round(math.ceil((cost + keep + per_order) / (1 - fee) + 0.01) - 0.01, 2)


def design(text, path, size=(4500, 5400), color=(20, 20, 20)):
    """Print-ready typography design: the phrase in bold, centered, wrapped, on a transparent background."""
    from PIL import Image, ImageDraw, ImageFont
    fonts = Path(__file__).parent / "assets" / "fonts"
    words = (text or "").strip().upper().split()[:14] or ["NORTHVALE"]
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    dr = ImageDraw.Draw(img)
    best = None
    for fs in range(900, 120, -30):              # biggest size where the wrapped phrase fits 86% of the width
        f = ImageFont.truetype(str(fonts / "Poppins-Bold.ttf"), fs)
        lines, cur = [], ""
        for w in words:
            t = (cur + " " + w).strip()
            if dr.textlength(t, font=f) <= size[0] * .86 or not cur:
                cur = t
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)
        lh = int(fs * 1.12)
        if all(dr.textlength(ln, font=f) <= size[0] * .9 for ln in lines) and lh * len(lines) <= size[1] * .7:
            best = (f, lines, lh)
            break
    f, lines, lh = best or (ImageFont.truetype(str(fonts / "Poppins-Bold.ttf"), 150), words, 170)
    y = (size[1] - lh * len(lines)) // 2
    for ln in lines:
        dr.text(((size[0] - dr.textlength(ln, font=f)) // 2, y), ln, font=f, fill=color + (255,))
        y += lh
    img = img.crop(img.getbbox() or (0, 0, *size))
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    img.save(path)
    return str(path)


def phrase_for(title, ask=None):
    """A short, original phrase for a typography design from an idea title (AI when available, title words if not)."""
    base = re.sub(r"\b(t-?shirt|tee|shirt|mug|hoodie|sweatshirt|poster|sticker|tote( bag)?|tumbler|for (men|women|kids)|"
                  r"gift|funny|cute)\b", " ", (title or ""), flags=re.I)
    base = " ".join(base.split())[:60] or (title or "")[:60]
    try:
        if ask is None:
            from . import llm
            ask = lambda p: llm.ask_json(p, default={})  # noqa: E731
        r = ask(f"Write one short original phrase (2-7 words) to print on a {title!r}. No brand names, no famous "
                f"quotes, no song lyrics, no characters. Reply JSON {{\"phrase\": \"...\"}}.") or {}
        ph = str(r.get("phrase") or "").strip().strip('"')
        if 2 <= len(ph.split()) <= 9 and len(ph) <= 60:
            return ph
    except Exception:  # noqa: BLE001
        pass
    return base
