"""Original, procedural coloring and activity art (no copyrighted characters, no AI needed).

Every function draws into a draw.Page in points. Lines are thick and shapes big
so pages work for toddlers and young kids; difficulty scales with `age`.
"""
import math
import random

from .draw import Page, circle_pts

LW = 6   # default line weight for kids pages (thick, easy to color inside)


# --------------------------------------------------------------- objects --
def sun(p, cx, cy, s):
    p.circle(cx, cy, s * 0.45, LW)
    for i in range(12):
        a = i * math.pi / 6
        p.line(cx + math.cos(a) * s * 0.58, cy + math.sin(a) * s * 0.58, cx + math.cos(a) * s * 0.85, cy + math.sin(a) * s * 0.85, LW)
    p.dot(cx - s * 0.15, cy - s * 0.08, s * 0.04).dot(cx + s * 0.15, cy - s * 0.08, s * 0.04)
    p.poly(circle_pts(cx, cy + s * 0.05, s * 0.2, s * 0.15, 20, 0.2, math.pi - 0.2), LW * 0.7)


def star_pts(cx, cy, s, n=5):
    return [(cx + math.cos(-math.pi / 2 + i * math.pi / n) * (s if i % 2 == 0 else s * 0.42),
             cy + math.sin(-math.pi / 2 + i * math.pi / n) * (s if i % 2 == 0 else s * 0.42)) for i in range(2 * n)]


def star(p, cx, cy, s):
    p.poly(star_pts(cx, cy, s * 0.85), LW, True)


def heart_pts(cx, cy, s, n=60):
    pts = []
    for i in range(n):
        t = i / n * 2 * math.pi
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        pts.append((cx + x * s / 18, cy - y * s / 18))
    return pts


def heart(p, cx, cy, s):
    p.poly(heart_pts(cx, cy, s * 0.9), LW, True)


def house_pts(cx, cy, s):
    return [(cx - s * .6, cy + s * .7), (cx - s * .6, cy - s * .05), (cx, cy - s * .7), (cx + s * .6, cy - s * .05), (cx + s * .6, cy + s * .7)]


def house(p, cx, cy, s):
    p.poly(house_pts(cx, cy, s), LW, True)
    p.line(cx - s * .6, cy - s * .05, cx + s * .6, cy - s * .05, LW)
    p.rect(cx - s * .15, cy + s * .25, s * .3, s * .45, LW)
    p.rect(cx - s * .48, cy + s * .08, s * .22, s * .22, LW)
    p.rect(cx + s * .26, cy + s * .08, s * .22, s * .22, LW)


def fish_pts(cx, cy, s):
    body = circle_pts(cx, cy, s * .55, s * .33, 40, -2.6, 2.6)
    return body + [(cx - s * .85, cy + s * .35), (cx - s * .85, cy - s * .35), body[0]]


def fish(p, cx, cy, s):
    p.poly(fish_pts(cx, cy, s), LW, True)
    p.circle(cx + s * .28, cy - s * .08, s * .07, LW * .7)
    p.poly(circle_pts(cx - s * .05, cy, s * .2, s * .28, 16, -1.2, 1.2), LW * .7)


def flower(p, cx, cy, s):
    for i in range(6):
        a = i * math.pi / 3
        p.circle(cx + math.cos(a) * s * .28, cy - s * .25 + math.sin(a) * s * .28, s * .18, LW)
    p.circle(cx, cy - s * .25, s * .15, LW)
    p.line(cx, cy + s * .2, cx, cy + s * .85, LW)
    p.ellipse(cx + s * .18, cy + s * .55, s * .16, s * .07, LW)


def tree(p, cx, cy, s):
    for dx, dy, r in ((-0.25, -0.2, .3), (0.25, -0.2, .3), (0, -0.48, .32), (0, -0.1, .3)):
        p.circle(cx + dx * s, cy + dy * s, r * s, LW)
    p.rect(cx - s * .1, cy + s * .15, s * .2, s * .65, LW)


def car(p, cx, cy, s):
    p.poly([(cx - s * .8, cy + s * .25), (cx - s * .8, cy - s * .1), (cx - s * .45, cy - s * .12), (cx - s * .25, cy - s * .45),
            (cx + s * .3, cy - s * .45), (cx + s * .5, cy - s * .12), (cx + s * .8, cy - s * .08), (cx + s * .8, cy + s * .25)], LW, True)
    p.circle(cx - s * .45, cy + s * .3, s * .17, LW).circle(cx + s * .45, cy + s * .3, s * .17, LW)
    p.line(cx + s * .02, cy - s * .43, cx + s * .02, cy - s * .12, LW)


