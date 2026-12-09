"""Read-only sales audit run INSIDE the live server: where every sale would go, what is connected, what is missing.
Prints names, counts and statuses only, never a key or token. Changes nothing.

    python3 ops/sales_audit.py
"""
import json
import os
import sqlite3
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path("/app") if Path("/app/midas").exists() else Path.cwd()
sys.path[:0] = [str(ROOT), str(ROOT / "midas")]


def section(t):
    print(f"\n== {t}", flush=True)


def get(url, headers=None, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": "Northvale-audit/1.0", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode() or "{}")


def ro(path):
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
    con.row_factory = sqlite3.Row
    return con


def safe(name, fn):
    try:
        r = fn()
        print(f"{name}: {r}", flush=True)
        return r
    except Exception as e:  # noqa: BLE001
        print(f"{name}: ERROR {type(e).__name__}: {str(e)[:220]}", flush=True)


section("Keys present (names only)")
for k in ("GUMROAD_TOKEN", "PRINTIFY_TOKEN", "PRINTIFY_SHOP_ID", "AMAZON_ASSOC_TAG", "EBAY_CAMPAIGN_ID", "SHOPIFY_STORE",
          "SHOPIFY_TOKEN", "ETSY_KEYSTRING", "COMPOSIO_API_KEY", "MINTMOGUL_PAY_TO_EVM", "CDP_API_KEY_ID", "PUBLIC_URL",
          "MINTMOGUL_PUBLIC_URL", "SITE_URL", "NTFY_TOPIC", "MIDAS_OWNER_TOKEN", "SMTP_HOST", "BREVO_API_KEY",
          "EBAY_CLIENT_ID", "EBAY_CLIENT_SECRET", "EBAY_VERIFICATION_TOKEN", "COMPOSIO_CONNECT_KEY", "KAGGLE_API_TOKEN"):
    print(f"{k}: {'set' if os.environ.get(k) else 'missing'}")
print("MINTMOGUL_X402_NETWORK:", os.environ.get("MINTMOGUL_X402_NETWORK") or "(default eip155:84532 = Base TESTNET)")
print("MINTMOGUL_X402_FACILITATOR host:", (os.environ.get("MINTMOGUL_X402_FACILITATOR") or "x402.org (testnet)").split("/")[2:3])
print("PUBLIC_URL value:", os.environ.get("PUBLIC_URL") or os.environ.get("MINTMOGUL_PUBLIC_URL"))

section("MIDAS database")
mpath = Path(os.environ.get("MIDAS_DATA") or ROOT / "midas" / "data") / "midas.db"
print("path:", mpath, "exists:", mpath.exists())
if mpath.exists():
    m = ro(mpath)
    st = {r["key"]: r["value"] for r in m.execute("SELECT key, value FROM settings")}
    for k in ("mode", "_sales_since", "organic_enabled"):
        print(k, "=", (st.get(k) or "")[:200])
    print("seen sale ids:", len(json.loads(st.get("_sales_seen") or "[]")))
    for r in m.execute("SELECT simulated, kind, COUNT(*) n, ROUND(SUM(amount),2) s FROM ledger GROUP BY simulated, kind"):
        print("ledger", dict(r))
    print("real revenue rows (latest 15):")
    for r in m.execute("SELECT datetime(ts,'unixepoch') t, product_id, amount, note FROM ledger WHERE simulated=0 AND kind='revenue' ORDER BY ts DESC LIMIT 15"):
        print("  ", dict(r))
    print("products:", m.execute("SELECT COUNT(*) FROM products").fetchone()[0],
          "builds:", m.execute("SELECT COUNT(*) FROM builds").fetchone()[0])
    print("builds with store links:")
    for r in m.execute("SELECT build_id, product_id, title, status, listing FROM builds ORDER BY ts DESC LIMIT 60"):
        try:
            lst = json.loads(r["listing"] or "{}")
        except Exception:  # noqa: BLE001
            lst = {}
        links = lst.get("store_links") or {}
        if links:
            print("  ", r["build_id"], "pid", r["product_id"], (r["title"] or "")[:50], r["status"], {k: (v or "")[:70] for k, v in links.items()})
    print("recent sales/commission log lines:")
    for r in m.execute("SELECT datetime(ts,'unixepoch') t, level, module, message FROM events WHERE module IN ('sales','commissions','printify','fulfill') ORDER BY ts DESC LIMIT 15"):
        print("  ", dict(r))
    try:
        print("commissions:", [dict(r) for r in m.execute("SELECT network, status, COUNT(*) n, SUM(amount) s FROM commissions GROUP BY network, status")])
    except Exception as e:  # noqa: BLE001
        print("commissions: none", e)
    try:
        print("fulfillments:", [dict(r) for r in m.execute("SELECT status, COUNT(*) n FROM fulfillments GROUP BY status")])
    except Exception as e:  # noqa: BLE001
        print("fulfillments:", e)
    mnames = [r[0] for r in m.execute("SELECT name FROM products")] + [r[0] for r in m.execute("SELECT title FROM builds")]

section("Storefront (MintMogul) database")
spath = Path(os.environ.get("MINTMOGUL_DATA") or ROOT / "var") / "mintmogul.db"
print("path:", spath, "exists:", spath.exists())
if spath.exists():
    s = ro(spath)
    for q in ("SELECT status, COUNT(*) n FROM products GROUP BY status",
              "SELECT marketplace, status, COUNT(*) n FROM listings GROUP BY marketplace, status",
              "SELECT simulated, kind, COUNT(*) n, ROUND(SUM(amount),2) s FROM ledger GROUP BY simulated, kind",
              "SELECT status, COUNT(*) n FROM orders GROUP BY status"):
        safe(q.split("FROM")[1].split()[0], lambda q=q: [dict(r) for r in s.execute(q)])
try:
    import tomllib
    pol = tomllib.loads((ROOT / "policy.toml").read_text())
    print("policy live_payments:", pol.get("live_payments", pol.get("owner", {}).get("live_payments")),
          "public_publishing:", pol.get("public_publishing", pol.get("owner", {}).get("public_publishing")))
except Exception as e:  # noqa: BLE001
    print("policy:", e)

section("Gumroad (live, read-only)")
gt = os.environ.get("GUMROAD_TOKEN")
if gt:
    me = safe("account", lambda: {k: get(f"https://api.gumroad.com/v2/user?access_token={gt}").get("user", {}).get(k) for k in ("name", "url")})
    prods = safe("products", lambda: [{"name": p.get("name"), "published": p.get("published"), "price": p.get("price"),
                                       "sales": p.get("sales_count"), "url": p.get("short_url"), "id": p.get("id")}
                                      for p in get(f"https://api.gumroad.com/v2/products?access_token={gt}").get("products", [])])
    sales = safe("sales last 60 days", lambda: [{k: x.get(k) for k in ("id", "product_name", "product_id", "price", "refunded",
                                                                     "chargedback", "disputed", "created_at")}
                                                for x in get(f"https://api.gumroad.com/v2/sales?access_token={gt}&after="
                                                             + time.strftime("%Y-%m-%d", time.gmtime(time.time() - 60 * 86400))).get("sales", [])][:20])
    if prods and mpath.exists():
        from midas import sales_sync  # noqa: E402
        print("Would a Gumroad sale land on the right product?")
        con = sqlite3.connect(f"file:{mpath}?mode=ro", uri=True)
        con.row_factory = sqlite3.Row

        class R:  # minimal read-only db wrapper for match_product
            def q(self, sql, a=()):
                return con.execute(sql, a).fetchall()
        for p in prods:
            print("  ", p["name"], "->", sales_sync.match_product(R(), p["name"]))

section("Printify (live, read-only)")
pt = os.environ.get("PRINTIFY_TOKEN")
if pt:
    h = {"Authorization": f"Bearer {pt}"}
    shops = safe("shops", lambda: get("https://api.printify.com/v1/shops.json", h))
    for sh in shops or []:                          # every store: how many products, how many published to its marketplace
        def per(sh=sh):
            d = get(f"https://api.printify.com/v1/shops/{sh['id']}/products.json?limit=50", h).get("data", [])
            return {"store": sh.get("title"), "channel": sh.get("sales_channel"), "products": len(d),
                    "published": sum(1 for x in d if (x.get("external") or {}).get("id")),
                    "newest": [x.get("title") for x in d[:4]]}
        safe(f"store {sh['id']}", per)
    sid = os.environ.get("PRINTIFY_SHOP_ID") or (shops[0]["id"] if shops else None)
    if sid:
        safe("products", lambda: [{"title": p.get("title"), "visible": p.get("visible"), "locked": p.get("is_locked"),
                                   "external": (p.get("external") or {}).get("handle")}
                                  for p in get(f"https://api.printify.com/v1/shops/{sid}/products.json?limit=20", h).get("data", [])])
        safe("orders", lambda: [{"id": o.get("id"), "status": o.get("status"), "total": o.get("total_price"),
                                 "created": o.get("created_at")} for o in get(f"https://api.printify.com/v1/shops/{sid}/orders.json?limit=10", h).get("data", [])])

section("Brand line (Northvale) on the server")
try:
    con2 = sqlite3.connect("file:/data/midas/midas.db?mode=ro", uri=True, timeout=10)
    con2.row_factory = sqlite3.Row
    row = con2.execute("SELECT value FROM settings WHERE key='_brandline_listed'").fetchone()
    done = json.loads(row["value"]) if row else {}
    print("products listed somewhere:", len(done), "| store listings:", sum(len(v) for v in done.values() if isinstance(v, dict)))
    for r in con2.execute("SELECT level, module, message FROM events WHERE module IN ('brandline','toplists','brand_line') ORDER BY id DESC LIMIT 12"):
        print(" ", r["level"], r["module"], str(r["message"])[:300])
except Exception as e:  # noqa: BLE001
    print("brand line:", e)

section("Every key the code uses: connected vs missing")
try:
    import re as _re
    from midas import config as _cfg
    names = set()
    pat = _re.compile(r"""(?:secret|getenv|environ\.get|_env|_secret)\(\s*["']([A-Z][A-Z0-9_]{3,})["']""")
    for f in list((ROOT / "midas").rglob("*.py")) + list((ROOT / "hq").rglob("*.py")) + list((ROOT / "mintmogul").rglob("*.py")):
        if "/tests/" in str(f) or "/vendor/" in str(f):
            continue
        try:
            names |= set(pat.findall(f.read_text(errors="ignore")))
        except Exception:
            pass
    skip = ("MIDAS_DATA", "MINTMOGUL_DATA", "PORT", "HOME", "PATH", "FLY_", "PYTHON")
    names = sorted(n for n in names if not n.startswith(skip))
    have = [n for n in names if (_cfg.secret(n) or os.environ.get(n))]
    print(f"  CONNECTED ({len(have)}):", ", ".join(have))
    print(f"  MISSING ({len(names) - len(have)}):", ", ".join(n for n in names if n not in have))
except Exception as e:  # noqa: BLE001
    print("  key scan failed:", str(e)[:200])

section("AI brain + research teams")
for k in ("OPENROUTER_API_KEY", "OPENROUTER_MODEL", "GEMINI_API_KEY", "GROQ_API_KEY", "TAVILY_API_KEY", "COMPOSIO_CONNECT_KEY",
          "WALMART_IO_CONSUMER_ID", "ETSY_API_KEY", "KEEPA_KEY", "EBAY_CLIENT_ID"):
    print(f"  {k}: {'set' if os.environ.get(k) else 'missing'}")
try:
    from midas import llm
    txt, route = llm.chat([{"role": "user", "content": "Reply with the single word OK."}], max_tokens=5)[:2]
    print("  brain test:", route, "->", str(txt)[:40])
except Exception as e:  # noqa: BLE001
    print("  brain test failed:", str(e)[:200])
try:
    con3 = sqlite3.connect("file:/data/midas/midas.db?mode=ro", uri=True, timeout=10)
    con3.row_factory = sqlite3.Row
    for r in con3.execute("SELECT channel, ts, data FROM research ORDER BY ts DESC LIMIT 4"):
        d = json.loads(r["data"])
        print(" ", r["channel"], time.strftime("%Y-%m-%d %H:%M", time.gmtime(r["ts"])), "niches", len(d.get("market", [])),
              "sources", len(d.get("sources", [])), "winners", d.get("winning_products", [])[:8], "edge", len(d.get("edge", [])))
        for k in ("top_sellers", "tactics", "weaknesses", "edge"):
            print("    ", k, json.dumps(d.get(k, [])[:8])[:900])
        print("     sources:", [u[:80] for u in d.get("sources", [])[:16]])
    for r in con3.execute("SELECT level, message FROM events WHERE module='research' ORDER BY id DESC LIMIT 6"):
        print(" ", r["level"], str(r["message"])[:250])
except Exception as e:  # noqa: BLE001
    print("  research:", str(e)[:200])

section("Top search pages from the server (Google / Bing)")
try:
    from midas import research_teams as _rt
    for _e in ("google", "bing"):
        try:
            _r = getattr(_rt, _e)("best selling products on Walmart 2026")
            print(f"  {_e}: {len(_r)} results", [x["url"][:70] for x in _r[:3]])
        except Exception as e:  # noqa: BLE001
            print(f"  {_e}: error {str(e)[:120]}")
except Exception as e:  # noqa: BLE001
    print("  search check:", str(e)[:150])

section("Store lists reachable from the server")
try:
    from midas import demand_feeds as _df
    _df.PAUSE = 0.5
    for _name, _fn in (("amazon movers", lambda: _df.amazon(cats=["kitchen"], kinds=["movers-and-shakers"])),
                       ("walmart", lambda: _df.walmart(["shower chair"])), ("ebay sold", lambda: _df.ebay(["resistance bands"])),
                       ("etsy", lambda: _df.etsy(["knit scarf"])), ("trends+deals", _df.trends)):
        try:
            _r = _fn()
            print(f"  {_name}: {len(_r)} items", [x["title"][:50] for x in _r[:2]],
                  f"oos={sum(1 for x in _r if x.get('out_of_stock'))}" if _name == "walmart" else "")
        except Exception as e:  # noqa: BLE001
            print(f"  {_name}: error {str(e)[:120]}")
except Exception as e:  # noqa: BLE001
    print("  lists check:", str(e)[:150])

section("Public routes")
base = "http://127.0.0.1:8080"
for p in ("/", "/books/", "/candles/", "/midas/login", "/robots.txt"):
    def hit(p=p):
        try:
            with urllib.request.urlopen(base + p, timeout=15) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code
    safe(p, hit)
print("\ndone")
