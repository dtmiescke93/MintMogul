"""Storybook illustrations drawn in code: a different scene for every page, in one consistent flat, hand-made style
(soft layered hills, warm palettes, faceless storybook figures, paper grain). No AI images, no stock look.

Rendered with librsvg (open source, `rsvg-convert`); paper texture added with numpy. A scene is a small spec:
    {"sky": "day|dawn|dusk|night|storm", "land": "hills|sea|lake|desert|town|indoor|river|garden",
     "props": [("boat", x, y, scale), ...], "figures": [("jesus"|"man"|"woman"|"child"|"shepherd"|"king"|"angel"|"elder",
     x, y, scale, pose), ...]}
x, y are fractions of the picture (y = where the feet / base stand). God is never drawn.
"""
import math
import random
import shutil
import subprocess
from pathlib import Path

W, H = 1800, 1200
SKIES = {"day": ("#BFE2F0", "#FFF4DE"), "dawn": ("#F6C7A6", "#FFF1DC"), "dusk": ("#E99A7C", "#FBE0BE"),
         "night": ("#1F2B4D", "#41557F"), "storm": ("#4C5B70", "#8E9CAE")}
HILLS = {"day": ("#A9CF9B", "#7FB27F", "#5E9468"), "dawn": ("#C9C79A", "#9DB487", "#78986E"),
         "dusk": ("#C99A86", "#A27A73", "#7B6068"), "night": ("#33476B", "#2A3B5C", "#1F2E4A"),
         "storm": ("#6E7C79", "#56665F", "#44524C")}
SKIN = ["#E8B98F", "#C98E62", "#A8714B", "#8A5A3C", "#F0C7A0"]
ROBES = ["#C9874F", "#7F9C76", "#8F7BA8", "#C46A5A", "#6F95B5", "#D2B06A", "#9B7D63"]
INK = "#3B2F2F"


def _rng(seed):
    return random.Random(seed)


