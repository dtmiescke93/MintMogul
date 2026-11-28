"""Listing images that sell: what top Etsy/Amazon coloring-book listings show beyond a flat cover.

  mockup_book.png    the book as a real object (spine, page edges, soft shadow) on a brand-color background,
                     with a "30 Pages - Ages 3-7" badge. Square 2000 px (Etsy/Amazon/Shopify friendly).
  mockup_colored.png a "colored example": one real page from the book, half colored in like a child did it,
                     next to the clean page - shows buyers exactly what their kid will make.
  mockup_inside.png  "Look inside": six real pages in a grid.
All images are made from the book's own pages, so a listing never shows anything that isn't in the book.
"""
import random
from pathlib import Path

S = 2000


def _font(size, bold=True):
    from PIL import ImageFont
    for f in (("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"),
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except Exception:
            pass
    try:
        return ImageFont.load_default(size=size)
    except Exception:
        return ImageFont.load_default()


def _bg(palette):
    from PIL import Image
    import numpy as np
    a = np.array(palette[0][:3], float)
    b = np.array(palette[1][:3], float) if len(palette) > 1 else a
    a = a + (255 - a) * .72                                    # soft pastel version of the brand colors
    b = b + (255 - b) * .82
    t = np.linspace(0, 1, S)[:, None, None]
    img = (a * (1 - t) + b * t) * np.ones((S, S, 3))
    return Image.fromarray(img.clip(0, 255).astype("uint8"))


def _shadow(img, box, radius=40, offset=(30, 40), strength=110):
    from PIL import Image, ImageDraw, ImageFilter
    sh = Image.new("L", img.size, 0)
    x0, y0, x1, y1 = box
    ImageDraw.Draw(sh).rounded_rectangle((x0 + offset[0], y0 + offset[1], x1 + offset[0], y1 + offset[1]), 12, fill=strength)
    sh = sh.filter(ImageFilter.GaussianBlur(radius))
    black = Image.new("RGB", img.size, (30, 30, 40))
    img.paste(black, (0, 0), sh)


def _badge(img, text, xy, palette):
    from PIL import ImageDraw
    d = ImageDraw.Draw(img)
    f = _font(64)
    w = d.textlength(text, font=f)
    x, y = xy
    col = tuple(int(c) for c in palette[0][:3])
    d.rounded_rectangle((x - w / 2 - 50, y - 60, x + w / 2 + 50, y + 60), 60, fill=col, outline=(255, 255, 255), width=8)
    d.text((x, y), text, font=f, fill=(255, 255, 255), anchor="mm")


def book_mockup(cover_png, out, palette, pages=30, ages=None):
    from PIL import Image, ImageDraw
    img = _bg(palette)
    cov = Image.open(cover_png).convert("RGB")
    h = 1450
    w = int(cov.width * h / cov.height)
    cov = cov.resize((w, h), Image.LANCZOS)
    x0, y0 = (S - w) // 2 + 40, 190
    spine = 46
    _shadow(img, (x0 - spine, y0, x0 + w + 18, y0 + h))
    d = ImageDraw.Draw(img)
    for i in range(14):                                         # page edges peeking out on the right
        d.rectangle((x0 + w - 6 + i, y0 + 10 + i // 2, x0 + w - 5 + i, y0 + h - 8 - i // 2), fill=(245 - i * 3,) * 3)
    sc = tuple(max(0, int(c * .7)) for c in palette[0][:3])
    d.rectangle((x0 - spine, y0, x0, y0 + h), fill=sc)          # spine
    d.line((x0 - 6, y0, x0 - 6, y0 + h), fill=tuple(min(255, c + 60) for c in sc), width=4)
    img.paste(cov, (x0, y0))
    d.line((x0 + 18, y0, x0 + 18, y0 + h), fill=(0, 0, 0), width=2)   # hinge crease
    label = f"{pages} Pages" + (f"  •  Ages {ages[0]}-{ages[1]}" if ages else "")
    _badge(img, label, (S // 2, S - 150), palette)
    img.save(out, "PNG", optimize=True)
    return out


def color_in(page_png, palette, seed=0, fraction=1.0):
    """Color a line-art page like a child would: every enclosed space in the colored part gets a crayon color."""
    from PIL import Image
    import numpy as np
    from scipy import ndimage
    rng = random.Random(seed)
    g = np.asarray(Image.open(page_png).convert("L"))
    ink = g < 128
    lab, n = ndimage.label(~ink)
    out = np.stack([g, g, g], -1).astype(float)
    border = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}
    crayons = [(255, 179, 186), (255, 223, 128), (186, 255, 201), (186, 225, 255), (220, 190, 255), (255, 205, 160),
               (150, 220, 230), (255, 160, 200)] + [tuple(int(c) for c in p[:3]) for p in palette]
    sizes = ndimage.sum(np.ones_like(lab), lab, range(1, n + 1))
    cut = int(g.shape[1] * fraction)
    for i in range(1, n + 1):
        if i in border or sizes[i - 1] < 60:
            continue
        ys, xs = np.nonzero(lab == i)
        if xs.mean() > cut:
            continue
        c = np.array(rng.choice(crayons), float)
        tex = 1 - .08 * np.random.default_rng(seed + i).random(len(xs))       # slight crayon texture
        out[ys, xs] = c * tex[:, None]
    return Image.fromarray(out.clip(0, 255).astype("uint8"))


def colored_mockup(page_png, out, palette, seed=0):
    from PIL import Image, ImageDraw
    img = _bg(palette)
    clean = Image.open(page_png).convert("RGB")
    colored = color_in(page_png, palette, seed)
    h = 1300
    w = int(clean.width * h / clean.height)
    clean, colored = clean.resize((w, h), Image.LANCZOS), colored.resize((w, h), Image.LANCZOS)
    gap = 60
    x0 = (S - 2 * w - gap) // 2
    y0 = 330
    for k, pic in enumerate((clean, colored)):
        x = x0 + k * (w + gap)
        _shadow(img, (x, y0, x + w, y0 + h), 30, (18, 24), 90)
        img.paste(pic, (x, y0))
    d = ImageDraw.Draw(img)
    d.text((S // 2, 170), "Big, easy pages kids love to color", font=_font(78), fill=(40, 40, 60), anchor="mm")
    _badge(img, "Before  →  After", (S // 2, S - 150), palette)
    img.save(out, "PNG", optimize=True)
    return out


def inside_mockup(page_pngs, out, palette):
    from PIL import Image, ImageDraw
    img = _bg(palette)
    pics = [Image.open(p).convert("RGB") for p in page_pngs[:6]]
    if not pics:
        return None
    cols, rows = 3, 2
    cw = 540
    chh = int(pics[0].height * cw / pics[0].width)
    gx = (S - cols * cw) // (cols + 1)
    top = 300
    gy = (S - top - 120 - rows * chh) // (rows + 1)
    for i, p in enumerate(pics):
        x = gx + (i % cols) * (cw + gx)
        y = top + gy + (i // cols) * (chh + gy)
        _shadow(img, (x, y, x + cw, y + chh), 20, (10, 14), 80)
        img.paste(p.resize((cw, chh), Image.LANCZOS), (x, y))
    ImageDraw.Draw(img).text((S // 2, 170), "Look inside!", font=_font(110), fill=(40, 40, 60), anchor="mm")
    img.save(out, "PNG", optimize=True)
    return out


def make_all(build_dir, palette, pages=30, ages=None, seed=0):
    """Every mockup that can be made from the build; never fails the build (returns the files it made)."""
    d = Path(build_dir)
    made = []
    pal = [list(c) for c in palette] if palette else [[120, 160, 230], [250, 200, 120]]
    previews = sorted(str(p) for p in d.glob("page_*.png"))
    jobs = [("mockup_book.png", lambda o: book_mockup(d / "cover_front.png", o, pal, pages, ages), (d / "cover_front.png").exists()),
            ("mockup_colored.png", lambda o: colored_mockup(previews[min(1, len(previews) - 1)], o, pal, seed), bool(previews)),
            ("mockup_inside.png", lambda o: inside_mockup(previews, o, pal), len(previews) >= 3)]
    for name, fn, ok in jobs:
        if not ok:
            continue
        try:
            fn(d / name)
            made.append(name)
        except Exception:
            pass
    return made
