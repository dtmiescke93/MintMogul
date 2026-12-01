"""One drawing model, two renderers.

A Page is a list of vector primitives in points (612 x 792 for US Letter, y down):
  ("poly", pts, width, closed, dash)   ("circle", cx, cy, r, width)   ("ellipse", cx, cy, rx, ry, width)
  ("dot", cx, cy, r)                   ("text", x, y, size, str)  -> stroke font
  ("label", x, y, size, str, font)     -> real PDF font (Helvetica) in PDFs, stroke font in rasters
  ("fillrect", x, y, w, h, rgb)        ("image", path, x, y, w, h)  (JPEG, PDF only)
Renderers: PDF (vector, print-ready) and Raster (PNG/PPM for previews, covers and video frames).
Pure standard library.
"""
import math
import struct
import zlib

from . import font


def circle_pts(cx, cy, rx, ry=None, n=72, start=0.0, end=2 * math.pi):
    ry = rx if ry is None else ry
    return [(cx + rx * math.cos(start + (end - start) * i / n), cy + ry * math.sin(start + (end - start) * i / n))
            for i in range(n + 1)]


def ell(cx, cy, rx, ry, rot=0.0, n=48, start=0.0, end=2 * math.pi):
    """Points of a rotated ellipse (rot in degrees)."""
    a = math.radians(rot)
    ca, sa = math.cos(a), math.sin(a)
    out = []
    for i in range(n + 1):
        t = start + (end - start) * i / n
        x, y = rx * math.cos(t), ry * math.sin(t)
        out.append((cx + x * ca - y * sa, cy + x * sa + y * ca))
    return out


def bez(p0, p1, p2, p3, n=24):
    out = []
    for i in range(n + 1):
        t = i / n
        u = 1 - t
        out.append((u ** 3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t ** 3 * p3[0],
                    u ** 3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t ** 3 * p3[1]))
    return out


class Page:
    def __init__(self, w=612, h=792, bg=None):
        self.w, self.h, self.ops = w, h, []
        self.groups = []   # (start, end, tag) ranges of ops that belong to one removable prop
        if bg:
            self.ops.append(("fillrect", 0, 0, w, h, bg))

    def grouped(self, tag, fn, *a, **k):
        """Draw one object as a removable/movable group (the refiner can slide, shrink or remove it whole)."""
        start = len(self.ops)
        out = fn(self, *a, **k)
        if len(self.ops) > start:
            self.groups.append((start, len(self.ops), tag))
        return out

    def poly(self, pts, w=4, closed=False, dash=None):
        self.ops.append(("poly", [tuple(p) for p in pts], w, closed, dash))
        return self

    def line(self, x1, y1, x2, y2, w=4, dash=None):
        return self.poly([(x1, y1), (x2, y2)], w, False, dash)

    def circle(self, cx, cy, r, w=4):
        self.ops.append(("circle", cx, cy, r, w))
        return self

    def ellipse(self, cx, cy, rx, ry, w=4):
        self.ops.append(("ellipse", cx, cy, rx, ry, w))
        return self

    def rect(self, x, y, w_, h_, w=4):
        return self.poly([(x, y), (x + w_, y), (x + w_, y + h_), (x, y + h_)], w, True)

    def dot(self, cx, cy, r=3, color=None):
        self.ops.append(("dot", cx, cy, r) + ((tuple(color),) if color else ()))
        return self

    def shape(self, pts, w=4, fill=(255, 255, 255)):
        """Closed outline filled with `fill` (white by default) so it hides anything drawn behind it."""
        self.ops.append(("shape", [tuple(p) for p in pts], w, tuple(fill)))
        return self

    def text(self, x, y, size, s, w=None, dash=None, center=False):
        if center:
            x = x - font.width(s, size) / 2
        for st in font.strokes(s, x, y, size):
            self.poly(st, w or max(1.5, size / 7), False, dash)
        return self

    def label(self, x, y, size, s, bold=False, center=False):
        self.ops.append(("label", x, y, size, s, "F2" if bold else "F1", center))
        return self

    def bbox(self, start=0, end=None):
        xs, ys = [], []
        for op in self.ops[start:end]:
            k = op[0]
            if k in ("poly", "shape"):
                pts = op[1]
                pad = op[2] / 2
                xs += [x - pad for x, _ in pts] + [x + pad for x, _ in pts]
                ys += [y - pad for _, y in pts] + [y + pad for _, y in pts]
            elif k in ("circle", "dot"):
                rr = op[3] + (op[4] / 2 if k == "circle" and len(op) > 4 and not isinstance(op[4], tuple) else 0)
                xs += [op[1] - rr, op[1] + rr]
                ys += [op[2] - rr, op[2] + rr]
            elif k == "ellipse":
                xs += [op[1] - op[3], op[1] + op[3]]
                ys += [op[2] - op[4], op[2] + op[4]]
        if not xs:
            return None
        return (min(xs), min(ys), max(xs), max(ys))

    def fillrect(self, x, y, w_, h_, rgb):
        self.ops.append(("fillrect", x, y, w_, h_, rgb))
        return self

    def image(self, path, x, y, w_, h_):
        self.ops.append(("image", path, x, y, w_, h_))
        return self


