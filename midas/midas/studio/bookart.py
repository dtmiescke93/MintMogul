"""Professional picture-book art + layout for MIDAS books.

ART (one different painting per page, never repeated):
  1. Art direction: hand-painted digital gouache storybook style, expressive friendly characters, warm cinematic
     light, painterly backgrounds, and a calm open area left for the words. A fixed CAST keeps the same characters
     looking the same on every page.
  2. Free image engines (forge.chain: Cloudflare FLUX, Pollinations, ...) paint it.
  3. A picture checker (free Gemini vision) looks at every painting: does it show what the page says, any
     letters/text, wrong hands or faces, style mismatch, God pictured? Fails are repainted (up to 4 tries).
  4. No repeats: a picture-fingerprint check rejects anything too close to an earlier page.
  5. Finishing pass: one shared color grade + paper grain so all pages read as one illustrator's book.
  If no engine answers, the page gets a code-drawn storybook scene (studio/storyart.py) and the book is marked
  'draft art' so it is never published with placeholder pictures.

LAYOUT (reportlab, OFL fonts in midas/assets/fonts): full-bleed painting on every page, the story set on the
calm part of the painting with 1-2 key words highlighted, the prayer on a soft panel, square 8.5 x 8.5 in + bleed.
"""
import io
import json
import re
from pathlib import Path

FONTS = Path(__file__).resolve().parents[1] / "assets" / "fonts"
STYLE = ("professional children's picture book illustration, hand-painted digital gouache with visible brush texture and "
         "soft paper grain, warm cinematic storybook lighting, rich painterly background, expressive friendly cartoon "
         "characters with big warm eyes and soft rounded features, gentle joyful mood, full-bleed landscape composition, "
         "a calm open area of sky, wall or field in the {side} third left free for text. No text, no letters, no words, "
         "no logos, no borders, no watermark, no frame.")
CAST = {
    "jesus": "Jesus: a kind man about thirty, warm olive skin, shoulder-length wavy dark-brown hair, short dark beard, "
             "gentle smile, cream linen robe with a soft red sash, sandals",
    "mary": "Mary: a young woman, olive skin, dark hair under a soft blue head covering, simple blue-grey dress",
    "joseph": "Joseph: a bearded young carpenter, brown head wrap, tan robe",
    "peter": "Peter: a sturdy fisherman, curly black hair, short grey-streaked beard, blue tunic",
    "child": "children of the village: curly or straight dark hair, simple colorful tunics, bare feet or sandals",
}
NEGATIVE = "God the Father is never pictured; no halos with faces of God; no scary or violent images; no modern objects."


def _cast_for(text):
    t = text.lower()
    keys = [k for k in CAST if k in t or (k == "child" and re.search(r"child|kid|boy|girl", t))
            or (k == "peter" and re.search(r"fisherm|friends|disciple", t))]
    return "; ".join(CAST[k] for k in keys)


def prompt_for(scene, side="top"):
    cast = _cast_for(scene)
    return f"{STYLE.format(side=side)} Scene: {scene}. " + (f"Characters (keep exactly): {cast}. " if cast else "") + NEGATIVE


# ------------------------------------------------------------------------------------------------ fingerprints
def ahash(path, n=12):
    from PIL import Image
    im = Image.open(path).convert("L").resize((n, n))
    px = list(im.getdata())
    avg = sum(px) / len(px)
    return "".join("1" if p > avg else "0" for p in px)


def too_close(h, seen, limit=18):
    return any(sum(a != b for a, b in zip(h, s)) < limit for s in seen)


# ------------------------------------------------------------------------------------------------ QA
def check(path, page_text, scene, ask=None):
    """Picture checker. ask(prompt, path) -> text (default: free Gemini vision). Returns dict with ok/problems/side."""
    if ask is None:
        import sys
        sys.path.append(str(Path(__file__).resolve().parents[3]))
        from hq import freebrain
        ask = freebrain.gemini_image
    txt = ask("You are the art director of a professional children's picture book. Check this illustration for the "
              f"page that says: \"{page_text}\" (scene: {scene}). Fail it if: it does not clearly show this scene; it has "
              "ANY letters, words or text; hands, faces or bodies look wrong or distorted; it looks like a photo or 3D "
              "render instead of a hand-painted storybook; it depicts God the Father; it is scary. Also say which part "
              "of the picture is calm and empty enough for text: top, left or right. "
              'Answer JSON only: {"ok": true/false, "problems": ["..."], "calm_side": "top|left|right"}', str(path))
    if not txt:
        return {"ok": None, "problems": ["no checker available"], "calm_side": "top"}
    m = re.search(r"\{.*\}", txt, re.S)
    try:
        d = json.loads(m.group(0)) if m else {}
    except Exception:
        d = {}
    side = d.get("calm_side") if d.get("calm_side") in ("top", "left", "right") else "top"
    return {"ok": bool(d.get("ok")), "problems": [str(p) for p in (d.get("problems") or [])][:5], "calm_side": side}


