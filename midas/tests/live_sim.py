"""LIVE-mode simulation of MIDAS (not a test; run by hand: python3 tests/live_sim.py DAYS STEP_MIN OUT.json): the real engine (main cycle + sales pass) on a fast clock for N days,
with the outside world faked at the HTTP level (fake_stores.World, the real connector code runs): a distributor feed whose stock moves,
an inbox where the distributor answers POs with tracking, Apify, and no network at all (any attempt is logged).

Traces which job reads/writes which setting/table, so the connections come from what actually ran.
Usage: python3 run_sim.py DAYS STEP_MIN  -> OUT.json
"""
import builtins, contextvars, json, os, random, re, socket, sys, tempfile, threading, time, traceback

DAYS = float(sys.argv[1]) if len(sys.argv) > 1 else 3
STEP = int(sys.argv[2]) if len(sys.argv) > 2 else 5          # minutes per engine tick
D = tempfile.mkdtemp(prefix="midas_sim_")
os.environ.update(MIDAS_DATA=D, MINTMOGUL_DATA=D, FORGE_JUDGE="off", APIFY_TOKEN="sim",
                  BUSINESS_ADDRESS="Northvale Supply Co, 1 Main St, Mayville, WI 53050")
for k in ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy", "ALL_PROXY", "all_proxy"):
    os.environ.pop(k, None)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]

# ---------------------------------------------------------------- clock (starts Mon Dec 21 2026, 6:00 am Central)
REAL_TIME, REAL_LOCAL, REAL_GM, REAL_SLEEP = time.time, time.localtime, time.gmtime, time.sleep
T = [1797854400.0]                       # 2026-12-21 12:00 UTC = 6:00 Central
time.time = lambda: T[0]
time.localtime = lambda s=None: REAL_LOCAL(T[0] if s is None else s)
time.gmtime = lambda s=None: REAL_GM(T[0] if s is None else s)
time.sleep = lambda s: None              # nothing waits in the sim

# ---------------------------------------------------------------- no network: every attempt is recorded
STAGE = contextvars.ContextVar("stage", default="(outside a job)")
NET = {}
_orig_connect = socket.socket.connect


def _blocked(self, addr):
    host = str(addr[0])
    if host.startswith("127.") or host in ("localhost", "::1"):
        return _orig_connect(self, addr)
    NET.setdefault(STAGE.get(), set()).add(host)
    raise ConnectionRefusedError(f"sim: no network ({host})")


socket.socket.connect = _blocked
_orig_gai = socket.getaddrinfo


def _gai(host, *a, **k):
    if host in ("localhost", "127.0.0.1", "::1"):
        return _orig_gai(host, *a, **k)
    NET.setdefault(STAGE.get(), set()).add(str(host))
    raise socket.gaierror(f"sim: no network ({host})")


socket.getaddrinfo = _gai

from midas import db as dbm  # noqa: E402

# ---------------------------------------------------------------- data-flow tracing
READS, WRITES = {}, {}
TBL = re.compile(r"\b(?:FROM|JOIN|INTO|UPDATE|TABLE(?: IF NOT EXISTS)?)\s+([a-z_][a-z0-9_]*)", re.I)
IGNORE_KEYS = re.compile(r"^(last_run_|_slot_|slot_)")


def _note(kind, key):
    if IGNORE_KEYS.match(key):
        return
    (WRITES if kind == "w" else READS).setdefault(key, set()).add(STAGE.get())


_gs, _ss, _x, _q, _one, _ins = dbm.DB.get_setting, dbm.DB.set_setting, dbm.DB.x, dbm.DB.q, dbm.DB.one, dbm.DB.insert


def get_setting(self, k, *a, **kw):
    _note("r", "setting:" + k)
    return _gs(self, k, *a, **kw)


def set_setting(self, k, v, *a, **kw):
    _note("w", "setting:" + k)
    return _ss(self, k, v, *a, **kw)


def _sql(sql, write):
    for t in TBL.findall(sql or ""):
        if t.lower() in ("settings", "sqlite_master", "pragma_table_info"):
            continue
        _note("w" if write else "r", "table:" + t.lower())


def x(self, sql, *a, **kw):
    s = sql.lstrip().upper()
    _sql(sql, s.startswith(("INSERT", "UPDATE", "DELETE", "REPLACE")))
    return _x(self, sql, *a, **kw)


def q(self, sql, *a, **kw):
    _sql(sql, False)
    return _q(self, sql, *a, **kw)


def one(self, sql, *a, **kw):
    _sql(sql, False)
    return _one(self, sql, *a, **kw)


def insert(self, table, **kw):
    _note("w", "table:" + table)
    return _ins(self, table, **kw)


dbm.DB.get_setting, dbm.DB.set_setting, dbm.DB.x, dbm.DB.q, dbm.DB.one, dbm.DB.insert = get_setting, set_setting, x, q, one, insert

from midas import selfheal  # noqa: E402

RUNS, ERRS = {}, {}
_guard = selfheal.guard


