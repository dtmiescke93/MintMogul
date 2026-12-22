"""The rest of the 2026-12-16 audit: public forms, sign-in, email law, refunds, double booking, disclosures."""
import json
import re
import threading
import time
import urllib.error
import urllib.request

import pytest

from midas import affiliate, agent, commissions, config, consent, db as dbm, organic, polar, publisher, re_desk, realestate, sales_sync, server, social_composio

PW = "correct horse battery"


@pytest.fixture
def db(tmp_path, monkeypatch):
    d = dbm.DB(str(tmp_path / "a.db"), quiet=True)
    env = {"BUSINESS_ADDRESS": "1 Main St, Mayville, WI 53050", "FROM_EMAIL": "", "PUBLIC_URL": "https://m.example"}
    monkeypatch.setattr(config, "secret", lambda k, *a: env.get(k, ""))
    d.out = []
    monkeypatch.setattr(consent, "mail", lambda to, s, b, headers=None: d.out.append((to, s, b)) or (True, "ok"))
    return d


def link(mail):
    return re.search(r"t=([\w-]+)", mail[2])[1]


# ------------------------------------------------------------------ public forms can't be used to email strangers
def test_a_sign_up_does_nothing_until_that_person_confirms(db):
    consent.ask(db, "subscriber", "ann@x.com", {"source": "page"})
    assert not db.one("SELECT 1 FROM subscribers") and len(db.out) == 1 and "ignore" in db.out[0][2].lower()
    assert consent.confirm(db, link(db.out[0])) and db.one("SELECT opted_in FROM subscribers WHERE email='ann@x.com'")["opted_in"] == 1
    consent.ask(db, "buyer", "bo@x.com", {"name": "Bo", "buys": "duplex"})
    assert not db.get_setting("re_buyers")
    consent.confirm(db, link(db.out[1]))
    assert db.get_setting("re_buyers")[0]["contact"] == "bo@x.com"
    assert not consent.confirm(db, "made-up")


def test_one_confirmation_per_person_a_week_and_a_daily_cap_for_everyone(db):
    for _ in range(5):
        consent.ask(db, "subscriber", "ann@x.com", {})
    assert len(db.out) == 1
    for i in range(consent.DAILY + 20):
        consent.ask(db, "subscriber", f"p{i}@x.com", {})
    assert len(db.out) == consent.DAILY


# ------------------------------------------------------------------ STOP means stop, everywhere
def test_stop_replies_and_the_unsubscribe_link_end_every_list(db):
    db.x("INSERT INTO subscribers(ts,email,source,opted_in) VALUES(1,'ann@x.com','',1),(1,'bo@x.com','',1),(1,'cy@x.com','',1)")
    msgs = {"messages": [{"messageId": "1", "sender": "Ann <ann@x.com>", "messageText": "STOP\n\nOn Mon we wrote:\n> Reply STOP", "messageTimestamp": "2026-12-21T10:00:00Z"},
                         {"messageId": "2", "sender": "cy@x.com", "messageText": "Love it!\n> Unsubscribe: reply STOP", "messageTimestamp": "2026-12-21T10:00:00Z"}]}
    assert consent.read_stops(db, search=lambda slug, a: (True, msgs)) == 1
    url = consent.unsubscribe_url(db, "bo@x.com")
    e, s = re.search(r"e=([^&]+)&s=(\w+)", url).groups()
    assert not consent.unsubscribe(db, "bo@x.com", "0" * 20) and consent.unsubscribe(db, urllib.request.unquote(e), s)
    assert [r["email"] for r in db.q("SELECT email FROM subscribers WHERE unsubscribed=0")] == ["cy@x.com"]
    assert re_desk.queue(db, {"id": "d"}, "ann@x.com", "email", "Deal", "b", [], "dispo") is None
    consent.ask(db, "subscriber", "ann@x.com", {})                       # someone else typing the address in can't restart it
    assert db.out == []


