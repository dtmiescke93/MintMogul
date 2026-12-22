"""Affiliate commissions from every network, into the same ledger and learning as product sales.

API networks (pulled automatically every sales sync, last 30 days, deduplicated by the network's own id):
  ClickBank      CLICKBANK_KEY (API-...)                     GET api.clickbank.com/rest/1.3/orders2/list
  impact.com     IMPACT_ACCOUNT_SID + IMPACT_AUTH_TOKEN      GET api.impact.com/Mediapartners/{SID}/Actions
                 (covers Walmart's and Best Buy's affiliate programs and every brand on impact)
  CJ Affiliate   CJ_TOKEN + CJ_PUBLISHER_ID                  POST commissions.api.cj.com/query (publisherCommissions)
  Awin           AWIN_TOKEN + AWIN_PUBLISHER_ID              GET api.awin.com/publishers/{id}/transactions/
                 (ShareASale programs moved to Awin)
  Rakuten        RAKUTEN_TOKEN (short-lived: renew it)       GET api.linksynergy.com/events/1.0/transactions
  Digistore24    DIGISTORE24_API_KEY                         GET digistore24.com/api/call/listTransactions

Report networks (no earnings API; the owner uploads the report, same dedupe):
  Amazon Associates (incl. Influencer), eBay Partner Network (Transaction Detail Report), Walmart Creator,
  TikTok Shop affiliate, anything else with a CSV/XLSX that has an item and an earnings column.

Money rules: a commission is booked as REAL revenue only once the network approves it (approved / locked / paid /
cleared). Pending ones are tracked and shown, not counted. If a booked one is later reversed, a negative adjustment
is booked. Non-USD rows are skipped (no guessed exchange rates). Every booking teaches toolsense which network,
offer and source pays.
"""
import base64
import csv
import hashlib
import io
import json
import time
import urllib.parse
import urllib.request

from . import config

DAY = 86400
APPROVED = {"approved", "locked", "paid", "cleared", "confirmed", "sale", "bill", "complete", "completed", "closed",
            "accepted", "validated"}
REVERSED = {"reversed", "declined", "rejected", "refund", "refunded", "chargeback", "cancelled", "canceled", "void",
            "voided", "deleted", "rfnd", "cgbk"}


def _ensure(db):
    db.x("""CREATE TABLE IF NOT EXISTS commissions (network TEXT, cid TEXT, ts REAL, title TEXT, amount REAL,
            status TEXT, booked REAL DEFAULT 0, raw TEXT, PRIMARY KEY(network, cid))""")


def _get(url, headers=None, data=None, method=None, timeout=40):
    req = urllib.request.Request(url, data=data, method=method or ("POST" if data else "GET"),
                                 headers={"Accept": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        txt = r.read().decode("utf-8", "replace")
    return json.loads(txt) if txt.strip().startswith(("{", "[")) else txt


def _f(v):
    try:
        if isinstance(v, dict):
            v = v.get("amount", v.get("value"))
        return float(str(v).replace("$", "").replace(",", "").strip())
    except (TypeError, ValueError):
        return 0.0


def _pick(d, *keys, default=None):
    for k in keys:
        if isinstance(d, dict) and d.get(k) not in (None, ""):
            return d[k]
    return default


def _status(s):
    s = str(s or "").strip().lower()
    if s in REVERSED or any(w in s for w in ("revers", "declin", "reject", "refund", "chargeback", "cancel", "void")):
        return "reversed"
    if s in APPROVED or any(w in s for w in ("approv", "lock", "paid", "clear", "confirm", "valid")):
        return "approved"
    return "pending"


# ---------------------------------------------------------------------------------------------- API adapters
def clickbank(since, until, get=_get):
    key = config.secret("CLICKBANK_KEY") or config.secret("CLICKBANK_API_KEY")
    if not key:
        return None
    out = []
    d0 = since
    while d0 < until:                                   # ClickBank caps a query's range; go a week at a time
        d1 = min(until, d0 + 7 * DAY)
        q = urllib.parse.urlencode({"startDate": time.strftime("%Y-%m-%d", time.gmtime(d0)),
                                    "endDate": time.strftime("%Y-%m-%d", time.gmtime(d1)), "role": "AFFILIATE"})
        r = get("https://api.clickbank.com/rest/1.3/orders2/list?" + q, {"Authorization": key})
        rows = r.get("orderData", []) if isinstance(r, dict) else []
        rows = rows if isinstance(rows, list) else [rows]
        for o in rows:
            items = o.get("lineItemData") or []
            items = items if isinstance(items, list) else [items]
            title = _pick(items[0] if items else {}, "productTitle", default="") or o.get("vendor", "")
            amt = _f(_pick(o, "totalAccountAmount", "accountAmount", "affiliatePayout", default=0))
            kind = str(o.get("transactionType", "SALE")).lower()
            out.append({"id": o.get("receipt") or o.get("transactionId"), "title": title, "amount": amt,
                        "status": "reversed" if kind in REVERSED else "approved", "currency": o.get("currency", "USD")})
        d0 = d1
    return out


def impact(since, until, get=_get):
    sid = config.secret("IMPACT_ACCOUNT_SID") or config.secret("IMPACT_SID")
    tok = config.secret("IMPACT_AUTH_TOKEN") or config.secret("IMPACT_TOKEN")
    if not (sid and tok):
        return None
    auth = "Basic " + base64.b64encode(f"{sid}:{tok}".encode()).decode()
    q = urllib.parse.urlencode({"ActionDateStart": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(since)),
                                "ActionDateEnd": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(until)),
                                "PageSize": 1000})
    r = get(f"https://api.impact.com/Mediapartners/{sid}/Actions?{q}", {"Authorization": auth})
    return [{"id": a.get("Id"), "title": a.get("CampaignName") or a.get("AdName") or "", "amount": _f(a.get("Payout")),
             "status": a.get("State"), "currency": a.get("Currency", "USD")}
            for a in (r.get("Actions", []) if isinstance(r, dict) else [])]


