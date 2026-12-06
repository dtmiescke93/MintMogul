"""Product multiplier: one finished book -> many free listings across many marketplaces.

From each build (no extra cost, no ad money):
  1. Printable PDF edition         -> Etsy digital, Teachers Pay Teachers, Gumroad, Payhip, Shopify
  2. Classroom pack (license)      -> Teachers Pay Teachers, Etsy
  3. Free 5-page sample            -> lead magnet for Pinterest / email / communities (drives the paid sales)
  4. Merch art of the hero         -> stickers, kids tees, totes via Printify (print-on-demand, no inventory)
  5. Bundles of 3 books in an age band -> higher order value
  6. Pinterest pins (1000x1500)    -> Pinterest is the #1 free traffic source for printables
Every derivative becomes a normal opportunity, so the engine launches, markets and learns from it
like any other product. Derivatives link back to the build: nothing is redrawn.
"""
import json
from pathlib import Path

from .. import config

FORMATS = [
    # key, title template, avenue, price
    ("printable", "{theme} Coloring Pages Printable PDF - {n} Pages for Kids", "digital_products", 4.99),
    ("classroom", "{theme} Coloring Pages Classroom Pack - Ages {a0}-{a1}", "digital_products", 9.99),
    ("sticker", "Cute {hero} Sticker", "print_on_demand", 3.99),
    ("tee", "{hero} Kids T-Shirt", "print_on_demand", 19.99),
    ("tote", "{theme} Tote Bag for Kids", "print_on_demand", 18.99),
    ("mug", "{hero} Mug for Kids and Parents", "print_on_demand", 16.99),
    ("poster", "{theme} Kids Room Wall Art Poster", "print_on_demand", 17.99),
    ("puzzle", "{theme} Jigsaw Puzzle for Kids", "print_on_demand", 29.99),
    ("pillow", "{hero} Pillow for Kids Room", "print_on_demand", 24.99),
    ("blanket", "{theme} Plush Blanket for Kids", "print_on_demand", 44.99),
    ("notebook", "{theme} Kids Notebook", "print_on_demand", 16.99),
]


def _theme_name(listing):
    t = listing.get("title", "")
    for cut in (" Coloring Book", ":", " - "):
        if cut in t:
            return t.split(cut)[0].strip()
    return t[:40]


def derive(db, build_dir, product_id=None, formats=None):
    """Queue derivative products for a build. Returns number queued."""
    d = Path(build_dir)
    lst = json.loads((d / "listing.json").read_text())
    if lst.get("kind") not in ("story_coloring", "toddler_coloring", "kids_coloring", "activity_mix", "dot_to_dot", "mandala_kids"):
        return 0
    theme = _theme_name(lst)
    hero = (lst.get("subtitle") or "").replace("Join ", "").split(" on ")[0] if "Join " in (lst.get("subtitle") or "") else theme
    ages = lst.get("ages") or [3, 8]
    n_art = int(lst.get("art_pages") or 30)
    added = 0
    for key, tmpl, avenue, price in FORMATS:
        if formats and key not in formats:
            continue
        if not config.all_settings(db)["avenues"].get(avenue, True):
            continue
        title = tmpl.format(theme=theme, hero=hero, n=n_art, a0=ages[0], a1=ages[1])[:160]
        if db.one("SELECT id FROM opportunities WHERE lower(title)=lower(?)", (title,)):
            continue
        db.insert("opportunities", title=title, avenue=avenue, niche="parents" if avenue != "digital_products" else "parents & teachers",
                  source="multiplier", signal=.7, score=.82, est_price=price, est_cost=0, status="queued",
                  reason=f"derived from finished book {lst.get('build_id')} - zero extra cost",
                  data={"derived_from": lst.get("build_id"), "build_dir": str(d), "format": key, "parent_product": product_id})
        added += 1
    added += bundle(db)
    try:
        launch_pack(d, lst)
    except Exception:
        pass
    try:
        pins(d, lst)
    except Exception:
        pass
    if not (d / "merch_hero.png").exists():
        try:
            merch_art(d, lst)
        except Exception:
            pass
    return added


def bundle(db):
    """3 books in the same age band -> one bundle listing (higher order value, no new art)."""
    rows = db.q("SELECT build_id, title, dir FROM builds WHERE kind LIKE '%coloring%' AND title LIKE '%Coloring Book%' "
                "ORDER BY id DESC LIMIT 60")
    picks, seen = [], set()
    for r in rows:                       # three DIFFERENT themes, original books only (not derivative listings)
        th = r["title"].split(" Coloring")[0].strip().lower()
        if th not in seen and r["dir"] not in {p["dir"] for p in picks}:
            seen.add(th)
            picks.append(r)
        if len(picks) == 3:
            break
    if len(picks) < 3:
        return 0
    title = "Kids Coloring Bundle: " + ", ".join(r["title"].split(" Coloring")[0] for r in picks)
    title = title[:150]
    if db.one("SELECT id FROM opportunities WHERE lower(title)=lower(?)", (title,)):
        return 0
    db.insert("opportunities", title=title, avenue="digital_products", niche="parents", source="multiplier", signal=.7,
              score=.8, est_price=12.99, est_cost=0, status="queued", reason="bundle of 3 finished books",
              data={"bundle": [r["build_id"] for r in picks], "build_dir": picks[0]["dir"], "format": "bundle"})
    return 1


def _font(size):
    from PIL import ImageFont
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
              "C:/Windows/Fonts/arialbd.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except Exception:
            continue
    try:
        return ImageFont.load_default(size=size)
    except Exception:
        return ImageFont.load_default()


