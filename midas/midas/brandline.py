"""The owner's own brand line, sold through Printify on his Northvale eBay store: Northvale Coffee Co. (every roast and
flavor) and Northvale Candle Company (every scent). The owner asked for these by name; the engine queues each one as a
print-on-demand idea once, and the Printify listing uses the brand label below as its design text.

    LINE              -> every product in the line (title, label text, kind, notes)
    label_for(title)  -> the label text for a brand-line title, or None
    seed(db)          -> queue the line's products that aren't queued yet (safe to run every day)
"""
COFFEE_ROASTS = [("Breakfast Blend", "Light roast", "Bright and smooth, with honey and citrus."),
                 ("House Blend", "Medium roast", "Dark chocolate, toasted pecan and brown sugar."),
                 ("Holiday Blend", "Medium-dark roast", "Cocoa, warm spice and dried cherry."),
                 ("French Roast", "Dark roast", "Bold and smoky, with bittersweet chocolate."),
                 ("Espresso Roast", "Dark roast", "Rich and syrupy, with caramel and molasses."),
                 ("Decaf House Blend", "Medium roast", "All the flavor of the House Blend, none of the caffeine.")]
COFFEE_FLAVORS = [("Vanilla", "Smooth vanilla bean."), ("Hazelnut", "Toasted hazelnut."),
                  ("Caramel", "Buttery caramel."), ("Mocha", "Rich chocolate."),
                  ("Cinnamon", "Warm cinnamon."), ("Peppermint Mocha", "Chocolate and cool peppermint."),
                  ("Pumpkin Spice", "Pumpkin, cinnamon and nutmeg.")]
CANDLE_SCENTS = [("Cedar & Smoke", "Cedarwood, smoked vanilla and black pepper."),
                 ("Winter Pine", "Fresh pine, fir needles and frost."),
                 ("Vanilla Bourbon", "Vanilla bean, oak and a splash of bourbon."),
                 ("Fireside", "Crackling wood, amber and clove."),
                 ("Fresh Linen", "Clean cotton and a soft breeze."),
                 ("Coffeehouse", "Fresh-ground espresso and toasted sugar."),
                 ("Balsam & Fir", "Balsam, fir and a hint of citrus."),
                 ("Cinnamon Spice", "Cinnamon stick, clove and orange peel."),
                 ("Sea Salt & Sage", "Ocean air, sage and driftwood."),
                 ("Lavender Fields", "Lavender, chamomile and soft musk."),
                 ("Apple Orchard", "Crisp apple, brown sugar and cinnamon."),
                 ("Sandalwood", "Creamy sandalwood and warm musk.")]


# Coffee mugs and tumblers: original phrases, NO company name on the design (the owner's rule: the brand goes only on
# candles and coffee).
DRINKWARE_PHRASES = ["Slow Mornings, Strong Coffee", "Coffee First, Then Adventures", "Brewed for the Cold Mornings",
                     "Mountain Air and Hot Coffee", "Powered by Coffee and Pine Trees", "One More Cup Before the Trail",
                     "Good Coffee, Quiet Mornings", "Cabin Days and Coffee Refills"]


# Pet products: original phrases, no company name on the design (brand goes only on candles and coffee).
PET_PHRASES = ["Professional Napper", "Will Trade Snacks for Belly Rubs", "Adventure Pup", "Cabin Dog",
               "Snack Inspector", "Good Boy Certified", "Here for the Treats", "Trail Buddy"]
PET_KINDS = [("pet_bandana", "Dog Bandana", "Soft, lightweight bandana that ties on easily."),
             ("pet_bowl", "Dog Bowl", "Stainless steel bowl with a non-slip base."),
             ("pet_bed", "Dog Bed", "Plush, machine-washable cover."),
             ("pet_tag", "Pet Tag", "Durable metal ID tag.")]