# =============================================================== raster ====
class Raster:
    def __init__(self, w, h, bg=(255, 255, 255)):
        self.w, self.h = w, h
        self.px = bytearray(bytes(bg) * (w * h))
        self._discs = {}

    def _disc(self, r):
        r = max(0.5, r)
        key = round(r * 2) / 2
        if key not in self._discs:
            ri = int(math.ceil(key))
            self._discs[key] = [(dx, dy) for dy in range(-ri, ri + 1) for dx in range(-ri, ri + 1)
                                if dx * dx + dy * dy <= key * key + 0.25]
        return self._discs[key]

    def _spans(self, r):
        """The same disc as _disc(), as one (dy, dx_min, dx_max) run per row (a disc's rows are contiguous)."""
        r = max(0.5, r)
        key = ("spans", round(r * 2) / 2)
        if key not in self._discs:
            rows = {}
            for dx, dy in self._disc(r):
                lo, hi = rows.get(dy, (dx, dx))
                rows[dy] = (min(lo, dx), max(hi, dx))
            self._discs[key] = [(dy, lo, hi) for dy, (lo, hi) in sorted(rows.items())]
        return self._discs[key]

    def stamp(self, x, y, r, c):
        # Paints whole rows with one slice write instead of one pixel at a time: identical pixels,
        # many times faster (book builds were spending minutes here).
        w, h, px = self.w, self.h, self.px
        xi, yi = int(round(x)), int(round(y))
        cb = bytes(c)
        for dy, lo, hi in self._spans(r):
            Y = yi + dy
            if 0 <= Y < h:
                xa, xb = max(0, xi + lo), min(w - 1, xi + hi)
                if xa <= xb:
                    i = (Y * w + xa) * 3
                    px[i:i + (xb - xa + 1) * 3] = cb * (xb - xa + 1)

    def seg(self, x1, y1, x2, y2, r, c, dash=None, phase=0.0):
        L = math.hypot(x2 - x1, y2 - y1)
        step = max(0.6, r * 0.5)
        n = max(1, int(L / step))
        for i in range(n + 1):
            t = i / n
            if dash:
                pos = (phase + t * L) % (dash[0] + dash[1])
                if pos > dash[0]:
                    continue
            self.stamp(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, r, c)
        return phase + L

    def polyline(self, pts, r, c, closed=False, dash=None):
        pts = list(pts) + ([pts[0]] if closed else [])
        ph = 0.0
        for a, b in zip(pts, pts[1:]):
            ph = self.seg(a[0], a[1], b[0], b[1], r, c, dash, ph)

    def fill_rect(self, x, y, w, h, c):
        x0, y0 = max(0, int(x)), max(0, int(y))
        x1, y1 = min(self.w, int(x + w)), min(self.h, int(y + h))
        if x1 <= x0 or y1 <= y0:
            return
        row = bytes(c) * (x1 - x0)
        for yy in range(y0, y1):
            i = (yy * self.w + x0) * 3
            self.px[i:i + len(row)] = row

    def fill_poly(self, pts, c):
        if len(pts) < 3:
            return
        ys = [p[1] for p in pts]
        y0, y1 = max(0, int(min(ys))), min(self.h - 1, int(max(ys)) + 1)
        edges = list(zip(pts, pts[1:] + pts[:1]))
        cb = bytes(c)
        for y in range(y0, y1 + 1):
            yc = y + 0.5
            xs = []
            for (ax, ay), (bx, by) in edges:
                if (ay <= yc < by) or (by <= yc < ay):
                    xs.append(ax + (yc - ay) * (bx - ax) / (by - ay))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                xa, xb = max(0, int(math.ceil(xs[i] - 0.5))), min(self.w - 1, int(xs[i + 1] - 0.5))
                if xb >= xa:
                    j = (y * self.w + xa) * 3
                    self.px[j:j + (xb - xa + 1) * 3] = cb * (xb - xa + 1)

    def get(self, x, y):
        i = (y * self.w + x) * 3
        return tuple(self.px[i:i + 3])

    def flood(self, x, y, c, limit=None):
        """Scanline flood fill of the region containing (x, y). Returns filled pixel count."""
        w, h, px = self.w, self.h, self.px
        tgt = self.get(x, y)
        if tgt == tuple(c):
            return 0
        tb, cb = bytes(tgt), bytes(c)
        stack, n = [(x, y)], 0
        while stack:
            sx, sy = stack.pop()
            i = (sy * w + sx) * 3
            if px[i:i + 3] != tb:
                continue
            lx = sx
            while lx > 0 and px[(sy * w + lx - 1) * 3:(sy * w + lx) * 3] == tb:
                lx -= 1
            rx = sx
            while rx < w - 1 and px[(sy * w + rx + 1) * 3:(sy * w + rx + 2) * 3] == tb:
                rx += 1
            px[(sy * w + lx) * 3:(sy * w + rx + 1) * 3] = cb * (rx - lx + 1)
            n += rx - lx + 1
            if limit and n > limit:
                return n
            for ny in (sy - 1, sy + 1):
                if 0 <= ny < h:
                    xx = lx
                    while xx <= rx:
                        j = (ny * w + xx) * 3
                        if px[j:j + 3] == tb:
                            stack.append((xx, ny))
                            while xx <= rx and px[(ny * w + xx) * 3:(ny * w + xx + 1) * 3] == tb:
                                xx += 1
                        xx += 1
        return n

    def region_size(self, x, y, limit):
        """Size of the white region at (x,y) without changing it (fill with a probe colour, then restore)."""
        probe = (1, 2, 3)
        orig = self.get(x, y)
        n = self.flood(x, y, probe, limit)
        self.flood(x, y, orig)
        return n

    def blit(self, other, ox, oy, scale=1.0):
        """Nearest-neighbour paste of another raster (scaled)."""
        tw, th = int(other.w * scale), int(other.h * scale)
        for y in range(max(0, oy), min(self.h, oy + th)):
            sy = int((y - oy) / scale)
            if sy >= other.h:
                continue
            xs = range(max(0, ox), min(self.w, ox + tw))
            if not xs:
                continue
            row = bytearray()
            src = other.px
            base = sy * other.w
            for x in xs:
                sx = min(other.w - 1, int((x - ox) / scale))
                k = (base + sx) * 3
                row += src[k:k + 3]
            i = (y * self.w + xs[0]) * 3
            self.px[i:i + len(row)] = row

    def text(self, x, y, size, s, c=(0, 0, 0), center=False, w=None):
        if center:
            x -= font.width(s, size) / 2
        for st in font.strokes(s, x, y, size):
            self.polyline(st, (w or max(1.2, size / 7)) / 2, c)

    def save_png(self, path):
        raw = bytearray()
        rowlen = self.w * 3
        for y in range(self.h):
            raw.append(0)
            raw += self.px[y * rowlen:(y + 1) * rowlen]

        def chunk(t, d):
            return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
        with open(path, "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", self.w, self.h, 8, 2, 0, 0, 0))
                    + chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b""))
        return path

    def save_ppm(self, path):
        with open(path, "wb") as f:
            f.write(f"P6 {self.w} {self.h} 255\n".encode() + bytes(self.px))
        return path


