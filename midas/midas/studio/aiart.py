"""Free AI coloring-page art.

Engines (first one available wins, all free to start):
  * pollinations  - Pollinations.ai, open-source, NO key needed (anonymous: ~1 image / 15 s, may watermark;
                    a free token from auth.pollinations.ai removes both -> setting POLLINATIONS_TOKEN)
  * huggingface   - Hugging Face Inference (free account token HF_TOKEN); model is a setting, e.g. an
                    open-source coloring-book FLUX LoRA ("renderartist/coloringbookflux", trigger c0l0ringb00k)
  * higgsfield    - Open Higgsfield / Muapi (already integrated, pay per use)

Every AI image goes through the same print pipeline before it may enter a book:
  1. prompt in the 'bold & easy' best-seller style for the target age (no brands, guardrail-checked)
  2. cleanup: grayscale -> pure black/white -> remove specks -> close tiny gaps -> fill tiny trapped
     spaces -> thicken lines for the age -> trim and fit to the page at 300 DPI (KDP minimum)
  3. the same colorability checker as hand-drawn pages (count + size of spaces for the age)
Pages that fail are regenerated with a new seed, then fall back to MIDAS's own procedural artist,
so a book never ships an unusable AI page.
"""
import io
import json
import os
import ssl
import time
import urllib.parse
import urllib.request
from pathlib import Path

from .. import config

_ctx = ssl.create_default_context()
UA = {"User-Agent": "MIDAS-Studio/1.0"}
DPI = 300
ART_W_IN, ART_H_IN = 7.6, 9.0        # art box inside the rounded frame (8.5 x 11 page)
_last_call = [0.0]

STYLE = {
    "toddler": "very simple bold and easy coloring page for toddlers, one big cute {s}, extra thick black outlines, "
               "huge simple shapes, almost no background, kawaii face with big eyes",
    "preschool": "bold and easy coloring page for preschool kids, cute kawaii {s}, thick clean black outlines, "
                 "large open spaces, simple background",
    "early": "cute coloring book page for kids, kawaii {s}, bold clean black outlines, simple cozy scene background",
    "older": "detailed but clean coloring book page for kids, cute {s}, clean black outlines, cozy scene with patterns",
}
NEG = "no shading, no gray, no color, no text, no letters, no signature, no watermark, white background, black and white line art"

# "trace" method: ask for a full-color picture (models draw these far better than line art), then trace it.
COLOR_STYLE = {
    "toddler": "cute children's picture book illustration, one big adorable {s}, flat bright colors, bold dark outlines, "
               "very simple shapes, plain light background, kawaii face with big shiny eyes",
    "preschool": "charming storybook illustration of {s} together with their friends, soft natural proportions, "
                 "flat bright colors with clear dark outlines, simple readable shapes, a full scene with big background "
                 "objects like trees, flowers, houses, clouds and toys",
    "early": "detailed storybook illustration of {s} with two or three friends, believable natural proportions and anatomy, "
             "gentle textures (fur, feathers, leaves, wood grain), clean dark outlines, a cozy scene with a clear "
             "foreground, middle ground and background packed with fun objects",
    "older": "richly detailed storybook illustration of {s} with a group of friends, realistic proportions and anatomy, "
             "visible textures (fur strands, feathers, scales, bark, wood grain, fabric folds), clean dark outlines, "
             "a busy scene with layered depth, every area filled with objects, furniture, plants and patterns",
}
# the art director: composition rules every source picture follows (so the tracer gets something worth tracing)
DIRECTION = ("centered composition, every character fully inside the picture with its whole body visible, nothing cropped "
             "at the edges, characters large and in front, the setting clearly readable, even soft daylight, "
             "clear separation between objects, high detail, sharp focus")
REALISM = {"toddler": "", "preschool": "", "early": "lifelike storybook realism, ", "older": "lifelike storybook realism, "}
COLOR_NEG = ("no text, no letters, no watermark, no signature, no photo, no heavy shadows, no blur, no cropped body parts, "
             "nothing cut off by the frame, no border, no extra limbs, no extra fingers, no deformed hands, no merged objects, "
             "no busy noise, no logos, no brand characters")

