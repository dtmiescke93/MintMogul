"""Scene dressing: fill every page with real things to color, like best-selling kids' books do.

After the characters are placed, each scene gets a kit of big, simple, closed objects:
ground things stand ON the ground line (trees, houses, fences, rocks, seaweed, snowmen, tables, toys...),
sky things float in the sky band (sun, clouds, rainbow, planets, fish, balloons...).
Each object is only placed where its whole footprint is blank paper (tested on a raster with bodies
treated as solid), so nothing touches, overlaps a character, or creates slivers too small to color.
Sizes and counts follow the age: toddlers get two or three huge objects, older kids get a full scene.
"""
import math

from .boldeasy import FRAME, _art, _balloon, _chest, _mushroom, _present, _sandcastle, _shell, _snowflake, _solid, _star, _bubble, _planet
from .draw import bez, circle_pts, ell, render_raster


def _puffy(cx, cy, rx, ry, bumps=7, depth=.18, n=120):
    pts = []
    for i in range(n):
        t = 2 * math.pi * i / n
        k = 1 + abs(math.sin(bumps * t / 2)) * depth
        pts.append((cx + rx * math.cos(t) * k, cy + ry * math.sin(t) * k))
    return pts


def _rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def _rrect(x0, y0, x1, y1, r):
    from .boldeasy import rounded_rect
    return rounded_rect(x0, y0, x1, y1, r, 6)


# ------------------------------------------------------------- ground objects: (p, x, base_y, height, line_w)
def g_tree(p, x, y, s, w):
    p.shape(_rect(x - s * .09, y - s * .55, x + s * .09, y), w)
    p.shape(_puffy(x, y - s * .72, s * .42, s * .3, bumps=9, depth=.12), w)


def g_pine(p, x, y, s, w):
    p.shape(_rect(x - s * .07, y - s * .18, x + s * .07, y), w)
    for k in range(3):
        wd = s * (.4 - k * .09)
        yb = y - s * (.16 + k * .26)
        p.shape([(x - wd, yb), (x, yb - s * .36), (x + wd, yb)], w)


def g_bush(p, x, y, s, w):
    s = s * .55
    p.shape(_puffy(x, y - s * .35, s * .75, s * .35, bumps=8, depth=.2), w)


def g_flower(p, x, y, s, w):
    s = s * .7
    p.line(x, y, x, y - s * .62, w * .8)
    p.shape(ell(x + s * .12, y - s * .3, s * .14, s * .06, -.5), w * .8)       # leaf
    pts = []
    for k in range(6):
        a0 = k * math.pi / 3
        pts += circle_pts(x + s * .2 * math.cos(a0), y - s * .78 + s * .2 * math.sin(a0), s * .15, None, 12, a0 - 1.4, a0 + 1.4)
    p.shape(pts, w)
    p.shape(circle_pts(x, y - s * .78, s * .11), w)


def g_house(p, x, y, s, w):
    p.shape(_rect(x - s * .42, y - s * .55, x + s * .42, y), w)
    p.shape([(x - s * .52, y - s * .55), (x, y - s * .95), (x + s * .52, y - s * .55)], w)
    p.shape(_rrect(x - s * .1, y - s * .3, x + s * .1, y, 4), w * .8)
    p.shape(_rect(x + s * .18, y - s * .42, x + s * .34, y - s * .27), w * .8)


def g_fence(p, x, y, s, w):
    s = s * .7
    n = 4
    pw = s * .2
    p.shape(_rect(x - s * .5 - pw, y - s * .62, x + s * .5 + pw, y - s * .46), w * .8)      # rail behind
    for k in range(n):
        cx = x - s * .5 + k * s / (n - 1)
        p.shape([(cx - pw / 2, y), (cx - pw / 2, y - s * .85), (cx, y - s), (cx + pw / 2, y - s * .85), (cx + pw / 2, y)], w * .8)


def g_rock(p, x, y, s, w):
    s = s * .45
    p.shape(_puffy(x, y - s * .38, s * .7, s * .4, bumps=4, depth=.1), w)


