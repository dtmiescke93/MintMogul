"""Scene backgrounds for story pages. Each scene draws scenery into a Page (612 x 792, y down)
inside the art area and returns the ground line y where characters stand.
All scenery is original line art; characters drawn afterwards hide whatever is behind them."""
import math

from . import artgen
from .draw import bez, circle_pts, ell

LW = 4
LEVEL = 0   # 0 = full scenery, 1 = drop small decorations, 2 = also drop sky details (set by the page builder)


def G(p, fn, *a, tag=None, **k):
    """Draw a prop as one removable group (so it can be cleared away from characters as a whole)."""
    start = len(p.ops)
    fn(p, *a, **k)
    if tag is None:
        tag = "sky" if fn in (_cloud, _sun) else "prop"
    p.groups.append((start, len(p.ops), tag))


def _small(p, fn, *a):
    G(p, fn, *a, tag="small")


# where characters stand so they don't cover each scene's main structures: (one actor x, two actors x1, x2)
SLOTS = {"castle": (430, (330, 480)), "farm": (180, (130, 260)), "party": (190, (140, 290)), "bedroom": (360, (330, 450)),
         "jungle": (200, (150, 280)), "space": (240, (180, 320)), "beach": (300, (230, 380)), "town": (306, (200, 420)),
         "hero_city": (306, (200, 420)), "park": (306, (210, 420)), "garden": (306, (230, 400)), "winter": (250, (190, 310)),
         "forest": (306, (220, 410)), "underwater": (306, (210, 420))}


def clear_around(p, keepout, margin=12):
    """Remove whole props that touch the characters' area or that the current LEVEL drops.
    Ungrouped scenery runs (castles, barns, tables...) are treated as whole structures too."""
    drop = set()
    grouped = set()
    for st, en, _ in p.groups:
        grouped.update(range(st, en))
    runs, cur = [], []
    for i, op in enumerate(p.ops):
        bb = p.bbox(i, i + 1)
        wide = bb is not None and (bb[2] - bb[0]) > 380
        if i in grouped or wide or op[0] == "fillrect":
            if cur:
                runs.append((cur[0], cur[-1] + 1, "structure"))
                cur = []
            continue
        cur.append(i)
    if cur:
        runs.append((cur[0], cur[-1] + 1, "structure"))
    for start, end, tag in list(p.groups) + runs:
        if LEVEL >= 3 and tag != "sky":
            drop.update(range(start, end))
            continue
        if (tag == "small" and LEVEL >= 1) or (tag == "sky" and LEVEL >= 2):
            drop.update(range(start, end))
            continue
        bb = p.bbox(start, end)
        if not bb:
            continue
        for (x0, y0, x1, y1) in keepout:
            if bb[0] < x1 + margin and bb[2] > x0 - margin and bb[1] < y1 + margin and bb[3] > y0 - margin:
                drop.update(range(start, end))
                break
    keep_groups = [g for g in list(p.groups) + runs if not drop.intersection(range(g[0], g[1]))]
    newidx, n = {}, 0
    for i in range(len(p.ops)):
        if i not in drop:
            newidx[i] = n
            n += 1
    p.ops = [op for i, op in enumerate(p.ops) if i not in drop]
    # surviving objects stay whole, movable groups (the refiner needs them)
    p.groups = sorted(((newidx[a], newidx[b - 1] + 1, t) for a, b, t in keep_groups), key=lambda g: g[0])
TOP, BOTTOM, LEFT, RIGHT = 40, 680, 40, 572
GROUND = 600


def _puffy(cx, cy, rx, ry, bumps=6, depth=.22, flat_bottom=True, n=140):
    """Scalloped blob: bumps on top, flat-ish bottom (clouds, tree tops, bushes)."""
    pts = []
    for i in range(n):
        t = 2 * math.pi * i / n
        sy = math.sin(t)
        bump = abs(math.sin(bumps * t / 2)) * depth if (sy < .35 or not flat_bottom) else 0
        k = 1 + bump
        y = cy + ry * sy * (k if sy < 0 else (.55 if flat_bottom else k))
        pts.append((cx + rx * math.cos(t) * k, y))
    return pts


def _cloud(p, x, y, s):
    p.shape(_puffy(x, y, s * .85, s * .42, bumps=7, depth=.18), LW * .8)