def _line():
    out = []
    for name, roast, notes in COFFEE_ROASTS:
        out.append({"title": f"Northvale Coffee Co. {name} {roast} Whole Bean Coffee 12 oz", "kind": "coffee",
                    "label": f"Northvale Coffee Co. {name}", "group": "Roasts", "name": name, "detail": roast,
                    "notes": notes})
    for name, notes in COFFEE_FLAVORS:
        out.append({"title": f"Northvale Coffee Co. {name} Flavored Ground Coffee 12 oz", "kind": "coffee",
                    "label": f"Northvale Coffee Co. {name}", "group": "Flavored", "name": name,
                    "detail": "Flavored · medium roast", "notes": notes})
    for phrase in DRINKWARE_PHRASES:
        out.append({"title": f"{phrase} Coffee Mug 11 oz", "kind": "mug", "label": phrase, "group": "Mugs",
                    "name": phrase, "detail": "Ceramic mug · 11 oz", "notes": "Glossy ceramic, dishwasher and microwave safe."})
        out.append({"title": f"{phrase} Tumbler 20 oz", "kind": "tumbler", "label": phrase, "group": "Tumblers",
                    "name": phrase, "detail": "Stainless tumbler · 20 oz", "notes": "Insulated stainless steel with a lid."})
    for phrase in PET_PHRASES:
        for kind, noun, notes in PET_KINDS:
            out.append({"title": f"{phrase} {noun}", "kind": kind, "label": phrase, "group": "Pets", "name": phrase,
                        "detail": noun, "notes": notes})
    for name, notes in CANDLE_SCENTS:
        out.append({"title": f"Northvale Candle Company {name} Soy Candle 9 oz", "kind": "candle",
                    "label": f"Northvale Candle Company {name}", "group": "Candles", "name": name,
                    "detail": "Soy candle · 9 oz", "notes": notes})
    return out


from . import sellsites  # noqa: E402

LINE = _line()
_BY_TITLE = {p["title"].lower(): p for p in LINE}


def label_for(title):
    p = _BY_TITLE.get((title or "").strip().lower())
    return p["label"] if p else None


def seed(db):
    """Queue each brand-line product once as a print-on-demand idea (the board's Printify quota paces the listings)."""
    added = 0
    for p in LINE:
        if db.one("SELECT id FROM opportunities WHERE lower(title)=lower(?)", (p["title"],)):
            continue
        db.insert("opportunities", title=p["title"], avenue="print_on_demand", niche=p["group"], source="brand-line",
                  signal=1.0, score=1.0, est_price=PRICE[p["kind"]], status="queued",
                  reason="the owner's own product line (Northvale coffee and candles, plus coffee mugs and tumblers)",
                  data={"brand_line": True, "label": p["label"], "kind": p["kind"]})
        added += 1
    return added


PRICE = {"candle": 24.99, "coffee": 24.99, "mug": 18.99, "tumbler": 27.99, "pet_bandana": 16.99,
         "pet_bowl": 24.99, "pet_bed": 54.99, "pet_tag": 14.99}


def _description(p):
    if p["kind"].startswith("pet_"):
        return f"\"{p['name']}\" {p['detail'].lower()}. {p['notes']} Printed to order in the USA. A fun gift for pet lovers."
    if p["kind"] in ("mug", "tumbler"):
        return (f"\"{p['name']}\" {p['detail'].lower()}. {p['notes']} Printed to order in the USA. "
                "A great gift for coffee lovers.")
    brand = "Northvale Candle Company" if p["kind"] == "candle" else "Northvale Coffee Co."
    if p["kind"] == "candle":
        body = (f"{p['name']}: {p['notes']} Hand-poured soy candle with a cotton wick, about 50 hours of burn time. "
                "Made to order in the USA. Trim the wick to 1/4 in. before each burn and never leave a burning candle "
                "unattended.")
    else:
        body = (f"{p['name']} ({p['detail'].lower()}): {p['notes']} 100% Arabica, roasted to order in small batches "
                "in the USA and sealed fresh. 12 oz bag.")
    return f"{brand}. {body}"


