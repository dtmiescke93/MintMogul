"""'Bold & easy' finishing layer, modelled on today's best-selling coloring books
(Coco Wyo, Bobbie Goods, toddler 'Happy Animals' style).

The look they share:
  * one big cute character that fills most of the page, kawaii face (big shiny eyes, blush strokes)
  * thick, even outlines (3-5 pt) and a thick rounded frame
  * no empty page: leftover space is filled with big, simple, themed fillers
    (stars, hearts, flowers, bubbles, sparkles) that are each large enough to color
  * nothing tiny or touching: every filler keeps a clear gap from every other line
This module only adds the frame and fillers; the kawaii face lives in characters.py (STYLE).
"""
import math

from .draw import Page, circle_pts, ell, render_raster


def _solid(p):
    """The page with every filled shape (bodies, heads, props) painted solid: inside a character is NOT free space."""
    m = Page(p.w, p.h)
    ops = []
    for op in p.ops:
        if op[0] == "shape":
            ops.append((op[0], op[1], op[2], (0, 0, 0)))
        elif op[0] == "poly" and len(op) > 3 and op[3] and len(op[1]) > 2:
            xs, ys = [q[0] for q in op[1]], [q[1] for q in op[1]]
            if (max(xs) - min(xs)) * (max(ys) - min(ys)) < .4 * p.w * p.h:   # closed outlines (apple, chest...) are solid; the frame is not
                ops.append(("shape", op[1], op[2], (0, 0, 0)))
            else:
                ops.append(op)
        elif op[0] in ("circle",):
            ops.append(op)
            from .draw import circle_pts as _cp
            ops.append(("shape", _cp(op[1], op[2], op[3]), op[4], (0, 0, 0)))
        else:
            ops.append(op)
    m.ops = ops
    return m

FRAME = (30, 30, 582, 690)      # x0, y0, x1, y1 of the art frame (inside the 0.375 in safe margin)


def _free(r, sc, x, y, rad):
    """True if a whole disk of radius `rad` (points) around (x, y) is blank paper on raster r."""
    step = max(1, int(3 / sc))         # ~3 raster px apart
    R = rad
    for dy in range(-int(R), int(R) + 1, step):
        span = int((R * R - dy * dy) ** .5)
        for dx in range(-span, span + 1, step):
            px, py = int((x + dx) * sc), int((y + dy) * sc)
            if not (0 <= px < r.w and 0 <= py < r.h) or r.get(px, py) != (255, 255, 255):
                return False
    return True


def rounded_rect(x0, y0, x1, y1, r, n=10):
    pts = []
    for cx, cy, a0 in ((x1 - r, y0 + r, -math.pi / 2), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, math.pi / 2), (x0 + r, y0 + r, math.pi)):
        pts += [(cx + r * math.cos(a0 + k * math.pi / 2 / n), cy + r * math.sin(a0 + k * math.pi / 2 / n)) for k in range(n + 1)]
    return pts


def frame(p, w=5):
    p.poly(rounded_rect(*FRAME, 26), w, True)


# ------------------------------------------------------------------ fillers (all one closed white shape + optional detail)
def _star(p, x, y, s, w):
    p.shape([(x + (s if k % 2 == 0 else s * .48) * math.cos(-math.pi / 2 + k * math.pi / 5),
              y + (s if k % 2 == 0 else s * .48) * math.sin(-math.pi / 2 + k * math.pi / 5)) for k in range(10)], w)


def _heart(p, x, y, s, w):
    pts = [(x + s * .95 * (16 * math.sin(t) ** 3) / 16,
            y - s * .95 * (13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)) / 16)
           for t in [k * 2 * math.pi / 60 for k in range(60)]]
    p.shape(pts, w)


def _sparkle(p, x, y, s, w):
    pts = []
    for k in range(8):
        r = s if k % 2 == 0 else s * .28
        a = -math.pi / 2 + k * math.pi / 4
        pts.append((x + r * math.cos(a), y + r * math.sin(a)))
    p.shape(pts, w)