def _sun(p, x, y, s):
    for i in range(10):
        a = i * math.pi / 5
        p.line(x + math.cos(a) * s * 1.25, y + math.sin(a) * s * 1.25, x + math.cos(a) * s * 1.6, y + math.sin(a) * s * 1.6, LW * .8)
    p.shape(circle_pts(x, y, s), LW)


def _tree(p, x, y, s):
    p.shape([(x - s * .1, y), (x - s * .07, y - s * .62), (x + s * .07, y - s * .62), (x + s * .1, y)], LW)
    p.shape(_puffy(x, y - s * .85, s * .45, s * .38, bumps=9, depth=.14, flat_bottom=False), LW)


def _pine(p, x, y, s, snow=False):
    p.shape([(x - s * .08, y), (x - s * .08, y - s * .2), (x + s * .08, y - s * .2), (x + s * .08, y)], LW)
    for k in range(3):
        w = s * (.45 - k * .1)
        yb = y - s * (.2 + k * .28)
        p.shape([(x - w, yb), (x, yb - s * .42), (x + w, yb)], LW)


def _bush(p, x, y, s):
    p.shape(_puffy(x, y - s * .2, s * .7, s * .28, bumps=8, depth=.2), LW * .8)


def _flower(p, x, y, s):
    p.line(x, y, x, y - s, LW * .7)
    for i in range(5):
        a = i * 2 * math.pi / 5
        p.shape(circle_pts(x + math.cos(a) * s * .2, y - s + math.sin(a) * s * .2, s * .16), LW * .6)
    p.shape(circle_pts(x, y - s, s * .12), LW * .6)


def _house(p, x, y, s):
    p.shape([(x - s * .5, y), (x - s * .5, y - s * .6), (x + s * .5, y - s * .6), (x + s * .5, y)], LW)
    p.shape([(x - s * .62, y - s * .6), (x, y - s * 1.05), (x + s * .62, y - s * .6)], LW)
    p.shape([(x - s * .12, y), (x - s * .12, y - s * .32), (x + s * .12, y - s * .32), (x + s * .12, y)], LW * .8)
    for dx in (-.32, .32):
        p.shape([(x + dx * s - s * .1, y - s * .45), (x + dx * s + s * .1, y - s * .45), (x + dx * s + s * .1, y - s * .28),
                 (x + dx * s - s * .1, y - s * .28)], LW * .7)


def _palm(p, x, side=1):
    """Palm tree with non-overlapping fronds (no tiny pockets)."""
    tx = x + side * 25
    p.shape(bez((x, GROUND), (x + side * 5, 450), (x + side * 10, 380), (tx, 335), 12) +
            bez((tx + side * 16, 335), (x + side * 28, 380), (x + side * 22, 450), (x + side * 20, GROUND), 12), LW)
    for a in (-165, -115, -65, -15):
        t = math.radians(a)
        p.shape(ell(tx + 8 * side + math.cos(t) * 50, 318 + math.sin(t) * 26, 46, 13, a), LW * .8)


def _ground(p, y=GROUND, wavy=False):
    if wavy:
        p.poly([(x, y + 6 * math.sin(x / 40)) for x in range(LEFT, RIGHT + 1, 8)], LW)
    else:
        p.line(LEFT, y, RIGHT, y, LW)


# ----------------------------------------------------------------- scenes --
def park(p, rng):
    G(p, _sun, 480, 120, 34)
    G(p, _cloud, 160, 120, 70)
    G(p, _cloud, 330, 170, 50)
    G(p, _tree, 95, GROUND - 5, 170)
    G(p, _tree, 505, GROUND - 5, 140)
    G(p, _bush, 300, GROUND, 80)
    _ground(p)
    for x in (170, 420, 460):
        _small(p, _flower, x, GROUND + 50, 34)
    return GROUND


