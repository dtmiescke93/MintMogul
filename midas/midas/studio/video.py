"""Video ad studio: turns a product build into ready-to-post ad videos.

  scene stills (pure Python rasters)  ->  ffmpeg (Ken Burns motion, fades)  ->  MP4 with synthesized music
Formats: 9:16 (TikTok / Reels / Shorts / Stories) and 1:1 (feed). Several hooks per product for A/B testing.
Optional AI clip from Open Higgsfield (Muapi) is spliced in when a key is set and the ad wallet allows it.
Without ffmpeg it still writes every scene + a storyboard PNG and plan.json.
"""
import json
import math
import random
import shutil
import struct
import subprocess
import wave
from pathlib import Path

from . import draw, factory
from .draw import Page, Raster, render_raster

KIDS_HOOKS = ["SCREEN-FREE FUN FOR LITTLE HANDS", "RAINY DAY? SORTED.", "QUIET TIME THEY ACTUALLY ENJOY",
              "BIG PICTURES. THICK LINES. HAPPY KIDS.", "THE COLORING BOOK TODDLERS FINISH", "NO SCREENS. JUST CRAYONS."]
ADULT_HOOKS = ["STOP SCROLLING. START TRACKING.", "YOUR NEW DAILY HABIT", "SIMPLE PAGES. BIG RESULTS."]
FILLS = [(255, 99, 99), (255, 190, 70), (120, 210, 120), (100, 170, 255), (190, 130, 255), (255, 140, 200), (90, 220, 210)]


def ffmpeg_path():
    return shutil.which("ffmpeg")


