"""Original character system (all designs are MIDAS's own; no franchise characters).

critter(page, species, fx, fy, H, pose, expr, flip, acc, hold)
  draws a cute chibi character standing with feet at (fx, fy), total height H, into a draw.Page.
  Every body part is a white-filled shape, so characters cleanly hide the scenery behind them.
  Returns anchor points (hands, head top) so scenes can place props, speech, friends.

Species: bear bunny cat puppy fox pig mouse panda lion owl penguin frog elephant dino unicorn dragon
         monkey capybara axolotl sheep cow + special builders: octopus whale robot alien
Poses:   idle wave cheer hold run sit fly
Faces:   happy grin surprised sleepy wink
Extras:  cape mask crown party_hat helmet scarf bow glasses emblem:star|bolt|heart|paw
Holds:   balloon ice_cream flower star_wand book present shovel kite
"""
import math

from .draw import Page, bez, circle_pts, ell

SPECIES = {
    "bear":     dict(ears="round", muzzle="snout", tail="stub", belly=True),
    "bunny":    dict(ears="long", muzzle="bunny", tail="puff", belly=True),
    "cat":      dict(ears="pointy", muzzle="cat", tail="long"),
    "puppy":    dict(ears="floppy", muzzle="snout", tail="wag", spots=True),
    "fox":      dict(ears="tall", muzzle="fox", tail="fluffy", belly=True),
    "pig":      dict(ears="small", muzzle="pig", tail="curly"),
    "mouse":    dict(ears="big_round", muzzle="cat", tail="thin"),
    "panda":    dict(ears="round", muzzle="snout", tail="stub", patches=True),
    "lion":     dict(ears="round", muzzle="snout", tail="tuft", mane=True),
    "owl":      dict(ears="tufts", muzzle="beak", tail="none", wings=True, belly=True, head="wide"),
    "penguin":  dict(ears="none", muzzle="beak", tail="none", wings=True, belly=True),
    "frog":     dict(ears="frog", muzzle="none", tail="none", head="wide", mouth="wide"),
    "elephant": dict(ears="elephant", muzzle="trunk", tail="thin"),
    "dino":     dict(ears="none", muzzle="nostrils", tail="dino", spikes=True, belly=True, head="big", mouth="wide"),
    "unicorn":  dict(ears="pointy", muzzle="nostrils", tail="flow", horn=True, hair=True, lashes=True),
    "dragon":   dict(ears="none", muzzle="nostrils", tail="spade", spikes=True, belly=True, horns=True, wings_back=True, mouth="wide"),
    "monkey":   dict(ears="side", muzzle="monkey", tail="curl"),
    "capybara": dict(ears="tiny", muzzle="blunt", tail="none", head="oval"),
    "axolotl":  dict(ears="gills", muzzle="none", tail="fin", mouth="wide"),
    "sheep":    dict(ears="side", muzzle="cat", tail="puff", fluffy=True),
    "cow":      dict(ears="side", muzzle="cow", tail="tuft", horns=True, spots=True),
    "wolf":     dict(ears="tall", muzzle="fox", tail="fluffy", belly=True),
    "turtle":   dict(ears="none", muzzle="none", tail="none", shell=True),
    "duck":     dict(ears="none", muzzle="bill", tail="none", wings=True, tuft=True),
}
SPECIAL = {"octopus", "whale", "robot", "alien"}
ALIASES = {"dog": ("puppy", ["collar"]), "kitten": ("cat", ["bow"]), "doggo": ("wolf", ["collar"])}
ALL_SPECIES = list(SPECIES) + sorted(SPECIAL)
LW = 4.5
KAWAII = True   # bold & easy best-seller look: big glossy eyes + blush strokes
SHINE = (254, 254, 254)
DETAIL = 2   # 2 = full detail, 1 = fewer small parts, 0 = biggest simplest shapes (set by the page builder)


class _Pen:
    """Collects ops in local space, mirrors if needed, then writes to the page."""

    def __init__(self, fx, flip):
        self.p, self.fx, self.flip = Page(), fx, flip

    def X(self, x):
        return self.fx - (x - self.fx) if self.flip else x

    def pts(self, pts):
        return [(self.X(x), y) for x, y in pts]

    def shape(self, pts, w=LW, fill=(255, 255, 255)):
        self.p.shape(self.pts(pts), w, fill)

    def poly(self, pts, w=LW, closed=False):
        self.p.poly(self.pts(pts), w, closed)

    def dot(self, x, y, r, color=None):
        self.p.dot(self.X(x), y, r, color)
        return self

    def flush(self, page):
        page.ops.extend(self.p.ops)


def _star(cx, cy, r, n=5, inner=0.45):
    return [(cx + math.cos(-math.pi / 2 + i * math.pi / n) * (r if i % 2 == 0 else r * inner),
             cy + math.sin(-math.pi / 2 + i * math.pi / n) * (r if i % 2 == 0 else r * inner)) for i in range(2 * n)]


def _heart(cx, cy, r):
    pts = []
    for i in range(40):
        t = i / 40 * 2 * math.pi
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        pts.append((cx + x * r / 17, cy - y * r / 17))
    return pts


def _bolt(cx, cy, r):
    return [(cx - .2 * r, cy - r), (cx + .45 * r, cy - r), (cx + .1 * r, cy - .15 * r), (cx + .5 * r, cy - .15 * r),
            (cx - .35 * r, cy + r), (cx - .05 * r, cy + .1 * r), (cx - .45 * r, cy + .1 * r)]


