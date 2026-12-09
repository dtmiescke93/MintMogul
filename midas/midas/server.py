"""HTTP server: JSON API + dashboard. Stdlib only."""
import base64
import hmac
import html as _html
import json
import mimetypes
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import re
import re as _re

from . import agent, avenues, brain, config, connectors, evolve, lab, llm, organic, publisher, retail_ops, scanner, selfheal, programs, commerce_loop
from .db import get_db
from .engine import get_engine

WEB = Path(__file__).resolve().parent.parent / "web"
HUB_TTL = 20                       # seconds a /api/hub/* answer is reused
_HUB_CACHE, _STATIC_CACHE = {}, {}
GZIP_TYPES = {"text/javascript", "application/javascript", "text/css", "image/svg+xml", "application/json", "text/plain"}


def _sim_flag():
    return 0 if config.get(get_db(), "mode") == "live" else 1


def _money():
    db = get_db()
    sim = _sim_flag()
    r = db.one("""SELECT
        COALESCE(SUM(CASE WHEN kind='revenue' THEN amount END),0) revenue,
        COALESCE(-SUM(CASE WHEN kind='ad_spend' THEN amount END),0) spend,
        COALESCE(-SUM(CASE WHEN kind IN ('cogs','fee') THEN amount END),0) cogs,
        COALESCE(SUM(amount),0) profit,
        COALESCE(MAX(CASE WHEN simulated=0 THEN 1 ELSE 0 END),0) has_real
        FROM ledger WHERE simulated=?""", (sim,))
    r["has_real"] = int(bool(db.one("SELECT 1 x FROM ledger WHERE simulated=0 LIMIT 1")))
    return {k: round(v, 2) if isinstance(v, float) else v for k, v in r.items()}


def overview():
    db, e = get_db(), get_engine()
    m = _money()
    series = db.q("""SELECT cycle,
        ROUND(SUM(CASE WHEN kind='revenue' THEN amount ELSE 0 END),2) revenue,
        ROUND(-SUM(CASE WHEN kind='ad_spend' THEN amount ELSE 0 END),2) spend,
        ROUND(SUM(amount),2) profit FROM ledger WHERE simulated=? GROUP BY cycle ORDER BY cycle DESC LIMIT 60""",
                  (_sim_flag(),))[::-1]
    counts = {r["status"]: r["c"] for r in db.q("SELECT status, COUNT(*) c FROM products GROUP BY status")}
    by_avenue = db.q("""SELECT p.avenue, ROUND(SUM(l.amount),2) profit, ROUND(SUM(CASE WHEN l.kind='revenue' THEN l.amount ELSE 0 END),2) revenue
        FROM ledger l JOIN products p ON p.id=l.product_id WHERE l.simulated=? GROUP BY p.avenue ORDER BY profit DESC""",
                     (_sim_flag(),))
    top = db.q("SELECT id,name,avenue,status,revenue,spend,roas,orders,daily_budget FROM products "
               "WHERE status IN ('winner','scaling','testing') ORDER BY revenue DESC LIMIT 6")
    events = db.q("SELECT ts,level,module,message FROM events ORDER BY id DESC LIMIT 14")
    next_up = db.q("SELECT id,title,avenue,score,est_price FROM opportunities WHERE status='validating' ORDER BY score DESC LIMIT 5")
    alerts = db.q("SELECT * FROM alerts WHERE acked=0 ORDER BY id DESC LIMIT 10")
    org = organic_summary(light=True)
    return {"money": m, "series": series, "counts": counts, "by_avenue": by_avenue, "top": top, "events": events,
            "next_up": next_up, "cycle": e.cycle, "paused": e.paused, "mode": config.get(db, "mode"),
            "defensive": e.defensive, "alerts": alerts, "effective_cap": e.effective_cap(),
            "wallet": e.wallet(), "funding_mode": config.get(db, "funding_mode"), "organic": org,
            "budget_in_use": round(e.total_budget(), 2), "budget_cap": config.get(db, "total_daily_ad_cap"),
            "health": selfheal.health(db)["overall"], "llm": llm.status()["active"], "ts": time.time()}


def organic_summary(light=False):
    db = get_db()
    chans = {k: {"key": k, "label": v["label"], "actions": 0, "clicks": 0, "orders": 0, "revenue": 0.0, "assets": 0}
             for k, v in organic.CHANNELS.items()}
    mk, listings, subs = {}, 0, 0
    for r in db.q("SELECT avenue, status, data FROM products WHERE status IN ('testing','winner','scaling','dormant')"):
        try:
            d = json.loads(r["data"] or "{}")
        except Exception:
            continue
        subs += d.get("subs", 0)
        for ch, st in d.get("org_stats", {}).items():
            if ch in chans:
                for f in ("actions", "clicks", "orders"):
                    chans[ch][f] += st.get(f, 0)
                chans[ch]["revenue"] += st.get("revenue", 0)
        for ch, assets in d.get("org", {}).items():
            if ch in chans:
                chans[ch]["assets"] += len(assets)
            if ch == "marketplace":
                for a in assets:
                    if len(a) > 2:
                        mk[a[2]] = mk.get(a[2], 0) + 1
                        listings += 1
            if ch == "free_listings":
                listings += len(assets)
    for c in chans.values():
        c["revenue"] = round(c["revenue"], 2)
        c["rev_per_action"] = round(c["revenue"] / c["actions"], 2) if c["actions"] else 0
        c["auto"] = c["key"] in organic.AUTO_POST
    out = {"channels": sorted(chans.values(), key=lambda c: -c["revenue"]), "listings": listings,
           "marketplaces": sorted(({"name": k, "listings": v} for k, v in mk.items()), key=lambda x: -x["listings"]),
           "audience": subs + db.one("SELECT COUNT(*) c FROM subscribers WHERE opted_in=1 AND unsubscribed=0")["c"],
           "organic_revenue": round(sum(c["revenue"] for c in chans.values()), 2),
           "actions": sum(c["actions"] for c in chans.values())}
    if not light:
        out["queue"] = db.q("SELECT c.*, p.name product FROM content c LEFT JOIN products p ON p.id=c.product_id "
                            "WHERE c.status IN ('ready','failed') ORDER BY c.id DESC LIMIT 80")
        out["recent"] = db.q("SELECT c.*, p.name product FROM content c LEFT JOIN products p ON p.id=c.product_id "
                             "ORDER BY c.id DESC LIMIT 40")
        out["counts"] = {r["status"]: r["c"] for r in db.q("SELECT status, COUNT(*) c FROM content GROUP BY status")}
        out["wallet"] = get_engine().wallet()
        out["funding_mode"] = config.get(db, "funding_mode")
    return out


