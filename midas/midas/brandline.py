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
    for name, notes in CANDLE_SCENTS:
        out.append({"title": f"Northvale Candle Company {name} Soy Candle 9 oz", "kind": "candle",
                    "label": f"Northvale Candle Company {name}", "group": "Candles", "name": name,
                    "detail": "Soy candle · 9 oz", "notes": notes})
    return out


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
                  signal=1.0, score=1.0, est_price=24.99 if p["kind"] == "candle" else 19.99, status="queued",
                  reason="the owner's own brand line (Northvale Coffee Co. / Northvale Candle Company)",
                  data={"brand_line": True, "label": p["label"], "kind": p["kind"]})
        added += 1
    return added


def _description(p):
    brand = "Northvale Candle Company" if p["kind"] == "candle" else "Northvale Coffee Co."
    if p["kind"] == "candle":
        body = (f"{p['name']}: {p['notes']} Hand-poured soy candle with a cotton wick, about 50 hours of burn time. "
                "Made to order in the USA. Trim the wick to 1/4 in. before each burn and never leave a burning candle "
                "unattended.")
    else:
        body = (f"{p['name']} ({p['detail'].lower()}): {p['notes']} 100% Arabica, roasted to order in small batches "
                "in the USA and sealed fresh. 12 oz bag.")
    return f"{brand}. {body}"


def tick(db, limit=3, make=None):
    """List the next few brand-line products in the owner's Printify store that sells on eBay (Etsy stays paused).
    Independent of practice/live mode: the owner asked for this line to sell now. At most `limit` a day."""
    from . import config
    listed = db.get_setting("_brandline_listed") or {}
    todo = [p for p in LINE if p["title"] not in listed][:limit]
    if not todo:
        return {"done": len(listed)}
    if make is None:
        if not config.secret("PRINTIFY_TOKEN"):
            return {"skipped": "Printify isn't connected"}
        from .connectors import Printify
        make = Printify().create_listing
    out = []
    for p in todo:
        try:
            r = make({"id": "bl" + str(LINE.index(p)), "name": p["title"]},
                     {"title": p["title"], "description": _description(p), "price": 24.99 if p["kind"] == "candle" else 19.99,
                      "tags": [p["group"].lower(), p["kind"], "northvale", p["name"].lower()][:13]})
        except Exception as e:  # noqa: BLE001  (e.g. no store connected, eBay's new-seller limit): try again tomorrow
            db.log("warn", "brandline", f"couldn't list {p['title']}: {str(e)[:200]}")
            break
        listed[p["title"]] = {"ts": __import__("time").time(), "id": (r or {}).get("external_id")}
        db.set_setting("_brandline_listed", listed)
        out.append(p["title"])
    if out:
        db.log("info", "brandline", f"listed {len(out)} brand-line product(s) on eBay: {', '.join(out)}")
    return {"listed": out, "total": len(listed), "of": len(LINE)}