def emblem(pen, kind, cx, cy, r):
    if kind == "star":
        pen.shape(_star(cx, cy, r), LW * .6)
    elif kind == "heart":
        pen.shape(_heart(cx, cy, r * .9), LW * .6)
    elif kind == "bolt":
        pen.shape(_bolt(cx, cy, r), LW * .6)
    elif kind == "paw":
        pen.shape(ell(cx, cy + r * .25, r * .45, r * .38), LW * .5)
        for dx, dy in ((-.45, -.35), (-.15, -.6), (.15, -.6), (.45, -.35)):
            pen.shape(ell(cx + dx * r, cy + dy * r, r * .16, r * .2), LW * .5)


def held_item(page, kind, hx, hy, s, cx=None):
    """Draw an item at a hand position (s = character height). cx = body centre: tall items lean AWAY from the head."""
    out = 1 if cx is None or hx >= cx else -1
    if kind == "balloon":
        bx, by = hx + out * s * .2, hy - s * .55
        page.poly(bez((hx, hy), (hx + out * s * .1, hy - s * .15), (bx - out * s * .08, by + s * .25), (bx, by + s * .16)), 2)
        page.shape(ell(bx, by, s * .14, s * .17), LW)
        page.shape([(bx - s * .025, by + s * .17), (bx + s * .025, by + s * .17), (bx, by + s * .2)], 2.5)
        page.poly(ell(bx - s * .05, by - s * .07, s * .03, s * .05, 20, 40, 3.6, 5.5), 2)
    elif kind == "ice_cream":
        page.shape([(hx - s * .06, hy - s * .06), (hx + s * .06, hy - s * .06), (hx, hy + s * .12)], LW * .8)
        page.shape(circle_pts(hx, hy - s * .11, s * .075), LW * .8)
        page.dot(hx - s * .02, hy - s * .13, s * .008).dot(hx + s * .025, hy - s * .1, s * .008)
    elif kind == "flower":
        page.line(hx, hy, hx, hy - s * .25, 3)
        for i in range(5):
            a = i * 2 * math.pi / 5
            page.shape(circle_pts(hx + math.cos(a) * s * .055, hy - s * .3 + math.sin(a) * s * .055, s * .045), 3)
        page.shape(circle_pts(hx, hy - s * .3, s * .035), 3)
    elif kind == "star_wand":
        page.line(hx, hy + s * .04, hx + s * .05, hy - s * .25, 3.5)
        page.shape(_star(hx + s * .06, hy - s * .3, s * (.09 if DETAIL >= 2 else .13), 5, .5 if DETAIL >= 2 else .58), LW * .8)
    elif kind == "book":
        page.shape([(hx - s * .13, hy - s * .1), (hx, hy - s * .07), (hx + s * .13, hy - s * .1), (hx + s * .13, hy + s * .06),
                    (hx, hy + s * .09), (hx - s * .13, hy + s * .06)], LW * .8)
        page.line(hx, hy - s * .07, hx, hy + s * .09, 2.5)
    elif kind == "present":
        page.shape([(hx - s * .1, hy - s * .12), (hx + s * .1, hy - s * .12), (hx + s * .1, hy + s * .06), (hx - s * .1, hy + s * .06)], LW * .8)
        page.line(hx, hy - s * .12, hx, hy + s * .06, 3).line(hx - s * .1, hy - s * .04, hx + s * .1, hy - s * .04, 3)
        page.shape(ell(hx - s * .04, hy - s * .15, s * .04, s * .025, -20), 2.5).shape(ell(hx + s * .04, hy - s * .15, s * .04, s * .025, 20), 2.5)
    elif kind == "shovel":
        page.line(hx, hy - s * .12, hx, hy + s * .15, 3.5)
        page.shape([(hx - s * .05, hy + s * .15), (hx + s * .05, hy + s * .15), (hx + s * .04, hy + s * .27), (hx, hy + s * .3),
                    (hx - s * .04, hy + s * .27)], LW * .8)
    elif kind == "kite":
        kx, ky = hx + out * s * .42, hy - s * .62
        page.poly(bez((hx, hy), (hx + out * s * .1, hy - s * .3), (kx - out * s * .2, ky + s * .2), (kx, ky + s * .14)), 2)
        page.shape([(kx, ky - s * .16), (kx + s * .11, ky), (kx, ky + s * .14), (kx - s * .11, ky)], LW * .8)
        if DETAIL >= 2:
            page.line(kx, ky - s * .16, kx, ky + s * .14, 2).line(kx - s * .11, ky, kx + s * .11, ky, 2)


POSES = {  # arm angles (degrees from straight down, positive = outward/up), leg spread
    "idle": (25, 25, 0), "wave": (25, 150, 0), "cheer": (150, 150, 6), "hold": (25, 75, 0), "run": (60, -40, 14),
    "sit": (30, 30, 0), "fly": (165, 120, 10),
}


