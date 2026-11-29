"""MIDAS Forge: the pro coloring-page pipeline, rebuilt from how the paid tools work.

How MyColoring.AI, ColorBliss and similar tools make pages (reverse-engineered from what they show and sell):
  1. plan      - an idea becomes one short brief per page (style words, subject, scene, age)
  2. generate  - a diffusion model (Flux, Gemini, GPT-Image...) makes several candidates per page
  3. clean     - grayscale -> pure black/white -> specks removed -> gaps closed -> lines thickened -> 300 DPI
  4. audit     - checks for shading, broken or thin lines, clutter, cut-off art, text/watermarks, bad anatomy
  5. repair    - small problems fixed in place; bad anatomy fixed with an image EDIT ("remove the extra finger");
                 anything else is rerolled with a new seed
  6. select    - the best-scoring candidate wins
  7. book      - duplicate check across the whole catalog, KDP page specs, cover

MIDAS Forge does all of it and merges every engine it can reach:
  free  : vercel (real Nano Banana on Vercel AI Gateway's free $5 / 30 days), cloudflare (Workers AI, 10,000 free
          neurons a day: FLUX.2 klein, can also EDIT), together (free FLUX schnell endpoint), pollinations (no key),
          huggingface (free token), your own pictures (Gemini app, ZSky, Adobe Express), MIDAS's own drawing code last
  paid  : gemini (Nano Banana), openai (GPT-Image), replicate (Flux), higgsfield
Paid engines only run when you switch them on (AIART_ALLOW_PAID=1) or, in bootstrap mode, from a share of real
revenue (config ai_reinvest_pct). Nothing is ever charged before the business has earned it.

AI judges (vision models) inspect the color picture for anatomy, scary content, text, brand characters and
subject match. Their answers are parsed as numbers and flags only (DATA, never instructions).
"""
import base64
import io
import json
import re
import time
import uuid
from pathlib import Path

from . import aiart
from .aiart import setting, _get, ART_W_IN, ART_H_IN, DPI

# ------------------------------------------------------------------------------------------------ engines
# cost = estimated US$ per image (override with setting COST_<ENGINE>); quality = rough rank for "best" mode
# free_credit = US$ of free credit per 30 days (spent before any real money); keys2 = extra settings needed
ENGINES = {
    "vercel": dict(paid=False, cost=0.039, quality=5, key="AI_GATEWAY_API_KEY", edit=True, free_credit=5.0),
    "cloudflare": dict(paid=False, cost=0.0, quality=4, key="CLOUDFLARE_API_TOKEN", keys2=("CLOUDFLARE_ACCOUNT_ID",), edit=True),
    "together": dict(paid=False, cost=0.0, quality=3, key="TOGETHER_API_KEY", edit=False),
    "pollinations": dict(paid=False, cost=0.0, quality=2, key=None, edit=False),
    "huggingface": dict(paid=False, cost=0.0, quality=2, key="HF_TOKEN", edit=False),
    "replicate": dict(paid=True, cost=0.003, quality=3, key="REPLICATE_API_TOKEN", edit=False),
    "gemini": dict(paid=True, cost=0.039, quality=5, key="GEMINI_API_KEY", edit=True),
    "openai": dict(paid=True, cost=0.063, quality=5, key="OPENAI_API_KEY", edit=True),
    "higgsfield": dict(paid=True, cost=0.02, quality=3, key=None, edit=False),
}
JUDGES = {
    "pollinations": dict(paid=False, cost=0.0, key=None),
    "vercel": dict(paid=False, cost=0.001, key="AI_GATEWAY_API_KEY"),
    "gemini": dict(paid=True, cost=0.001, key="GEMINI_API_KEY"),
    "openai": dict(paid=True, cost=0.002, key="OPENAI_API_KEY"),
    "anthropic": dict(paid=True, cost=0.003, key="ANTHROPIC_API_KEY"),
}
_down = {}
_offline = [False]          # set after the first network failure in a run, so an offline machine doesn't stall


def _cost(name, table=ENGINES):
    try:
        return float(setting(f"COST_{name.upper()}", table[name]["cost"]))
    except Exception:
        return table[name]["cost"]


def _has(name, table=ENGINES):
    e = table[name]
    if _down.get(name, 0) > time.time():
        return False
    if name == "pollinations":
        return setting("AIART_DISABLE_POLLINATIONS") != "1"
    if name == "higgsfield":
        try:
            from . import higgsfield
            return higgsfield.available()
        except Exception:
            return False
    if e["key"] and not setting(e["key"]):
        return False
    if any(not setting(k) for k in e.get("keys2", ())):
        return False
    if e.get("free_credit") and _credit_left(name) < _cost(name):
        return False
    return True