def g_bench(p, x, y, s, w):
    s = s * .7
    for dx in (-.4, .4):
        p.shape(_rect(x + dx * s - s * .04, y - s * .35, x + dx * s + s * .04, y), w * .8)
    p.shape(_rrect(x - s * .55, y - s * .45, x + s * .55, y - s * .33, 3), w)
    p.shape(_rrect(x - s * .55, y - s * .72, x + s * .55, y - s * .56, 3), w)


def g_seaweed(p, x, y, s, w):
    pts = bez((x - s * .06, y), (x - s * .2, y - s * .4), (x + s * .15, y - s * .6), (x, y - s), 14) + \
        bez((x + s * .05, y - s), (x + s * .25, y - s * .6), (x - s * .08, y - s * .4), (x + s * .1, y), 14)
    p.shape(pts, w)


def g_coral(p, x, y, s, w):
    s = s * .7
    p.shape(_puffy(x, y - s * .45, s * .35, s * .45, bumps=5, depth=.32), w)


def g_snowman(p, x, y, s, w):
    s = s * .9
    p.shape(circle_pts(x, y - s * .22, s * .22), w)
    p.shape(circle_pts(x, y - s * .55, s * .16), w)
    p.shape(_rect(x - s * .1, y - s * .86, x + s * .1, y - s * .7), w * .8)
    p.shape(_rect(x - s * .16, y - s * .72, x + s * .16, y - s * .68), w * .8)
    for dy in (.25, .35):
        p.dot(x, y - s * dy, s * .018)


def g_table_cake(p, x, y, s, w):
    s = s * .8
    for dx in (-.32, .32):
        p.shape(_rect(x + dx * s - s * .035, y - s * .42, x + dx * s + s * .035, y), w * .8)
    p.shape(_rrect(x - s * .45, y - s * .48, x + s * .45, y - s * .4, 3), w)
    p.shape(_rrect(x - s * .25, y - s * .7, x + s * .25, y - s * .48, 5), w)
    p.shape(_rrect(x - s * .15, y - s * .86, x + s * .15, y - s * .7, 5), w)
    p.shape(_rect(x - s * .02, y - s * .98, x + s * .02, y - s * .86), w * .7)


def g_lamp(p, x, y, s, w):
    p.shape(_rect(x - s * .03, y - s * .82, x + s * .03, y), w * .8)
    p.shape(_rect(x - s * .12, y - s * .05, x + s * .12, y), w * .8)
    p.shape(circle_pts(x, y - s * .9, s * .1), w)


def g_hay(p, x, y, s, w):
    s = s * .55
    p.shape(_rrect(x - s * .55, y - s * .5, x + s * .55, y, 10), w)
    p.line(x - s * .5, y - s * .25, x + s * .5, y - s * .25, w * .6)


def g_log(p, x, y, s, w):
    s = s * .6
    p.shape(_rrect(x - s * .6, y - s * .32, x + s * .45, y, 8), w)
    p.shape(ell(x + s * .45, y - s * .16, s * .1, s * .16), w)


def g_pumpkin(p, x, y, s, w):
    s = s * .5
    for dx, r in ((-.22, .3), (.22, .3), (0, .34)):
        p.shape(ell(x + dx * s, y - s * .32, r * s, s * .32), w)
    p.shape(_rect(x - s * .04, y - s * .78, x + s * .04, y - s * .62), w * .8)


def g_blocks(p, x, y, s, w):
    b = s * .22
    p.shape(_rect(x - b * 1.05, y - b, x - b * .05, y), w)
    p.shape(_rect(x + b * .05, y - b, x + b * 1.05, y), w)
    p.shape(_rect(x - b * .5, y - b * 2, x + b * .5, y - b), w)


def g_bucket(p, x, y, s, w):
    s = s * .45
    p.shape([(x - s * .35, y - s * .6), (x + s * .35, y - s * .6), (x + s * .27, y), (x - s * .27, y)], w)
    p.poly(circle_pts(x, y - s * .6, s * .33, s * .3, 16, math.pi, 2 * math.pi), w * .7)


def g_artgen(name, k=.45):
    f = _art(name)

    def g(p, x, y, s, w):
        f(p, x, y - s * k, s * k, w)
    return g


