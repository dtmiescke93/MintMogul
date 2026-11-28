"""Book factory: builds sellable coloring / activity books and journals end to end.

Outputs per build (data/studio/<build_id>/):
  interior.pdf          8.5 x 11 in, print-ready (also sold as the printable PDF download)
  cover_kdp.pdf         full wrap cover for Amazon KDP (spine from page count, 0.125 in bleed)
  cover_lulu.pdf        full wrap cover for Lulu (spine from Lulu's 444 PPI paper)
  cover_front.png       front cover image for listings and ads
  page_01.png ...       page previews (also used by the video studio)
  listing.json          ready-to-paste listings for every platform + AI disclosure + print specs

Art is original and procedural by default (no AI, no copyright risk). Optional AI line art comes
from Open Higgsfield's Muapi backend (studio/higgsfield.py) and is disclosed as AI-generated.
"""
import json
import random
import re
import time
from pathlib import Path

from . import artgen, draw, font
from .draw import Page

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__import__("os").environ.get("MIDAS_DATA") or ROOT / "data") / "studio"

KINDS = {
    "toddler_coloring": {"label": "My First Coloring Book", "ages": (1, 4), "single_sided": True},
    "kids_coloring": {"label": "Coloring Book for Kids", "ages": (3, 8), "single_sided": True},
    "mandala_kids": {"label": "Easy Mandalas Coloring Book", "ages": (6, 12), "single_sided": True},
    "mazes": {"label": "Mazes Activity Book", "ages": (4, 10), "single_sided": False},
    "abc_tracing": {"label": "ABC Letter Tracing Workbook", "ages": (3, 6), "single_sided": False},
    "dot_to_dot": {"label": "Dot to Dot Activity Book", "ages": (4, 8), "single_sided": False},
    "activity_mix": {"label": "Big Activity Book", "ages": (4, 8), "single_sided": False},
    "story_coloring": {"label": "Story Coloring Book", "ages": (3, 8), "single_sided": True},
    "journal": {"label": "Lined Journal", "ages": None, "single_sided": False},
    "habit_tracker": {"label": "Habit Tracker Journal", "ages": None, "single_sided": False},
}
PALETTES = [((255, 214, 92), (40, 40, 60)), ((120, 200, 255), (20, 40, 80)), ((255, 150, 170), (60, 20, 40)),
            ((150, 225, 150), (20, 60, 30)), ((200, 170, 255), (40, 20, 70)), ((255, 180, 110), (70, 30, 10))]
LULU_POD_PACKAGE = "0850X1100BWSTDPB060UW444MXX"   # 8.5x11, B&W standard, perfect bound, 60# uncoated white, matte
KDP_SPINE_PER_PAGE = 0.002252                          # inches, white paper
LULU_PPI = 444


MIN_ART_PAGES = 30
COLORING_KINDS = ("story_coloring", "toddler_coloring", "kids_coloring", "mandala_kids", "dot_to_dot", "activity_mix", "mazes")
ART_ENGINE = {"mode": "procedural"}    # set by build_book(art_engine=...): procedural | hybrid | ai