def critter(page, species="bear", fx=306, fy=600, H=300, pose="idle", expr="happy", flip=False, acc=(), hold=None):
    from . import people
    if species in people.ROLES:
        return people.person(page, species, fx, fy, H, pose, expr, flip, acc, hold)
    if species in ALIASES:
        species, extra = ALIASES[species]
        acc = list(acc or []) + [a for a in extra if a not in (acc or [])]
    if species in SPECIAL:
        return SPECIAL_BUILDERS[species](page, fx, fy, H, expr, flip, acc, hold)
    sp = SPECIES.get(species, SPECIES["bear"])
    pen = _Pen(fx, flip)
    acc = list(acc or [])
    head_big = 1.12 if sp.get("head") == "big" else 1.0
    r = 0.29 * H * head_big
    sit = pose == "sit"
    hx, hy = fx, fy - H + r + (H * .08 if sit else 0)
    by = fy - (0.2 if sit else 0.27) * H
    brx, bry = 0.21 * H, (0.17 if sit else 0.2) * H
    a_l, a_r, spread = POSES.get(pose, POSES["idle"])

    # --- behind the body: cape, wings, tail
    if "cape" in acc:
        flow = 0.25 * H if pose in ("fly", "run") else 0
        pen.shape([(fx - brx * .7, by - bry * .8), (fx + brx * .7, by - bry * .8), (fx + brx * 1.3 + flow, fy - H * .02),
                   (fx + brx * .4 + flow, fy + H * .01), (fx - brx * .2 + flow * .6, fy - H * .03), (fx - brx * 1.2 + flow * .3, fy)], LW)
    if sp.get("wings_back"):
        for sg in (-1, 1):
            pen.shape([(fx + sg * brx * .6, by - bry * .5), (fx + sg * brx * 2.1, by - bry * 1.9), (fx + sg * brx * 1.9, by - bry * .7),
                       (fx + sg * brx * 2.2, by - bry * .4), (fx + sg * brx * 1.6, by + bry * .1), (fx + sg * brx * .8, by)], LW)
    tail = sp.get("tail")
    tx, ty = fx + brx * .9, by + bry * .4
    if tail == "long" or tail == "thin":
        pen.poly(bez((tx, ty), (tx + H * .25, ty), (tx + H * .2, ty - H * .35), (tx + H * .32, ty - H * .32)), LW * (1.6 if tail == "long" else 1))
    elif tail == "wag":
        pen.shape(ell(tx + H * .08, ty - H * .08, H * .1, H * .04, -50), LW)
    elif tail == "fluffy":
        pen.shape(ell(tx + H * .14, ty - H * .08, H * .2, H * .09, -35), LW)
        pen.poly(ell(tx + H * .26, ty - H * .17, H * .07, H * .05, -35, 20, 0, 6.3)[:14], LW * .6)
    elif tail == "curly":
        pen.poly([(tx + math.cos(t) * H * (.02 + t * .008), ty - H * .03 + math.sin(t) * H * (.02 + t * .008)) for t in [i * .3 for i in range(22)]], LW * .8)
    elif tail == "puff":
        pen.shape([(tx + H * .04 + math.cos(t) * H * (.07 + .012 * math.sin(6 * t)), ty + math.sin(t) * H * (.07 + .012 * math.sin(6 * t)))
                   for t in [i * math.pi / 30 for i in range(60)]], LW)
    elif tail == "stub":
        pen.shape(circle_pts(tx + H * .02, ty + H * .02, H * .05), LW)
    elif tail == "tuft" or tail == "flow":
        pen.poly(bez((tx, ty), (tx + H * .2, ty + H * .05), (tx + H * .22, ty - H * .15), (tx + H * .28, ty - H * .2)), LW)
        pen.shape(ell(tx + H * .29, ty - H * .23, H * .07, H * .05, -40), LW)
        if tail == "flow":
            pen.poly(bez((tx, ty + H * .02), (tx + H * .15, ty + H * .15), (tx + H * .3, ty + H * .05), (tx + H * .33, ty - H * .05)), LW * .7)
    elif tail in ("dino", "spade"):
        pts = bez((tx - H * .05, ty - H * .08), (tx + H * .25, ty - H * .02), (tx + H * .35, ty + H * .02), (tx + H * .45, ty - H * .12), 16)
        pts += bez((tx + H * .45, ty - H * .12), (tx + H * .3, ty + H * .12), (tx + H * .15, ty + H * .12), (tx - H * .05, ty + H * .1), 16)
        pen.shape(pts, LW)
        if tail == "spade":
            pen.shape([(tx + H * .45, ty - H * .12), (tx + H * .55, ty - H * .2), (tx + H * .52, ty - H * .08), (tx + H * .6, ty - H * .02),
                       (tx + H * .46, ty - H * .05)], LW * .8)
    elif tail == "fin":
        pen.shape(bez((tx - H * .05, ty - H * .06), (tx + H * .3, ty - H * .25), (tx + H * .4, ty + H * .1), (tx - H * .05, ty + H * .08), 30), LW)

    # --- legs
    if sit:
        for sg in (-1, 1):
            pen.shape(ell(fx + sg * brx * .55, fy - H * .05, H * .085, H * .065, sg * -15), LW)
    else:
        for sg in (-1, 1):
            lx = fx + sg * (H * .09 + spread * .3)
            if DETAIL >= 2:
                pen.shape(ell(lx, fy - H * .06, H * .07, H * .075, sg * spread * .8), LW)
                pen.shape(ell(lx + sg * H * .01, fy - H * .015, H * .085, H * .035), LW)
            else:
                pen.shape(ell(lx + sg * H * .01, fy - H * .045, H * .085, H * .055), LW)

    # --- arms (wings for birds)
    hands = {}
    for sg, ang in ((-1, a_l), (1, a_r)):
        sx, sy = fx + sg * brx * .75, by - bry * .55
        th = math.radians(ang)
        L = H * (.19 if not sp.get("wings") else .2)
        ex, ey = sx + sg * math.sin(th) * L, sy + math.cos(th) * L
        cx, cy = (sx + ex) / 2, (sy + ey) / 2
        rot = math.degrees(math.atan2(ey - sy, ex - sx))
        pen.shape(ell(cx, cy, L / 2 + H * .02, H * (.06 if sp.get("wings") else .048), rot), LW)
        hands["left" if sg < 0 else "right"] = (pen.X(ex), ey)

    # --- body
    if sp.get("fluffy"):
        pen.shape([(fx + math.cos(t) * brx * (1 + .1 * math.sin(9 * t)), by + math.sin(t) * bry * (1 + .1 * math.sin(9 * t)))
                   for t in [i * 2 * math.pi / 90 for i in range(90)]], LW)
    elif sp.get("shell"):
        pen.shape(ell(fx, by, brx * 1.25, bry * 1.05), LW)
        pen.poly(ell(fx, by, brx * 1.05, bry * .85), LW * .6, True)
        hexr = brx * .3
        for dx, dy in (((0, 0), (-1.5, -.9), (1.5, -.9), (-1.5, .9), (1.5, .9)) if DETAIL >= 2 else ()):
            pass
        for dx, dy in ((0, 0), (-1.5, -.9), (1.5, -.9), (-1.5, .9), (1.5, .9)):
            pen.poly([(fx + dx * hexr * .9 + math.cos(k * math.pi / 3) * hexr * .55, by + dy * hexr * .9 + math.sin(k * math.pi / 3) * hexr * .55)
                      for k in range(7)], LW * .45)
    else:
        pen.shape(ell(fx, by, brx, bry), LW)
    if sp.get("belly"):
        pen.poly(ell(fx, by + bry * .15, brx * .6, bry * .65), LW * .6, True)
        if species in ("dino", "dragon") and DETAIL >= 2:
            for k in (-.2, .15, .5):
                pen.poly(circle_pts(fx, by + bry * k, brx * .55, bry * .12, 12, .4, math.pi - .4), LW * .45)
    if sp.get("spots") and DETAIL >= 1:
        pen.poly(ell(fx - brx * .35, by - bry * .2, brx * .2, bry * .15, 20), LW * .5, True)
        pen.poly(ell(fx + brx * .45, by + bry * .3, brx * .16, bry * .12, -15), LW * .5, True)
    for a in acc:
        if a.startswith("emblem:"):
            emblem(pen, a.split(":")[1], fx, by - bry * .1, H * .075)
    if "collar" in acc:
        pen.shape(ell(fx, by - bry * .92, brx * .8, H * .03), LW * .8)
        pen.shape(circle_pts(fx, by - bry * .78, H * .03), LW * .6)
    if "scarf" in acc:
        pen.shape(ell(fx, by - bry * .95, brx * .95, H * .045), LW)
        pen.shape([(fx + brx * .3, by - bry * .9), (fx + brx * .55, by - bry * .9), (fx + brx * .5, by - bry * .2), (fx + brx * .25, by - bry * .3)], LW)

    # --- ears & mane (behind head)
    ears = sp.get("ears")
    if sp.get("mane"):
        n = 16
        pen.shape([(hx + math.cos(t) * r * (1.32 + .1 * math.cos(n * t)), hy + math.sin(t) * r * (1.25 + .1 * math.cos(n * t)))
                   for t in [i * 2 * math.pi / 120 for i in range(120)]], LW)
    for sg in (-1, 1):
        ex = hx + sg * r * .62
        ey = hy - r * .72
        if ears == "round":
            pen.shape(circle_pts(ex, ey, r * .3), LW)
            if DETAIL >= 1:
                pen.poly(circle_pts(ex, ey + r * .03, r * .16), LW * .5, True)
        elif ears == "big_round":
            pen.shape(circle_pts(hx + sg * r * .75, hy - r * .65, r * .45), LW)
            if DETAIL >= 2:
                pen.poly(circle_pts(hx + sg * r * .75, hy - r * .62, r * .28), LW * .5, True)
        elif ears == "long":
            pen.shape(ell(hx + sg * r * .32, hy - r * 1.35, r * (.2 if DETAIL >= 2 else .24), r * .62, sg * 8), LW)
            if DETAIL >= 2:
                pen.poly(ell(hx + sg * r * .32, hy - r * 1.3, r * .1, r * .45, sg * 8), LW * .5, True)
        elif ears in ("pointy", "tall", "small"):
            hgt = {"pointy": .55, "tall": .8, "small": .4 if DETAIL >= 2 else .55}[ears]
            pen.shape([(hx + sg * r * .25, hy - r * .85), (hx + sg * r * .72, hy - r * (.85 + hgt)), (hx + sg * r * .92, hy - r * .45)], LW)
            if DETAIL >= 1:
                pen.poly([(hx + sg * r * .4, hy - r * .82), (hx + sg * r * .7, hy - r * (.78 + hgt * .7)), (hx + sg * r * .8, hy - r * .55)], LW * .5)
        elif ears == "floppy":
            pen.shape(ell(hx + sg * r * .92, hy - r * .05, r * .26, r * .55, sg * -15), LW)
        elif ears == "elephant":
            pen.shape(ell(hx + sg * r * 1.05, hy, r * .55, r * .7, sg * -10), LW)
            if DETAIL >= 2:
                pen.poly(ell(hx + sg * r * 1.08, hy, r * .35, r * .48, sg * -10), LW * .5, True)
        elif ears == "side":
            pen.shape(ell(hx + sg * r * 1.0, hy - r * .1, r * .3, r * .18, sg * -15), LW)
        elif ears == "tiny":
            pen.shape(circle_pts(hx + sg * r * .6, hy - r * .82, r * .15), LW)
        elif ears == "tufts":
            pen.shape([(hx + sg * r * .4, hy - r * .8), (hx + sg * r * .85, hy - r * 1.25), (hx + sg * r * .85, hy - r * .5)], LW)
        elif ears == "frog":
            pen.shape(circle_pts(hx + sg * r * .5, hy - r * .78, r * .33), LW)
        elif ears == "gills":
            for k in (-1, 0, 1):
                pen.shape(ell(hx + sg * r * 1.08, hy - r * .1 + k * r * .3, r * .28, r * .09, sg * (25 * k)), LW * .8)
    if sp.get("horns"):
        for sg in (-1, 1):
            pen.shape([(hx + sg * r * .3, hy - r * .85), (hx + sg * r * .5, hy - r * 1.3), (hx + sg * r * .6, hy - r * .78)], LW)
    if sp.get("spikes"):
        for t in ((-1.2, -0.75, -0.3) if DETAIL >= 2 else (-1.0, -0.45)):     # crest running down the back of the head
            sx, sy = hx + math.cos(t) * r * .92, hy + math.sin(t) * r * .92
            nx, ny = math.cos(t), math.sin(t)
            px_, py_ = -ny, nx
            sz = 1.0 if DETAIL >= 2 else 1.5
            pen.shape([(sx + px_ * r * .13 * sz, sy + py_ * r * .13 * sz), (sx + nx * r * .28 * sz, sy + ny * r * .28 * sz),
                       (sx - px_ * r * .13 * sz, sy - py_ * r * .13 * sz)], LW * .8)
        for k in range(3 if DETAIL >= 2 else 0):   # back plates
            px_, py_ = fx + brx * (.55 + k * .25), by - bry * (.85 - k * .4)
            pen.shape([(px_ - H * .03, py_ + H * .02), (px_ + H * .05, py_ - H * .04), (px_ + H * .04, py_ + H * .05)], LW * .8)

    # --- head
    if sp.get("head") == "wide":
        pen.shape(ell(hx, hy, r * 1.15, r * .9), LW)
    elif sp.get("head") == "oval":
        pen.shape(ell(hx, hy, r * 1.05, r * .85), LW)
    elif sp.get("fluffy"):
        pen.shape([(hx + math.cos(t) * r * (1 + .08 * math.sin(10 * t)), hy + math.sin(t) * r * (1 + .08 * math.sin(10 * t)))
                   for t in [i * 2 * math.pi / 100 for i in range(100)]], LW)
        pen.shape(ell(hx, hy + r * .12, r * .65, r * .6), LW * .7)
    else:
        pen.shape(circle_pts(hx, hy, r, None, 60), LW)
    if sp.get("patches"):
        for sg in (-1, 1):
            pen.shape(ell(hx + sg * r * .38, hy - r * .02, r * .22, r * .28, sg * -25), LW * .5, fill=(60, 60, 60))
    if sp.get("hair"):
        pen.shape(bez((hx - r * .2, hy - r * .95), (hx + r * .5, hy - r * 1.2), (hx + r * 1.0, hy - r * .6), (hx + r * .95, hy + r * .1), 20) +
                  bez((hx + r * .95, hy + r * .1), (hx + r * .7, hy - r * .4), (hx + r * .3, hy - r * .7), (hx - r * .2, hy - r * .95), 20), LW)
    if sp.get("horn"):
        pen.shape([(hx - r * .15, hy - r * .9), (hx + r * .02, hy - r * 1.65), (hx + r * .17, hy - r * .9)], LW)
        for k in (.25, .5):
            pen.poly([(hx - r * .15 + k * r * .17, hy - r * (.9 + k * .75) + r * .05), (hx + r * .17 - k * r * .15, hy - r * (.9 + k * .75) - r * .03)], LW * .5)

    # --- mask (under the eyes)
    eye_y = hy - r * .02
    eye_dx = r * (.4 if sp.get("head") != "wide" else .48)
    if "mask" in acc:
        pen.shape([(hx - r * .9, eye_y - r * .18), (hx, eye_y - r * .28), (hx + r * .9, eye_y - r * .18), (hx + r * .85, eye_y + r * .2),
                   (hx + r * .1, eye_y + r * .18), (hx, eye_y + r * .1), (hx - r * .1, eye_y + r * .18), (hx - r * .85, eye_y + r * .2)], LW * .8)
        for sg in (-1, 1):
            pen.shape(ell(hx + sg * eye_dx, eye_y, r * .17, r * .13), LW * .5)

    # --- face
    er = r * .1
    for sg in (-1, 1):
        ex = hx + sg * eye_dx
        if expr == "sleepy" or (expr == "wink" and sg > 0):
            pen.poly(circle_pts(ex, eye_y - er * .3, er * 1.1, er * .8, 12, .3, math.pi - .3), LW * .7)
        elif ears == "frog":
            pen.dot(hx + sg * r * .5, hy - r * .8, er * 1.1)
            if DETAIL >= 2:
                pen.dot(hx + sg * r * .5 - er * .35, hy - r * .8 - er * .4, er * .35, (255, 255, 255))
        elif KAWAII:
            k = 1.3 if expr == "surprised" else 1.0
            pen.shape(ell(ex, eye_y, er * 1.3 * k, er * 1.6 * k), LW * .4, fill=(0, 0, 0))
            pen.dot(ex - er * .4, eye_y - er * .6, er * .48, SHINE)
            pen.dot(ex + er * .45, eye_y + er * .55, er * .22, SHINE)
        else:
            pen.dot(ex, eye_y, er * (1.3 if expr == "surprised" else 1.0))
            if DETAIL >= 2:
                pen.dot(ex - er * .35, eye_y - er * .4, er * .35, (255, 255, 255))
        if sp.get("lashes") and expr != "sleepy":
            for k in (-.5, 0, .5):     # three outward lashes (lines, not closed shapes: add no tiny spaces)
                a0 = -math.pi / 2 + sg * (.9 + k * .5)
                pen.poly([(ex + math.cos(a0) * er * 1.1, eye_y + math.sin(a0) * er * 1.1),
                          (ex + math.cos(a0) * er * 2.2, eye_y + math.sin(a0) * er * 2.2)], LW * .45)
        if "glasses" in acc:
            pen.poly(circle_pts(ex, eye_y, er * 2.2), LW * .6, True)
        if KAWAII and not sp.get("patches"):
            for d in (-1, 0, 1):          # blush: three short strokes, never a closed tiny space
                bx = hx + sg * r * .6 + d * r * .085
                pen.poly([(bx + r * .03, hy + r * .2), (bx - r * .03, hy + r * .31)], LW * .45)
        elif not sp.get("patches") and DETAIL >= 2:
            pen.poly(circle_pts(hx + sg * r * .62, hy + r * .28, r * .1), LW * .35, True)   # rosy cheeks
    if "glasses" in acc:
        pen.poly([(hx - eye_dx + er * 2.2, eye_y), (hx + eye_dx - er * 2.2, eye_y)], LW * .6)

    mz = sp.get("muzzle")
    my = hy + r * .32
    if mz in ("snout", "fox", "monkey", "horse", "cow", "blunt", "dino"):
        w_, h_ = {"snout": (.32, .22), "fox": (.3, .2), "monkey": (.42, .3), "horse": (.42, .3), "cow": (.48, .3),
                  "blunt": (.5, .32), "dino": (.62, .3)}[mz]
        if mz == "monkey":
            pen.shape(_heart(hx, hy + r * .1, r * .62), LW * .6)
        pen.shape(ell(hx, my, r * w_, r * h_), LW * .7)
        if mz in ("horse", "cow", "blunt"):
            for sg in (-1, 1):
                pen.poly(circle_pts(hx + sg * r * .14, my - r * .04, r * .035, r * .05, 10), LW * .4, True)
        elif mz == "dino":
            pen.dot(hx - r * .18, my - r * .08, r * .03).dot(hx + r * .18, my - r * .08, r * .03)
        else:
            pen.shape(ell(hx, my - r * .1, r * .09, r * .06), LW * .5, fill=(40, 40, 40))
    elif mz == "nostrils":
        pen.dot(hx - r * .1, my - r * .1, r * .035).dot(hx + r * .1, my - r * .1, r * .035)
    elif mz == "pig":
        pen.shape(ell(hx, my, r * .26, r * .18), LW * .7)
        pen.dot(hx - r * .08, my, r * .045).dot(hx + r * .08, my, r * .045)
    elif mz in ("cat", "bunny"):
        pen.shape([(hx - r * .07, my - r * .12), (hx + r * .07, my - r * .12), (hx, my - r * .04)], LW * .5, fill=(40, 40, 40))
        if mz == "cat" and DETAIL >= 1:
            for sg in (-1, 1):
                for k in (-.05, .05):
                    pen.poly([(hx + sg * r * .25, my + k * r), (hx + sg * r * .7, my + k * r * 3)], LW * .35)
    elif mz == "beak":
        pen.shape([(hx - r * .12, my - r * .14), (hx + r * .12, my - r * .14), (hx, my + r * .06)], LW * .7)
    elif mz == "bill":
        pen.shape(ell(hx, my - r * .02, r * .3, r * .13), LW * .7)
        pen.poly([(hx - r * .26, my - r * .02), (hx + r * .26, my - r * .02)], LW * .4)
    elif mz == "trunk":
        pen.shape(bez((hx - r * .14, my - r * .2), (hx - r * .2, my + r * .5), (hx + r * .25, my + r * .65), (hx + r * .35, my + r * .45), 18) +
                  bez((hx + r * .35, my + r * .45), (hx + r * .15, my + r * .45), (hx + r * .1, my + r * .2), (hx + r * .14, my - r * .2), 18), LW * .8)

    # mouth
    mouth_y = my + (r * .2 if mz in ("snout", "fox", "horse", "cow", "blunt", "dino", "pig", "monkey") else r * .02)
    if mz == "trunk":
        mouth_y = my + r * .05
        mx0 = hx - r * .32
    else:
        mx0 = hx
    if mz in ("beak", "bill"):
        pass
    elif expr == "surprised":
        pen.shape(ell(mx0, mouth_y + r * .04, r * .07, r * .09), LW * .6, fill=(40, 40, 40))
    elif (expr == "grin" and DETAIL >= 2) or sp.get("mouth") == "wide":
        wdt = .35 if sp.get("mouth") == "wide" else .2
        pen.shape(circle_pts(mx0, mouth_y - r * .02, r * wdt, r * .16, 16, 0, math.pi) + [(mx0 - r * wdt, mouth_y - r * .02)], LW * .6)
    else:
        pen.poly(circle_pts(mx0, mouth_y - r * .05, r * .13, r * .1, 14, .25, math.pi - .25), LW * .6)

    # --- headwear
    top = hy - r
    if sp.get("tuft"):
        pen.poly(bez((hx - r * .05, top + r * .05), (hx - r * .1, top - r * .3), (hx + r * .15, top - r * .35), (hx + r * .1, top - r * .15)), LW * .7)
    if "crown" in acc:
        pen.shape([(hx - r * .45, top + r * .12), (hx - r * .5, top - r * .35), (hx - r * .25, top - r * .12), (hx, top - r * .45),
                   (hx + r * .25, top - r * .12), (hx + r * .5, top - r * .35), (hx + r * .45, top + r * .12)], LW * .8)
        pen.dot(hx, top - r * .1, r * .05)
    if "party_hat" in acc:
        pen.shape([(hx - r * .3, top + r * .08), (hx + r * .05, top - r * .75), (hx + r * .35, top + r * .05)], LW * .8)
        pen.shape(circle_pts(hx + r * .05, top - r * .8, r * .1), LW * .6)
        pen.poly([(hx - r * .18, top - r * .15), (hx + r * .25, top - r * .25)], LW * .4)
    if "bow" in acc:
        bx, byy = hx + r * .55, top + r * .2
        pen.shape([(bx, byy), (bx - r * .3, byy - r * .2), (bx - r * .3, byy + r * .2)], LW * .7)
        pen.shape([(bx, byy), (bx + r * .3, byy - r * .2), (bx + r * .3, byy + r * .2)], LW * .7)
        pen.shape(circle_pts(bx, byy, r * .08), LW * .6)
    pen.flush(page)
    if "helmet" in acc:   # astronaut bubble drawn as an outline over the head
        page.poly(circle_pts(fx if not flip else fx, hy, r * 1.35), LW, True)
        page.poly(circle_pts(fx - r * .5, hy - r * .6, r * .25, r * .12, 12, 3.4, 4.6), LW * .6)
    if hold:
        hand = hands["right"] if not flip else hands["right"]
        held_item(page, hold, hand[0], hand[1], H, cx=fx)
    return {"hands": hands, "head": (fx, hy), "head_r": r, "top": hy - r, "feet": (fx, fy)}


