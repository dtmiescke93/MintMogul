"""The autonomous operator loop (v2).

Each cycle, under one lock so it can never double-run:
  hunt -> launch -> market day (live data or simulation) -> Bayesian decisions
  (kill / promote / retire) -> portfolio budget allocation (Thompson sampling)
  -> risk guard -> price A/B tests -> creative bandit + ad evolution -> skills
  -> self-evolution -> pipeline ranking -> maintenance.
A watchdog restarts the loop if it ever dies or stalls.
"""
import json
import random
import threading
import time

from . import (allocator, avenues, brain, config, connectors, creative, evolve, guardrails, organic, publisher,
               scanner, selfheal, simulator, stats)
from .db import get_db

ACTIVE = ("testing", "winner", "scaling")
SELLING = ("testing", "winner", "scaling", "dormant")   # dormant = listings stay up and keep selling, no new work


def jd(p):
    v = p.get("data") if isinstance(p, dict) else p
    if isinstance(v, dict):
        return v
    try:
        return json.loads(v or "{}")
    except Exception:
        return {}



def _seodata_sync():
    """Feed Google Search Console's own numbers into MintMogul's SEO data service (no-op without GSC keys)."""
    import sys as _sys
    from pathlib import Path as _P
    root = str(_P(__file__).resolve().parents[2])
    if root not in _sys.path:
        _sys.path.insert(0, root)
    from hq.seodata import endpoints as _seo
    return _seo.sync()

class SkillContext:
    MAX_NEW_OPPS = 10   # per skill per run, so no skill can flood the pipeline

    def __init__(self, engine, skill_name):
        self.e, self.db, self.name = engine, engine.db, skill_name
        self.settings = config.all_settings(self.db)
        self._added = 0

    def products(self, status=None):
        if status:
            return self.db.q("SELECT * FROM products WHERE status=?", (status,))
        return self.db.q("SELECT * FROM products")

    def opportunities(self, status="queued"):
        return self.db.q("SELECT * FROM opportunities WHERE status=? ORDER BY score DESC LIMIT 200", (status,))

    def creatives(self, product_id=None):
        if product_id:
            return self.db.q("SELECT * FROM creatives WHERE product_id=?", (product_id,))
        return self.db.q("SELECT * FROM creatives ORDER BY id DESC LIMIT 200")

    def log(self, msg, level="info"):
        self.db.log(level, f"skill:{self.name}"[:20], msg)

    def suggest_budget(self, pid, amt):
        p = self.db.one("SELECT * FROM products WHERE id=?", (pid,))
        if not p:
            return 0
        d = jd(p)
        d["budget_hint"] = float(amt)   # the allocator treats this as a soft cap, never above guardrails
        self.db.update("products", pid, data=d)
        return float(amt)

    def add_opportunity(self, title, avenue, niche="", score=0.6, est_price=0, reason=""):
        if self._added >= self.MAX_NEW_OPPS or avenue not in avenues.AVENUES:
            return None
        fp = scanner.fingerprint(title)
        if fp in self.e.fingerprints():
            return None
        ok, _ = guardrails.check_product(title, niche, avenue=avenue)
        if not ok:
            return None
        self._added += 1
        self.e._fps.add(fp)
        return self.db.insert("opportunities", title=title[:160], avenue=avenue, niche=niche, source=f"skill:{self.name}",
                              score=min(1.0, max(0.0, float(score))), est_price=float(est_price or 0), status="queued",
                              reason=str(reason)[:300])

    def boost(self, opp_id, delta):
        self.db.x("UPDATE opportunities SET score=MIN(1.0, score+?) WHERE id=?", (min(0.2, float(delta)), opp_id))

    def flag(self, pid, key, value):
        p = self.db.one("SELECT data FROM products WHERE id=?", (pid,))
        if p:
            d = jd(p)
            d[key] = value
            self.db.update("products", pid, data=d)

    def llm(self, prompt):
        if self.e.offline:
            return "{}"
        from . import llm
        return llm.ask(prompt)


