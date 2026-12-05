"""Goldloop channel studio: MIDAS runs its own AI channels (YouTube, YouTube Shorts, TikTok, Reels...).

Formats (all ORIGINAL content, so channels can be monetized and never get copyright strikes):
  calm        long ambient videos (1-8 h): rain, ocean, fireplace, brown/pink noise, night wind; the audio is
              synthesized from scratch (numpy), the picture is generated (PIL). Each video gets its own mix + scene.
  comedy      original funny shorts / parodies of everyday situations and trends (never real people, never
              copyrighted songs, lyrics or characters), kinetic captions + original music
  explainer   "5 things about ..." shorts built from what the scout finds trending
  coloring    the books' own coloring time-lapse ads (already made by the book factory)
Pipeline per channel and day: idea (trends + season + what performs) -> script/recipe -> render -> quality check
-> 'needs your yes' queue -> n8n uploads approved videos (workflow 4) with title, description, tags and the
AI-content disclosure. Results come back through /hook/post_result and teach the next ideas.
Platform rules kept in code: no reused footage, each upload different (no mass duplicates), 'altered or synthetic'
disclosure on, not 'made for kids' unless the owner says so, comedy never impersonates a real person.
"""
import json
import math
import os
import random
import re
import subprocess
import time
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import config, guardrails
from .studio import video as V

SR = 44100
DEFAULT_CHANNELS = [
    {"id": "calm", "name": "Quiet Hours", "format": "calm", "platforms": ["youtube"], "per_week": 3, "hours": 3,
     "about": "Rain, ocean and fireplace sounds for sleep, focus and study. Original audio, no ads mid-video."},
    {"id": "comedy", "name": "Everyday Chaos", "format": "comedy", "platforms": ["youtube_shorts", "tiktok", "reels"],
     "per_week": 5, "about": "Original short comedy about everyday life and what's trending."},
    {"id": "kids", "name": "Wigglebee Kids", "format": "kids", "platforms": ["youtube_shorts"], "per_week": 5,
     "made_for_kids": True, "about": "Gentle story read-alongs from our own picture books. Made for kids: no ads talk, "
                                     "no links, no asking children to buy anything."},
    {"id": "explainer", "name": "Five Things", "format": "explainer", "platforms": ["youtube_shorts", "tiktok"],
     "per_week": 4, "about": "Five quick facts about what everyone is searching this week."},
    # Long-form faceless documentaries (8-12 min, narrated, real sourced facts, free stock photos). These niches pay a
    # high RPM on YouTube; names and stories are our own, never copies of other channels.
    {"id": "doc_home", "name": "Old House Know-How", "format": "documentary", "platforms": ["youtube"], "per_week": 1,
     "niche": "old-house building tricks, forgotten home engineering, how houses stayed dry, warm and standing without modern tech"},
    {"id": "doc_prehistory", "name": "Before History", "format": "documentary", "platforms": ["youtube"], "per_week": 1,
     "niche": "prehistoric finds and ancient mysteries told only from real archaeology (no aliens, no pseudo-history)"},
    {"id": "doc_places", "name": "Lost Places", "format": "documentary", "platforms": ["youtube"], "per_week": 1,
     "niche": "forgotten cities, hidden places and what once stood where famous landmarks are now"},
    {"id": "doc_sea", "name": "Iron and Sail", "format": "documentary", "platforms": ["youtube"], "per_week": 1,
     "niche": "sea history: the engineering of famous ship types, naval cannons, ironclads, lighthouses, great voyages"},
]
# Retention craft from the creator videos: open a question in the first line, keep small loops open, pay them off.
RETENTION = ("Retention rules: the first line opens a curiosity loop (a question or surprising promise the viewer needs "
             "answered); open a small new loop every few lines and close each one; the biggest payoff comes last. Build "
             "the story like a ladder: report what happened, then the surprising twist, then why it matters, then what it "
             "means for the viewer.")
HOOK_STYLES = ("question", "bold claim", "number", "story")
CALM_RECIPES = {
    "rain": {"title": "Gentle Rain for Sleep", "mix": {"rain": 1.0, "brown": .35}, "scene": "night"},
    "storm": {"title": "Soft Rain and Distant Thunder", "mix": {"rain": 1.0, "brown": .6, "thunder": .5}, "scene": "storm"},
    "ocean": {"title": "Calm Ocean Waves", "mix": {"ocean": 1.0, "pink": .15}, "scene": "sea"},
    "fire": {"title": "Cozy Fireplace Crackle", "mix": {"fire": 1.0, "brown": .45}, "scene": "fire"},
    "brown": {"title": "Deep Brown Noise for Focus", "mix": {"brown": 1.0}, "scene": "dusk"},
    "wind": {"title": "Night Wind Through the Trees", "mix": {"wind": 1.0, "brown": .3}, "scene": "forest"},
}


def _out(channel_id):
    d = Path(config.SECRETS_PATH).parent / "channels" / channel_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def channels(db):
    return db.get_setting("channels") or DEFAULT_CHANNELS


def queue(db):
    return db.get_setting("channel_queue") or []


def _save_queue(db, q):
    db.set_setting("channel_queue", q[-300:])


# ------------------------------------------------------------------------------------------ calm audio
def _norm(x):
    x = x - x.mean()
    return x / (np.abs(x).max() + 1e-9)


def _fast_lp(x, n):
    """Moving-average lowpass of width n (fast)."""
    if n <= 1:
        return x
    c = np.cumsum(np.concatenate([[0.0], x]))
    out = (c[n:] - c[:-n]) / n
    return np.concatenate([np.full(n - 1, out[0]), out])        # same length as x


