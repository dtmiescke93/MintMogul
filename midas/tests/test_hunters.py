"""Ad spy + Reddit buyer hunter (design: docs/superpowers/specs/2026-12-16-ad-spy-reddit-hunter-design.md)."""
import time

from midas import ad_spy, apify, db as dbm, reddit_hunter, restock

DAY = 86400
NOW = 1_800_000_000.0


def _db(tmp_path):
    db = dbm.DB(str(tmp_path / "h.db"))
    db.set_setting("restock_targets", [
        {"upc": "111", "title": "Automatic Pet Water Fountain 2.5L Ultra Quiet", "status": "queued"},
        {"upc": "222", "title": "Stainless Steel Garlic Press Crusher", "status": "queued"},
    ])
    return db


def _key(monkeypatch):
    monkeypatch.setenv("APIFY_TOKEN", "test-token")


def fb_ad(i, page, text, days, versions=1, active=True, camel=False, cta="Shop Now"):
    start = NOW - days * DAY
    if camel:
        return {"adArchiveId": str(i), "pageName": page, "startDate": start, "isActive": active,
                "collationCount": versions, "publisherPlatform": ["FACEBOOK", "INSTAGRAM"],
                "snapshot": {"body": {"text": text}, "ctaText": cta, "linkUrl": "https://shop.example/p"}}
    return {"ad_archive_id": str(i), "page_name": page, "start_date": start, "is_active": active,
            "collation_count": versions, "publisher_platform": ["FACEBOOK"],
            "snapshot": {"body": {"text": text}, "cta_text": cta, "link_url": "https://shop.example/p"}}


# ------------------------------------------------------------------ apify runner
def test_no_token_means_nothing_runs_and_the_reason_is_clear(tmp_path, monkeypatch):
    monkeypatch.delenv("APIFY_TOKEN", raising=False)
    ok, why = apify.run(_db(tmp_path), "a/b", {}, 10, 0.001, run=lambda *a: 1 / 0)
    assert not ok and "APIFY_TOKEN" in why


def test_the_monthly_budget_is_never_passed(tmp_path, monkeypatch):
    _key(monkeypatch)
    db = _db(tmp_path)
    db.set_setting("hunt_budget_usd", 0.05)
    monkeypatch.setattr(apify, "DAY_MULT", 1000)                  # this test is about the month
    calls = []
    run = lambda actor, inp, n: calls.append(n) or [{"x": i} for i in range(n)]
    assert apify.run(db, "a/b", {}, 40, 0.001, run=run)[0]        # $0.04
    ok, why = apify.run(db, "a/b", {}, 40, 0.001, run=run)        # another $0.04 would pass $0.05
    assert not ok and "budget" in why and calls == [40]
    assert abs(apify.spent(db) - 0.04) < 1e-9


# ------------------------------------------------------------------ ad spy
def test_ads_read_the_same_whatever_the_field_style():
    a = ad_spy.normalize(fb_ad(1, "Paws Co", "Our pet water fountain", 40, 3), "meta", NOW)
    b = ad_spy.normalize(fb_ad(1, "Paws Co", "Our pet water fountain", 40, 3, camel=True), "meta", NOW)
    for x in (a, b):
        assert (x["id"], x["page"], x["days"], x["versions"], x["active"], x["shop_cta"]) == \
               ("meta:1", "Paws Co", 40, 3, True, True)


def test_a_loose_match_never_counts(tmp_path):
    cat = ad_spy.catalog(_db(tmp_path))
    assert ad_spy.match("Shop our pet water fountain, free shipping", cat) == (None, None)   # the query's own words
    assert ad_spy.match("Ultra quiet automatic pet water fountain", cat)[0] == "111"


def test_one_generic_old_ad_among_many_new_ones_is_not_a_winner():
    ads = [ad_spy.normalize(fb_ad(1, "A", "x", 45, 1), "meta", NOW)] + \
          [ad_spy.normalize(fb_ad(10 + i, f"P{i % 15}", "x", 1, 1), "meta", NOW) for i in range(29)]
    assert ad_spy.score(ads) < ad_spy.WIN