def balloon(p, cx, cy, s):
    p.ellipse(cx, cy - s * .25, s * .38, s * .48, LW)
    p.poly([(cx, cy + s * .23), (cx - s * .06, cy + s * .3), (cx + s * .06, cy + s * .3)], LW * .7, True)
    p.poly([(cx, cy + s * .3), (cx + s * .1, cy + s * .5), (cx - s * .08, cy + s * .7), (cx + s * .05, cy + s * .9)], LW * .6)


def apple(p, cx, cy, s):
    p.poly(circle_pts(cx - s * .2, cy + s * .05, s * .38, s * .5, 30, math.pi * .5, math.pi * 1.55) +
           circle_pts(cx + s * .2, cy + s * .05, s * .38, s * .5, 30, math.pi * 1.45, math.pi * 2.5), LW, True)
    p.line(cx, cy - s * .42, cx + s * .05, cy - s * .7, LW)
    p.ellipse(cx + s * .22, cy - s * .58, s * .16, s * .08, LW * .8)


def cloud(p, cx, cy, s):
    p.poly(circle_pts(cx - s * .45, cy, s * .28, None, 20, math.pi * .5, math.pi * 1.5) +
           circle_pts(cx - s * .15, cy - s * .2, s * .32, None, 20, math.pi, math.pi * 2) +
           circle_pts(cx + s * .3, cy - s * .08, s * .3, None, 20, math.pi * 1.2, math.pi * 2.5), LW, True)


def moon(p, cx, cy, s):
    p.poly(circle_pts(cx, cy, s * .6, None, 40, math.pi * .3, math.pi * 1.7) +
           circle_pts(cx + s * .25, cy, s * .45, None, 40, math.pi * 1.62, math.pi * .38)[::-1][::-1], LW, True)
    for x, y in ((.55, -.45), (.7, .1), (.4, .55)):
        p.poly(star_pts(cx + x * s, cy + y * s, s * .12), LW * .6, True)


def umbrella(p, cx, cy, s):
    top = circle_pts(cx, cy, s * .75, s * .55, 40, math.pi, 2 * math.pi)
    scallops = []
    for i in range(4):
        x0 = cx + s * .75 - i * s * .375
        scallops += circle_pts(x0 - s * .1875, cy, s * .1875, s * .12, 10, 0, math.pi)
    p.poly(top + scallops, LW, True)
    p.poly([(cx, cy), (cx, cy + s * .7)] + circle_pts(cx - s * .12, cy + s * .7, s * .12, None, 12, 0, math.pi), LW)


def cupcake(p, cx, cy, s):
    p.poly([(cx - s * .45, cy), (cx - s * .32, cy + s * .7), (cx + s * .32, cy + s * .7), (cx + s * .45, cy)], LW, True)
    for i in range(1, 4):
        p.line(cx - s * .45 + i * s * .225, cy, cx - s * .32 + i * s * .16, cy + s * .7, LW * .6)
    p.poly(circle_pts(cx, cy, s * .5, s * .42, 30, math.pi, 2 * math.pi), LW)
    p.circle(cx, cy - s * .5, s * .09, LW)


def ball(p, cx, cy, s):
    p.circle(cx, cy, s * .6, LW)
    p.poly(circle_pts(cx, cy, s * .6, s * .22, 30, 0, math.pi), LW * .7)
    p.poly(circle_pts(cx, cy, s * .22, s * .6, 30, -math.pi / 2, math.pi / 2), LW * .7)


def kite(p, cx, cy, s):
    pts = [(cx, cy - s * .7), (cx + s * .45, cy - s * .1), (cx, cy + s * .55), (cx - s * .45, cy - s * .1)]
    p.poly(pts, LW, True).line(cx, cy - s * .7, cx, cy + s * .55, LW * .7).line(cx - s * .45, cy - s * .1, cx + s * .45, cy - s * .1, LW * .7)
    p.poly([(cx, cy + s * .55), (cx + s * .15, cy + s * .7), (cx - s * .1, cy + s * .82), (cx + s * .08, cy + s * .95)], LW * .6)


