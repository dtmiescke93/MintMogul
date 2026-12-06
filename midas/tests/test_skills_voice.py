"""Skill library (marketingskills, Remotion, Apple design) + the humanizer gate on public text."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.append(str(ROOT))


def test_every_job_skill_exists():
    from hq import playbooks
    missing = {j: [n for n in names if not playbooks.by_name(n)] for j, names in playbooks.JOBS.items()}
    missing = {j: m for j, m in missing.items() if m and not all(n.startswith(("remotion", "apple")) for n in m)}
    assert not missing


def test_for_job_mixes_core_skills():
    from hq import playbooks
    txt = playbooks.for_job("listing", "kids coloring book")
    assert "copywriting" in txt and len(txt) <= 2400
    assert playbooks.inventory()["marketingskills"]


def test_voice_gate(monkeypatch):
    from midas import voice  # noqa: F401

    class H:
        @staticmethod
        def ai_score(t):
            return (40, ["tells"]) if "delve" in t else (5, [])

        @staticmethod
        def humanize(t, purpose, keep):
            return t.replace("delve into", "look at"), 40, 10

    monkeypatch.setattr(voice, "_humanizer", lambda: H)
    monkeypatch.setattr(voice, "_CACHE", {})
    t = "Let us delve into this coloring book made for kids who love dinosaurs."
    assert voice.public(t, "listing") == t.replace("delve into", "look at")
    human = "Fifty dinosaur pages, thick paper, and a few blank ones for their own drawings."
    assert voice.public(human, "listing") == human                    # already human: unchanged
    assert voice.public(t, "ad", limit=10) == t                        # too long for the channel: original kept
    d = voice.listing({"title": "Dino Book", "description": t, "tags": ["dino"]})
    assert d["title"] == "Dino Book" and "look at" in d["description"]
    monkeypatch.setenv("HUMANIZE", "off")
    monkeypatch.setattr(voice, "_CACHE", {})


def test_remotion_render_command(tmp_path):
    from hq import remotion
    calls = []
    props = remotion.scenes([tmp_path / "a.png"], "Dino Book", ["Meet the dinos"])
    assert props["scenes"][0]["image"].startswith("file://") and props["scenes"][0]["caption"] == "Meet the dinos"
    assert remotion.render(props, tmp_path / "o.mp4", tmp_path / "proj", runner=lambda c, **k: calls.append(c)) is None
    assert calls and calls[0][:5] == ["npx", "remotion", "render", "src/index.ts", "Promo"]
    assert (tmp_path / "proj" / "src" / "Promo.tsx").read_text().count("useCurrentFrame") >= 2


def test_hallmark_design_check(tmp_path):
    from hq import playbooks
    from midas import design_check
    from midas.db import DB
    assert playbooks.by_name("hallmark") and "hallmark" in playbooks.JOBS["design"]
    db = DB(str(tmp_path / "m.db"))
    seen = []

    def ask(p):
        seen.append(p)
        return {"score": 42, "issues": [{"gate": "hero", "problem": "generic", "fix": "pick a macrostructure",
                                         "severity": "high"}]}
    r = design_check.run(db, ask=ask, force=True)
    assert r["audited"] and all(x["score"] == 42 for x in r["audited"])
    assert seen[0].startswith("hallmark audit")
    assert design_check.latest(db)
    assert any(t["kind"] == "design_fix" for t in db.get_setting("_human_tasks"))
    assert design_check.run(db, ask=ask) == {"skipped": "ran this week"}


def test_toolsense_learns_and_briefs(tmp_path):
    import random
    from midas import toolsense
    from midas.db import DB
    db = DB(str(tmp_path / "t.db"))
    for _ in range(6):
        toolsense.record(db, "feed", "walmart", True, 300, 12)
        toolsense.record(db, "feed", "bestbuy", False, 900, 0, note="401 bad key")
    order = toolsense.rank(db, "feed", ["bestbuy", "walmart", "etsy"], random.Random(1))
    assert order.index("walmart") < order.index("bestbuy") and order[-1] == "bestbuy"   # failing feed rests last
    oid = db.insert("opportunities", title="Dino book", avenue="pod", source="scout_teams", status="launched")
    db.insert("products", name="Dino book", avenue="pod", opportunity_id=oid, revenue=120.0,
              data={"skills": ["copywriting", "ad-creative"]})
    r = toolsense.learn(db)
    assert r["credited"] >= 2
    b = toolsense.brief(db)
    assert "walmart" in b and "bestbuy" in b and "failing" in b and "scout_teams" in b
    assert db.get_setting("toolsense_brief")["text"] == b
    assert any(s["name"] == "copywriting" for s in toolsense.stats(db, "skill"))


def test_skillmesh_reaches_every_brain(monkeypatch, tmp_path):
    from hq import playbooks, skillmesh
    monkeypatch.setenv("SKILLMESH", "on")
    monkeypatch.setattr(skillmesh, "DATA", tmp_path)
    monkeypatch.setattr(skillmesh, "BRIEF", tmp_path / "b.txt")
    monkeypatch.setattr(skillmesh, "LOG", tmp_path / "l.jsonl")
    assert playbooks.guess_job("find winning products from distributors") == "research"
    assert playbooks.guess_job("write a cold email to a gym owner") == "cold_email"
    skillmesh.save_brief("WHAT WORKS BEST: + walmart feed")
    msgs = [{"role": "system", "content": "You are a scout."},
            {"role": "user", "content": "Research winning products for pet owners this month and rank them."}]
    out = skillmesh.enrich(msgs)
    assert skillmesh.MARK in out[0]["content"] and "walmart feed" in out[0]["content"]
    assert skillmesh.enrich(out) == out                                   # never twice
    skillmesh.observe("model", "groq/llama", True, 120)
    rows = skillmesh.drain()
    assert rows and rows[0]["name"] == "groq/llama" and not (tmp_path / "l.jsonl").exists()
    monkeypatch.setenv("SKILLMESH", "off")
    assert skillmesh.enrich(msgs) == msgs


def test_ponytail_lean_mode_everywhere(monkeypatch, tmp_path):
    from hq import playbooks, skillmesh
    monkeypatch.setenv("SKILLMESH", "on")
    monkeypatch.setattr(skillmesh, "BRIEF", tmp_path / "none.txt")
    short = [{"role": "user", "content": "hi"}]
    out = skillmesh.enrich(short)
    assert skillmesh.LEAN_MARK in out[0]["content"]                      # even tiny calls run lean
    code = [{"role": "user", "content": "Fix this python traceback in the skill file and keep the diff small."}]
    txt = skillmesh.enrich(code)[0]["content"]
    assert "lazy senior" in txt.lower() and playbooks.guess_job(code[0]["content"]) == "build"
    assert skillmesh.enrich(skillmesh.enrich(code)) == skillmesh.enrich(code)      # nothing added twice
    monkeypatch.setenv("PONYTAIL", "off")
    assert skillmesh.LEAN_MARK not in skillmesh.enrich(short)[0]["content"] if skillmesh.enrich(short) != short else True


def test_tokensaver_stack(monkeypatch, tmp_path):
    import json
    from hq import skillmesh, tokensaver
    monkeypatch.setenv("TOKENSAVER", "on")
    monkeypatch.setenv("SKILLMESH", "on")
    monkeypatch.setattr(tokensaver, "DATA", tmp_path)
    monkeypatch.setattr(skillmesh, "BRIEF", tmp_path / "none.txt")
    big = json.dumps({"items": [{"title": f"Item {i}", "price": i, "note": ""} for i in range(200)]}, indent=2)
    log = "\n".join(["ERROR timeout calling walmart feed after 30s"] * 40)
    small = tokensaver.compress_text(big + "\n" + log)
    assert len(small) < len(big) / 5 and "(188 more)" in small and "x40" in small and "Item 0" in small
    # caveman voice only on internal calls, never on customer text
    assert tokensaver.caveman_line("research") and tokensaver.caveman_line(None, json_mode=True)
    assert tokensaver.caveman_line("listing") == "" and tokensaver.caveman_line("cold_email", True) == ""
    msgs = [{"role": "user", "content": "Research winning products for pet owners and rank them."}]
    out = skillmesh.enrich(msgs, json_mode=True)[0]["content"]
    assert tokensaver.CAVE_MARK in out and skillmesh.LEAN_MARK in out
    out = skillmesh.enrich([{"role": "user", "content": "Write a product listing description for a dog bed."}])
    assert tokensaver.CAVE_MARK not in out[0]["content"]
    # answer cache
    k = tokensaver.cache_key(msgs, task="smart")
    assert tokensaver.cached(k) is None
    tokensaver.remember(k, "answer", "groq/llama")
    assert tokensaver.cached(k) == ("answer", "groq/llama+cache")
    assert not tokensaver.cacheable(msgs, temperature=0.9)                 # creative calls stay fresh
    monkeypatch.setenv("TOKENSAVER", "off")
    assert tokensaver.cached(k) is None
    assert tokensaver.caveman_line("research") == ""


def test_janitor_keeps_what_is_needed(tmp_path):
    import os
    import time
    from midas import janitor
    from midas.db import DB
    db = DB(str(tmp_path / "m.db"))
    now = time.time()
    old = now - 200 * 86400

    def build(name, status, revenue=0.0, touched=old, sale=False):
        d = tmp_path / "builds" / name
        d.mkdir(parents=True)
        (d / "book.pdf").write_bytes(b"x" * 1000)
        (d / f"promo_{name}.mp4").write_bytes(b"v" * 5000)
        pid = db.insert("products", name=name, avenue="pod", status=status, revenue=revenue, created=touched,
                        updated=touched)
        db.insert("builds", build_id=name, product_id=pid, dir=str(d), ts=touched)
        if sale:
            db.book(pid, "revenue", 9.99)
        return d
    live = build("live", "testing")
    sold = build("sold", "killed", sale=True)
    earner = build("earner", "retired", revenue=25.0)
    dead = build("dead", "killed")
    fresh_dead = build("fresh", "killed", touched=now - 5 * 86400)
    (tmp_path / "x.tmp").write_text("t")
    os.utime(tmp_path / "x.tmp", (old, old))
    (tmp_path / "backups").mkdir()
    (tmp_path / "backups" / "b1.db").write_text("keep")
    preview = janitor.run(db, root=tmp_path, now=now, dry=True)
    assert dead.exists() and preview["freed_mb"] >= 0                     # dry run deletes nothing
    janitor.run(db, root=tmp_path, now=now, dry=False)
    assert not dead.exists() and not (tmp_path / "x.tmp").exists()        # dead $0 product + temp gone
    for d in (live, sold, earner, fresh_dead):                             # alive, sold, earned, recently killed
        assert (d / "book.pdf").exists()
    assert (sold / "promo_sold.mp4").exists() and (tmp_path / "backups" / "b1.db").exists()
    assert db.one("SELECT id FROM products WHERE name='dead'")             # the product row + learning stay
    assert janitor.usage(tmp_path)


def test_janitor_measures_growth_and_regulates(tmp_path):
    from midas import janitor
    from midas.db import DB
    db = DB(str(tmp_path / "m.db"))
    day = 86400
    now = 1_000 * day
    for i in range(10):                                  # caches grow 40 MB/day, needed builds 1 MB/day
        janitor.record_usage(db, {"caches": 40e6 * i, "builds_needed": 1e6 * i, "databases": 5e6}, now - (9 - i) * day)
    rates = janitor.growth(db, now)
    assert abs(rates["caches"] - 40e6) < 1e5 and abs(rates["total"] - 41e6) < 1e5
    p = janitor.plan(used=100e6, budget=800e6, rates=rates, cats={})
    assert p["level"] == 2 and p["fastest_deletable"] == "caches"     # ~17 days left -> squeeze caches hardest
    assert p["factors"]["caches"] < p["factors"]["scratch"] < 1
    calm = janitor.plan(used=100e6, budget=800e6, rates={"total": 0.1e6}, cats={})
    assert calm["level"] == 0 and set(calm["factors"].values()) == {1.0}
    over = janitor.plan(used=900e6, budget=800e6, rates={}, cats={})
    assert over["level"] == 3
    f = janitor.forecast(db, root=tmp_path, now=now)
    assert "pressure" in f and "growth_mb_per_day" in f


def test_ebay_one_time_setup(monkeypatch, tmp_path):
    from midas import config, connectors
    monkeypatch.setattr(config, "SECRETS_PATH", tmp_path / "secrets.json")
    for k in ("EBAY_FULFILLMENT_POLICY", "EBAY_PAYMENT_POLICY", "EBAY_RETURN_POLICY", "EBAY_LOCATION_KEY"):
        monkeypatch.delenv(k, raising=False)
    eb = connectors.get("ebay")
    assert eb.setup()["todo"]                                   # no login keys yet: tells the owner what to add
    for k in eb.LOGIN:
        monkeypatch.setenv(k, "x")
    monkeypatch.setattr(eb, "_h", lambda: {})
    calls = []

    def req(method, url, h=None, body=None):
        calls.append((method, url.split("/v1/")[-1], body))
        if "fulfillment_policy" in url:
            return {"fulfillmentPolicies": [{"fulfillmentPolicyId": "F1", "name": "Free ship"}]}
        if "payment_policy" in url:
            return {"paymentPolicies": [{"paymentPolicyId": "P1"}]}
        if "return_policy" in url:
            return {"returnPolicies": []}
        return {}
    r = eb.setup(address="123 Main St, Mayville, WI 53050", req=req)
    saved = config.load_secrets()
    assert saved["EBAY_FULFILLMENT_POLICY"] == "F1" and saved["EBAY_PAYMENT_POLICY"] == "P1"
    assert saved["EBAY_LOCATION_KEY"] == "midas-home" and "EBAY_RETURN_POLICY" not in saved
    loc = next(b for m, u, b in calls if u.startswith("location/"))
    assert loc["location"]["address"] == {"city": "Mayville", "stateOrProvince": "WI", "postalCode": "53050",
                                          "country": "US"}
    assert any("return policy" in t for t in r["todo"]) and not any(m == "POST" and "offer" in u for m, u, _ in calls)


def test_affiliate_tagging(monkeypatch):
    from midas import affiliate
    monkeypatch.setenv("AMAZON_ASSOC_TAG", "midas-20")
    monkeypatch.setenv("EBAY_CAMPAIGN_ID", "5338000000")
    txt, nets = affiliate.tag_text("Loved this: https://www.amazon.com/dp/B0ABCDEFGH and https://example.com/x")
    assert "tag=midas-20" in txt and nets == {"amazon"} and txt.endswith(affiliate.AMAZON_LINE)
    assert "example.com/x" in txt and "example.com/x?tag" not in txt                   # non-product links untouched
    e, n = affiliate.tag_url("https://www.ebay.com/itm/1234567890?var=2")
    assert n == "ebay" and "campid=5338000000" in e and "var=2" in e and "mkevt=1" in e
    assert affiliate.tag_url(e) == (e, None)                                          # never double-tagged
    t2, _ = affiliate.tag_text("Deal https://www.ebay.com/itm/99 #ad")
    assert t2.count("#ad") == 1
    monkeypatch.delenv("AMAZON_ASSOC_TAG")
    from midas import config
    monkeypatch.setattr(config, "owner_settings", lambda: {})                # the real tag lives in owner_settings
    assert affiliate.tag_url("https://www.amazon.com/dp/B0ABCDEFGH")[1] is None       # no key -> nothing changes


def test_commissions_from_every_network(monkeypatch, tmp_path):
    from midas import commissions
    from midas.db import DB
    db = DB(str(tmp_path / "c.db"))
    db.insert("products", name="Keto Meal Plan", avenue="affiliate", status="testing")
    for k, v in {"CLICKBANK_KEY": "API-x", "IMPACT_ACCOUNT_SID": "IR1", "IMPACT_AUTH_TOKEN": "t", "CJ_TOKEN": "t",
                 "CJ_PUBLISHER_ID": "77", "AWIN_TOKEN": "t", "AWIN_PUBLISHER_ID": "9", "RAKUTEN_TOKEN": "t",
                 "DIGISTORE24_API_KEY": "k"}.items():
        monkeypatch.setenv(k, v)
    calls = []

    def get(url, headers=None, data=None, method=None, timeout=40):
        calls.append(url)
        if "clickbank" in url:
            return {"orderData": [{"receipt": "CB1", "totalAccountAmount": "31.50", "transactionType": "SALE",
                                   "lineItemData": {"productTitle": "Keto Meal Plan"}}]}
        if "impact" in url:
            return {"Actions": [{"Id": "1000.1", "CampaignName": "Walmart", "Payout": "4.20", "State": "APPROVED"},
                                {"Id": "1000.2", "CampaignName": "Best Buy", "Payout": "9.00", "State": "PENDING"}]}
        if "cj.com" in url:
            return {"data": {"publisherCommissions": {"records": [
                {"commissionId": "CJ1", "actionStatus": "locked", "advertiserName": "Shop", "pubCommissionAmountUsd": 2}]}}}
        if "awin" in url:
            return [{"id": 5, "advertiserName": "Store", "commissionAmount": {"amount": 3.0, "currency": "USD"},
                     "commissionStatus": "approved"}]
        if "linksynergy" in url:
            return [{"etransaction_id": "R1", "product_name": "Shoes", "commissions": "1.10"}]
        if "digistore24" in url:
            return {"data": {"transaction_list": [{"id": "D1", "main_product_name": "Course", "affiliate_amount": "12",
                                                   "transaction_type": "payment", "currency": "EUR"}]}}
        return {}
    for name, fn in commissions.API.items():
        monkeypatch.setitem(commissions.API, name, lambda s, u, fn=fn: fn(s, u, get=get))
    res = commissions.pull_all(db, days=10)
    assert res["clickbank"]["booked"] == 1 and res["impact"]["booked"] == 1 and res["impact"]["pending"] == 1
    assert res["cj"]["booked"] == 1 and res["awin"]["booked"] == 1 and res["rakuten"]["booked"] == 1
    assert res["digistore24"]["skipped_currency"] == 1                    # EUR: no guessed exchange rate
    assert sum(1 for u in calls if "clickbank" in u) == 2                 # 7-day windows
    assert db.one("SELECT revenue FROM products WHERE name='Keto Meal Plan'")["revenue"] == 31.5
    again = commissions.pull_all(db, days=10)
    assert again["clickbank"]["booked"] == 0                             # never double-booked
    # Best Buy commission approved later, Walmart one reversed later
    r = commissions.book(db, "impact", [{"id": "1000.2", "title": "Best Buy", "amount": 9.0, "status": "APPROVED"},
                                         {"id": "1000.1", "title": "Walmart", "amount": 4.2, "status": "REVERSED"}])
    assert r["booked"] == 1 and r["reversed"] == 1
    total = db.one("SELECT ROUND(SUM(amount),2) s FROM ledger WHERE kind='revenue' AND simulated=0")["s"]
    assert total == round(31.5 + 4.2 + 2 + 3 + 1.1 + 9.0 - 4.2, 2)
    # Amazon Associates earnings report (no API)
    csv_txt = "Name,ASIN,Ad Fees\nDino Coloring Book,B0X,1.25\nCrayons,B0Y,0.40\n"
    out = commissions.import_report(db, "amazon_associates", csv_txt.encode(), "earnings.csv")
    assert out["booked"] == 2 and commissions.import_report(db, "amazon_associates", csv_txt.encode(),
                                                            "earnings.csv")["booked"] == 0
    s = commissions.summary(db)
    assert s["api_connected"]["clickbank"] and "amazon_associates" in s["report_upload_networks"]


def test_earnings_report_by_source_item_and_total(tmp_path):
    from midas import commissions, earnings, sales_sync
    from midas.db import DB
    db = DB(str(tmp_path / "e.db"))
    db.insert("products", name="Dino Coloring Book", avenue="kdp_books", status="testing")
    sales_sync.record_sale(db, "Dino Coloring Book", 4.10, 1, "KDP", sale_id="k1")
    sales_sync.record_sale(db, "Dino Coloring Book", 4.10, 1, "KDP", sale_id="k2")
    commissions.book(db, "clickbank", [{"id": "CB1", "title": "Keto Plan", "amount": 31.5, "status": "approved"}])
    commissions.book(db, "impact", [{"id": "I1", "title": "Walmart", "amount": 4.0, "status": "approved"},
                                    {"id": "I2", "title": "Best Buy", "amount": 9.0, "status": "pending"}])
    commissions.book(db, "impact", [{"id": "I1", "title": "Walmart", "amount": 4.0, "status": "reversed"}])
    db.book(0, "revenue", 99.0, simulated=True, note="lab sale: fake")          # simulated money never counts
    r = earnings.report(db)
    src = {d["source"]: d for d in r["by_source"]}
    assert src["KDP"]["earned"] == 8.2 and src["KDP"]["top_items"][0]["item"] == "Dino Coloring Book"
    assert src["commission:clickbank"]["earned"] == 31.5
    assert src["commission:impact"]["earned"] == 0 and src["commission:impact"]["reversed"] == 4.0
    assert src["commission:impact"]["pending"] == 9.0
    assert r["total_earned"] == 39.7 and r["total_pending"] == 9.0
    assert r["sales_earned"] == 8.2 and r["commissions_earned"] == 31.5
    assert r["by_item"][0]["item"] == "Keto Plan" and "$39.70 earned" in r["text"]


def test_ebay_connect_from_phone(monkeypatch, tmp_path):
    from urllib.parse import parse_qs, urlparse
    from midas import config, ebay_oauth
    monkeypatch.setattr(config, "SECRETS_PATH", tmp_path / "s.json")
    assert ebay_oauth.consent_url() is None
    for k, v in {"EBAY_CLIENT_ID": "cid", "EBAY_CLIENT_SECRET": "sec", "EBAY_RUNAME": "Dylan-MIDAS-PRD"}.items():
        monkeypatch.setenv(k, v)
    q = parse_qs(urlparse(ebay_oauth.consent_url()).query)
    assert q["redirect_uri"] == ["Dylan-MIDAS-PRD"] and "sell.account" in q["scope"][0]
    ok, msg = ebay_oauth.callback("CODE", "forged-state", post=lambda *a: {"refresh_token": "x"})
    assert not ok and "expired" in msg                                         # state must come from MIDAS
    sent = []
    ok, msg = ebay_oauth.callback("CODE", q["state"][0],
                                  post=lambda url, body, basic: sent.append(body) or {"refresh_token": "RT-123"})
    assert ok and config.load_secrets()["EBAY_REFRESH_TOKEN"] == "RT-123" and b"code=CODE" in sent[0]
    assert not ebay_oauth.callback("CODE", q["state"][0])[0]                 # a state works once


def test_nvidia_all_chat_models_learned_order(monkeypatch):
    from hq import freebrain as f
    state = {"model_stats": {"nvidia": {"a/slow-flaky": {"ok": 1, "fail": 6, "ms": 9000},
                                        "b/reliable": {"ok": 9, "fail": 0, "ms": 1200}}}}
    monkeypatch.setattr(f, "_load", lambda: state)
    ids = ["a/slow-flaky", "nvidia/nv-embedqa-e5-v5", "b/reliable", "c/new-model", "black-forest-labs/flux.1-dev"]
    order = f._rank("nvidia", ids, "smart")
    assert order == ["b/reliable", "c/new-model", "a/slow-flaky"]          # non-chat models dropped, learned order


def test_webkit_pages_are_accessible_and_themed():
    """Every public page uses one design system: labels, skip link, focus ring, dark mode, one h1, no JS needed."""
    from midas import webkit
    body = "<h1>Hi</h1>" + webkit.email_form("/books/join", {"source": "x"}, "Join", consent="I'm 18+")
    html = webkit.page("T", "D", body, "/x", "https://ex.com", theme="northvale", nav=[("Books", "/books/")])
    assert webkit.lint(html) == []
    assert "Skip to content" in html and ":focus-visible" in html and "prefers-color-scheme:dark" in html
    assert "Northvale Supply Co" in html and "<script" not in html and 'for="em-/books/join"' in html
    assert "image without alt text" in webkit.lint(html.replace("<h1>Hi</h1>", "<h1>Hi</h1><img src=a.png>"))
    assert webkit.lint(html.replace("<h1>Hi</h1>", "<h1>Hi</h1><img src='a.png' alt='a'>")) == []
    assert "page should have exactly one <h1>" in webkit.lint(html.replace("<h1>Hi</h1>", ""))


def test_website_job_reaches_the_skill_mesh():
    from hq import playbooks
    assert playbooks.guess_job("redesign the storefront homepage") == "website"
    assert "website-kit" in playbooks.JOBS["website"] and playbooks.by_name("website-kit")


def test_free_gpu_ads_queue_send_collect_and_feed_ad_videos(tmp_path, monkeypatch):
    """Kaggle free GPU: real product photo goes in, one batch at a time, weekly budget, files come back, ads use them."""
    from PIL import Image
    from midas.db import DB
    from midas.studio import gpu_kaggle as g
    db = DB(str(tmp_path / "g.db"))
    monkeypatch.setattr(g, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(g, "OUT", tmp_path / "media")
    monkeypatch.setattr(g, "configured", lambda: True)
    monkeypatch.setattr(g, "setting", lambda k, d=None: {"KAGGLE_USERNAME": "me", "GPU_HOURS_WEEK": "25"}.get(k, d))
    Image.new("RGB", (300, 400), (200, 50, 50)).save(tmp_path / "cover.png")
    calls = []

    def fake(*args, timeout=300):
        calls.append(args)
        if args[1] == "push":
            script = (Path(args[3]) / "run.py").read_text()
            assert '"product_b64"' in script and "JOBS = []" not in script
            meta = (Path(args[3]) / "kernel-metadata.json").read_text()
            assert '"is_private": true' in meta and '"enable_gpu": true' in meta
            return 0, "pushed"
        if args[1] == "status":
            return 0, 'status "complete"'
        if args[1] == "output":
            d = Path(args[4])
            for jid in g._load()["batch"]["ids"]:
                (d / f"{jid}.mp4").write_bytes(b"mp4")
            (d / "report.json").write_text('{"gpu_minutes": 30}')
            return 0, "ok"
    monkeypatch.setattr(g, "_kaggle", fake)
    jid = g.queue(db, "product_clip", "craft table", product_image=tmp_path / "cover.png", key="cover:b1")
    assert g.queue(db, "product_clip", "craft table", product_image=tmp_path / "cover.png", key="cover:b1") == jid
    assert g.ready(db, "cover:b1") is None
    assert g.tick(db)["sent"] == 1 and g.submit(db) == 0                    # one batch at a time
    r = g.tick(db)
    assert r["collected"] == 1 and g.ready(db, "cover:b1", ext=".mp4").name == f"{jid}.mp4"
    assert g.hours_this_week() == 0.5 and "product_b64" not in g._load()["jobs"][jid]
    with __import__("pytest").raises(ValueError):
        g.queue(db, "product_image", "x")                                    # never invents the product
    monkeypatch.setattr(g, "hours_this_week", lambda s=None: 25)
    g.queue(db, "image", "sunny kitchen", key="k2")
    assert g.submit(db) == 0                                                # weekly free budget respected


def test_brain_skips_providers_that_need_an_account_fix(monkeypatch):
    """Ollama Cloud (402, paid) is skipped unless BRAIN_SKIP=none; NVIDIA stays on (newer models answer)."""
    from hq import freebrain as f
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-x")
    monkeypatch.setenv("OLLAMA_API_KEY", "o")
    monkeypatch.setenv("MISTRAL_API_KEY", "m")
    monkeypatch.delenv("BRAIN_SKIP", raising=False)
    monkeypatch.setenv("SAMBANOVA_API_KEY", "s")
    assert f._key("nvidia") == "nvapi-x" and f._key("ollamacloud") == "" and f._key("mistral") == "" and f._key("sambanova") == ""
    monkeypatch.setenv("BRAIN_SKIP", "none")
    assert f._key("ollamacloud") == "o"
    monkeypatch.setenv("BRAIN_SKIP", "nvidia")
    assert f._key("nvidia") == ""


def test_brain_rests_one_model_on_quota_and_drops_retired_models(tmp_path, monkeypatch):
    """Gemini's quota is per model: a 429 on one model must not bench the whole provider; a 410 model is never retried."""
    import io
    import urllib.error
    from hq import freebrain as f
    monkeypatch.setattr(f, "STATE", tmp_path / "s.json")
    calls = []

    def one(p, m, *a, **k):
        calls.append(m)
        if m == "busy":
            raise urllib.error.HTTPError("u", 429, "quota", {}, io.BytesIO(b""))
        if m == "retired":
            raise urllib.error.HTTPError("u", 410, "gone", {}, io.BytesIO(b""))
        return "ok", "stop"
    monkeypatch.setattr(f, "_one", one)
    got = f._attempt(iter([("gemini", "busy"), ("gemini", "retired"), ("gemini", "lite")]), [], 0.2, 50, False)
    assert got[3] == "lite" and f._gate("gemini")                       # provider still open
    assert f._load()["model_rest"].get("gemini/busy", 0) > __import__("time").time()
    assert f._load()["model_stats"]["gemini"]["retired"]["fail"] >= 5
    assert "calibration" not in "".join(m for m in ["nvidia/ising-calibration-1.5-31b"] if not f.NOT_CHAT.search(m))