def bonus_pages(kind, theme, cast, title):
    """Extras best-selling kids books include: a color-test page up front; a 'draw yourself' page and an
    award certificate at the back. They come ON TOP of the 30 story pages."""
    if kind not in ("story_coloring", "toddler_coloring", "kids_coloring"):
        return [], []
    from . import boldeasy, characters as C
    hero = (cast or {}).get("hero") or "your new friends"
    hs = (cast or {}).get("hero_species")
    # 1. color test page: big round swatches to try crayons and markers before coloring
    t = Page()
    boldeasy.frame(t, 5)
    t.label(306, 92, 30, "Test Your Colors Here!", True, True)
    for r_ in range(4):
        for c_ in range(3):
            x, y = 150 + c_ * 156, 190 + r_ * 125
            t.shape(boldeasy.circle_pts(x, y, 50), 4.5)
    t.label(306, 735, 14, "Try every crayon, pencil and marker on a circle first.", False, True)
    # 2. draw yourself with the hero
    dw = Page()
    boldeasy.frame(dw, 5)
    hero_mid = "the " + hero[4:] if hero.startswith("The ") else hero
    dw.label(306, 80, 24, f"Draw yourself with {hero_mid}!" if len(hero_mid) < 26 else "Draw yourself here!", True, True)
    if hs:
        try:
            C.critter(dw, hs, 500, 660, 170, pose="wave", expr="grin", flip=True)
        except Exception:
            pass
    dw.poly([(60, 664), (552, 664)], 3)
    # 3. award certificate
    cert = Page()
    boldeasy.frame(cert, 6)
    boldeasy.rounded_rect(60, 60, 552, 640, 20)
    cert.poly(boldeasy.rounded_rect(60, 60, 552, 640, 20), 3, True)
    cert.label(306, 150, 40, "SUPER COLORIST", True, True)
    cert.label(306, 200, 24, "AWARD", True, True)
    for k in range(5):
        boldeasy._star(cert, 146 + k * 80, 270, 30, 4)
    cert.label(306, 360, 16, "This award goes to", False, True)
    cert.line(140, 420, 472, 420, 2)
    short = title.split(":")[0].split(" Coloring Book")[0].split(" for ")[0][:34]
    cert.label(306, 470, 15, "for finishing the", False, True)
    cert.label(306, 505, 22, short, True, True)
    cert.label(306, 540, 15, "coloring book!", False, True)
    cert.label(170, 590, 12, "Date", False, True)
    cert.line(110, 570, 260, 570, 1.5)
    cert.label(440, 590, 12, "Signed", False, True)
    cert.line(370, 570, 520, 570, 1.5)
    return [t], [dw, cert]


def save_merch(page, path, px=2400):
    """Transparent PNG of the colored characters (print-on-demand design). Paper outside the outline -> transparent."""
    from PIL import Image
    import numpy as np
    from scipy import ndimage
    bb = page.bbox()
    pad = 14
    w, h = bb[2] - bb[0] + 2 * pad, bb[3] - bb[1] + 2 * pad
    k = px / max(w, h)
    moved = draw.Page(w * k, h * k)
    _transform(page, (-bb[0] + pad) * k, (-bb[1] + pad) * k, k, moved)
    r = draw.render_raster(moved, int(moved.w))
    a = np.frombuffer(bytes(r.px), dtype=np.uint8).reshape(r.h, r.w, 3)
    white = (a > 245).all(axis=2)
    lab, _ = ndimage.label(white)
    edge = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}
    outside = np.isin(lab, list(edge))
    rgba = np.dstack([a, np.where(outside, 0, 255).astype(np.uint8)])
    Image.fromarray(rgba, "RGBA").save(path)
    return path


def story_theme_for(name):
    from . import stories, trends
    n = name.lower()
    for t in list(stories.FAIRY_TALES) + list(stories.THEMES):
        if t in n:
            return t
    return trends.map_to_theme(n)


def kind_for(product_name):
    n = product_name.lower()
    if "coloring" in n and story_theme_for(n):
        return "story_coloring"
    for k, words in (("abc_tracing", ("tracing", "abc", "alphabet", "letter")), ("mazes", ("maze",)),
                     ("dot_to_dot", ("dot to dot", "connect the dots", "dot-to-dot")), ("mandala_kids", ("mandala",)),
                     ("toddler_coloring", ("toddler", "first coloring", "preschool coloring")),
                     ("activity_mix", ("activity book", "activity printable", "workbook", "worksheets")),
                     ("habit_tracker", ("habit",)), ("journal", ("journal", "logbook", "log book", "notebook", "planner")),
                     ("kids_coloring", ("coloring",))):
        if any(w in n for w in words):
            return k
    return None


def _slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:50] or "book"


def ai_story_pages(pages, age, out_dir, seed=0, ratio=1.0, log=None):
    """Swap story pages for free AI art where the AI page passes the same spacing checks (hybrid mode)."""
    from . import aiart
    if not aiart.engines():
        return pages, 0
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    out, used = [], 0
    step = max(1, round(1 / max(ratio, 0.01)))
    for i, pg in enumerate(pages):
        meta = getattr(pg, "meta", None)
        if not meta or i % step:
            out.append(pg)
            continue
        new, info = aiart.make_page(aiart.subject_of(meta), meta["caption"], age, str(Path(out_dir) / f"ai_{i:02d}.jpg"),
                                    seed=seed + i * 7)
        if log:
            log(f"AI page {i + 1}: {'used ' + info.get('engine', '') if new else 'kept MIDAS art'}")
        if new:
            new.meta = meta
            used += 1
        out.append(new or pg)
        if not new and info["attempts"] and all("error" in a for a in info["attempts"]) and used == 0 and i > 2:
            out += pages[i + 1:]          # engine down: stop trying, keep MIDAS's own art
            break
    return out, used