# caption words -> the setting the picture must show (the same story check the vector pages use)
SETTINGS = [
    (r"under the sea|underwater|swims|coral|reef|ocean floor", "deep under the sea among coral, seaweed, shells and bubbles"),
    (r"space|alien|planet|rocket|stars", "in outer space with planets, stars and a rocket"),
    (r"beach|sandcastle|seashell|boat|waves", "on a sunny beach with sand, waves and palm trees"),
    (r"snow|winter|sled", "in a snowy winter landscape with pine trees"),
    (r"castle|royal|princess|prince|king|queen", "in front of a fairytale castle with towers and flags"),
    (r"farm|barn|tractor", "on a farm with a red barn, fences and hay"),
    (r"forest|mushroom|woods|campfire", "in a friendly forest with mushrooms, ferns and big trees"),
    (r"garden|flower|snail", "in a blooming garden with flowers and a wooden fence"),
    (r"bed|bedtime|wakes|goodnight", "in a cozy bedroom with a bed, rug, toys and a window"),
    (r"party|birthday|present", "at a birthday party with balloons, a cake and presents"),
]


def setting_for(text):
    import re
    t = (text or "").lower()
    for pat, where in SETTINGS:
        if re.search(pat, t):
            return where
    return ""


def setting(k, default=None):
    return config.secret(k) or os.environ.get(k) or default


FORGE_CTX = {}      # db + catalog hashes for the forge pipeline during a build
_down = {}          # engine -> unix time until which it's considered down (circuit breaker)


def engines():
    now = time.time()
    out = []
    if setting("AIART_DISABLE_POLLINATIONS") != "1" and _down.get("pollinations", 0) < now:
        out.append("pollinations")
    if setting("HF_TOKEN") and _down.get("huggingface", 0) < now:
        out.append("huggingface")
    try:
        from . import higgsfield
        if higgsfield.available() and setting("AIART_ALLOW_PAID") == "1":   # paid engine only if you opt in
            out.append("higgsfield")
    except Exception:
        pass
    return out


def prompt_for(subject, age_profile="preschool", method="lineart"):
    from .. import guardrails
    ok, why = guardrails.check_product(subject, "parents", avenue="kdp_books")
    if not ok:
        raise ValueError(f"blocked subject: {why}")
    trig = setting("AIART_TRIGGER", "")
    if method == "trace":
        where = setting_for(subject)
        base = COLOR_STYLE.get(age_profile, COLOR_STYLE['preschool']).format(s=subject)
        return f"{REALISM.get(age_profile, '')}{base}{', ' + where if where else ''}, {DIRECTION}, {COLOR_NEG}"
    return f"{trig + ', ' if trig else ''}{STYLE.get(age_profile, STYLE['preschool']).format(s=subject)}, {NEG}"


def _get(url, headers=None, timeout=120, data=None):
    req = urllib.request.Request(url, data=data, headers={**UA, **(headers or {})}, method="POST" if data else "GET")
    with urllib.request.urlopen(req, timeout=timeout, context=_ctx) as r:
        return r.read(), r.headers.get("content-type", "")


def _pollinations(prompt, seed, w, h):
    tok = setting("POLLINATIONS_TOKEN")
    model = setting("POLLINATIONS_MODEL", "flux")
    q = {"width": w, "height": h, "seed": seed, "model": model, "nologo": "true", "enhance": "false", "safe": "true"}
    if tok:
        url = f"https://gen.pollinations.ai/image/{urllib.parse.quote(prompt)}?{urllib.parse.urlencode(q)}"
        data, ct = _get(url, {"Authorization": f"Bearer {tok}"})
    else:
        wait = 16 - (time.time() - _last_call[0])      # anonymous tier: about 1 request per 15 s
        if wait > 0:
            time.sleep(wait)
        url = f"https://image.pollinations.ai/prompt/{urllib.parse.quote(prompt)}?{urllib.parse.urlencode(q)}"
        data, ct = _get(url)
        _last_call[0] = time.time()
    if "image" not in ct:
        raise RuntimeError(f"pollinations returned {ct}: {data[:120]!r}")
    return data


def _huggingface(prompt, seed, w, h):
    model = setting("HF_MODEL", "black-forest-labs/FLUX.1-schnell")
    body = json.dumps({"inputs": prompt, "parameters": {"width": w, "height": h, "seed": seed}}).encode()
    data, ct = _get(f"https://router.huggingface.co/hf-inference/models/{model}",
                    {"Authorization": f"Bearer {setting('HF_TOKEN')}", "Content-Type": "application/json", "Accept": "image/png"},
                    data=body, timeout=180)
    if "image" not in ct:
        raise RuntimeError(f"huggingface returned {ct}: {data[:160]!r}")
    return data


def _higgsfield(prompt, seed, w, h, tmp):
    from . import higgsfield
    p = Path(tmp)
    higgsfield.line_art(prompt, p, w, h)
    return p.read_bytes()