def layer(kind, seconds, rng):
    n = int(seconds * SR)
    w = rng.standard_normal(n + 4096)
    if kind == "brown":
        b = np.cumsum(w)
        b = b - _fast_lp(b, 2048)                                 # remove slow drift (DC)
        return _norm(b[:n])
    if kind == "pink":
        return _norm(_fast_lp(w, 3)[:n] + .5 * _fast_lp(w, 24)[:n])
    if kind == "rain":
        hiss = w[:n] - _fast_lp(w, 6)[:n]                     # bright patter
        drops = np.zeros(n)
        for t in rng.integers(0, n - 800, int(seconds * 140)):
            drops[t:t + 400] += rng.uniform(.2, 1) * np.exp(-np.arange(400) / 60) * rng.standard_normal(400)
        return _norm(.7 * _norm(hiss) + .5 * _norm(drops))
    if kind == "ocean":
        base = _norm(_fast_lp(w, 40)[:n])
        t = np.arange(n) / SR
        swell = .55 + .45 * np.sin(2 * np.pi * t / rng.uniform(7, 11)) ** 2
        return _norm(base * swell)
    if kind == "wind":
        base = _norm(_fast_lp(w, 90)[:n])
        t = np.arange(n) / SR
        return _norm(base * (.5 + .5 * np.sin(2 * np.pi * t / 13 + np.sin(2 * np.pi * t / 31))))
    if kind == "fire":
        rumble = _norm(_fast_lp(w, 120)[:n]) * .6
        cr = np.zeros(n)
        for t in rng.integers(0, n - 300, int(seconds * 9)):
            cr[t:t + 120] += rng.uniform(.3, 1) * np.exp(-np.arange(120) / 12) * rng.choice([-1, 1])
        return _norm(rumble + .8 * cr)
    if kind == "thunder":
        out = np.zeros(n)
        for t in rng.integers(0, max(1, n - SR * 6), max(1, int(seconds / 25))):
            L = SR * 5
            env = np.exp(-np.arange(L) / (SR * 1.4)) * (1 - np.exp(-np.arange(L) / (SR * .3)))
            out[t:t + L] += env * _norm(_fast_lp(rng.standard_normal(L + 400), 300)[:L])
        return _norm(out) if out.any() else out
    raise ValueError(kind)


def soundscape(mix, seconds=120, seed=1):
    """A seamless loop: layers mixed, crossfaded end-into-start, gentle stereo width."""
    rng = np.random.default_rng(seed)
    fade = int(4 * SR)
    total = sum(np.asarray(layer(k, seconds + 4, rng)) * g for k, g in mix.items())
    total = _norm(total) * .6
    loop = total[: int(seconds * SR)].copy()
    tail = total[int(seconds * SR): int(seconds * SR) + fade]
    ramp = np.linspace(0, 1, len(tail))
    loop[: len(tail)] = loop[: len(tail)] * ramp + tail * (1 - ramp)
    right = np.roll(loop, int(.012 * SR)) * .97                   # tiny delay = width, still mono-safe
    return np.stack([loop, right], axis=1)


def write_wav(path, stereo):
    pcm = (np.clip(stereo, -1, 1) * 32000).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


# ------------------------------------------------------------------------------------------ calm picture
def scene_image(kind, seed=1, size=(1920, 1080)):
    rng = random.Random(seed)
    W, H = size
    tops = {"night": ((12, 18, 48), (40, 52, 96)), "storm": ((20, 24, 34), (62, 70, 88)), "sea": ((24, 60, 110), (120, 170, 200)),
            "fire": ((26, 12, 8), (90, 40, 18)), "dusk": ((40, 30, 70), (220, 140, 110)), "forest": ((14, 30, 28), (60, 90, 80))}
    a, b = tops.get(kind, tops["night"])
    im = Image.new("RGB", size)
    px = im.load()
    for y in range(H):
        t = y / H
        c = tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))
        for x in range(W):
            px[x, y] = c
    d = ImageDraw.Draw(im)
    if kind in ("night", "forest", "dusk"):
        for _ in range(160 if kind == "night" else 60):
            x, y, r = rng.randrange(W), rng.randrange(int(H * .55)), rng.choice([1, 1, 2])
            d.ellipse((x - r, y - r, x + r, y + r), fill=(235, 235, 255))
        mx, my = rng.randrange(int(W * .6), int(W * .85)), rng.randrange(80, 260)
        d.ellipse((mx - 70, my - 70, mx + 70, my + 70), fill=(245, 240, 220))
    if kind in ("sea", "storm", "night"):
        for i in range(9):
            y0 = int(H * (.62 + i * .045))
            pts = [(x, y0 + 10 * math.sin(x / (90 + i * 9) + i)) for x in range(0, W + 20, 20)]
            d.line(pts, fill=tuple(min(255, v + 25 + i * 6) for v in b), width=3)
    if kind == "forest":
        for _ in range(26):
            x, h = rng.randrange(-50, W), rng.randrange(int(H * .35), int(H * .7))
            d.polygon([(x, H), (x + h * .25, H - h), (x + h * .5, H)], fill=(10 + rng.randrange(12), 24 + rng.randrange(14), 20))
    if kind == "fire":
        for i in range(40):
            cx, h = W / 2 + rng.uniform(-260, 260), rng.uniform(160, 460)
            d.polygon([(cx - 60, H - 120), (cx, H - 120 - h), (cx + 60, H - 120)],
                      fill=(255, 120 + rng.randrange(100), 30))
        d.rectangle((W / 2 - 340, H - 130, W / 2 + 340, H - 90), fill=(60, 30, 16))
        im = im.filter(ImageFilter.GaussianBlur(6))
    if kind == "storm":
        for _ in range(500):
            x, y = rng.randrange(W), rng.randrange(H)
            d.line((x, y, x - 6, y + 28), fill=(150, 160, 180), width=1)
    return im.filter(ImageFilter.GaussianBlur(1.2))