def test_long_running_many_versions_beats_a_new_single_ad_and_crowds_count_against():
    old = ad_spy.normalize(fb_ad(1, "A", "x", 60, 6), "meta", NOW)
    new = ad_spy.normalize(fb_ad(2, "B", "x", 2, 1), "meta", NOW)
    two = ad_spy.normalize(fb_ad(3, "C", "x", 70, 4), "meta", NOW)
    assert ad_spy.score([old, two]) >= 60 > ad_spy.score([new])
    crowd = [ad_spy.normalize(fb_ad(10 + i, f"P{i}", "x", 60, 6), "meta", NOW) for i in range(25)]
    assert ad_spy.score(crowd) < ad_spy.score([old, two])


def test_a_winning_ad_for_a_product_we_carry_becomes_demand_proof_for_the_picker(tmp_path, monkeypatch):
    _key(monkeypatch)
    db = _db(tmp_path)
    ads = [fb_ad(1, "Paws Co", "The automatic pet water fountain cats love. Ultra quiet!", 55, 5),
           fb_ad(2, "Whisker Shop", "Ultra quiet automatic pet water fountain for cats", 40, 3),
           fb_ad(3, "Kitchen Guy", "The only stainless steel garlic press crusher you need", 1, 1)]
    out = ad_spy.tick(db, run=lambda actor, inp, n: ads, now=NOW)
    assert out["winners"] == 1
    assert ad_spy.proven(db, "111") == "ad_spy" and ad_spy.proven(db, "222") is None   # one new ad proves nothing
    w = ad_spy.view(db)["winners"][0]
    assert w["upc"] == "111" and w["score"] >= 60 and w["links"]


def test_an_advertiser_with_two_winners_is_watched_and_its_new_ads_flag_launches(tmp_path, monkeypatch):
    _key(monkeypatch)
    db = _db(tmp_path)
    first = [fb_ad(1, "Paws Co", "automatic pet water fountain ultra quiet", 55, 5),
             fb_ad(2, "Paws Co", "ultra quiet pet water fountain automatic", 60, 4),
             fb_ad(4, "Whisker Shop", "pet water fountain, automatic and ultra quiet", 35, 3)]
    ad_spy.tick(db, run=lambda a, i, n: first, now=NOW)
    assert "Paws Co" in ad_spy.watched(db)
    seen = []
    later = first + [fb_ad(3, "Paws Co", "Stainless steel garlic press crusher", 1, 1)]
    ad_spy.tick(db, run=lambda a, inp, n: seen.append(inp) or later, now=NOW + DAY)
    import urllib.parse
    assert any("Paws Co" in urllib.parse.unquote_plus(str(i)) for i in seen)
    assert any(x["page"] == "Paws Co" and x["upc"] == "222" for x in ad_spy.view(db)["launches"])


def test_ad_spy_stops_for_the_day_when_the_budget_is_used(tmp_path, monkeypatch):
    _key(monkeypatch)
    db = _db(tmp_path)
    db.set_setting("hunt_budget_usd", 0.0)
    out = ad_spy.tick(db, run=lambda *a: 1 / 0, now=NOW)
    assert out.get("skipped")


# ------------------------------------------------------------------ reddit buyers
def test_buy_intent_is_scored_and_the_budget_read():
    hi = reddit_hunter.intent("Where can I buy a good pet water fountain under $40? My cat won't drink.")
    assert hi["score"] >= 60 and hi["budget"] == 40
    assert reddit_hunter.intent("Recommend me a good phone case?")["score"] < reddit_hunter.BUYER
    assert reddit_hunter.intent("Looking for a laptop, budget $1,200")["budget"] == 1200
    assert not reddit_hunter.PAIN.search("I'm broke so I need a cheap one") and not reddit_hunter.PAIN.search("the photos leaked")
    for t in ("Selling my pet water fountain, barely used", "Giveaway! win a pet fountain", "LPT: clean your fountain"):
        assert reddit_hunter.intent(t)["score"] < 30


def post(i, title, body="", sub="cats", hours=5, author="someone"):
    return {"id": f"t3_{i}", "title": title, "body": body, "url": f"https://www.reddit.com/r/{sub}/comments/{i}/x/",
            "communityName": f"r/{sub}", "createdAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - hours * 3600)),
            "username": author, "dataType": "post"}