def _flower(p, x, y, s, w):
    pts = []
    for k in range(5):        # one scalloped outline = 5 petals, then a big round centre
        a0 = -math.pi / 2 + k * 2 * math.pi / 5
        pts += circle_pts(x + s * .55 * math.cos(a0), y + s * .55 * math.sin(a0), s * .45, None, 14,
                          a0 - 1.6, a0 + 1.6)
    p.shape(pts, w)
    p.shape(circle_pts(x, y, s * .36), w)


def _bubble(p, x, y, s, w):
    p.shape(circle_pts(x, y, s * .85), w)
    p.poly(circle_pts(x, y, s * .55, None, 12, math.pi * 1.1, math.pi * 1.45), w * .8)   # shine stroke (open)


def _cloud(p, x, y, s, w):
    pts = (circle_pts(x - s * .55, y + s * .1, s * .42, None, 16, math.pi * .5, math.pi * 1.5)
           + circle_pts(x - s * .1, y - s * .15, s * .5, None, 16, math.pi, math.pi * 2)
           + circle_pts(x + s * .5, y + s * .05, s * .45, None, 16, math.pi * 1.3, math.pi * 2.5))
    pts.append((x - s * .55, y + s * .52))
    p.shape(pts, w)


def _planet(p, x, y, s, w):
    p.shape(ell(x, y, s * 1.0, s * .32, -.35), w)
    p.shape(circle_pts(x, y, s * .6), w)


def _snowflake(p, x, y, s, w):
    pts = []
    for k in range(12):
        r = s if k % 2 == 0 else s * .45
        a = k * math.pi / 6
        pts.append((x + r * math.cos(a), y + r * math.sin(a)))
    p.shape(pts, w)


def _shell(p, x, y, s, w):
    pts = circle_pts(x, y + s * .2, s, s * .85, 30, math.pi, 2 * math.pi) + [(x + s * .25, y + s * .55), (x - s * .25, y + s * .55)]
    p.shape(pts, w)
    for dx in (-.4, 0, .4):
        p.poly([(x + dx * s * .6, y + s * .5), (x + dx * s * 1.4, y - s * .45)], w * .8)


def _balloon(p, x, y, s, w):
    p.shape(ell(x, y - s * .2, s * .62, s * .78) , w)
    p.poly([(x, y + s * .58), (x - s * .12, y + s * .8), (x + s * .05, y + s * 1.0)], w * .7)


# Fillers must FIT the picture: only things that really float in that place.
SKY = {
    "space": [_star, _planet, _sparkle, _star], "underwater": [_bubble, _bubble, _bubble],
    "winter": [_snowflake, _snowflake, _cloud], "party": [_balloon, _star, _balloon],   # paper stars = party decor
    "bedroom": [_star, _star],                                                        # glow-in-the-dark ceiling stars
    "night": [_star, _star, _sparkle], "default": [_cloud, _cloud],                    # daytime outdoors: clouds only
}
GROUND_FILL = {"underwater": [_shell], "winter": [_snowflake], "space": [], "bedroom": [], "party": [],
               "beach": [_shell], "default": [_flower]}


def fill_space(p, scene, ground, size, max_n, rng, line_w=4.5, gap=12):
    """Scatter big themed fillers into empty space. Every candidate is tested on a raster of the
    page so it never touches or crowds existing lines (no slivers, no tiny trapped gaps)."""
    W = 204
    sc = W / p.w
    placed = 0
    sky = SKY.get(scene, SKY["default"])
    low = GROUND_FILL.get(scene, GROUND_FILL["default"]) or sky
    x0, y0, x1, y1 = FRAME
    for attempt in range(max_n * 30):
        if placed >= max_n:
            break
        if attempt % 30 == 0:
            r = render_raster(_solid(p), W)
        s = size * rng.uniform(.85, 1.15)
        x = rng.uniform(x0 + s + gap + 6, x1 - s - gap - 6)
        y = rng.uniform(y0 + s + gap + 6, y1 - s - gap - 6)
        if not _free(r, sc, x, y, s + gap + line_w):
            continue
        fn = rng.choice(low if y > ground + s * .5 and y > (y0 + y1) / 2 else sky)
        p.grouped("filler", fn, x, y, s, line_w)
        placed += 1
        r = render_raster(_solid(p), W)
    return placed