def beach(p, rng):
    G(p, _sun, 470, 110, 34)
    G(p, _cloud, 150, 110, 60)
    y_sea = 420
    p.poly([(x, y_sea + 5 * math.sin(x / 25)) for x in range(LEFT, RIGHT + 1, 6)], LW)
    p.poly([(x, y_sea + 40 + 5 * math.sin(x / 25 + 1)) for x in range(LEFT, 330, 6)], LW * .6)
    _small(p, artgen.boat, 200, y_sea - 50, 60)
    G(p, _palm, 520, 1)
    _ground(p, GROUND, wavy=True)
    # sandcastle
    x0 = 90
    p.shape([(x0, GROUND), (x0, GROUND - 60), (x0 + 15, GROUND - 60), (x0 + 15, GROUND - 50), (x0 + 30, GROUND - 50), (x0 + 30, GROUND - 60),
             (x0 + 45, GROUND - 60), (x0 + 45, GROUND - 50), (x0 + 60, GROUND - 50), (x0 + 60, GROUND - 60), (x0 + 75, GROUND - 60),
             (x0 + 75, GROUND)], LW * .8)
    p.line(x0 + 37, GROUND - 60, x0 + 37, GROUND - 85, 2).shape([(x0 + 37, GROUND - 85), (x0 + 55, GROUND - 78), (x0 + 37, GROUND - 72)], 2)
    for x, y in ((300, 650), (420, 660)):
        _small(p, lambda pp, x=x, y=y: pp.shape(circle_pts(x, y, 12, 8, 14, math.pi, 2 * math.pi) + [(x - 12, y)], 2.5))
    return GROUND


def space(p, rng):
    for _ in range(18):
        x, y = rng.uniform(LEFT + 15, RIGHT - 15), rng.uniform(TOP + 15, 430)
        _small(p, lambda pp, x=x, y=y, r=rng.uniform(6, 13): pp.shape(artgen.star_pts(x, y, r), 2))
    p.shape(circle_pts(150, 170, 55), LW)
    p.poly(ell(150, 170, 95, 22, -15, 40, .15, math.pi - .15), LW)
    for cx, cy, rr in ((130, 155, 10), (170, 190, 8)):
        p.poly(circle_pts(cx, cy, rr), 2, True)
    p.shape(circle_pts(470, 120, 30), LW)
    G(p, artgen.rocket, 470, 330, 90)
    p.poly(bez((LEFT, GROUND - 10), (200, GROUND - 40), (400, GROUND + 10), (RIGHT, GROUND - 20)), LW)
    for x, y, rr in ((120, 640, 22), (330, 655, 16), (480, 630, 26)):
        _small(p, lambda pp, x=x, y=y, rr=rr: pp.poly(ell(x, y, rr, rr * .4), LW * .7, True))
    return GROUND


def farm(p, rng):
    G(p, _sun, 110, 110, 30)
    p.poly(bez((LEFT, 470), (200, 400), (380, 420), (RIGHT, 470)), LW * .7)
    x0, y0 = 390, GROUND
    p.shape([(x0 - 90, y0), (x0 - 90, y0 - 140), (x0, y0 - 210), (x0 + 90, y0 - 140), (x0 + 90, y0)], LW)
    p.shape([(x0 - 35, y0), (x0 - 35, y0 - 80), (x0 + 35, y0 - 80), (x0 + 35, y0)], LW)
    p.line(x0 - 35, y0 - 80, x0 + 35, y0, 2.5).line(x0 + 35, y0 - 80, x0 - 35, y0, 2.5)
    p.shape(circle_pts(x0, y0 - 150, 18), LW * .7)
    def fence(pp):
        for x in range(LEFT + 10, 270, 45):
            pp.shape([(x, GROUND), (x, GROUND - 60), (x + 6, GROUND - 68), (x + 12, GROUND - 60), (x + 12, GROUND)], 3)
        pp.line(LEFT, GROUND - 45, 270, GROUND - 45, 3).line(LEFT, GROUND - 20, 270, GROUND - 20, 3)
    G(p, fence)
    G(p, _cloud, 230, 140, 55)
    _ground(p)
    p.shape([(500, GROUND), (505, GROUND - 40), (560, GROUND - 40), (565, GROUND)], 3)
    return GROUND