def guard(db, stage, fn, *a, **kw):
    tok = STAGE.set(stage)
    t0 = REAL_TIME()
    try:
        out = _guard(db, stage, fn, *a, **kw)
    finally:
        STAGE.reset(tok)
    r = RUNS.setdefault(stage, {"runs": 0, "secs": 0.0, "fails": 0, "out": None})
    r["runs"] += 1
    r["secs"] += REAL_TIME() - t0
    st = selfheal.STATE.get(stage) or {}
    if st.get("last_error") and st.get("fails"):
        r["fails"] += 1
        ERRS.setdefault(stage, st["last_error"][:300])
    if out is not None:
        r["out"] = json.dumps(out, default=str)[:300]
    return out


selfheal.guard = guard

# ---------------------------------------------------------------- the outside world (real connectors, fake servers)
import urllib.request  # noqa: E402

from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import rsa  # noqa: E402
from fake_stores import World  # noqa: E402

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PEM = KEY.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
os.environ.update(WALMART_CLIENT_ID="a", WALMART_CLIENT_SECRET="b", WALMART_IO_CONSUMER_ID="c", WALMART_IO_PRIVATE_KEY=PEM, EBAY_CLIENT_ID="e",
                  EBAY_CLIENT_SECRET="f", EBAY_REFRESH_TOKEN="g", EBAY_FULFILLMENT_POLICY="BASE", EBAY_PAYMENT_POLICY="PP", EBAY_RETURN_POLICY="RP",
                  EBAY_LOCATION_KEY="home", AMAZON_SP_CLIENT_ID="h", AMAZON_SP_CLIENT_SECRET="i", AMAZON_SP_REFRESH_TOKEN="j", AMAZON_SELLER_ID="SELLER",
                  PUBLIC_URL="https://m.example")
C = lambda t, b, c, s, p, r, st="Not available": dict(title=t, brand=b, cost=c, stock=s, price=p, reviews=r, wm_stock=st)     # noqa: E731
W = World({"012345678905": C("Black Metal Desk Lamp", "Acme", 9.0, 60, 39.99, 900), "036000291452": C("Blue Tower Fan 32 inch", "Breezy", 12.0, 45, 49.99, 700),
           "070847811169": C("Red Food Storage Set 10 pc", "Kitchn", 12.0, 200, 39.99, 5100), "041789001215": C("Black Electric Kettle Stainless Steel", "Hotto", 14.0, 40, 44.99, 3300),
           "885911111119": C("Blue Phone Stand Basic", "NoName", 2.0, 500, 9.99, 3, "Available"), "052742000015": C("Nike Elite Crew Socks Black", "Nike", 9.0, 90, 34.99, 2000),
           "076174517596": C("Remington 12 Gauge Shotgun Ammo 25 Rounds", "Remington", 11.0, 80, 39.99, 4000), "071121963102": C("Red Propane Camping Fuel 16 oz", "Colman", 4.0, 120, 29.99, 2600)},
          KEY.public_key())
W.page, W.bucket = 100, (20.0, T[0])
_real_open = urllib.request.urlopen


def urlopen(req, *a, **k):
    try:
        return W.urlopen(req, *a, **k)
    except urllib.error.URLError as e:
        if "no such host" in str(e):
            NET.setdefault(STAGE.get(), set()).add(str(e).split(": ")[-1].rstrip(">"))
        raise


urllib.request.urlopen = urlopen
from midas import config, gmail_composio, notify, params, apify, engine as E  # noqa: E402

rng = random.Random(7)
MAIL, REPLIES, PINGS = [], {}, []
notify.send = lambda title, msg, *a, **k: PINGS.append((T[0], title, msg)) or True


def send(to, subject, body, opener=None, verbatim=False):
    MAIL.append({"stage": STAGE.get(), "to": to, "subject": subject, "ts": T[0]})
    m = re.search(r"NV-(\d+)", subject)
    if m and to == "po@dist.example" and not subject.startswith("CANCEL"):     # distributor answers in ~20 h
        REPLIES[m.group(1)] = (T[0] + 20 * 3600, f"Re: {subject}", f"Order NV-{m.group(1)} shipped UPS 1Z999AA10{int(m.group(1)):07d}12")
    return True, "sent"


