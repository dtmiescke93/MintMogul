"""Original kid characters (chibi style): princess, prince, knight, fairy, mermaid, astronaut, pirate,
chef, firefighter, ballerina, superhero. Generic, folklore/occupation archetypes in MIDAS's own designs
(no franchise looks). Same contract as characters.critter(): white-filled shapes, returns anchors."""
import math

from . import characters as C
from .draw import bez, circle_pts, ell

ROLES = {
    "princess":   dict(hair="long", outfit="gown", head="tiara"),
    "prince":     dict(hair="short", outfit="tunic", head="crown", cape=True),
    "knight":     dict(hair="none", outfit="armor", head="helmet_plume", shield=True),
    "fairy":      dict(hair="bun", outfit="dress", wings=True),
    "mermaid":    dict(hair="long", outfit="mermaid"),
    "astronaut":  dict(hair="none", outfit="spacesuit", head="bubble"),
    "pirate":     dict(hair="short", outfit="pirate", head="pirate_hat"),
    "chef":       dict(hair="short", outfit="apron", head="chef_hat"),
    "firefighter": dict(hair="short", outfit="jacket", head="fire_helmet"),
    "ballerina":  dict(hair="bun", outfit="tutu"),
    "super_kid":  dict(hair="short", outfit="supersuit", cape=True, mask=True),
}
LW = C.LW


