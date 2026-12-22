"""Store approvals: what a store only lets approved sellers list (Nike, LEGO, some categories).

Owner 2026-12-21: follow every store's rules, but never refuse an item for good because of one. So an item that needs a
store's approval waits off that store only, the owner gets one alert (phone + Needs you), and once he marks it approved
MIDAS lists it by itself. Sources: brands known to be gated (Walmart, eBay), Amazon's own restrictions check, and any
store refusing an offer for an approval reason. MIDAS never applies in his name and never sends an offer again while it waits.

status: waiting (needs him) | applied (he applied, waiting on the store) | approved | skipped | refused (the store
doesn't allow it at all: noted, not asked).
"""
import json
import re
import time

from .db import one_at_a_time, trim_tasks

LABEL = {"walmart": "Walmart", "ebay": "eBay", "amazon": "Amazon"}
REMIND = 7 * 86400
NEEDS_RE = re.compile(r"approv|gated|restricted|not (?:authori[sz]ed|eligible|permitted) to|authori[sz]ed (?:seller|reseller|dealer)"
                      r"|certificat|compliance|documentation|safety data|hazmat|dangerous goods|prohibited|policy violation", re.I)
STEPS = {
    "walmart": "In Seller Center open a support case, ask what is needed to sell {name}, and send the distributor's invoice or "
               "authorization letter.",
    "ebay": "eBay has no application for most brands. Get the distributor's written proof that they're authorized to sell {name}, "
            "keep the invoices, then mark it approved.",
    "amazon": "Open the apply link (or Add a Product in Seller Central), and send the distributor's invoice or authorization letter.",
}
HOME = {"walmart": "https://seller.walmart.com", "ebay": "https://www.ebay.com/help/selling", "amazon": "https://sellercentral.amazon.com"}


def ensure(db):
    db.x("""CREATE TABLE IF NOT EXISTS approvals (id INTEGER PRIMARY KEY, store TEXT, kind TEXT, name TEXT, reason TEXT, link TEXT,
            status TEXT DEFAULT 'waiting', items TEXT DEFAULT '{}', ts REAL, updated REAL, notified REAL DEFAULT 0,
            UNIQUE(store, kind, name))""")


def text_of(e):
    """A store error with the store's own words (they're in the answer's body, not in "HTTP Error 400")."""
    out = str(e)
    if getattr(e, "code", None) and hasattr(e, "read"):
        try:
            out += " " + e.read().decode("utf-8", "ignore")[:1500]
        except Exception:  # noqa: BLE001
            pass
    return out


def is_needed(msg, code=None):
    return code != 401 and bool(NEEDS_RE.search(str(msg or "")))


def brand_of(t):
    from . import restock
    b = re.sub(r"[^a-z0-9&' -]", " ", str(t.get("brand") or "").lower())
    b = " ".join(re.sub(r"\b(?:inc|llc|ltd|corp|co|company|the|group)\b", " ", b).split())
    return restock.gated_brand(t) or b


def _find(db, store, t):
    """The request that covers this item on this store, or None."""
    b, u = brand_of(t), str(t.get("upc"))
    for r in db.q("SELECT * FROM approvals WHERE store=?", (store,)):
        if (r["kind"] == "brand" and b and r["name"] == b) or u in json.loads(r["items"] or "{}"):
            return r
    return None


def hold(db, t, store):
    """Must this item stay off this store for now? -> why, or None. A gated brand is asked for the first time here."""
    from . import restock
    ensure(db)
    r = _find(db, store, t)
    if r:
        _add(db, r, t)
        return None if r["status"] == "approved" else f"{LABEL[store]}: {r['status']} ({r['reason'][:80]})"
    gate = restock.gated_brand(t) if store in ("walmart", "ebay") else None      # Amazon answers for itself
    if gate and gate not in {str(b).lower() for b in db.get_setting("brand_approved") or []}:
        request(db, store, t, f"{gate.title()} is a brand {LABEL[store]} watches: sellers need approval or proof they're authorized")
        return f"{LABEL[store]}: waiting for approval"
    return None


def _add(db, r, t):
    items = json.loads(r["items"] or "{}")
    if str(t["upc"]) not in items and len(items) < 300:
        items[str(t["upc"])] = {"title": str(t.get("title") or "")[:90], "price": t.get("price"), "profit": t.get("profit")}
        db.x("UPDATE approvals SET items=? WHERE id=?", (json.dumps(items), r["id"]))


def request(db, store, t, reason, link="", refused=False):
    """Ask for (or reopen) a store's approval covering this item. The alert goes out with flush()."""
    ensure(db)
    now = time.time()
    reason = " ".join(str(reason).split())[:300]
    r = _find(db, store, t)
    if not r:
        from . import restock
        b = brand_of(t)                           # a brand rule covers the brand; anything else only this item
        kind, name = ("brand", b) if b and (restock.gated_brand(t) or re.search(r"\bbrand\b", reason, re.I)) else ("item", str(t.get("title") or t["upc"])[:80])
        db.x("INSERT OR IGNORE INTO approvals (store, kind, name, reason, link, status, ts, updated) VALUES (?,?,?,?,?,?,?,?)",
             (store, kind, name, reason, link, "refused" if refused else "waiting", now, now))
        r = db.one("SELECT * FROM approvals WHERE store=? AND kind=? AND name=?", (store, kind, name))
        db.log("info", "approvals", f"{name} on {LABEL[store]}: {'not allowed' if refused else 'needs approval'} ({reason[:120]})")
    elif r["status"] == "approved":              # he said yes but the store still says no: ask again with its new reason
        db.x("UPDATE approvals SET status=?, reason=?, link=?, updated=?, notified=0 WHERE id=?",
             ("refused" if refused else "waiting", ("" if refused else "Still refused after approval: ") + reason, link or r["link"], now, r["id"]))
    _add(db, db.one("SELECT * FROM approvals WHERE id=?", (r["id"],)), t)