def cj(since, until, get=_get):
    tok, pid = config.secret("CJ_TOKEN"), config.secret("CJ_PUBLISHER_ID")
    if not (tok and pid):
        return None
    out = []
    d0 = since
    while d0 < until:                                   # 31-day limit per query
        d1 = min(until, d0 + 30 * DAY)
        query = ('{ publisherCommissions(forPublishers: ["%s"], sinceEventDate: "%s", beforeEventDate: "%s") '
                 '{ records { commissionId actionStatus advertiserName pubCommissionAmountUsd } } }'
                 % (pid, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(d0)),
                    time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(d1))))
        r = get("https://commissions.api.cj.com/query", {"Authorization": f"Bearer {tok}",
                                                          "Content-Type": "application/json"},
                json.dumps({"query": query}).encode())
        recs = (((r or {}).get("data") or {}).get("publisherCommissions") or {}).get("records") or []
        out += [{"id": c.get("commissionId"), "title": c.get("advertiserName", ""),
                 "amount": _f(c.get("pubCommissionAmountUsd")), "status": c.get("actionStatus"), "currency": "USD"}
                for c in recs]
        d0 = d1
    return out


def awin(since, until, get=_get):
    tok, pid = config.secret("AWIN_TOKEN"), config.secret("AWIN_PUBLISHER_ID")
    if not (tok and pid):
        return None
    out = []
    d0 = since
    while d0 < until:                                   # 31-day limit per query
        d1 = min(until, d0 + 30 * DAY)
        q = urllib.parse.urlencode({"startDate": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(d0)),
                                    "endDate": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(d1)), "timezone": "UTC"})
        r = get(f"https://api.awin.com/publishers/{pid}/transactions/?{q}", {"Authorization": f"Bearer {tok}"})
        for t in r if isinstance(r, list) else []:
            amt = t.get("commissionAmount") or {}
            out.append({"id": t.get("id"), "title": t.get("advertiserName") or str(t.get("advertiserId", "")),
                        "amount": _f(amt), "status": t.get("commissionStatus"),
                        "currency": (amt.get("currency") if isinstance(amt, dict) else None) or "USD"})
        d0 = d1
    return out


def rakuten(since, until, get=_get):
    tok = config.secret("RAKUTEN_TOKEN")
    if not tok:
        return None
    q = urllib.parse.urlencode({"process_date_start": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(since)),
                                "process_date_end": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(until)),
                                "limit": 1000})
    r = get("https://api.linksynergy.com/events/1.0/transactions?" + q, {"Authorization": f"Bearer {tok}"})
    return [{"id": e.get("etransaction_id"), "title": e.get("product_name") or e.get("advertiser_name", ""),
             "amount": _f(e.get("commissions")), "status": "reversed" if _f(e.get("commissions")) < 0 else "approved",
             "currency": e.get("currency", "USD")} for e in (r if isinstance(r, list) else [])]