def person(page, role="princess", fx=306, fy=600, H=320, pose="idle", expr="happy", flip=False, acc=(), hold=None):
    cfg = ROLES.get(role, ROLES["princess"])
    pen = C._Pen(fx, flip)
    r = H * .25
    hx, hy = fx, fy - H + r * 1.05
    neck_y = hy + r * .95
    bt, bb = neck_y, fy - H * .16          # torso top / bottom
    bw = H * .17
    a_l, a_r, spread = C.POSES.get(pose, C.POSES["idle"])
    detail = C.DETAIL

    # ---------------- behind: cape, wings, long hair
    if cfg.get("cape"):
        flow = H * .18 if pose in ("fly", "run") else 0
        pen.shape([(fx - bw * .8, bt + H * .02), (fx + bw * .8, bt + H * .02), (fx + bw * 1.5 + flow, fy - H * .02),
                   (fx + flow * .5, fy + H * .01), (fx - bw * 1.4 + flow * .3, fy - H * .02)], LW)
    if cfg.get("wings"):
        for sg in (-1, 1):
            if detail >= 2:
                pen.shape(ell(fx + sg * bw * 1.6, bt + H * .08, H * .16, H * .09, sg * -35), LW)
                pen.shape(ell(fx + sg * bw * 1.35, bt + H * .22, H * .11, H * .06, sg * 30), LW)
            else:   # one big wing per side, clear of the arms
                pen.shape(ell(fx + sg * bw * 2.0, bt + H * .02, H * .18, H * .11, sg * -30), LW)
    if cfg["hair"] == "long":
        pen.shape(bez((hx - r * 1.05, hy - r * .1), (hx - r * 1.25, hy + r * 1.2), (hx - r * 1.1, hy + r * 1.9), (hx - r * .7, hy + r * 2.0), 16) +
                  bez((hx + r * .7, hy + r * 2.0), (hx + r * 1.1, hy + r * 1.9), (hx + r * 1.25, hy + r * 1.2), (hx + r * 1.05, hy - r * .1), 16) +
                  circle_pts(hx, hy - r * .05, r * 1.06, None, 30, 0, -math.pi)[::1], LW)

    # ---------------- legs / skirt / tail
    outfit = cfg["outfit"]
    if outfit == "mermaid":
        tail = bez((fx - bw * .9, bb - H * .05), (fx - bw * 1.1, fy - H * .05), (fx + bw * .4, fy - H * .02), (fx + bw * 1.6, fy - H * .1), 18)
        tail += [(fx + bw * 2.3, fy - H * .2), (fx + bw * 2.4, fy - H * .02), (fx + bw * 1.75, fy - H * .06), (fx + bw * 2.2, fy + H * .04)]
        tail += bez((fx + bw * 1.4, fy - H * .02), (fx + bw * .6, fy + H * .04), (fx + bw * 1.0, bb - H * .02), (fx + bw * .9, bb - H * .05), 18)
        pen.shape(tail, LW)
        if detail >= 2:
            for k in range(3):
                yy = bb + k * H * .045
                pen.poly(circle_pts(fx - bw * .2 + k * bw * .25, yy, bw * .2, bw * .12, 10, .2, math.pi - .2), LW * .45)
    elif outfit in ("gown",):
        pass
    else:
        for sg in (-1, 1):
            lx = fx + sg * (bw * .45 + spread * .3)
            lw_ = H * (.045 if detail >= 2 else .06)
            pen.shape([(lx - lw_, bb - H * .02), (lx + lw_, bb - H * .02), (lx + lw_, fy - H * .035), (lx - lw_, fy - H * .035)], LW)
            pen.shape(ell(lx + sg * H * .015, fy - H * .025, H * (.065 if detail >= 2 else .08), H * (.03 if detail >= 2 else .04)), LW)

    # ---------------- arms
    hands = {}
    for sg, ang in ((-1, a_l), (1, a_r)):
        sx, sy = fx + sg * bw * .8, bt + H * .04
        th = math.radians(ang)
        L = H * .2
        ex, ey = sx + sg * math.sin(th) * L, sy + math.cos(th) * L
        rot = math.degrees(math.atan2(ey - sy, ex - sx))
        pen.shape(ell((sx + ex) / 2, (sy + ey) / 2, L / 2 + H * .01, H * .035, rot), LW)
        pen.shape(circle_pts(ex, ey, H * (.038 if detail >= 2 else .055)), LW)
        hands["left" if sg < 0 else "right"] = (pen.X(ex), ey)
    # ---------------- torso by outfit
    if outfit == "gown":
        hem = fy - H * .03
        skirt = [(fx - bw * .7, bt + H * .17)] + bez((fx - bw * .7, bt + H * .17), (fx - bw * 1.3, hem - H * .15), (fx - bw * 2.1, hem - H * .05), (fx - bw * 2.0, hem), 14)
        skirt += [(fx - bw * 1.4 + k * bw * .35, hem + (H * .02 if k % 2 else 0)) for k in range(9)]
        skirt += bez((fx + bw * 2.0, hem), (fx + bw * 2.1, hem - H * .05), (fx + bw * 1.3, hem - H * .15), (fx + bw * .7, bt + H * .17), 14)
        pen.shape(skirt, LW)
        if detail >= 1:
            pen.poly(bez((fx - bw * 1.6, hem - H * .08), (fx - bw * .6, hem - H * .02), (fx + bw * .6, hem - H * .02), (fx + bw * 1.6, hem - H * .08)), LW * .5)
        pen.shape([(fx - bw * .65, bt), (fx + bw * .65, bt), (fx + bw * .75, bt + H * .18), (fx - bw * .75, bt + H * .18)], LW)
        pen.shape([(fx - bw * .78, bt + H * .15), (fx + bw * .78, bt + H * .15), (fx + bw * .78, bt + H * .2), (fx - bw * .78, bt + H * .2)], LW * .8)
        for sg in (-1, 1):
            pen.shape(circle_pts(fx + sg * bw * .85, bt + H * .03, H * (.055 if detail >= 2 else .07)), LW)
    elif outfit in ("dress", "tutu"):
        pen.shape([(fx - bw * .6, bt), (fx + bw * .6, bt), (fx + bw * .7, bb - H * .04), (fx - bw * .7, bb - H * .04)], LW)
        if outfit == "tutu":
            pts = [(fx - bw * 1.7 + k * bw * 3.4 / 16, bb + (H * .035 if k % 2 else -H * .02)) for k in range(17)]
            pen.shape([(fx - bw * .7, bb - H * .06), (fx + bw * .7, bb - H * .06)] + pts[::-1], LW)
        else:
            pen.shape([(fx - bw * .7, bb - H * .07), (fx + bw * .7, bb - H * .07), (fx + bw * 1.3, bb + H * .04), (fx - bw * 1.3, bb + H * .04)], LW)
    elif outfit == "mermaid":
        pen.shape([(fx - bw * .6, bt), (fx + bw * .6, bt), (fx + bw * .8, bb - H * .03), (fx - bw * .8, bb - H * .03)], LW)
        pen.poly([(fx - bw * .65, bt + H * .07), (fx + bw * .65, bt + H * .07)], LW * .6)
    else:
        pen.shape([(fx - bw * .85, bt), (fx + bw * .85, bt), (fx + bw * .9, bb), (fx - bw * .9, bb)], LW)
        if outfit in ("tunic", "pirate", "supersuit", "jacket", "spacesuit", "armor"):
            pen.shape([(fx - bw * .9, bb - H * .06), (fx + bw * .9, bb - H * .06), (fx + bw * .9, bb - H * .025), (fx - bw * .9, bb - H * .025)], LW * .7)
        if outfit == "apron":
            pen.shape([(fx - bw * .55, bt + H * .06), (fx + bw * .55, bt + H * .06), (fx + bw * .65, bb), (fx - bw * .65, bb)], LW * .7)
        if outfit == "pirate" and detail >= 1:
            for k in range(1, 4):
                pen.poly([(fx - bw * .85, bt + k * H * .055), (fx + bw * .85, bt + k * H * .055)], LW * .45)
        if outfit == "jacket":
            pen.poly([(fx - bw * .85, bt + H * .12), (fx + bw * .85, bt + H * .12)], LW * .8)
        if outfit == "spacesuit":
            pen.shape(C._star(fx + bw * .4, bt + H * .07, H * .04), LW * .5)
        if outfit == "supersuit":
            C.emblem(pen, "bolt", fx, bt + H * .09, H * .06)
        if outfit == "armor" and detail >= 1:
            pen.poly(circle_pts(fx, bt + H * .02, bw * .7, H * .05, 12, .2, math.pi - .2), LW * .5)

    if cfg.get("shield"):
        hl = hands["left"]
        pen.shape([(pen.X(hl[0]) - H * .08, hl[1] - H * .1), (pen.X(hl[0]) + H * .08, hl[1] - H * .1), (pen.X(hl[0]) + H * .08, hl[1] + H * .02),
                   (pen.X(hl[0]), hl[1] + H * .1), (pen.X(hl[0]) - H * .08, hl[1] + H * .02)], LW)
        pen.shape(C._star(pen.X(hl[0]), hl[1] - H * .01, H * .045), LW * .5)

    # ---------------- head
    hair = cfg["hair"]
    pen.shape([(hx - r * .22, neck_y - r * .1), (hx + r * .22, neck_y - r * .1), (hx + r * .22, bt + 2), (hx - r * .22, bt + 2)], LW * .8)
    pen.shape(circle_pts(hx, hy, r, None, 50), LW)
    if hair not in ("long",) and detail >= 1:
        for sg in (-1, 1):
            pen.shape(ell(hx + sg * r * .98, hy + r * .08, r * .16, r * .24), LW * .7)   # ears
    if hair in ("long", "short", "bun"):
        fringe = [(hx + math.cos(t) * r * 1.04, hy + math.sin(t) * r * 1.04) for t in [math.pi + i * math.pi / 30 for i in range(31)]]
        fringe += [(hx + r * .95, hy - r * .2), (hx + r * .55, hy - r * .42), (hx + r * .25, hy - r * .3), (hx - r * .1, hy - r * .48),
                   (hx - r * .5, hy - r * .35), (hx - r * .95, hy - r * .2)]
        pen.shape(fringe, LW)
        if hair == "bun":
            pen.shape(circle_pts(hx, hy - r * 1.12, r * .38), LW)
    # face
    er = r * .11
    for sg in (-1, 1):
        ex = hx + sg * r * .38
        if expr == "sleepy" or (expr == "wink" and sg > 0):
            pen.poly(circle_pts(ex, hy + r * .05, er * 1.1, er * .8, 12, .3, math.pi - .3), LW * .7)
        else:
            k = 1.25 if expr == "surprised" else 1
            pen.shape(ell(ex, hy + r * .1, er * 1.15 * k, er * 1.45 * k), LW * .4, fill=(0, 0, 0))
            pen.dot(ex - er * .38, hy + r * .1 - er * .55, er * .45, (254, 254, 254))
            pen.dot(ex + er * .4, hy + r * .1 + er * .5, er * .2, (254, 254, 254))
        for d in (-1, 0, 1):              # blush strokes
            bx = hx + sg * r * .62 + d * r * .08
            pen.poly([(bx + r * .03, hy + r * .3), (bx - r * .03, hy + r * .41)], LW * .45)
    if cfg.get("mask"):
        pen.shape([(hx - r * .85, hy - r * .05), (hx + r * .85, hy - r * .05), (hx + r * .8, hy + r * .25), (hx - r * .8, hy + r * .25)], LW * .7)
        for sg in (-1, 1):
            pen.shape(ell(hx + sg * r * .38, hy + r * .09, r * .16, r * .11), LW * .5)
            pen.dot(hx + sg * r * .38, hy + r * .09, er * .8)
    if expr == "surprised":
        pen.shape(ell(hx, hy + r * .5, r * .07, r * .09), LW * .6, fill=(40, 40, 40))
    elif expr == "grin" and detail >= 2:
        pen.shape(circle_pts(hx, hy + r * .42, r * .2, r * .16, 16, 0, math.pi) + [(hx - r * .2, hy + r * .42)], LW * .6)
    else:
        pen.poly(circle_pts(hx, hy + r * .38, r * .14, r * .1, 14, .25, math.pi - .25), LW * .6)
    # headwear
    head = cfg.get("head")
    top = hy - r
    if head == "tiara":
        pen.shape([(hx - r * .45, top + r * .12), (hx - r * .3, top - r * .18), (hx - r * .12, top + r * .02), (hx, top - r * .3),
                   (hx + r * .12, top + r * .02), (hx + r * .3, top - r * .18), (hx + r * .45, top + r * .12)], LW * .8)
        pen.shape(circle_pts(hx, top - r * .05, r * .07), LW * .5)
    elif head == "crown":
        pen.shape([(hx - r * .5, top + r * .15), (hx - r * .55, top - r * .35), (hx - r * .25, top - r * .12), (hx, top - r * .45),
                   (hx + r * .25, top - r * .12), (hx + r * .55, top - r * .35), (hx + r * .5, top + r * .15)], LW * .8)
    elif head == "helmet_plume":
        pen.shape(circle_pts(hx, hy - r * .05, r * 1.1, None, 40, math.pi * .95, math.pi * 2.05) + [(hx + r * 1.1, hy + r * .1), (hx - r * 1.1, hy + r * .1)], LW)
        pen.shape(bez((hx, top - r * .1), (hx + r * .2, top - r * .7), (hx + r * .9, top - r * .6), (hx + r * .9, top - r * .1), 14) + [(hx + r * .3, top)], LW * .8)
    elif head == "bubble":
        pass
    elif head == "pirate_hat":
        pen.shape([(hx - r * 1.2, top + r * .3), (hx - r * .6, top - r * .45), (hx + r * .6, top - r * .45), (hx + r * 1.2, top + r * .3),
                   (hx, top + r * .15)], LW)
        if detail >= 1:
            pen.shape(C._star(hx, top - r * .1, r * .15), LW * .5)
    elif head == "chef_hat":
        pen.shape([(hx - r * .6, top + r * .2), (hx + r * .6, top + r * .2), (hx + r * .6, top - r * .2), (hx - r * .6, top - r * .2)], LW)
        pen.shape(C._puffy(hx, top - r * .5, r * .75, r * .4) if hasattr(C, "_puffy") else circle_pts(hx, top - r * .5, r * .7, r * .45), LW)
    elif head == "fire_helmet":
        pen.shape(circle_pts(hx, top + r * .35, r * 1.1, r * .9, 30, math.pi, 2 * math.pi) + [(hx + r * 1.35, top + r * .4), (hx - r * 1.35, top + r * .4)], LW)
        pen.shape(ell(hx, top - r * .1, r * .2, r * .25), LW * .6)
    pen.flush(page)
    if head == "bubble":
        page.poly(circle_pts(pen.X(hx), hy, r * 1.35), LW, True)
    if hold:
        h = hands["right"]
        C.held_item(page, hold, h[0], h[1], H, cx=fx)
    return {"hands": hands, "head": (fx, hy), "head_r": r, "top": hy - r * 1.4, "feet": (fx, fy)}