def g_boldeasy(fn, k=.45):
    def g(p, x, y, s, w):
        fn(p, x, y - s * k * .9, s * k, w)
    return g


# ------------------------------------------------------------- sky objects: (p, x, center_y, size, line_w)
def s_sun(p, x, y, s, w):
    p.shape(circle_pts(x, y, s * .55), w)
    for i in range(8):
        a = i * math.pi / 4
        p.line(x + math.cos(a) * s * .72, y + math.sin(a) * s * .72, x + math.cos(a) * s * .95, y + math.sin(a) * s * .95, w * .8)


def s_cloud(p, x, y, s, w):
    p.shape(_puffy(x, y, s * .8, s * .38, bumps=7, depth=.2), w * .9)


def s_rainbow(p, x, y, s, w):
    for k, r in enumerate((1.0, .78, .56)):
        outer = circle_pts(x, y + s * .4, s * r, None, 30, math.pi, 2 * math.pi)
        inner = circle_pts(x, y + s * .4, s * (r - .2), None, 30, math.pi, 2 * math.pi)[::-1]
        p.shape(outer + inner, w * .9)


def s_moon(p, x, y, s, w):
    outer = circle_pts(x, y, s * .55, None, 30, math.pi * .3, math.pi * 1.7)
    inner = circle_pts(x - s * .25, y, s * .42, None, 30, math.pi * .38, math.pi * 1.62)[::-1]
    p.shape(outer + inner, w)


def s_wrap(fn, k=.5):
    def g(p, x, y, s, w):
        fn(p, x, y, s * k, w)
    return g


def s_window(p, x, y, s, w):
    s = s * 1.1
    p.shape(_rect(x - s * .45, y - s * .4, x + s * .45, y + s * .4), w)
    p.line(x, y - s * .4, x, y + s * .4, w * .8)
    p.line(x - s * .45, y, x + s * .45, y, w * .8)
    for sg in (-1, 1):                                                          # curtains
        p.shape([(x + sg * s * .45, y - s * .5), (x + sg * s * .62, y - s * .5), (x + sg * s * .55, y + s * .45),
                 (x + sg * s * .4, y + s * .45), (x + sg * s * .47, y)], w * .8)


def s_frame(p, x, y, s, w):
    p.shape(_rect(x - s * .3, y - s * .25, x + s * .3, y + s * .25), w)
    p.shape(_rect(x - s * .2, y - s * .15, x + s * .2, y + s * .15), w * .7)


G_ = {"tree": g_tree, "pine": g_pine, "bush": g_bush, "flower": g_flower, "house": g_house, "fence": g_fence, "rock": g_rock,
      "bench": g_bench, "seaweed": g_seaweed, "coral": g_coral, "snowman": g_snowman, "table": g_table_cake, "lamp": g_lamp,
      "hay": g_hay, "log": g_log, "pumpkin": g_pumpkin, "blocks": g_blocks, "bucket": g_bucket,
      "ball": g_artgen("ball", .36), "car": g_artgen("car", .5), "umbrella": g_artgen("umbrella", .5), "snail": g_artgen("snail", .4),
      "mushroom": g_boldeasy(_mushroom, .4), "present": g_boldeasy(_present, .35), "sandcastle": g_boldeasy(_sandcastle, .4),
      "chest": g_boldeasy(_chest, .35), "shell": g_boldeasy(lambda p, x, y, s, w: _shell(p, x, y, s, w), .25),
      "turtle": g_artgen("turtle", .4)}
SCENE_HAS_SUN = {"park", "beach", "farm", "garden", "town"}
SCENE_HAS_RAINBOW = {"castle"}

# tall things that stand BEHIND the cast (partly hidden, like real illustrations): scene -> kinds
BACKDROP = {"park": ["tree", "house", "tree"], "beach": ["umbrella"], "farm": ["tree", "house"], "forest": ["pine", "tree", "pine"],
            "underwater": ["seaweed", "coral", "seaweed"], "castle": ["pine", "tree"], "garden": ["tree", "house"],
            "winter": ["pine", "pine", "house"], "town": ["house", "house", "tree"], "jungle": ["tree", "tree"],
            "hero_city": ["house", "house"], "party": [], "bedroom": [], "space": []}


