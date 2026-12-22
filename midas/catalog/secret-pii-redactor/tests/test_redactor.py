from secret_pii_redactor import handle, redact

# Built by concatenation so no real-looking credential appears in source.
AWS = "AKIA" + "Q" * 16
GH = "ghp" + "_" + "a1" * 18
HEXKEY = "0x" + "4c0883a69102937d6231471b5dbb6204fe512961708279f2e3c8a5f2e3c8a5f2"[:64]
SEED = " ".join(["abandon"] * 11 + ["about"])


def test_secrets_redacted():
    r = redact(f"key={AWS} token {GH} pk {HEXKEY} seed: {SEED}")
    assert r["contains_secrets"] and AWS not in r["text"] and GH not in r["text"] and HEXKEY not in r["text"]
    assert "abandon" not in r["text"]
    assert {"aws_access_key", "github_token", "evm_private_key", "seed_phrase"} <= set(r["findings"])


def test_pii_with_validation():
    r = redact("mail a.b@example.com card 4111 1111 1111 1111 not-card 1234 5678 9012 3456 ip 10.0.0.1 "
               "iban GB82 WEST 1234 5698 7654 32")
    assert "a.b@example.com" not in r["text"] and "4111 1111 1111 1111" not in r["text"]
    assert r["findings"]["credit_card"] == 1 and r["findings"]["iban"] == 1 and r["findings"]["ipv4"] == 1


def test_clean_text_and_api():
    assert redact("nothing to see here")["safe_to_share"]
    assert handle({"text": 5})["ok"] is False
    out = handle({"text": f"x {AWS}", "kinds": ["email"]})
    assert out["safe_to_share"]  # only scanned for emails
    assert "Q" * 16 not in handle({"text": AWS})["text"]