def digistore24(since, until, get=_get):
    key = config.secret("DIGISTORE24_API_KEY")
    if not key:
        return None
    q = urllib.parse.urlencode({"from": time.strftime("%Y-%m-%d", time.gmtime(since)),
                                "to": time.strftime("%Y-%m-%d", time.gmtime(until)), "search[role]": "affiliate"})
    r = get("https://www.digistore24.com/api/call/listTransactions?" + q, {"X-DS-API-KEY": key})
    rows = ((r or {}).get("data") or {}).get("transaction_list") or [] if isinstance(r, dict) else []
    return [{"id": t.get("id") or t.get("transaction_id"), "title": t.get("main_product_name", ""),
             "amount": _f(_pick(t, "affiliate_amount", "earned_amount", "amount", default=0)),
             "status": t.get("transaction_type") or t.get("status"), "currency": t.get("currency", "USD")}
            for t in rows]


API = {"clickbank": clickbank, "impact": impact, "cj": cj, "awin": awin, "rakuten": rakuten,
       "digistore24": digistore24}
REPORT_ONLY = ("amazon_associates", "ebay_partner_network", "walmart_creator", "tiktok_shop_affiliate")


# ---------------------------------------------------------------------------------------------- booking
def book(db, network, rows):
    """Store rows; book approved ones once as real revenue; book a negative adjustment when a booked one reverses."""
    from . import sales_sync
    _ensure(db)
    out = {"new": 0, "booked": 0, "pending": 0, "reversed": 0, "skipped_currency": 0}
    for r in rows or []:
        cid = str(r.get("id") or "").strip()
        if not cid:
            cid = hashlib.sha1(json.dumps(r, sort_keys=True, default=str).encode()).hexdigest()[:20]
        cur = str(r.get("currency") or "USD").upper()
        if cur not in ("USD", "US$", "$"):
            out["skipped_currency"] += 1
            continue
        st, amt = _status(r.get("status")), round(float(r.get("amount") or 0), 2)
        old = db.one("SELECT * FROM commissions WHERE network=? AND cid=?", (network, cid))
        if not old:
            out["new"] += 1
            db.x("INSERT INTO commissions(network,cid,ts,title,amount,status,booked,raw) VALUES(?,?,?,?,?,?,0,?)",
                 (network, cid, time.time(), str(r.get("title") or "")[:200], amt, st, json.dumps(r, default=str)[:2000]))
            booked = 0.0
        else:
            db.x("UPDATE commissions SET status=?, amount=? WHERE network=? AND cid=?", (st, amt, network, cid))
            booked = float(old["booked"] or 0)
        title = str(r.get("title") or network)
        if st == "approved" and not booked and amt > 0:
            sales_sync.record_sale(db, title, amt, 1, f"commission:{network}", sale_id=f"comm-{network}-{cid}",
                                   note="affiliate commission")
            db.x("UPDATE commissions SET booked=? WHERE network=? AND cid=?", (amt, network, cid))
            out["booked"] += 1
        elif st == "reversed" and booked > 0:
            pid = sales_sync.match_product(db, title)
            db.book(pid or 0, "revenue", -booked, simulated=False, note=f"commission:{network} reversed: {title[:60]}")
            if pid:
                db.x("UPDATE products SET revenue=revenue-? WHERE id=?", (booked, pid))
            db.x("UPDATE commissions SET booked=0 WHERE network=? AND cid=?", (network, cid))
            db.log("warn", "commissions", f"{network} reversed a ${booked:.2f} commission: {title[:60]}")
            out["reversed"] += 1
        elif st == "pending":
            out["pending"] += 1
    return out


def pull_all(db, days=30, fetchers=None):
    """Every configured API network, last `days`. Returns {network: result | 'not set up' | 'error: ...'}."""
    now = time.time()
    res = {}
    for name, fn in API.items():
        t0 = time.time()
        try:
            rows = (fetchers or {}).get(name, fn)(now - days * DAY, now)
        except Exception as e:  # noqa: BLE001
            res[name] = f"error: {str(e)[:100]}"
            _sense(db, name, False, t0, 0, str(e))
            continue
        if rows is None:
            res[name] = "not set up"
            continue
        res[name] = book(db, name, rows)
        _sense(db, name, True, t0, res[name]["booked"])
    return res


def _sense(db, name, ok, t0, n, note=""):
    try:
        from . import toolsense
        toolsense.record(db, "feed", f"commissions:{name}", ok, (time.time() - t0) * 1000, n, note=note)
    except Exception:
        pass


# ---------------------------------------------------------------------------------------------- report import
TITLE_COLS = ("title", "product", "product name", "product title", "item", "item name", "name", "offer",
              "advertiser", "advertiser name", "program", "campaign")
