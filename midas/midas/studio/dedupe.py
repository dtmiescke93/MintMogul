"""Duplicate-page guard.

Every page gets a visual fingerprint: the art area rendered small (36 x 44 px, caption and frame cut off)
as a bitmap of ink. Two pages are duplicates when their ink overlaps too much (Jaccard similarity).
Used three ways:
  * inside a book: a page too similar to an earlier one is redrawn (new pose / side / scene / layout)
    or replaced by a different story beat - a book never contains the same picture twice
  * across the catalog: books on the same theme avoid pages already published in earlier books
    (Amazon and Etsy penalise duplicate content)
  * the final book is audited and the result stored with the build
"""
from .draw import render_raster

W, H = 36, 44
THRESH = 0.50          # ink overlap above this = looks like the same picture to a parent (calibrated by eye)


def fingerprint(page):
    r = render_raster(page, 72)
    x0, x1 = int(r.w * .08), int(r.w * .92)
    y0, y1 = int(r.h * .07), int(r.h * .86)
    bits = 0
    n = 0
    for gy in range(H):
        for gx in range(W):
            x = x0 + (x1 - x0) * gx // W
            y = y0 + (y1 - y0) * gy // H
            i = (y * r.w + x) * 3
            ink = r.px[i] < 200 or r.px[i + 1] < 200 or r.px[i + 2] < 200
            # a 2x2 neighbourhood: tolerant to tiny shifts of the same drawing
            if not ink and x + 1 < r.w and y + 1 < r.h:
                j = ((y + 1) * r.w + x + 1) * 3
                ink = r.px[j] < 200
            if ink:
                bits |= 1 << n
            n += 1
    return bits


def similarity(a, b):
    u = bin(a | b).count("1")
    return bin(a & b).count("1") / u if u else 1.0


def most_similar(fp, fps):
    best = 0.0
    for f in fps:
        s = similarity(fp, f)
        if s > best:
            best = s
    return best


def audit(pages, thresh=THRESH):
    """Return list of (i, j, similarity) for any pair of pages that look the same."""
    fps = [fingerprint(p) for p in pages]
    bad = []
    for i in range(len(fps)):
        for j in range(i):
            s = similarity(fps[i], fps[j])
            if s >= thresh:
                bad.append((j, i, round(s, 3)))
    return bad, fps
