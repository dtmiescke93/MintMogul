from midas import re_global as G
from midas.db import DB


def test_global_rules_leads_and_flow(tmp_path, monkeypatch):
    db = DB(tmp_path / "g.db", quiet=True)
    monkeypatch.setattr(G, "_ask", lambda p, d: d)                     # no AI: templates
    db.set_setting("reg_fx", {"ts": 9e12, "rates": {"EUR": 1.0, "USD": 1.1, "CAD": 1.5}})
    assert G.rules(db, "GB")["mode"] == "blocked" and not G.rules(db, "AU")["earns"]
    assert G.rules(db, "DE")["earns"] and G.rules(db, "CA-AB")["mode"] == "assign"
    assert G.rules(db, "ZZ")["mode"] == "verify"
    de = G.add_lead(db, "DE", "Hauptstr 1, Berlin", 400000, "", "portal", url="https://x/1")
    G.add_lead(db, "ES", "Calle 2", 300000, "s@x.es", "form", consent=True)
    G.add_lead(db, "GB", "1 High St", 300000, "", "portal")
    assert G.add_lead(db, "DE", "Hauptstr 1, Berlin", 1) is None        # no duplicates
    out = G.work(db)
    leads = {l["country"]: l for l in G._leads(db)}
    assert out["drafted"] == 2 and leads["GB"]["status"] == "skipped"
    assert leads["DE"]["status"] == "owner_tap" and "Empfehlungsprovision" in leads["DE"]["message"]["body"]
    assert leads["ES"]["status"] == "queued" and "STOP" in leads["ES"]["message"]["body"]
    assert 0 < leads["DE"]["payout"]["usd"] < 2000
    G.reply(db, leads["ES"]["id"], "STOP")
    assert G._leads(db)[1]["status"] == "opted_out"
    G.reply(db, de["id"], "ja gerne", interested=True)
    lead = G.agreement_signed(db, de["id"], "Engel & Völkers")
    assert lead["status"] == "agreement_signed" and "referral fee" in lead["intro"]["body"]
    assert G.rules(db, "FR")["mode"] == "careful" and G.confirm(db, "FR", "tipster")["earns"]


def test_hands_off_mode_is_default_no_calls_no_paper(tmp_path):
    from midas import re_desk
    db = DB(tmp_path / "h.db", quiet=True)
    assert re_desk.hands_off(db) and re_desk._cfg(db)["phone"] == ""
    item = re_desk.queue(db, {"id": "d1"}, "123 Main St, Town", "mail", "Offer", "body", [], "offer")
    re_desk.send(db, item["id"])
    out = [i for i in (db.get_setting("re_outbox") or []) if i["id"] == item["id"]][0]
    assert out["status"] == "skipped" and not any("mail" in str(t).lower() for t in (db.get_setting("_human_tasks") or []))
    db.set_setting("re_hands_off", False)
    assert not re_desk.hands_off(db)