def finish(path, seed=1):
    """One shared grade + paper grain for every page (a single illustrator's look)."""
    import numpy as np
    from PIL import Image, ImageEnhance
    from PIL import ImageFilter
    im = Image.open(path).convert("RGB")
    if im.width < 2600:                                          # print: 8.75 in at 300 dpi
        r = 2700 / im.width
        im = im.resize((2700, int(im.height * r)), Image.LANCZOS).filter(ImageFilter.UnsharpMask(radius=2, percent=60, threshold=2))
    im = ImageEnhance.Color(im).enhance(1.06)
    a = np.asarray(im).astype(np.float32)
    a = a * np.array([1.02, 1.0, .965]) + 4                       # warm, slightly lifted blacks
    a += np.random.default_rng(seed).normal(0, 3.2, a.shape[:2])[..., None]
    Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).save(path, "JPEG", quality=92)
    return path


def paint(scene, page_text, out_jpg, seed, db=None, seen=None, ask=None, engines=None, tries=4, fallback_spec=None,
          refs=None, size=(1344, 1344)):
    """One page's painting. refs = reference pictures (style sample + characters in this scene) so every page keeps
    the same look and the same characters. Returns {"kind": "ai"|"draft", "engine", "qa", "side", "hash"}."""
    from PIL import Image
    seen = seen if seen is not None else []
    problems, side = [], "top"
    if engines is None:
        try:
            from . import forge
            engines = [(e, forge.generate) for e in forge.chain(db)]
        except Exception:
            engines = []
    for t in range(tries):
        for eng, gen in engines:
            p = prompt_for(scene, side) + (f" Avoid: {'; '.join(problems)}." if problems else "")
            if refs:
                p = ("Match the painting style of reference image 0 exactly (same brushwork, palette, lighting, character "
                     "design). Keep each character identical to their reference sheet. " + p)
            try:
                try:
                    raw = gen(p, seed + t * 97, eng, refs=refs, size=size)
                except TypeError:                                # simple engines: prompt only
                    raw = gen(p, seed + t * 97, eng)
            except Exception:
                raw = None
            if not raw:
                continue
            Image.open(io.BytesIO(raw)).convert("RGB").save(out_jpg, "JPEG", quality=94)
            h = ahash(out_jpg)
            if too_close(h, seen):
                problems = ["too similar to an earlier page: change the composition and camera angle"]
                continue
            q = check(out_jpg, page_text, scene, ask)
            if q["ok"] is False:
                problems = q["problems"] or ["looked wrong"]
                side = q["calm_side"]
                continue
            finish(out_jpg, seed)
            seen.append(h)
            return {"kind": "ai", "engine": eng, "qa": q, "side": q["calm_side"], "hash": h}
    from . import storyart                                         # offline: code-drawn scene, marked draft
    png = Path(out_jpg).with_suffix(".png")
    storyart.render(fallback_spec or {"sky": "day", "land": "hills"}, png, seed)
    Image.open(png).convert("RGB").save(out_jpg, "JPEG", quality=92)
    png.unlink(missing_ok=True)
    h = ahash(out_jpg)
    seen.append(h)
    return {"kind": "draft", "engine": "storyart", "qa": {"ok": None, "problems": problems}, "side": "top", "hash": h}


# ------------------------------------------------------------------------------------------------ cast bible
# Professional AI-illustrated books keep one look by painting a STYLE FRAME and CHARACTER SHEETS once, approving them,
# then passing them as references with every page. bible() makes them (checked by the picture checker); the owner
# approves once; every page then uses them.
SHEETS = {
    "style": "Style frame: a peaceful Galilee hillside village at golden hour, olive trees, a lake in the distance, "
             "sheep in the grass, warm sky. No people.",
    "jesus": "Character sheet on a plain warm background, full body, standing, gentle smile, front view: " + CAST["jesus"],
    "child": "Character sheet on a plain warm background, full body, front view: two village children, a boy with curly "
             "dark hair in a green tunic and a girl with long dark hair in a yellow dress, both smiling",
    "friends": "Character sheet on a plain warm background, full body, front view: " + CAST["peter"] + "; and a younger "
               "friend with short brown hair, brown tunic",
    "mary": "Character sheet on a plain warm background, full body, front view: " + CAST["mary"],
}