def render_raster(page, width_px, color=(0, 0, 0), bg=(255, 255, 255)):
    s = width_px / page.w
    r = Raster(int(page.w * s), int(page.h * s), bg)
    for op in page.ops:
        k = op[0]
        if k == "fillrect":
            r.fill_rect(op[1] * s, op[2] * s, op[3] * s, op[4] * s, op[5])
        elif k == "poly":
            r.polyline([(x * s, y * s) for x, y in op[1]], max(0.6, op[2] * s / 2), color, op[3],
                       (op[4][0] * s, op[4][1] * s) if op[4] else None)
        elif k == "circle":
            r.polyline([(x * s, y * s) for x, y in circle_pts(op[1], op[2], op[3])], max(0.6, op[4] * s / 2), color)
        elif k == "ellipse":
            r.polyline([(x * s, y * s) for x, y in circle_pts(op[1], op[2], op[3], op[4])], max(0.6, op[5] * s / 2), color)
        elif k == "dot":
            r.stamp(op[1] * s, op[2] * s, op[3] * s, op[4] if len(op) > 4 else color)
        elif k == "shape":
            pts = [(x * s, y * s) for x, y in op[1]]
            r.fill_poly(pts, op[3])
            r.polyline(pts, max(0.6, op[2] * s / 2), color, True)
        elif k == "label":
            x, y, size, txt, _, center = op[1], op[2], op[3], op[4], op[5], op[6]
            r.text(x * s, (y - size * 0.75) * s, size * 0.75 * s, txt, color, center)
    return r