class Engine:
    def __init__(self, db=None, lab=False, seed=None, overrides=None):
        self.db = db or get_db()
        self.lab = lab
        self.offline = lab
        self.rng = random.Random(seed)
        if overrides:
            for k, v in overrides.items():
                config.set(self.db, k, v)
        self.cycle = int(self.db.get_setting("_cycle", 0) or 0)
        self.running = False
        self.paused = bool(self.db.get_setting("_paused", False)) and not lab
        self.lock = threading.RLock()
        self._thread = None
        self._wake = threading.Event()
        self._fps = None
        self._posts = {}
        self.defensive = bool(self.db.get_setting("_defensive", False))

    # ------------------------------------------------------------- control
    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self.running = True
        self._thread = threading.Thread(target=self._loop, daemon=True, name="midas-engine")
        self._thread.start()
        if not getattr(self, "_watchdog", None):
            self._watchdog = threading.Thread(target=self._watch, daemon=True, name="midas-watchdog")
            self._watchdog.start()
        self.db.log("info", "engine", f"MIDAS engine online (mode={config.get(self.db, 'mode')}, allocator={config.get(self.db, 'allocator')})")

    def _watch(self):
        while self.running:
            time.sleep(30)
            if not self.running:
                return
            dead = not (self._thread and self._thread.is_alive())
            lag = time.time() - selfheal.HEARTBEAT["ts"]
            limit = max(300, 5 * config.get(self.db, "cycle_seconds"))
            if dead:                                  # only a dead loop is replaced (a busy one is never doubled)
                self.db.log("heal", "watchdog", "engine loop died - restarting it")
                self.db.alert("warn", "Engine loop restarted by watchdog")
                self._thread = threading.Thread(target=self._loop, daemon=True, name="midas-engine")
                self._thread.start()
            elif not self.paused and lag > limit and time.time() - getattr(self, "_stall_note", 0) > 900:
                self._stall_note = time.time()        # one note per 15 min, naming the slow stage
                stage = selfheal.HEARTBEAT.get("stage", "?")
                self.db.log("warn", "watchdog", f"engine busy {int(lag)}s in stage '{stage}' (not restarted: still alive)")

    def stop(self):
        self.running = False
        self._wake.set()

    def set_paused(self, val):
        self.paused = bool(val)
        self.db.set_setting("_paused", self.paused)
        self.db.log("warn" if val else "info", "engine", "engine paused by owner" if val else "engine resumed")

    def kick(self):
        self._wake.set()

    def _loop(self):
        if not self.lab:
            selfheal.background(10)       # the engine works in the background; dashboard and store pages come first
        while self.running:
            if not self.paused:
                try:
                    self.tick()
                except Exception as e:   # last-resort net: the loop itself never dies
                    self.db.log("error", "engine", f"cycle crashed outside a stage: {type(e).__name__}: {e}")
            else:
                selfheal.beat(self.cycle)
            self._wake.wait(max(5, int(config.get(self.db, "cycle_seconds"))))
            self._wake.clear()

    def fingerprints(self):
        if self._fps is None:
            self._fps = {scanner.fingerprint(r["title"]) for r in self.db.q("SELECT title FROM opportunities ORDER BY id DESC LIMIT 4000")}
            self._fps |= {scanner.fingerprint(r["name"]) for r in self.db.q("SELECT name FROM products")}
        return self._fps

    # --------------------------------------------------------------- cycle
    def tick(self):
        if not self.lock.acquire(blocking=False):
            return False   # a cycle is already running: never double-run
        try:
            return self._tick()
        finally:
            self.lock.release()

    def _tick(self):
        db, g = self.db, (lambda name, fn, *a: selfheal.guard(self.db, name, fn, *a, lab=self.lab))
        self.cycle += 1
        db.set_setting("_cycle", self.cycle)
        if not self.lab:
            selfheal.beat(self.cycle)
        self._fps = None
        s = config.all_settings(db)
        queued = db.one("SELECT COUNT(*) c FROM opportunities WHERE status IN ('queued','validating')")["c"]
        if self.cycle == 1 or self.cycle % max(1, s["scan_every_cycles"]) == 0 or queued < 8:
            g("hunter", scanner.hunt, db, None, self.offline, self.rng)
        if not self.lab and (self.cycle == 1 or self.cycle % max(1, s.get("trend_every_cycles", 24)) == 0):
            g("kid_trends", self.kid_trends)
        if not self.lab and not self.offline and (self.cycle == 1 or self.cycle % max(1, s.get("demand_every_cycles", 12)) == 0):
            g("demand", self.mine_demand)
        g("launcher", self.launch_batch)
        if s["organic_enabled"]:
            g("organic", self.organic_cycle)
        if not self.lab:
            # Housekeeping and real-money bookkeeping run in EVERY mode: reading sales already made on the
            # stores, backups, cleanup and the free GPU never spend money or publish anything.
            if self._due("sales_sync", 600):
                from . import sales_sync
                g("sales", sales_sync.sync, db)              # real sales from every channel -> ledger + learning
            if self._due("nightly_backup", 86400):        # database snapshots (last 7 kept; copied off-server nightly)
                from . import backup
                g("backup", backup.snapshot, db)
            if self._due("housekeeping", 86400):
                from . import janitor
                g("janitor", janitor.run, db)                 # free disk space, never anything still needed
                from .studio import gpu_kaggle
                g("gpu_kaggle", gpu_kaggle.tick, db)          # free Kaggle GPU: send/collect ad pictures + clips
                g("prune_queue", self.prune_queue)            # drop stale, weak ideas so the best get the test slots
            if self._due("toplists", 7200):                # a Top 10 list every 2 hours (drafts until the owner switches a platform on)
                from . import toplists
                g("toplists", toplists.tick, db)
            if self._due("comment_replies", 600):          # answer "3" / "link" comments with that pick's link
                from . import engagement
                g("comment_replies", engagement.tick, db)
            if self._due("brand_line", 21600):             # Northvale Coffee Co. / Candle Company: the whole line, every store; retries what a store refused
                from . import brandline
                g("brand_line", brandline.tick, db)
            if self._due("restock_scan", 90 * 60):         # every 90 min: Walmart out-of-stock pages x distributor stock -> offers
                from . import restock
                g("restock", restock.tick, db)
            if self._due("restock_sync", 90 * 60):         # listed offers follow the supplier's stock (no oversell)
                from . import restock
                g("restock_sync", restock.sync, db)
            if self._due("research_teams", 6 * 3600):      # one site's research team per run: Walmart/Amazon/eBay/Etsy
                from . import research_teams
                g("research_teams", research_teams.tick, db)
            if self._due("distributor_scouts", 86400):     # distributor bot team: search + triple-check only, buys nothing
                from . import scout_teams
                g("scout_teams", scout_teams.run, db)       # 3 bots per industry: find, triple-check, pick best products
        if not self.lab and s["mode"] == "live":
            from . import flywheel
            g("flywheel", flywheel.spawn_sequels, db)        # real winners breed sequels
            from . import site
            g("site", site.ping_new, db)                     # new store pages -> search engines (IndexNow)
            from . import amplifier
            g("scheduled_posts", amplifier.publish_due, db)  # amplifier posts go out at their best hour
            if time.localtime().tm_wday == 0 and self._due("weekly_scorecard", 6 * 86400):   # Mondays
                from . import scorecard
                g("scorecard", scorecard.send, db)
            if self._due("market_intel", 86400):           # trends + competitors + analyst agent (feeds hunter & scouts)
                from . import market_intel
                g("market_intel", market_intel.run, db)
                from . import council
                g("council_learn", council.learn, db)        # real revenue grades which AI models pick winners
                from . import experiments
                g("experiments", experiments.run, db)        # call A/B test winners (price, title, ad copy)
                from . import amplifier
                g("amplifier", amplifier.run, db)            # find top sellers and market them hard (no extra spend)
                from . import commission_lane
                g("commission_lane", commission_lane.promote, db)  # vetted commission products (sellers ship them)
                from . import program_brain
                g("program_brain", program_brain.run, db)    # winners onto their best programs + scale per program type
                g("seodata_sync", _seodata_sync)              # Search Console's real numbers into the SEO volume engine
                from . import toolsense
                g("toolsense", toolsense.learn, db)           # learn how every tool performs; brief the finders
                from . import design_check
                g("design_check", design_check.run, db)       # weekly Hallmark audit of every public page
            if self._due("commerce_daily", 86400):         # one coordinated daily commerce batch (truly once a day)
                from . import commerce_loop
                g("commerce_daily", commerce_loop.daily_live, db, g)
            if s.get("ads_structure", "team") == "team":
                from . import adteam
                g("adteam", adteam.run, db, self)            # marketing agents: one pooled campaign, daily
        g("market", self.run_market_day)
        g("decide", self.decide)
        g("allocate", self.allocate)
        g("risk", self.risk_guard)
        if s["price_testing"]:
            g("pricing", self.price_tests)
        g("creatives", self.manage_creatives)
        from . import sellsites
        if not self.lab and (s["factory_enabled"] or s["video_ads"]) and sellsites.on("factory", db):
            g("studio", self.studio_cycle)                   # on hold while the owner focuses on 4 marketplaces
        g("skills", self.run_skills)
        if s["evolve_enabled"] and not self.lab and (self.cycle % max(1, s["evolve_every_cycles"]) == 0 or self.cycle == 2):
            g("evolve", evolve.evolve_cycle, db)
        if not self.lab and self._due("commerce_external_scan", 6 * 3600):   # web search leads: 4x/day, small rotating batch
            from . import commerce_loop
            g("commerce_external_scan", commerce_loop.sourcing_tick, db, True)
        elif not self.lab and self.cycle % 10 == 0:
            from . import commerce_loop
            g("commerce_sourcing", commerce_loop.sourcing_tick, db)
        g("pipeline", self.rank_pipeline)
        if self.cycle % 50 == 0:
            g("maintenance", db.retain)
        return True

    # -------------------------------------------------------------- launch
    def prune_queue(self, max_queue=None, max_age_days=None):
        """Keep the idea queue lean: ideas older than max_age_days that don't score in the top 30% are dropped, and
        past max_queue the lowest scores go. Ideas being validated are never touched. -> number dropped"""
        db = self.db
        s = config.all_settings(db)
        max_queue = int(max_queue or s.get("queue_max", 60))
        max_age = float(max_age_days or s.get("queue_max_age_days", 21)) * 86400
        rows = db.q("SELECT id, score, created FROM opportunities WHERE status='queued' ORDER BY score DESC, id DESC")
        if not rows:
            return 0
        top_cut = rows[max(0, int(len(rows) * .3) - 1)]["score"]
        now = time.time()
        drop = {r["id"]: "stale: no launch in time and not a top-30% idea" for r in rows
                if r["created"] and now - r["created"] > max_age and r["score"] < top_cut}
        keep = [r for r in rows if r["id"] not in drop]
        for r in keep[max_queue:]:
            drop[r["id"]] = f"queue full: below the top {max_queue} ideas"
        for oid, why in drop.items():
            db.update("opportunities", oid, status="rejected", reason=f"pruned: {why}")
        if drop:
            db.log("info", "launcher", f"pruned {len(drop)} weak or stale ideas; {len(rows) - len(drop)} left in the queue")
        return len(drop)

    def launch_batch(self):
        s = config.all_settings(self.db)
        testing = self.db.one("SELECT COUNT(*) c FROM products WHERE status='testing'")["c"]
        n = min(max(0, s["max_active_tests"] - testing), s["launch_per_cycle"])
        if self.defensive:
            n = min(n, 1)
        if not n:
            return
        rows = self.db.q("SELECT * FROM opportunities WHERE status IN ('queued','validating') "
                         "ORDER BY status='validating' DESC, score DESC LIMIT ?", (max(n * 6, 12),))
        if s.get("board_enabled", True):
            from .board import Board
            b = Board(self.db)
            rows = sorted(rows, key=lambda o: (o["status"] == "validating", b.priority(dict(o))), reverse=True)
        launched = 0
        for opp in rows:
            if launched >= n:
                break
            if self.launch(opp):
                launched += 1

    def launch(self, opp):
        db = self.db
        if not opp or opp["status"] not in ("queued", "validating"):
            return None
        s = config.all_settings(db)
        board_notes = []
        if s.get("board_enabled", True):
            from .board import Board
            ok, board_notes, adj = Board(db).review_launch(dict(opp))
            if not ok:
                db.update("opportunities", opp["id"], status="rejected" if "duplicate" in board_notes[0] else "queued",
                          reason=f"board: {board_notes[0]}")
                db.log("info", "board", f"vetoed '{opp['title'][:60]}': {board_notes[0]}")
                return None
            if adj.get("est_price"):
                opp = dict(opp, est_price=adj["est_price"])
            if adj.get("kdp_slot"):
                d0 = jd(opp)
                d0["kdp_slot"] = adj["kdp_slot"]
                db.update("opportunities", opp["id"], data=d0)
            for note in board_notes:
                db.log("info", "board", f"'{opp['title'][:60]}': {note}")
        price = opp["est_price"] or 19
        if opp["avenue"] == "affiliate" and opp["est_margin"]:
            price = round(opp["est_price"] / max(0.05, opp["est_margin"]), 2)
        unit_cost = opp["est_cost"] or 0
        prof = avenues.AVENUES.get(opp["avenue"], {})
        if prof.get("cost_pct"):
            unit_cost = max(unit_cost, round(price * prof["cost_pct"], 2))
        pid = db.insert("products", opportunity_id=opp["id"], name=opp["title"], avenue=opp["avenue"],
                        niche=opp["niche"], price=price, unit_cost=unit_cost, status="testing",
                        daily_budget=0, data={"score": opp["score"], "launched_cycle": self.cycle})
        db.update("opportunities", opp["id"], status="launched")
        fb = (json.loads(opp.get("data") or "{}") if isinstance(opp.get("data"), str) else (opp.get("data") or {})).get("fix_brief")
        if fb:                                           # Replica: what buyers hate about this category, to fix in ours
            db.update("products", pid, data={"score": opp["score"], "launched_cycle": self.cycle, "fix_brief": fb})
        product = db.one("SELECT * FROM products WHERE id=?", (pid,))
        listing = creative.listing_copy(product, offline=self.offline)
        od = jd(opp)
        if od.get("build_dir"):        # multiplier product: attach the real files it sells
            from pathlib import Path as _P
            bd = _P(od["build_dir"])
            listing["files"] = {"format": od.get("format"), "image": str(bd / "cover_front.png"),
                                "pdf": str(bd / "printable.pdf") if od.get("format") in ("printable", "classroom", "bundle") else None,
                                "merch": str(bd / "merch_hero.png") if (bd / "merch_hero.png").exists() else None,
                                "pins": [str(x) for x in sorted((bd / "pins").glob("pin_*.png"))] if (bd / "pins").exists() else []}
        try:                           # keyword-optimize every listing from real buyer searches
            from . import demand, seo
            ph = demand.keywords_for(db, f"{opp['title']} {opp.get('niche') or ''}", 20)
            if ph:
                listing["tags"] = seo.etsy_tags(ph, listing.get("tags", [])[:4])
                listing["seo_phrases"] = ph
        except Exception:
            pass
        ads = creative.generate(product, n=4 + int(4 * s["aggression"]), offline=self.offline, rng=self.rng)
        for c in ads:
            db.insert("creatives", product_id=pid, **c, status="live")
        channel = "simulated"
        d = jd(product)
        d["listing"] = listing
        try:                                             # which expert skills wrote this product's listing + ads
            from . import llm as _llm
            _llm._freebrain()
            from hq import playbooks as _pb
            d["skills"] = sorted(set(_pb.LAST.get("listing", []) + _pb.LAST.get("ad", [])))
        except Exception:
            pass
        need = guardrails.compliance(opp["title"], opp.get("niche") or "", "", opp["avenue"])
        if need and s["mode"] == "live" and not self.lab:
            # legal, with conditions: certificate / category approval / license first, then it can sell
            d["compliance"] = need
            db.update("products", pid, channel="awaiting-compliance", data=d)
            from .board import Board
            Board(db).add_human_task("compliance", f"'{opp['title'][:35]}' needs: {need[0][:45]}")
            db.log("info", "launcher", f"#{pid} waits for compliance: {need}")
            return pid
        if opp["avenue"] in SUPPLIER_LINES and s["mode"] == "live" and not self.lab:
            # Never sell what can't ship: dropship / white-label products go live only after the owner links them in
            # the supplier's app (CJ, Supliful, Dripshipper...) connected to the store, which forwards every order.
            sup = SUPPLIER_LINES[opp["avenue"]]
            real = self.db.one("SELECT COALESCE(SUM(amount),0) s FROM ledger WHERE kind='revenue' AND simulated=0")["s"]
            if opp["avenue"] == "white_label" and real <= 0:
                db.update("products", pid, status="parked", channel="needs-first-sales", data=dict(d, parked_reason=
                          "white label suppliers charge a monthly fee: opens after the first real sales"))
                db.log("info", "launcher", f"parked #{pid} '{opp['title']}' until real sales (white label)")
                return pid
            d["supplier"] = sup
            db.update("products", pid, channel="awaiting-supplier", data=d)
            from .board import Board
            Board(db).add_human_task("supplier_link", f"Link '{opp['title'][:40]}' in {sup.split(' (')[0]}, then mark it linked")
            db.log("info", "launcher", f"#{pid} '{opp['title']}' waits for its supplier link ({sup}) before going live")
            return pid
        if s["mode"] == "live" and not self.lab:
            channel = self._go_live(product, listing, ads, s["default_test_budget"]) or "awaiting-channel"
            d = jd(db.one("SELECT data FROM products WHERE id=?", (pid,)))
            d["listing"] = listing
        db.update("products", pid, channel=channel, data=d)
        if s.get("board_enabled", True):
            from .board import Board
            b = Board(db)
            b.lab = self.lab
            market = b.market_for(dict(opp))
            if market and market != "kdp_paperback":
                b.record_publish(market, opp["title"])
            if opp["avenue"] == "kdp_books":               # KDP has no upload API: schedule it for the owner
                b.record_publish("kdp_paperback", opp["title"])
                b.add_human_task("kdp_paperback", f"Upload to KDP on/after {jd(opp).get('kdp_slot') or 'this week'}: {opp['title']}")
        db.log("info", "launcher", f"launched #{pid} '{opp['title']}' [{opp['avenue']}] with {len(ads)} ads, channel={channel}")
        return pid

    def _go_live(self, product, listing, ads, budget):
        s = config.all_settings(self.db)
        url = None
        if product["avenue"] == "print_on_demand":          # print-on-demand: Printify makes + ships, no inventory
            pf = connectors.get("printify")
            if pf and pf.configured():
                try:
                    r = pf.create_listing(product, listing)
                    url = r.get("url") or f"printify:{r.get('external_id')}"
                    self.db.update("products", product["id"], listing_url=url)
                except Exception as e:
                    self.db.log("warn", "launcher", f"printify listing failed: {e}")
        for c in ([] if url else connectors.any_live("store")):
            try:
                r = c.create_listing(product, listing)
                url = r.get("url")
                if r.get("manual"):
                    self.db.alert("info", f"Publish '{product['name'][:40]}' on {c.name}", "listing + copy are ready in Products")
                self.db.update("products", product["id"], listing_url=url)
                if url:
                    break
            except Exception as e:
                self.db.log("warn", "launcher", f"{c.name} listing failed: {e}")
        if url:
            try:                                             # same product, every other site it fits
                from . import syndicate
                syndicate.after_live(self.db, self.db.one("SELECT * FROM products WHERE id=?", (product["id"],)), listing)
            except Exception as e:
                self.db.log("warn", "launcher", f"syndicate failed: {e}")
        if url and budget > 0 and s.get("ads_structure", "team") != "team":   # team mode: the ad team places ads
            for a in connectors.any_live("ads"):
                if hasattr(a, "launch") and ads:
                    try:
                        r = a.launch(product, ads[0], budget, url, activate=s.get("ads_auto_activate", False))
                        d = jd(self.db.one("SELECT data FROM products WHERE id=?", (product["id"],)))
                        d["ads"] = r
                        self.db.update("products", product["id"], data=d)
                        return a.name
                    except Exception as e:
                        self.db.log("warn", "launcher", f"{a.name} ad launch failed: {e}")
        return "store" if url else None

    # --------------------------------------------------------------- money
    def total_budget(self, exclude=None):
        return self.db.one("SELECT COALESCE(SUM(daily_budget),0) t FROM products WHERE status IN ('testing','winner','scaling') "
                           "AND id != ?", (exclude or -1,))["t"]

    def wallet(self, s=None):
        """Ad wallet (bootstrap funding): reinvest share of gross profit from sales minus everything spent on ads/fees."""
        s = s or config.all_settings(self.db)
        sim = 0 if (s["mode"] == "live" and not self.lab) else 1
        r = self.db.one("""SELECT COALESCE(SUM(CASE WHEN kind IN ('revenue','cogs') THEN amount END),0) gross,
                           COALESCE(-SUM(CASE WHEN kind IN ('ad_spend','fee') THEN amount END),0) spent
                           FROM ledger WHERE simulated=?""", (sim,))
        earned = max(0.0, r["gross"]) * s["reinvest_pct"]
        starter = float(s.get("starter_ad_usd") or 0)          # owner's optional pre-sale test money (one time, capped)
        # company growth fund: real profit from the parent company's other businesses (hq/treasury.py), live only
        hq = float(self.db.get_setting("hq_credit_usd") or 0) if sim == 0 else 0.0
        return {"gross_profit": round(r["gross"], 2), "earned": round(earned, 2), "spent": round(r["spent"], 2),
                "starter": round(starter, 2), "company_fund": round(hq, 2), "pre_sale": r["gross"] <= 0 and hq <= 0,
                "available": round(max(0.0, earned + starter + hq - r["spent"]), 2), "reinvest_pct": s["reinvest_pct"]}

    def effective_cap(self, s=None):
        s = s or config.all_settings(self.db)
        cap = s["total_daily_ad_cap"]
        if s["funding_mode"] == "bootstrap":
            w = self.wallet(s)
            cap = min(cap, w["available"])   # never spend money the business hasn't earned (plus the owner's starter money)
            if w["pre_sale"] and w["starter"] > 0:
                cap = min(cap, float(s.get("starter_daily_max") or 3))
        return round(cap * s["defensive_cap_pct"], 2) if self.defensive else round(cap, 2)

    def set_budget(self, pid, amount, by="owner", manual=False):
        s = config.all_settings(self.db)
        p = self.db.one("SELECT * FROM products WHERE id=?", (pid,))
        if not p:
            return 0
        if p["budget_mode"] == "manual" and not manual:
            return p["daily_budget"]
        cap = self.effective_cap(s) if (not manual or s["funding_mode"] == "bootstrap") else s["total_daily_ad_cap"]
        final = guardrails.clamp_budget(float(amount), jd(p).get("max_budget"), cap, self.total_budget(exclude=pid))
        fields = {"daily_budget": final}
        if manual:
            fields["budget_mode"] = "manual"
        self.db.update("products", pid, **fields)
        if by not in ("allocator",) and abs(final - (p["daily_budget"] or 0)) > 0.01:
            self.db.log("info", "budget", f"#{pid} budget ${p['daily_budget']} -> ${final} (by {by})")
        self._push_live_budget(p, final)
        return final

    def _push_live_budget(self, p, budget):
        if self.lab or config.get(self.db, "mode") != "live":
            return
        ads = jd(p).get("ads")
        meta = connectors.get("meta_ads")
        if ads and meta and meta.configured() and ads.get("adset_id"):
            try:
                meta.set_budget(ads["adset_id"], budget)
            except Exception as e:
                self.db.log("warn", "budget", f"could not push budget to Meta for #{p['id']}: {e}")

    # ----------------------------------------------------------- market day
    def creative_shares(self, creatives, allocator_mode):
        if not creatives:
            return {}
        if allocator_mode != "bandit":
            return {c["id"]: 1 / len(creatives) for c in creatives}
        # Thompson sampling on conversions-per-impression proxy, with a 5% exploration floor
        draws = {}
        for c in creatives:
            ctr = stats.ctr_sample(self.rng, c["clicks"] or 0, c["impressions"] or 0)
            cv = self.rng.betavariate(1 + (c["orders"] or 0), 30 + max(0, (c["clicks"] or 0) - (c["orders"] or 0)))
            draws[c["id"]] = (ctr * cv) ** 1.5
        tot = sum(draws.values()) or 1
        floor = 0.05
        raw = {k: max(floor, v / tot) for k, v in draws.items()}
        z = sum(raw.values())
        return {k: v / z for k, v in raw.items()}

    def run_market_day(self):
        s = config.all_settings(self.db)
        live = s["mode"] == "live" and not self.lab
        for p in self.db.q("SELECT * FROM products WHERE status IN ('testing','winner','scaling','dormant')"):
            d = jd(p)
            if live:
                res = self._live_delta(p)
                if res is None:
                    continue           # no live channel yet: never mix simulated money into live books
                d = jd(self.db.one("SELECT data FROM products WHERE id=?", (p["id"],)))   # keep the saved read marker
                simulated = False
            else:
                crs = self.db.q("SELECT * FROM creatives WHERE product_id=? AND status IN ('live','winner')", (p["id"],))
                shares = self.creative_shares(crs, s["allocator"])
                pt = d.get("price_test") if isinstance(d.get("price_test"), dict) else None
                if p["status"] == "dormant":
                    crs, shares = [], {}
                res = simulator.simulate_day(p, crs, shares, self.rng, price_test=pt["b"] if pt else None, cycle=self.cycle)
                d = res["data"]
                for cid, cs in res["per_creative"].items():
                    self.db.x("""UPDATE creatives SET impressions=impressions+?, clicks=clicks+?, orders=orders+?,
                                 spend=spend+?, revenue=revenue+?, ctr=CASE WHEN impressions+?>0 THEN
                                 ROUND(1.0*(clicks+?)/(impressions+?),5) ELSE 0 END WHERE id=?""",
                              (cs["impressions"], cs["clicks"], cs["orders"], cs["spend"], cs["revenue"],
                               cs["impressions"], cs["clicks"], cs["impressions"], cid))
                if pt and res["arms"]:
                    for arm in ("A", "B"):
                        a = pt.setdefault(arm.lower() + "_stats", {"clicks": 0, "orders": 0, "revenue": 0.0})
                        for k in a:
                            a[k] += res["arms"][arm][k]
                    d["price_test"] = pt
                simulated = True
            self.db.book(p["id"], "ad_spend", -res["spend"], simulated, cycle=self.cycle)
            self.db.book(p["id"], "revenue", res["revenue"], simulated, cycle=self.cycle)
            self.db.book(p["id"], "cogs", -res["cogs"], simulated, cycle=self.cycle)
            spend, rev = p["spend"] + res["spend"], p["revenue"] + res["revenue"]
            d["cogs_total"] = round(d.get("cogs_total", 0) + res["cogs"], 2)
            d["paid_clicks"] = d.get("paid_clicks", 0) + res.get("paid_clicks", res["clicks"])
            d["paid_orders"] = d.get("paid_orders", 0) + res.get("paid_orders", res["orders"])
            hist = d.get("hist", [])[-29:]
            hist.append([round(res["spend"], 2), round(res["revenue"] - res["cogs"], 2), res["orders"]])
            d["hist"] = hist
            self.db.update("products", p["id"], spend=round(spend, 2), revenue=round(rev, 2), orders=p["orders"] + res["orders"],
                           clicks=p["clicks"] + res["clicks"], impressions=p["impressions"] + res["impressions"],
                           roas=round((rev - d["cogs_total"]) / spend, 2) if spend >= 1 else 0, data=d)

    def _live_delta(self, p):
        """Ad platforms report cumulative 'today' totals. Book only what is new since the last read."""
        d = jd(p)
        ads = d.get("ads")
        meta = connectors.get("meta_ads")
        if not (ads and meta and meta.configured()):
            return None
        rows = meta.insights(ads["campaign_id"])
        r = rows[0] if rows else {}
        cur = {"spend": float(r.get("spend", 0) or 0),
               "revenue": sum(float(a["value"]) for a in r.get("action_values", []) if a.get("action_type") == "purchase"),
               "orders": sum(int(float(a["value"])) for a in r.get("actions", []) if a.get("action_type") == "purchase"),
               "clicks": int(r.get("clicks", 0) or 0), "impressions": int(r.get("impressions", 0) or 0)}
        today = time.strftime("%Y-%m-%d")
        prev = d.get("live_cum", {})
        base = prev.get("v", {}) if prev.get("date") == today else {}
        delta = {k: max(0, cur[k] - base.get(k, 0)) for k in cur}
        d["live_cum"] = {"date": today, "v": cur}
        self.db.update("products", p["id"], data=d)
        delta["cogs"] = delta["orders"] * (p["unit_cost"] or 0)
        delta["paid_clicks"], delta["paid_orders"] = delta["clicks"], delta["orders"]
        return delta

    # ------------------------------------------------------------- decide
    def posteriors(self, products):
        posts = {}
        for p in products:
            posts[p["id"]] = stats.posterior(p, brain.lift(self.db, p), self.rng, n=200)
        self._posts = posts
        return posts

    def _has_listings(self, p):
        o = jd(p).get("org", {})
        return bool(o.get("marketplace") or o.get("free_listings") or o.get("seo") or o.get("partners"))

    def _retire(self, p, won, why, level="warn"):
        profit = p["revenue"] - jd(p).get("cogs_total", 0) - p["spend"]
        if not won:
            # paid ads stop; free listings stay up and keep selling (dormant) unless there is nothing listed
            status = "dormant" if self._has_listings(p) else "killed"
            self.db.update("products", p["id"], status=status, daily_budget=0)
            if status == "dormant":
                why += " - listings stay up (dormant)"
        brain.record(self.db, self.db.one("SELECT * FROM products WHERE id=?", (p["id"],)), won, profit)
        self.db.log(level, "optimizer", why)

    def _promote(self, p, why):
        self.db.update("products", p["id"], status="winner")
        self._retire(p, True, why, "win")

    def decide(self):
        s = config.all_settings(self.db)
        prods = self.db.q("SELECT * FROM products WHERE status IN ('testing','winner','scaling')")
        posts = self.posteriors(prods)
        bandit = s["allocator"] == "bandit"
        min_ev = s["kill_after_spend"] * 0.6
        for p in prods:
            d, post = jd(p), posts[p["id"]]
            age = self.cycle - d.get("launched_cycle", self.cycle)
            org_orders = p["orders"] - d.get("paid_orders", 0)
            profit = p["revenue"] - d.get("cogs_total", 0) - p["spend"]
            if p["status"] == "testing":
                paid = p["spend"] >= min_ev * 0.5
                if paid and bandit:
                    p_win = post["p_winner_fn"](s["winner_roas"])
                    if p["spend"] >= min_ev and post["p_profitable"] < 1 - s["kill_confidence"] and org_orders < 2:
                        self._retire(p, False, f"paid test stopped #{p['id']} '{p['name']}' - {post['p_profitable']:.0%} chance of profit after ${p['spend']:.0f}")
                    elif d.get("paid_orders", 0) >= 3 and p_win > s["win_confidence"]:
                        self._promote(p, f"WINNER #{p['id']} '{p['name']}' - {p_win:.0%} sure ROAS > {s['winner_roas']} (est {post['mean']:.2f}x)")
                    elif p["spend"] >= s["kill_after_spend"] * 3 and post["p_profitable"] < 0.5 and org_orders < 3:
                        self._retire(p, False, f"paid test stopped #{p['id']} - no breakout after ${p['spend']:.0f}")
                    elif org_orders >= 3 and profit > 0 and age >= 6:
                        self._promote(p, f"ORGANIC WINNER #{p['id']} '{p['name']}' - {org_orders} free-channel sales, ${profit:.0f} profit")
                elif paid:
                    roas = p["roas"]
                    if p["spend"] >= s["kill_after_spend"] and roas < s["kill_roas"]:
                        self._retire(p, False, f"paid test stopped #{p['id']} (ROAS {roas})")
                    elif p["spend"] >= min_ev and roas >= s["winner_roas"]:
                        self._promote(p, f"WINNER #{p['id']} ROAS {roas}")
                    elif p["spend"] >= s["kill_after_spend"] * 2:
                        self._retire(p, False, f"paid test stopped #{p['id']} - no breakout")
                else:
                    # organic-only test (no ad money yet)
                    if org_orders >= 3 and profit > 0 and age >= 6:
                        self._promote(p, f"ORGANIC WINNER #{p['id']} '{p['name']}' - {org_orders} sales with $0 ads, ${profit:.0f} profit")
                    elif age >= s["dormant_after"]:
                        self._retire(p, False, f"#{p['id']} '{p['name']}' no traction after {age} cycles of free marketing")
            else:
                hist = d.get("hist", [])[-7:]
                rs = sum(h[0] for h in hist)
                recent = (sum(h[1] for h in hist) / rs) if rs > 5 else None
                recent_orders = sum(h[2] for h in hist if len(h) > 2)
                if recent is not None and recent < s["kill_roas"] and (not bandit or post["p_profitable"] < 0.35):
                    if recent_orders > 0 and sum(h[1] for h in hist) > 0:
                        self.db.update("products", p["id"], daily_budget=0, budget_mode="auto")
                        self.db.log("warn", "optimizer", f"#{p['id']} ads stopped (ROAS {recent:.2f}); keeps selling organically")
                    else:
                        self.db.update("products", p["id"], status="dormant", daily_budget=0)
                        self.db.log("warn", "optimizer", f"fading winner #{p['id']} '{p['name']}' -> dormant (ROAS {recent:.2f})")
                elif not hist or (len(d.get("hist", [])) >= 20 and sum(h[2] for h in d["hist"][-20:] if len(h) > 2) == 0):
                    self.db.update("products", p["id"], status="dormant", daily_budget=0)
                    self.db.log("warn", "optimizer", f"winner #{p['id']} stopped selling -> dormant")
                else:
                    new = "scaling" if (p["daily_budget"] or 0) > s["default_test_budget"] * 2 else "winner"
                    if new != p["status"]:
                        self.db.update("products", p["id"], status=new)
        # dormant products that start selling again come back
        for p in self.db.q("SELECT * FROM products WHERE status='dormant'"):
            h = jd(p).get("hist", [])[-10:]
            if sum(x[2] for x in h if len(x) > 2) >= 3 and sum(x[1] for x in h) > 0:
                self.db.update("products", p["id"], status="winner")
                self.db.log("win", "optimizer", f"COMEBACK #{p['id']} '{p['name']}' - dormant listing started selling again")

    # ------------------------------------------------------------- organic
    def organic_cycle(self):
        """Spend this cycle's free-marketing actions where they make the most money."""
        s = config.all_settings(self.db)
        cap = int(s["organic_actions_per_cycle"] * (0.6 + 0.4 * s["aggression"]))
        if cap <= 0:
            return
        prods = self.db.q("SELECT * FROM products WHERE status IN ('testing','winner','scaling')")
        if not prods:
            return
        # listing fees may only use wallet money not already committed to today's ad budgets
        wallet = max(0.0, self.wallet(s)["available"] - self.total_budget()) if s["funding_mode"] == "bootstrap" else 1e9
        for p in prods:
            p["_d"] = organic.state(jd(p))
            p["_unit"] = stats.unit_economics(p)
        actions = organic.plan(prods, cap, self.cycle, wallet, self.rng)
        live = s["mode"] == "live" and not self.lab
        llm_budget = 0 if self.offline else 8   # LLM-written pieces per cycle; the rest use fast templates
        touched, fees = {}, 0.0
        from . import llm as _llm
        for p, ch in actions:
            d = p["_d"]
            mkt = organic.next_marketplace(p, d, wallet - fees) if ch == "marketplace" else None
            if ch == "marketplace" and not mkt:
                continue
            has_video = bool(d.get("build_id")) and ch == "short_video" and self.db.one(
                "SELECT 1 x FROM creatives WHERE product_id=? AND video IS NOT NULL LIMIT 1", (p["id"],)) if not self.lab else False
            q = None
            if has_video:
                q = max(0.2, min(4.0, self.rng.lognormvariate(-0.1, 0.5) * 1.5))   # a real rendered video, not just a script
            organic.record_action(p, d, ch, self.cycle, self.rng, quality=q, marketplace=mkt)
            fee = organic.MARKETPLACE_FEES.get(mkt, 0) if mkt else 0
            if fee:
                fees += fee
                self.db.book(p["id"], "fee", -fee, not live, note=f"{mkt} listing fee", cycle=self.cycle)
            touched[p["id"]] = p
            if self.lab:
                continue
            use_llm = llm_budget > 0 and ch in ("seo", "short_video", "email", "community", "marketplace")
            if use_llm:
                llm_budget -= 1
            title, body = organic.write_content(p, ch, self.rng, (lambda pr: _llm.ask_json(pr, default=None)) if use_llm else None, mkt)
            status = "simulated" if not live else "ready"
            cid = self.db.insert("content", cycle=self.cycle, product_id=p["id"], channel=ch, marketplace=mkt or "",
                                 title=title, body=body, status=status)
            if live and ch in organic.AUTO_POST and ch not in organic.NEVER_AUTO:
                publisher.publish(self.db, cid)
        for pid, p in touched.items():
            self.db.update("products", pid, data=p["_d"])
        if actions and not self.lab and self.cycle % 5 == 0:
            by = {}
            for _, ch in actions:
                by[ch] = by.get(ch, 0) + 1
            self.db.log("info", "organic", f"{len(actions)} free-marketing actions: " +
                        ", ".join(f"{v} {organic.CHANNELS[k]['label'].lower()}" for k, v in sorted(by.items(), key=lambda x: -x[1])))

    # ----------------------------------------------------------- allocate
    def allocate(self):
        s = config.all_settings(self.db)
        if s["mode"] == "live" and not self.lab and s.get("ads_structure", "team") == "team":
            return                       # live paid ads are run by the ad team (one pooled campaign), not per product
        cap = self.effective_cap(s)
        prods = self.db.q("SELECT * FROM products WHERE status IN ('testing','winner','scaling')")
        if not prods:
            return
        for p in prods:
            d = jd(p)
            p["max_budget"] = min(x for x in (d.get("max_budget"), d.get("budget_hint")) if x) if (d.get("max_budget") or d.get("budget_hint")) else None
        w = self.wallet(s) if s["funding_mode"] == "bootstrap" else {"pre_sale": False, "starter": 0}
        if w["pre_sale"] and w["starter"] > 0:
            # starter money: don't spread $10 thin across every test. Back the ONE book free marketing likes most
            # (organic clicks, then score), and only on books that are actually built and listed.
            def traction(p):
                st = jd(p).get("org_stats", {})
                return (sum(v.get("clicks", 0) for v in st.values()), p.get("score") or 0)
            best = max(prods, key=traction)
            for p in prods:
                if p["budget_mode"] != "manual":
                    self.set_budget(p["id"], min(cap, float(s.get("starter_daily_max") or 3)) if p["id"] == best["id"] else 0,
                                    by="allocator")
            return
        if s["allocator"] == "bandit":
            posts = self._posts if all(p["id"] in self._posts for p in prods) else self.posteriors(prods)
            plan = allocator.allocate(prods, posts, s, cap, self.rng)
        else:
            plan = {}
            for p in prods:
                if p["budget_mode"] == "manual":
                    continue
                if p["status"] == "testing":
                    plan[p["id"]] = max(p["daily_budget"] or 0, s["default_test_budget"]) if p["daily_budget"] == 0 else p["daily_budget"]
                elif p["roas"] >= s["winner_roas"]:
                    plan[p["id"]] = max(p["daily_budget"], s["default_test_budget"]) * (1 + s["scale_step"])
                elif p["roas"] < s["kill_roas"] * 1.1:
                    plan[p["id"]] = p["daily_budget"] * 0.5
        # apply: shrink first so increases have room under the cap; every change goes through the guardrail clamp
        order = sorted(plan.items(), key=lambda kv: kv[1] - next(p["daily_budget"] for p in prods if p["id"] == kv[0]))
        for pid, b in order:
            self.set_budget(pid, b, by="allocator")

    # --------------------------------------------------------------- risk
    def risk_guard(self):
        s = config.all_settings(self.db)
        sim = 0 if (s["mode"] == "live" and not self.lab) else 1
        if sim:
            r = self.db.one("SELECT COALESCE(SUM(amount),0) p FROM ledger WHERE simulated=1 AND cycle > ?", (self.cycle - 7,))
        else:
            r = self.db.one("SELECT COALESCE(SUM(amount),0) p FROM ledger WHERE simulated=0 AND ts > ?", (time.time() - 7 * 86400,))
        p7 = r["p"]
        if not self.defensive and p7 < -s["stop_loss_7d"]:
            self.defensive = True
            self.db.set_setting("_defensive", True)
            self.db.alert("critical", "Defensive mode ON", f"last 7 days lost ${-p7:.0f} (limit ${s['stop_loss_7d']:.0f}); "
                          f"spend cut to {s['defensive_cap_pct']:.0%} of cap, new launches slowed")
            for p in self.db.q("SELECT id, daily_budget FROM products WHERE status IN ('testing','winner','scaling') AND budget_mode='auto'"):
                self.set_budget(p["id"], p["daily_budget"] * s["defensive_cap_pct"], by="risk")
        elif self.defensive and p7 > 0:
            self.defensive = False
            self.db.set_setting("_defensive", False)
            self.db.alert("info", "Defensive mode OFF", f"last 7 days back to +${p7:.0f}")
        # spend anomaly: booked spend this cycle far above the cap
        spent = -self.db.one("SELECT COALESCE(SUM(amount),0) s FROM ledger WHERE kind='ad_spend' AND cycle=?", (self.cycle,))["s"]
        if spent > s["total_daily_ad_cap"] * 1.5 + 5:
            self.db.alert("critical", "Ad spend anomaly", f"${spent:.0f} booked this cycle vs ${s['total_daily_ad_cap']:.0f} cap - check ad accounts")
            if sim == 0:
                self.set_paused(True)

    # ------------------------------------------------------------- pricing
    def price_tests(self):
        for p in self.db.q("SELECT * FROM products WHERE status IN ('winner','scaling') AND price > 0 AND avenue != 'content_monetization'"):
            d = jd(p)
            pt = d.get("price_test")
            flagged = None
            if isinstance(pt, (int, float)) and not isinstance(pt, bool):
                flagged, pt = float(pt), None    # a skill suggested a price to test
                d.pop("price_test", None)
            if not isinstance(pt, dict):
                if d.get("paid_orders", 0) < 10 or d.get("price_tests_done", 0) >= 3:
                    continue
                up = d.get("last_price_dir", "down") == "down"
                b = round(flagged or p["price"] * (1.2 if up else 0.85), 2)
                from .board import check_price
                b, _notes = check_price(dict(p), b)
                if b == p["price"]:
                    continue
                d["price_test"] = {"b": b, "start": self.cycle}
                d["last_price_dir"] = "up" if b > p["price"] else "down"
                self.db.update("products", p["id"], data=d)
                self.db.log("info", "pricing", f"A/B price test on #{p['id']}: ${p['price']} vs ${b}")
                continue
            a, b = pt.get("a_stats"), pt.get("b_stats")
            if not a or not b:
                continue
            if min(a["clicks"], b["clicks"]) < 250 and self.cycle - pt["start"] < 30:
                continue
            prof = avenues.AVENUES[p["avenue"]]
            unit = p["unit_cost"] or 0

            def ppc(st, price):
                gross = st["revenue"] - st["orders"] * unit - st["revenue"] * prof["fee_pct"]
                return gross / max(1, st["clicks"])
            pa, pb = ppc(a, p["price"]), ppc(b, pt["b"])
            winner_price = pt["b"] if pb > pa * 1.05 else p["price"]
            d.pop("price_test", None)
            d["price_tests_done"] = d.get("price_tests_done", 0) + 1
            fields = {"data": d}
            if winner_price != p["price"]:
                fields["price"] = winner_price
            self.db.update("products", p["id"], **fields)
            self.db.log("win" if winner_price != p["price"] else "info", "pricing",
                        f"#{p['id']} price test done: ${p['price']} -> ${winner_price} "
                        f"(profit/click {pa:.2f} vs {pb:.2f})")
            if winner_price != p["price"] and not self.lab and config.get(self.db, "mode") == "live":
                self.db.alert("info", f"Update price of '{p['name'][:40]}' to ${winner_price}", "won the A/B test")

    # ----------------------------------------------------------- creatives
    def manage_creatives(self):
        s = config.all_settings(self.db)
        for p in self.db.q("SELECT * FROM products WHERE status IN ('testing','winner','scaling')"):
            live = self.db.q("SELECT * FROM creatives WHERE product_id=? AND status IN ('live','winner') ORDER BY id", (p["id"],))
            d = jd(p)
            if not live:
                for c in creative.generate(p, n=4, offline=self.offline, rng=self.rng):
                    self.db.insert("creatives", product_id=p["id"], **c, status="live")
                continue
            # retire ads that are very unlikely to beat the current best (needs evidence)
            best = max(live, key=lambda c: (c["clicks"] + 1) / (c["impressions"] + 80))
            for c in live:
                if c["id"] == best["id"] or (c["impressions"] or 0) < 2500:
                    continue
                beat = sum(stats.ctr_sample(self.rng, c["clicks"], c["impressions"]) >
                           stats.ctr_sample(self.rng, best["clicks"], best["impressions"]) for _ in range(60)) / 60
                if beat < 0.05:
                    self.db.x("UPDATE creatives SET status='retired' WHERE id=?", (c["id"],))
            self.db.x("UPDATE creatives SET status='live' WHERE product_id=? AND status='winner'", (p["id"],))
            self.db.x("UPDATE creatives SET status='winner' WHERE id=?", (best["id"],))
            live = self.db.q("SELECT * FROM creatives WHERE product_id=? AND status IN ('live','winner')", (p["id"],))
            need = d.get("needs_creatives") or len(live) < 4
            if need and s["creative_evolution"]:
                proven = sorted([c for c in live if (c["impressions"] or 0) > 1500],
                                key=lambda c: -(c["clicks"] + 1) / (c["impressions"] + 80))[:2]
                kids = creative.breed(p, proven, n=3, offline=self.offline, rng=self.rng) if proven else \
                    creative.generate(p, n=3, offline=self.offline, rng=self.rng)
                for k in kids:
                    cid = self.db.insert("creatives", product_id=p["id"], **k, status="live")
                    if k.get("parent_id"):   # simulator: child inherits parent quality with mutation
                        pq = d.get("cq", {}).get(str(k["parent_id"]))
                        if pq:
                            simulator.creative_quality(d, cid, self.rng, parent_q=pq)
                d["needs_creatives"] = False
                self.db.update("products", p["id"], data=d)
                if kids and not self.lab:
                    self.db.log("info", "creatives", f"#{p['id']}: bred {len(kids)} new ads from top performers"
                                if proven else f"#{p['id']}: {len(kids)} fresh ads")

    def mine_demand(self):
        from . import demand
        added, n = demand.run(self.db, rng=self.rng)
        self.db.log("info", "demand", f"demand miner: {n} real buyer search phrases, {added} new opportunities queued")

    def kid_trends(self):
        from .studio import trends
        ranked = trends.radar(self.db)
        n = trends.to_opportunities(self.db, ranked)
        top = ", ".join(f"{r['theme']}{' (rising)' if r.get('rising') else ''}" for r in ranked[:5])
        self.db.log("info", "trends", f"kids trend radar: {top} - {n} new story-book ideas queued")

    # -------------------------------------------------------------- studio
    def studio_cycle(self):
        """Make the real product files and video ads (one build + one video per cycle to keep cycles quick)."""
        from .studio import factory, manager, video
        s = config.all_settings(self.db)
        wallet = self.wallet(s)["available"] if s["funding_mode"] == "bootstrap" else None
        if s["factory_enabled"]:
            built = {r["product_id"] for r in self.db.q("SELECT product_id FROM builds WHERE product_id IS NOT NULL")}
            for p in self.db.q("SELECT * FROM products WHERE status IN ('testing','winner','scaling') ORDER BY status!='winner', id DESC LIMIT 40"):
                opp = self.db.one("SELECT data FROM opportunities WHERE id=?", (p["opportunity_id"],)) if p.get("opportunity_id") else None
                od = jd(opp) if opp else {}
                if od.get("derived_from") or od.get("bundle"):      # multiplier product: reuse the finished book's files
                    if p["id"] not in built:
                        src = self.db.one("SELECT * FROM builds WHERE build_id=?", (od.get("derived_from") or od["bundle"][0],))
                        if src:
                            self.db.insert("builds", build_id=f"{src['build_id']}-{od.get('format')}-{p['id']}", product_id=p["id"],
                                           token=src["token"], kind=src["kind"], title=p["name"], pages=src["pages"], dir=src["dir"],
                                           status="ready", listing=src["listing"], videos=src["videos"])
                            built.add(p["id"])
                    continue
                kind = factory.kind_for(p["name"])
                if not kind or p["id"] in built or p["avenue"] not in ("kdp_books", "digital_products", "print_on_demand"):
                    continue
                theme = factory.story_theme_for(p["name"]) if kind == "story_coloring" else manager._theme_from(p["name"], p.get("niche"))
                opp = self.db.one("SELECT data FROM opportunities WHERE id=?", (p["opportunity_id"],)) if p.get("opportunity_id") else None
                age = (jd(opp).get("age") if opp else None) or (2 if "toddler" in p["name"].lower() else 6)
                if getattr(self, "_build_busy", False):      # one book at a time, in the background
                    break
                self._build_busy = True

                def build_job(p=p, kind=kind, theme=theme, age=age):
                    if not self.lab:
                        selfheal.background(19)
                    try:
                        b = manager.build(self.db, kind, theme, p["name"][:80], 30 if kind != "abc_tracing" else 26, p["id"],
                                          wallet=wallet, age=age)
                        d = jd(p)
                        d["build_id"] = b["build_id"]
                        self.db.update("products", p["id"], data=d)
                    except Exception as e:
                        self.db.log("error", "studio", f"book build failed: {type(e).__name__}: {e}")
                    finally:
                        self._build_busy = False
                if self.lab:                                  # tests: build inline so results are immediate
                    build_job()
                else:                                         # a book can take 30 min: never hold up the engine
                    self._build_thread = threading.Thread(target=build_job, daemon=True, name="midas-build")
                    self._build_thread.start()
                break
        if s["video_ads"] and video.ffmpeg_path() and not getattr(self, "_video_busy", False):
            for b in self.db.q("SELECT b.build_id, b.product_id, b.videos FROM builds b JOIN products p ON p.id=b.product_id "
                               "WHERE p.status IN ('testing','winner','scaling') ORDER BY p.status='winner' DESC, b.id DESC LIMIT 20"):
                if json.loads(b["videos"] or "[]"):
                    continue
                self._video_busy = True     # render in the background so engine cycles stay fast

                def job(bid=b["build_id"], pid=b["product_id"]):
                    selfheal.background(19)
                    try:
                        manager.make_video(self.db, bid, product_id=pid, wallet=wallet)
                    except Exception as e:
                        self.db.log("error", "studio", f"video render failed: {e}")
                    finally:
                        self._video_busy = False
                threading.Thread(target=job, daemon=True, name="midas-video").start()
                break
        if s["mode"] == "live":
            manager.route_shopify_orders(self.db)

    # -------------------------------------------------------------- skills
    def run_skills(self):
        mods = evolve.library_modules() if self.lab else evolve.load_skills()
        for m in mods:
            every = int(getattr(m, "SKILL", {}).get("every", 1) or 1)
            if self.cycle % every:
                continue
            name = m.SKILL.get("name", m.__name__)
            selfheal.guard(self.db, f"skill:{name}", m.run, SkillContext(self, name), lab=self.lab)

    def _due(self, name, every_seconds):
        """Wall-clock gate: True at most once per every_seconds (survives restarts; cycle counts don't)."""
        key = f"last_run_{name}"
        last = float(self.db.get_setting(key) or 0)
        now = time.time()
        if now - last < every_seconds:
            return False
        self.db.set_setting(key, now)
        return True

    def rank_pipeline(self):
        """Top 5 diversified opportunities become 'next to push'."""
        self.db.x("UPDATE opportunities SET status='queued' WHERE status='validating'")
        cands = self.db.q("SELECT id, title, avenue, score, niche, est_price FROM opportunities WHERE status='queued' "
                          "ORDER BY score DESC LIMIT 120")
        top, seen_t, seen_a = [], set(), {}
        for c in cands:
            c["score"] = c["score"] * brain.lift(self.db, c)
        cands.sort(key=lambda c: -c["score"])
        for c in cands:
            t = brain.ptype_of(c["title"])
            if t in seen_t or seen_a.get(c["avenue"], 0) >= 2:
                continue
            seen_t.add(t)
            seen_a[c["avenue"]] = seen_a.get(c["avenue"], 0) + 1
            top.append(c)
            if len(top) == 5:
                break
        for t in top:
            self.db.x("UPDATE opportunities SET status='validating' WHERE id=?", (t["id"],))