def bible(folder, seed, db=None, ask=None, engines=None):
    """Paint (or reuse) the style frame + character sheets. Returns {name: path} for the ones that passed."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    out = {}
    for i, (name, desc) in enumerate(SHEETS.items()):
        f = folder / f"{name}.jpg"
        if not f.exists():
            r = paint(desc, desc, f, seed + 500 + i * 13, db, [], ask, engines, tries=3, size=(1024, 1024))
            if r["kind"] != "ai":
                f.unlink(missing_ok=True)
                continue
        out[name] = str(f)
    return out


def refs_for(scene, bible_paths):
    """Style frame first, then the character sheets this scene needs (max 4 references)."""
    t = scene.lower()
    want = ["style"] + [k for k, pat in (("jesus", r"jesus"), ("child", r"child|kid|boy|girl|children"),
                                         ("friends", r"friend|fisherm|disciple|peter|boat"), ("mary", r"mary|mother"))
                        if re.search(pat, t)]
    return [Path(bible_paths[k]).read_bytes() for k in want if k in bible_paths][:4]


# ------------------------------------------------------------------------------------------------ layout
_REG = {}


def fonts():
    if _REG:
        return _REG
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    names = {"serif": "CrimsonText-Regular", "serif_i": "CrimsonText-Italic", "serif_b": "CrimsonText-Bold",
             "serif_bi": "CrimsonText-BoldItalic", "serif_sb": "CrimsonText-SemiBold", "sans": "Poppins-Regular",
             "sans_m": "Poppins-Medium", "sans_l": "Poppins-Light", "sans_b": "Poppins-Bold"}
    for k, f in names.items():
        p = FONTS / f"{f}.ttf"
        if p.exists():
            pdfmetrics.registerFont(TTFont(f, str(p)))
            _REG[k] = f
        else:
            _REG[k] = {"serif": "Times-Roman", "serif_i": "Times-Italic", "serif_b": "Times-Bold", "serif_bi": "Times-BoldItalic",
                       "serif_sb": "Times-Bold"}.get(k, "Helvetica")
    hand = next((p for p in FONTS.glob("*.ttf") if re.search(r"PatrickHand|Caveat|Kalam|Gochi", p.name)), None)
    if hand:
        pdfmetrics.registerFont(TTFont("Hand", str(hand)))
        _REG["hand"] = "Hand"
    else:
        _REG["hand"] = _REG["serif_bi"]
    return _REG


TRIM = 8.5 * 72
BLEED = 9                                                          # 0.125 in
PAGE = (TRIM + BLEED, TRIM + 2 * BLEED)                            # KDP: +0.125 width, +0.25 height


def _brightness(img_path, box):
    from PIL import Image
    im = Image.open(img_path).convert("L")
    w, h = im.size
    x0, y0, x1, y1 = box
    crop = im.crop((int(x0 * w), int(y0 * h), int(x1 * w), int(y1 * h)))
    px = list(crop.getdata())
    return sum(px) / max(1, len(px))


def _cover_fit(c, img, W, H):
    from PIL import Image
    iw, ih = Image.open(img).size
    s = max(W / iw, H / ih)
    w, h = iw * s, ih * s
    c.drawImage(str(img), (W - w) / 2, (H - h) / 2, w, h)


def _rich_lines(c, text, highlight, font, size, width):
    """Word-wrap into lines of (word, is_highlight)."""
    hl = {w.lower().strip(".,!?\"'") for w in highlight}
    words, lines, cur, cur_w = text.split(), [], [], 0
    for w in words:
        is_h = w.lower().strip(".,!?\"'") in hl
        ww = c.stringWidth(w + " ", _REG["hand"] if is_h else font, size * (1.18 if is_h else 1))
        if cur and cur_w + ww > width:
            lines.append(cur)
            cur, cur_w = [], 0
        cur.append((w, is_h))
        cur_w += ww
    return lines + ([cur] if cur else [])


def story_page(c, img, day_label, title, story, highlight, prayer, prayer_source, side="top", folio=""):
    """One full-bleed page: painting, day label, title, story on the calm side, prayer panel at the bottom."""
    from reportlab.lib.colors import Color
    f = fonts()
    W, H = PAGE
    _cover_fit(c, img, W, H)
    box = {"top": (0.08, 0.06, 0.92, 0.36), "left": (0.05, 0.1, 0.48, 0.55), "right": (0.52, 0.1, 0.95, 0.55)}[side]
    dark_bg = _brightness(img, box) < 120
    ink = Color(1, 1, 1) if dark_bg else Color(.17, .13, .12)
    accent = Color(1, .83, .35) if dark_bg else Color(.13, .38, .62)
    x0, x1 = box[0] * W, box[2] * W
    size = 16.5
    lines = _rich_lines(c, story, highlight, f["serif"], size, x1 - x0)
    block = 56 + len(lines) * size * 1.42
    top = H - box[1] * H
    soft = Color(0, 0, 0, alpha=.30) if dark_bg else Color(1, .98, .94, alpha=.62)   # gentle wash, sized to the words
    c.setFillColor(soft)
    c.roundRect(x0 - 16, top - block - 8, x1 - x0 + 32, block + 16, 16, stroke=0, fill=1)
    y = top - 8
    c.setFillColor(accent)
    c.setFont(f["sans_m"], 8.5)
    c.drawString(x0, y - 4, day_label.upper())
    c.setFillColor(ink)
    c.setFont(f["serif_b"], 22)
    c.drawString(x0, y - 30, title)
    y -= 58
    for ln in lines:
        x = x0
        for w, is_h in ln:
            fn, sz = (f["hand"], size * 1.18) if is_h else (f["serif"], size)
            c.setFillColor(accent if is_h else ink)
            c.setFont(fn, sz)
            c.drawString(x, y, w)
            x += c.stringWidth(w + " ", fn, sz)
        y -= size * 1.42
    # prayer panel
    long_pr = len(prayer) > 200
    psize = 10.5 if long_pr else 12.5
    lines = _wrap(c, prayer, f["serif_i"], psize, W - 2 * 70)
    ph = 34 + len(lines) * psize * 1.35 + 18
    px, py = 46, 36
    c.setFillColor(Color(1, .985, .95, alpha=.9))
    c.setStrokeColor(Color(.78, .64, .36))
    c.setLineWidth(1.2)
    c.roundRect(px, py, W - 2 * px, ph, 14, stroke=1, fill=1)
    c.setFillColor(Color(.55, .4, .18))
    c.setFont(f["sans_m"], 8)
    c.drawCentredString(W / 2, py + ph - 18, "TONIGHT'S PRAYER")
    c.setFillColor(Color(.2, .15, .12))
    c.setFont(f["serif_i"], psize)
    yy = py + ph - 36
    for ln in lines:
        c.drawCentredString(W / 2, yy, ln)
        yy -= psize * 1.35
    c.setFont(f["sans_l"], 7.5)
    c.setFillColor(Color(.45, .38, .3))
    c.drawCentredString(W / 2, py + 9, prayer_source)
    if folio:
        c.setFont(f["sans_l"], 7.5)
        c.setFillColor(ink)
        c.drawCentredString(W / 2, 18, folio)
    c.showPage()


def _wrap(c, text, font, size, width):
    out, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if c.stringWidth(t, font, size) > width and cur:
            out.append(cur)
            cur = w
        else:
            cur = t
    return out + ([cur] if cur else [])


def cover(c, img, title, subtitle, author, imprint):
    from reportlab.lib.colors import Color
    f = fonts()
    W, H = PAGE
    _cover_fit(c, img, W, H)
    c.setFillColor(Color(.05, .05, .15, alpha=.35))
    c.rect(0, H - 175, W, 175, stroke=0, fill=1)
    c.setStrokeColor(Color(.12, .08, .25))
    c.setLineWidth(2.2)
    c.setFillColor(Color(1, .84, .2))
    tx = c.beginText()
    tx.setTextRenderMode(2)                                      # filled letters with a crisp dark outline
    tx.setFont(f["serif_b"], 48)
    tx.setTextOrigin((W - c.stringWidth(title.upper(), f["serif_b"], 48)) / 2, H - 92)
    tx.textLine(title.upper())
    tx.setTextRenderMode(0)
    c.drawText(tx)
    c.setFillColor(Color(1, 1, 1))
    c.setFont(f["serif_i"], 17)
    c.drawCentredString(W / 2, H - 128, subtitle)
    c.setFont(f["sans_m"], 11)
    c.setFillColor(Color(1, 1, 1))
    c.drawCentredString(W / 2, 40, f"{author}  ·  {imprint}")
    c.showPage()


def text_page(c, heading, paragraphs, footer_lines=()):
    from reportlab.lib.colors import Color
    f = fonts()
    W, H = PAGE
    c.setFillColor(Color(.99, .97, .93))
    c.rect(0, 0, W, H, stroke=0, fill=1)
    c.setFillColor(Color(.2, .15, .12))
    c.setFont(f["serif_b"], 24)
    c.drawCentredString(W / 2, H - 150, heading)
    y = H - 190
    for para in paragraphs:
        for ln in _wrap(c, para, f["serif"], 14, W - 160):
            c.setFont(f["serif"], 14)
            c.drawCentredString(W / 2, y, ln)
            y -= 21
        y -= 12
    c.setFont(f["sans_l"], 8)
    yy = 60
    for ln in footer_lines:
        c.drawCentredString(W / 2, yy, ln)
        yy -= 12
    c.showPage()