# ================================================================== pdf ====
def _esc(s):
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("latin-1", "replace").decode("latin-1")


def _jpeg_size(data):
    i = 2
    while i < len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        m = data[i + 1]
        if m in (0xC0, 0xC1, 0xC2):
            h, w = struct.unpack(">HH", data[i + 5:i + 9])
            return w, h
        i += 2 + struct.unpack(">H", data[i + 2:i + 4])[0]
    return 0, 0


def write_pdf(pages, path, title="", author=""):
    """Vector PDF, one page per Page (each Page may have its own size). Standard fonts only (no embedding)."""
    objs = []

    def add(b):
        objs.append(b if isinstance(b, bytes) else b.encode("latin-1"))
        return len(objs)
    cat = add("")
    pages_id = add("")
    f1 = add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    f2 = add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
    kids = []
    for pg in pages:
        H = pg.h
        cs = ["1 J 1 j 0 G"]
        imgs = {}
        for op in pg.ops:
            k = op[0]
            if k == "fillrect":
                c = op[5]
                cs.append(f"{c[0]/255:.3f} {c[1]/255:.3f} {c[2]/255:.3f} rg {op[1]:.2f} {H-op[2]-op[4]:.2f} {op[3]:.2f} {op[4]:.2f} re f")
            elif k in ("poly", "circle", "ellipse"):
                if k == "poly":
                    pts, w, closed, dash = op[1], op[2], op[3], op[4]
                else:
                    pts = circle_pts(op[1], op[2], op[3], op[4] if k == "ellipse" else None)
                    w, closed, dash = (op[5] if k == "ellipse" else op[4]), True, None
                if len(pts) < 2:
                    continue
                d = f"[{dash[0]:.1f} {dash[1]:.1f}] 0 d" if dash else "[] 0 d"
                path_s = f"{pts[0][0]:.2f} {H-pts[0][1]:.2f} m " + " ".join(f"{x:.2f} {H-y:.2f} l" for x, y in pts[1:])
                cs.append(f"{d} {w:.2f} w {path_s}{' h' if closed else ''} S")
            elif k == "shape":
                pts, w, fc = op[1], op[2], op[3]
                if len(pts) < 3:
                    continue
                path_s = f"{pts[0][0]:.2f} {H-pts[0][1]:.2f} m " + " ".join(f"{x:.2f} {H-y:.2f} l" for x, y in pts[1:])
                cs.append(f"[] 0 d {fc[0]/255:.3f} {fc[1]/255:.3f} {fc[2]/255:.3f} rg {w:.2f} w {path_s} h B")
            elif k == "dot":
                cx, cy, r = op[1], H - op[2], op[3]
                kk = 0.5523 * r
                dc = op[4] if len(op) > 4 else (0, 0, 0)
                cs.append(f"{dc[0]/255:.3f} {dc[1]/255:.3f} {dc[2]/255:.3f} rg {cx+r:.2f} {cy:.2f} m {cx+r:.2f} {cy+kk:.2f} {cx+kk:.2f} {cy+r:.2f} {cx:.2f} {cy+r:.2f} c "
                          f"{cx-kk:.2f} {cy+r:.2f} {cx-r:.2f} {cy+kk:.2f} {cx-r:.2f} {cy:.2f} c "
                          f"{cx-r:.2f} {cy-kk:.2f} {cx-kk:.2f} {cy-r:.2f} {cx:.2f} {cy-r:.2f} c "
                          f"{cx+kk:.2f} {cy-r:.2f} {cx+r:.2f} {cy-kk:.2f} {cx+r:.2f} {cy:.2f} c f")
            elif k == "label":
                x, y, size, txt, fnt, center = op[1:7]
                if center:   # approximate Helvetica width (0.5em avg, 0.55 bold)
                    x -= len(txt) * size * (0.55 if fnt == "F2" else 0.5) / 2
                cs.append(f"0 g BT /{fnt} {size:.1f} Tf {x:.2f} {H-y:.2f} Td ({_esc(txt)}) Tj ET")
            elif k == "image":
                p, x, y, w, h = op[1:6]
                try:
                    data = open(p, "rb").read()
                except OSError:
                    continue
                iw, ih = _jpeg_size(data)
                if not iw:
                    continue
                name = f"Im{len(imgs) + 1}"
                imgs[name] = add(f"<< /Type /XObject /Subtype /Image /Width {iw} /Height {ih} /ColorSpace /DeviceRGB "
                                 f"/BitsPerComponent 8 /Filter /DCTDecode /Length {len(data)} >>\nstream\n".encode() + data + b"\nendstream")
                cs.append(f"q {w:.2f} 0 0 {h:.2f} {x:.2f} {H-y-h:.2f} cm /{name} Do Q")
        stream = zlib.compress("\n".join(cs).encode("latin-1", "replace"))
        content = add(f"<< /Length {len(stream)} /Filter /FlateDecode >>\nstream\n".encode() + stream + b"\nendstream")
        xo = " /XObject << " + " ".join(f"/{n} {i} 0 R" for n, i in imgs.items()) + " >>" if imgs else ""
        kids.append(add(f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 {pg.w:.2f} {pg.h:.2f}] "
                        f"/Resources << /Font << /F1 {f1} 0 R /F2 {f2} 0 R >>{xo} >> /Contents {content} 0 R >>"))
    objs[cat - 1] = f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode()
    objs[pages_id - 1] = f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>".encode()
    info = add(f"<< /Title ({_esc(title)}) /Author ({_esc(author)}) /Producer (MIDAS Studio) >>")
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offs = []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs)+1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
    out += f"trailer\n<< /Size {len(objs)+1} /Root {cat} 0 R /Info {info} 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    with open(path, "wb") as f:
        f.write(out)
    return path