def test_watchdog_never_doubles_a_busy_engine(tmp_path, monkeypatch):
    """A long first daily batch must not make the watchdog start extra engine copies every 30 s."""
    import threading
    from midas import engine as E, selfheal
    from midas.db import DB
    db = DB(str(tmp_path / "w.db"))
    eng = E.Engine(db=db, lab=True, seed=1, overrides={"evolve_enabled": False})
    busy = threading.Event()
    eng._thread = threading.Thread(target=busy.wait, daemon=True)
    eng._thread.start()
    eng.running, eng.paused = True, False
    selfheal.HEARTBEAT.update(ts=0, stage="hunter")
    n = {"i": 0}

    def tick_once(s):
        n["i"] += 1
        if n["i"] > 2:
            eng.running = False
    monkeypatch.setattr(E.time, "sleep", tick_once)
    before = threading.active_count()
    eng._watch()
    assert threading.active_count() == before                                  # nothing new started
    assert any("busy" in r["message"] and "hunter" in r["message"] for r in db.q("SELECT message FROM events"))
    busy.set()
    eng._thread.join(2)
    eng.running = True
    n["i"] = 0
    eng._loop = lambda: None
    eng._watch()
    assert any("died - restarting" in r["message"] for r in db.q("SELECT message FROM events"))   # a dead loop is replaced