def forest(p, rng):
    for x, s in ((80, 210), (200, 170), (430, 190), (540, 220)):
        G(p, _pine, x, GROUND - 10, s)
    _ground(p)
    for x, s in ((330, 40), (390, 28)):
        def mush(p, x=x, s=s):
            p.shape(circle_pts(x, GROUND - s * .6, s * .8, s * .55, 20, math.pi, 2 * math.pi) + [(x - s * .8, GROUND - s * .6)], LW * .8)
            p.shape([(x - s * .25, GROUND - s * .6), (x - s * .2, GROUND), (x + s * .2, GROUND), (x + s * .25, GROUND - s * .6)], LW * .8)
            for dx, dy in ((-.35, -.85), (.2, -.95), (.45, -.7)):
                p.poly(circle_pts(x + dx * s, GROUND + dy * s, s * .1), 2, True)
        _small(p, mush)
    _small(p, artgen.butterfly, 300, 200, 50)
    _small(p, artgen.butterfly, 150, 300, 34)
    p.shape(ell(520, GROUND + 30, 60, 18), LW * .8)
    return GROUND


def underwater(p, rng):
    for _ in range(16):
        x, y = rng.uniform(LEFT + 15, RIGHT - 15), rng.uniform(TOP + 20, 450)
        _small(p, lambda pp, x=x, y=y, r=rng.uniform(4, 11): pp.poly(circle_pts(x, y, r), 2, True))
    for x in (70, 120, 520):
        p.poly([(x + 14 * math.sin(k / 3), GROUND - k * 14) for k in range(18)], LW * .8)
        p.poly([(x + 18 + 14 * math.sin(k / 3 + 1), GROUND - k * 11) for k in range(16)], LW * .8)
    _small(p, artgen.fish, 430, 170, 60)
    _small(p, artgen.fish, 150, 260, 44)
    p.poly(bez((LEFT, GROUND), (180, GROUND - 20), (380, GROUND + 15), (RIGHT, GROUND - 10)), LW)
    for x, s in ((470, 50), (250, 30)):
        p.shape(circle_pts(x, GROUND + 5, s, s * .6, 20, math.pi, 2 * math.pi) + [(x - s, GROUND + 5)], LW)
    _small(p, lambda pp: pp.shape(_shell(340, 660, 20), 3))
    return GROUND


def _shell(x, y, s):
    return [(x, y)] + [(x + math.cos(a) * s, y - abs(math.sin(a)) * s * 1.1) for a in [math.pi + i * math.pi / 10 for i in range(11)]]


def castle(p, rng):
    G(p, _cloud, 140, 120, 60)
    G(p, _cloud, 470, 90, 45)
    # rainbow
    for k in range(4):
        p.poly(circle_pts(300, 470, 250 - k * 18, 220 - k * 16, 40, math.pi * 1.05, math.pi * 1.95), LW * .7)
    x0, y0 = 306, GROUND - 20
    p.shape([(x0 - 120, y0), (x0 - 120, y0 - 150), (x0 + 120, y0 - 150), (x0 + 120, y0)], LW)
    for dx in (-140, 100):
        p.shape([(x0 + dx, y0), (x0 + dx, y0 - 210), (x0 + dx + 40, y0 - 210), (x0 + dx + 40, y0)], LW)
        p.shape([(x0 + dx - 8, y0 - 210), (x0 + dx + 20, y0 - 270), (x0 + dx + 48, y0 - 210)], LW)
        p.line(x0 + dx + 20, y0 - 270, x0 + dx + 20, y0 - 300, 2.5).shape([(x0 + dx + 20, y0 - 300), (x0 + dx + 45, y0 - 292), (x0 + dx + 20, y0 - 284)], 2.5)
    for k in range(6):
        p.shape([(x0 - 100 + k * 40, y0 - 150), (x0 - 100 + k * 40, y0 - 170), (x0 - 80 + k * 40, y0 - 170), (x0 - 80 + k * 40, y0 - 150)], LW * .8)
    p.shape(circle_pts(x0, y0 - 40, 35, 45, 20, math.pi, 2 * math.pi) + [(x0 + 35, y0), (x0 - 35, y0)], LW)
    p.poly(bez((LEFT, GROUND), (200, GROUND - 30), (400, GROUND + 20), (RIGHT, GROUND - 10)), LW)
    return GROUND