def growth_payload():
    """Demand miner keywords, kids trend radar, multiplier output and launch packs."""
    db = get_db()
    kw = (db.get_setting("_keywords") or {})
    tr = (db.get_setting("_kid_trends") or {})
    src = db.q("SELECT source, COUNT(*) n, SUM(status='launched') launched FROM opportunities GROUP BY source ORDER BY n DESC")
    packs = [{"title": b["title"], "build_id": b["build_id"], "dir": b["dir"]} for b in
             db.q("SELECT title, build_id, dir FROM builds ORDER BY id DESC LIMIT 20")]
    from .board import Board
    b = Board(db)
    board = {"sprint": b.sprint_active(), "owner": b.human_stats(),
             "decisions": db.q("SELECT ts, message FROM events WHERE module='board' AND message NOT LIKE 'PUBLISH%' ORDER BY id DESC LIMIT 15"),
             "kdp_slots": (db.get_setting("_kdp_slots") or [])[-10:]}
    return {"keywords": kw.get("ranked", [])[:60], "keywords_ts": kw.get("ts"), "trends": tr.get("ranked", [])[:15],
            "trends_ts": tr.get("ts"), "sources": src, "builds": packs, "board": board}


def studio_payload():
    from .studio import factory, fulfillment, higgsfield, manager, video
    db = get_db()
    builds = []
    for r in db.q("SELECT * FROM builds ORDER BY id DESC LIMIT 60"):
        lst = json.loads(r["listing"] or "{}")
        builds.append({"build_id": r["build_id"], "title": r["title"], "kind": r["kind"], "pages": r["pages"], "ts": r["ts"],
                       "product_id": r["product_id"], "files": manager.files(db, r["build_id"]),
                       "videos": json.loads(r["videos"] or "[]"), "ai": lst.get("ai_content_disclosure", {}).get("images", ""),
                       "price": (lst.get("amazon_kdp") or {}).get("list_price_usd"),
                       "links": lst.get("store_links", {}),
                       "platforms": [k for k in ("amazon_kdp", "lulu", "barnes_noble_press", "etsy_printable",
                                                 "teachers_pay_teachers", "gumroad_payhip_shopify_digital", "shopify_print") if k in lst]})
    return {"builds": builds, "kinds": {k: v["label"] for k, v in factory.KINDS.items()},
            "themes": list(factory.artgen.THEMES) + ["dinosaurs", "unicorns", "farm animals", "ocean animals"],
            "ffmpeg": bool(video.ffmpeg_path()), "higgsfield": higgsfield.available(), "lulu": fulfillment.configured(),
            "lulu_sandbox": "sandbox" in fulfillment.base(),
            "fulfillments": db.q("SELECT * FROM fulfillments ORDER BY id DESC LIMIT 30")}


STORE_HOSTS = ("gumroad.com", "amazon.com", "amzn.to", "payhip.com", "etsy.com", "ebay.com", "lulu.com",
               "teacherspayteachers.com", "barnesandnoble.com", "fourthwall.com", "myshopify.com")


def save_store_links(db, build_id, shop_url="", amazon_url=""):
    """Where a finished book is for sale. Only https links to known stores; empty clears it. -> {"ok"} or {"error"}"""
    from urllib.parse import urlparse
    row = db.one("SELECT * FROM builds WHERE build_id=?", (build_id or "",))
    if not row:
        return {"error": "book not found"}
    links = {}
    for k, u in (("shop", (shop_url or "").strip()), ("amazon", (amazon_url or "").strip())):
        if not u:
            continue
        host = (urlparse(u).hostname or "").lower()
        if urlparse(u).scheme != "https" or not any(host == h or host.endswith("." + h) for h in STORE_HOSTS):
            return {"error": f"{k} link must be an https link to a store ({', '.join(STORE_HOSTS[:4])}...)"}
        if k == "amazon" and "amazon." not in host and host != "amzn.to":
            return {"error": "the Amazon link must be an amazon.com link"}
        links[k] = u
    lst = json.loads(row["listing"] or "{}")
    lst["store_links"] = links
    db.x("UPDATE builds SET listing=? WHERE build_id=?", (json.dumps(lst), build_id))
    if row["product_id"]:
        p = db.one("SELECT data FROM products WHERE id=?", (row["product_id"],))
        if p:
            d = json.loads(p["data"] or "{}")
            d["shop_url"], d["amazon_url"] = links.get("shop", ""), links.get("amazon", "")
            db.update("products", row["product_id"], data=d)
    db.log("info", "studio", f"store links saved for '{row['title'][:50]}': {', '.join(links) or 'cleared'}")
    return {"ok": True, "links": links}


def programs_payload():
    rows = programs.status(get_db())
    return {"programs": rows, "summary": {"total": len(rows), "qualified": sum(1 for p in rows if p["qualifies"]), "owner_tasks_queued": sum(1 for p in rows if p["asked"])} }

def products(status=None):
    db = get_db()
    if status and status != "all":
        rows = db.q("SELECT * FROM products WHERE status=? ORDER BY revenue DESC", (status,))
    else:
        rows = db.q("SELECT * FROM products ORDER BY CASE status WHEN 'scaling' THEN 0 WHEN 'winner' THEN 1 "
                    "WHEN 'testing' THEN 2 WHEN 'paused' THEN 3 ELSE 4 END, revenue DESC")
    for r in rows:
        d = json.loads(r.pop("data") or "{}")
        r["max_budget"] = d.get("max_budget")
        r["cogs"] = d.get("cogs_total", 0)
        r["profit"] = round(r["revenue"] - r["spend"] - r["cogs"], 2)
        r["listing"] = d.get("listing")
        r["flags"] = {k: d[k] for k in ("price_test", "needs_creatives") if d.get(k)}
        post = get_engine()._posts.get(r["id"])
        r["p_profit"] = post["p_profitable"] if post else None
        r["roas_band"] = [post["lo"], post["hi"]] if post else None
        r["price_tests_done"] = d.get("price_tests_done", 0)
        o = d.get("org", {})
        r["listings"] = [a[2] for a in o.get("marketplace", []) if len(a) > 2]
        r["organic_assets"] = sum(len(v) for v in o.values())
        r["organic_orders"] = r["orders"] - d.get("paid_orders", 0)
        r["avenue_label"] = avenues.AVENUES.get(r["avenue"], {}).get("label", r["avenue"])
    return rows


def pipeline():
    db = get_db()
    cooking = db.q("SELECT * FROM opportunities WHERE status='validating' ORDER BY score DESC")
    queued = db.q("SELECT * FROM opportunities WHERE status='queued' ORDER BY score DESC LIMIT 60")
    rejected = db.q("SELECT * FROM opportunities WHERE status='rejected' ORDER BY id DESC LIMIT 30")
    stats = db.one("SELECT COUNT(*) total, SUM(status='rejected') rejected, SUM(status='launched') launched FROM opportunities")
    return {"cooking": cooking, "queued": queued, "rejected": rejected, "stats": stats}


def system():
    db = get_db()
    return {"health": selfheal.health(db),
            "skills": db.q("SELECT id,name,purpose,version,status,origin,test_result,code,updated FROM skills ORDER BY updated DESC"),
            "events": db.q("SELECT ts,level,module,message FROM events ORDER BY id DESC LIMIT 120"),
            "gaps": evolve.find_gaps(db)}


def settings_payload():
    db = get_db()
    sec = config.load_secrets()
    groups = {g: [{"key": k, "set": bool(sec.get(k) or config.secret(k)),
                   "hint": ("•••• " + str(sec.get(k))[-4:]) if sec.get(k) else ""} for k in ks]
              for g, ks in config.SECRET_KEYS.items()}
    return {"settings": config.all_settings(db), "secrets": groups,
            "connectors": [c.info() for c in connectors.ALL],
            "avenues": {k: {"label": v["label"], "desc": v["desc"], "supply": v["supply"], "stores": v["stores"],
                            "organic": v["organic"]} for k, v in avenues.AVENUES.items()},
            "llm": llm.status()}