def _shops(get, db=None):
    """Every Printify store on a marketplace that's on, one per marketplace (the Northvale-named one when there are two)."""
    pick = {}
    for x in get("https://api.printify.com/v1/shops.json") or []:
        ch = str(x.get("sales_channel") or "").lower()
        if ch in ("", "disconnected") or not sellsites.on(ch, db):   # held sites (TikTok, Pop-Up...) get nothing
            continue
        key = ch if ch != "custom_integration" else f"custom-{x['id']}"
        old = pick.get(key)
        if old is None or ("northvale" in str(x.get("title") or "").lower() and "northvale" not in str(old.get("title") or "").lower()):
            pick[key] = x
    return list(pick.values())


def _fits(p, shop):
    """A store named for candles sells only candles; a coffee-named one only coffee; any other store sells both."""
    t = str(shop.get("title") or "").lower()
    if "candle" in t:
        return p["kind"] == "candle"
    if "coffee" in t:
        return p["kind"] in ("coffee", "mug", "tumbler")
    if "pet" in t:
        return p["kind"].startswith("pet_")
    return True


def tick(db, limit=len(LINE), make=None, shops=None):
    """List the brand-line products in EVERY Printify store that's connected to a marketplace (eBay, Etsy,
    TikTok Shop, a Printify Pop-Up store...). Independent of practice/live mode: the owner asked for this line to sell
    now. Every product goes to every store that fits it; one a store refused (a new-seller limit) is retried next run."""
    from . import config
    import time
    listed = db.get_setting("_brandline_listed") or {}
    if make is None or shops is None:
        if not config.secret("PRINTIFY_TOKEN"):
            return {"skipped": "Printify isn't connected"}
        from .connectors import Printify, _req
        pf = Printify()
        h = {"Authorization": f"Bearer {config.secret('PRINTIFY_TOKEN')}"}
        shops = shops if shops is not None else _shops(lambda u: _req("GET", u, h), db)
        make = make or pf.create_listing
    if not shops:
        return {"skipped": "no Printify store is connected to a marketplace"}
    out, n = [], 0
    for p in LINE:
        done = listed.get(p["title"]) or {}
        if not isinstance(done, dict) or "ts" in done:   # older record shape: the first store it went to
            done = {"_first": done}
        todo = [s for s in shops if _fits(p, s) and str(s["id"]) not in done]
        if not todo:
            continue
        if n >= limit:
            break
        n += 1
        for s in todo:
            try:
                r = make({"id": "bl" + str(LINE.index(p)), "name": p["title"]},
                         {"title": p["title"], "description": _description(p),
                          "price": PRICE[p["kind"]],
                          "tags": [p["group"].lower(), p["kind"].replace("_", " "), "pet lover gift" if p["kind"].startswith("pet_") else "coffee lover gift"] + (["northvale"] if p["kind"] in ("candle", "coffee") else []) + [p["name"].lower()]},
                         shop=str(s["id"]))
            except Exception as e:  # noqa: BLE001  (a store's limit, a product Printify can't make): next time
                db.log("warn", "brandline", f"couldn't list {p['title']} in {s.get('title')}: {str(e)[:200]}")
                continue
            done[str(s["id"])] = {"ts": time.time(), "id": (r or {}).get("external_id")}
            out.append(f"{p['name']} → {s.get('title')}")
        listed[p["title"]] = done
        db.set_setting("_brandline_listed", listed)
    if out:
        db.log("info", "brandline", f"listed: {'; '.join(out)}")
    return {"listed": out}