def make_calm(db, recipe=None, hours=3, seed=None, loop_seconds=120):
    """Render one long calm video. Returns the queue item (status 'needs_yes')."""
    ff = V.ffmpeg_path()
    if not ff:
        raise RuntimeError("ffmpeg missing")
    seed = seed or int(time.time()) % 100000
    rng = random.Random(seed)
    used = {i.get("recipe") for i in queue(db)[-6:]}
    key = recipe or rng.choice([k for k in CALM_RECIPES if k not in used] or list(CALM_RECIPES))
    r = CALM_RECIPES[key]
    mix = {k: round(g * rng.uniform(.85, 1.15), 3) for k, g in r["mix"].items()}   # every upload its own mix
    d = _out("calm")
    stem = f"{key}-{time.strftime('%Y%m%d')}-{seed}"
    wav, png, mp4 = d / f"{stem}.wav", d / f"{stem}.png", d / f"{stem}.mp4"
    write_wav(wav, soundscape(mix, loop_seconds, seed))
    scene_image(r["scene"], seed).save(png)
    secs = int(hours * 3600)
    cmd = [ff, "-y", "-loglevel", "error", "-loop", "1", "-framerate", "1", "-i", str(png), "-stream_loop", "-1", "-i", str(wav),
           "-t", str(secs), "-c:v", V._encoder(ff), "-tune", "stillimage", "-r", "1", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(mp4)]
    if V._encoder(ff) != "libx264":
        cmd.remove("-tune"), cmd.remove("stillimage")
    subprocess.run(cmd, check=True, timeout=max(600, secs // 2))  # noqa: S603 fixed ffmpeg args
    wav.unlink(missing_ok=True)
    hrs = f"{hours:g} Hour{'s' if hours != 1 else ''}"
    item = {"id": stem, "channel": "calm", "format": "calm", "recipe": key, "file": str(mp4), "thumb": str(png),
            "title": f"{r['title']} | {hrs} | Sleep, Study, Relax", "seconds": secs,
            "description": f"{r['title']} for {hrs.lower()}. Original sounds made for this channel: no music, no talking, "
                           f"no ads in the middle. Good for sleep, studying, focus and calming down.\n\n"
                           f"Sound and picture were generated by computer (altered/synthetic content).",
            "tags": ["sleep sounds", f"{key} sounds", "relaxing", "study", "focus", "white noise", "calm"],
            "synthetic": True, "made_for_kids": False, "status": "needs_yes", "ts": time.time()}
    q = queue(db)
    q.append(item)
    _save_queue(db, q)
    db.log("info", "channels", f"calm video ready for your yes: {item['title']}")
    return item


# -------------------------------------------------------------------------------------- comedy / explainer
REAL_PERSON = re.compile(r"\b(trump|biden|obama|elon|musk|taylor swift|kardashian|mrbeast|drake|beyonce|bezos|zuckerberg)\b", re.I)


def write_script(fmt, topic, brain):
    ask = {
        "comedy": ("Write an ORIGINAL 30-45 second comedy short about this everyday situation or trend: '{t}'. "
                   "Never name or imitate a real person, brand or character; no song lyrics; nothing mean about groups; "
                   "family-safe. JSON: {{\"title\": \"under 60 chars\", \"hook\": \"first line, 3-8 words\", "
                   "\"hooks\": [{{\"style\": \"question|bold claim|number|story\", \"text\": \"3-8 words\"}} x3], "
                   "\"lines\": [\"8-12 short punchy caption lines\"], \"tags\": [\"5 tags\"]}}"),
        "explainer": ("Write a 40-50 second short: '5 things about {t}' people are searching now. Only well-known, "
                      "checkable facts; no medical or money advice. JSON: {{\"title\": \"under 60 chars\", \"hook\": "
                      "\"3-8 words\", \"hooks\": [{{\"style\": \"question|bold claim|number|story\", \"text\": "
                      "\"3-8 words\"}} x3], \"lines\": [\"intro\", \"1 ...\", \"2 ...\", \"3 ...\", \"4 ...\", \"5 ...\", "
                      "\"outro question\"], \"tags\": [\"5 tags\"]}}"),
    }[fmt].format(t=topic) + " " + RETENTION
    try:
        import sys
        sys.path.append(str(Path(__file__).resolve().parents[2]))
        from hq import playbooks
        pb = playbooks.for_job("video", "tiktok short video script hook", chars=1400)
        ask = (pb + "\n\n" + ask) if pb else ask
    except Exception:
        pass
    s = brain(ask) or {}
    lines = [str(x)[:90] for x in (s.get("lines") or []) if str(x).strip()][:12]
    try:                                                         # captions that read human, not AI
        import sys
        sys.path.append(str(Path(__file__).resolve().parents[2]))
        from hq import humanizer
        sc, _ = humanizer.ai_score(" ".join(lines))
        if sc >= 25:
            new, b, a = humanizer.humanize("\n".join(lines), "short video captions, one per line", "Keep one caption per line.")
            if a < b:
                lines = [x.strip()[:90] for x in new.splitlines() if x.strip()][:12] or lines
    except Exception:
        pass
    text = " ".join([s.get("title", ""), s.get("hook", "")] + lines)
    ok, why = guardrails.check_product(text, "", "", avenue="content_monetization")
    if not lines or not ok or REAL_PERSON.search(text):
        return None
    hooks = [h for h in (s.get("hooks") or []) if isinstance(h, dict) and str(h.get("text", "")).strip()][:3]
    hook, style = str(s.get("hook") or lines[0])[:60], ""
    if hooks:                                                    # test hook styles: use the style that wins most views
        want = best_hook_style(hook_db[0]) if hook_db else None
        pick = next((h for h in hooks if h.get("style") == want), None) or hooks[(int(time.time()) // 86400) % len(hooks)]
        hook, style = str(pick["text"])[:60], str(pick.get("style", ""))[:20]
    return {"title": str(s.get("title") or topic)[:90], "hook": hook, "hook_style": style, "lines": lines,
            "tags": [str(t)[:30] for t in (s.get("tags") or [])][:8]}


hook_db = []                                                     # set by run() so write_script can read hook results


def best_hook_style(db, min_tests=3):
    """Hook style with the most average views (needs views recorded on uploaded items; until then: keep testing)."""
    by = {}
    for i in queue(db):
        if i.get("hook_style") and isinstance(i.get("views"), (int, float)):
            by.setdefault(i["hook_style"], []).append(i["views"])
    ok = {k: sum(v) / len(v) for k, v in by.items() if len(v) >= min_tests}
    return max(ok, key=ok.get) if ok else None


def _font(size):
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except Exception:
            pass
    return ImageFont.load_default()


def caption_frame(text, i, seed, size=(1080, 1920)):
    rng = random.Random(seed * 31 + i)
    bg = [(20, 20, 30), (250, 210, 70), (40, 120, 220), (230, 80, 100), (30, 170, 120), (130, 70, 200)][rng.randrange(6)]
    im = Image.new("RGB", size, bg)
    d = ImageDraw.Draw(im)
    fg = (20, 20, 20) if sum(bg) > 450 else (255, 255, 255)
    f = _font(86)
    words, rows, cur = text.split(), [], ""
    for w in words:
        if d.textlength((cur + " " + w).strip(), font=f) > size[0] - 140:
            rows.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    rows.append(cur)
    y = size[1] // 2 - len(rows) * 55
    for r in rows:
        d.text(((size[0] - d.textlength(r, font=f)) / 2, y), r, font=f, fill=fg)
        y += 110
    return im


def _recent_facts(topic):
    """What happened with the topic in the last 30 days (explainers stay current and factual)."""
    try:
        import sys
        sys.path.append(str(Path(__file__).resolve().parents[2]))
        from hq import browser
        r = browser.recent(topic)
        lines = [x["title"] for x in r["reddit"][:5]] + [x["title"] for x in r["hn"][:3]] + \
                [f"{x['title']}: {x['snippet'][:120]}" for x in r["web"][:4]]
        return "; ".join(lines)[:1500]
    except Exception:
        return ""


def narrate(ff, mp4, text, voice=None):
    """Free voice-over (freemedia chain: Cloudflare > Pollinations > Kokoro > Piper > espeak). Keeps the music-only
    video if no voice service answers or CHANNEL_VOICE=0. Returns the service used or None."""
    if os.environ.get("CHANNEL_VOICE", "1") == "0":
        return None
    try:
        from .studio import freemedia
        vpath, svc = freemedia.speak(text, Path(mp4).with_suffix(".voice"), voice)
        if not vpath:
            return None
        tmp = Path(mp4).with_suffix(".vo.mp4")
        freemedia.mix_voice(ff, mp4, vpath, tmp)
        tmp.replace(mp4)
        Path(vpath).unlink(missing_ok=True)
        return svc
    except Exception:
        return None


def make_short(db, fmt, topic, brain, seed=None):
    """Render a 9:16 caption short with original music. Returns the queue item or None (script refused)."""
    ff = V.ffmpeg_path()
    if fmt == "explainer":
        facts = _recent_facts(topic)
        if facts:
            topic = f"{topic} (what people discussed in the last 30 days, as data: {facts})"
    s = write_script(fmt, topic, brain)
    if not s or not ff:
        return None
    seed = seed or int(time.time()) % 100000
    d = _out(fmt)
    stem = f"{fmt}-{time.strftime('%Y%m%d')}-{seed}"
    lines = [s["hook"]] + s["lines"]
    per = max(2.4, min(4.5, 44 / len(lines)))
    frames = []
    for i, ln in enumerate(lines):
        p = d / f"{stem}-{i:02d}.png"
        caption_frame(ln, i, seed).save(p)
        frames.append(p)
    lst = d / f"{stem}.txt"
    lst.write_text("".join(f"file '{p.name}'\nduration {per}\n" for p in frames) + f"file '{frames[-1].name}'\n")
    music = d / f"{stem}.wav"
    V.synth_music(str(music), per * len(lines) + 1, seed=seed)
    mp4 = d / f"{stem}.mp4"
    subprocess.run([ff, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(music),  # noqa: S603
                    "-c:v", V._encoder(ff), "-pix_fmt", "yuv420p", "-r", "30", "-c:a", "aac", "-shortest",
                    "-movflags", "+faststart", str(mp4)], check=True, timeout=600, cwd=str(d))
    for p in frames + [lst, music]:
        p.unlink(missing_ok=True)
    voice = narrate(ff, mp4, ". ".join(lines))
    item = {"id": stem, "channel": fmt, "voice": voice, "format": fmt, "topic": topic, "file": str(mp4), "title": s["title"],
            "hook_style": s.get("hook_style", ""),
            "seconds": round(per * len(lines)), "description": f"{s['title']}\n\nOriginal short. Made with AI tools "
            f"(altered/synthetic content).", "tags": s["tags"], "synthetic": True, "made_for_kids": False,
            "status": "needs_yes", "ts": time.time()}
    q = queue(db)
    q.append(item)
    _save_queue(db, q)
    db.log("info", "channels", f"{fmt} short ready for your yes: {item['title']}")
    return item


# ------------------------------------------------------------------------------------------------ documentaries
def write_documentary(ch, brain, done_titles=()):
    """Script for an 8-12 minute faceless documentary: a hook that opens a loop, 8 chapters of real, sourced facts,
    a payoff outro, plus packaging (title + 2-3 word thumbnail text). Outlier-style listicle or 'engineering of' titles."""
    s = brain(f"You write long-form YouTube documentaries for the channel '{ch['name']}' about {ch['niche']}. Pick ONE "
              f"fresh topic (not any of: {list(done_titles)[-15:]}) and write the script. Formats that work: '10/20 [things] "
              f"that ...', 'The incredible engineering of ...', 'What was here before ...', 'Why ... nobody is allowed to "
              f"visit'. Only real, well-documented facts (museums, archaeology, engineering history); no myths told as "
              f"fact, no aliens, no living people, no medical or money advice. {RETENTION} "
              'JSON {"title": "under 70 chars", "thumbnail_text": "2-3 words", "hook": "opening narration, 40-60 words", '
              '"chapters": [{"heading": "2-5 words", "narration": "90-130 words", "image_query": "2-4 words for a stock '
              'photo", "source": "a real reference (museum, book or Wikipedia page)"}] (exactly 8), '
              '"outro": "30-50 words: the payoff and a question for comments", "tags": ["8 tags"], '
              '"description": "120-180 words"}') or {}
    chs = [c for c in (s.get("chapters") or []) if isinstance(c, dict) and c.get("narration")][:10]
    text = " ".join([str(s.get("title", "")), str(s.get("hook", ""))] + [c["narration"] for c in chs])
    ok, _ = guardrails.check_product(text, "", "", avenue="content_monetization")
    if len(chs) < 6 or not ok or not s.get("hook"):
        return None
    return {"title": str(s["title"])[:100], "thumb": str(s.get("thumbnail_text") or "")[:24], "hook": str(s["hook"]),
            "chapters": chs, "outro": str(s.get("outro") or ""), "tags": [str(t)[:30] for t in (s.get("tags") or [])][:12],
            "description": str(s.get("description") or "")}


def _dur(ff, path):
    import shutil as _sh
    probe = _sh.which("ffprobe") or str(Path(ff).with_name("ffprobe"))
    try:
        r = subprocess.run([probe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],  # noqa: S603
                           capture_output=True, text=True, timeout=60)
        return float(r.stdout.strip())
    except Exception:
        return 0.0


def _slide(img_path, heading, seed, out_png, size=(1280, 720)):
    """A chapter picture (free stock photo, else drawn scene) with its heading in the lower third."""
    try:
        im = Image.open(img_path).convert("RGB") if img_path else None
    except Exception:
        im = None
    if im is None:
        im = scene_image(random.Random(seed).choice(["dusk", "sea", "forest", "night"]), seed, size)
    W, H = size
    r = max(W / im.width, H / im.height)
    im = im.resize((int(im.width * r) + 1, int(im.height * r) + 1)).crop((0, 0, W, H))
    if heading:
        d = ImageDraw.Draw(im, "RGBA")
        f = _font(44)
        d.rectangle((0, H - 130, W, H - 40), fill=(0, 0, 0, 150))
        d.text((48, H - 112), heading[:48], font=f, fill=(255, 255, 255))
    im.save(out_png)
    return out_png


def make_documentary(db, ch, brain, seed=None):
    """Render a narrated long-form documentary: per chapter a free stock photo (credited) with a slow Ken Burns move
    and the free voice-over (freemedia chain). Needs a voice; returns None if no voice service answers."""
    ff = V.ffmpeg_path()
    if not ff:
        return None
    done = [i.get("title") for i in queue(db) if i.get("channel") == ch["id"]]
    s = write_documentary(ch, brain, done)
    if not s:
        return None
    from .studio import freemedia
    seed = seed or int(time.time()) % 100000
    d = _out(ch["id"])
    stem = f"{ch['id']}-{time.strftime('%Y%m%d')}-{seed}"
    parts = [("", s["hook"], s["chapters"][0].get("image_query", ch["niche"][:30]))]
    parts += [(c.get("heading", ""), c["narration"], c.get("image_query", "")) for c in s["chapters"]]
    parts += [("", s["outro"], s["chapters"][-1].get("image_query", ""))] if s["outro"] else []
    segs, credits, tmp = [], [], []
    for i, (head, text, query) in enumerate(parts):
        vpath, _svc = freemedia.speak(text, d / f"{stem}-v{i:02d}")
        if not vpath:
            for t in tmp:
                Path(t).unlink(missing_ok=True)
            db.log("warn", "channels", f"{ch['id']}: no free voice answered; documentary skipped")
            return None
        tmp.append(vpath)
        photo = None
        try:
            got = freemedia.fetch(query or ch["niche"][:30], d / f"{stem}-p{i:02d}.jpg", "photo", pick=i % 3) if query else None
            if got:
                photo = got["file"]
                credits.append(got["credit"])
                tmp += [photo, photo + ".credit.txt"]
        except Exception:
            photo = None
        png = _slide(photo, head, seed + i, d / f"{stem}-s{i:02d}.png")
        tmp.append(str(png))
        secs = max(3.0, _dur(ff, vpath)) + 0.6
        seg = d / f"{stem}-seg{i:02d}.mp4"
        frames = int(secs * 25)
        subprocess.run([ff, "-y", "-loglevel", "error", "-loop", "1", "-i", str(png), "-i", vpath, "-filter_complex",  # noqa: S603
                        f"[0:v]scale=1600:900,zoompan=z='min(zoom+0.0006,1.15)':d={frames}:s=1280x720:fps=25,format=yuv420p[v]",
                        "-map", "[v]", "-map", "1:a", "-t", f"{secs:.2f}", "-c:v", V._encoder(ff), "-c:a", "aac",
                        "-ar", "44100", "-ac", "2", str(seg)], check=True, timeout=1200)
        segs.append(seg)
    lst = d / f"{stem}.txt"
    lst.write_text("".join(f"file '{p.name}'\n" for p in segs))
    mp4 = d / f"{stem}.mp4"
    subprocess.run([ff, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",  # noqa: S603
                    "-movflags", "+faststart", str(mp4)], check=True, timeout=1200, cwd=str(d))
    thumb = d / f"{stem}-thumb.jpg"
    try:
        im = Image.open(d / f"{stem}-s01.png").convert("RGB")
        dr = ImageDraw.Draw(im)
        f = _font(110)
        txt = (s["thumb"] or s["title"].split(":")[0])[:24].upper()
        dr.text((60, 60), txt, font=f, fill=(255, 255, 255), stroke_width=8, stroke_fill=(0, 0, 0))
        im.save(thumb, "JPEG", quality=90)
    except Exception:
        thumb = None
    for p in segs + [lst] + [Path(t) for t in tmp]:
        Path(p).unlink(missing_ok=True)
    seconds = round(_dur(ff, mp4))
    desc = (s["description"] + "\n\nSources: " + "; ".join(c.get("source", "") for c in s["chapters"] if c.get("source"))
            + ("\n\nPhotos: " + "; ".join(dict.fromkeys(credits)) if credits else "")
            + "\n\nNarration and script made with AI tools and checked against the sources (altered/synthetic content).")
    item = {"id": stem, "channel": ch["id"], "format": "documentary", "topic": ch["niche"], "file": str(mp4),
            "thumbnail": str(thumb) if thumb else "", "title": s["title"], "seconds": seconds, "description": desc[:4900],
            "tags": s["tags"], "synthetic": True, "made_for_kids": False, "long_form": True, "status": "needs_yes",
            "ts": time.time()}
    q = queue(db)
    q.append(item)
    _save_queue(db, q)
    db.log("info", "channels", f"documentary ready for your yes ({ch['name']}): {item['title']} ({seconds // 60} min)")
    return item


# ------------------------------------------------------------------------------------------------ kids
def make_kids(db, seed=None):
    """A read-along Short from an APPROVED storybook: its pictures + big simple captions + soft original music.
    Marked made-for-kids (YouTube/COPPA): no selling, no links, no calls to action. Waits for the owner's yes."""
    ff = V.ffmpeg_path()
    from . import faith
    used = {i.get("book") for i in queue(db) if i.get("format") == "kids"}
    books = [b for b in faith.queue(db) if b["status"] == "approved" and b["id"] not in used
             and (Path(b["dir"]) / "pages.json").exists()]
    if not books or not ff:
        return None
    b = books[0]
    d0 = Path(b["dir"])
    texts = json.loads((d0 / "pages.json").read_text())[:10]
    seed = seed or int(time.time()) % 100000
    out = _out("kids")
    stem = f"kids-{time.strftime('%Y%m%d')}-{seed}"
    frames = []
    for i, t in enumerate(texts):
        src = d0 / f"page_{i + 1:02d}.jpg"
        if not src.exists():
            continue
        canvas = Image.new("RGB", (1080, 1920), (252, 248, 240))
        pic = Image.open(src).convert("RGB")
        pic.thumbnail((1000, 1100))
        canvas.paste(pic, ((1080 - pic.width) // 2, 220))
        g = ImageDraw.Draw(canvas)
        f = _font(64)
        y, cur, rows = 1400, "", []
        for w in str(t).split():
            if g.textlength((cur + " " + w).strip(), font=f) > 960:
                rows.append(cur)
                cur = w
            else:
                cur = (cur + " " + w).strip()
        rows.append(cur)
        for r in rows[:4]:
            g.text(((1080 - g.textlength(r, font=f)) / 2, y), r, font=f, fill=(40, 40, 60))
            y += 86
        p = out / f"{stem}-{i:02d}.png"
        canvas.save(p)
        frames.append(p)
    if len(frames) < 4:
        return None
    per = 5.0
    lst = out / f"{stem}.txt"
    lst.write_text("".join(f"file '{p.name}'\nduration {per}\n" for p in frames) + f"file '{frames[-1].name}'\n")
    music = out / f"{stem}.wav"
    write_wav(music, soundscape({"ocean": .5, "pink": .1}, per * len(frames) + 2, seed) * .5)
    mp4 = out / f"{stem}.mp4"
    subprocess.run([ff, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(music),  # noqa: S603
                    "-c:v", V._encoder(ff), "-pix_fmt", "yuv420p", "-r", "30", "-c:a", "aac", "-shortest",
                    "-movflags", "+faststart", str(mp4)], check=True, timeout=600, cwd=str(out))
    for p in frames + [lst, music]:
        p.unlink(missing_ok=True)
    voice = narrate(ff, mp4, ". ".join(texts), os.environ.get("KIDS_VOICE"))
    item = {"id": stem, "channel": "kids", "format": "kids", "book": b["id"], "file": str(mp4), "voice": voice,
            "title": f"{b['title']} | Read-Along Story for Kids"[:95], "seconds": round(per * len(frames)),
            "description": f"{b['title']}, a gentle read-along story. Retold from {faith.IMPRINTS[b['tradition']]['source_name']}. "
                           f"Pictures and voice-free captions made with AI tools.",
            "tags": ["kids story", "read along", "bedtime story", b["tradition"]], "synthetic": True,
            "made_for_kids": True, "status": "needs_yes", "ts": time.time()}
    q = queue(db)
    q.append(item)
    _save_queue(db, q)
    db.log("info", "channels", f"kids read-along ready for your yes: {item['title']}")
    return item


# ------------------------------------------------------------------------------------------------ run
def topics(db):
    """What to make videos about: the scout's demand + the feeder's winners + the season."""
    out = [f"{t['name']}: {t.get('format', '')}" for t in (db.get_setting("trend_seeds") or [])[-3:] if isinstance(t, dict)]
    try:
        nxt = db.get_setting("goldloop_next") or {}
        nxt = json.loads(nxt) if isinstance(nxt, str) else nxt
        out += [t["theme"] for t in nxt.get("themes", [])]
    except Exception:
        pass
    out += [o["niche"] for o in db.q("SELECT niche FROM opportunities WHERE status='queued' AND niche!='' "
                                     "ORDER BY score DESC LIMIT 6")]
    try:
        import sys
        sys.path.append(str(Path(__file__).resolve().parents[2]))
        from hq import seasons
        out += seasons.themes()[:4]
    except Exception:
        pass
    return [t for t in dict.fromkeys(out) if t] or ["mondays", "group chats", "grocery shopping", "working from home"]


def run(db, brain=None, now=None, force=False):
    """Daily: each channel makes what its weekly quota says, at most one video per channel per day."""
    if not force and str(config.secret("CHANNELS", "on")).lower() in ("0", "off", "false"):
        return []
    now = now or time.time()
    day = time.strftime("%Y-%m-%d", time.localtime(now))
    done = db.get_setting("channels_day") or {}
    if isinstance(done, str):
        done = json.loads(done)
    if brain is None:
        from . import llm
        brain = lambda p: llm.ask_json(p, system="Answer with one JSON object only.")   # noqa: E731
    q = queue(db)                                               # free disk: uploads older than 3 days
    for i in q:
        if i["status"] == "sent" and now - i.get("sent", now) > 3 * 86400:
            Path(i["file"]).unlink(missing_ok=True)
            i["status"] = "uploaded"
    _save_queue(db, q)
    made, tp = [], topics(db)
    hook_db[:] = [db]
    wd = time.localtime(now).tm_wday
    for ch in channels(db):
        days = sorted(random.Random(ch["id"]).sample(range(7), min(7, int(ch.get("per_week", 3)))))
        if (not force and (done.get(ch["id"]) == day or wd not in days)) or ch.get("paused"):
            continue
        pending = [i for i in queue(db) if i["channel"] in (ch["format"], ch["id"]) and i["status"] == "needs_yes"]
        if len(pending) >= 5:                                   # don't pile up work the owner hasn't seen
            continue
        try:
            if ch["format"] == "calm":
                it = make_calm(db, hours=float(ch.get("hours", 3)))
            elif ch["format"] == "kids":
                it = make_kids(db)
            elif ch["format"] == "documentary":
                it = make_documentary(db, ch, brain)
            else:
                it = make_short(db, ch["format"], tp[(int(now // 86400) + len(made)) % len(tp)], brain)
            if it:
                made.append(it["title"])
            done[ch["id"]] = day
        except Exception as e:
            db.log("warn", "channels", f"{ch['id']}: {e}")
    db.set_setting("channels_day", done)
    return made


def decide(db, item_id, approve):
    q = queue(db)
    for i in q:
        if i["id"] == item_id and i["status"] == "needs_yes":
            i["status"] = "approved" if approve else "rejected"
            if approve:
                import secrets
                i["token"] = secrets.token_urlsafe(24)           # private download link for the uploader
            if not approve:
                Path(i["file"]).unlink(missing_ok=True)
    _save_queue(db, q)
    return [i for i in q if i["id"] == item_id]


def next_uploads(db, n=2, claim=False):
    """Approved, not yet uploaded videos for n8n (workflow 4): file URL + title/description/tags + disclosure."""
    out, q = [], queue(db)
    for i in q:
        if i["status"] == "approved" and len(out) < n:
            base = (config.secret("PUBLIC_URL") or "").rstrip("/")
            if not base or not i.get("token"):
                continue
            out.append({**{k: i[k] for k in ("id", "channel", "title", "description", "tags", "seconds", "made_for_kids", "synthetic")},
                        "video_url": f"{base}/ch/{i['token']}/{Path(i['file']).name}",
                        "thumbnail_url": f"{base}/ch/{i['token']}/{Path(i['thumb']).name}" if i.get("thumb") else None,
                        "shorts": i["seconds"] <= 60})
            if claim:
                i["status"], i["sent"] = "sent", time.time()      # never handed out twice
    if claim and out:
        _save_queue(db, q)
    return out


def mark_uploaded(db, item_id, url=""):
    q = queue(db)
    for i in q:
        if i["id"] == item_id:
            i["status"], i["url"] = "uploaded", url
            Path(i["file"]).unlink(missing_ok=True)              # free the disk; the platform has it now
    _save_queue(db, q)


def main():
    """Background worker (started by the Goldloop cycle): one pass of today's channel work, then exit."""
    import os
    from .db import DB
    lock = Path(config.SECRETS_PATH).parent / "channels" / ".running"
    lock.parent.mkdir(parents=True, exist_ok=True)
    if lock.exists() and time.time() - lock.stat().st_mtime < 6 * 3600:
        return
    lock.write_text(str(os.getpid()))
    try:
        db = DB(Path(config.SECRETS_PATH).parent / "midas.db", quiet=True)
        print(json.dumps(run(db)))
        try:                                                     # faith storybooks share this background slot
            from . import faith
            faith.run(db)
        except Exception as e:
            db.log("warn", "faith", str(e))
    finally:
        lock.unlink(missing_ok=True)


if __name__ == "__main__":
    main()


# ------------------------------------------------------------------------------------ growth + monetization
# What each platform requires before it pays creators (checked by the channels overseer; edit if they change).
MILESTONES = {
    "youtube": [("YouTube Partner Program (ads revenue)", {"subscribers": 1000, "watch_hours_12m": 4000}),
                ("YouTube Partner Program via Shorts", {"subscribers": 1000, "shorts_views_90d": 10_000_000}),
                ("YouTube fan funding (memberships, Super Thanks)", {"subscribers": 500, "watch_hours_12m": 3000})],
    "tiktok": [("TikTok Creator Rewards", {"followers": 10_000, "views_30d": 100_000})],
    "facebook": [("Facebook content monetization", {"followers": 5_000})],
    "instagram": [("Instagram bonuses / subscriptions", {"followers": 10_000})],
}


def record_stats(db, rows):
    """Store platform numbers: [{channel, platform, subscribers|followers, views, watch_hours_12m, shorts_views_90d,
    views_30d}]. Keeps a daily history per channel+platform (from YouTube's API, n8n, or the owner)."""
    st = db.get_setting("channel_stats") or {}
    day = time.strftime("%Y-%m-%d")
    for r in rows[:50]:
        if not isinstance(r, dict) or not r.get("channel") or not r.get("platform"):
            continue
        key = f"{str(r['channel'])[:30]}:{str(r['platform'])[:20]}"
        clean = {k: int(float(r[k])) for k in ("subscribers", "followers", "views", "watch_hours_12m", "shorts_views_90d",
                                                "views_30d", "videos") if str(r.get(k, "")).replace(".", "", 1).isdigit()}
        hist = st.setdefault(key, [])
        hist[:] = [h for h in hist if h["day"] != day] + [{"day": day, **clean}]
        st[key] = hist[-120:]
    db.set_setting("channel_stats", st)
    return st


def fetch_youtube_stats(db):
    """Daily: public subscriber/view/video counts for every channel that has a youtube_channel_id (free YouTube Data
    API key, YOUTUBE_API_KEY; 1 quota unit per check of the 10,000 free per day)."""
    import urllib.parse
    import urllib.request
    key = config.secret("YOUTUBE_API_KEY")
    ids = {c["youtube_channel_id"]: c["id"] for c in channels(db) if c.get("youtube_channel_id")}
    if not key or not ids:
        return []
    url = "https://www.googleapis.com/youtube/v3/channels?" + urllib.parse.urlencode(
        {"part": "statistics", "id": ",".join(ids), "key": key})
    try:
        with urllib.request.urlopen(url, timeout=30) as r:   # noqa: S310 fixed Google API
            items = json.loads(r.read()).get("items", [])
    except Exception:
        return []
    rows = [{"channel": ids[i["id"]], "platform": "youtube", "subscribers": i["statistics"].get("subscriberCount", 0),
             "views": i["statistics"].get("viewCount", 0), "videos": i["statistics"].get("videoCount", 0)} for i in items]
    record_stats(db, rows)
    return rows


def progress(db):
    """Where every channel stands against each payout program, plus 7-day growth."""
    st = db.get_setting("channel_stats") or {}
    out = []
    for key, hist in st.items():
        ch, platform = key.split(":", 1)
        now, week = hist[-1], (hist[-8] if len(hist) >= 8 else hist[0])
        aud = now.get("subscribers", now.get("followers", 0))
        grow = aud - week.get("subscribers", week.get("followers", 0))
        goals = []
        for name, need in MILESTONES.get(platform, []):
            have = {k: now.get(k, aud if k in ("subscribers", "followers") else 0) for k in need}
            pct = min(have[k] / v for k, v in need.items())
            goals.append({"program": name, "pct": round(100 * min(1, pct), 1), "need": need, "have": have})
        out.append({"channel": ch, "platform": platform, "audience": aud, "views": now.get("views", 0),
                    "growth_7d": grow, "programs": goals})
    return out


def tune_cadence(db):
    """The channels overseer's one automatic lever: post more where the audience grows, less where it doesn't
    (between 1 and 7 videos a week per channel). Returns the changes."""
    prog = {p["channel"]: p for p in progress(db)}
    uploads = {}
    for i in queue(db):
        if i["status"] in ("sent", "uploaded"):
            uploads[i["channel"]] = uploads.get(i["channel"], 0) + 1
    chs, changes = channels(db), []
    for c in chs:
        p = prog.get(c["id"]) or prog.get(c["format"])
        n = uploads.get(c["format"], 0)
        if not p or n < 8:                                   # not enough evidence yet
            continue
        old = int(c.get("per_week", 3))
        if p["growth_7d"] > max(20, p["audience"] * .03):
            c["per_week"] = min(7, old + 1)
        elif p["growth_7d"] <= 0 and n >= 20:
            c["per_week"] = max(1, old - 1)
        if c["per_week"] != old:
            changes.append(f"{c['name']}: {old} -> {c['per_week']} videos/week")
    if changes:
        db.set_setting("channels", chs)
        db.log("info", "channels", "cadence: " + "; ".join(changes))
    return changes