_FAILS = {}                  # ip -> [failed logins, last time]
_HITS = {}                   # ip -> recent public-endpoint timestamps
MAX_BODY = 120_000_000       # enough for ~60 phone pictures as base64
JOBS = {}                    # background jobs (picture import) -> status


def _hq_status():
    """Goldloop's view of every engine it runs (written by hq/loop.py every 5 minutes)."""
    import os
    f = Path(os.environ.get("MINTMOGUL_DATA", "/data")) / "hq" / "status.json"
    try:
        return json.loads(f.read_text())
    except Exception:
        return {"brand": "Goldloop", "pending": "the Goldloop cycle hasn't run yet"}


def _rate_ok(ip, per_min=20):
    now = time.time()
    if len(_HITS) > 5000:                      # forget idle visitors so the table can't grow forever
        for k in [k for k, v in _HITS.items() if not v or now - v[-1] > 120]:
            _HITS.pop(k, None)
    h = [t for t in _HITS.get(ip, []) if now - t < 60]
    _HITS[ip] = h + [now]
    return len(h) < per_min


PUBLIC_MAX_BODY = 16_000                     # public forms (subscribe/buyers/sellers/join) never need more than this


def _run_job(name, fn):
    """Long work (importing a book of pictures) runs in the background so the engine and dashboard stay responsive."""
    import threading
    jid = f"{name}-{int(time.time() * 1000)}"
    JOBS[jid] = {"status": "running", "started": time.time()}

    def go():
        try:
            JOBS[jid].update(status="done", result=fn())
        except Exception as e:
            JOBS[jid].update(status="failed", error=f"{type(e).__name__}: {e}")
    threading.Thread(target=go, daemon=True, name=jid).start()
    return jid


def _dashboard_password():
    """DASHBOARD_PASSWORD (Fly deploy) or MIDAS_DASHBOARD_PASSWORD (Oracle deploy copies secrets by their own name),
    else the owner's MINTMOGUL_OWNER_TOKEN (one owner secret for both apps).
    Too-short passwords are refused: the dashboard then stays private to the server instead of opening weakly."""
    pw = (config.secret("DASHBOARD_PASSWORD") or config.secret("MIDAS_DASHBOARD_PASSWORD")
          or config.secret("MINTMOGUL_OWNER_TOKEN") or "")
    return pw if len(str(pw)) >= 12 else ""


def _days(q):
    """?days=1|7|30|90|0 (0 = all time) -> int, default 7."""
    try:
        d = int(q.get("days", 7))
    except (TypeError, ValueError):
        d = 7
    return d if d in (0, 1, 7, 30, 90, 365) else 7


SESSION_COOKIE = "midas_session"
SESSION_DAYS = 30


def _session_token(pw, exp=None):
    """Signed sign-in token: '<expiry>.<hmac(password, expiry)>'. Changing the password signs everyone out."""
    import hashlib
    exp = int(exp or time.time() + SESSION_DAYS * 86400)
    sig = hmac.new(str(pw).encode(), f"midas-session:{exp}".encode(), hashlib.sha256).hexdigest()
    return f"{exp}.{sig}"


def _session_ok(pw, token):
    try:
        exp, _ = str(token).split(".", 1)
        return int(exp) > time.time() and hmac.compare_digest(_session_token(pw, int(exp)), str(token))
    except Exception:
        return False


def _login_page(error=""):
    from . import webkit
    err = f'<p class="small" role="alert" style="color:#b42318">{webkit.esc(error)}</p>' if error else ""
    body = ('<div class="box" style="max-width:420px;margin:48px auto">'
            '<h1 style="font-size:28px">Sign in</h1><p class="sub">Your MIDAS dashboard for Northvale Supply Co.</p>'
            f'{err}<form method="post" action="login" style="flex-direction:column;align-items:stretch">'
            '<label for="pw" class="small">Password (your owner token)</label>'
            '<input id="pw" type="password" name="password" required autocomplete="current-password" autofocus '
            'style="min-width:0;width:100%">'
            '<button class="btn" type="submit" style="width:100%;margin:6px 0 0">Sign in</button></form>'
            '<p class="small" style="margin-top:14px">You stay signed in on this device for 30 days.</p></div>')
    return webkit.page("Sign in · MIDAS", "Owner sign-in", body, theme="northvale", footer="Northvale Supply Co",
                       extra_head='<meta name="robots" content="noindex">', home="login")