# filler size / count per age profile: big and few for toddlers, smaller and more for older kids
FILL = {"toddler": (40, 1), "preschool": (31, 2), "early": (25, 3), "older": (19, 5)}   # after scene dressing: just top-ups


# ------------------------------------------------------------------ story props: draw what the caption talks about
def _ice_cream(p, x, y, s, w):
    p.shape([(x - s * .32, y - s * .05), (x + s * .32, y - s * .05), (x, y + s * .75)], w)
    p.shape(circle_pts(x, y - s * .25, s * .36, s * .3, 30, math.pi * .95, math.pi * 2.05) + [(x + s * .36, y - s * .05), (x - s * .36, y - s * .05)], w)
    p.shape(circle_pts(x, y - s * .6, s * .1), w)


def _chest(p, x, y, s, w):
    p.shape([(x - s * .6, y - s * .05), (x + s * .6, y - s * .05), (x + s * .6, y + s * .5), (x - s * .6, y + s * .5)], w)
    p.shape(circle_pts(x, y - s * .05, s * .6, s * .4, 24, math.pi, 2 * math.pi), w)
    p.shape([(x - s * .12, y - s * .15), (x + s * .12, y - s * .15), (x + s * .12, y + s * .15), (x - s * .12, y + s * .15)], w)


def _present(p, x, y, s, w):
    p.shape([(x - s * .5, y - s * .2), (x + s * .5, y - s * .2), (x + s * .5, y + s * .55), (x - s * .5, y + s * .55)], w)
    p.poly([(x, y - s * .2), (x, y + s * .55)], w)
    for sg in (-1, 1):
        p.shape(ell(x + sg * s * .2, y - s * .35, s * .2, s * .12, sg * .4), w)


def _egg(p, x, y, s, w):
    p.shape([(x + s * .42 * math.sin(t), y + s * .1 - s * (.62 if math.cos(t) > 0 else .5) * math.cos(t)) for t in [k * math.pi / 24 for k in range(48)]], w)
    p.poly([(x - s * .4, y), (x - s * .2, y - s * .12), (x, y + s * .02), (x + s * .2, y - s * .12), (x + s * .4, y)], w * .8)


def _mushroom(p, x, y, s, w):
    p.shape([(x - s * .2, y), (x + s * .2, y), (x + s * .24, y + s * .55), (x - s * .24, y + s * .55)], w)
    p.shape(circle_pts(x, y + s * .02, s * .6, s * .5, 30, math.pi, 2 * math.pi), w)
    p.shape(circle_pts(x - s * .2, y - s * .22, s * .1), w)
    p.shape(circle_pts(x + s * .22, y - s * .28, s * .08), w)


def _sandcastle(p, x, y, s, w):
    p.shape([(x - s * .6, y + s * .55), (x + s * .6, y + s * .55), (x + s * .6, y), (x + s * .3, y), (x + s * .3, y - s * .4),
             (x - s * .3, y - s * .4), (x - s * .3, y), (x - s * .6, y)], w)
    p.poly([(x, y - s * .4), (x, y - s * .75)], w * .8)
    p.shape([(x, y - s * .75), (x + s * .25, y - s * .65), (x, y - s * .55)], w)


def _volcano(p, x, y, s, w):
    p.shape([(x - s * .8, y + s * .55), (x - s * .2, y - s * .45), (x + s * .2, y - s * .45), (x + s * .8, y + s * .55)], w)
    for dx in (-.3, 0, .3):
        p.shape(circle_pts(x + dx * s, y - s * .62, s * .14), w)