def backdrop(p, scene, ground, cast_boxes, age_profile, rng, line_w=4.5, gap=10):
    """Big trees / houses / seaweed placed in the scenery layer, flanking the cast. Characters are drawn after
    (white-filled), so whatever stands behind them is hidden naturally. Call before adding the cast's ops."""
    kinds = list(BACKDROP.get(scene or "park", []))
    if not kinds or age_profile == "toddler":
        return []
    rng.shuffle(kinds)
    x0, y0, x1, y1 = FRAME
    W = 230
    sc = W / p.w
    top = min((b[1] for b in cast_boxes), default=ground - 250)
    placed = []
    sides = [x0 + 70, x1 - 70, (x0 + x1) / 2]
    rng.shuffle(sides)
    for kind, x in zip(kinds, sides):
        h = min(ground - y0 - 40, (ground - top) * rng.uniform(1.05, 1.35))
        if h < 120:
            continue
        half = h * .5
        x = min(max(x, x0 + half + 8), x1 - half - 8)             # the whole object stays inside the frame
        # how much of it the cast would hide: keep at least ~45% of its width visible
        hidden = sum(max(0, min(x + half, b[2]) - max(x - half, b[0])) for b in cast_boxes) / (2 * half)
        if hidden > .65:
            continue
        r = render_raster(_solid(p), W)
        if not _box_free(r, sc, x - half * .8, ground - h * .65, x + half * .8, ground - 12):   # sky bits may sit behind it
            continue
        p.grouped("backdrop", G_[kind], x, ground + 2, h, line_w)
        placed.append(kind)
    return placed
S_ = {"sun": s_sun, "cloud": s_cloud, "rainbow": s_rainbow, "moon": s_moon, "window": s_window, "frame": s_frame,
      "star": s_wrap(_star, .5), "planet": s_wrap(_planet, .55), "balloon": s_wrap(_balloon, .55), "bubble": s_wrap(_bubble, .45),
      "snowflake": s_wrap(_snowflake, .5), "fish": s_wrap(_art("fish"), .45), "butterfly": s_wrap(_art("butterfly"), .45),
      "kite": s_wrap(_art("kite"), .5), "rocket": s_wrap(_art("rocket"), .55)}

KITS = {   # scene: (ground objects, sky objects)
    "park": (["tree", "bush", "flower", "bench", "ball", "fence", "house", "flower"], ["sun", "cloud", "rainbow", "butterfly", "kite", "cloud"]),
    "beach": (["sandcastle", "bucket", "umbrella", "shell", "rock", "ball", "shell"], ["sun", "cloud", "cloud", "balloon"]),
    "space": (["rock", "rock"], ["planet", "rocket", "moon", "star", "planet", "star"]),
    "farm": (["hay", "fence", "tree", "pumpkin", "flower", "bush"], ["sun", "cloud", "cloud", "butterfly"]),
    "forest": (["pine", "tree", "mushroom", "log", "bush", "rock", "snail"], ["cloud", "butterfly", "sun"]),
    "underwater": (["seaweed", "coral", "rock", "chest", "shell", "seaweed", "coral", "turtle"], ["fish", "bubble", "fish", "bubble"]),
    "castle": (["tree", "bush", "flower", "fence", "pine"], ["cloud", "sun", "rainbow", "star"]),
    "bedroom": (["blocks", "ball", "present", "lamp"], ["window", "frame", "star"]),
    "party": (["table", "present", "present", "blocks"], ["balloon", "balloon", "star", "balloon"]),
    "garden": (["flower", "bush", "snail", "mushroom", "fence", "flower", "pumpkin"], ["butterfly", "sun", "butterfly", "cloud"]),
    "winter": (["snowman", "pine", "pine", "present"], ["snowflake", "cloud", "snowflake", "moon"]),
    "town": (["house", "lamp", "tree", "bench", "car", "house"], ["cloud", "sun", "balloon"]),
    "jungle": (["bush", "tree", "flower", "rock", "log"], ["butterfly", "sun", "cloud"]),
    "hero_city": (["house", "lamp", "car", "house"], ["cloud", "star", "rocket"]),
}
# per age: (ground count, sky count, ground height, sky size)
AMOUNT = {"toddler": (2, 2, 150, 115), "preschool": (4, 3, 135, 100), "early": (6, 4, 118, 85), "older": (8, 5, 100, 72)}