def test_buyers_asking_for_a_product_we_carry_become_demand_and_a_reply_draft(tmp_path, monkeypatch):
    _key(monkeypatch)
    db = _db(tmp_path)
    posts = [post(1, "Looking for a quiet automatic pet water fountain, any recommendations?", author="alice"),
             post(2, "Best pet water fountain for 2 cats? budget $50", sub="CatAdvice", author="bob"),
             post(5, "Where can I buy an automatic pet water fountain that's ultra quiet?", author="dan"),
             post(3, "Our water fountain stopped working after a month, total waste of money", author="carol"),
             post(4, "Selling garlic press", sub="Flipping")]
    out = reddit_hunter.tick(db, run=lambda a, i, n: posts, now=NOW)
    assert out["buyers"] == 3
    assert not reddit_hunter.proven(db, "111")      # only 2 exact-product asks, both in r/cats: a category isn't proof
    more = [post(6, "Anyone tried an ultra quiet automatic pet water fountain? where to buy", sub="CatAdvice")]
    reddit_hunter.tick(db, run=lambda a, i, n: more, now=NOW)
    assert reddit_hunter.proven(db, "111") and not reddit_hunter.proven(db, "222")
    v = reddit_hunter.view(db)
    b = v["buyers"][0]
    assert b["upc"] == "111" and b["url"].startswith("https://www.reddit.com/") and b["draft"]
    assert "http" not in b["draft"] and "sell" in b["draft"].lower()          # honest, no link
    assert "a automatic" not in b["draft"].lower()
    assert "alice" not in str(v) and "bob" not in str(v) and "carol" not in str(db.get_setting("reddit_pains"))
    assert any("stopped working" in p["text"] for p in db.get_setting("reddit_pains")["111"])


def test_a_buyer_marked_done_leaves_the_list_and_a_rerun_never_brings_it_back(tmp_path, monkeypatch):
    _key(monkeypatch)
    db = _db(tmp_path)
    posts = [post(1, "Looking for a quiet automatic pet water fountain, any recommendations?")]
    reddit_hunter.tick(db, run=lambda a, i, n: posts, now=NOW)
    bid = reddit_hunter.view(db)["buyers"][0]["id"]
    assert reddit_hunter.mark(db, bid, "done")["ok"]
    reddit_hunter.tick(db, run=lambda a, i, n: posts, now=NOW + 3600)
    assert reddit_hunter.view(db)["buyers"] == []


def test_old_posts_are_ignored(tmp_path, monkeypatch):
    _key(monkeypatch)
    db = _db(tmp_path)
    reddit_hunter.tick(db, run=lambda a, i, n: [post(1, "Where can I buy a pet water fountain?", hours=24 * 20)], now=NOW)
    assert reddit_hunter.view(db)["buyers"] == []


# ------------------------------------------------------------------ wired for the whole project
def test_the_engine_runs_both_hunters_on_their_own_hours():
    import inspect
    import re as _re
    from midas import engine
    src = inspect.getsource(engine.Engine._tick)
    assert _re.search(r'_slot\("ad_spy", \(8,\)\)', src) and "ad_spy.tick" in src
    assert _re.search(r'_slot\("reddit_hunter", \(10, 20\)\)', src) and "reddit_hunter.tick" in src


def test_the_app_and_the_assistant_can_see_and_act_on_both(tmp_path, monkeypatch):
    from midas import agent, server
    db = _db(tmp_path)
    monkeypatch.setattr(agent, "get_db", lambda: db)
    v = agent.t_hunters("view")
    assert "ads" in v and "reddit" in v
    assert "error" in agent.t_hunters("done", id="nope-unknown") or agent.t_hunters("done", id="x").get("ok")
    assert "/api/hub/hunters" in open(server.__file__).read()


def test_rules_and_setup_check_know_the_hunters(tmp_path, monkeypatch):
    from midas import params
    monkeypatch.delenv("APIFY_TOKEN", raising=False)
    db = _db(tmp_path)
    assert {"hunt_budget_usd", "ad_spy_min_score", "reddit_min_intent"} <= set(params.REG)
    assert any("APIFY_TOKEN" in c["fix"] for c in params.setup_checks(db))
    import pathlib
    yml = pathlib.Path(__file__).resolve().parents[2] / ".github/workflows/deploy-fly.yml"
    assert "APIFY_TOKEN" in yml.read_text()