def test_a_queued_real_estate_email_is_checked_again_when_it_goes_out(db):
    re_desk.queue(db, {"id": "d"}, "ann@x.com", "email", "Offer", "hello", [], "offer")
    consent.stop(db, "ann@x.com")
    sent = []
    re_desk.send(db, smtp=sent.append)
    assert sent == [] and db.get_setting("re_outbox")[0]["status"] == "skipped"


def test_one_bad_address_never_sends_the_others_twice(db):
    for n in "abc":
        re_desk.queue(db, {"id": "d"}, f"{n}@x.com", "email", "Offer", "hello", [], "offer")
    sent = []

    def smtp(m):
        if m["To"].startswith("b") and not any(s == "b@x.com" for s in sent[3:]):
            sent.append("fail"); raise OSError("refused")
        sent.append(m["To"])
    re_desk.send(db, smtp=smtp)
    re_desk.send(db, smtp=smtp)
    assert sent.count("a@x.com") == 1 and sent.count("c@x.com") == 1


def test_a_seller_saying_stop_never_depends_on_the_ai(db, monkeypatch):
    monkeypatch.setattr(re_desk, "_ask", lambda *a, **k: {"intent": "question"})
    deal = {"id": "d", "address": "1 Oak", "seller": {"email": "ann@x.com"}, "stage": "offer_sent"}
    assert re_desk.Negotiator().seller_reply(db, deal, "Stop emailing me.")["decision"] == "stop"
    assert consent.suppressed(db, "ann@x.com")


def test_newsletters_always_carry_the_address_and_a_way_out_and_go_once(db, monkeypatch):
    db.x("INSERT INTO subscribers(ts,email,source,opted_in) VALUES(1,'ann@x.com','',1)")
    c = {"id": 7, "title": "New tool", "body": "Buy it now", "channel": "email", "product_id": 1}      # the footer got lost in a rewrite
    publisher.email(db, c); publisher.email(db, c)
    assert len(db.out) == 1 and "1 Main St" in db.out[0][2] and "/unsubscribe?" in db.out[0][2]


# ------------------------------------------------------------------ money
def test_a_refund_after_the_sale_comes_out_once_and_never_more_than_was_booked(db):
    sales_sync.record_sale(db, "Lamp", 40, 1, "ebay", sale_id="ebay-E1")
    for r in (10, 10, 25, 90):
        sales_sync.apply_refund(db, "ebay:ebay-E1", r, "ebay", "Lamp")
    assert db.one("SELECT ROUND(SUM(amount),2) s FROM ledger WHERE kind='revenue'")["s"] == 0
    sales_sync.apply_refund(db, "ebay:ebay-NOPE", 5, "ebay", "x")
    assert db.one("SELECT COUNT(*) c FROM ledger")["c"] == 4                    # sale, -10, -15, -15


def test_polar_refunds_are_taken_back_out(db, monkeypatch):
    o = {"id": "o1", "status": "paid", "net_amount": 1900, "refunded_amount": 0, "product": {"name": "Tool"}}
    monkeypatch.setattr(polar, "_call", lambda *a, **k: {"items": [dict(o)]})
    polar.sync_sales(db)
    o.update(status="refunded", refunded_amount=1900)
    polar.sync_sales(db); polar.sync_sales(db)
    assert db.one("SELECT ROUND(SUM(amount),2) s FROM ledger WHERE kind='revenue'")["s"] == 0


def test_the_same_commission_report_under_a_new_name_books_nothing(db):
    csv = "Product Title,Ad Fees\nLamp,3.10\nLamp,3.10\nMug,1.00\n"
    assert commissions.import_report(db, "amazon_associates", csv.encode(), "a.csv")["booked"] == 3
    assert commissions.import_report(db, "amazon_associates", csv.encode(), "b (1).csv")["booked"] == 0


def test_the_assistant_never_mixes_practice_money_into_real_profit(db, monkeypatch):
    db.book(0, "revenue", 5000, simulated=True)
    db.book(0, "revenue", 20, simulated=False)
    monkeypatch.setattr(agent, "get_db", lambda: db)
    monkeypatch.setattr(agent, "_engine", lambda: type("E", (), dict(cycle=1, paused=False, defensive=False, total_budget=lambda s: 0))())
    s = agent.t_status()
    assert s["real_revenue"] == 20 and s["practice_revenue"] == 5000 and "revenue" not in s