# ------------------------------------------------------- special builders --
def _face(pen, hx, hy, r, expr):
    for sg in (-1, 1):
        ex = hx + sg * r * .38
        if expr == "sleepy":
            pen.poly(circle_pts(ex, hy, r * .11, r * .08, 12, .3, math.pi - .3), LW * .7)
        else:
            k = 1.3 if expr == "surprised" else 1.0
            pen.shape(ell(ex, hy, r * .13 * k, r * .16 * k), LW * .4, fill=(0, 0, 0))
            pen.dot(ex - r * .04, hy - r * .06, r * .048, SHINE)
            pen.dot(ex + r * .045, hy + r * .055, r * .022, SHINE)
        for d in (-1, 0, 1):
            bx = hx + sg * r * .62 + d * r * .085
            pen.poly([(bx + r * .03, hy + r * .2), (bx - r * .03, hy + r * .31)], LW * .45)
    if expr == "surprised":
        pen.shape(ell(hx, hy + r * .32, r * .07, r * .09), LW * .6, fill=(40, 40, 40))
    else:
        pen.poly(circle_pts(hx, hy + r * .22, r * .15, r * .12, 14, .25, math.pi - .25), LW * .6)


def octopus(page, fx, fy, H, expr="happy", flip=False, acc=(), hold=None):
    pen = _Pen(fx, flip)
    r = H * .34
    hy = fy - H + r
    for i in range(6):   # thick, tapered, curly tentacles
        x0 = fx - r * .75 + i * r * 1.5 / 5
        d = 1 if i % 2 else -1
        center = bez((x0, hy + r * .55), (x0 + d * r * .35, fy - H * .25), (x0 - d * r * .35, fy - H * .1), (x0 + d * r * .3, fy - H * .02), 18)
        left, right = [], []
        for k, (cx_, cy_) in enumerate(center):
            nx_, ny_ = center[min(k + 1, len(center) - 1)][0] - center[max(k - 1, 0)][0], center[min(k + 1, len(center) - 1)][1] - center[max(k - 1, 0)][1]
            L_ = math.hypot(nx_, ny_) or 1
            w_ = r * (.2 * (1 - k / len(center)) + .05)
            left.append((cx_ - ny_ / L_ * w_, cy_ + nx_ / L_ * w_))
            right.append((cx_ + ny_ / L_ * w_, cy_ - nx_ / L_ * w_))
        pen.shape(left + right[::-1], LW)
        for k in ((6, 10, 14) if DETAIL >= 2 else ()):   # suckers
            pen.poly(circle_pts(center[k][0], center[k][1], r * .045), LW * .35, True)
    pen.shape(ell(fx, hy, r * 1.0, r * 1.05), LW)
    for k in range(3 if DETAIL >= 2 else 0):
        pen.poly(circle_pts(fx - r * .5 + k * r * .25, hy - r * .55, r * .07), LW * .4, True)
    _face(pen, fx, hy + r * .1, r, expr)
    pen.flush(page)
    return {"hands": {"left": (fx - r, fy - H * .2), "right": (fx + r, fy - H * .2)}, "head": (fx, hy), "head_r": r, "top": hy - r, "feet": (fx, fy)}


