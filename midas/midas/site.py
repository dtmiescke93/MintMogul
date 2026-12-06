"""The Wigglebee Books store: a fast public catalog that sells the printed books (print on demand).

Every book gets its own page with SALES PICTURES ONLY: the cover plus 3 sample pages, shrunk and stamped "SAMPLE" so
they show what's inside but are useless to print. Nothing is given away. "Buy" goes to where the book is printed on
demand after payment: Amazon (KDP prints and ships each order) and/or your own shop (paid orders go to the Lulu printer
automatically; see studio/manager.route_shopify_orders).

    search "dinosaur coloring book" -> book page -> buy -> printer prints and ships that one copy
    parents can join the new-books list (18+, consent) -> n8n welcome series -> buy
    Search Console queries + parents' replies (n8n) -> new book ideas -> new books -> new pages -> more searches ...

Server-rendered, no JavaScript needed, schema.org Book/Product data, /sitemap.xml and instant IndexNow pings.
Product brand only (Wigglebee Books); the owner's software name never appears.
"""
import html
import json
import re
import secrets
import time
import urllib.request
from pathlib import Path

from . import config, webkit

SAMPLES = 3
IMPRINT = "Wigglebee Books"
PREVIEW_W = 640                                  # sales-picture width: clear on a phone, too small to print a page from
STYLE = webkit.css("wigglebee")                  # shared design system (webkit.py); kept as a name for old callers


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")[:80]


def _esc(s):
    return html.escape(str(s or ""), quote=True)


def _base():
    return (config.secret("SITE_URL") or config.secret("PUBLIC_URL") or "").rstrip("/")