def test_brain_prefers_fast_reliable_models(tmp_path, monkeypatch):
    """A provider whose proven models all take 25 s+ is asked after quick ones; within a provider, slow models rank lower."""
    from hq import freebrain as f
    monkeypatch.setattr(f, "STATE", tmp_path / "s.json")
    f._save({"model_stats": {"gemini": {"big": {"ok": 20, "fail": 8, "ms": 82000}, "lite": {"ok": 5, "fail": 0, "ms": 450}},
                             "cerebras": {"gpt-oss-120b": {"ok": 114, "fail": 16, "ms": 1000}},
                             "nvidia": {"slowpoke": {"ok": 40, "fail": 1, "ms": 34000}}}})
    assert f._order(["nvidia", "gemini", "cerebras"]) == ["gemini", "cerebras", "nvidia"]
    assert f._learned_order("gemini", ["big", "lite"]) == ["lite", "big"]


def test_queue_pruning_keeps_the_best_ideas(tmp_path):
    """Stale weak ideas and anything past the queue limit are dropped; strong and validating ideas stay."""
    import time
    from midas import engine as E
    from midas.db import DB
    db = DB(str(tmp_path / "q.db"))
    eng = E.Engine(db=db, lab=True, seed=1, overrides={"evolve_enabled": False})
    db.x("DELETE FROM opportunities")
    old = time.time() - 40 * 86400
    for i in range(10):
        oid = db.insert("opportunities", title=f"idea {i}", avenue="kdp_books", score=i / 10, status="queued")
        if i < 5:
            db.x("UPDATE opportunities SET created=? WHERE id=?", (old, oid))
    v = db.insert("opportunities", title="checking", avenue="kdp_books", score=0.0, status="validating")
    assert eng.prune_queue(max_queue=4, max_age_days=21) == 6
    left = [r["title"] for r in db.q("SELECT title FROM opportunities WHERE status='queued' ORDER BY score DESC")]
    assert left == ["idea 9", "idea 8", "idea 7", "idea 6"]
    assert db.one("SELECT status FROM opportunities WHERE id=?", (v,))["status"] == "validating"
    assert "pruned" in db.one("SELECT reason FROM opportunities WHERE title='idea 0'")["reason"]