def art_pages(kind, n, rng, age, theme_objects=None, ai_images=None, theme=None, cast_out=None, avoid_fps=None):
    names = theme_objects or list(artgen.OBJECTS)
    pages = []
    if kind == "story_coloring":
        from . import stories
        pages, cast = stories.story_pages(theme or "puppies and kitties", n, seed=rng.randrange(10 ** 6), age=age, avoid=avoid_fps)
        if cast_out is not None:
            cast_out.update(cast)
        if ART_ENGINE["mode"] in ("ai", "hybrid") and ART_ENGINE.get("dir"):
            pages, used = ai_story_pages(pages, age, ART_ENGINE["dir"], seed=rng.randrange(10 ** 6), ratio=ART_ENGINE.get("ratio", 1.0),
                                         log=ART_ENGINE.get("log"))
            if cast_out is not None:
                cast_out["ai_pages"] = used
        return pages
    ai_images = list(ai_images or [])
    if kind in ("toddler_coloring", "kids_coloring"):
        order = rng.sample(names, len(names))
        for i in range(n):
            if ai_images and i % 2 == 1:      # interleave AI pages when provided
                pg = Page()
                pg.image(ai_images.pop(0), 56, 66, 500, 660)
                pages.append(pg)
            elif kind == "kids_coloring" and i % 3 == 2:
                pages.append(artgen.scene_page(rng, names))
            else:
                pages.append(artgen.object_page(order[i % len(order)], word=(kind == "toddler_coloring" or age <= 5)))
    elif kind == "mandala_kids":
        pages = [artgen.mandala_page(rng, age) for _ in range(n)]
    elif kind == "mazes":
        pages = [artgen.maze_page(rng, min(12, age + i // 8)) for i in range(n)]
    elif kind == "abc_tracing":
        letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        pages = [artgen.tracing_page(letters[i % 26]) for i in range(max(n, 26))]
    elif kind == "dot_to_dot":
        shapes = list(artgen.OUTLINES)
        pages = [artgen.dot_page(rng, shapes[i % len(shapes)], n=12 + (i // len(shapes)) * 6) for i in range(n)]
    elif kind == "activity_mix":
        gens = [lambda i: artgen.maze_page(rng, age), lambda i: artgen.object_page(rng.choice(names), True),
                lambda i: artgen.dot_page(rng, rng.choice(list(artgen.OUTLINES))), lambda i: artgen.mandala_page(rng, age),
                lambda i: artgen.tracing_page("ABCDEFGHIJKLMNOPQRSTUVWXYZ"[i % 26])]
        pages = [gens[i % len(gens)](i) for i in range(n)]
    elif kind == "habit_tracker":
        pages = [artgen.lined_page(rng, "habit") for _ in range(n)]
    else:
        pages = [artgen.lined_page(rng, "journal") for _ in range(n)]
    return pages


def _front_matter(title, author, kind, ai_used):
    year = time.strftime("%Y")
    t = Page()
    t.label(306, 300, 30, title[:48], True, True)
    if KINDS[kind]["ages"]:
        t.label(306, 420, 18, "This book belongs to:", False, True)
        t.line(156, 480, 456, 480, 1.5)
    c = Page()
    lines = [f"(c) {year} {author}. All rights reserved.", "No part of this book may be reproduced without permission.",
             "Illustrations: original artwork." + (" Some illustrations were created with AI tools." if ai_used else ""),
             "Crayons, colored pencils or markers recommended. Place a sheet behind the page when using markers."
             if KINDS[kind]["ages"] else ""]
    for i, ln in enumerate([x for x in lines if x]):
        c.label(60, 660 + i * 18, 9, ln)
    return [t, c]


def _transform(src, dx, dy, sc, dst):
    for op in src.ops:
        k = op[0]
        if k == "poly":
            dst.ops.append(("poly", [(dx + x * sc, dy + y * sc) for x, y in op[1]], op[2] * sc, op[3],
                            (op[4][0] * sc, op[4][1] * sc) if op[4] else None))
        elif k == "circle":
            dst.ops.append(("circle", dx + op[1] * sc, dy + op[2] * sc, op[3] * sc, op[4] * sc))
        elif k == "ellipse":
            dst.ops.append(("ellipse", dx + op[1] * sc, dy + op[2] * sc, op[3] * sc, op[4] * sc, op[5] * sc))
        elif k == "dot":
            dst.ops.append(("dot", dx + op[1] * sc, dy + op[2] * sc, op[3] * sc) + tuple(op[4:5]))
        elif k == "shape":
            dst.ops.append(("shape", [(dx + x * sc, dy + y * sc) for x, y in op[1]], op[2] * sc, op[3]))
        elif k == "fillrect":
            dst.ops.append(("fillrect", dx + op[1] * sc, dy + op[2] * sc, op[3] * sc, op[4] * sc, op[5]))


def front_panel(title, subtitle, ages, hero, palette, w=612, h=792, ox=0, oy=0, page=None):  # noqa: C901
    """Front cover design (used for PDF covers and PNG thumbnails)."""
    bg, ink = palette
    p = page or Page(w, h)
    p.fillrect(ox, oy, w, h, bg)
    rng = random.Random(len(title))
    for _ in range(10 if ages else 0):     # decorative outline stars (kids books only) along the bottom corners, clear of title and age badge
        x = ox + rng.choice([rng.uniform(20, w / 2 - 95), rng.uniform(w / 2 + 95, w - 20)])
        y = oy + rng.uniform(705, 770)
        p.poly(artgen.star_pts(x, y, rng.uniform(8, 15)), 2, True)
    heroes = hero if isinstance(hero, list) else [hero]
    colored = len(heroes) == 1 and any(op[0] == "fillrect" for op in heroes[0].ops[:1])
    if not colored:
        p.fillrect(ox + 40, oy + 210, w - 80, 470, (255, 255, 255))
    if len(heroes) >= 4:
        cw, ch = (w - 80) / 2, 470 / 2
        for i, hp in enumerate(heroes[:4]):
            sc = min(cw / hp.w, ch / hp.h) * 0.98
            _transform(hp, ox + 40 + (i % 2) * cw + (cw - hp.w * sc) / 2, oy + 210 + (i // 2) * ch + (ch - hp.h * sc) / 2, sc, p)
        p.line(ox + 40 + cw, oy + 215, ox + 40 + cw, oy + 675, 1.5).line(ox + 45, oy + 210 + ch, ox + w - 45, oy + 210 + ch, 1.5)
    elif colored:          # best-seller style: full-bleed color art, character huge, title on a banner
        hp = heroes[0]
        sc = w / hp.w
        _transform(hp, ox, oy + 120, sc, p)
        p.fillrect(ox, oy + 120 + (hp.h - 30) * sc, w, h, (255, 250, 235))   # tidy bottom edge
        p.fillrect(ox, oy, w, 140, bg)                                       # title band
        p.poly([(ox, oy + 140), (ox + w, oy + 140)], 4)
    else:
        hp = heroes[0]
        _transform(hp, ox + 40 + (w - 80 - 470 * hp.w / hp.h) / 2, oy + 210, 470 / hp.h, p)
    size = 40 if len(title) <= 22 else 32 if len(title) <= 32 else 28
    words, lines, cur = title.split(), [], ""
    for wd in words:
        if max(font.width(cur + " " + wd, size * .75), len(cur + " " + wd) * size * .66) > w - 60 and cur:
            lines.append(cur)
            cur = wd
        else:
            cur = (cur + " " + wd).strip()
    lines.append(cur)
    lines = lines[:3]
    y0 = 70 - (len(lines) - 1) * (size + 6) / 2 + size * .3
    for i, ln in enumerate(lines):
        p.label(ox + w / 2, oy + y0 + i * (size + 6), size, ln, True, True)
    if subtitle and not colored:
        p.label(ox + w / 2, oy + 200, 14, subtitle[:70], False, True)
    elif subtitle:
        p.fillrect(ox + 70, oy + 150, w - 140, 28, (255, 255, 255))
        p.label(ox + w / 2, oy + 170, 15, subtitle[:70], True, True)
    if ages and colored:
        p.fillrect(ox + w - 160, oy + 712, 130, 44, bg)
        p.poly([(ox + w - 160, oy + 712), (ox + w - 30, oy + 712), (ox + w - 30, oy + 756), (ox + w - 160, oy + 756)], 3, True)
        p.label(ox + w - 95, oy + 741, 19, f"Ages {ages[0]}-{ages[1]}", True, True)
    elif ages:
        p.fillrect(ox + w / 2 - 70, oy + 700, 140, 40, (255, 255, 255))
        p.label(ox + w / 2, oy + 727, 18, f"Ages {ages[0]}-{ages[1]}", True, True)
    return p


def wrap_cover(title, subtitle, ages, hero, palette, pages, blurb, printer="kdp"):
    spine_in = pages * KDP_SPINE_PER_PAGE if printer == "kdp" else pages / LULU_PPI
    bleed = 0.125
    W = (bleed * 2 + 8.5 * 2 + spine_in) * 72
    H = (11 + bleed * 2) * 72
    p = Page(W, H)
    bg, ink = palette
    p.fillrect(0, 0, W, H, bg)
    b = bleed * 72
    # back cover (left): blurb + clear barcode area bottom-right (KDP places the barcode there)
    for i, ln in enumerate(_wrap_words(blurb, 60)[:12]):
        p.label(b + 54, b + 120 + i * 20, 13, ln)
    p.fillrect(b + 612 - 54 - 160, b + 792 - 54 - 100, 160, 100, (255, 255, 255))
    # spine
    if pages >= 79:
        p.label(b + 612 + spine_in * 36, b + 396, 10, "", True, True)
    # front cover (right)
    front_panel(title, subtitle, ages, hero, palette, 612, 792, b + 612 + spine_in * 72, b, p)
    return p, {"width_in": round(W / 72, 4), "height_in": round(H / 72, 4), "spine_in": round(spine_in, 4)}


def _wrap_words(text, n):
    out, cur = [], ""
    for w in text.split():
        if len(cur) + len(w) + 1 > n:
            out.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    if cur:
        out.append(cur)
    return out


def listings(title, subtitle, kind, ages, pages, theme, author, ai_used, price_print, price_digital):
    agetxt = f"ages {ages[0]}-{ages[1]}" if ages else ""
    kw = [k for k in [f"{theme} coloring book" if "color" in kind else f"{theme} activity book", f"coloring book {agetxt}".strip(),
          "toddler coloring book" if ages and ages[0] <= 2 else "kids activity book", "preschool activities",
          "screen free activities for kids" if ages else "daily journal", f"{theme} gifts for kids" if ages else "gift journal",
          "big simple pictures" if ages and ages[0] <= 4 else "fun learning book"] if k][:7]
    desc_points = {
        "toddler_coloring": ["Big, simple pictures with thick lines - perfect for little hands", "One picture per page with its name to learn new words"],
        "kids_coloring": ["Fun, original pictures and simple scenes", "Thick lines that are easy to color inside"],
        "mandala_kids": ["Easy mandalas that build focus and calm", "Gets more detailed as you go"],
        "mazes": ["Mazes that get harder page by page", "Builds problem-solving and pencil control"],
        "abc_tracing": ["Trace every letter A to Z", "Pictures that start with each letter"],
        "dot_to_dot": ["Connect the numbered dots to reveal a picture", "Practice counting while drawing"],
        "activity_mix": ["Mazes, dot-to-dot, tracing and coloring in one book", "Hours of screen-free fun"],
        "journal": ["Clean lined pages with a date line", "Simple, distraction-free layout"],
        "habit_tracker": ["Track up to 20 habits for every day of the month", "Spot streaks at a glance"],
        "story_coloring": ["A real story told across every page, starring a lovable cast of original characters",
                           "Line weight and space sizes matched to the age range: bold and simple for little ones, richer scenes for older kids",
                           "One illustration per page, single-sided so markers never bleed through"],
    }[kind]
    bullets = desc_points + [f"{pages} pages, 8.5 x 11 in (large format)", "Single-sided pages so markers don't bleed through" if KINDS[kind]["single_sided"] else "Printed on bright white paper"]
    desc_html = f"<p><b>{title}</b>{': ' + subtitle if subtitle else ''}</p><ul>" + "".join(f"<li>{b}</li>" for b in bullets) + "</ul>"
    desc_txt = f"{title}{': ' + subtitle if subtitle else ''}\n\n" + "\n".join(f"- {b}" for b in bullets)
    etsy_tags = [t[:20] for t in [f"{theme} coloring", "printable coloring", "kids activity", "coloring pages", "toddler activity",
                                  "preschool printable", "homeschool", "screen free", "instant download", "kids gift idea",
                                  "busy book", "classroom activity", "rainy day fun"]][:13]
    ai = {"text": "none", "images": "AI-generated" if ai_used else "none (original procedural artwork)",
          "translations": "none"}
    return {
        "title": title, "subtitle": subtitle, "author": author, "kind": kind, "ages": ages, "pages": pages,
        "ai_content_disclosure": ai,
        "amazon_kdp": {"format": "paperback", "trim": "8.5 x 11 in", "interior": "black & white", "paper": "white",
                       "bleed": "no bleed (interior)", "cover_file": "cover_kdp.pdf", "interior_file": "interior.pdf",
                       "title": title, "subtitle": subtitle, "description_html": desc_html, "keywords": kw,
                       "categories": (["Children's Books > Activities, Crafts & Games > Coloring Books",
                                       "Children's Books > Activities, Crafts & Games > Activity Books",
                                       "Children's Books > Early Learning"] if ages else
                                      ["Self-Help > Journal Writing", "Crafts, Hobbies & Home > Reference"]),
                       "reading_age": f"{ages[0]}-{ages[1]}" if ages else None, "list_price_usd": price_print,
                       "ai_disclosure_answer": "Yes - images" if ai_used else "No"},
        "lulu": {"pod_package_id": LULU_POD_PACKAGE, "page_count": pages, "cover_file": "cover_lulu.pdf",
                 "interior_file": "interior.pdf", "list_price_usd": price_print},
        "barnes_noble_press": {"trim": "8.5 x 11 in", "interior": "black & white", "description": desc_txt, "keywords": kw,
                               "list_price_usd": price_print, "cover_file": "cover_kdp.pdf"},
        "etsy_printable": {"title": f"{title} | Printable {('Coloring' if 'color' in kind else 'Activity')} Pages | {agetxt} PDF"[:140],
                           "tags": etsy_tags, "description": desc_txt + "\n\nINSTANT DOWNLOAD - print at home, US Letter size.",
                           "price_usd": price_digital, "file": "interior.pdf"},
        "teachers_pay_teachers": {"title": title, "grades": ["PreK", "K", "1st", "2nd"] if ages else [],
                                  "resource_type": "Coloring Pages / Activities", "description": desc_txt,
                                  "price_usd": price_digital, "file": "interior.pdf"},
        "gumroad_payhip_shopify_digital": {"name": f"{title} (Printable PDF)", "description": desc_txt, "price_usd": price_digital},
        "shopify_print": {"title": title, "description_html": desc_html, "price_usd": round(price_print + 3, 2),
                          "fulfillment": "Lulu Print API (printed and shipped after payment)", "vendor": author},
        "video_platforms": {"made_for_kids": False,
                            "note": "Ads are aimed at parents and teachers, so the video is not 'made for kids'. "
                                    "Mark any video directed at children as made-for-kids on YouTube."},
    }


def build_book(kind="kids_coloring", theme="animals", title=None, subtitle=None, author="Wigglebee Books",
               pages=30, age=None, seed=None, ai_images=None, out_dir=None, art_engine="procedural", ai_ratio=1.0, log=None,
               avoid_fps=None, prebuilt_art=None):
    rng = random.Random(seed if seed is not None else time.time())
    spec = KINDS[kind]
    theme_key = theme.lower().strip()
    theme_objects = None
    cast = {}
    if kind == "story_coloring":
        from . import stories
        if theme_key not in stories.THEMES and theme_key not in stories.FAIRY_TALES:
            theme_key = story_theme_for(theme_key) or "puppies and kitties"
        theme = theme_key
    if kind in ("toddler_coloring", "kids_coloring"):
        if theme_key in artgen.THEMES:
            theme_objects = artgen.THEMES[theme_key]
        elif not ai_images:
            # we can't draw this theme procedurally; never sell a mislabelled book
            theme = "first words"
            theme_objects = None
    ages = spec["ages"]
    age = age or (sum(ages) // 2 if ages else 10)
    if kind in COLORING_KINDS:
        pages = max(pages, MIN_ART_PAGES)        # every coloring/activity book has at least 30 pictures
    if kind == "story_coloring" and age:
        ages = (max(2, age - 2), age + 2) if age > 3 else (1, 4)
    if not title and kind == "story_coloring":
        from . import stories
        tk = theme.lower().strip()
        tk = tk if (tk in stories.THEMES or tk in stories.FAIRY_TALES) else (story_theme_for(tk) or "puppies and kitties")
        title = (f"{tk.title()}: A Story Coloring Book" if tk in stories.FAIRY_TALES else f"{tk.title()} Coloring Book for Kids")
        subtitle = subtitle or f"A Fun Story Adventure with Original Characters - Ages {ages[0]}-{ages[1]}"
    if not title:
        if kind in ("toddler_coloring", "kids_coloring") and theme.lower() == "first words":
            title = "My First Words Coloring Book" if kind == "toddler_coloring" else "Big & Easy Coloring Book for Kids"
        elif kind in ("toddler_coloring", "kids_coloring"):
            title = f"{theme.title()} Coloring Book" + (" for Toddlers" if kind == "toddler_coloring" else " for Kids")
        elif kind in ("journal", "habit_tracker"):
            title = f"{theme.title()} {spec['label']}" if theme.lower() not in ("first words", "animals") else spec["label"]
        else:
            title = spec["label"] + (" for Kids" if ages else "")
    if ages and not subtitle:
        subtitle = {"toddler_coloring": f"Big & Simple Pictures for Toddlers Ages {ages[0]}-{ages[1]}",
                    "abc_tracing": "Trace Letters A to Z - Preschool Handwriting Practice",
                    "mazes": "Fun Mazes from Easy to Tricky", "dot_to_dot": "Connect the Dots and Color",
                    "activity_mix": "Mazes, Dot to Dot, Tracing & Coloring",
                    "mandala_kids": "Relaxing Patterns for Kids"}.get(kind, f"Fun Original Pictures for Kids Ages {ages[0]}-{ages[1]}")
    build_id = f"{_slug(title)}-{int(time.time() * 1000) % 10_000_000}"
    d = Path(out_dir) if out_dir else OUT / build_id
    d.mkdir(parents=True, exist_ok=True)
    ART_ENGINE.update(mode=art_engine, ratio=ai_ratio, log=log, dir=str(d / "ai_art"))
    try:
        if prebuilt_art:       # your own pictures (already traced + audited by the forge); top up to the page minimum
            art = list(prebuilt_art)
            if len(art) < pages:
                extra = art_pages(kind, pages - len(art), rng, age, theme_objects=theme_objects, theme=theme, cast_out=cast,
                                  avoid_fps=avoid_fps)
                art += extra[:pages - len(art)]
            ai_images = ai_images or ["imported-ai"]
        else:
            art = art_pages(kind, pages, rng, age, theme_objects=theme_objects, ai_images=ai_images, theme=theme, cast_out=cast,
                            avoid_fps=avoid_fps)
    finally:
        ART_ENGINE.update(mode="procedural", dir=None)
    if cast.get("ai_pages"):
        ai_images = ai_images or ["story-ai"]      # flags the book as containing AI art (KDP disclosure)
    interior = _front_matter(title, author, kind, bool(ai_images))
    extras_front, extras_back = bonus_pages(kind, theme, cast, title)
    for pg in extras_front + art + extras_back:
        interior.append(pg)
        if spec["single_sided"]:
            interior.append(Page())          # blank back so markers don't bleed through
    while len(interior) < 24 or len(interior) % 2:
        interior.append(Page())
    n_pages = len(interior)
    draw.write_pdf(interior, d / "interior.pdf", title, author)
    # digital editions (sold as printables on Etsy / TPT / Gumroad / Payhip; free sample = lead magnet for organic traffic)
    art_only = [pg for pg in art]
    draw.write_pdf(art_only, d / "printable.pdf", title, author)
    promo = draw.Page()
    promo.rect(40, 40, 532, 712, 4)
    promo.label(306, 300, 30, "Did you love these pages?", True, True)
    promo.label(306, 360, 18, f"Get all {len(art_only)} pages in", False, True)
    promo.label(306, 395, 20, title[:48], True, True)
    promo.label(306, 440, 16, f"by {author}", False, True)
    draw.write_pdf(art_only[:5] + [promo], d / "sample_free.pdf", title + " (free sample)", author)
    palette = PALETTES[rng.randrange(len(PALETTES))]
    drawn = [p for p in art if not any(o[0] == "image" for o in p.ops)] or art
    if kind == "story_coloring" and cast:
        from . import stories
        if not subtitle or "Original Characters" in (subtitle or ""):
            subtitle = f"Join {cast['hero']} on a Big Adventure!" if cast.get("hero") and "The" not in cast["hero"][:4] else subtitle
    if kind == "story_coloring" and cast:
        hero = stories.cover_art(theme, cast, seed or 0)
    elif kind in ("toddler_coloring", "kids_coloring", "activity_mix", "dot_to_dot") and len(drawn) >= 4:
        hero = drawn[:4]
    else:
        hero = drawn[0]
    blurb = (f"{title}. " + {"toddler_coloring": "Big, simple, original pictures with thick outlines made for little hands. Every picture is labelled so your child learns new words while coloring.",
                             "abc_tracing": "Practice every letter from A to Z with big dashed letters and fun pictures.",
                             "mazes": "Mazes that start easy and get trickier - perfect for building focus and problem solving."}
             .get(kind, "Hours of screen-free, creative fun with original pages designed to be easy and rewarding."))
    meta_cov = {}
    for printer in ("kdp", "lulu"):
        cov, dims = wrap_cover(title, subtitle, ages, hero, palette, n_pages, blurb, printer)
        draw.write_pdf([cov], d / f"cover_{printer}.pdf", title, author)
        meta_cov[printer] = dims
    front = front_panel(title, subtitle, ages, hero, palette)
    draw.render_raster(front, 600).save_png(d / "cover_front.png")
    if getattr(hero, "merch", None) is not None:
        try:
            save_merch(hero.merch, d / "merch_hero.png")
        except Exception:
            pass
    previews = []
    for i, pg in enumerate([p for p in art if not any(o[0] == "image" for o in p.ops)][:6], 1):
        draw.render_raster(pg, 540).save_png(d / f"page_{i:02d}.png")
        previews.append(f"page_{i:02d}.png")
    price_print = 6.99 if n_pages <= 60 else 7.99 if n_pages <= 110 else 9.99
    price_digital = 3.99 if n_pages <= 60 else 5.99
    lst = listings(title, subtitle, kind, ages, n_pages, theme, author, bool(ai_images), price_print, price_digital)
    lst["covers"] = meta_cov
    lst["palette"] = [list(palette[0]), list(palette[1])]
    (d / "art_ops.json").write_text(json.dumps([pg.ops for pg in drawn[:8]]))
    lst["build_id"] = build_id
    lst["art_pages"] = len(art)
    from . import dedupe                              # final audit: no two pictures in this book look the same
    bad, fps = dedupe.audit(art)
    lst["duplicate_check"] = {"pages": len(art), "duplicate_pairs": len(bad), "threshold": dedupe.THRESH}
    lst["fingerprints"] = [format(f, "x") for f in fps]
    from . import mockups                             # listing images that convert: 3D book, colored example, look inside
    lst["mockups"] = mockups.make_all(d, palette, n_pages if not spec["single_sided"] else len(art), ages, seed or 0)
    lst["files"] = (["interior.pdf", "cover_kdp.pdf", "cover_lulu.pdf", "cover_front.png", "printable.pdf", "sample_free.pdf"]
                    + lst["mockups"] + previews)
    (d / "listing.json").write_text(json.dumps(lst, indent=2))
    return {"build_id": build_id, "dir": str(d), "pages": n_pages, "title": title, "kind": kind, "files": lst["files"],
            "palette": palette, "listing": lst, "_art": art}