def butterfly(p, cx, cy, s):
    for sgn in (-1, 1):
        p.ellipse(cx + sgn * s * .35, cy - s * .2, s * .32, s * .3, LW)
        p.ellipse(cx + sgn * s * .28, cy + s * .3, s * .22, s * .22, LW)
    p.ellipse(cx, cy, s * .07, s * .5, LW)
    p.poly([(cx - s * .03, cy - s * .48), (cx - s * .15, cy - s * .75)], LW * .6).poly([(cx + s * .03, cy - s * .48), (cx + s * .15, cy - s * .75)], LW * .6)


def cat(p, cx, cy, s):
    face = circle_pts(cx, cy, s * .55, s * .48, 50)
    p.poly(face, LW, True)
    p.poly([(cx - s * .45, cy - s * .25), (cx - s * .4, cy - s * .75), (cx - s * .12, cy - s * .45)], LW)
    p.poly([(cx + s * .45, cy - s * .25), (cx + s * .4, cy - s * .75), (cx + s * .12, cy - s * .45)], LW)
    p.circle(cx - s * .2, cy - s * .08, s * .07, LW * .8).circle(cx + s * .2, cy - s * .08, s * .07, LW * .8)
    p.poly([(cx - s * .06, cy + s * .08), (cx + s * .06, cy + s * .08), (cx, cy + s * .15)], LW * .7, True)
    for sgn in (-1, 1):
        for dy in (.1, .2):
            p.line(cx + sgn * s * .15, cy + s * dy, cx + sgn * s * .5, cy + s * (dy - .05 + dy * .4), LW * .5)


def boat(p, cx, cy, s):
    p.poly([(cx - s * .75, cy + s * .2), (cx + s * .75, cy + s * .2), (cx + s * .5, cy + s * .55), (cx - s * .5, cy + s * .55)], LW, True)
    p.line(cx, cy + s * .2, cx, cy - s * .75, LW)
    p.poly([(cx + s * .05, cy - s * .7), (cx + s * .55, cy + s * .1), (cx + s * .05, cy + s * .1)], LW, True)
    p.poly([(cx - s * .05, cy - s * .5), (cx - s * .45, cy + s * .1), (cx - s * .05, cy + s * .1)], LW, True)


def rocket(p, cx, cy, s):
    p.poly([(cx, cy - s * .85), (cx + s * .25, cy - s * .45), (cx + s * .25, cy + s * .4), (cx - s * .25, cy + s * .4),
            (cx - s * .25, cy - s * .45)], LW, True)
    p.circle(cx, cy - s * .2, s * .12, LW)
    p.poly([(cx - s * .25, cy + s * .1), (cx - s * .5, cy + s * .55), (cx - s * .25, cy + s * .4)], LW, True)
    p.poly([(cx + s * .25, cy + s * .1), (cx + s * .5, cy + s * .55), (cx + s * .25, cy + s * .4)], LW, True)
    p.poly([(cx - s * .15, cy + s * .4), (cx, cy + s * .8), (cx + s * .15, cy + s * .4)], LW)


def snail(p, cx, cy, s):
    spiral = [(cx + s * .1 + math.cos(t) * s * (.05 + t * .055), cy - s * .05 + math.sin(t) * s * (.05 + t * .055))
              for t in [i * .2 for i in range(36)]]
    p.poly(spiral, LW)
    p.poly([(cx - s * .75, cy + s * .4), (cx + s * .65, cy + s * .4), (cx + s * .6, cy + s * .3), (cx - s * .5, cy + s * .3),
            (cx - s * .6, cy - s * .05), (cx - s * .75, cy + s * .05)], LW, True)
    p.line(cx - s * .62, cy - s * .02, cx - s * .7, cy - s * .35, LW * .6).line(cx - s * .55, cy - s * .02, cx - s * .5, cy - s * .35, LW * .6)


def turtle(p, cx, cy, s):
    p.poly(circle_pts(cx, cy, s * .55, s * .42, 40, math.pi, 2 * math.pi) + [(cx - s * .55, cy)], LW, True)
    p.line(cx - s * .55, cy, cx + s * .55, cy, LW)
    p.circle(cx + s * .72, cy - s * .12, s * .16, LW)
    for x in (-.35, .3):
        p.rect(cx + x * s, cy, s * .14, s * .22, LW)
    p.poly(circle_pts(cx, cy - s * .2, s * .2, s * .14, 6), LW * .7, True)