def execute(slug, arguments, opener=None):
    if slug == "GMAIL_FETCH_EMAILS":
        return True, {"messages": [{"messageId": r, "subject": s, "messageText": b, "sender": "Orders <orders@dist.example>",
                      "messageTimestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(due))} for r, (due, s, b) in REPLIES.items() if due <= T[0] and "NV-" in arguments["query"]]}
    return False, {"error": f"sim: {slug} not faked"}


gmail_composio.send, gmail_composio.execute, gmail_composio.ready = send, execute, lambda: True
apify._call = lambda *a, **k: []
E._bg = lambda g, name, fn, *a: g(name, fn, *a)                     # hunters inline, so they're traced
SOLD, N = [], [0]


def buyers():
    """Each hour, a buyer may order a listed item that a store shows in stock."""
    for ch, shown, sell in (("walmart", W.wm["inv"], W.sell_walmart), ("ebay", {s: W.eb["items"][s]["availability"]["shipToLocationAvailability"]["quantity"] for s in W.eb["live"]}, W.sell_ebay),
                            ("amazon", {s: v["qty"] for s, v in W.az["listings"].items()}, W.sell_amazon)):
        for sku, q in list(shown.items()):
            if q and q > 0 and rng.random() < 0.06:
                n = min(1 if rng.random() < .8 else 2, q)
                N[0] += 1
                sell(f"{ch[:2].upper()}{N[0]}", sku, n)
                u = sku.replace("rs-", "")
                SOLD.append((T[0], ch, u, n))
                W.items[u]["stock"] = max(0, W.items[u]["stock"] - n)


# ---------------------------------------------------------------- run
db = dbm.DB(os.path.join(D, "midas.db"), quiet=True)
from midas import agent, server  # noqa: E402,F401
for mod in list(sys.modules.values()):
    if getattr(mod, "__name__", "").startswith("midas.") and hasattr(mod, "get_db"):
        mod.get_db = lambda: db
params.apply(db)
config.set(db, "mode", "live")
db.set_setting("suppliers", [{"name": "Dist", "feed_url": "https://dist.example/feed.csv", "format": "csv", "order_email": "po@dist.example", "ship": 4.0,
                              "returns": True, "marketplaces": ["walmart", "ebay", "amazon"], "handling_days": 1,
                              "ship_from_city": "Los Angeles", "ship_from_state": "CA", "ship_from_zip": "90058"}])
eng = E.Engine(db=db, seed=1)
steps, t_start, wall0, last_hour, over, restarted = int(DAYS * 24 * 60 / STEP), T[0], REAL_TIME(), None, [], 0
CAP = float(os.environ.get("SIM_WALL", 1500))
for i in range(steps):
    T[0] = t_start + i * STEP * 60
    h = int((T[0] - t_start) // 3600)
    if h != last_hour:
        last_hour = h
        buyers()
        if h % 24 == 23:
            W.items["012345678905"]["stock"] += 25
        if h == 30:                              # a deploy in the middle of everything: a fresh engine on the same database
            eng, restarted = E.Engine(db=db, seed=2), restarted + 1
        if h == 40:
            W.items["041789001215"]["stock"] = 0          # sold out at the distributor
    try:
        eng.tick()
    except Exception:
        ERRS.setdefault("ENGINE TICK", traceback.format_exc()[-800:])
    for u, it in W.items.items():
        s = f"rs-{u}"
        tot = (W.wm["inv"].get(s) or 0) + (W.az["listings"].get(s) or {"qty": 0})["qty"] + (
            W.eb["items"][s]["availability"]["shipToLocationAvailability"]["quantity"] if s in W.eb["live"] else 0)
        if tot > it["stock"]:
            over.append((round((T[0] - t_start) / 3600, 1), u, tot, it["stock"]))
    if REAL_TIME() - wall0 > CAP:
        print("wall-clock cap reached at step", i, file=sys.stderr)
        break
q = lambda sql: [dict(r) for r in db.q(sql)]                          # noqa: E731
try:
    from midas import approvals
    APPR = approvals.view(db)["items"]
except Exception as e:
    APPR = [str(e)]
out = {"sim_hours": round((T[0] - t_start) / 3600, 1), "steps": i + 1, "wall_secs": round(REAL_TIME() - wall0, 1), "runs": RUNS, "errors": ERRS,
       "network_tried": {k: sorted(v) for k, v in NET.items()}, "targets": [{k: t.get(k) for k in ("upc", "title", "status", "price", "why", "ebay_offer", "ebay_error", "amazon_sku", "amazon_error", "live", "error")} for t in db.get_setting("restock_targets") or []],
       "orders": q("SELECT id, channel, order_id, upc, qty, price, status, tracking, cost, note FROM orders"), "ledger": q("SELECT kind, simulated, ROUND(SUM(amount),2) s, COUNT(*) n FROM ledger GROUP BY kind, simulated"),
       "sold": SOLD, "mail": [m for m in MAIL if m["to"] != "po@dist.example"], "po": sum(m["to"] == "po@dist.example" for m in MAIL), "refused": W.bad[:200], "over": over, "pings": PINGS,
       "shown": {"walmart": W.wm["inv"], "amazon": W.az["listings"]}, "shipped": [len(W.wm["shipped"]), len(W.eb["shipped"]), len(W.az["shipped"])], "approvals": APPR,
       "tasks": (db.get_setting("_human_tasks") or [])[-60:], "logs": q("SELECT level, module, message FROM events WHERE level IN ('error','warn','heal') ORDER BY id DESC LIMIT 300"),
       "reads": {k: sorted(v) for k, v in READS.items()}, "writes": {k: sorted(v) for k, v in WRITES.items()}}
json.dump(out, open(sys.argv[3] if len(sys.argv) > 3 else "live_sim.json", "w"), default=str, indent=1)
print("done", out["sim_hours"], "h in", out["wall_secs"], "s")
