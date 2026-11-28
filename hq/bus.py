"""One event stream for the company: real MintMogul sales are announced exactly like MIDAS sales
(phone push via ntfy and an n8n event), tagged with the business, so the owner sees ONE business."""


def new_mintmogul_sales(db_path, last_id):
    import sqlite3
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=10)
    con.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in con.execute(
            "SELECT id, ts, amount, memo FROM ledger WHERE kind='revenue' AND simulated=0 AND id>? ORDER BY id LIMIT 50", (last_id,))]
    finally:
        con.close()


def announce_sale(business, amount, what):
    from midas import n8n, notify
    notify.send(f"Sale! ${amount:.2f} ({business})", what[:120], 4, ("moneybag", "tada"))
    n8n.emit("sale", {"business": business, "amount": amount, "title": what, "channel": business})
