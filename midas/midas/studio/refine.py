"""Auto-refiner: an art critic that inspects every finished page and fixes what it finds, before any page can ship.

Checks (cheap, exact, on the page's own vector drawing, then on the printed raster):
  frame      every object stays inside the art frame (and far from the printer's trim line)
  story      the scene matches the caption: "swims under the sea" is never drawn on a sunny beach with a balloon
  margin     after all fixes, no ink at all between the frame and the page edge (except the caption area)
  quality    spaces sized for the age (quality.judge: no slivers too small to color)
Fixes, smallest first:
  slide      an object that pokes out is moved back inside (keeps the layout)
  shrink     too big to fit: scaled down around its base until it fits
  remove     still doesn't fit (or belongs to the wrong scene): taken out, never half-drawn
  redraw     the cast itself doesn't fit, or the scene is wrong: the page is composed again in a fitting scene
Everything it did is recorded in page.meta["refine"] so the build report shows it.
"""
import re

from . import boldeasy, quality

X0, Y0, X1, Y1 = boldeasy.FRAME
PAD = 7                                   # keep ink this far inside the frame line (line width + breathing room)
INNER = (X0 + PAD, Y0 + PAD, X1 - PAD, Y1 - PAD)

# caption words -> the only scenes that may illustrate them (first = preferred)
PLACE_WORDS = [
    (r"under the sea|underwater|swims?\b|coral|seaweed|treasure|ocean floor|reef|\bfish(es)?\b", ["underwater"]),
    (r"\bspace\b|alien|planet|rocket|\bstars?\b|moon walk|galaxy", ["space"]),
    (r"\bbeach\b|sandcastle|seashell|\bboat\b|\bwaves?\b|ice cream", ["beach"]),
    (r"snow|snowman|winter|sled|ice skat", ["winter"]),
    (r"castle|royal|crowned|princess|prince|king|queen|wand", ["castle"]),
    (r"\bfarm\b|chores|barn|tractor", ["farm"]),
    (r"forest|mushroom|woods|campfire", ["forest"]),
    (r"garden|snail|flower", ["garden", "park"]),
    (r"\bpark\b|\bkite\b|swing|slide", ["park"]),
    (r"\bbed\b|bedtime|wakes up|goodnight|good night|pajama|good morning", ["bedroom"]),
    (r"party|birthday|present|surprise|tea party", ["party", "castle"]),
]
# objects that can never appear in a scene, by the tag/kind they were drawn with
NEVER_IN = {"underwater": ("sky",), "bedroom": ("sky",)}   # sun, clouds, rainbows, balloons, kites


def fitting_scenes(caption):
    c = (caption or "").lower()
    for pat, scenes in PLACE_WORDS:
        if re.search(pat, c):
            return scenes
    return None


def scene_fits(scene, caption):
    f = fitting_scenes(caption)
    return f is None or scene in f


def pick_scene(caption, available, current=None):
    """Best scene for this caption among the book's scenes (keeps the current one if it fits)."""
    f = fitting_scenes(caption)
    if f is None or current in f:
        return current
    for s in f:
        if s in (available or ()):
            return s
    from .scenes import SCENES
    return f[0] if f[0] in SCENES else current


# ---------------------------------------------------------------------------------------------- geometry on op ranges
def _xf(op, f):
    """Return op with every coordinate passed through f(x, y) -> (x, y); sizes scaled by f.k."""
    k = op[0]
    if k in ("poly", "shape"):
        return (k, [f(x, y) for x, y in op[1]]) + op[2:]
    if k in ("circle", "dot"):
        x, y = f(op[1], op[2])
        return (k, x, y, op[3] * f.k) + op[4:]
    if k == "ellipse":
        x, y = f(op[1], op[2])
        return (k, x, y, op[3] * f.k, op[4] * f.k) + op[5:]
    if k == "line":
        (a, b), (c, d) = f(op[1], op[2]), f(op[3], op[4])
        return (k, a, b, c, d) + op[5:]
    return op


class _Move:
    def __init__(self, dx=0.0, dy=0.0, k=1.0, ox=0.0, oy=0.0):
        self.dx, self.dy, self.k, self.ox, self.oy = dx, dy, k, ox, oy

    def __call__(self, x, y):
        return (self.ox + (x - self.ox) * self.k + self.dx, self.oy + (y - self.oy) * self.k + self.dy)


def _apply(p, s, e, mv):
    p.ops[s:e] = [_xf(op, mv) for op in p.ops[s:e]]


def _outside(bb, box=INNER):
    return bb and (bb[0] < box[0] or bb[1] < box[1] or bb[2] > box[2] or bb[3] > box[3])


