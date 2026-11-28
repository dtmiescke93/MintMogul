"""Colorability check: measures every space a child would color on a page.

The page is rendered, every enclosed white region is found with flood fill, and its real
printed size is computed (in square inches on an 8.5 x 11 page). Pages with too many spaces
that are too small to color comfortably for the target age are redrawn simpler.
"""
from .draw import render_raster

PAGE_IN2 = 8.5 * 11
# minimum comfortable area (sq in) and how many smaller spaces are tolerated, by age band
AGE_RULES = {"toddler": (0.25, 4), "young": (0.08, 8), "kids": (0.04, 14)}
ART_BOTTOM = 700 / 792   # only the illustration is measured, not the caption


def band(age):
    return "toddler" if age <= 3 else "young" if age <= 6 else "kids"


def analyze(page, width=220):
    r = render_raster(page, width)
    W, H = r.w, r.h
    px_in2 = PAGE_IN2 / (W * H)
    seen_color = 0
    sizes = []
    white = bytes((255, 255, 255))
    step = 2
    for y in range(1, int(H * ART_BOTTOM), step):
        row = y * W * 3
        for x in range(1, W - 1, step):
            i = row + x * 3
            if r.px[i:i + 3] != white:
                continue
            seen_color += 1
            c = (seen_color % 250 + 3, (seen_color // 250) % 250 + 3, 7)
            n = r.flood(x, y, c)
            sizes.append(n * px_in2)
    sizes.sort()
    return {"regions": len(sizes), "areas": sizes}


def score(page, age):
    min_area, allowed = AGE_RULES[band(age)]
    a = analyze(page)
    tiny = [s for s in a["areas"] if 0.012 < s < min_area]   # < 0.012 sq in = eye sparkles / anti-alias specks
    return {"ok": len(tiny) <= allowed, "tiny": len(tiny), "allowed": allowed, "regions": a["regions"],
            "smallest": round(tiny[0], 3) if tiny else None}


# Age profiles modelled on how published kids' coloring books are built:
#   lw        line-weight multiplier on the 4.5 pt base stroke (toddler ~3.5 mm, preschool ~2.5 mm, early ~1.6 mm, older ~1.2 mm)
#   levels    scenery levels to try, preferred first (4 = single big subject, no scenery; 3 = only sky + ground;
#             2 = no small decorations or sky details; 1 = no small decorations; 0 = full scene)
#   regions   target number of spaces to color on a page
#   min_area / allowed: spaces smaller than min_area (sq in) tolerated
PROFILES = {
    "toddler":   dict(ages=(0, 3), lw=2.2, levels=[4, 3], regions=(5, 30), min_area=0.30, allowed=8, H=1.3),
    "preschool": dict(ages=(4, 5), lw=1.55, levels=[1, 2, 3, 4], regions=(12, 60), min_area=0.12, allowed=14, H=1.12),
    "early":     dict(ages=(6, 8), lw=1.0, levels=[0, 1, 2, 3, 4], regions=(25, 110), min_area=0.06, allowed=20, H=1.0),
    "older":     dict(ages=(9, 99), lw=0.8, levels=[0, 1, 2, 3], regions=(45, 180), min_area=0.03, allowed=28, H=0.95),
}


def profile(age):
    for name, pr in PROFILES.items():
        if pr["ages"][0] <= age <= pr["ages"][1]:
            return name, pr
    return "early", PROFILES["early"]


def thicken(page, factor):
    """Scale every stroke on the page (line weight by age)."""
    out = []
    for op in page.ops:
        k = op[0]
        if k == "poly":
            op = (k, op[1], op[2] * factor, op[3], op[4])
        elif k == "shape":
            op = (k, op[1], op[2] * factor, op[3])
        elif k == "circle":
            op = op[:4] + (op[4] * factor,)
        elif k == "ellipse":
            op = op[:5] + (op[5] * factor,)
        out.append(op)
    page.ops = out
    return page


def judge(page, age):
    """Score a finished page against its age profile. Lower 'penalty' is better; ok = meets every rule."""
    name, pr = profile(age)
    a = analyze(page)
    tiny = [s for s in a["areas"] if 0.012 < s < pr["min_area"]]
    lo, hi = pr["regions"]
    n = a["regions"]
    off = max(0, lo - n) + max(0, n - hi)
    ok = len(tiny) <= pr["allowed"] and off == 0
    return {"ok": ok, "tiny": len(tiny), "allowed": pr["allowed"], "regions": n, "target": [lo, hi], "profile": name,
            "penalty": max(0, len(tiny) - pr["allowed"]) * 3 + off}