AMOUNT_COLS = ("earnings", "ad fees", "commission", "commissions", "commission amount", "est. commission",
               "estimated commission", "payout", "earnings (usd)", "total earnings", "affiliate earnings",
               "commission earned", "your earnings", "earning")
ID_COLS = ("order id", "transaction id", "event id", "id", "tracking id + order", "order number", "commission id",
           "epn transaction id", "receipt")
STATUS_COLS = ("status", "commission status", "event type", "transaction type")
CURRENCY_COLS = ("currency", "earnings currency")


def import_report(db, network, raw, filename="report.csv"):
    """Earnings report from a network without an API (Amazon Associates, eBay Partner Network, Walmart Creator,
    TikTok Shop affiliate...). Finds the item and earnings columns itself. Rows without a status count as approved
    (these reports list earned commissions). Re-importing the same report never double-books."""
    sheets = []
    if filename.lower().endswith((".xlsx", ".xlsm")):
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        sheets = [[["" if c is None else str(c).strip() for c in r] for r in ws.iter_rows(values_only=True)]
                  for ws in wb.worksheets]
    else:
        text = raw.decode("utf-8-sig", "replace") if isinstance(raw, bytes) else raw
        sep = "\t" if text.count("\t") > text.count(",") else ","
        sheets = [[[c.strip() for c in r] for r in csv.reader(io.StringIO(text), delimiter=sep)]]
    rows, seen = [], {}
    _ensure(db)

    def row_id(r):
        """No id column: the row's own content (and which repeat of it this is), never the file's name."""
        body = "|".join(r)
        seen[body] = seen.get(body, 0) + 1
        old = hashlib.sha1(f"{network}|{filename}|{body}".encode()).hexdigest()[:20]      # booked before 2026-12-21
        if db.one("SELECT 1 FROM commissions WHERE network=? AND cid=?", (network, old)):
            return old
        return hashlib.sha1(f"{network}|{body}|{seen[body]}".encode()).hexdigest()[:20]
    for sheet in sheets:
        hdr = None
        for i, r in enumerate(sheet[:40]):
            low = [c.lower() for c in r]
            if any(c in AMOUNT_COLS for c in low) and any(c in TITLE_COLS for c in low):
                hdr = (i, low)
                break
        if not hdr:
            continue
        i, low = hdr

        def col(names, low=low):
            return next((j for j, c in enumerate(low) if c in names), None)
        ct, ca, ci, cs, cc = col(TITLE_COLS), col(AMOUNT_COLS), col(ID_COLS), col(STATUS_COLS), col(CURRENCY_COLS)
        for n, r in enumerate(sheet[i + 1:]):
            if ca is None or ca >= len(r) or not str(r[ca]).strip():
                continue
            amt = _f(r[ca])
            if not amt:
                continue
            title = r[ct] if ct is not None and ct < len(r) else ""
            rid = r[ci] if ci is not None and ci < len(r) and r[ci] else row_id(r)
            st = r[cs] if cs is not None and cs < len(r) else ("reversed" if amt < 0 else "approved")
            rows.append({"id": rid, "title": title, "amount": abs(amt) if amt < 0 else amt, "status": st,
                         "currency": (r[cc] if cc is not None and cc < len(r) and r[cc] else "USD")})
    if not rows:
        return {"error": "no item + earnings columns found", "booked": 0}
    out = book(db, network, rows)
    out["rows"] = len(rows)
    return out


def summary(db):
    _ensure(db)
    by = db.q("""SELECT network, status, COUNT(*) n, ROUND(SUM(amount),2) amount, ROUND(SUM(booked),2) booked
                 FROM commissions GROUP BY network, status ORDER BY network""")
    setup = {n: _configured(n) for n in API}
    return {"by_network": by, "api_connected": setup, "report_upload_networks": list(REPORT_ONLY)}


def _configured(name):
    need = {"clickbank": [("CLICKBANK_KEY", "CLICKBANK_API_KEY")],
            "impact": [("IMPACT_ACCOUNT_SID", "IMPACT_SID"), ("IMPACT_AUTH_TOKEN", "IMPACT_TOKEN")],
            "cj": [("CJ_TOKEN",), ("CJ_PUBLISHER_ID",)], "awin": [("AWIN_TOKEN",), ("AWIN_PUBLISHER_ID",)],
            "rakuten": [("RAKUTEN_TOKEN",)], "digistore24": [("DIGISTORE24_API_KEY",)]}[name]
    return all(any(config.secret(k) for k in alts) for alts in need)
