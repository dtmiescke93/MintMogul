"""Earnings report: what each source made, what each item made, and the total for everything together.

Sources are every place money comes from: each affiliate network (commission:clickbank, commission:impact, ...,
commission:amazon_associates) and each sales channel (Shopify, Gumroad, eBay, Walmart, KDP, manual...).
Earned = real money in the ledger (approved commissions + real sales, minus reversals). Pending = commissions the
networks have not approved yet (not counted in earned). Simulated / test money is never included.
"""
import re
import time

DAY = 86400


def _source(note):
    n = (note or "").strip()
    m = re.match(r"^(.+?) (sale|reversed)\b", n)
    return (m.group(1) if m else (n.split(":")[0] if n else "other")).strip() or "other"


def _item(note, name):
    if name:
        return name
    m = re.search(r"(?:sale(?: x\d+)?|reversed):\s*(.+?)(?: - |$)", note or "")
    return (m.group(1).strip() if m else "") or "(no product match)"


def report(db, days=None, top=5):
    """{total_earned, total_pending, by_source:[...], by_item:[...], text}. days=None -> all time."""
    since = time.time() - days * DAY if days else 0
    rows = db.q("""SELECT l.amount, l.note, l.product_id, p.name FROM ledger l LEFT JOIN products p ON p.id=l.product_id
                   WHERE l.kind='revenue' AND l.simulated=0 AND l.ts>=?""", (since,))
    src, items = {}, {}
    for r in rows:
        s, it, amt = _source(r["note"]), _item(r["note"], r["name"]), float(r["amount"] or 0)
        d = src.setdefault(s, {"source": s, "type": "commission" if s.startswith("commission:") else "sales",
                               "earned": 0.0, "pending": 0.0, "reversed": 0.0, "count": 0, "items": {}})
        d["earned"] += amt
        d["count"] += 1 if amt > 0 else 0
        if amt < 0:
            d["reversed"] += -amt
        d["items"][it] = d["items"].get(it, 0.0) + amt
        key = (it, s)
        items[key] = items.get(key, 0.0) + amt
    try:                                           # pending commissions (not yet money)
        for c in db.q("SELECT network, title, amount FROM commissions WHERE status='pending' AND ts>=?", (since,)):
            s = f"commission:{c['network']}"
            d = src.setdefault(s, {"source": s, "type": "commission", "earned": 0.0, "pending": 0.0, "reversed": 0.0,
                                   "count": 0, "items": {}})
            d["pending"] += float(c["amount"] or 0)
    except Exception:
        pass
    by_source = []
    for d in src.values():
        its = sorted(d.pop("items").items(), key=lambda kv: -kv[1])
        d["top_items"] = [{"item": k, "earned": round(v, 2)} for k, v in its[:top]]
        for k in ("earned", "pending", "reversed"):
            d[k] = round(d[k], 2)
        by_source.append(d)
    by_source.sort(key=lambda d: (-d["earned"], -d["pending"]))
    by_item = [{"item": k[0], "source": k[1], "earned": round(v, 2)}
               for k, v in sorted(items.items(), key=lambda kv: -kv[1])[:20]]
    out = {"period": f"last {days} days" if days else "all time",
           "total_earned": round(sum(d["earned"] for d in by_source), 2),
           "total_pending": round(sum(d["pending"] for d in by_source), 2),
           "commissions_earned": round(sum(d["earned"] for d in by_source if d["type"] == "commission"), 2),
           "sales_earned": round(sum(d["earned"] for d in by_source if d["type"] == "sales"), 2),
           "by_source": by_source, "by_item": by_item}
    out["text"] = text(out)
    return out


def _label(s):
    return s.replace("commission:", "").replace("_", " ").title() + (" (commission)" if s.startswith("commission:") else "")


def text(r):
    lines = [f"Earnings, {r['period']}: ${r['total_earned']:,.2f} earned"
             + (f" + ${r['total_pending']:,.2f} pending" if r["total_pending"] else "")
             + f" (sales ${r['sales_earned']:,.2f}, commissions ${r['commissions_earned']:,.2f})"]
    for d in r["by_source"]:
        tail = f", ${d['pending']:,.2f} pending" if d["pending"] else ""
        tail += f", ${d['reversed']:,.2f} taken back" if d["reversed"] else ""
        best = f" - best: {d['top_items'][0]['item'][:40]} ${d['top_items'][0]['earned']:,.2f}" if d["top_items"] else ""
        lines.append(f"  {_label(d['source'])}: ${d['earned']:,.2f}{tail}{best}")
    if len(lines) == 1:
        lines.append("  No real money yet.")
    return "\n".join(lines)