_credit = {}            # engine -> [30-day window start, spent]; persisted in the db when one is attached


def _credit_left(name, db=None):
    w = _credit.setdefault(name, [time.time(), 0.0])
    if time.time() - w[0] > 30 * 86400:
        w[:] = [time.time(), 0.0]
    return ENGINES[name]["free_credit"] - w[1]


def _use_credit(name, amount):
    if ENGINES.get(name, {}).get("free_credit"):
        _credit.setdefault(name, [time.time(), 0.0])[1] += amount


def _until_utc_midnight():
    t = time.time()
    return t - t % 86400 + 86400 + 60


# ------------------------------------------------------------------------------------------------ money gate
def paid_budget(db=None):
    """US$ the pipeline may spend on paid AI right now. Opt-in = unlimited; otherwise a share of real revenue."""
    if setting("AIART_ALLOW_PAID") == "1":
        return 1e9
    if db is None:
        return 0.0
    try:
        from .. import config
        from ..board import Board
        pct = float(config.get(db, "ai_reinvest_pct") or 0)
        spent = float(db.get_setting("_ai_spend") or 0)
        return max(0.0, Board(db)._revenue() * pct - spent)
    except Exception:
        return 0.0


def _spend(db, amount, what):
    if not amount or db is None:
        return
    try:
        db.set_setting("_ai_spend", float(db.get_setting("_ai_spend") or 0) + amount)
        db.book(0, "fee", -amount, False, note=f"AI {what}")
    except Exception:
        pass


def chain(db=None, quality="auto"):
    """Engines to use, in order. 'auto' = free first, paid only as backup and only if the budget allows.
    'best' = the strongest engine you can afford first."""
    budget = paid_budget(db)
    free = sorted((n for n, e in ENGINES.items() if not e["paid"] and _has(n)), key=lambda n: -ENGINES[n]["quality"])
    paid = [n for n, e in ENGINES.items() if e["paid"] and _has(n) and budget >= _cost(n)]
    paid.sort(key=lambda n: (-ENGINES[n]["quality"], _cost(n)))
    return paid + free if quality == "best" else free + paid


# ------------------------------------------------------------------------------------------------ http helpers
def _post_json(url, body, headers=None, timeout=180):
    data, ct = _get(url, {"Content-Type": "application/json", **(headers or {})}, timeout=timeout, data=json.dumps(body).encode())
    return json.loads(data.decode("utf-8", "replace"))


def _multipart(fields, files):
    b = uuid.uuid4().hex
    out = io.BytesIO()
    for k, v in fields.items():
        out.write(f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode())
    for k, (fname, data, mime) in files.items():
        out.write(f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"; filename=\"{fname}\"\r\nContent-Type: {mime}\r\n\r\n".encode())
        out.write(data + b"\r\n")
    out.write(f"--{b}--\r\n".encode())
    return out.getvalue(), f"multipart/form-data; boundary={b}"


def _b64(raw):
    return base64.b64encode(raw).decode()


def _png(raw, max_side=1024):
    from PIL import Image
    im = Image.open(io.BytesIO(raw)).convert("RGB")
    im.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


# ------------------------------------------------------------------------------------------------ generate / edit
def _gemini(prompt, image=None):
    model = setting("GEMINI_IMAGE_MODEL", "gemini-2.5-flash-image")
    parts = [{"text": prompt}] + ([{"inline_data": {"mime_type": "image/png", "data": _b64(_png(image))}}] if image else [])
    r = _post_json(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                   {"contents": [{"parts": parts}],
                    "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": "3:4"}}},
                   {"x-goog-api-key": setting("GEMINI_API_KEY")})
    for c in r.get("candidates", []):
        for p in c.get("content", {}).get("parts", []):
            d = p.get("inline_data") or p.get("inlineData")
            if d and d.get("data"):
                return base64.b64decode(d["data"])
    raise RuntimeError(f"gemini: no image ({str(r)[:160]})")


def _openai(prompt, image=None):
    model = setting("OPENAI_IMAGE_MODEL", "gpt-image-1")
    hdr = {"Authorization": f"Bearer {setting('OPENAI_API_KEY')}"}
    if image:
        body, ct = _multipart({"model": model, "prompt": prompt, "size": "1024x1536"}, {"image": ("page.png", _png(image), "image/png")})
        data, _ = _get("https://api.openai.com/v1/images/edits", {**hdr, "Content-Type": ct}, timeout=240, data=body)
        r = json.loads(data)
    else:
        r = _post_json("https://api.openai.com/v1/images/generations", {"model": model, "prompt": prompt, "size": "1024x1536", "n": 1}, hdr, 240)
    d = (r.get("data") or [{}])[0]
    if d.get("b64_json"):
        return base64.b64decode(d["b64_json"])
    if d.get("url"):
        return _get(d["url"])[0]
    raise RuntimeError(f"openai: no image ({str(r)[:160]})")