def whale(page, fx, fy, H, expr="happy", flip=False, acc=(), hold=None):
    pen = _Pen(fx, flip)
    L = H * 1.5
    cx, cy = fx, fy - H * .4
    body = bez((cx - L * .5, cy), (cx - L * .5, cy - H * .6), (cx + L * .35, cy - H * .55), (cx + L * .4, cy - H * .05), 24)
    body += [(cx + L * .55, cy - H * .3), (cx + L * .62, cy - H * .22), (cx + L * .48, cy + H * .02), (cx + L * .62, cy + H * .18), (cx + L * .55, cy + H * .25)]
    body += bez((cx + L * .4, cy + H * .1), (cx + L * .2, cy + H * .4), (cx - L * .45, cy + H * .4), (cx - L * .5, cy), 24)
    pen.shape(body, LW)
    pen.poly(bez((cx - L * .48, cy + H * .1), (cx - L * .2, cy + H * .25), (cx + L * .1, cy + H * .25), (cx + L * .35, cy + H * .1)), LW * .6)
    pen.shape(ell(cx - L * .05, cy + H * .18, H * .14, H * .06, 30), LW * .8)
    for sg in (-.08, 0, .08):   # spout
        pen.poly(bez((cx - L * .2, cy - H * .5), (cx - L * .2, cy - H * .7), (cx - L * .2 + sg * H * 3, cy - H * .75), (cx - L * .2 + sg * H * 4, cy - H * .65)), LW * .6)
    _face(pen, cx - L * .3, cy - H * .05, H * .3, expr)
    pen.flush(page)
    return {"hands": {"left": (cx, cy), "right": (cx, cy)}, "head": (cx - L * .3, cy), "head_r": H * .3, "top": cy - H * .6, "feet": (fx, fy)}