def pins(d, lst):
    """Three 1000x1500 Pinterest pins: cover pin, 'look inside' pin, free-sample pin."""
    from PIL import Image, ImageDraw
    d = Path(d)
    out = d / "pins"
    out.mkdir(exist_ok=True)
    cover = Image.open(d / "cover_front.png").convert("RGB")
    pages = [Image.open(p).convert("RGB") for p in sorted(d.glob("page_*.png"))[:4]]
    pal = lst.get("palette") or [[200, 170, 255], [40, 20, 70]]
    bg, ink = tuple(pal[0]), tuple(pal[1])
    title = lst.get("title", "")
    n = lst.get("art_pages") or 30
    made = []
    for k, (head, sub) in enumerate(((title, f"{n} cute pages - ages {lst['ages'][0]}-{lst['ages'][1]}"),
                                     ("Look inside!", title), ("FREE coloring pages", "Download 5 pages free"))):
        im = Image.new("RGB", (1000, 1500), bg)
        dr = ImageDraw.Draw(im)
        if k == 1 and pages:
            for i, pg in enumerate(pages[:4]):
                t = pg.resize((440, int(440 * pg.height / pg.width)))
                im.paste(t, (40 + (i % 2) * 480, 250 + (i // 2) * 600))
        else:
            src = cover if k == 0 or not pages else pages[0]
            t = src.resize((860, int(860 * src.height / src.width)))
            im.paste(t, (70, 250))
        dr.rectangle([0, 0, 1000, 230], fill=(255, 255, 255))
        words, lines, cur = head.split(), [], ""
        f = _font(64)
        for w in words:
            if dr.textlength(cur + " " + w, font=f) > 920 and cur:
                lines.append(cur)
                cur = w
            else:
                cur = (cur + " " + w).strip()
        lines.append(cur)
        for i, ln in enumerate(lines[:2]):
            dr.text((500, 70 + i * 72), ln, fill=ink, font=f, anchor="mm")
        dr.rectangle([0, 1380, 1000, 1500], fill=ink)
        dr.text((500, 1440), sub[:48], fill=(255, 255, 255), font=_font(44), anchor="mm")
        p = out / f"pin_{k + 1}.png"
        im.save(p)
        made.append(str(p))
    return made


def merch_art(d, lst, size=2400):
    """Transparent PNG of the colored cover hero for stickers/tees/totes (print-on-demand)."""
    from PIL import Image
    import numpy as np
    d = Path(d)
    src = Image.open(d / "cover_front.png").convert("RGB")
    w, h = src.size
    crop = src.crop((0, int(h * .2), w, int(h * .97)))         # the art band (skip the title)
    a = np.array(crop)
    bgc = a[5, 5].astype(int)
    diff = np.abs(a.astype(int) - bgc).sum(axis=2)
    alpha = np.where(diff < 30, 0, 255).astype("uint8")
    rgba = np.dstack([a, alpha])
    img = Image.fromarray(rgba, "RGBA")
    bb = img.getbbox()
    if bb:
        img = img.crop(bb)
    k = size / max(img.size)
    img = img.resize((int(img.width * k), int(img.height * k)), Image.LANCZOS)
    p = d / "merch_hero.png"
    img.save(p)
    return str(p)


def launch_pack(d, lst):
    """LAUNCH_PACK.md: copy-paste fields for every platform that has no listing API (KDP, Gumroad, Payhip,
    Teachers Pay Teachers, Redbubble). About 3 minutes per platform from a phone."""
    d = Path(d)
    k = lst.get("amazon_kdp", {})
    e = lst.get("etsy_printable", {})
    t = lst.get("teachers_pay_teachers", {})
    g = lst.get("gumroad_payhip_shopify_digital", {})
    L = [f"# Launch pack - {lst.get('title')}", "",
         "## Amazon KDP (paperback) - kdp.amazon.com > Create > Paperback",
         f"- Title: {k.get('title', lst.get('title'))}", f"- Subtitle: {k.get('subtitle', lst.get('subtitle', ''))}",
         f"- Author: {lst.get('author')}", "- Keywords (7 boxes):"] + [f"  {i + 1}. {kw}" for i, kw in enumerate(k.get("keywords", []))] + [
         f"- Categories: {', '.join(k.get('categories', []))}", f"- Reading age: {k.get('reading_age')}",
         f"- Price: ${k.get('list_price_usd')}", f"- Interior: interior.pdf  (trim {k.get('trim')}, {k.get('interior')}, no bleed)",
         "- Cover: cover_kdp.pdf", f"- AI content question: {k.get('ai_disclosure_answer')}", "",
         "## Etsy (digital download) - automatic if Etsy is connected, otherwise:",
         f"- Title: {e.get('title')}", f"- Tags: {', '.join(e.get('tags', []))}", f"- Price: ${e.get('price_usd')}",
         "- File: printable.pdf   Photos: cover_front.png + pins/*.png", "",
         "## Teachers Pay Teachers", f"- Title: {t.get('title')}", f"- Grades: {t.get('grades')}",
         f"- Tags: {', '.join(t.get('tags', []))}", f"- Price: ${t.get('price_usd')}", "- File: printable.pdf", "",
         "## Gumroad / Payhip (digital)", f"- Name: {g.get('name')}", f"- Price: ${g.get('price_usd')}", "- File: printable.pdf",
         "- Free version (lead magnet, price $0): sample_free.pdf", "",
         "## Redbubble / Teepublic (free POD marketplaces)", "- Upload merch_hero.png, title = hero name + theme, tags = Etsy tags", "",
         "## Pinterest (free traffic)", "- Post pins/pin_1.png, pin_2.png, pin_3.png linking to your best listing", "",
         "## Description (use everywhere)", g.get("description") or e.get("description", "")]
    (d / "LAUNCH_PACK.md").write_text("\n".join(str(x) for x in L))