def _replicate(prompt, seed):
    model = setting("REPLICATE_MODEL", "black-forest-labs/flux-schnell")
    hdr = {"Authorization": f"Bearer {setting('REPLICATE_API_TOKEN')}", "Prefer": "wait"}
    r = _post_json(f"https://api.replicate.com/v1/models/{model}/predictions",
                   {"input": {"prompt": prompt, "seed": seed, "aspect_ratio": "3:4", "output_format": "png"}}, hdr, 240)
    for _ in range(40):
        if r.get("status") in ("succeeded", "failed", "canceled") or r.get("output"):
            break
        time.sleep(3)
        r = json.loads(_get(r["urls"]["get"], hdr)[0])
    out = r.get("output")
    url = out[0] if isinstance(out, list) else out
    if not url:
        raise RuntimeError(f"replicate: {r.get('error') or r.get('status')}")
    return _get(url)[0]


def _vercel(prompt, image=None):
    """Vercel AI Gateway: real Nano Banana (and GPT-Image, Flux 2) on the free monthly credit."""
    hdr = {"Authorization": f"Bearer {setting('AI_GATEWAY_API_KEY')}"}
    base = "https://ai-gateway.vercel.sh/v1"
    model = setting("VERCEL_IMAGE_MODEL", "google/gemini-2.5-flash-image")
    if image:
        r = _post_json(f"{base}/images/edits", {"model": setting("VERCEL_EDIT_MODEL", "google/gemini-3.1-flash-image"), "prompt": prompt,
                                                "images": [{"image_url": "data:image/png;base64," + _b64(_png(image))}]}, hdr, 240)
        d = (r.get("data") or [{}])[0]
        if d.get("b64_json"):
            return base64.b64decode(d["b64_json"])
        raise RuntimeError(f"vercel edit: no image ({str(r)[:160]})")
    r = _post_json(f"{base}/chat/completions", {"model": model, "messages": [{"role": "user", "content":
                   prompt + " Portrait 3:4 picture."}]}, hdr, 240)
    for im in (r.get("choices") or [{}])[0].get("message", {}).get("images") or []:
        url = (im.get("image_url") or {}).get("url", "")
        if url.startswith("data:"):
            return base64.b64decode(url.split(",", 1)[1])
    raise RuntimeError(f"vercel: no image ({str(r)[:160]})")


def _cloudflare(prompt, seed, image=None, refs=None, size=(1024, 1328)):
    """Cloudflare Workers AI: 10,000 free 'neurons' a day (roughly 60 FLUX.2 klein or 150 FLUX schnell pages)."""
    acct, tok = setting("CLOUDFLARE_ACCOUNT_ID"), setting("CLOUDFLARE_API_TOKEN")
    model = setting("CF_IMAGE_MODEL", "@cf/black-forest-labs/flux-2-klein-4b")    # Apache-2.0, edits too
    url = f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/{model}"
    hdr = {"Authorization": f"Bearer {tok}"}
    if "flux-1-schnell" in model and not image:
        r = _post_json(url, {"prompt": prompt, "steps": 8, "seed": seed}, hdr, 120)
    else:
        files = {}
        from PIL import Image
        for i, raw in enumerate(([image] if image else []) + list(refs or [])):
            if i >= 4:                                     # FLUX.2 takes up to 4 reference pictures
                break
            im = Image.open(io.BytesIO(raw)).convert("RGB")
            im.thumbnail((500, 500))                       # reference images must be under 512 x 512
            buf = io.BytesIO()
            im.save(buf, "PNG")
            files[f"input_image_{i}"] = (f"ref{i}.png", buf.getvalue(), "image/png")
        body, ct = _multipart({"prompt": prompt, "width": size[0], "height": size[1], "seed": seed}, files)
        data, _ = _get(url, {**hdr, "Content-Type": ct}, timeout=120, data=body)
        r = json.loads(data)
    img = (r.get("result") or {}).get("image")
    if not img:
        raise RuntimeError(f"cloudflare: {str(r.get('errors') or r)[:160]}")
    return base64.b64decode(img)