def candle_page():
    """The Northvale Candle Company website (/candles/): every scent, with links to where it's sold."""
    import html as _h
    import urllib.parse as _u
    def shop(where, q):
        url = {"eBay": "https://www.ebay.com/sch/i.html?_nkw=", "Etsy": "https://www.etsy.com/search?q="}[where]
        return url + _u.quote_plus(q)
    from . import config
    popup = config.secret("NORTHVALE_CANDLE_SHOP_URL")
    cards = []
    for p in [x for x in LINE if x["kind"] == "candle"]:
        q = f"Northvale Candle Company {p['name']}"
        btn = (f'<a class="b" href="{_h.escape(popup)}">Shop now</a>' if popup else "")
        cards.append(f'<article><p class="k">SOY CANDLE · 9 OZ</p><h3>{_h.escape(p["name"])}</h3><p>{_h.escape(p["notes"])}</p>'
                     f'<div class="row">{btn}<a class="l" href="{shop("Etsy", q)}">Etsy</a>'
                     f'<a class="l" href="{shop("eBay", q)}">eBay</a></div></article>')
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Northvale Candle Company · Hand-poured soy candles</title>
<meta name="description" content="Hand-poured soy candles made in the USA: cedar, pine, vanilla bourbon, fireside and more.">
<link href="https://fonts.googleapis.com/css2?family=Cormorant+Garamond:ital,wght@0,500;1,500&family=Montserrat:wght@400;500;600&display=swap" rel="stylesheet">
<style>body{{margin:0;background:#F3EEE4;color:#191816;font-family:Montserrat,sans-serif}}
header{{background:#191816;color:#ECE5D6;text-align:center;padding:64px 20px 56px}}
h1{{font-weight:500;letter-spacing:.35em;font-size:clamp(26px,5vw,40px);margin:18px 0 0;padding-left:.35em}}
.s{{color:#B8955A;letter-spacing:.4em;font-size:11px;font-weight:600;margin-top:10px}}
.lede{{font-family:'Cormorant Garamond',serif;font-size:23px;line-height:1.4;color:#D2C9B6;max-width:540px;margin:22px auto 0}}
main{{max-width:1160px;margin:0 auto;padding:40px 20px 64px}}
.g{{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:20px}}
article{{background:#FBF8F2;border:.5px solid #C9BCA3;padding:26px 24px;display:flex;flex-direction:column;gap:8px}}
.k{{font-size:9px;letter-spacing:.3em;color:#8C6F3E;font-weight:600;margin:0}}
h3{{font-family:'Cormorant Garamond',serif;font-style:italic;font-weight:500;font-size:30px;margin:0}}
article p{{font-size:13px;line-height:1.6;color:#4E4639;margin:0;flex-grow:1}}
.row{{display:flex;gap:8px;flex-wrap:wrap;border-top:.5px solid #C9BCA3;padding-top:14px;margin-top:8px}}
.b,.l{{font-size:10px;letter-spacing:.2em;font-weight:600;text-decoration:none;padding:13px 16px;min-height:44px;box-sizing:border-box;display:inline-flex;align-items:center;text-transform:uppercase}}
.b{{background:#191816;color:#F3EEE4}}.l{{border:1px solid #191816;color:#191816}}
footer{{text-align:center;font-size:11px;line-height:1.8;color:#4E4639;padding:0 20px 48px}}</style></head><body>
<header><svg aria-hidden="true" width="52" height="52" viewBox="0 0 64 64"><circle cx="32" cy="32" r="30.5" fill="none" stroke="#B8955A" stroke-width="1.2"/><path d="M12 42 L25 26 L31 33 L38 22 L52 42" fill="none" stroke="#ECE5D6" stroke-width="1.6" stroke-linejoin="round"/><path d="M32 9 L33 13 L37 14 L33 15 L32 19 L31 15 L27 14 L31 13 Z" fill="#B8955A"/><line x1="12" y1="47" x2="52" y2="47" stroke="#ECE5D6"/></svg>
<h1>NORTHVALE</h1><div class="s">CANDLE COMPANY</div><p class="lede">Hand-poured soy candles, made to order in the USA. Twelve scents for every season.</p></header>
<main><div class="g">{''.join(cards)}</div></main>
<footer>100% soy wax · cotton wick · about 50 hours of burn time.<br>Trim the wick to 1/4 in. before each burn. Never leave a burning candle unattended.</footer>
</body></html>"""