def _encoder(ff):
    try:
        out = subprocess.run([ff, "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=20).stdout
        return "libx264" if "libx264" in out else "mpeg4"
    except Exception:
        return "mpeg4"


# ------------------------------------------------------------- scenes ----
def _card(W, H, bg):
    return Raster(W, H, bg)


def _text_block(r, lines_text, size, y, color, max_w):
    from . import font
    lines = font.wrap(lines_text, size, max_w)
    for i, ln in enumerate(lines):
        r.text(r.w / 2, y + i * size * 1.45, size, ln, color, center=True, w=size / 5.2)
    return y + len(lines) * size * 1.45


def _paste_center(dst, src, cy, max_w, max_h, frame=True):
    sc = min(max_w / src.w, max_h / src.h)
    ox, oy = int((dst.w - src.w * sc) / 2), int(cy - src.h * sc / 2)
    if frame:
        dst.fill_rect(ox - 6, oy - 6, src.w * sc + 12, src.h * sc + 12, (40, 40, 60))
    dst.blit(src, ox, oy, sc)
    return oy + src.h * sc


def coloring_frames(page, width, steps, rng):
    """Stop-motion 'coloring in' frames: regions of the line art get filled step by step."""
    base = render_raster(page, width)
    W, H = base.w, base.h
    total = W * H
    seeds, tried = [], 0
    while len(seeds) < 40 and tried < 400:
        tried += 1
        x, y = rng.randrange(8, W - 8), rng.randrange(int(H * .08), int(H * .8))
        if base.get(x, y) != (255, 255, 255):
            continue
        n = base.region_size(x, y, limit=int(total * 0.3))
        if 60 < n < total * 0.3:
            seeds.append((x, y))
    frames = []
    cur = Raster(W, H)
    cur.px[:] = base.px
    per = max(1, math.ceil(len(seeds) / steps))
    frames.append(_copy(cur))
    for s in range(steps):
        for (x, y) in seeds[s * per:(s + 1) * per]:
            if cur.get(x, y) == (255, 255, 255):
                cur.flood(x, y, rng.choice(FILLS))
        frames.append(_copy(cur))
    return frames


def _copy(r):
    c = Raster(r.w, r.h)
    c.px[:] = r.px
    return c


def build_scenes(build_dir, hook, ratio="9:16", seed=1, cta_where="ON AMAZON"):
    d = Path(build_dir)
    lst = json.loads((d / "listing.json").read_text())
    art = [_page_from_ops(o) for o in json.loads((d / "art_ops.json").read_text())]
    rng = random.Random(seed)
    pal = tuple(lst.get("palette", [[255, 214, 92], [40, 40, 60]])[0])
    ink = (35, 35, 50)
    W, H = (540, 960) if ratio == "9:16" else (540, 540)
    tall = ratio == "9:16"
    sd = d / f"scenes_{ratio.replace(':', 'x')}_{seed}"
    sd.mkdir(exist_ok=True)
    scenes = []

    def save(r, name, dur, motion="zoom"):
        p = r.save_png(sd / f"{len(scenes):02d}_{name}.png")
        scenes.append({"file": str(p), "dur": dur, "motion": motion, "name": name})

    cover = Raster(1, 1)
    cpath = d / "cover_front.png"
    front = factory.front_panel(lst["title"], lst.get("subtitle"), lst.get("ages"),
                                art[:4] if len(art) >= 4 else art[0], (pal, ink))
    cover = render_raster(front, 360)
    # 1) hook
    r = _card(W, H, pal)
    y = _text_block(r, hook, 44 if tall else 34, H * (0.18 if tall else 0.1), ink, W - 60)
    pg = render_raster(art[0], 300 if tall else 220)
    _paste_center(r, pg, (y + H) / 2 + 10, W * .7, H - y - 60)
    save(r, "hook", 1.9)
    # 2) cover
    r = _card(W, H, pal)
    _paste_center(r, cover, H / 2, W * .82, H * (.78 if tall else .86))
    save(r, "cover", 2.0)
    # 3) page flip
    for i, a in enumerate(art[1:5]):
        r = _card(W, H, (250, 248, 240))
        _paste_center(r, render_raster(a, 420), H / 2, W * .86, H * .8, frame=False)
        r.text(W / 2, H - (70 if tall else 50), 22, f"PAGE {i + 2}", ink, center=True)
        save(r, f"page{i}", 0.8, "pan" if i % 2 else "zoom")
    # 4) coloring stop-motion on a drawn object page (coloring books only)
    if lst["kind"] in ("toddler_coloring", "kids_coloring", "mandala_kids", "activity_mix", "dot_to_dot"):
        target = next((a for a in art if len(a.ops) < 40), art[0])
        for i, fr in enumerate(coloring_frames(target, 400, 5, rng)):
            r = _card(W, H, pal)
            _paste_center(r, fr, H / 2 - (30 if tall else 10), W * .86, H * .72)
            r.text(W / 2, H - (90 if tall else 44), 26, "COLOR IT IN!", ink, center=True)
            save(r, f"color{i}", 0.32, "static")
    # 5) benefits
    r = _card(W, H, (255, 255, 255))
    ages = lst.get("ages")
    pts = {"toddler_coloring": ["BIG SIMPLE PICTURES", "THICK EASY LINES", "LEARN NEW WORDS"],
           "abc_tracing": ["TRACE A TO Z", "FUN PICTURES", "PRESCHOOL READY"],
           "mazes": ["EASY TO TRICKY", "BUILDS FOCUS", "HOURS OF FUN"],
           "journal": ["CLEAN LINED PAGES", "DATE ON EVERY PAGE", "LARGE 8.5X11 FORMAT"],
           "habit_tracker": ["TRACK 20 HABITS", "EVERY DAY OF THE MONTH", "SEE YOUR STREAKS"]}.get(
        lst["kind"], ["ORIGINAL PAGES", "THICK EASY LINES", "SCREEN-FREE FUN"])
    if ages:
        pts.append(f"AGES {ages[0]}-{ages[1]}")
    pts.append(f"{lst['pages']} PAGES, 8.5X11")
    y0 = H * (.2 if tall else .12)
    for i, t in enumerate(pts):
        yy = y0 + i * (H * (.13 if tall else .15))
        r.polyline([(60, yy + 14), (74, yy + 28), (100, yy - 2)], 4, (60, 170, 90))
        from . import font as _f
        size = 26 if tall else 22
        while _f.width(t, size) > W - 140 and size > 12:
            size -= 1
        r.text(118, yy, size, t, ink, w=max(3, size / 5))
    save(r, "benefits", 2.0, "static")
    # 6) CTA
    price = (lst.get("amazon_kdp") or {}).get("list_price_usd")
    r = _card(W, H, pal)
    yb = _paste_center(r, cover, H * (.36 if tall else .4), W * .6, H * (.48 if tall else .55))
    yy = _text_block(r, f"GET IT {cta_where}", 36 if tall else 28, yb + 30, ink, W - 60)
    if price:
        r.text(W / 2, yy + 6, 30 if tall else 24, f"${price}", ink, center=True, w=6)
    r.text(W / 2, H - (70 if tall else 36), 22, "LINK IN BIO", ink, center=True)
    save(r, "cta", 2.4, "zoom")
    return scenes, sd


def _page_from_ops(ops):
    p = Page()
    p.ops = [tuple(o) for o in ops]
    return p


# -------------------------------------------------------------- music ----
def synth_music(path, seconds, sr=22050, seed=0):
    """Upbeat, royalty-free background loop (C-G-Am-F), synthesized from scratch."""
    rng = random.Random(seed)
    bpm = 112
    beat = 60 / bpm
    chords = [[261.63, 329.63, 392.0], [196.0, 246.94, 293.66], [220.0, 261.63, 329.63], [174.61, 220.0, 261.63]]
    n = int(seconds * sr)
    buf = [0.0] * n
    bar = beat * 4
    for i in range(n):
        t = i / sr
        ch = chords[int(t / bar) % 4]
        pad = sum(math.sin(2 * math.pi * f * t) for f in ch) / 3 * 0.18
        bt = t % beat
        note = ch[int(t / (beat / 2)) % 3] * 2
        pl = math.sin(2 * math.pi * note * t) * math.exp(-bt * 9) * 0.28
        kick = math.sin(2 * math.pi * (60 + 80 * math.exp(-bt * 30)) * bt) * math.exp(-bt * 12) * 0.35
        buf[i] = pad + pl + kick
    fade = int(sr * 0.6)
    for i in range(fade):
        buf[i] *= i / fade
        buf[-1 - i] *= i / fade
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1, min(1, s)) * 26000)) for s in buf))
    return path