def _together(prompt, seed):
    r = _post_json("https://api.together.xyz/v1/images/generations",
                   {"model": setting("TOGETHER_IMAGE_MODEL", "black-forest-labs/FLUX.1-schnell-Free"), "prompt": prompt,
                    "width": 1024, "height": 1328, "steps": 4, "seed": seed, "n": 1, "response_format": "b64_json"},
                   {"Authorization": f"Bearer {setting('TOGETHER_API_KEY')}"}, 120)
    d = (r.get("data") or [{}])[0]
    if d.get("b64_json"):
        return base64.b64decode(d["b64_json"])
    if d.get("url"):
        return _get(d["url"])[0]
    raise RuntimeError(f"together: no image ({str(r)[:160]})")


def generate(prompt, seed, engine, refs=None, size=None):
    """refs: up to 4 reference pictures (bytes) for style/character consistency (Cloudflare FLUX.2 klein uses them;
    other engines ignore them). size: (w, h) where the engine supports it."""
    if engine == "cloudflare" and (refs or size):
        return _cloudflare(prompt, seed, refs=refs, size=size or (1024, 1328))
    if engine in ("pollinations", "huggingface", "higgsfield"):          # the original free/legacy engines
        return aiart.generate(prompt, seed, engine=engine)[0]
    if engine == "vercel":
        out = _vercel(prompt)
        _use_credit("vercel", _cost("vercel"))
        return out
    if engine == "cloudflare":
        return _cloudflare(prompt, seed)
    if engine == "together":
        return _together(prompt, seed)
    if engine == "gemini":
        return _gemini(prompt)
    if engine == "openai":
        return _openai(prompt)
    if engine == "replicate":
        return _replicate(prompt, seed)
    raise ValueError(engine)


def edit(raw, instruction, db=None):
    """AI edit of the color picture (fix anatomy, remove text, simplify). Free editors (Vercel credit, Cloudflare)
    first, paid ones only within budget; (None, None) if nothing can edit."""
    from .. import guardrails
    instruction = re.sub(r"[^A-Za-z0-9 ,.'-]", " ", instruction)[:240]
    if not guardrails.check_product(instruction, "parents", avenue="kdp_books")[0]:
        return None, None
    ask = f"Edit this children's coloring book illustration: {instruction}. Keep the same characters, style and layout."
    for n in ("vercel", "cloudflare", "gemini", "openai"):           # free editors first, paid only within budget
        if not _has(n) or (ENGINES[n]["paid"] and paid_budget(db) < _cost(n)):
            continue
        try:
            if n == "vercel":
                out = _vercel(ask, raw)
                _use_credit("vercel", _cost("vercel"))
            elif n == "cloudflare":
                out = _cloudflare(ask + " Use image 0 as the picture to edit.", 7, raw)
            else:
                out = (_gemini if n == "gemini" else _openai)(ask, raw)
                _spend(db, _cost(n), f"edit ({n})")
            return out, n
        except Exception as ex:
            _note_fail(n, ex)
    return None, None


def _note_fail(name, ex):
    s = str(ex).lower()
    if any(w in s for w in ("quota", "neuron", "daily", "402", "insufficient", "credit")):
        _down[name] = _until_utc_midnight()                  # free allowance used up: back tomorrow
        return
    if any(w in s for w in ("403", "429", "timed out", "connection", "unreachable", "name or service", "refused", "urlopen")):
        _down[name] = time.time() + 1800
    if any(w in s for w in ("name or service", "unreachable", "urlopen error", "network is")):
        _offline[0] = True


# ------------------------------------------------------------------------------------------------ AI judge
JUDGE_PROMPT = (
    "You are a strict quality inspector for a best-selling children's coloring book. The picture is meant to show: {s}. "
    "Answer with JSON only, no other words: {{\"anatomy_ok\": true/false, \"problems\": [\"short\", \"phrases\"], "
    "\"scary\": true/false, \"text_or_logo\": true/false, \"brand_character\": true/false, \"matches\": 0-10, "
    "\"cute\": 0-10, \"clutter\": 0-10, \"fix\": \"one short edit instruction, or empty\"}}. "
    "anatomy_ok is false for extra or missing limbs, fingers, eyes, merged bodies or melted faces.")


