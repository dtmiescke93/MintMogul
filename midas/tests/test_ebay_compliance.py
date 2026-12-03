import hashlib

from midas import ebay_compliance as ec
from midas.db import DB


def test_challenge_matches_ebay_formula(monkeypatch):
    vals = {"EBAY_VERIFICATION_TOKEN": "tok_" + "a" * 32, "PUBLIC_URL": "https://mintmogul.fly.dev/"}
    monkeypatch.setattr(ec.config, "secret", lambda k: vals.get(k))
    want = hashlib.sha256(("abc123" + vals["EBAY_VERIFICATION_TOKEN"] +
                           "https://mintmogul.fly.dev/ebay/account-deletion").encode()).hexdigest()
    assert ec.challenge("abc123") == want
    monkeypatch.setattr(ec.config, "secret", lambda k: None)
    assert ec.challenge("abc123") is None


def test_notification_erases_and_logs_only_a_hash(tmp_path):
    db = DB(tmp_path / "e.db", quiet=True)
    db.x("CREATE TABLE voice (id INTEGER PRIMARY KEY, ref TEXT)")
    db.x("INSERT INTO voice(ref) VALUES ('ebay:buyer42:1'), ('etsy:x')")
    out = ec.handle(db, {"notification": {"data": {"username": "buyer42", "userId": "u-9"}}})
    assert out["erased"] == 1 and db.one("SELECT COUNT(*) c FROM voice")["c"] == 1
    assert "buyer42" not in str(db.get_setting("ebay_deletions"))
    assert ec.handle(db, {"junk": 1}) == {"erased": 0}