class Handler(BaseHTTPRequestHandler):
    server_version = "MIDAS/1.0"

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(data)

    def _cookie(self, name):
        from http.cookies import SimpleCookie
        try:
            c = SimpleCookie(self.headers.get("Cookie") or "")
            return c[name].value if name in c else ""
        except Exception:
            return ""

    def _redirect(self, where, cookie=None):
        self.send_response(303)
        self.send_header("Location", where)
        self.send_header("Cache-Control", "no-store")
        if cookie is not None:
            import os
            secure = "; Secure" if os.environ.get("FLY_APP_NAME") else ""
            age = SESSION_DAYS * 86400 if cookie else 0
            self.send_header("Set-Cookie", f"{SESSION_COOKIE}={cookie}; Path=/; Max-Age={age}; HttpOnly; SameSite=Strict{secure}")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _ip(self):
        """The visitor's real address. Behind Fly's proxy every request comes from the proxy, so lockouts and
        rate limits would hit everyone at once; Fly puts the true address in Fly-Client-IP (only trusted on Fly)."""
        import os
        if os.environ.get("FLY_APP_NAME"):
            fwd = (self.headers.get("Fly-Client-IP") or "").strip()
            if fwd:
                return fwd[:64]
        return self.client_address[0]

    def _body(self, limit=MAX_BODY):
        n = int(self.headers.get("Content-Length") or 0)
        if n < 0 or n > limit:
            raise ValueError(f"request too large ({n} bytes > {limit})")
        return json.loads(self.rfile.read(n) or b"{}") if n else {}

    def _auth(self):
        pw = _dashboard_password()
        if not pw:
            return True                                    # no password -> server only listens on 127.0.0.1 (see serve)
        ip = self._ip()
        if len(_FAILS) > 5000:
            _FAILS.clear()
        fails = _FAILS.get(ip, [0, 0.0])
        if fails[0] >= 10 and time.time() - fails[1] < 900:
            return False                                   # 10 wrong passwords -> locked for 15 minutes
        if _session_ok(pw, self._cookie(SESSION_COOKIE)):
            return True
        given = self.headers.get("X-Midas-Key") or parse_qs(urlparse(self.path).query).get("key", [""])[0]
        if not given:
            return False                                   # no attempt: don't count it as a wrong password
        ok = hmac.compare_digest(str(given).encode(), str(pw).encode())
        if ok:
            _FAILS.pop(ip, None)
        else:
            _FAILS[ip] = [fails[0] + 1, time.time()]
        return ok

    def do_GET(self):
        u = urlparse(self.path)
        if u.path in ("/candles", "/candles/"):   # Northvale Candle Company website
            from . import brandline
            return self._send(200, brandline.candle_page().encode(), "text/html; charset=utf-8")
        if u.path == "/deals/":            # public buyer sign-up page (owner shares the link in groups and posts)
            from . import site, re_desk
            cfg = re_desk._cfg(get_db())
            html = (f"<h1>{cfg['company']}: off-market deals</h1><p>Join our buyers list to get every off-market property "
                    "we put under contract, straight to your inbox.</p><form onsubmit=\"event.preventDefault();fetch('/api/buyers',"
                    "{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:this.n.value,"
                    "email:this.e.value,buys:this.b.value,consent:this.c.checked})}).then(r=>r.json()).then(j=>this.innerHTML="
                    "j.ok?'<p>You are on the list.</p>':'<p>Please check your details.</p>')\"><p><input name=n placeholder='Name' "
                    "required></p><p><input name=e type=email placeholder='Email' required></p><p><input name=b placeholder="
                    "'What you buy (area, type, price)'></p><p><label><input name=c type=checkbox required> Email me deals "
                    "(unsubscribe any time)</label></p><p><button>Join</button></p></form>")
            return self._send(200, site._layout("Off-market deals", "Off-market property deals, emailed to buyers who ask for them.", html, "/deals/", theme="northvale").encode(), "text/html; charset=utf-8")
        if u.path.startswith("/sell"):     # public seller page, in the seller's language (worldwide, consent-based)
            from . import site, re_desk, re_global
            cfg = re_desk._cfg(get_db())
            lang = (parse_qs(u.query).get("lang") or ["en"])[0][:2].lower()
            lang = lang if _re.match(r"^[a-z]{2}$", lang) else "en"
            L = re_global.SELL_PAGE.get(lang) or re_global.SELL_PAGE["en"]
            opts = "".join(f"<option value='{c}'>{r['name']}</option>" for c, r in sorted(re_global.COUNTRIES.items(), key=lambda x: x[1]['name'])
                           if r["mode"] != "blocked")
            html = (f"<h1>{cfg['company']}</h1><p>{L['intro']}</p><form onsubmit=\"event.preventDefault();fetch('/api/sellers',"
                    "{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({country:this.k.value,"
                    "address:this.a.value,price:this.p.value,contact:this.e.value,lang:'" + lang + "',consent:this.c.checked})})"
                    ".then(r=>r.json()).then(j=>this.innerHTML=j.ok?'<p>" + L['thanks'] + "</p>':'<p>" + L['check'] + "</p>')\">"
                    f"<p><select name=k>{opts}</select></p><p><input name=a placeholder='{L['address']}' required></p>"
                    f"<p><input name=p placeholder='{L['price']}'></p><p><input name=e type=email placeholder='Email' required></p>"
                    f"<p><label><input name=c type=checkbox required> {L['consent']}</label></p><p><button>{L['send']}</button></p></form>"
                    f"<p style='font-size:.85em'>{L['disclose']}</p>")
            return self._send(200, site._layout(cfg["company"], L["intro"][:155], html, "/sell/", theme="northvale").encode(), "text/html; charset=utf-8")
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path.startswith(("/books", "/free")) or u.path in ("/sitemap.xml", "/robots.txt") or re.match(r"^/[0-9a-f]{32}\.txt$", u.path):
            from . import site                       # public book store (print on demand; sales pictures only)
            db = get_db()
            if u.path == "/sitemap.xml":
                return self._send(200, site.sitemap(db).encode(), "application/xml")
            if u.path == "/robots.txt":
                return self._send(200, site.robots().encode(), "text/plain")
            if u.path.endswith(".txt"):
                key = site.indexnow_key(db)
                return self._send(200, key.encode(), "text/plain") if u.path == f"/{key}.txt" else self._send(404, {"error": "not found"})
            r = site.render(db, u.path)
            if r and r[0] == 301:
                self.send_response(301)
                self.send_header("Location", r[1])
                self.send_header("Content-Length", "0")
                self.end_headers()
                return None
            if r:
                if r[0] == 200:                          # count the visit (no cookies, no IPs; bots skipped)
                    try:
                        from . import traffic
                        own = (urlparse(site._base()).hostname or "").lower()
                        traffic.record_view(db, u.path, self.headers.get("Referer", ""), self.headers.get("User-Agent", ""),
                                            q.get("utm_source", ""), own)
                    except Exception:
                        pass
                return self._send(r[0], r[1].encode(), "text/html; charset=utf-8")
        if u.path.startswith("/out/"):                # Buy button: count the click, then send the shopper to the store
            from . import site, traffic
            parts = u.path.strip("/").split("/")
            if len(parts) == 3 and parts[2] in ("amazon", "shop"):
                db = get_db()
                b = next((x for x in site.books(db) if x["token"] == parts[1]), None)
                url = (b or {}).get("buy", {}).get(parts[2])
                if url:                                    # only a link the owner saved: never an open redirect
                    if parts[2] == "amazon":
                        from . import affiliate
                        url = affiliate.tag_url(url)[0]
                    try:
                        traffic.record_out(db, f"/books/{b['slug']}", traffic.store_of(url), self.headers.get("User-Agent", ""))
                    except Exception:
                        pass
                    self.send_response(302)
                    self.send_header("Location", url)
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Referrer-Policy", "no-referrer-when-downgrade")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return None
            return self._send(404, {"error": "not found"})
        if u.path in ("/ebay/connect", "/ebay/callback"):   # connect eBay from a phone (owner signs in on eBay)
            from . import ebay_oauth
            qs = parse_qs(u.query)
            if u.path == "/ebay/connect":
                if not self._auth():
                    return self._send(401, {"error": "auth: open /ebay/connect?key=<dashboard password>"})
                url = ebay_oauth.consent_url()
                if not url:
                    return self._send(400, {"error": "add EBAY_CLIENT_ID, EBAY_CLIENT_SECRET and EBAY_RUNAME first"})
                self.send_response(302)
                self.send_header("Location", url)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return None
            ok, msg = ebay_oauth.callback((qs.get("code") or [""])[0], (qs.get("state") or [""])[0])
            page = f"<!doctype html><meta name=viewport content='width=device-width'><h2>{'Done' if ok else 'Not connected'}</h2><p>{_html.escape(msg)}</p>"
            return self._send(200 if ok else 400, page.encode(), "text/html; charset=utf-8")
        if u.path == "/ebay/account-deletion":          # public: eBay's endpoint verification challenge
            from . import ebay_compliance
            code = (parse_qs(u.query).get("challenge_code") or [""])[0][:200]
            resp = ebay_compliance.challenge(code)
            return self._send(200 if resp else 400, {"challengeResponse": resp} if resp else {"error": "not configured"})
        if u.path == "/health":
            eng = get_engine()
            return self._send(200, {"midas": "running", "engine_alive": bool(getattr(eng, "_thread", None) and eng._thread.is_alive()),
                                    "cycle": getattr(eng, "cycle", 0)})
        if u.path.startswith("/api/"):
            if not self._auth():
                return self._send(401, {"error": "auth"})
            route = {
                "/api/hub/overview": lambda: __import__("midas.hub", fromlist=["x"]).overview(
                    get_db(), _days(q), q.get("view", "real") != "practice"),
                "/api/hub/products": lambda: __import__("midas.hub", fromlist=["x"]).products(
                    get_db(), _days(q), q.get("view", "real") != "practice"),
                "/api/hub/toplists": lambda: __import__("midas.toplists", fromlist=["x"]).summary(get_db()),
                "/api/hub/programs": lambda: __import__("midas.hub", fromlist=["x"]).programs(get_db()),
                "/api/hub/distributors": lambda: __import__("midas.hub", fromlist=["x"]).distributors(get_db()),
                "/api/hub/assistant": lambda: __import__("midas.hub", fromlist=["x"]).assistant(get_db()),
                "/api/hub/brain": lambda: __import__("midas.hub", fromlist=["x"]).brain(get_db()),
                "/api/hub/research": lambda: __import__("midas.research_teams", fromlist=["x"]).brief(get_db()),
                "/api/hub/restock": lambda: {"targets": (get_db().get_setting("restock_targets") or [])[:200],
                                             "suppliers": [s.get("name") for s in (get_db().get_setting("suppliers") or [])]},
                "/api/hub/product": lambda: __import__("midas.hub", fromlist=["x"]).product(
                    get_db(), q.get("key", ""), _days(q), q.get("view", "real") != "practice"),
                "/api/overview": lambda: overview(),
                "/api/earnings": lambda: __import__("midas.earnings", fromlist=["report"]).report(
                    get_db(), int(q.get("days") or 0) or None),
                "/api/retail": lambda: retail_ops.snapshot(get_db()),
                "/api/commerce-loop": lambda: commerce_loop.snapshot(get_db()),
                "/api/programs": lambda: programs_payload(),
                "/api/products": lambda: products(q.get("status")),
                "/api/pipeline": lambda: pipeline(),
                "/api/creatives": lambda: get_db().q(
                    "SELECT c.*, p.name product FROM creatives c JOIN products p ON p.id=c.product_id "
                    + ("WHERE c.product_id=? " if q.get("product_id") else "WHERE c.status!='retired' ")
                    + "ORDER BY c.status='winner' DESC, c.id DESC LIMIT 120",
                    (int(q["product_id"]),) if q.get("product_id") else ()),
                "/api/system": lambda: system(),
                "/api/settings": lambda: settings_payload(),
                "/api/chat": lambda: get_db().q("SELECT role,content,ts FROM chat WHERE session=? ORDER BY id LIMIT 200",
                                                (q.get("session", "default"),)),
                "/api/learnings": lambda: brain.summary(get_db()),
                "/api/organic": lambda: organic_summary(),
                "/api/studio": lambda: studio_payload(),
                "/api/growth": lambda: growth_payload(),
                "/api/alerts": lambda: get_db().q("SELECT * FROM alerts ORDER BY id DESC LIMIT 100"),
                "/api/lab": lambda: {**lab.STATUS, "last": get_db().get_setting("_lab_last")},
                "/api/jobs": lambda: {k: {kk: vv for kk, vv in v.items() if kk != "result"} | ({"result": v["result"]} if k == q.get("id") else {})
                                      for k, v in list(JOBS.items())[-20:]},
                "/api/hq": lambda: _hq_status(),
                "/api/adteam": lambda: __import__("midas.adteam", fromlist=["status"]).status(db),
                "/api/ledger": lambda: get_db().q("SELECT l.*, p.name FROM ledger l LEFT JOIN products p ON p.id=l.product_id ORDER BY l.id DESC LIMIT 300"),
            }.get(u.path)
            if not route:
                return self._send(404, {"error": "not found"})
            try:
                if u.path.startswith("/api/hub/"):        # read-only views: reuse an answer for a few seconds (CPU is scarce)
                    key, now = self.path, time.time()
                    hit = _HUB_CACHE.get(key)
                    if hit and now - hit[0] < HUB_TTL:
                        return self._send(200, hit[1])
                    body = json.dumps(route(), default=str).encode()
                    if len(_HUB_CACHE) > 200:
                        _HUB_CACHE.clear()
                    _HUB_CACHE[key] = (now, body)
                    return self._send(200, body)
                return self._send(200, route())
            except Exception as e:
                return self._send(500, {"error": str(e)})
        if u.path.startswith("/files/") or u.path.startswith("/pub/"):
            return self._serve_build_file(u.path)
        if u.path.startswith("/ch/"):
            return self._serve_channel_file(u.path)
        if u.path == "/login":
            if _dashboard_password() and self._auth():
                return self._redirect("./")
            return self._send(200, _login_page().encode(), "text/html; charset=utf-8")
        if u.path == "/logout":
            return self._redirect("login", cookie="")
        path = WEB / ("index.html" if u.path in ("/", "") else u.path.lstrip("/"))
        if not path.resolve().is_relative_to(WEB.resolve()) or not path.exists():
            path = WEB / "index.html"
        if path.suffix == ".html" and _dashboard_password():     # every dashboard page needs sign-in
            if not self._auth():
                return self._redirect("login")             # the dashboard itself opens only after sign-in
            if parse_qs(u.query).get("key"):                # old ?key= link: sign in with a cookie, clean the address
                return self._redirect("./", cookie=_session_token(_dashboard_password()))
        ctype = mimetypes.guess_type(str(path))[0] or "text/html"
        if path.suffix == ".html":
            return self._send(200, path.read_bytes(), ctype)
        return self._static(path, ctype)

    def _static(self, path, ctype):
        """Scripts, styles, images: compressed once, and the browser keeps them until they change (ETag)."""
        st = path.stat()
        tag = f'"{int(st.st_mtime)}-{st.st_size}"'
        if self.headers.get("If-None-Match") == tag:
            self.send_response(304); self.send_header("ETag", tag); self.send_header("Cache-Control", "no-cache"); self.end_headers()
            return None
        gz = "gzip" in (self.headers.get("Accept-Encoding") or "") and ctype.split(";")[0] in GZIP_TYPES
        key = (str(path), tag, gz)
        data = _STATIC_CACHE.get(key)
        if data is None:
            data = path.read_bytes()
            if gz:
                import gzip
                data = gzip.compress(data, 6)
            _STATIC_CACHE[key] = data
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("ETag", tag)
        self.send_header("Cache-Control", "no-cache")      # revalidate (cheap 304), so a new deploy shows at once
        if gz:
            self.send_header("Content-Encoding", "gzip"); self.send_header("Vary", "Accept-Encoding")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)
        return None

    def _serve_build_file(self, path):
        """/files/<build_id>/<file> (dashboard, needs auth) and /pub/<token>/<file> (public, for the printer)."""
        parts = path.strip("/").split("/")
        if len(parts) != 3 or not _re.match(r"^[\w.-]+$", parts[2]) or parts[2] == "art_ops.json":
            return self._send(404, {"error": "not found"})
        db = get_db()
        if parts[0] == "files":
            if not self._auth():
                return self._send(401, {"error": "auth"})
            row = db.one("SELECT dir FROM builds WHERE build_id=?", (parts[1],))
        else:
            row = db.one("SELECT dir FROM builds WHERE token=?", (parts[1],))
            from .n8n import PUBLIC_RE        # print files for the printer + marketing images/videos for social posts
            if parts[2] not in ("interior.pdf", "cover_lulu.pdf", "cover_kdp.pdf", "cover_front.png") and \
                    not _re.match(PUBLIC_RE, parts[2]):
                row = None
        if not row:
            return self._send(404, {"error": "not found"})
        f = Path(row["dir"]) / parts[2]
        if not f.is_file() and f.suffix == ".jpg" and f.with_suffix(".png").is_file():
            try:                                   # JPEG copy on demand (Instagram and some printers want JPEG)
                from PIL import Image
                Image.open(f.with_suffix(".png")).convert("RGB").save(f, "JPEG", quality=92)
            except Exception:
                pass
        if not f.is_file() or f.resolve().parent != Path(row["dir"]).resolve():
            return self._send(404, {"error": "not found"})
        ctype = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".mp4": "video/mp4", ".json": "application/json",
                 ".wav": "audio/wav"}.get(f.suffix, "application/octet-stream")
        return self._send(200, f.read_bytes(), ctype)

    def _serve_channel_file(self, path):
        """/ch/<token>/<file>: an APPROVED channel video (or its thumbnail) for n8n to upload. Streamed in chunks,
        because long calm videos are hundreds of MB."""
        from . import channels
        parts = path.strip("/").split("/")
        if len(parts) != 3 or not _re.match(r"^[\w-]{20,}$", parts[1]) or not _re.match(r"^[\w.-]+\.(mp4|png)$", parts[2]):
            return self._send(404, {"error": "not found"})
        item = next((i for i in channels.queue(get_db()) if i.get("token") == parts[1]
                     and i["status"] in ("approved", "sent")), None)
        f = Path(item["file"] if parts[2].endswith(".mp4") else item.get("thumb") or "") if item else None
        if not f or f.name != parts[2] or not f.is_file():
            return self._send(404, {"error": "not found"})
        size = f.stat().st_size
        self.send_response(200)
        self.send_header("Content-Type", "video/mp4" if f.suffix == ".mp4" else "image/png")
        self.send_header("Content-Length", str(size))
        self.end_headers()
        with f.open("rb") as fh:
            while True:
                chunk = fh.read(1 << 20)
                if not chunk:
                    break
                self.wfile.write(chunk)

    def _hook(self, action):
        """n8n -> MIDAS. Only HMAC-signed requests are accepted (shared secret N8N_SHARED_SECRET)."""
        from . import n8n
        if not _rate_ok("hook:" + self._ip(), 120):         # check the rate before reading anything
            return self._send(429, {"error": "slow down"})
        n = int(self.headers.get("Content-Length") or 0)
        if n < 0 or n > 2_000_000:
            return self._send(413, {"error": "too large"})
        raw = self.rfile.read(n) if n else b""
        if not n8n.verify(raw, self.headers.get("X-Midas-Signature")):
            return self._send(401, {"error": "bad signature"})
        try:
            data = json.loads(raw or b"{}")
        except ValueError:
            return self._send(400, {"error": "json expected"})
        e = get_engine()
        with e.lock:
            return self._send(200, n8n.handle(get_db(), action, data if isinstance(data, dict) else {}, e))

    def do_POST(self):
        _HUB_CACHE.clear()                              # any change: the next view is fresh
        u = urlparse(self.path)
        if u.path == "/ebay/account-deletion":          # public: eBay account-deletion notice -> erase, then 200
            if not _rate_ok("ebaydel:" + self._ip(), 120):
                return self._send(429, {"error": "slow down"})
            try:
                b = self._body(PUBLIC_MAX_BODY)
            except Exception:
                b = {}
            from . import ebay_compliance
            ebay_compliance.handle(get_db(), b)
            return self._send(200, {"ok": True})
        if u.path == "/login":                          # sign-in form -> 30-day signed cookie
            pw = _dashboard_password()
            ip = self._ip()
            fails = _FAILS.get(ip, [0, 0.0])
            if not pw or (fails[0] >= 10 and time.time() - fails[1] < 900):
                return self._send(429, _login_page("Too many tries. Wait 15 minutes and try again.").encode(),
                                  "text/html; charset=utf-8")
            try:
                n = min(int(self.headers.get("Content-Length") or 0), 4096)
                given = parse_qs(self.rfile.read(n).decode("utf-8", "replace")).get("password", [""])[0]
            except Exception:
                given = ""
            if given and hmac.compare_digest(given.encode(), str(pw).encode()):
                _FAILS.pop(ip, None)
                return self._redirect("./", cookie=_session_token(pw))
            _FAILS[ip] = [fails[0] + 1, time.time()]
            return self._send(401, _login_page("That password didn't match. Try again.").encode(), "text/html; charset=utf-8")
        if u.path.startswith("/hook/"):
            return self._hook(u.path.split("/", 2)[2][:40])
        if u.path in ("/books/join", "/free/join"):  # parent sign-up form on the public store
            if not _rate_ok("join:" + self._ip(), 10):
                return self._send(429, b"Slow down", "text/plain")
            from . import site
            n = int(self.headers.get("Content-Length") or 0)
            form = {k: v[0] for k, v in parse_qs(self.rfile.read(min(n, 4000)).decode("utf-8", "replace")).items()}
            ok = site.join(get_db(), form)
            msg = ("<h1>You're in!</h1><p>We'll email you when new books come out.</p>" if ok else
                   "<h1>Almost!</h1><p>Please enter a valid email and tick the box.</p>") + "<p><a href='/books/'>Back to the books</a></p>"
            return self._send(200 if ok else 400, site._layout("Thanks!", "", msg, "/books/").encode(), "text/html; charset=utf-8")
        if u.path == "/api/sellers":       # public: a seller anywhere asks to be contacted (consent required)
            if not _rate_ok("sellers:" + self._ip(), 10):
                return self._send(429, {"error": "slow down"})
            try:
                b = self._body(PUBLIC_MAX_BODY)
                email = str(b.get("contact", "")).strip().lower()[:200]
                if not _re.match(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", email) or not b.get("consent") or not b.get("address"):
                    return self._send(400, {"error": "address, valid email and consent required"})
                from . import re_global
                lead = re_global.add_lead(get_db(), str(b.get("country", ""))[:6], str(b["address"])[:200],
                                          _re.sub(r"[^\d.]", "", str(b.get("price", "")))[:12] or 0, email, "form",
                                          source="sell_page", consent=True, lang=str(b.get("lang", ""))[:2])
                return self._send(200, {"ok": True, "new": bool(lead)})
            except Exception:
                return self._send(400, {"error": "bad request"})
        if u.path == "/api/buyers":        # public: real estate buyers join the deal list (every buyer gets every deal)
            if not _rate_ok("buyers:" + self._ip(), 10):
                return self._send(429, {"error": "slow down"})
            try:
                b = self._body(PUBLIC_MAX_BODY)
                email = str(b.get("email", "")).strip().lower()[:200]
                name = str(b.get("name", "")).strip()[:100]
                if not name or not _re.match(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", email) or not b.get("consent"):
                    return self._send(400, {"error": "name, valid email and consent required"})
                from . import realestate
                realestate.add_buyer(get_db(), name, email, str(b.get("buys", "any property"))[:200], source="signup")
                return self._send(200, {"ok": True})
            except Exception:
                return self._send(400, {"error": "bad request"})
        if u.path == "/api/subscribe":     # public: landing pages post opt-ins here
            if not _rate_ok(self._ip()):
                return self._send(429, {"error": "slow down"})
            try:
                b = self._body(PUBLIC_MAX_BODY)
                email = str(b.get("email", "")).strip().lower()[:200]
                if not _re.match(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", email) or not b.get("consent"):
                    return self._send(400, {"error": "valid email and consent required"})
                get_db().x("INSERT OR IGNORE INTO subscribers(ts,email,source,opted_in) VALUES(?,?,?,1)",
                           (time.time(), email, str(b.get("source", ""))[:80]))
                from . import n8n                     # consented sign-up -> n8n welcome emails (Brevo, free)
                n8n.emit("subscriber", n8n.subscriber_context(get_db(), email, str(b.get("source", ""))[:80]))
                return self._send(200, {"ok": True})
            except Exception:
                return self._send(400, {"error": "bad request"})
        if not self._auth():
            return self._send(401, {"error": "auth"})
        try:
            b = self._body()
            return self._send(200, self.route_post(u.path, b))
        except Exception as e:
            return self._send(500, {"error": f"{type(e).__name__}: {e}"})

    def route_post(self, path, b):
        db, e = get_db(), get_engine()
        if path == "/api/retail":
            from . import retail_ops
            action = b.get("action", "snapshot")
            if action == "add_candidate":
                return retail_ops.add_candidate(db, b)
            if action == "add_supplier":
                return retail_ops.add_supplier(db, b)
            if action == "run":
                return retail_ops.run_cycle(db, external_scan=True)
            if action == "decide":
                return retail_ops.decide_handoff(db, b)
            if action == "outcome":
                return retail_ops.record_outcome(db, b)
            if action == "supplier_links":
                candidate = db.one("SELECT * FROM retail_candidates WHERE id=?", (int(b.get("candidate_id") or 0),))
                if not candidate:
                    return {"error": "candidate not found"}
                return retail_ops.supplier_search_links(candidate)
            return retail_ops.snapshot(db)
        if path == "/api/engine":
            a = b.get("action")
            if a == "pause":
                e.set_paused(True)
            elif a == "resume":
                e.set_paused(False)
            elif a == "tick":
                return {"ok": bool(e.tick()), "busy": False}
            elif a == "reset_sim":
                with e.lock:
                    db.x("DELETE FROM ledger WHERE simulated=1")
                    db.x("DELETE FROM creatives WHERE product_id IN (SELECT id FROM products WHERE channel='simulated')")
                    db.x("DELETE FROM products WHERE channel='simulated'")
                    db.x("DELETE FROM opportunities")
                    db.x("DELETE FROM learnings")
                    db.x("DELETE FROM alerts")
                    db.x("DELETE FROM metrics_daily")
                    e.defensive = False
                    db.set_setting("_defensive", False)
                    db.log("warn", "owner", "simulation reset: fresh start")
                return {"ok": True}
            elif a == "hunt":
                with e.lock:
                    return {"queued": scanner.hunt(db)}
            elif a == "evolve":
                evolve.evolve_cycle(db)
            return {"ok": True, "paused": e.paused}
        if path == "/api/budget":
            pid = int(b["product_id"])
            if "max_budget" in b:
                p = db.one("SELECT data FROM products WHERE id=?", (pid,))
                d = json.loads(p["data"] or "{}")
                d["max_budget"] = float(b["max_budget"]) if b["max_budget"] not in (None, "") else None
                db.update("products", pid, data=d)
            if b.get("mode") == "auto":
                db.update("products", pid, budget_mode="auto")
            if "usd" in b and b["usd"] not in (None, ""):
                nb = e.set_budget(pid, float(b["usd"]), by="owner", manual=b.get("mode") != "auto")
                return {"ok": True, "daily_budget": nb}
            return {"ok": True}
        if path == "/api/product/status":
            st = b["status"]
            if st not in ("testing", "winner", "scaling", "paused", "killed"):
                return {"error": "invalid status"}
            fields = {"status": st}
            if st == "killed":
                fields["daily_budget"] = 0
            db.update("products", int(b["product_id"]), **fields)
            db.log("info", "owner", f"product #{b['product_id']} set to {st}")
            return {"ok": True}
        if path == "/api/opportunity":
            oid, a = int(b["id"]), b["action"]
            opp = db.one("SELECT * FROM opportunities WHERE id=?", (oid,))
            if not opp:
                return {"error": "opportunity not found"}
            if a == "launch":
                with e.lock:
                    return {"product_id": e.launch(opp)}
            if a == "reject":
                db.update("opportunities", oid, status="rejected", reason="rejected by owner")
            if a == "boost":
                db.x("UPDATE opportunities SET score=MIN(1.0,score+0.15) WHERE id=?", (oid,))
            return {"ok": True}
        if path == "/api/settings":
            saved = {}
            for k, v in b.items():
                if k in config.DEFAULTS:
                    saved[k] = config.set(db, k, v)
            db.log("info", "owner", f"settings updated: {', '.join(b)}")
            e.kick()
            return {"ok": True, "saved": saved}
        if path == "/api/secrets":
            config.save_secrets({k: v for k, v in b.items() if isinstance(v, str)})
            db.log("info", "owner", f"credentials updated: {', '.join(k for k, v in b.items() if v)}")
            return {"ok": True}
        if path == "/api/skill":
            a, name = b["action"], b.get("name")
            if a == "approve":
                return evolve.approve_skill(db, name)
            if a == "rollback":
                evolve.rollback(db, name, reason="owner")
                return {"ok": True}
            if a == "invent":
                return evolve.invent_skill(db, idea=b.get("idea"))
        if path == "/api/lab":
            kind = b.get("action", "compare")
            started = lab.run_async("tune" if kind == "tune" else "compare", db, apply=bool(b.get("apply")),
                                    seeds=int(b.get("seeds", 8)), cycles=int(b.get("cycles", 60)), trials=int(b.get("trials", 10)))
            return {"ok": started, "busy": not started}
        if path == "/api/lab/apply":
            last = db.get_setting("_lab_last") or {}
            best = (last.get("data") or {}).get("best") if last.get("kind") == "tune" else None
            if not best:
                return {"error": "no tuning result to apply"}
            for k, v in best["params"].items():
                if k in lab.TUNABLE or k in ("allocator", "funding_mode"):
                    config.set(db, k, v)
            db.log("evolve", "lab", "owner applied Lab-tuned parameters")
            return {"ok": True}
        if path == "/api/studio":
            from .studio import manager
            a = b.get("action")
            if a == "build":
                with e.lock:
                    r = manager.build(db, b.get("kind", "toddler_coloring"), b.get("theme", "first words"), b.get("title") or None,
                                      int(b.get("pages", 30)), b.get("product_id"), wallet=e.wallet()["available"]
                                      if config.get(db, "funding_mode") == "bootstrap" else None)
                return {"ok": True, "build_id": r["build_id"]}
            if a == "video":
                r = manager.make_video(db, b["build_id"], b.get("hooks"), tuple(b.get("ratios") or ("9:16", "1:1")),
                                       wallet=e.wallet()["available"] if config.get(db, "funding_mode") == "bootstrap" else None)
                return {"ok": any(v["status"] == "ready" for v in r), "videos": r}
            if a == "fulfill":
                return manager.fulfill(db, b["build_id"], b["order_ref"], b["address"], b.get("email", ""), b.get("shipping", "MAIL"))
            if a == "delete":
                manager.delete(db, b["build_id"])
                return {"ok": True}
            if a == "links":                         # owner pastes where the book is for sale -> store page gets Buy buttons
                return save_store_links(db, b.get("build_id"), b.get("shop_url", ""), b.get("amazon_url", ""))
            return {"error": "unknown action"}
        if path == "/api/hub/toplists":             # Top 10 lists: build one now, re-plan the week, switch a platform on/off
            from . import social_composio, toplists
            a = b.get("action")
            if a == "live":
                p = str(b.get("platform") or "")
                if p not in ("pinterest", "facebook", "instagram"):
                    return {"ok": False, "error": "unknown platform"}
                social_composio.set_live(db, p, bool(b.get("on")))
                return {"ok": True, "platform": p, "live": bool(b.get("on"))}
            if a == "plan":
                return {"ok": True, "plan": toplists.plan(db, force=True)["topics"]}
            if a == "build":

                def job():
                    return toplists.tick(db)
                return {"ok": True, "job": _run_job("toplist", job)}
            return {"ok": False, "error": "unknown action"}
        if path == "/api/hub/research":             # owner picks which categories the research covers (or all)
            from . import demand_feeds
            if b.get("action") == "categories":
                cats = b.get("categories")
                pick = [] if cats == "all" else [c for c in (cats or []) if c in demand_feeds.CATEGORIES]
                db.set_setting("research_categories", pick)
                return {"ok": True, "categories": pick or "all"}
            return {"ok": False, "error": "unknown action"}
        if path == "/api/hub/distributor":          # owner approves / rejects a distributor, or runs the scouts now
            from . import distributor_scouts as ds
            if b.get("action") == "paperwork":       # owner ticks the documents they have (LLC, EIN, permit...)
                from . import distributor_fit
                have = {k: bool((b.get("paperwork") or {}).get(k)) for k in distributor_fit.PAPERS}
                db.set_setting("owner_paperwork", have)
                return {"ok": True, "paperwork": have}
            if b.get("action") == "fitcheck":        # run the fit check now
                from . import distributor_fit
                return {"ok": True, "job": _run_job("fitcheck", lambda: distributor_fit.tick(db, n=6))}
            if b.get("action") == "scout":
                from . import scout_teams

                def job():
                    return scout_teams.run(db)
                return {"ok": True, "job": _run_job("scouts", job)}
            try:
                ds.set_status(db, int(b.get("id") or 0), str(b.get("status") or ""))
                return {"ok": True}
            except ValueError as ex:
                return {"ok": False, "error": str(ex)}
        if path == "/api/hub/link":                 # owner pastes a product link; MIDAS puts it where it belongs
            from . import linkdrop
            shot = None
            if b.get("screenshot"):
                import tempfile
                raw = base64.b64decode(str(b["screenshot"]).split(",", 1)[-1])
                if len(raw) > 12_000_000:
                    return {"ok": False, "error": "screenshot too large"}
                with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
                    f.write(raw)
                    shot = f.name
            try:
                return linkdrop.add(db, str(b.get("url") or ""), b.get("kind") or None, b.get("title") or None,
                                    b.get("price") or None, shot)
            finally:
                if shot:
                    __import__("os").unlink(shot)
        if path == "/api/hub/task":                 # owner ticks off a "Needs you" item
            tasks = db.get_setting("_human_tasks") or []
            for t in tasks:
                if not t.get("done") and t.get("title") == b.get("title"):
                    t["done"] = True
                    break
            db.set_setting("_human_tasks", tasks)
            return {"ok": True}
        if path == "/api/adteam":
            from . import adteam
            if b.get("action") == "run":
                with e.lock:
                    return adteam.run(db, e, force=True)
            return {"error": "unknown action"}
        if path == "/api/sale":            # owner-reported real sale, or a KDP/store report upload
            from . import sales_sync
            store = str(b.get("store") or "").strip().lower() or None
            if b.get("report"):
                raw = base64.b64decode(str(b["report"]).split(",", 1)[-1])
                fn = str(b.get("filename") or "report.xlsx")
                if store and (store.startswith("commission:") or store in ("amazon_associates", "ebay_partner_network",
                                                                            "walmart_creator", "tiktok_shop_affiliate")):
                    from . import commissions      # affiliate earnings reports are commissions, not product sales
                    return commissions.import_report(db, store.replace("commission:", ""), raw, fn)
                return sales_sync.import_report(db, raw, fn, store)
            ch = store or b.get("channel") or "manual"
            if ch in ("amazon_associates", "ebay_partner_network", "walmart_creator", "tiktok_shop_affiliate"):
                ch = "commission:" + ch                    # affiliate money shows under its network, not as a store sale
            return sales_sync.record_sale(db, b.get("title"), b.get("amount", 0), b.get("qty", 1), ch,
                                          b.get("product_id"), note=str(b.get("note", ""))[:80])
        if path == "/api/forge":
            from .studio import forge, manager
            a = b.get("action")
            if a == "status":
                return forge.engine_status(db)
            if a == "import":          # phone upload: images as base64 (data URLs ok)
                imgs = [base64.b64decode(str(x).split(",", 1)[-1]) for x in (b.get("images") or [])][:60]
                if not imgs:
                    return {"error": "no images"}
                args = (b.get("theme") or "my pictures", b.get("title") or None, int(b.get("age", 6)), b.get("captions"))

                def job():
                    with e.lock:
                        return manager.build_from_pictures(db, imgs, *args)
                return {"ok": True, "job": _run_job("import", job), "check": "/api/jobs?id=<job>"}
            return {"error": "unknown action"}
        if path == "/api/content":
            cid, a = int(b["id"]), b.get("action")
            if a == "posted":
                db.update("content", cid, status="posted", url=str(b.get("url", ""))[:300])
            elif a == "skip":
                db.update("content", cid, status="skipped")
            elif a == "publish":
                return {"ok": publisher.publish(db, cid)}
            return {"ok": True}
        if path == "/api/alerts/ack":
            db.x("UPDATE alerts SET acked=1" + (" WHERE id=?" if b.get("id") else ""), (b["id"],) if b.get("id") else ())
            return {"ok": True}
        if path == "/api/chat":
            return agent.chat(b.get("message", ""), session=b.get("session", "default"))
        if path == "/api/chat/clear":
            db.x("DELETE FROM chat WHERE session=?", (b.get("session", "default"),))
            return {"ok": True}
        return {"error": "unknown route"}


def serve(host=None, port=8787):
    if host is None:
        # safe default: only this machine can reach the dashboard unless a password protects it
        host = "0.0.0.0" if _dashboard_password() else "127.0.0.1"
    if host not in ("127.0.0.1", "localhost") and not _dashboard_password():
        print("  WARNING: dashboard is reachable from the network WITHOUT a password. "
              "Set DASHBOARD_PASSWORD in Settings or data/secrets.json.", flush=True)
    httpd = ThreadingHTTPServer((host, port), Handler)
    print(f"\n  MIDAS dashboard ->  http://localhost:{port}\n", flush=True)
    httpd.serve_forever()