def robot(page, fx, fy, H, expr="happy", flip=False, acc=(), hold=None):
    pen = _Pen(fx, flip)
    hr = H * .26
    hy = fy - H + hr + H * .06
    by = fy - H * .3
    for sg in (-1, 1):
        pen.shape([(fx + sg * H * .07, fy - H * .12), (fx + sg * H * .16, fy - H * .12), (fx + sg * H * .16, fy), (fx + sg * H * .05, fy)], LW)
        pen.shape(ell(fx + sg * H * .26, by - H * .02, H * .14, H * .045, sg * 60), LW)
    pen.shape([(fx - H * .22, by - H * .17), (fx + H * .22, by - H * .17), (fx + H * .22, by + H * .17), (fx - H * .22, by + H * .17)], LW)
    pen.shape([(fx - H * .1, by - H * .08), (fx + H * .1, by - H * .08), (fx + H * .1, by + H * .06), (fx - H * .1, by + H * .06)], LW * .6)
    for k in range(3):
        pen.poly(circle_pts(fx - H * .05 + k * H * .05, by - H * .01, H * .018), LW * .4, True)
    pen.poly([(fx, hy - hr), (fx, hy - hr - H * .08)], LW)
    pen.shape(circle_pts(fx, hy - hr - H * .1, H * .03), LW * .7)
    pen.shape([(fx - hr * 1.1, hy - hr * .85), (fx + hr * 1.1, hy - hr * .85), (fx + hr * 1.1, hy + hr * .85), (fx - hr * 1.1, hy + hr * .85)], LW)
    for sg in (-1, 1):
        pen.shape(ell(fx + sg * hr * 1.2, hy, hr * .15, hr * .3), LW * .6)
    _face(pen, fx, hy, hr, expr)
    pen.flush(page)
    return {"hands": {"left": (fx - H * .38, by - H * .2), "right": (fx + H * .38, by - H * .2)}, "head": (fx, hy), "head_r": hr,
            "top": hy - hr - H * .13, "feet": (fx, fy)}