# -------------------------------------------------------------- render ---
def render(scenes, out_mp4, ratio="9:16", music=None, ai_clip=None, fps=30):
    ff = ffmpeg_path()
    if not ff:
        return None
    W, H = (1080, 1920) if ratio == "9:16" else (1080, 1080)
    args, filters, labels = [ff, "-y", "-hide_banner", "-loglevel", "error"], [], []
    items = list(scenes)
    if ai_clip:
        items.insert(2, {"file": ai_clip, "dur": 3.0, "motion": "video"})
    for i, sc in enumerate(items):
        nfr = max(1, int(sc["dur"] * fps))
        if sc["motion"] == "video":
            args += ["-t", str(sc["dur"]), "-i", sc["file"]]
            filters.append(f"[{i}:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={fps},"
                           f"trim=duration={sc['dur']},setpts=PTS-STARTPTS,setsar=1[v{i}]")
        else:
            args += ["-i", sc["file"]]
            if sc["motion"] == "static":
                z, x, y = "1", "0", "0"
            elif sc["motion"] == "pan":
                z, x, y = "1.08", f"(iw-iw/zoom)*on/{nfr}", "ih/2-(ih/zoom/2)"
            else:
                z, x, y = f"1+0.08*on/{nfr}", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
            fd = min(0.15, sc["dur"] / 4)
            fades = f",fade=t=in:st=0:d={fd}" if sc["motion"] != "static" else ""
            filters.append(f"[{i}:v]scale={W * 2}:{H * 2}:flags=lanczos,zoompan=z='{z}':x='{x}':y='{y}':d={nfr}:s={W}x{H}:fps={fps},"
                           f"setsar=1,format=yuv420p{fades}[v{i}]")
        labels.append(f"[v{i}]")
    filters.append("".join(labels) + f"concat=n={len(items)}:v=1:a=0[vout]")
    total = sum(s["dur"] for s in items)
    if music:
        args += ["-i", str(music)]
    args += ["-filter_complex", ";".join(filters), "-map", "[vout]"]
    if music:
        args += ["-map", f"{len(items)}:a", "-c:a", "aac", "-b:a", "128k", "-af", f"afade=t=out:st={max(0, total - 0.8)}:d=0.8"]
    enc = _encoder(ff)
    args += ["-c:v", enc] + (["-preset", "veryfast", "-crf", "23"] if enc == "libx264" else ["-q:v", "3"])
    args += ["-pix_fmt", "yuv420p", "-r", str(fps), "-t", f"{total:.2f}", "-movflags", "+faststart", str(out_mp4)]
    r = subprocess.run(args, capture_output=True, text=True, timeout=900)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-1500:])
    return out_mp4


def make_ads(build_dir, hooks=None, ratios=("9:16", "1:1"), seed=1, ai_clip=None, cta_where="ON AMAZON"):
    """Render one ad per (hook, ratio). Returns list of dicts with file paths."""
    d = Path(build_dir)
    lst = json.loads((d / "listing.json").read_text())
    hooks = hooks or (random.Random(seed).sample(KIDS_HOOKS, 2) if lst.get("ages") else ADULT_HOOKS[:2])
    out = []
    for hi, hook in enumerate(hooks):
        for ratio in ratios:
            scenes, sd = build_scenes(d, hook, ratio, seed + hi, cta_where)
            total = sum(s["dur"] for s in scenes) + (3.0 if ai_clip else 0)
            music = synth_music(sd / "music.wav", total + 0.5, seed=seed + hi)
            name = f"ad_{ratio.replace(':', 'x')}_{hi + 1}.mp4"
            mp4 = None
            err = None
            try:
                mp4 = render(scenes, d / name, ratio, music, ai_clip)
            except Exception as e:
                err = str(e)[:500]
            out.append({"hook": hook, "ratio": ratio, "file": name if mp4 else None, "scenes_dir": sd.name,
                        "seconds": round(total, 1), "status": "ready" if mp4 else ("needs_ffmpeg" if not ffmpeg_path() else "failed"),
                        "error": err})
    meta = d / "videos.json"
    prev = json.loads(meta.read_text()) if meta.exists() else []
    meta.write_text(json.dumps(prev + out, indent=2))
    return out