def _box_free(r, sc, x0, y0, x1, y1):
    step = max(1.0, 2 / sc)
    yy = y0
    while yy <= y1:
        xx = x0
        while xx <= x1:
            px, py = int(xx * sc), int(yy * sc)
            if not (0 <= px < r.w and 0 <= py < r.h) or r.get(px, py) != (255, 255, 255):
                return False
            xx += step
        yy += step
    return True


def dress(p, scene, ground, age_profile, rng, line_w=4.5, gap=12, level=0, cast_h=250, night=False):
    """Add scene objects around the characters, sized against the cast and fitting the time of day.
    Returns the names placed."""
    kit = KITS.get(scene or "park", KITS["park"])
    if night:                                                     # bedtime: moon and stars, never a sun or rainbow
        kit = (kit[0], [k for k in kit[1] if k not in ("sun", "rainbow", "butterfly", "kite")] + ["moon"])
    elif scene in SCENE_HAS_SUN or "sun" in kit[1]:               # daytime: never a moon
        kit = (kit[0], [k for k in kit[1] if k != "moon"])
    if scene in SCENE_HAS_SUN and level < 2:                      # the scene already drew its sun
        kit = (kit[0], [k for k in kit[1] if k != "sun"])
    if scene in SCENE_HAS_RAINBOW and level < 2:                  # one rainbow per page
        kit = (kit[0], [k for k in kit[1] if k != "rainbow"])
    n_g, n_s, h_g, h_s = AMOUNT.get(age_profile, AMOUNT["preschool"])
    k = max(.6, min(1.25, cast_h / 250))                          # objects keep real proportions to the characters
    h_g, h_s = h_g * k, min(h_s, cast_h * .4)
    W = 230
    sc = W / p.w
    x0, y0, x1, y1 = FRAME
    placed = []
    ground_items = list(kit[0])
    rng.shuffle(ground_items)
    sky_items = list(kit[1])
    rng.shuffle(sky_items)
    for name in ground_items[:n_g + 2]:
        if sum(1 for n in placed if n in G_) >= n_g:
            break
        fn = G_[name]
        for shrink in (1.0, .85, .72):                            # never smaller than ~70%: everything stays colorable
            s = h_g * shrink * rng.uniform(.9, 1.1)
            r = render_raster(_solid(p), W)
            xs = list(range(int(x0 + s * .5 + gap), int(x1 - s * .5 - gap), 10))
            rng.shuffle(xs)
            done = False
            for x in xs:
                for base in (ground + 4, ground + 30, ground + 60):
                    if base > y1 - gap - 4:
                        continue
                    half = s * .55
                    if _box_free(r, sc, x - half - gap, base - s - gap, x + half + gap, base - 8):
                        p.grouped("ground", fn, x, base, s, line_w)
                        placed.append(name)
                        done = True
                        break
                if done:
                    break
            if done:
                break
    for name in sky_items[:n_s + 2]:
        if sum(1 for n in placed if n in S_) >= n_s:
            break
        fn = S_[name]
        for shrink in (1.0, .85, .7):
            s = h_s * shrink * rng.uniform(.9, 1.1)
            r = render_raster(_solid(p), W)
            cands = [(rng.uniform(x0 + s + gap, x1 - s - gap), rng.uniform(y0 + s + gap, max(y0 + s + gap + 1, ground - s - 40)))
                     for _ in range(90)]
            ok = None
            for x, y in cands:
                if _box_free(r, sc, x - s - gap, y - s - gap, x + s + gap, y + s * (1.0 if name != "rainbow" else .5) + gap):
                    ok = (x, y)
                    break
            if ok:
                p.grouped("sky" if name in ("sun", "cloud", "rainbow", "balloon", "kite") else "small", fn, ok[0], ok[1], s, line_w)
                placed.append(name)
                break
    return placed