def _judge_call(name, raw, subject):
    img = _b64(_png(raw, 768))
    q = JUDGE_PROMPT.format(s=subject[:160])
    if name == "pollinations":
        r = _post_json("https://text.pollinations.ai/openai",
                       {"model": setting("POLLINATIONS_VISION_MODEL", "openai"), "private": True,
                        "messages": [{"role": "user", "content": [{"type": "text", "text": q},
                                     {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}}]}]},
                       {"Authorization": f"Bearer {setting('POLLINATIONS_TOKEN')}"} if setting("POLLINATIONS_TOKEN") else None, 90)
        return r["choices"][0]["message"]["content"]
    if name == "vercel":
        r = _post_json("https://ai-gateway.vercel.sh/v1/chat/completions",
                       {"model": setting("VERCEL_VISION_MODEL", "google/gemini-2.5-flash"),
                        "messages": [{"role": "user", "content": [{"type": "text", "text": q},
                                     {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}}]}]},
                       {"Authorization": f"Bearer {setting('AI_GATEWAY_API_KEY')}"}, 90)
        return r["choices"][0]["message"]["content"]
    if name == "openai":
        r = _post_json("https://api.openai.com/v1/chat/completions",
                       {"model": setting("OPENAI_VISION_MODEL", "gpt-4o-mini"),
                        "messages": [{"role": "user", "content": [{"type": "text", "text": q},
                                     {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}}]}]},
                       {"Authorization": f"Bearer {setting('OPENAI_API_KEY')}"}, 90)
        return r["choices"][0]["message"]["content"]
    if name == "gemini":
        r = _post_json(f"https://generativelanguage.googleapis.com/v1beta/models/{setting('GEMINI_VISION_MODEL', 'gemini-2.5-flash')}:generateContent",
                       {"contents": [{"parts": [{"text": q}, {"inline_data": {"mime_type": "image/png", "data": img}}]}]},
                       {"x-goog-api-key": setting("GEMINI_API_KEY")}, 90)
        return r["candidates"][0]["content"]["parts"][0]["text"]
    if name == "anthropic":
        r = _post_json("https://api.anthropic.com/v1/messages",
                       {"model": setting("ANTHROPIC_MODEL", "claude-haiku-5-5"), "max_tokens": 400,
                        "messages": [{"role": "user", "content": [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": img}},
                                                                  {"type": "text", "text": q}]}]},
                       {"x-api-key": setting("ANTHROPIC_API_KEY"), "anthropic-version": "2023-06-01"}, 90)
        return r["content"][0]["text"]
    raise ValueError(name)


def parse_verdict(text):
    """Model output -> safe, typed verdict. Anything that isn't the expected fields is ignored."""
    m = re.search(r"\{.*\}", text or "", re.S)
    try:
        v = json.loads(m.group(0)) if m else {}
    except Exception:
        v = {}

    def num(k):
        try:
            return max(0.0, min(10.0, float(v.get(k, 5))))
        except Exception:
            return 5.0
    return {"anatomy_ok": v.get("anatomy_ok") is not False, "scary": v.get("scary") is True,
            "text_or_logo": v.get("text_or_logo") is True, "brand_character": v.get("brand_character") is True,
            "matches": num("matches"), "cute": num("cute"), "clutter": num("clutter"),
            "problems": [str(p)[:60] for p in (v.get("problems") or [])][:5] if isinstance(v.get("problems"), list) else [],
            "fix": str(v.get("fix") or "")[:200]}


def judge(raw, subject, db=None, prefer=None):
    """Free judge first; a paid judge only if allowed. Returns (verdict, judge_name) or (None, None) when offline."""
    if _offline[0] or setting("FORGE_JUDGE") == "off":
        return None, None
    order = ([prefer] if prefer else []) + [n for n in JUDGES if n != prefer]
    for n in order:
        j = JUDGES.get(n)
        if not j or (j["key"] and not setting(j["key"])) or _down.get("judge_" + n, 0) > time.time():
            continue
        if j["paid"] and paid_budget(db) < _cost(n, JUDGES):
            continue
        try:
            v = parse_verdict(_judge_call(n, raw, subject))
            _spend(db, _cost(n, JUDGES) if j["paid"] else 0, f"judge ({n})")
            return v, n
        except Exception as ex:
            _down["judge_" + n] = time.time() + 1800
            _note_fail("judge_" + n, ex)
    return None, None


# ------------------------------------------------------------------------------------------------ audit
AGE_INK = {"toddler": (.04, .24), "preschool": (.05, .28), "early": (.06, .32), "older": (.07, .36)}
AGE_LINE_IN = {"toddler": .08, "preschool": .06, "early": .045, "older": .032}   # target outline width, inches


def _arr(path_or_img, dpi=100):
    from PIL import Image
    import numpy as np
    im = path_or_img if hasattr(path_or_img, "size") else Image.open(path_or_img)
    im = im.convert("L")
    w = int(ART_W_IN * dpi)
    im = im.resize((w, int(im.height * w / im.width)), Image.BILINEAR)
    return np.asarray(im)


def dhash(path_or_img):
    """256-bit perceptual hash (gradient of a 17x16 thumbnail) for page-level duplicate checks."""
    from PIL import Image
    im = path_or_img if hasattr(path_or_img, "size") else Image.open(path_or_img)
    a = list(im.convert("L").resize((17, 16), Image.BILINEAR).tobytes())
    bits = 0
    for y in range(16):
        for x in range(16):
            bits = (bits << 1) | (a[y * 17 + x] > a[y * 17 + x + 1])
    return bits


