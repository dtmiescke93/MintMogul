"""Picture -> coloring page.

Takes any colorful kids' illustration (AI-generated or otherwise) and turns it into clean coloring-book line art:

  1. flatten   - smooth away texture, shading and noise (median + mode filters)
  2. quantize  - reduce to a small palette (fewer colors for younger kids)
  3. regions   - every patch of one color becomes a region
  4. simplify  - regions too small to color (for the age) are merged into the neighbour they touch most;
                 for toddlers the background is collapsed to one plain space ("remove what isn't needed")
  5. outline   - lines are drawn only where two regions meet, so every space is closed by construction
  6. refine    - lines are smoothed (no jaggies) and thickened to the age's line weight
  7. fit       - trimmed and placed in the page's art box at 300 DPI (KDP minimum)
The full-color original is kept: it becomes the cover art / color guide.
"""
import io

import numpy as np
from PIL import Image, ImageFilter
from scipy import ndimage

DPI = 300
ART_W_IN, ART_H_IN = 7.6, 9.0

AGE = {   # palette size, min space (sq in at print size), line px at 300dpi, collapse background, max regions,
          # detail = share of the strongest texture edges drawn as thin interior lines (fur, feathers, wood grain)
    "toddler":   dict(colors=6, min_in2=0.30, line=13, collapse_bg=True, max_regions=24, detail=0),
    "preschool": dict(colors=9, min_in2=0.12, line=10, collapse_bg=False, max_regions=45, detail=0),
    "early":     dict(colors=13, min_in2=0.06, line=7, collapse_bg=False, max_regions=90, detail=2.5),
    "older":     dict(colors=18, min_in2=0.03, line=5, collapse_bg=False, max_regions=170, detail=4.5),
}


def _detail_lines(im, edge, pct, min_len):
    """Thin interior lines that make a picture read as real (fur strands, feather rows, bark, folds), taken from the
    source picture's own texture: a black top-hat finds thin dark strokes as ONE line each (an edge detector would
    draw both sides of every strand), only the strongest pct %, only long strokes, never on top of an outline."""
    lum = np.array(im.convert("L")).astype(float)
    g = ndimage.gaussian_filter(lum, 1.0)
    hat = ndimage.grey_closing(g, size=(11, 11)) - g                         # how much darker than its surroundings
    thr = np.percentile(hat, 100 - pct)
    e = hat > max(thr, 14)
    near = ndimage.binary_dilation(edge, iterations=8)                       # region borders are already lines
    near |= ndimage.binary_dilation(lum < 95, iterations=7)                  # so are the source's own dark outlines
    e &= ~near
    e = ndimage.binary_opening(e, iterations=1)                              # no specks
    l, n = ndimage.label(e, structure=np.ones((3, 3)))
    if not n:
        return e
    ext = ndimage.find_objects(l)
    keep = [i + 1 for i, sl in enumerate(ext) if max(sl[0].stop - sl[0].start, sl[1].stop - sl[1].start) >= min_len]
    return np.isin(l, keep)


def _drop_pinching(detail, ink, min_px):
    """Remove every detail stroke that walls off a space too small to color (the line art stays colorable)."""
    l, n = ndimage.label(detail, structure=np.ones((3, 3)))
    for _ in range(3):
        space, k = ndimage.label(~(ink | (l > 0)))
        if not k:
            break
        sizes = ndimage.sum(np.ones_like(space), space, range(1, k + 1))
        tiny = np.isin(space, 1 + np.flatnonzero(sizes < min_px))
        if not tiny.any():
            break
        bad = np.unique(l[ndimage.binary_dilation(tiny, iterations=2)])
        bad = bad[bad > 0]
        if not len(bad):
            break
        l[np.isin(l, bad)] = 0
    return l > 0


def _load(src):
    if isinstance(src, (bytes, bytearray)):
        return Image.open(io.BytesIO(src)).convert("RGB")
    if isinstance(src, Image.Image):
        return src.convert("RGB")
    return Image.open(src).convert("RGB")


