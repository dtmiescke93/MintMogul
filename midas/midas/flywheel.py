"""Series flywheel: real winners breed sequels, the way best-selling coloring brands grow (Vol. 1 -> Vol. 2 -> ...,
plus a seasonal edition). A buyer who loved book 1 is the cheapest sale there is, and Amazon shows series together.

Triggered only by REAL revenue (never simulated), once per volume, through the normal pipeline: each sequel is an
opportunity that still passes guardrails, the Board (duplicates, theme cap, KDP weekly quota) and the page audits.
"""
import re

from . import config, guardrails

VOL = re.compile(r"\s*[,:-]?\s*(vol(ume)?\.?\s*\d+)\s*$", re.I)


def base_title(title):
    return VOL.sub("", title or "").strip()


def volume_of(title):
    m = re.search(r"vol(?:ume)?\.?\s*(\d+)\s*$", title or "", re.I)
    return int(m.group(1)) if m else 1


def spawn_sequels(db):
    trigger = float(config.get(db, "series_trigger_usd") or 20)
    made = 0
    for p in db.q("""SELECT p.id, p.name, p.avenue, p.price, p.data, COALESCE(SUM(l.amount),0) real
                     FROM products p JOIN ledger l ON l.product_id=p.id AND l.kind='revenue' AND l.simulated=0
                     WHERE p.avenue IN ('kdp_books','digital_products','print_on_demand') GROUP BY p.id HAVING real >= ?""", (trigger,)):
        base, vol = base_title(p["name"]), volume_of(p["name"])
        nxt = f"{base} Vol. {vol + 1}"
        if db.one("SELECT id FROM opportunities WHERE lower(title)=lower(?)", (nxt,)) or \
           db.one("SELECT id FROM products WHERE lower(name)=lower(?)", (nxt,)):
            continue
        ok, why = guardrails.check_product(nxt, "parents", avenue=p["avenue"])
        if not ok:
            continue
        db.insert("opportunities", title=nxt[:160], avenue=p["avenue"], niche=base[:80], source="flywheel", score=0.92,
                  est_price=p["price"] or 0, status="queued",
                  reason=f"sequel: '{p['name'][:50]}' earned ${p['real']:.2f} real revenue", data={"series_of": p["id"], "volume": vol + 1})
        made += 1
        db.log("win", "flywheel", f"'{p['name'][:50]}' is selling (${p['real']:.2f}) -> queued '{nxt[:60]}'")
    return made