THEMES = {
    "first words": None,   # everything
    "nature": ["sun", "tree", "flower", "cloud", "butterfly", "snail", "moon", "star", "umbrella", "apple", "fish", "turtle"],
    "things that go": ["car", "boat", "rocket", "balloon", "kite", "ball", "star", "cloud", "sun", "house"],
    "sweet & happy": ["cupcake", "heart", "star", "balloon", "apple", "sun", "ball", "kite", "flower", "moon"],
    "bedtime": ["moon", "star", "cloud", "house", "heart", "cat", "balloon", "umbrella"],
}
OBJECTS = {"sun": sun, "star": star, "heart": heart, "house": house, "fish": fish, "flower": flower, "tree": tree,
           "car": car, "balloon": balloon, "apple": apple, "cloud": cloud, "moon": moon, "umbrella": umbrella,
           "cupcake": cupcake, "ball": ball, "kite": kite, "butterfly": butterfly, "cat": cat, "boat": boat,
           "rocket": rocket, "snail": snail, "turtle": turtle}
OUTLINES = {"star": lambda cx, cy, s: star_pts(cx, cy, s * .85), "heart": lambda cx, cy, s: heart_pts(cx, cy, s * .9, 40),
            "house": house_pts, "fish": fish_pts,
            "kite": lambda cx, cy, s: [(cx, cy - s * .7), (cx + s * .45, cy - s * .1), (cx, cy + s * .55), (cx - s * .45, cy - s * .1)],
            "moon": lambda cx, cy, s: circle_pts(cx, cy, s * .6, None, 24, math.pi * .3, math.pi * 1.7)}


# ----------------------------------------------------------------- pages --
def frame(p, margin=36, w=3):
    p.rect(margin, margin, p.w - 2 * margin, p.h - 2 * margin, w)


def object_page(name, word=True):
    p = Page()
    OBJECTS[name](p, p.w / 2, p.h / 2 - 20, 230)
    if word:
        p.text(p.w / 2, p.h - 130, 54, name, w=6, center=True, dash=(10, 10))
    return p


def scene_page(rng, names):
    """A simple scene: ground line + 3-4 objects placed so they don't overlap."""
    p = Page()
    p.line(50, 600, 562, 600, LW)
    slots = [(160, 470, 120), (430, 450, 130), (300, 250, 110), (480, 200, 70), (130, 200, 80)]
    for (x, y, s), n in zip(slots, rng.sample(names, min(len(names), len(slots)))):
        OBJECTS[n](p, x, y, s)
    frame(p)
    return p


def mandala_page(rng, age=6):
    p = Page()
    cx, cy = p.w / 2, p.h / 2
    rings = 3 if age <= 5 else 5 if age <= 8 else 7
    n = rng.choice([6, 8, 10, 12])
    rmax = 250
    p.circle(cx, cy, rmax, LW)
    prev = rmax
    for k in range(rings, 0, -1):
        r = rmax * k / (rings + 1)
        p.circle(cx, cy, r, LW * .8)
        style = rng.choice(["petal", "spoke", "dots", "wave"])
        mid = (r + prev) / 2
        for i in range(n):
            a = 2 * math.pi * i / n + (math.pi / n if k % 2 else 0)
            if style == "petal":
                p.poly(circle_pts(cx + math.cos(a) * mid, cy + math.sin(a) * mid, (prev - r) * .42, (prev - r) * .42, 16), LW * .7, True)
            elif style == "spoke":
                p.line(cx + math.cos(a) * r, cy + math.sin(a) * r, cx + math.cos(a) * prev, cy + math.sin(a) * prev, LW * .7)
            elif style == "dots" and age > 5:
                p.circle(cx + math.cos(a) * mid, cy + math.sin(a) * mid, (prev - r) * .22, LW * .6)
            else:
                a2 = a + math.pi / n
                p.poly([(cx + math.cos(a) * r, cy + math.sin(a) * r), (cx + math.cos((a + a2) / 2) * prev, cy + math.sin((a + a2) / 2) * prev),
                        (cx + math.cos(a2) * r, cy + math.sin(a2) * r)], LW * .7)
        prev = r
    p.circle(cx, cy, rmax / (rings + 1) * .5, LW)
    return p