def bedroom(p, rng):
    p.line(LEFT, 470, RIGHT, 470, LW * .6)
    p.shape([(370, 120), (540, 120), (540, 300), (370, 300)], LW)
    p.line(455, 120, 455, 300, 3).line(370, 210, 540, 210, 3)
    _small(p, artgen.moon, 500, 165, 45)
    for x, y in ((400, 150), (420, 260), (510, 260)):
        _small(p, lambda pp, x=x, y=y: pp.shape(artgen.star_pts(x, y, 9), 2))
    p.shape([(LEFT + 10, GROUND), (LEFT + 10, 420), (LEFT + 40, 420), (LEFT + 40, 500), (260, 500), (260, GROUND)], LW)
    p.shape(ell(110, 490, 50, 22), LW * .8)
    p.shape([(LEFT + 40, 520), (260, 520), (260, 560), (LEFT + 40, 560)], LW * .7)
    # lamp
    p.shape([(470, GROUND), (470, 500), (520, 500), (520, GROUND)], LW)
    p.line(495, 500, 495, 440, 3).shape([(470, 440), (520, 440), (508, 400), (482, 400)], LW * .8)
    _ground(p)
    p.poly(ell(330, 640, 120, 30), LW * .7, True)
    return GROUND


def _bunting(p):
    for k in range(9):
        x0 = LEFT + k * (RIGHT - LEFT) / 9
        x1 = x0 + (RIGHT - LEFT) / 9
        p.shape([(x0 + 4, 92 + 8 * math.sin(k)), ((x0 + x1) / 2, 140), (x1 - 4, 92 + 8 * math.sin(k + 1))], 2.5)
    p.poly(bez((LEFT, 90), (200, 110), (400, 110), (RIGHT, 90)), 2.5)


def party(p, rng):
    G(p, _bunting, tag="sky")      # flags + string come and go together (no orphan string)
    for x, y in ((100, 230), (150, 200), (480, 220)):
        _small(p, artgen.balloon, x, y, 80)
    tx = 420
    p.shape([(tx - 90, GROUND - 120), (tx + 90, GROUND - 120), (tx + 90, GROUND - 105), (tx - 90, GROUND - 105)], LW)
    p.line(tx - 75, GROUND - 105, tx - 75, GROUND, LW).line(tx + 75, GROUND - 105, tx + 75, GROUND, LW)
    p.shape([(tx - 45, GROUND - 120), (tx - 45, GROUND - 190), (tx + 45, GROUND - 190), (tx + 45, GROUND - 120)], LW)
    p.poly([(x, GROUND - 165 + 8 * math.sin((x - tx) / 6)) for x in range(tx - 45, tx + 46, 5)], LW * .6)
    for dx in (-20, 0, 20):
        p.shape([(tx + dx - 4, GROUND - 190), (tx + dx - 4, GROUND - 215), (tx + dx + 4, GROUND - 215), (tx + dx + 4, GROUND - 190)], 2)
        p.shape(ell(tx + dx, GROUND - 225, 5, 9), 2)
    _ground(p)
    for x in (110, 170):
        p.shape([(x - 25, GROUND), (x - 25, GROUND - 45), (x + 25, GROUND - 45), (x + 25, GROUND)], LW * .8)
        p.line(x, GROUND, x, GROUND - 45, 2.5)
    return GROUND


def garden(p, rng):
    G(p, _sun, 110, 110, 30)
    G(p, _cloud, 420, 120, 60)
    for x0, x1 in ((LEFT, 230), (380, RIGHT)):      # two fence sections (each clears as one piece)
        def fence(pp, x0=x0, x1=x1):
            for x in range(x0, x1 - 20, 38):
                pp.shape([(x, GROUND - 5), (x, GROUND - 95), (x + 13, GROUND - 110), (x + 26, GROUND - 95), (x + 26, GROUND - 5)], 3)
            pp.line(x0, GROUND - 70, x1, GROUND - 70, 3).line(x0, GROUND - 30, x1, GROUND - 30, 3)
        G(p, fence)
    for x in (70, 160, 450, 530):
        _small(p, _flower, x, GROUND + 10, rng.uniform(80, 120))
    _small(p, artgen.butterfly, 300, 220, 45)
    _small(p, artgen.snail, 480, GROUND + 50, 40)
    _ground(p)
    return GROUND