def test_the_picker_says_which_hunter_proved_the_demand(tmp_path):
    db = _db(tmp_path)
    db.set_setting("hunt_proven", {"111": "ad_spy"})
    assert restock._hunt_proof({"upc": "111"}, db) == "ad_spy" and restock._hunt_proof({"upc": "999"}, db) is None
    assert restock.PROOF["ad_spy"].startswith("competitors keep advertising")
    assert "ad_spy" not in (db.get_setting("research_popular") or {})        # never as loose word groups


def test_reddit_complaints_reach_the_replica_fix_briefs(tmp_path, monkeypatch):
    from midas import replica
    db = _db(tmp_path)
    db.set_setting("reddit_pains", {"111": [{"text": "Our fountain stopped working after a month", "url": "https://www.reddit.com/r/cats/1",
                                              "sub": "r/cats", "ts": NOW}]})
    rows = replica.reddit_rows(db, "pet water fountain")
    assert rows and rows[0]["source"] == "reddit" and rows[0]["url"].startswith("https://www.reddit.com/")
    seen = []
    monkeypatch.setattr(replica, "_pairs", lambda d: [("dropshipping", "pet water fountain")])
    monkeypatch.setattr(replica, "collect_reviews", lambda cat, search=None: [])
    monkeypatch.setattr(replica, "analyse", lambda rs: seen.append(rs) or {"themes": []})
    monkeypatch.setattr(replica, "MIN_ROWS", 1, raising=False)
    replica.scout(db, per_run=1)
    assert seen and any(r["source"] == "reddit" for r in seen[0])


# ---- review round: money, concurrency, queries, buttons
def test_a_timed_out_run_is_not_refunded_and_apify_is_told_the_cap(tmp_path, monkeypatch):
    import socket
    _key(monkeypatch)
    db = _db(tmp_path)

    def slow(actor, inp, n):
        raise socket.timeout("timed out")
    ok, _ = apify.run(db, "a/b", {}, 40, 0.001, run=slow)
    assert not ok and abs(apify.spent(db) - 0.04) < 1e-9                 # Apify may still bill it
    assert "maxTotalChargeUsd" in apify._url("a/b", 40, 0.04)
    assert "token=" not in apify._url("a/b", 40, 0.04)                   # token goes in a header


def test_one_day_cant_spend_the_month(tmp_path, monkeypatch):
    _key(monkeypatch)
    db = _db(tmp_path)
    run = lambda a, i, n: [{"x": k} for k in range(n)]
    for _ in range(20):
        apify.run(db, "a/b", {}, 50, 0.002, run=run)
    assert apify.spent(db) <= apify.budget(db) / 30 * apify.DAY_MULT + 1e-9


def test_a_second_run_while_one_is_going_is_skipped(tmp_path, monkeypatch):
    _key(monkeypatch)
    db = _db(tmp_path)
    assert ad_spy._RUN.acquire(blocking=False)
    try:
        assert ad_spy.tick(db, run=lambda *a: 1 / 0, now=NOW).get("skipped") == "already running"
    finally:
        ad_spy._RUN.release()


def test_queries_use_whole_words_from_the_title(tmp_path):
    db = _db(tmp_path)
    qs = ad_spy._queries(db, 2, advance=False) + reddit_hunter._queries(db, 2, advance=False)
    assert any("stainless steel garlic press" in q for q in qs) and not any("stainle " in q + " " for q in qs)


def test_hunter_buttons_dont_share_the_chart_toggle_attribute():
    import pathlib
    js = (pathlib.Path(__file__).resolve().parents[1] / "web" / "hub.js").read_text()
    body = js[js.index("async function huntersPage"):js.index("async function distributorsPage")]
    assert "data-hs=" not in body and "data-hstatus" in body
    assert "safeUrl(" in body


def test_hunters_run_off_the_main_cycle():
    import inspect
    from midas import engine
    src = inspect.getsource(engine.Engine._tick)
    assert "_bg(" in src and "ad_spy.tick" in src and "reddit_hunter.tick" in src


def test_both_hunters_can_prove_the_same_upc_independently(tmp_path):
    db = _db(tmp_path)
    ad_spy._prove(db, "ad_spy", ["111"])
    ad_spy._prove(db, "reddit_buyers", ["111"])
    ad_spy._prove(db, "reddit_buyers", [])                    # Reddit drops it; the ad proof stays
    assert ad_spy.proven(db, "111") == "ad_spy"