def _relabel(lab):
    u, inv = np.unique(lab, return_inverse=True)
    return inv.reshape(lab.shape).astype(np.int32) + 1


def _pairs(lab):
    a = np.concatenate([lab[:, 1:].ravel(), lab[1:, :].ravel()])
    b = np.concatenate([lab[:, :-1].ravel(), lab[:-1, :].ravel()])
    m = a != b
    p = np.stack([np.minimum(a[m], b[m]), np.maximum(a[m], b[m])], 1)
    return np.unique(p, axis=0) if len(p) else p


def _merge_similar(lab, rgb, thresh):
    """Neighbouring regions with nearly the same color are one thing (shading bands, gradients): merge them."""
    lab = _relabel(lab)
    n = int(lab.max())
    ids = np.arange(1, n + 1)
    mean = np.stack([ndimage.mean(rgb[..., c], lab, ids) for c in range(3)], 1)
    parent = list(range(n + 1))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    lum = mean.mean(1)
    for a, b in _pairs(lab):
        if lum[a - 1] < 75 or lum[b - 1] < 75:      # ink (outlines, eyes) is never merged with color
            continue
        if np.abs(mean[a - 1] - mean[b - 1]).sum() < thresh:
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[rb] = ra
    lut = np.array([find(i) for i in range(n + 1)])
    return _relabel(lut[lab])


def _merge_list(lab, small):
    """Merge each listed region into the neighbour it shares the longest border with."""
    objs = ndimage.find_objects(lab)
    for i in small:
        sl = objs[i - 1] if 0 < i <= len(objs) else None
        if sl is None:
            continue
        y0, y1 = max(0, sl[0].start - 1), min(lab.shape[0], sl[0].stop + 1)
        x0, x1 = max(0, sl[1].start - 1), min(lab.shape[1], sl[1].stop + 1)
        sub = lab[y0:y1, x0:x1]
        m = sub == i
        if not m.any():
            continue
        ring = ndimage.binary_dilation(m) & ~m
        nb = sub[ring]
        nb = nb[(nb != i) & (nb > 0)]
        if nb.size:
            sub[m] = np.bincount(nb).argmax()
    return lab


def _merge_small(lab, n, min_px, max_regions):
    """Merge every region smaller than min_px into the neighbour it shares the longest border with,
    then keep merging the smallest until at most max_regions remain."""
    for _round in range(6):
        sizes = np.bincount(lab.ravel(), minlength=n + 1)
        ids = np.argsort(sizes)
        live = [i for i in ids if i > 0 and sizes[i] > 0]
        too_many = max(0, len(live) - max_regions)
        small = [i for i in live if sizes[i] < min_px]
        if too_many > len(small):
            small = live[:too_many]
        if not small:
            break
        objs = ndimage.find_objects(lab)
        changed = False
        for i in small:
            sl = objs[i - 1] if i - 1 < len(objs) else None
            if sl is None:
                continue
            y0, y1 = max(0, sl[0].start - 1), min(lab.shape[0], sl[0].stop + 1)
            x0, x1 = max(0, sl[1].start - 1), min(lab.shape[1], sl[1].stop + 1)
            sub = lab[y0:y1, x0:x1]
            m = sub == i
            if not m.any():
                continue
            ring = ndimage.binary_dilation(m) & ~m
            nb = sub[ring]
            nb = nb[(nb != i) & (nb > 0)]
            if nb.size == 0:
                continue
            target = np.bincount(nb).argmax()
            sub[m] = target
            changed = True
        if not changed:
            break
    return lab