def _art(name):
    from . import artgen

    def f(p, x, y, s, w):
        old = artgen.LW
        artgen.LW = w
        try:
            artgen.OBJECTS[name](p, x, y, s)
        finally:
            artgen.LW = old
    return f


def _castle(p, x, y, s, w):
    p.shape([(x - s * .7, y + s * .6), (x + s * .7, y + s * .6), (x + s * .7, y - s * .1), (x - s * .7, y - s * .1)], w)
    for dx in (-.55, .55):
        p.shape([(x + (dx - .2) * s, y - s * .1), (x + (dx + .2) * s, y - s * .1), (x + (dx + .2) * s, y - s * .5), (x + (dx - .2) * s, y - s * .5)], w)
        p.shape([(x + (dx - .26) * s, y - s * .5), (x + (dx + .26) * s, y - s * .5), (x + dx * s, y - s * .85)], w)
    p.shape(circle_pts(x, y + s * .35, s * .2, s * .25, 20, math.pi, 2 * math.pi) + [(x + s * .2, y + s * .6), (x - s * .2, y + s * .6)], w)


PROPS = [("castle", _castle), ("ice cream", _ice_cream), ("treasure", _chest), ("present", _present), ("gift", _present), ("egg", _egg),
         ("mushroom", _mushroom), ("sandcastle", _sandcastle), ("volcano", _volcano), ("snail", "snail"), ("boat", "boat"),
         ("butterfl", "butterfly"), ("cupcake", "cupcake"), ("cake", "cupcake"), ("rocket", "rocket"), ("apple", "apple"),
         ("ball", "ball"), ("fish", "fish"), ("umbrella", "umbrella"), ("flower", "flower"), ("kite", "kite"), ("balloon", "balloon")]


def props_for(caption, held=()):
    c = (caption or "").lower()
    held = " ".join(h for h in held if h)
    out = []
    for kw, fn in PROPS:
        if kw in c and kw not in held and not (kw == "ball" and "balloon" in c):
            out.append((kw, _art(fn) if isinstance(fn, str) else fn))
            break           # one clear story prop per page (best-sellers keep it simple)
    return out


# real-world size of story props, as a fraction of the characters' height (an apple is smaller than a head)
PROP_SCALE = {"castle": .95, "sandcastle": .45, "volcano": .8, "ice cream": .32, "treasure": .38, "present": .3, "gift": .3,
              "egg": .3, "mushroom": .42, "snail": .24, "boat": .5, "butterfl": .22, "cupcake": .28, "cake": .34,
              "rocket": .5, "apple": .22, "ball": .28, "fish": .26, "umbrella": .6, "flower": .38, "kite": .32, "balloon": .3}


FLYING = ("kite", "balloon", "butterfl", "rocket")       # the only story things allowed up in the sky


def place_prop(p, fn, size, ground, rng, line_w, gap=14, flying=False, min_size=45):
    """Put the story prop where it belongs: ON the ground next to the characters (food, toys, treasure...),
    or in the sky only if it really flies. Never floating apples or cupcakes."""
    W = 204
    sc = W / p.w
    r = render_raster(_solid(p), W)
    x0, y0, x1, y1 = FRAME
    while size >= min_size:
        cands = []
        for base in (ground - size * .6, ground + 20 - size * .6, ground + 45 - size * .6):   # standing on / in front of the ground line
            if base + size * .7 < y1 - 8:
                cands += [(x, base) for x in range(int(x0 + size), int(x1 - size), 12)]
        rng.shuffle(cands)
        if flying:
            cands = [(rng.uniform(x0 + size, x1 - size), rng.uniform(y0 + size, ground - size * 1.4)) for _ in range(150)]
        for x, y in cands:
            if _free(r, sc, x, y, size * .85 + gap):
                p.grouped("story", fn, x, y, size, line_w)
                return True
        size *= .88
    return False