def cleared(db, store, t):
    """The store itself now allows this item: its request closes without the owner."""
    r = _find(db, store, t)
    if r and r["status"] in ("waiting", "applied", "refused"):
        db.x("UPDATE approvals SET status='approved', updated=? WHERE id=?", (time.time(), r["id"]))
        db.log("info", "approvals", f"{LABEL[store]} now allows {r['name']}: listing it")


@one_at_a_time
def flush(db):
    """One alert for everything new (and a weekly reminder), and one Needs-you task that stays current."""
    ensure(db)
    now = time.time()
    openr = db.q("SELECT * FROM approvals WHERE status IN ('waiting','applied') ORDER BY ts")
    waiting = [r for r in openr if r["status"] == "waiting"]
    names = lambda rs: ", ".join(dict.fromkeys(f"{r['name'].title()}" for r in rs))        # noqa: E731
    tasks = db.get_setting("_human_tasks") or []
    title = (f"Get approval to sell {names(waiting)}"[:120] + " (Stores page)") if waiting else ""
    cur = next((t for t in tasks if t.get("key") == "approvals"), None)
    due = [r for r in waiting if now - (r["notified"] or 0) > REMIND]
    if cur and (not waiting or due or cur["title"] != title):
        cur.update(title=title or cur["title"], done=not waiting)
        db.set_setting("_human_tasks", tasks)
    elif waiting and not cur:
        db.set_setting("_human_tasks", trim_tasks(tasks + [{"kind": "approval", "key": "approvals", "title": title, "minutes": 10, "done": False}]))
    late = [r for r in openr if r["status"] == "applied" and now - (r["notified"] or 0) > REMIND]
    if not due and not late:
        return 0
    msg = []
    if due:
        stores = ", ".join(LABEL[s] for s in dict.fromkeys(r["store"] for r in due))
        msg.append(f"{names(due)} on {stores}. Open Stores for the steps; MIDAS lists the items once you mark them approved.")
    if late:
        msg.append(f"Has the store answered about {names(late)}? Mark it on the Stores page.")
    from . import config, notify
    base = (config.secret("PUBLIC_URL") or "").rstrip("/")
    notify.send("Store approval needed" if due else "Store approval: any answer?", " ".join(msg)[:900], priority=4, tags=("lock",),
                click=f"{base}/#stores" if base else None)
    for r in due + late:
        db.x("UPDATE approvals SET notified=? WHERE id=?", (now, r["id"]))
    return len(due) + len(late)


def decide(db, rid, action):
    """Owner's answer: applied | approved | skip | reopen. Approved -> its items list by themselves at the next run."""
    ensure(db)
    status = {"applied": "applied", "approved": "approved", "skip": "skipped", "reopen": "waiting"}.get(str(action))
    r = db.one("SELECT * FROM approvals WHERE id=?", (int(rid or 0),))
    if not status or not r:
        return {"error": "no such request" if status else "action: applied | approved | skip | reopen"}
    now = time.time()
    db.x("UPDATE approvals SET status=?, updated=?, notified=? WHERE id=?", (status, now, now, r["id"]))
    if status == "approved":
        from . import restock
        with restock._LOCK:
            q = db.get_setting("restock_targets") or []
            for t in q:
                f = _find(db, r["store"], t)
                if not f or f["id"] != r["id"]:
                    continue
                if r["store"] == "walmart":
                    if t.get("status") == "approval":
                        for k in ("error", "feed_id", "feed_ok"):
                            t.pop(k, None)
                        t["status"] = "queued"
                else:
                    for k in ("error", "err_ts", "tries"):
                        t.pop(f"{r['store']}_{k}", None)
            db.set_setting("restock_targets", q)
    db.log("info", "owner", f"{r['name']} on {LABEL[r['store']]}: {status}")
    flush(db)
    return {"ok": True, "status": status}


def view(db):
    ensure(db)
    out = []
    for r in db.q("SELECT * FROM approvals ORDER BY CASE status WHEN 'waiting' THEN 0 WHEN 'applied' THEN 1 ELSE 2 END, updated DESC LIMIT 200"):
        items = list(json.loads(r["items"] or "{}").values())
        out.append({"id": r["id"], "store": r["store"], "store_name": LABEL.get(r["store"], r["store"]), "kind": r["kind"], "name": r["name"],
                    "reason": r["reason"], "status": r["status"], "link": r["link"] or HOME.get(r["store"], ""), "ts": r["ts"],
                    "steps": STEPS[r["store"]].format(name=r["name"].title()), "n": len(items), "items": items[:5],
                    "profit": round(sum(float(i.get("profit") or 0) for i in items), 2)})
    return {"items": out, "waiting": sum(1 for x in out if x["status"] == "waiting")}
