"""Render every public page with a sample book into a folder, so browsers can test it without the live database.

    python3 tools/site-quality/render.py OUT_DIR      -> OUT_DIR/books/index.html, OUT_DIR/books/<slug>/index.html,
                                                        OUT_DIR/pub/<token>/*.jpg, OUT_DIR/public-site/... ; exit 1 on lint errors

The site-quality workflow then serves OUT_DIR and runs Lighthouse (speed, SEO, best practices, accessibility),
axe (accessibility rules) and Playwright screenshots (phone + desktop). webkit.lint runs here first (no browser).
"""
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "midas"))

import midas.db as D            # noqa: E402
import midas.engine as E        # noqa: E402
from midas import site, webkit  # noqa: E402


def build(out):
    from PIL import Image, ImageDraw
    out = Path(out)
    shutil.rmtree(out, ignore_errors=True)
    book = out / "_book"
    book.mkdir(parents=True)
    cover = Image.new("RGB", (1275, 1650), (250, 214, 140))
    ImageDraw.Draw(cover).ellipse((340, 420, 940, 1020), fill=(255, 176, 0), outline=(40, 30, 60), width=14)
    cover.save(book / "cover_front.png")
    for i in range(1, 5):
        pg = Image.new("L", (1275, 1650), 255)
        ImageDraw.Draw(pg).rectangle((200 + i * 20, 300, 1075 - i * 20, 1350), outline=0, width=12)
        pg.save(book / f"page_{i:02d}.png")

    db = D.DB(":memory:", quiet=True)
    D._db = db
    E._engine = None
    eng = E.Engine(db=db, lab=True, seed=1, overrides={"evolve_enabled": False})
    oid = db.insert("opportunities", title="Farm Friends Coloring Book for Kids", avenue="kdp_books", niche="parents",
                    source="sample", score=.8, est_price=7.99, status="queued", reason="sample")
    pid = eng.launch(db.one("SELECT * FROM opportunities WHERE id=?", (oid,)))
    db.update("products", pid, listing_url="https://www.amazon.com/dp/B0SAMPLE")
    db.insert("builds", build_id="sample", product_id=pid, token="sample", kind="story_coloring",
              title="Farm Friends Coloring Book for Kids", pages=68, dir=str(book), status="ready", videos="[]",
              listing=json.dumps({"ages": [3, 6], "art_pages": 30, "subtitle": "Cows, pigs and a very busy rooster",
                                  "amazon_kdp": {"list_price_usd": 7.99, "description_html": "<p>Thirty big, bold farm pages.</p>"}}))
    problems = {}
    for path in site.urls(db):
        code, html = site.render(db, path)
        dst = out / path.strip("/") / "index.html"
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(html)
        problems[path] = webkit.lint(html)
    pub = out / "pub" / "sample"
    pub.mkdir(parents=True)
    for f in book.glob("preview_*.jpg"):
        shutil.copy(f, pub / f.name)
    if (ROOT / "public-site").is_dir():
        shutil.copytree(ROOT / "public-site", out / "public-site")
    shutil.rmtree(book)
    return problems


if __name__ == "__main__":
    probs = build(sys.argv[1] if len(sys.argv) > 1 else "site-out")
    bad = {p: v for p, v in probs.items() if v}
    for p, v in probs.items():
        print(("OK   " if not v else "FIX  ") + p + ("" if not v else ": " + "; ".join(v)))
    sys.exit(1 if bad else 0)