def _absorb_thin(lab, rgb, px_per_in, min_px, keep_features=True):
    """Thin strips (outlines drawn in the source, highlights, band edges) are borders, not spaces to color.
    Thinness = average width 2*area/perimeter, so a connected outline network is caught too. Every thin pixel
    goes to the nearest real region, so the new line sits exactly where the old one was. Small round dark blobs
    (eyes, noses) are returned as a 'feature' mask to be printed solid black, like kawaii books do."""
    lab = _relabel(lab)
    ids = np.arange(1, int(lab.max()) + 1)
    bd = np.zeros(lab.shape, bool)
    bd[:, 1:] |= lab[:, 1:] != lab[:, :-1]
    bd[:, :-1] |= lab[:, :-1] != lab[:, 1:]
    bd[1:, :] |= lab[1:, :] != lab[:-1, :]
    bd[:-1, :] |= lab[:-1, :] != lab[1:, :]
    size = ndimage.sum(np.ones(lab.shape), lab, ids)
    perim = ndimage.sum(bd, lab, ids)
    width = 2 * size / np.maximum(perim, 1)
    lum = ndimage.mean(rgb.mean(2), lab, ids)
    thin_px = px_per_in * 0.06
    dark = lum < 75
    compact = size / (np.pi * np.maximum(width, 1) ** 2) < 2.5          # disc-like (eyes), not line-like
    is_feat = dark & compact & (size > px_per_in ** 2 * 0.012) & (size < max(min_px * 1.5, px_per_in ** 2 * 0.25))
    outline = (width < thin_px) | (dark & ~is_feat & (width < px_per_in * 0.16))   # ink lines drawn in the source
    thin = ids[outline]
    feat_ids = []
    if keep_features:                       # an eye sits INSIDE one region; a blob where outlines meet does not
        objs = ndimage.find_objects(lab)
        for i in ids[is_feat]:
            sl = objs[i - 1]
            y0, y1 = max(0, sl[0].start - 2), min(lab.shape[0], sl[0].stop + 2)
            x0, x1 = max(0, sl[1].start - 2), min(lab.shape[1], sl[1].stop + 2)
            sub = lab[y0:y1, x0:x1]
            m = ndimage.binary_fill_holes(sub == i)          # an eye's highlight is part of the eye
            nb = sub[ndimage.binary_dilation(m, iterations=2) & ~m]
            nb = nb[~np.isin(nb, thin)]
            if nb.size and np.bincount(nb).max() / nb.size > .85:
                feat_ids.append(int(i))
    feat_ids = np.array(feat_ids, int)
    feature = np.isin(lab, feat_ids)
    absorb = np.isin(lab, np.concatenate([thin, feat_ids]))
    if absorb.any() and (~absorb).any():
        _, (iy, ix) = ndimage.distance_transform_edt(absorb, return_indices=True)
        lab = lab[iy, ix]
    return lab, feature