# ------------------------------------------------------------------------------------------------ backgrounds
def sky(kind, seed):
    a, b = SKIES[kind]
    out = [f'<defs><linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{a}"/>'
           f'<stop offset="1" stop-color="{b}"/></linearGradient>'
           '<radialGradient id="glow"><stop offset="0" stop-color="#FFF6D8" stop-opacity=".95"/>'
           '<stop offset="1" stop-color="#FFF6D8" stop-opacity="0"/></radialGradient></defs>',
           f'<rect width="{W}" height="{H}" fill="url(#sky)"/>']
    r = _rng(seed)
    if kind == "night":
        for _ in range(70):
            x, y, s = r.uniform(0, W), r.uniform(0, H * .5), r.uniform(1.5, 4)
            out.append(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{s:.1f}" fill="#FFF3C9" opacity="{r.uniform(.5, 1):.2f}"/>')
        out.append(f'<circle cx="{W * .8:.0f}" cy="{H * .17:.0f}" r="150" fill="url(#glow)"/>'
                   f'<circle cx="{W * .8:.0f}" cy="{H * .17:.0f}" r="62" fill="#FBF0CF"/>')
    elif kind == "storm":
        for i in range(5):
            cx, cy = r.uniform(0, W), r.uniform(H * .05, H * .3)
            out.append(_cloud(cx, cy, r.uniform(1.2, 2), "#3D4A5C", .9))
        for _ in range(60):
            x, y = r.uniform(0, W), r.uniform(0, H * .7)
            out.append(f'<line x1="{x:.0f}" y1="{y:.0f}" x2="{x - 18:.0f}" y2="{y + 60:.0f}" stroke="#C8D3DF" stroke-width="3" opacity=".45"/>')
    else:
        sx = {"dawn": .22, "dusk": .78, "day": .7}[kind]
        sy = {"dawn": .42, "dusk": .4, "day": .16}[kind]
        out.append(f'<circle cx="{W * sx:.0f}" cy="{H * sy:.0f}" r="190" fill="url(#glow)"/>'
                   f'<circle cx="{W * sx:.0f}" cy="{H * sy:.0f}" r="70" fill="#FFF1C2"/>')
        for _ in range(3):
            out.append(_cloud(r.uniform(0, W), r.uniform(H * .08, H * .3), r.uniform(.8, 1.4), "#FFFFFF", .75))
    return "".join(out)


def _cloud(cx, cy, s, color, op):
    return (f'<g opacity="{op}" fill="{color}"><ellipse cx="{cx}" cy="{cy}" rx="{90 * s}" ry="{34 * s}"/>'
            f'<circle cx="{cx - 40 * s}" cy="{cy - 18 * s}" r="{38 * s}"/><circle cx="{cx + 25 * s}" cy="{cy - 30 * s}" r="{46 * s}"/></g>')


def _hill(y, amp, color, seed, n=5):
    r = _rng(seed)
    pts = [(0, y)]
    for i in range(1, n + 1):
        pts.append((W * i / n, y - r.uniform(-amp, amp)))
    d = f"M0,{H} L0,{y} "
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        mx = (x0 + x1) / 2
        d += f"C{mx},{y0} {mx},{y1} {x1},{y1} "
    d += f"L{W},{H} Z"
    return f'<path d="{d}" fill="{color}"/>'


def land(kind, skyk, seed):
    h1, h2, h3 = HILLS[skyk]
    out = [_hill(H * .55, 40, h1, seed, 4), _hill(H * .64, 35, h2, seed + 1, 5)]
    if kind in ("sea", "lake"):
        water = {"night": "#2B4A73", "storm": "#3F5E72", "dusk": "#B98A8F"}.get(skyk, "#5E9EC2")
        light = {"night": "#4C6E99", "storm": "#5F7F92", "dusk": "#D6AAA8"}.get(skyk, "#8BC0DA")
        out.append(f'<rect x="0" y="{H * .66}" width="{W}" height="{H * .34}" fill="{water}"/>')
        r = _rng(seed)
        for _ in range(26):
            x, y = r.uniform(0, W), r.uniform(H * .7, H * .97)
            out.append(f'<path d="M{x},{y} q30,-14 60,0 q30,14 60,0" stroke="{light}" stroke-width="6" fill="none" stroke-linecap="round" opacity=".7"/>')
        if skyk == "storm":
            for i in range(7):
                x = i * W / 6
                out.append(f'<path d="M{x - 160},{H} C{x - 120},{H * .72} {x + 40},{H * .66} {x + 60},{H * .8} '
                           f'C{x + 20},{H * .78} {x},{H * .86} {x + 40},{H} Z" fill="#33536A" opacity=".85"/>')
    elif kind == "river":
        out.append(_hill(H * .74, 20, h3, seed + 2, 6))
        out.append(f'<path d="M0,{H * .86} C{W * .3},{H * .8} {W * .6},{H * .92} {W},{H * .84} L{W},{H * .97} '
                   f'C{W * .6},{H * 1.04} {W * .3},{H * .92} 0,{H * .98} Z" fill="#6FA9C7"/>')
        r = _rng(seed)
        for _ in range(30):
            x = r.choice([r.uniform(0, W * .2), r.uniform(W * .8, W)])
            out.append(f'<path d="M{x},{H * .9} q8,-70 4,-110" stroke="#5C7F4E" stroke-width="7" fill="none" stroke-linecap="round"/>')
    elif kind == "desert":
        out[0] = _hill(H * .6, 25, "#E3C089", seed, 3)
        out[1] = _hill(H * .7, 30, "#D4A86E", seed + 1, 4)
        out.append(_hill(H * .82, 20, "#C99A5F", seed + 2, 3))
    elif kind == "town":
        out.append(_hill(H * .74, 15, h3, seed + 2, 6))
        r = _rng(seed)
        x = -40
        while x < W:
            w, h = r.uniform(140, 230), r.uniform(120, 240)
            c = r.choice(["#F1E1C6", "#E8D2AE", "#EAD9C0", "#DCC39C"])
            out.append(f'<rect x="{x:.0f}" y="{H * .66 - h:.0f}" width="{w:.0f}" height="{h + 40:.0f}" fill="{c}" stroke="{INK}" stroke-opacity=".12" stroke-width="3"/>')
            for j in range(int(w // 70)):
                out.append(f'<rect x="{x + 22 + j * 62:.0f}" y="{H * .66 - h + 36:.0f}" width="26" height="34" rx="12" fill="#8D6E57" opacity=".75"/>')
            x += w + r.uniform(-10, 20)
        out.append(f'<rect x="0" y="{H * .7}" width="{W}" height="{H * .3}" fill="#D9C29B"/>')
    elif kind == "indoor":
        out = [f'<rect width="{W}" height="{H}" fill="#EADBC2"/>',
               f'<rect x="0" y="{H * .7}" width="{W}" height="{H * .3}" fill="#B89270"/>',
               f'<rect x="{W * .62}" y="{H * .18}" width="300" height="260" rx="130" fill="#9CC7DE" stroke="#8A6A4E" stroke-width="14"/>',
               f'<line x1="0" y1="{H * .7}" x2="{W}" y2="{H * .7}" stroke="#8A6A4E" stroke-width="6" opacity=".5"/>']
    elif kind == "garden":
        out.append(_hill(H * .76, 18, h3, seed + 2, 6))
        r = _rng(seed)
        for _ in range(40):
            x, y = r.uniform(0, W), r.uniform(H * .8, H * .98)
            c = r.choice(["#F4A6A6", "#FBE38E", "#FFFFFF", "#C9A7E8"])
            out.append(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="9" fill="{c}"/><circle cx="{x:.0f}" cy="{y:.0f}" r="3" fill="#E7B54A"/>')
    else:  # hills
        out.append(_hill(H * .78, 20, h3, seed + 2, 6))
    return "".join(out)


# ------------------------------------------------------------------------------------------------ figures
def figure(who, x, y, s=1.0, pose="stand", seed=0):
    """A faceless storybook figure standing with its feet at (x, y). Height ~ 300*s px."""
    r = _rng(seed)
    skin = r.choice(SKIN)
    robe = {"jesus": "#F4EEE2", "angel": "#FFFFFF", "king": "#7E4E9C"}.get(who, r.choice(ROBES))
    sash = {"jesus": "#C2584A", "king": "#E2B54A"}.get(who, "")
    h = 300 * s * (0.62 if who == "child" else 1.0) * (0.72 if pose == "kneel" else 1.0) * (0.66 if pose == "sit" else 1.0)
    hw = 62 * s * (0.75 if who == "child" else 1)
    top = y - h
    g = []
    if who == "angel":
        g.append(f'<circle cx="{x}" cy="{top + h * .35}" r="{h * .55}" fill="url(#glow)"/>'
                 f'<path d="M{x - hw * .4},{top + h * .3} C{x - hw * 2.2},{top - h * .05} {x - hw * 2.4},{top + h * .55} {x - hw * .5},{top + h * .6} Z" fill="#FFFDF5" opacity=".95"/>'
                 f'<path d="M{x + hw * .4},{top + h * .3} C{x + hw * 2.2},{top - h * .05} {x + hw * 2.4},{top + h * .55} {x + hw * .5},{top + h * .6} Z" fill="#FFFDF5" opacity=".95"/>')
    body_top = top + h * .24
    g.append(f'<path d="M{x - hw * .45},{body_top} C{x - hw * .9},{body_top + h * .2} {x - hw * 1.05},{y - h * .1} {x - hw * 1.1},{y} '
             f'L{x + hw * 1.1},{y} C{x + hw * 1.05},{y - h * .1} {x + hw * .9},{body_top + h * .2} {x + hw * .45},{body_top} Z" '
             f'fill="{robe}" stroke="{INK}" stroke-opacity=".18" stroke-width="3"/>')
    if sash:
        g.append(f'<path d="M{x - hw * .45},{body_top + 4} L{x + hw * .75},{y - h * .35} L{x + hw * .85},{y - h * .28} L{x - hw * .5},{body_top + 26} Z" fill="{sash}"/>')
    if who == "shepherd":
        g.append(f'<path d="M{x + hw * 1.3},{y} L{x + hw * 1.3},{top + h * .05} q0,-40 -36,-40" stroke="#7A5634" stroke-width="{9 * s}" fill="none" stroke-linecap="round"/>')
    arm = {"arms": -1, "kneel": .6}.get(pose, .35)
    for side in (-1, 1):
        ax = x + side * hw * .55
        ex, ey = (x + side * hw * 1.5, body_top - h * .1) if arm < 0 else (x + side * hw * .95, body_top + h * arm)
        g.append(f'<path d="M{ax},{body_top + 10} Q{(ax + ex) / 2 + side * 14},{(body_top + ey) / 2} {ex},{ey}" stroke="{robe}" '
                 f'stroke-width="{24 * s}" fill="none" stroke-linecap="round"/><circle cx="{ex}" cy="{ey}" r="{10 * s}" fill="{skin}"/>')
    hr = h * .12
    g.append(f'<circle cx="{x}" cy="{top + hr}" r="{hr}" fill="{skin}"/>')
    if who in ("jesus", "man", "shepherd", "elder", "king"):
        hair = "#5A3E2B" if who != "elder" else "#D9D2C7"
        g.append(f'<path d="M{x - hr},{top + hr * .9} C{x - hr * 1.05},{top - hr * .3} {x + hr * 1.05},{top - hr * .3} {x + hr},{top + hr * .9} '
                 f'C{x + hr * .7},{top + hr * .4} {x - hr * .7},{top + hr * .4} {x - hr},{top + hr * .9} Z" fill="{hair}"/>')
        if who in ("jesus", "elder", "man") and r.random() < (1 if who == "jesus" else .5):
            g.append(f'<path d="M{x - hr * .7},{top + hr * 1.3} Q{x},{top + hr * 2.3} {x + hr * .7},{top + hr * 1.3}" fill="{hair}"/>')
    if who in ("woman", "shepherd"):
        cloth = r.choice(["#E7D6B5", "#9DB7C9", "#D9A6A0", "#B7C79A"])
        g.append(f'<path d="M{x - hr * 1.25},{top + hr * 1.6} C{x - hr * 1.3},{top - hr * .6} {x + hr * 1.3},{top - hr * .6} {x + hr * 1.25},{top + hr * 1.6} '
                 f'L{x + hr * .9},{top + hr * 1.5} C{x + hr * .8},{top + hr * .2} {x - hr * .8},{top + hr * .2} {x - hr * .9},{top + hr * 1.5} Z" fill="{cloth}"/>')
    if who == "child":
        g.append(f'<path d="M{x - hr},{top + hr * .7} C{x - hr},{top - hr * .4} {x + hr},{top - hr * .4} {x + hr},{top + hr * .7} Z" fill="#4A3426"/>')
    if who == "king":
        g.append(f'<path d="M{x - hr * .8},{top - hr * .1} L{x - hr * .8},{top - hr * .8} L{x - hr * .4},{top - hr * .4} L{x},{top - hr * .9} '
                 f'L{x + hr * .4},{top - hr * .4} L{x + hr * .8},{top - hr * .8} L{x + hr * .8},{top - hr * .1} Z" fill="#E2B54A"/>')
    return "".join(g)


# ------------------------------------------------------------------------------------------------ props
def _sheep(x, y, s):
    return (f'<g transform="translate({x},{y}) scale({s})"><rect x="-38" y="-20" width="9" height="30" fill="#4B3A33"/>'
            f'<rect x="22" y="-20" width="9" height="30" fill="#4B3A33"/><ellipse cx="0" cy="-40" rx="62" ry="40" fill="#FBF7EE"/>'
            f'<circle cx="-40" cy="-60" r="26" fill="#FBF7EE"/><circle cx="30" cy="-66" r="28" fill="#FBF7EE"/>'
            f'<ellipse cx="62" cy="-48" rx="20" ry="16" fill="#4B3A33"/></g>')


def prop(name, x, y, s=1.0, seed=0):
    X, Y = x, y
    r = _rng(seed)
    if name == "boat":
        return (f'<g transform="translate({X},{Y}) scale({s})"><path d="M-230,-40 L230,-40 C200,30 -200,30 -230,-40 Z" fill="#8A5A3C" stroke="{INK}" stroke-opacity=".3" stroke-width="5"/>'
                f'<rect x="-230" y="-52" width="460" height="16" rx="8" fill="#A87553"/><rect x="-6" y="-330" width="12" height="290" fill="#6E4A33"/>'
                f'<path d="M10,-320 Q150,-200 10,-70 Z" fill="#F3E8D2"/></g>')
    if name == "sheep":
        return "".join(_sheep(X + i * 130 * s, Y + (i % 2) * 18 * s, s * (.9 + .1 * (i % 2))) for i in range(int(seed % 2) + 2))
    if name == "star":
        pts = " ".join(f"{X + (90 if i % 2 == 0 else 32) * s * math.cos(math.pi * i / 4 - math.pi / 2):.0f},"
                       f"{Y + (90 if i % 2 == 0 else 32) * s * math.sin(math.pi * i / 4 - math.pi / 2):.0f}" for i in range(8))
        return f'<circle cx="{X}" cy="{Y}" r="{220 * s}" fill="url(#glow)"/><polygon points="{pts}" fill="#FFF2B8"/>'
    if name == "stable":
        return (f'<g transform="translate({X},{Y}) scale({s})"><rect x="-260" y="-300" width="22" height="300" fill="#7A5634"/>'
                f'<rect x="238" y="-300" width="22" height="300" fill="#7A5634"/><path d="M-310,-290 L0,-430 L310,-290 Z" fill="#9A6B45"/>'
                f'<path d="M-280,-300 L0,-410 L280,-300" stroke="#6E4A33" stroke-width="10" fill="none"/></g>')
    if name == "manger":
        return (f'<g transform="translate({X},{Y}) scale({s})"><path d="M-110,-90 L110,-90 L80,0 L-80,0 Z" fill="#A87553"/>'
                f'<path d="M-120,-95 Q0,-150 120,-95 Z" fill="#E9C66B"/><ellipse cx="0" cy="-118" rx="62" ry="30" fill="#F7F1E4"/>'
                f'<circle cx="-48" cy="-124" r="22" fill="{SKIN[0]}"/><circle cx="0" cy="-118" r="150" fill="url(#glow)" opacity=".7"/></g>')
    if name == "camel":
        return (f'<g transform="translate({X},{Y}) scale({s})" fill="#C49A63"><rect x="-90" y="-150" width="18" height="150"/>'
                f'<rect x="60" y="-150" width="18" height="150"/><ellipse cx="-10" cy="-170" rx="120" ry="55"/><ellipse cx="-30" cy="-220" rx="50" ry="45"/>'
                f'<path d="M90,-190 Q140,-260 130,-320 L165,-320 Q170,-250 115,-170 Z"/><ellipse cx="160" cy="-322" rx="38" ry="20"/></g>')
    if name == "temple":
        cols = "".join(f'<rect x="{X - 330 * s + i * 120 * s}" y="{Y - 420 * s}" width="{38 * s}" height="{380 * s}" fill="#F2E7D0" stroke="#C7B38D" stroke-width="3"/>' for i in range(6))
        return (f'<rect x="{X - 370 * s}" y="{Y - 40 * s}" width="{740 * s}" height="{40 * s}" fill="#E4D5B7"/>{cols}'
                f'<path d="M{X - 390 * s},{Y - 420 * s} L{X},{Y - 560 * s} L{X + 390 * s},{Y - 420 * s} Z" fill="#E9DCC0" stroke="#C7B38D" stroke-width="3"/>')
    if name == "dove":
        return (f'<g transform="translate({X},{Y}) scale({s})"><circle r="160" fill="url(#glow)"/><ellipse cx="0" cy="0" rx="44" ry="24" fill="#FFFFFF"/>'
                f'<path d="M-10,-8 Q-60,-90 -110,-60 Q-60,-30 -10,6 Z" fill="#FFFFFF"/><path d="M10,-8 Q60,-90 110,-60 Q60,-30 10,6 Z" fill="#FFFFFF"/>'
                f'<circle cx="40" cy="-8" r="12" fill="#FFFFFF"/></g>')
    if name == "fish_net":
        fish = "".join(f'<path d="M{X + dx * s},{Y - dy * s} q30,-18 60,0 q-30,18 -60,0 Z M{X + dx * s + 60 * s},{Y - dy * s} l18,-12 l0,24 Z" fill="#C9D6DC"/>'
                       for dx, dy in [(-120, 40), (-40, 70), (40, 30), (100, 80), (-90, 100), (10, 120)])
        return f'<path d="M{X - 200 * s},{Y} Q{X},{Y - 220 * s} {X + 200 * s},{Y} Z" fill="#B49A72" opacity=".55"/>{fish}'
    if name == "jars":
        return "".join(f'<path d="M{X + i * 110 * s - 40 * s},{Y} L{X + i * 110 * s + 40 * s},{Y} L{X + i * 110 * s + 50 * s},{Y - 150 * s} '
                       f'Q{X + i * 110 * s},{Y - 190 * s} {X + i * 110 * s - 50 * s},{Y - 150 * s} Z" fill="#B8A089" stroke="{INK}" stroke-opacity=".2" stroke-width="3"/>' for i in range(4))
    if name in ("house_rock", "house_sand"):
        base = (f'<path d="M{X - 220 * s},{Y + 30 * s} Q{X},{Y - 60 * s} {X + 220 * s},{Y + 30 * s} Z" fill="#8E8A86"/>' if name == "house_rock"
                else f'<ellipse cx="{X}" cy="{Y + 10 * s}" rx="{240 * s}" ry="{30 * s}" fill="#E3C089"/>')
        tilt = 0 if name == "house_rock" else 12
        return (base + f'<g transform="rotate({tilt} {X} {Y})"><rect x="{X - 150 * s}" y="{Y - 220 * s}" width="{300 * s}" height="{220 * s}" fill="#F1E1C6" stroke="{INK}" stroke-opacity=".2" stroke-width="4"/>'
                f'<path d="M{X - 180 * s},{Y - 215 * s} L{X},{Y - 340 * s} L{X + 180 * s},{Y - 215 * s} Z" fill="#B5634B"/>'
                f'<rect x="{X - 30 * s}" y="{Y - 120 * s}" width="{60 * s}" height="{120 * s}" rx="{30 * s}" fill="#8D6E57"/></g>')
    if name in ("tree", "big_tree", "mustard"):
        k = {"tree": 1.0, "big_tree": 1.6, "mustard": 1.4}[name] * s
        leaves = "".join(f'<circle cx="{X + r.uniform(-150, 150) * k}" cy="{Y - 330 * k + r.uniform(-90, 60) * k}" r="{r.uniform(85, 125) * k}" fill="{c}"/>'
                         for c in ["#6E9E63", "#7FAF6F", "#8FBE7B", "#6E9E63", "#9BC788"])
        birds = "".join(f'<path d="M{X + r.uniform(-180, 180) * k},{Y - 330 * k + r.uniform(-80, 40) * k} q12,-14 24,0 q12,-14 24,0" stroke="#4B3A33" stroke-width="5" fill="none"/>'
                        for _ in range(6)) if name == "mustard" else ""
        return f'<rect x="{X - 22 * k}" y="{Y - 260 * k}" width="{44 * k}" height="{260 * k}" fill="#7A5634"/>{leaves}{birds}'
    if name == "coin_box":
        return (f'<rect x="{X - 90 * s}" y="{Y - 140 * s}" width="{180 * s}" height="{140 * s}" rx="10" fill="#8A6A4E"/>'
                f'<rect x="{X - 40 * s}" y="{Y - 150 * s}" width="{80 * s}" height="14" rx="7" fill="#3B2F2F"/>'
                f'<circle cx="{X - 14 * s}" cy="{Y - 200 * s}" r="{15 * s}" fill="#E2B54A"/><circle cx="{X + 18 * s}" cy="{Y - 230 * s}" r="{15 * s}" fill="#E2B54A"/>')
    if name == "roof_mat":
        return (f'<rect x="{X - 260 * s}" y="{Y - 330 * s}" width="{520 * s}" height="{330 * s}" fill="#F1E1C6" stroke="{INK}" stroke-opacity=".2" stroke-width="4"/>'
                f'<rect x="{X - 280 * s}" y="{Y - 350 * s}" width="{560 * s}" height="{26 * s}" fill="#B89270"/>'
                f'<rect x="{X - 70 * s}" y="{Y - 345 * s}" width="{140 * s}" height="{20 * s}" fill="#3B2F2F" opacity=".5"/>'
                f'<line x1="{X - 60 * s}" y1="{Y - 340 * s}" x2="{X - 80 * s}" y2="{Y - 170 * s}" stroke="#7A5634" stroke-width="5"/>'
                f'<line x1="{X + 60 * s}" y1="{Y - 340 * s}" x2="{X + 80 * s}" y2="{Y - 170 * s}" stroke="#7A5634" stroke-width="5"/>'
                f'<rect x="{X - 110 * s}" y="{Y - 180 * s}" width="{220 * s}" height="{30 * s}" rx="8" fill="#C9874F"/>')
    if name == "tomb":
        return (f'<path d="M{X - 380 * s},{Y} C{X - 340 * s},{Y - 420 * s} {X + 340 * s},{Y - 420 * s} {X + 380 * s},{Y} Z" fill="#A79B8C"/>'
                f'<path d="M{X - 90 * s},{Y} L{X - 90 * s},{Y - 150 * s} Q{X},{Y - 240 * s} {X + 90 * s},{Y - 150 * s} L{X + 90 * s},{Y} Z" fill="#2E2A2A"/>'
                f'<circle cx="{X + 230 * s}" cy="{Y - 110 * s}" r="{110 * s}" fill="#BDB2A4" stroke="#8E8376" stroke-width="6"/>'
                f'<circle cx="{X}" cy="{Y - 120 * s}" r="{260 * s}" fill="url(#glow)" opacity=".8"/>')
    if name == "palms":
        return "".join(f'<path d="M{X + i * 70 * s},{Y} q{-20 + i * 10},-120 {r.uniform(-30, 30)},-200" stroke="#4E7A45" stroke-width="{9 * s}" fill="none"/>'
                       + "".join(f'<path d="M{X + i * 70 * s + r.uniform(-25, 25)},{Y - (60 + j * 30) * s} q{-40 * s},-10 {-60 * s},{-30 * s}" stroke="#5E8E52" stroke-width="{7 * s}" fill="none" stroke-linecap="round"/>' for j in range(4))
                       for i in range(-2, 3))
    if name == "donkey":
        return (f'<g transform="translate({X},{Y}) scale({s})" fill="#8E857C"><rect x="-80" y="-120" width="16" height="120"/><rect x="60" y="-120" width="16" height="120"/>'
                f'<ellipse cx="0" cy="-150" rx="110" ry="50"/><path d="M80,-170 L150,-250 L185,-232 L120,-150 Z"/>'
                f'<path d="M150,-250 L145,-300 L165,-255 Z M168,-246 L172,-296 L182,-248 Z"/></g>')
    if name == "bowl":
        return (f'<ellipse cx="{X}" cy="{Y - 30 * s}" rx="{110 * s}" ry="{30 * s}" fill="#9DB7C9"/>'
                f'<path d="M{X - 110 * s},{Y - 30 * s} Q{X},{Y + 50 * s} {X + 110 * s},{Y - 30 * s} Z" fill="#7F9DB0"/>')
    if name == "basket":
        loaves = "".join(f'<ellipse cx="{X + dx * s}" cy="{Y - 120 * s}" rx="{42 * s}" ry="{26 * s}" fill="#D9A15E"/>' for dx in (-70, 0, 70))
        return (f'{loaves}<path d="M{X - 60 * s},{Y - 140 * s} q30,-18 60,0 q-30,18 -60,0 Z" fill="#C9D6DC"/>'
                f'<path d="M{X - 130 * s},{Y - 110 * s} L{X + 130 * s},{Y - 110 * s} L{X + 100 * s},{Y} L{X - 100 * s},{Y} Z" fill="#B8874F"/>')
    if name == "road":
        return f'<path d="M{X - 120 * s},{H} C{X - 40 * s},{Y + 60} {X + 120 * s},{Y + 40} {X + 260 * s},{Y}" stroke="#E6D2A8" stroke-width="{90 * s}" fill="none"/>'
    if name == "bed_window":
        return (f'<rect x="{W * .58}" y="{H * .14}" width="460" height="400" rx="20" fill="#2B3A60" stroke="#8A6A4E" stroke-width="18"/>'
                f'<circle cx="{W * .58 + 320}" cy="{H * .14 + 120}" r="50" fill="#FBF0CF"/>'
                + "".join(f'<circle cx="{W * .58 + r.uniform(30, 430):.0f}" cy="{H * .14 + r.uniform(30, 370):.0f}" r="4" fill="#FFF3C9"/>' for _ in range(16))
                + f'<rect x="{X - 420 * s}" y="{Y - 160 * s}" width="{840 * s}" height="{160 * s}" rx="30" fill="#7F9DB0"/>'
                f'<rect x="{X - 440 * s}" y="{Y - 300 * s}" width="{40 * s}" height="{300 * s}" rx="14" fill="#8A6A4E"/>'
                f'<ellipse cx="{X - 290 * s}" cy="{Y - 175 * s}" rx="{110 * s}" ry="{45 * s}" fill="#FFFFFF"/>'
                f'<path d="M{X - 220 * s},{Y - 160 * s} Q{X + 100 * s},{Y - 250 * s} {X + 400 * s},{Y - 160 * s} Z" fill="#E7B5A0"/>'
                f'<circle cx="{X - 250 * s}" cy="{Y - 205 * s}" r="{34 * s}" fill="{SKIN[0]}"/>'
                f'<path d="M{X + 120 * s},{Y - 190 * s} l{110 * s},-30 l{10 * s},{40 * s} l{-110 * s},{30 * s} Z" fill="#C46A5A"/>')
    if name == "lamp":
        return (f'<circle cx="{X}" cy="{Y - 40 * s}" r="{130 * s}" fill="url(#glow)"/>'
                f'<ellipse cx="{X}" cy="{Y - 20 * s}" rx="{50 * s}" ry="{20 * s}" fill="#B5634B"/><path d="M{X + 40 * s},{Y - 30 * s} q20,-40 4,-60" fill="#FFD27A"/>')
    return ""


# ------------------------------------------------------------------------------------------------ render
def svg(spec, seed=1):
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
             sky(spec.get("sky", "day"), seed), land(spec.get("land", "hills"), spec.get("sky", "day"), seed)]
    for i, p in enumerate(spec.get("props", [])):
        name, x, y, s = (list(p) + [1.0])[:4]
        parts.append(prop(name, x * W, y * H, s, seed + i))
    for i, f in enumerate(spec.get("figures", [])):
        who, x, y, s, pose = (list(f) + [1.0, "stand"])[:5] if len(f) < 5 else f
        parts.append(figure(who, x * W, y * H, s, pose, seed * 7 + i))
    parts.append("</svg>")
    return "".join(parts)


def available():
    return bool(shutil.which("rsvg-convert"))


def render(spec, out_png, seed=1, grain=True):
    """Draw the scene to a PNG (librsvg), then add a light paper grain so it reads as printed artwork."""
    out_png = Path(out_png)
    sv = out_png.with_suffix(".svg")
    sv.write_text(svg(spec, seed))
    subprocess.run(["rsvg-convert", "-w", str(W), "-h", str(H), "-o", str(out_png), str(sv)],  # noqa: S603 fixed tool
                   check=True, timeout=120)
    sv.unlink(missing_ok=True)
    if grain:
        import numpy as np
        from PIL import Image
        im = np.asarray(Image.open(out_png).convert("RGB")).astype(np.float32)
        rng = np.random.default_rng(seed)
        noise = rng.normal(0, 5.5, im.shape[:2])[..., None]
        yy, xx = np.mgrid[0:im.shape[0], 0:im.shape[1]]
        vign = 1 - .10 * (((xx / im.shape[1] - .5) ** 2 + (yy / im.shape[0] - .5) ** 2) * 2.2)
        im = np.clip((im + noise) * vign[..., None] * np.array([1.0, .99, .965]), 0, 255).astype(np.uint8)
        Image.fromarray(im).save(out_png)
    return str(out_png)