def generate(prompt, seed=0, w=1024, h=1328, engine=None, tmp="/tmp/midas_ai.png"):
    """Raw image bytes from the first engine that works."""
    errs = []
    for e in ([engine] if engine else engines()):
        try:
            if e == "pollinations":
                return _pollinations(prompt, seed, w, h), e
            if e == "huggingface":
                return _huggingface(prompt, seed, w, h), e
            if e == "higgsfield":
                return _higgsfield(prompt, seed, w, h, tmp), e
        except Exception as ex:          # try the next free engine; unreachable engines rest for 30 min
            errs.append(f"{e}: {ex}")
            if any(w in str(ex).lower() for w in ("403", "429", "timed out", "connection", "unreachable", "name or service", "refused")):
                _down[e] = time.time() + 1800
    raise RuntimeError("; ".join(errs) or "no AI art engine available")


# --------------------------------------------------------------------------- print cleanup
def cleanup(raw, out_path, age_profile="preschool"):
    """Turn any AI image into print-ready coloring line art (pure black on white, 300 DPI JPEG)."""
    from PIL import Image, ImageFilter, ImageOps
    import numpy as np
    try:
        from scipy import ndimage
    except Exception:
        ndimage = None
    im = Image.open(io.BytesIO(raw)).convert("L")
    im = ImageOps.autocontrast(im, cutoff=1)
    W = int(ART_W_IN * DPI)
    scale = W / im.width
    im = im.resize((W, int(im.height * scale)), Image.LANCZOS)
    a = np.array(im) < 150                                  # True = ink
    px_in2 = 1 / DPI ** 2
    if ndimage is not None:
        lab, n = ndimage.label(a)                           # remove specks of ink (noise, watermark bits)
        if n:
            sizes = ndimage.sum(a, lab, range(1, n + 1))
            a &= ~np.isin(lab, np.where(sizes * px_in2 < 0.004)[0] + 1)
        lab, n = ndimage.label(a)                           # drop a border/frame the AI drew (MIDAS adds its own)
        H_, W_ = a.shape
        for sl_i, sl in enumerate(ndimage.find_objects(lab), 1):
            if sl and (sl[0].stop - sl[0].start) > .85 * H_ and (sl[1].stop - sl[1].start) > .85 * W_:
                comp = lab[sl] == sl_i
                if comp.sum() < .06 * H_ * W_ and not comp[comp.shape[0] // 3:2 * comp.shape[0] // 3,
                                                           comp.shape[1] // 3:2 * comp.shape[1] // 3].any():
                    a[sl] &= ~comp
        a = ndimage.binary_closing(a, iterations=2)         # close hairline gaps so spaces are really enclosed
        min_hole = {"toddler": .06, "preschool": .025, "early": .012, "older": .008}[age_profile]
        lab, n = ndimage.label(~a)                          # tiny trapped white spaces -> ink (too small to color)
        if n:
            sizes = ndimage.sum(~a, lab, range(1, n + 1))
            a |= np.isin(lab, np.where(sizes * px_in2 < min_hole)[0] + 1)
        grow = {"toddler": 5, "preschool": 3, "early": 2, "older": 1}[age_profile]
        a = ndimage.binary_dilation(a, iterations=grow)     # bold & easy line weight
    else:
        img = Image.fromarray((~a * 255).astype("uint8")).filter(ImageFilter.MedianFilter(5)).filter(ImageFilter.MinFilter(5))
        a = np.array(img) < 128
    ys, xs = np.where(a)                                    # trim to the drawing and fit the art box
    if len(xs) < 200:
        raise ValueError("blank image")
    pad = 30
    a = a[max(0, ys.min() - pad):ys.max() + pad, max(0, xs.min() - pad):xs.max() + pad]
    out = Image.fromarray(np.where(a, 0, 255).astype("uint8"))
    box_w, box_h = int(ART_W_IN * DPI), int(ART_H_IN * DPI)
    k = min(box_w / out.width, box_h / out.height)
    out = out.resize((max(1, int(out.width * k)), max(1, int(out.height * k))), Image.NEAREST)
    canvas = Image.new("L", (box_w, box_h), 255)
    canvas.paste(out, ((box_w - out.width) // 2, (box_h - out.height) // 2))
    canvas.convert("RGB").save(out_path, "JPEG", quality=95, dpi=(DPI, DPI))
    return out_path


def judge_image(path, age):
    """Same rules as hand-drawn pages: number and size of colorable spaces for this age."""
    from PIL import Image
    from . import quality
    from .draw import Raster
    im = Image.open(path).convert("RGB")
    W = 220
    im = im.resize((W, int(im.height * W / im.width)))
    im = im.point(lambda v: 255 if v > 128 else 0)
    r = Raster(im.width, im.height)
    r.px = bytearray(im.tobytes())
    in2 = (ART_W_IN * ART_H_IN) / (r.w * r.h)
    sizes, seen = [], 0
    white = bytes((255, 255, 255))
    for y in range(1, r.h - 1, 2):
        for x in range(1, r.w - 1, 2):
            i = (y * r.w + x) * 3
            if r.px[i:i + 3] != white:
                continue
            seen += 1
            n = r.flood(x, y, (seen % 250 + 3, (seen // 250) % 250 + 3, 7))
            sizes.append(n * in2)
    name, pr = quality.profile(age)
    tiny = [s for s in sizes if 0.012 < s < pr["min_area"]]
    lo, hi = pr["regions"]
    ok = len(tiny) <= pr["allowed"] and lo <= len(sizes) <= hi * 1.5
    return {"ok": ok, "tiny": len(tiny), "regions": len(sizes), "profile": name}


def page_from_image(img_path, caption):
    """A book page: the cleaned AI art inside MIDAS's rounded frame, caption underneath."""
    from .draw import Page
    from . import stories
    p = Page()
    w, h = ART_W_IN * 72, ART_H_IN * 72
    p.image(str(img_path), 306 - w / 2, 36 + (654 - h) / 2, w, h)
    stories.page_frame(p, caption)
    return p


def _is_line_art(raw):
    """True if the image is black-and-white line art (mostly white paper, almost no color)."""
    from PIL import Image
    import numpy as np
    a = np.asarray(Image.open(io.BytesIO(raw)).convert("RGB").resize((200, 260))).astype(int)
    sat = (a.max(2) - a.min(2)).mean()
    white = (a.min(2) > 225).mean()
    return sat < 12 and white > .55


def make_page(subject, caption, age, out_path, seed=0, tries=3, engine=None, log=None, method=None):
    """Generate -> clean (or trace) -> judge, up to `tries` seeds. Returns (Page, info) or (None, info).
    method 'trace' (default): full-color picture -> outlines of every color region, simplified for the age;
    the color original is kept next to the page (…_color.png) for covers and color guides.
    method 'lineart': ask the model for line art directly and clean it."""
    if setting("AIART_PIPELINE", "forge") == "forge":          # pro pipeline: best-of-N, audits, repair, AI judge + edit
        from . import forge
        return forge.make_page(subject, caption, age, out_path, seed=seed, tries=tries, engine=engine, log=log, method=method,
                               catalog=FORGE_CTX.get("catalog", ()), db=FORGE_CTX.get("db"))
    from . import quality
    method = method or setting("AIART_METHOD", "trace")
    name, _ = quality.profile(age)
    prompt = prompt_for(subject, name, method)
    info = {"prompt": prompt, "attempts": [], "method": method}
    for t in range(tries):
        try:
            raw, used = generate(prompt, seed + t * 101, engine=engine)
            if method == "trace" and _is_line_art(raw):
                info["auto"] = "line art detected -> cleanup"           # model ignored 'color': still usable
                cleanup(raw, out_path, name)
            elif method == "trace":
                from . import trace as _trace
                color_path = str(out_path).rsplit(".", 1)[0] + "_color.png"
                open(color_path, "wb").write(raw)
                _trace.trace(raw, name, out_path=out_path)
                info["color"] = color_path
            else:
                cleanup(raw, out_path, name)
            q = judge_image(out_path, age)
            info["attempts"].append({"engine": used, **q})
            if q["ok"]:
                info["engine"] = used
                return page_from_image(out_path, caption), info
        except Exception as ex:
            info["attempts"].append({"error": str(ex)[:200]})
            if "no AI art engine" in str(ex) or "blocked" in str(ex):
                break
    return None, info


def subject_of(meta):
    """Plain-English subject for a story page, built from the cast and caption (never brand names)."""
    from .characters import ALIASES
    cast = [ALIASES.get(a, (a,))[0].replace("_", " ") for a in meta.get("species", [])]
    who = " and ".join(f"a cute {c}" for c in cast) or "a cute animal"
    extra = f" holding a {meta['hold']}" if meta.get("hold") else ""
    return f"{who}{extra}, {meta.get('caption', '').rstrip('.!')}"