def trace(src, age_profile="preschool", out_path=None, color_out=None):
    """Return (PIL line-art page, info). Optionally saves the page (JPEG/PNG) and the flattened color version."""
    cfg = AGE[age_profile]
    im = _load(src)
    W = 1100                                                     # working resolution
    im = im.resize((W, int(im.height * W / im.width)), Image.LANCZOS)
    # 1. flatten texture / shading
    flat = im.filter(ImageFilter.MedianFilter(7)).filter(ImageFilter.ModeFilter(7))
    # 2. quantize
    q = flat.quantize(colors=cfg["colors"], method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    q = q.filter(ImageFilter.ModeFilter(5))
    idx = np.array(q)
    pal = np.array(q.getpalette()[:cfg["colors"] * 3]).reshape(-1, 3)
    # 3. regions: connected patches of one color
    lab = np.zeros(idx.shape, dtype=np.int32)
    n = 0
    for c in np.unique(idx):
        l, k = ndimage.label(idx == c)
        lab[l > 0] = l[l > 0] + n
        n += k
    # 4. simplify for the age
    px_per_in = W / ART_W_IN
    min_px = int(cfg["min_in2"] * px_per_in ** 2)
    if cfg["collapse_bg"]:                                       # toddlers: one plain background space
        border = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
        sizes = np.bincount(lab.ravel())
        big_border = [b for b in border if sizes[b] > .02 * lab.size]
        if big_border:
            bg = max(big_border, key=lambda b: sizes[b])
            for b in big_border:
                lab[lab == b] = bg
    rgb = np.array(flat).astype(float)
    lab = _merge_similar(lab, rgb, 60)              # shading bands (never dark ink): one region each
    lab, feature = _absorb_thin(lab, rgb, px_per_in, min_px, keep_features=True)
    # regions that a source outline separated stay separate (a drawn line is a real border), so no re-merging
    lab = _relabel(lab)
    lab = _merge_small(lab, int(lab.max()), min_px, cfg["max_regions"])
    # smooth region borders (majority vote) so lines come out clean, not ragged
    lab = _relabel(lab)
    if lab.max() < 255:
        lab = np.array(Image.fromarray(lab.astype("uint8")).filter(ImageFilter.ModeFilter(9))).astype(np.int32)
    # 5. outline where regions meet (+ the outside edge of the drawing)
    edge = np.zeros(lab.shape, bool)
    edge[:, 1:] |= lab[:, 1:] != lab[:, :-1]
    edge[1:, :] |= lab[1:, :] != lab[:-1, :]
    # 6. refine: smooth jaggies, then thicken to the age's line weight (at print scale)
    scale = (ART_W_IN * DPI) / W
    big = Image.fromarray((edge * 255).astype("uint8")).resize(
        (int(lab.shape[1] * scale), int(lab.shape[0] * scale)), Image.BILINEAR)
    big = big.filter(ImageFilter.GaussianBlur(2.2))
    ink = np.array(big) > 60
    ink = ndimage.binary_dilation(ink, iterations=max(1, cfg["line"] // 2 - 2))
    ink = np.array(Image.fromarray((ink * 255).astype("uint8")).filter(ImageFilter.GaussianBlur(1.6))) > 127
    if cfg.get("detail"):                                        # realism: texture strokes, thinner than outlines
        det = _detail_lines(im, edge, cfg["detail"], min_len=int(W * .025))
        if det.any():
            db = Image.fromarray((det * 255).astype("uint8")).resize((ink.shape[1], ink.shape[0]), Image.BILINEAR)
            db = np.array(db.filter(ImageFilter.GaussianBlur(1.2))) > 90
            if int(scale) > 1:                                   # texture strokes stay thinner than outlines
                thin = ndimage.binary_erosion(db, iterations=int(scale) - 1)
                db = thin if thin.sum() > db.sum() * .2 else db
            db &= ~ink
            db = _drop_pinching(db, ink, int(min_px * scale * scale))
            ink |= db
    if feature.any():                                            # eyes etc. as solid black shapes
        fb = Image.fromarray((feature * 255).astype("uint8")).resize((ink.shape[1], ink.shape[0]), Image.BILINEAR)
        ink |= np.array(fb.filter(ImageFilter.GaussianBlur(1.5))) > 127
    # 7. fit into the art box, centered
    box_w, box_h = int(ART_W_IN * DPI), int(ART_H_IN * DPI)
    page = Image.fromarray(np.where(ink, 0, 255).astype("uint8"))
    k = min(box_w / page.width, box_h / page.height)
    page = page.resize((int(page.width * k), int(page.height * k)), Image.LANCZOS)
    canvas = Image.new("L", (box_w, box_h), 255)
    canvas.paste(page, ((box_w - page.width) // 2, (box_h - page.height) // 2))
    canvas = canvas.point(lambda v: 0 if v < 128 else 255)
    if out_path:
        canvas.convert("RGB").save(out_path, "JPEG" if str(out_path).lower().endswith(".jpg") else "PNG", quality=95, dpi=(DPI, DPI))
    if color_out:                                                # flattened full-color version (cover / color guide)
        Image.fromarray(pal[np.clip(idx, 0, len(pal) - 1)].astype("uint8")).save(color_out)
    return canvas, {"regions": int(len(np.unique(lab))), "palette": int(cfg["colors"])}