def winter(p, rng):
    for _ in range(20):
        x, y = rng.uniform(LEFT + 10, RIGHT - 10), rng.uniform(TOP + 10, 480)
        def flake(pp, x=x, y=y, s=rng.uniform(5, 10)):
            for a in range(3):
                t = a * math.pi / 3
                pp.line(x - math.cos(t) * s, y - math.sin(t) * s, x + math.cos(t) * s, y + math.sin(t) * s, 1.8)
        _small(p, flake)
    G(p, _pine, 90, GROUND, 200)
    G(p, _pine, 520, GROUND, 170)
    # snowman
    sx = 430
    p.shape(circle_pts(sx, GROUND - 45, 45), LW)
    p.shape(circle_pts(sx, GROUND - 115, 33), LW)
    p.shape(circle_pts(sx, GROUND - 168, 25), LW)
    p.dot(sx - 8, GROUND - 172, 3).dot(sx + 8, GROUND - 172, 3)
    p.shape([(sx, GROUND - 165), (sx + 22, GROUND - 162), (sx, GROUND - 158)], 2)
    p.shape([(sx - 22, GROUND - 188), (sx + 22, GROUND - 188), (sx + 16, GROUND - 225), (sx - 16, GROUND - 225)], LW * .8)
    p.line(sx - 30, GROUND - 120, sx - 70, GROUND - 150, 3).line(sx + 30, GROUND - 120, sx + 70, GROUND - 150, 3)
    p.poly(bez((LEFT, GROUND), (200, GROUND - 25), (400, GROUND + 15), (RIGHT, GROUND - 5)), LW)
    return GROUND


def town(p, rng):
    G(p, _sun, 500, 100, 28)
    G(p, _cloud, 180, 110, 55)
    for x, s in ((100, 150), (240, 130), (470, 160)):
        G(p, _house, x, GROUND - 50, s)
    G(p, _tree, 350, GROUND - 50, 120)
    p.line(LEFT, GROUND - 50, RIGHT, GROUND - 50, LW)
    p.line(LEFT, GROUND + 30, RIGHT, GROUND + 30, LW)
    for x in range(LEFT + 20, RIGHT, 70):
        p.line(x, GROUND - 10, x + 35, GROUND - 10, 3)
    return GROUND - 50


def jungle(p, rng):
    # volcano with smoke
    p.shape([(300, 380), (360, 200), (420, 200), (500, 380)], LW)
    p.poly([(360, 200), (375, 225), (390, 205), (405, 228), (420, 200)], LW * .6)
    G(p, _cloud, 395, 150, 45)
    G(p, _cloud, 430, 90, 35)
    for x, side in ((80, 1), (540, -1)):
        G(p, _palm, x, side)
    for x in (200, 470):
        for k in range(5):
            a = math.radians(-160 + k * 35)
            p.shape(ell(x + math.cos(a) * 28, GROUND - 15 + math.sin(a) * 28, 30, 10, math.degrees(a)), LW * .7)
    p.poly(bez((LEFT, 380), (200, 360), (400, 400), (RIGHT, 380)), LW * .6)
    _ground(p)
    p.shape(ell(380, GROUND - 22, 18, 24), LW * .8)
    p.poly([(364, GROUND - 25), (372, GROUND - 32), (380, GROUND - 24), (388, GROUND - 32), (396, GROUND - 25)], 2)
    return GROUND


def hero_city(p, rng):
    for x, w, h in ((LEFT, 80, 300), (130, 70, 380), (210, 90, 260), (310, 70, 420), (390, 90, 320), (490, 82, 360)):
        p.shape([(x, GROUND), (x, GROUND - h), (x + w, GROUND - h), (x + w, GROUND)], LW)
        for wy in range(int(GROUND - h + 25), GROUND - 40, 45):
            for wx in (x + 12, x + w - 30):
                p.shape([(wx, wy), (wx + 18, wy), (wx + 18, wy + 22), (wx, wy + 22)], 2)
    G(p, _cloud, 150, 120, 50)
    G(p, _cloud, 470, 90, 40)
    G(p, lambda pp: pp.shape(artgen.star_pts(300, 110, 26), LW * .8), tag="sky")
    _ground(p)
    return GROUND


SCENES = {"park": park, "beach": beach, "space": space, "farm": farm, "forest": forest, "underwater": underwater,
          "castle": castle, "bedroom": bedroom, "party": party, "garden": garden, "winter": winter, "town": town,
          "jungle": jungle, "hero_city": hero_city}