def _font(size):
    from PIL import ImageFont
    for f in ("DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except Exception:
            pass
    try:
        return ImageFont.load_default(size=size)
    except Exception:
        return ImageFont.load_default()


def make_preview(src, dst, stamp=True):
    """Sales picture: shrunk to PREVIEW_W px wide (about 75 dpi on a letter page) and, for interior pages, stamped
    SAMPLE across the art in light gray, so it sells the book but can't be printed as a usable page."""
    from PIL import Image, ImageDraw
    im = Image.open(src).convert("RGB")
    im.thumbnail((PREVIEW_W, PREVIEW_W * 2), Image.LANCZOS)
    if stamp:
        layer = Image.new("L", (im.width * 2, im.height * 2), 0)
        d = ImageDraw.Draw(layer)
        f = _font(max(18, im.width // 14))
        for y in range(0, layer.height, im.width // 3):
            for x in range(-im.width, layer.width, im.width // 2 + 40):
                d.text((x + (y // 3) % 200, y), "SAMPLE", font=f, fill=110)
        layer = layer.rotate(30, resample=Image.BILINEAR).crop((im.width // 2, im.height // 2, im.width // 2 + im.width, im.height // 2 + im.height))
        gray = Image.new("RGB", im.size, (150, 150, 165))
        im = Image.composite(gray, im, layer)
        ImageDraw.Draw(im).text((im.width // 2, im.height - 14), f"Sample page · {IMPRINT}", font=_font(14), fill=(120, 120, 135), anchor="ms")
    im.save(dst, "JPEG", quality=78)
    return dst


def _previews(d):
    """preview_cover.jpg + preview_1..3.jpg (made once per book, cached in the book's folder)."""
    out = []
    cover = d / "cover_front.png"
    if cover.exists():
        p = d / "preview_cover.jpg"
        if not p.exists():
            make_preview(cover, p, stamp=False)
        out.append(p.name)
    for i, src in enumerate(sorted(d.glob("page_*.png"))[:SAMPLES], 1):
        p = d / f"preview_{i}.jpg"
        if not p.exists():
            make_preview(src, p)
        out.append(p.name)
    return out


def books(db):
    """Every finished book that can be bought, newest first."""
    out = []
    for b in db.q("""SELECT b.build_id, b.token, b.title, b.dir, b.listing, b.pages, p.listing_url, p.data pdata FROM builds b
                     LEFT JOIN products p ON p.id=b.product_id WHERE (b.status='ready' OR b.status IS NULL) ORDER BY b.id DESC LIMIT 500"""):
        d = Path(b["dir"] or "")
        if not d.is_dir():
            continue
        lst = json.loads(b["listing"] or "{}")
        pd = json.loads(b["pdata"] or "{}") if b["pdata"] else {}
        sl = lst.get("store_links") or {}                # links the owner pasted on the dashboard (Studio tab)
        buy = {k: v for k, v in {"amazon": sl.get("amazon") or pd.get("amazon_url") or (b["listing_url"] if "amazon." in (b["listing_url"] or "") else ""),
                                 "shop": sl.get("shop") or pd.get("shop_url") or (b["listing_url"] if b["listing_url"] and "amazon." not in b["listing_url"] else "")}.items() if v}
        try:
            pics = _previews(d)
        except Exception:
            pics = []
        if len(pics) < 2 or not buy:                   # only books that can actually be bought get a page
            continue
        kdp = lst.get("amazon_kdp", {})
        desc = re.sub(r"<[^>]+>", " ", kdp.get("description_html") or "")
        out.append({"build_id": b["build_id"], "token": b["token"], "title": b["title"], "slug": slug(b["title"]),
                    "subtitle": lst.get("subtitle", ""), "pics": pics, "buy": buy, "ages": lst.get("ages") or [3, 8],
                    "pages": lst.get("art_pages") or b["pages"], "price": kdp.get("list_price_usd") or lst.get("lulu", {}).get("list_price_usd"),
                    "shop_price": lst.get("shopify_print", {}).get("price_usd"), "desc": " ".join(desc.split())[:600],
                    "keywords": kdp.get("keywords") or []})
    return out


def _img(b, name):
    return f"/pub/{b['token']}/{name}"


def _layout(title, desc, body, canonical, extra_head="", theme="wigglebee"):
    if theme == "wigglebee":
        nav, home = [("All books", "/books/")], "/books/"
        foot = (f"{IMPRINT}: original coloring books for kids, printed on demand and shipped to your door. "
                "Every page is an original drawing, printed single-sided so markers never bleed through.")
    else:
        nav, home, foot = [], "/", f"{webkit.THEMES[theme]['brand']} · Wisconsin, USA"
    return webkit.page(title, desc, body, canonical, _base(), theme=theme, nav=nav, footer=foot, extra_head=extra_head, home=home)


def _signup(source):
    return webkit.email_form("/books/join", {"source": source}, "Tell me about new books",
                             consent="I'm 18+ and want emails about new books (unsubscribe anytime)", placeholder="Parent's email")


def _shop_label(url, b):
    from . import traffic
    store = traffic.store_of(url)
    if store == "Gumroad":
        return "Get the printable PDF"
    if store in ("Lulu", "Shopify"):
        price = f" (${b['shop_price']:.2f})" if b.get("shop_price") else ""
        return f"Order a printed copy{price}"
    return f"Buy on {store}"


def _buttons(b):
    """Buy buttons go through /out/<token>/<store>: the click is counted (no cookies), then the shopper lands on the store."""
    out = []
    if b["buy"].get("amazon"):
        from . import affiliate
        net = affiliate.tag_url(b["buy"]["amazon"])[1]
        out.append(f'<a class="btn" href="/out/{_esc(b["token"])}/amazon" rel="nofollow sponsored">Buy on Amazon</a>')
        if net:
            out.append(f'<p><small>{affiliate.AMAZON_LINE}</small></p>')
    if b["buy"].get("shop"):
        out.append(f'<a class="btn alt" href="/out/{_esc(b["token"])}/shop" rel="nofollow">{_esc(_shop_label(b["buy"]["shop"], b))}</a>')
    return "".join(out)


def render(db, path):
    """-> (status, html) for /books/... ; None if not a store path."""
    if path.startswith("/free"):                     # the old free-pages URLs now lead to the store
        return 301, "/books/"
    bs = books(db)
    if path in ("/books", "/books/"):
        cards = "".join(f'<a class="card" href="/books/{b["slug"]}"><img src="{_img(b, b["pics"][0])}" alt="{_esc(b["title"])} cover" loading="lazy">'
                        f'<b>{_esc(b["title"])}</b><small>Ages {b["ages"][0]}-{b["ages"][1]} · {b["pages"]} pages</small></a>' for b in bs)
        body = (f"<h1>Coloring books kids love</h1><p class='sub'>Big, bold, easy pages and friendly characters. Printed when you order and "
                f"shipped to your door.</p><div class='grid'>{cards or '<p>New books are on the way!</p>'}</div>"
                f"<div class='box'><b>Hear about new books first</b>{_signup('home')}</div>")
        return 200, _layout(f"Coloring Books for Kids | {IMPRINT}", "Original coloring books for kids with big, bold, easy pages. "
                                                                    "Printed on demand and shipped to your door.", body, "/books/")
    m = re.match(r"^/books/([a-z0-9-]+)/?$", path)
    if m:
        b = next((x for x in bs if x["slug"] == m.group(1)), None)
        if not b:
            return 404, _layout("Not found", "", "<h1>Book not found</h1><p><a href='/books/'>See all books</a></p>", "/books/")
        cover, samples = b["pics"][0], b["pics"][1:]
        shots = "".join(f'<div class="shot"><img src="{_img(b, p)}" alt="Sample page {i} from {_esc(b["title"])}" loading="lazy"></div>'
                        for i, p in enumerate(samples, 1))
        price = f"<div class='price'>${b['price']:.2f}</div>" if b.get("price") else ""
        ld = json.dumps({"@context": "https://schema.org", "@type": ["Book", "Product"], "name": b["title"], "bookFormat": "https://schema.org/Paperback",
                         "numberOfPages": b["pages"], "image": [_base() + _img(b, p) for p in b["pics"]], "brand": {"@type": "Brand", "name": IMPRINT},
                         "publisher": {"@type": "Organization", "name": IMPRINT}, "typicalAgeRange": f"{b['ages'][0]}-{b['ages'][1]}",
                         "description": b["desc"] or b["subtitle"],
                         **({"offers": {"@type": "Offer", "price": f"{b['price']:.2f}", "priceCurrency": "USD", "availability": "https://schema.org/InStock",
                                        "url": _base() + f"/books/{b['slug']}"}} if b.get("price") else {})})
        body = (f"<div class='hero'><div class='shot'><img src='{_img(b, cover)}' alt='{_esc(b['title'])} cover'></div><div>"
                f"<h1>{_esc(b['title'])}</h1><p class='sub'>{_esc(b['subtitle'])}</p>{price}{_buttons(b)}"
                f"<ul class='facts'><li>{b['pages']} original pages, ages {b['ages'][0]}-{b['ages'][1]}</li><li>Big, bold lines and big spaces for little hands</li>"
                f"<li>Printed single-sided on white paper: markers never bleed through</li><li>8.5 x 11 in paperback, printed when you order</li></ul></div></div>"
                f"<h2>A look inside</h2><div class='shots'>{shots}</div><p class='sub'>{_esc(b['desc'])}</p>"
                f"<p>{_buttons(b)}</p><div class='box'><b>Hear about new books first</b>{_signup(b['build_id'])}</div>")
        return 200, _layout(f"{b['title']} | {IMPRINT}", (b["subtitle"] or b["title"]) + f". {b['pages']} big, easy pages for ages "
                            f"{b['ages'][0]}-{b['ages'][1]}. Printed on demand.", body, f"/books/{b['slug']}", f'<script type="application/ld+json">{ld}</script>')
    return None


def urls(db):
    return ["/books/"] + [f"/books/{b['slug']}" for b in books(db)]


def sitemap(db):
    base = _base()
    items = "".join(f"<url><loc>{_esc(base + u)}</loc></url>" for u in urls(db) + ["/gifts/"])
    return f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{items}</urlset>'


def robots():
    return f"User-agent: *\nAllow: /books/\nAllow: /gifts/\nAllow: /pub/\nDisallow: /gifts/go/\nDisallow: /api/\nDisallow: /out/\nDisallow: /files/\nDisallow: /hook/\nSitemap: {_base()}/sitemap.xml\n"


def indexnow_key(db):
    k = db.get_setting("_indexnow_key")
    if not k:
        k = secrets.token_hex(16)
        db.set_setting("_indexnow_key", k)
    return k


def ping_new(db):
    """Tell IndexNow search engines about book pages they haven't been told about yet (batched, once per URL)."""
    base = _base()
    if not base.startswith("https://") or config.get(db, "mode") != "live":
        return 0
    sent = set(db.get_setting("_indexnow_sent") or [])
    new = [u for u in urls(db) if u not in sent][:500]
    if not new:
        return 0
    host = re.sub(r"^https://([^/:]+).*$", r"\1", base)
    key = indexnow_key(db)
    body = json.dumps({"host": host, "key": key, "keyLocation": f"{base}/{key}.txt", "urlList": [base + u for u in new]}).encode()
    try:
        urllib.request.urlopen(urllib.request.Request("https://api.indexnow.org/indexnow", data=body, method="POST",
                                                      headers={"Content-Type": "application/json; charset=utf-8"}), timeout=20).read()
    except Exception as e:
        db.log("warn", "site", f"IndexNow ping failed: {e}")
        return 0
    db.set_setting("_indexnow_sent", sorted(sent | set(new))[-20000:])
    db.log("info", "site", f"told search engines about {len(new)} new book pages")
    return len(new)


def join(db, form):
    """Parent sign-up for new-book emails (same rules and the same n8n welcome series as /api/subscribe)."""
    email = str(form.get("email", "")).strip().lower()[:200]
    if not re.match(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", email) or form.get("consent") != "1":
        return False
    src = str(form.get("source", ""))[:80]
    db.x("INSERT OR IGNORE INTO subscribers(ts,email,source,opted_in) VALUES(?,?,?,1)", (time.time(), email, src))
    from . import n8n
    n8n.emit("subscriber", n8n.subscriber_context(db, email, src))
    return True