def test_store_links_turn_a_finished_book_into_a_buyable_page(tmp_path):
    """Owner pastes the Gumroad/Amazon link -> the book gets a store page with Buy buttons; junk links are refused."""
    import json
    from PIL import Image, ImageDraw
    from midas import server, site
    from midas.db import DB
    db = DB(str(tmp_path / "s.db"))
    book = tmp_path / "book"
    book.mkdir()
    Image.new("RGB", (1275, 1650), (250, 214, 140)).save(book / "cover_front.png")
    for i in range(1, 4):
        pg = Image.new("L", (1275, 1650), 255)
        ImageDraw.Draw(pg).rectangle((200, 300, 1000, 1300), outline=0, width=12)
        pg.save(book / f"page_{i:02d}.png")
    db.insert("builds", build_id="b1", token="t1", kind="story_coloring", title="Farm Friends Coloring Book", pages=60,
              dir=str(book), status="ready", videos="[]", listing=json.dumps({"amazon_kdp": {"list_price_usd": 7.99}}))
    assert site.urls(db) == ["/books/"]                                        # no buy link yet -> no book page
    assert "error" in server.save_store_links(db, "b1", shop_url="http://gumroad.com/x")          # not https
    assert "error" in server.save_store_links(db, "b1", shop_url="https://evil.example/x")        # not a store
    assert "error" in server.save_store_links(db, "nope", shop_url="https://x.gumroad.com/l/a")
    r = server.save_store_links(db, "b1", shop_url="https://northvale.gumroad.com/l/farm")
    assert r["ok"] and r["links"] == {"shop": "https://northvale.gumroad.com/l/farm"}
    urls = site.urls(db)
    assert len(urls) == 2
    code, html = site.render(db, urls[1])
    assert code == 200 and "/out/t1/shop" in html and "Get the printable PDF" in html     # counted Buy link
    assert server.save_store_links(db, "b1")["ok"] and site.urls(db) == ["/books/"]   # clearing hides it again
