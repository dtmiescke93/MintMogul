import base64
import json

import pytest

from mintmogul.cdp_auth import CDP_FACILITATOR, auth_headers, generate_jwt
from mintmogul.factory.builders import python_package as pp
from mintmogul.payments import X402Facilitator

from .test_autobuild import GOOD_PRODUCT
from .test_directories_brain_collab import FakeOllama

crypto = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.ed25519")


def _key():
    k = crypto.Ed25519PrivateKey.generate()
    from cryptography.hazmat.primitives import serialization as s
    seed = k.private_bytes(s.Encoding.Raw, s.PrivateFormat.Raw, s.NoEncryption())
    pub = k.public_key().public_bytes(s.Encoding.Raw, s.PublicFormat.Raw)
    return k.public_key(), base64.b64encode(seed + pub).decode()


def _part(p):
    return json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)))


def test_cdp_jwt_matches_spec_and_verifies():
    pub, secret = _key()
    tok = generate_jwt("organizations/x/apiKeys/y", secret, "post", CDP_FACILITATOR + "/settle", now=1000)
    h, c, sig = tok.split(".")
    hdr, claims = _part(h), _part(c)
    assert hdr["alg"] == "EdDSA" and hdr["typ"] == "JWT" and hdr["kid"] == "organizations/x/apiKeys/y" and len(hdr["nonce"]) == 32
    assert claims == {"sub": "organizations/x/apiKeys/y", "iss": "cdp", "aud": ["cdp_service"], "nbf": 1000,
                      "exp": 1120, "uri": "POST api.cdp.coinbase.com/platform/v2/x402/settle"}
    pub.verify(base64.urlsafe_b64decode(sig + "=" * (-len(sig) % 4)), f"{h}.{c}".encode())  # raises if invalid
    with pytest.raises(ValueError):
        generate_jwt("k", base64.b64encode(b"short").decode(), "POST", CDP_FACILITATOR)


def test_facilitator_sends_cdp_auth_only_to_cdp():
    _, secret = _key()

    class S:
        cdp_api_key_id, cdp_api_key_secret = "kid", secret
    assert auth_headers(S, "POST", "https://x402.org/facilitator/verify") == {}
    assert auth_headers(S, "POST", CDP_FACILITATOR + "/verify")["Authorization"].startswith("Bearer ")
    seen = []

    class H:
        def post_json(self, url, source, body, headers=None):
            seen.append((url, headers))
            return {"isValid": True} if url.endswith("/verify") else {"success": True, "transaction": "0x" + "1" * 64}
    x = X402Facilitator(H(), CDP_FACILITATOR, "eip155:8453", "0x" + "ab" * 20, settings=S)
    req = x.requirements(0.01, "https://mm.example/api/x", "d")
    r = x.verify({"amount_due": 0.01, "order_key": "k"}, {"payment_payload": {"x402Version": 2}, "requirements": req})
    assert r.status == "verified" and [u.rsplit("/", 1)[1] for u, _ in seen] == ["verify", "settle"]
    assert all(h["Authorization"].startswith("Bearer ") for _, h in seen)


@pytest.mark.skipif(not pp.sandbox_prefix(), reason="host has no network sandbox")
def test_free_builder_builds_at_zero_cost(make_company):
    import re

    from mintmogul.autobuild import LlmBuilder
    from mintmogul.brain import Brain
    from mintmogul.config import Policy
    co = make_company({"llm_builder": True})  # zero_spend_mode stays ON
    p = co.settings.data_dir.parent / "policy.toml"
    p.write_text(re.sub(r'brain_provider = "none"', 'brain_provider = "ollama"', p.read_text()))
    co.policy = Policy.load(p)
    co.brain = Brain(co, http=FakeOllama("Here you go:\n" + json.dumps(GOOD_PRODUCT)))
    b = LlmBuilder(co)
    assert b.enabled() == (True, "ok")
    r = b.build_for("Agents keep getting unit conversions wrong")
    assert r["status"] == "needs_owner_review" and r["cost_usd"] == 0.0, r
    assert co.db.one("SELECT COUNT(*) FROM spend")[0] == 0  # the free path never spends


def test_free_builder_off_without_free_brain(make_company):
    from mintmogul.autobuild import LlmBuilder
    co = make_company({"llm_builder": True})
    ok, why = LlmBuilder(co).enabled()
    assert not ok and "brain_provider" in why