# ------------------------------------------------------------------ disclosures survive every rewrite and cut
def test_ad_disclosures_survive_the_rewrite_and_the_length_cut(monkeypatch):
    from midas import voice
    monkeypatch.setattr(voice, "public", lambda b, *a, **k: b.replace("#ad", "").strip())
    monkeypatch.setattr(config, "secret", lambda k, *a: "")
    cap = social_composio._caption({"title": "Great lamp " * 10, "body": "So bright, you will love it #ad", "channel": "x"}, "https://x.co/1", 120)
    assert "#ad" in cap and len(cap) <= 140
    import random
    p = {"id": 1, "name": "Lamp", "niche": "desk", "avenue": "affiliate", "price": 9}
    body = organic.write_content(p, "pinterest", random.Random(1), llm_fn=lambda q: {"title": "Nike", "body": "Nike lamp"})[1]   # refused text -> template
    assert "#ad" in body or "affiliate" in body.lower()


# ------------------------------------------------------------------ the server
@pytest.fixture
def srv(db, monkeypatch):
    monkeypatch.setattr(server, "_dashboard_password", lambda: PW)
    monkeypatch.setattr(server, "get_db", lambda: db)
    server._FAILS.clear()
    s = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler) if hasattr(server, "ThreadingHTTPServer") else __import__("http.server", fromlist=["x"]).ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}"
    s.shutdown()


def call(url, data=None, **h):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers={k.replace("_", "-"): v for k, v in h.items()}), timeout=10) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def test_ten_wrong_tries_by_someone_else_dont_lock_out_a_signed_in_owner(srv):
    ck = f"{server.SESSION_COOKIE}={server._session_token(PW)}"
    for _ in range(11):
        call(srv + "/api/hub/approvals", X_Midas_Key="wrong")
    assert call(srv + "/api/hub/approvals", Cookie=ck)[0] == 200
    assert call(srv + "/api/hub/approvals", X_Midas_Key=PW)[0] == 401              # guessing is still locked


def test_the_password_isnt_taken_from_an_api_address(srv):
    assert call(srv + "/api/hub/approvals?key=" + urllib.request.quote(PW))[0] == 401


def test_changes_need_a_json_request_and_bad_lengths_dont_crash(srv):
    ck = f"{server.SESSION_COOKIE}={server._session_token(PW)}"
    assert call(srv + "/api/hub/approvals", b'{"id":1,"action":"skip"}', Cookie=ck, Content_Type="text/plain")[0] == 415
    assert call(srv + "/api/hub/approvals", b'{"id":1,"action":"skip"}', Cookie=ck, Content_Type="application/json")[0] == 200
    import http.client
    c = http.client.HTTPConnection(srv[7:], timeout=5)
    c.putrequest("POST", "/hook/x"); c.putheader("Content-Length", "abc"); c.endheaders()
    assert c.getresponse().status in (400, 413)


def test_the_public_pages_confirm_and_unsubscribe_with_a_button(srv, db):
    code, body = call(srv + "/api/subscribe", json.dumps({"email": "ann@x.com", "consent": True}).encode(), Content_Type="application/json")
    assert code == 200 and not db.one("SELECT 1 FROM subscribers")
    t = link(db.out[0])
    assert call(srv + f"/confirm?t={t}")[0] == 200 and not db.one("SELECT 1 FROM subscribers")     # a mail scanner opening it does nothing
    assert call(srv + f"/confirm?t={t}", b"")[0] == 200 and db.one("SELECT 1 FROM subscribers")
    u = consent.unsubscribe_url(db, "ann@x.com").replace("https://m.example", srv)
    call(u, b"List-Unsubscribe=One-Click", Content_Type="application/x-www-form-urlencoded")
    assert consent.suppressed(db, "ann@x.com")