def maze_page(rng, age=6):
    cols = 6 if age <= 4 else 9 if age <= 6 else 13 if age <= 9 else 18
    rows = int(cols * 1.3)
    p = Page()
    ox, oy, W = 66, 120, 480
    c = W / cols
    seen = [[False] * cols for _ in range(rows)]
    walls_r = [[True] * cols for _ in range(rows)]
    walls_b = [[True] * cols for _ in range(rows)]
    stack = [(0, 0)]
    seen[0][0] = True
    while stack:
        r, q = stack[-1]
        nb = [(r + dr, q + dq) for dr, dq in ((0, 1), (1, 0), (0, -1), (-1, 0)) if 0 <= r + dr < rows and 0 <= q + dq < cols and not seen[r + dr][q + dq]]
        if not nb:
            stack.pop()
            continue
        nr, nq = rng.choice(nb)
        if nr == r:
            walls_r[r][min(q, nq)] = False
        else:
            walls_b[min(r, nr)][q] = False
        seen[nr][nq] = True
        stack.append((nr, nq))
    lw = 5 if cols <= 9 else 3.5
    p.line(ox + c, oy, ox + W, oy, lw)                         # top (gap = entrance at cell 0)
    p.line(ox, oy, ox, oy + rows * c, lw)
    p.line(ox, oy + rows * c, ox + W - c, oy + rows * c, lw)   # bottom (gap = exit at last cell)
    p.line(ox + W, oy, ox + W, oy + rows * c, lw)
    for r in range(rows):
        for q in range(cols):
            x, y = ox + q * c, oy + r * c
            if walls_r[r][q] and q < cols - 1:
                p.line(x + c, y, x + c, y + c, lw)
            if walls_b[r][q] and r < rows - 1:
                p.line(x, y + c, x + c, y + c, lw)
    p.text(ox + c / 2, oy - 40, 22, "START", w=3, center=True)
    p.text(ox + W - c / 2, oy + rows * c + 14, 22, "FINISH", w=3, center=True)
    p.maze = {"cols": cols, "rows": rows, "walls_r": walls_r, "walls_b": walls_b}
    return p


EXAMPLES = {"A": "apple", "B": "balloon", "C": "cat", "F": "fish", "H": "house", "K": "kite", "M": "moon", "R": "rocket",
            "S": "sun", "T": "tree", "U": "umbrella", "D": None, "E": None, "G": None}


def tracing_page(letter):
    p = Page()
    p.text(p.w / 2 - 175, 70, 210, letter, w=8, dash=(14, 12))
    obj = EXAMPLES.get(letter)
    if obj:
        OBJECTS[obj](p, 470, 175, 110)
    for row in range(4):
        y = 380 + row * 95
        p.line(60, y + 70, 552, y + 70, 1.5).line(60, y, 552, y, 1, dash=(4, 6))
        p.text(66, y + 8, 60, letter, w=5)
        for i in range(1, 6):
            p.text(66 + i * 84, y + 8, 60, letter, w=3.5, dash=(6, 6))
    return p


def resample(pts, n, closed=True):
    """n points evenly spaced along the outline (so numbers never pile up)."""
    pts = list(pts) + ([pts[0]] if closed else [])
    seg = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:])]
    total = sum(seg)
    out, acc, i = [], 0.0, 0
    for k in range(n):
        target = total * k / n
        while i < len(seg) - 1 and acc + seg[i] < target:
            acc += seg[i]
            i += 1
        t = (target - acc) / seg[i] if seg[i] else 0
        a, b = pts[i], pts[i + 1]
        out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
    return out


def dot_page(rng, name, n=None):
    p = Page()
    pts = OUTLINES[name](p.w / 2, p.h / 2 - 10, 260)
    n = n or 20
    sel = resample(pts, n, closed=name != "moon")
    for k, (x, y) in enumerate(sel, 1):
        p.dot(x, y, 5)
        p.text(x + 7, y - 20, 14, str(k), w=2)
    p.text(p.w / 2, 690, 26, "CONNECT THE DOTS", w=3, center=True)
    return p


def lined_page(rng, kind="journal"):
    p = Page()
    if kind == "habit":
        p.label(p.w / 2, 70, 24, "Habit Tracker", True, True)
        days = 31
        x0, y0, cw, rh = 60, 110, 15.5, 30
        for r in range(21):
            p.line(x0, y0 + r * rh, x0 + 160 + days * cw, y0 + r * rh, 1)
        for d in range(days + 1):
            p.line(x0 + 160 + d * cw, y0, x0 + 160 + d * cw, y0 + 20 * rh, 0.8)
        p.line(x0, y0, x0, y0 + 20 * rh, 1)
    else:
        p.label(60, 70, 14, "Date: ____________", False)
        for i in range(24):
            p.line(60, 110 + i * 26, 552, 110 + i * 26, 0.8)
    return p