_engine = None


SUPPLIER_LINES = {"dropshipping": "CJ Dropshipping (connect your eBay/Walmart/Amazon/Etsy/TikTok store in CJ)",
                  "white_label": "Supliful (Etsy/TikTok Shop/Amazon) or Dripshipper"}


def compliance_done(db, pid):
    """Owner has the certificate / approval / license: the product continues to its supplier link or goes live."""
    p = db.one("SELECT * FROM products WHERE id=?", (pid,))
    if not p or p["channel"] != "awaiting-compliance":
        return {"error": "not waiting for compliance"}
    d = jd(p)
    d["compliance_ok"] = time.time()
    nxt = "awaiting-supplier" if p["avenue"] in SUPPLIER_LINES else "store"
    db.update("products", pid, channel=nxt, data=d)
    if nxt == "awaiting-supplier":
        from .board import Board
        Board(db).add_human_task("supplier_link", f"Link '{p['name'][:40]}' in {SUPPLIER_LINES[p['avenue']]}")
    return {"ok": True, "product": pid, "next": nxt}


def supplier_linked(db, pid, url=""):
    """Owner says the supplier is linked: the product may now be listed and sold (orders forward automatically)."""
    p = db.one("SELECT * FROM products WHERE id=?", (pid,))
    if not p or p["channel"] != "awaiting-supplier":
        return {"error": "not waiting for a supplier link"}
    d = jd(p)
    d["supplier_linked"] = time.time()
    db.update("products", pid, channel="store", listing_url=url or p.get("listing_url"), data=d)
    db.log("info", "launcher", f"#{pid} supplier linked: live")
    return {"ok": True, "product": pid}


def get_engine():
    global _engine
    if _engine is None:
        _engine = Engine()
    return _engine