def alien(page, fx, fy, H, expr="happy", flip=False, acc=(), hold=None):
    pen = _Pen(fx, flip)
    r = H * .3
    hy = fy - H + r + H * .1
    pen.shape([(fx + math.cos(t) * H * .24 * (1 + .06 * math.sin(5 * t)), fy - H * .22 + math.sin(t) * H * .22 * (1 + .06 * math.sin(5 * t)))
               for t in [i * 2 * math.pi / 80 for i in range(80)]], LW)
    for sg in (-1, 1):
        pen.poly(bez((fx + sg * r * .4, hy - r * .8), (fx + sg * r * .5, hy - r * 1.2), (fx + sg * r * .8, hy - r * 1.3), (fx + sg * r * .9, hy - r * 1.4)), LW * .8)
        pen.shape(circle_pts(fx + sg * r * .92, hy - r * 1.45, r * .12), LW * .7)
    pen.shape(ell(fx, hy, r * 1.15, r * .95), LW)
    _face(pen, fx, hy, r * 1.05, expr)
    pen.flush(page)
    return {"hands": {"left": (fx - H * .3, fy - H * .3), "right": (fx + H * .3, fy - H * .3)}, "head": (fx, hy), "head_r": r, "top": hy - r * 1.6, "feet": (fx, fy)}


SPECIAL_BUILDERS = {"octopus": octopus, "whale": whale, "robot": robot, "alien": alien}