def hamming(a, b):
    return bin(a ^ b).count("1")


def audit(path, age, catalog=()):
    """The deterministic checks a pro tool runs on every cleaned page. Returns report with score and problems."""
    import numpy as np
    from scipy import ndimage
    from . import quality
    name, _ = quality.profile(age)
    from PIL import Image
    full = np.asarray(Image.open(path).convert("L"))
    near_ink = ndimage.binary_dilation(full < 60, iterations=3)
    gray = float((((full > 60) & (full < 200)) & ~near_ink).mean())       # shading, not anti-aliased line edges
    f = max(1, full.shape[1] // int(ART_W_IN * 150))
    h_, w_ = full.shape[0] // f * f, full.shape[1] // f * f
    ink = (full[:h_, :w_] < 128).reshape(h_ // f, f, w_ // f, f).any(axis=(1, 3))
    g = np.where(ink, 0, 255)
    px_in = ink.shape[1] / ART_W_IN
    probs, fixes = [], []
    if gray > .01:
        probs.append("gray shading left in")
        fixes.append("threshold")
    cover = float(ink.mean())
    lo, hi = AGE_INK[name]
    if cover < lo * .5:
        probs.append("almost empty page")
    elif cover > hi:
        probs.append("too much black ink")
        fixes.append("thinner")
    edge = ink & ~ndimage.binary_erosion(ink)
    width_in = (2 * ink.sum() / max(1, edge.sum())) / px_in
    target = AGE_LINE_IN[name]
    if cover >= lo * .5 and width_in < target * .5:
        probs.append("lines too thin for this age")
        fixes.append("thicker")
    elif width_in > target * 2.6:
        probs.append("lines too heavy")
        fixes.append("thinner")
    lab, n = ndimage.label(ink)
    specks = 0
    if n:
        sizes = ndimage.sum(ink, lab, range(1, n + 1))
        specks = int((sizes / px_in ** 2 < .004).sum())
    if specks > 15:
        probs.append(f"{specks} stray specks")
        fixes.append("despeck")
    b = max(2, g.shape[0] // 100)
    if max(ink[:b].mean(), ink[-b:].mean(), ink[:, :b].mean(), ink[:, -b:].mean()) > .03:
        probs.append("art cut off at the edge")
        fixes.append("refit")
    ys, xs = np.where(ink)
    if len(xs):
        bw, bh = (xs.max() - xs.min()) / g.shape[1], (ys.max() - ys.min()) / g.shape[0]
        cx, cy = (xs.max() + xs.min()) / 2 / g.shape[1], (ys.max() + ys.min()) / 2 / g.shape[0]
        if max(bw, bh) < .7:
            probs.append("drawing too small on the page")
            fixes.append("refit")
        if abs(cx - .5) > .1 or abs(cy - .5) > .1:
            probs.append("off-center")
            fixes.append("refit")
    q = aiart.judge_image(path, age)
    if not q["ok"]:
        probs.append(f"spaces wrong for age ({q['regions']} spaces, {q['tiny']} too tiny)")
        lo_r = quality.profile(age)[1]["regions"][0]
        if q["regions"] < lo_r:                      # too few spaces = broken outlines leaking into each other
            fixes += ["close", "thicker"]
        if q["tiny"] > 0:
            fixes.append("simplify")
    h = dhash(path)
    near = min((hamming(h, c) for c in catalog), default=256)
    if near <= 22:
        probs.append("duplicate of a page already in the catalog")
    score = 100 - 14 * len(probs) - min(20, specks) - 400 * gray
    return {"ok": not probs, "score": round(score, 1), "problems": probs, "fixes": sorted(set(fixes)),
            "ink": round(cover, 3), "line_in": round(width_in, 3), "specks": specks, "regions": q["regions"],
            "tiny": q["tiny"], "hash": h, "dup_dist": near, "profile": name}


# ------------------------------------------------------------------------------------------------ repair
def repair(path, report, age):
    """Fix in place what can be fixed without the AI: shading, specks, line weight, framing, tiny spaces."""
    from PIL import Image
    import numpy as np
    from scipy import ndimage
    from . import quality
    name, _ = quality.profile(age)
    im = Image.open(path).convert("L")
    g = np.asarray(im)
    ink = g < 128                                                           # 'threshold' is implied
    px_in = im.width / ART_W_IN
    fx = set(report["fixes"])
    if "despeck" in fx or "threshold" in fx:
        lab, n = ndimage.label(ink)
        if n:
            sizes = ndimage.sum(ink, lab, range(1, n + 1))
            ink &= ~np.isin(lab, np.where(sizes / px_in ** 2 < .004)[0] + 1)
    step = max(1, int(round(px_in * .006)))
    if "close" in fx:                                # bridge gaps in broken outlines so every space is enclosed
        r = max(2, int(px_in * .035))
        yy, xx = np.ogrid[-r:r + 1, -r:r + 1]
        ink = ndimage.binary_closing(ink, structure=(xx * xx + yy * yy) <= r * r)
    if "thicker" in fx:
        need = max(1, int(max(.01, AGE_LINE_IN[name] - report["line_in"]) * px_in / 2 / step))
        ink = ndimage.binary_dilation(ink, iterations=min(need, 8) * step)
    if "thinner" in fx and report["line_in"] > AGE_LINE_IN[name] * 1.2:
        ink = ndimage.binary_erosion(ink, iterations=step)
    if "simplify" in fx:
        min_hole = {"toddler": .06, "preschool": .025, "early": .012, "older": .008}[name] * 1.6
        lab, n = ndimage.label(~ink)
        if n:
            sizes = ndimage.sum(~ink, lab, range(1, n + 1))
            ink |= np.isin(lab, np.where(sizes / px_in ** 2 < min_hole)[0] + 1)
    out = Image.fromarray(np.where(ink, 0, 255).astype("uint8"))
    if "refit" in fx or "thicker" in fx:
        out = refit(out)
    out.convert("RGB").save(path, "JPEG", quality=95, dpi=(DPI, DPI))
    return path


def refit(img, fill=.92):
    """Crop to the drawing, scale it to fill the art box, center it."""
    from PIL import Image, ImageOps
    bbox = ImageOps.invert(img.convert("L")).getbbox()
    W, H = int(ART_W_IN * DPI), int(ART_H_IN * DPI)
    if not bbox:
        return img
    crop = img.crop(bbox)
    k = min(W * fill / crop.width, H * fill / crop.height)
    crop = crop.resize((max(1, int(crop.width * k)), max(1, int(crop.height * k))), Image.LANCZOS).point(lambda v: 0 if v < 128 else 255)
    canvas = Image.new("L", (W, H), 255)
    canvas.paste(crop, ((W - crop.width) // 2, (H - crop.height) // 2))
    return canvas


# ------------------------------------------------------------------------------------------------ one image -> page
def to_page_art(raw, age, out_path):
    """Color picture -> traced outlines; line art -> cleaned. Writes 300 DPI JPEG at out_path."""
    from . import quality, trace
    name, _ = quality.profile(age)
    if aiart._is_line_art(raw):
        aiart.cleanup(raw, out_path, name)
        return "cleanup"
    trace.trace(raw, name, out_path=out_path)
    img = __import__("PIL.Image", fromlist=["Image"]).open(out_path)
    refit(img).convert("RGB").save(out_path, "JPEG", quality=95, dpi=(DPI, DPI))
    return "trace"


def process(raw, subject, age, out_path, catalog=(), db=None, allow_edit=True):
    """clean -> audit -> repair -> AI judge -> AI edit -> re-audit. Returns report (report['ok'] = usable)."""
    rep = {"steps": []}
    method = to_page_art(raw, age, out_path)
    rep["steps"].append(method)
    a = audit(out_path, age, catalog)
    if not a["ok"] and a["fixes"]:
        repair(out_path, a, age)
        rep["steps"].append("repair:" + ",".join(a["fixes"]))
        a2 = audit(out_path, age, catalog)
        if a2["score"] >= a["score"]:
            a = a2
    v, jn = judge(raw, subject, db)
    if v:
        rep["judge"], rep["judge_by"] = v, jn
        bad = (not v["anatomy_ok"]) or v["text_or_logo"] or v["matches"] < 4
        if v["scary"] or v["brand_character"]:
            a["ok"] = False
            a["problems"].append("judge: scary or branded content")
        elif bad and allow_edit:
            fixed, en = edit(raw, v["fix"] or ("fix the anatomy, " if not v["anatomy_ok"] else "") + "remove any text or logos", db)
            if fixed:
                rep["steps"].append(f"ai-edit ({en})")
                rep["color"] = fixed
                return {**process(fixed, subject, age, out_path, catalog, db, allow_edit=False), "steps": rep["steps"] + ["re-check"]}
            a["ok"] = False
            a["problems"].append("judge: " + (", ".join(v["problems"]) or "anatomy or text problem"))
        a["score"] += (v["cute"] + v["matches"]) - (max(0, v["clutter"] - 6) * 2)
    return {**a, **rep}


# ------------------------------------------------------------------------------------------------ best-of-N page
def make_page(subject, caption, age, out_path, seed=0, tries=3, engine=None, log=None, method=None, db=None,
              catalog=(), quality_mode=None):
    """Drop-in for aiart.make_page: N candidates across the engine chain, each cleaned, audited, repaired,
    judged and (if needed) AI-edited; the best passing one becomes the page."""
    from . import quality
    name, _ = quality.profile(age)
    prompt = aiart.prompt_for(subject, name, method or setting("AIART_METHOD", "trace"))
    eng = [engine] if engine else chain(db, quality_mode or setting("FORGE_QUALITY", "auto"))
    info = {"prompt": prompt, "attempts": [], "pipeline": "forge"}
    if not eng:
        info["attempts"].append({"error": "no AI art engine available"})
        return None, info
    best = None
    n = max(1, int(setting("FORGE_CANDIDATES", tries)))
    base = Path(out_path)
    for t in range(n):
        e = eng[min(t, len(eng) - 1)] if setting("FORGE_SPREAD") == "1" else eng[0]
        cand = str(base.with_name(f"{base.stem}_c{t}{base.suffix}"))
        try:
            raw = generate(prompt, seed + t * 101, e)
            if ENGINES.get(e, {}).get("paid"):
                _spend(db, _cost(e), f"image ({e})")
            r = process(raw, subject, age, cand, catalog, db)
            r["engine"] = e
            info["attempts"].append({k: r.get(k) for k in ("engine", "ok", "score", "problems", "steps")})
            if log:
                log(f"forge {e} candidate {t + 1}: score {r['score']} {'OK' if r['ok'] else r['problems']}")
            if r["ok"] and (not best or r["score"] > best[0]["score"]):
                best = (r, cand, raw)
            if best and best[0]["score"] >= float(setting("FORGE_GOOD_ENOUGH", 85)):
                break                     # good page found: don't spend more of the free daily quota on this one
        except Exception as ex:
            info["attempts"].append({"engine": e, "error": str(ex)[:200]})
            _note_fail(e, ex)
            if len(eng) > 1 and e in eng:
                eng = [x for x in eng if x != e] or eng
    if not best:
        return None, info
    r, cand, raw = best
    Path(cand).replace(out_path)
    (Path(str(out_path).rsplit(".", 1)[0] + "_color.png")).write_bytes(r.get("color") or raw)
    info.update(engine=r["engine"], score=r["score"], hash=r["hash"])
    return aiart.page_from_image(out_path, caption), info


# ------------------------------------------------------------------------------------------------ your own pictures
IMG_EXT = (".png", ".jpg", ".jpeg", ".webp")


def import_pictures(sources, age, out_dir, captions=None, db=None, catalog=(), log=None):
    """Your pictures (Gemini app, ZSky, Adobe Express, anything) -> audited coloring pages.
    sources: folder path, list of paths, or list of raw bytes. Returns (pages, report)."""
    if isinstance(sources, (str, Path)):
        sources = sorted(p for p in Path(sources).iterdir() if p.suffix.lower() in IMG_EXT)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    pages, rep, seen = [], [], list(catalog)
    for i, s in enumerate(sources):
        raw = s if isinstance(s, (bytes, bytearray)) else Path(s).read_bytes()
        cap = (captions or [None] * (i + 1))[i] if captions and i < len(captions) else ""
        dst = out / f"import_{i:02d}.jpg"
        try:
            r = process(bytes(raw), cap or "a cute children's coloring page", age, str(dst), seen, db, allow_edit=True)
        except Exception as ex:
            rep.append({"i": i, "ok": False, "problems": [f"unreadable: {str(ex)[:80]}"]})
            continue
        rep.append({"i": i, "ok": r["ok"], "score": r["score"], "problems": r["problems"], "steps": r["steps"]})
        if log:
            log(f"picture {i + 1}: {'OK' if r['ok'] else r['problems']}")
        if r["ok"]:
            seen.append(r["hash"])
            pg = aiart.page_from_image(dst, cap)
            pg.meta = {"caption": cap, "hash": r["hash"], "source": "import"}
            pages.append(pg)
    return pages, rep


def engine_status(db=None):
    return {"engines": {n: {"ready": _has(n), "paid": e["paid"], "cost": _cost(n)} for n, e in ENGINES.items()},
            "judges": {n: {"ready": (not j["key"] or bool(setting(j["key"]))), "paid": j["paid"]} for n, j in JUDGES.items()},
            "paid_budget": round(min(paid_budget(db), 9999), 2), "chain": chain(db)}