def _remove_groups(p, idx):
    """Delete whole groups (never half an object) and keep the other groups' op ranges valid."""
    drop = sorted((p.groups[i] for i in idx), key=lambda g: g[0])
    gone = set()
    for s, e, _ in drop:
        gone.update(range(s, e))
    p.ops = [op for i, op in enumerate(p.ops) if i not in gone]
    new = []
    for i, (s, e, t) in enumerate(p.groups):
        if i in idx:
            continue
        shift = sum(1 for g in gone if g < s)
        new.append((s - shift, e - shift, t))
    p.groups = new


def fix_frame(p):
    """Slide, shrink or remove every grouped object that crosses the frame. Returns (actions, ungrouped_overflow)."""
    actions, drop, cast_over = [], [], []
    for gi, (s, e, tag) in enumerate(list(p.groups)):
        bb = p.bbox(s, e)
        if tag == "cast":                             # never nudge the heroes: a bad cast fit means redraw the page
            if _outside(bb, (X0 - 2, Y0 - 2, X1 + 2, Y1 + 2)):
                cast_over.append(gi)
            continue
        if not _outside(bb):
            continue
        w, h = bb[2] - bb[0], bb[3] - bb[1]
        bw, bh = INNER[2] - INNER[0], INNER[3] - INNER[1]
        k = min(1.0, bw / w if w else 1, bh / h if h else 1)
        if k < .6:                                    # would become too small to color: take it out instead
            drop.append(gi)
            actions.append(f"removed a {tag} object too big for the page")
            continue
        if k < 1:                                     # shrink around its base, then slide
            _apply(p, s, e, _Move(k=k, ox=(bb[0] + bb[2]) / 2, oy=bb[3]))
            bb = p.bbox(s, e)
        dx = (INNER[0] - bb[0]) if bb[0] < INNER[0] else (INNER[2] - bb[2]) if bb[2] > INNER[2] else 0
        dy = (INNER[1] - bb[1]) if bb[1] < INNER[1] else (INNER[3] - bb[3]) if bb[3] > INNER[3] else 0
        if abs(dx) > 120 or abs(dy) > 120:            # a big jump would land it on top of something else
            drop.append(gi)
            actions.append(f"removed a {tag} object that was mostly off the page")
            continue
        _apply(p, s, e, _Move(dx=dx, dy=dy))
        actions.append(f"moved a {tag} object back inside the frame" + (f" ({k:.0%} size)" if k < 1 else ""))
    if drop:
        _remove_groups(p, drop)
    grouped = set()
    for s, e, _ in p.groups:
        grouped.update(range(s, e))
    over = []
    for i, op in enumerate(p.ops):
        if i in grouped or op[0] in ("label", "text", "fillrect", "image"):
            continue
        bb = p.bbox(i, i + 1)
        if bb and _outside(bb, (X0 - 4, Y0 - 4, X1 + 4, Y1 + 4)):   # the frame itself sits on the line; allow it
            over.append(i)
    return actions, over + cast_over


def fix_story(p, scene):
    """Remove objects that can't exist in this scene (a sun or a balloon underwater)."""
    bad = [i for i, (_, _, tag) in enumerate(p.groups) if tag in NEVER_IN.get(scene, ())]
    if bad:
        _remove_groups(p, bad)
        return [f"removed {len(bad)} sky object(s) that don't belong in the {scene} scene"]
    return []


def margin_ink(p, dpi=40):
    """Ink between the frame and the page edge, above the caption area (should be none)."""
    from .draw import render_raster
    r = render_raster(p, int(p.w * dpi / 72))
    k = r.w / p.w
    bad = 0
    for y in range(r.h):
        py = y / k
        if py > Y1 + 6:                                # caption lives under the frame
            break
        for x in range(r.w):
            px = x / k
            if X0 - 9 < px < X1 + 9 and Y0 - 9 < py:
                continue
            o = (y * r.w + x) * 3
            if r.px[o] < 128:
                bad += 1
    return bad


def refine(p, scene, caption, age):
    """Run every check and fix; returns report dict (also stored in p.meta['refine'])."""
    acts = fix_story(p, scene)
    a2, over = fix_frame(p)
    acts += a2
    rep = {"actions": acts, "cast_overflow": bool(over), "scene_fits": scene_fits(scene, caption),
           "margin_ink": margin_ink(p)}
    q = quality.judge(p, age)
    rep["quality_ok"] = q["ok"]
    rep["ok"] = rep["scene_fits"] and not rep["cast_overflow"] and rep["margin_ink"] == 0
    p.quality = {**getattr(p, "quality", {}), **q}
    meta = getattr(p, "meta", None) or {}
    meta["refine"] = rep
    p.meta = meta
    return rep
