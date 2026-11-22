import pytest

from mintmogul.cli import paper_transaction
from mintmogul.commerce import CommerceError
from mintmogul.guard import PermissionDenied
from mintmogul.payments import EvmUsdcPayments, X402Facilitator


def _product(co, slug="x402-receipt-verifier"):
    return co.db.one("SELECT * FROM products WHERE slug=? AND status='validated' ORDER BY id DESC LIMIT 1", (slug,))


def _paper_order(co, ref="r1", price=None):
    p = _product(co)
    return p, co.commerce.create_order(p["id"], "buyerA", "paper", ref, price or p["price_usd"], simulated=True)


def test_end_to_end_paper_transaction_is_labelled_simulated(built):
    r = paper_transaction(built, "x402-receipt-verifier")
    assert r["SIMULATED"] is True and r["payment"] == "verified" and r["delivery"] == "delivered"
    assert r["duplicate_webhook"] == "already_paid" and r["download_token_valid"]
    from mintmogul.analytics import finance
    f = finance(built.db)
    assert f["real"]["verified_revenue"] == 0 and f["simulated"]["verified_revenue"] > 0
    assert built.db.integrity_check()["ok"]


def test_duplicate_order_requests_idempotent(built):
    p = _product(built)
    a = built.commerce.create_order(p["id"], "b", "paper", "same-ref", p["price_usd"], True)
    b = built.commerce.create_order(p["id"], "b", "paper", "same-ref", p["price_usd"], True)
    assert a["id"] == b["id"] and built.db.one("SELECT COUNT(*) FROM orders")[0] == 1


def test_fake_payment_notification_rejected(built):
    p, o = _paper_order(built)
    forged = {"order_key": o["order_key"], "amount": p["price_usd"], "payer": "x", "tx": "paper_fake", "sig": "00" * 32}
    assert built.commerce.process_payment(o["order_key"], built.paper, forged)["status"] == "failed"
    with pytest.raises(CommerceError):
        built.commerce.deliver(o["order_key"])  # never deliver before verified payment


def test_underpaid_and_wrong_order_receipts(built):
    p, o = _paper_order(built, "r1")
    _, o2 = _paper_order(built, "r2")
    low = built.paper.issue_receipt(o["order_key"], p["price_usd"] / 2, "x")
    assert built.commerce.process_payment(o["order_key"], built.paper, low)["status"] == "failed"
    other = built.paper.issue_receipt(o2["order_key"], p["price_usd"], "x")
    assert built.commerce.process_payment(o["order_key"], built.paper, other)["status"] == "failed"


def test_replay_attack_rejected(built):
    p, o1 = _paper_order(built, "r1")
    rec = built.paper.issue_receipt(o1["order_key"], p["price_usd"], "x")
    assert built.commerce.process_payment(o1["order_key"], built.paper, rec)["status"] == "verified"
    # same on-chain tx presented for a second order
    rpc_calls = []

    def rpc(m, params):
        rpc_calls.append(m)
        from x402_receipt_verifier import TRANSFER_TOPIC
        if m == "eth_blockNumber":
            return hex(100)
        return {"status": "0x1", "blockNumber": hex(90), "logs": [{
            "address": "0x036cbd53842c5426634e7929541ec2318f3dcf7e",
            "topics": [TRANSFER_TOPIC, "0x" + "0" * 24 + "cd" * 20, "0x" + "0" * 24 + "ab" * 20],
            "data": hex(10_000_000)}]}
    evm = EvmUsdcPayments("eip155:84532", "0x" + "ab" * 20, "", rpc=rpc)
    l1 = built.commerce.create_order(p["id"], "b", "x402_storefront", "live1", p["price_usd"], simulated=False)
    l2 = built.commerce.create_order(p["id"], "b", "x402_storefront", "live2", p["price_usd"], simulated=False)
    tx = {"tx_hash": "0x" + "77" * 32}
    assert built.commerce.process_payment(l1["order_key"], evm, tx)["status"] == "verified"
    r = built.commerce.process_payment(l2["order_key"], evm, tx)
    assert r["status"] == "rejected" and "replay" in r["reason"]


def test_simulated_live_mismatch(built):
    p, o = _paper_order(built)
    evm = EvmUsdcPayments("eip155:84532", "0x" + "ab" * 20, "", rpc=lambda m, a: None)
    assert built.commerce.process_payment(o["order_key"], evm, {"tx_hash": "0x" + "1" * 64})["status"] == "rejected"


def test_failed_and_pending_payments(built):
    p = _product(built)
    o = built.commerce.create_order(p["id"], "b", "x402_storefront", "pend", p["price_usd"], simulated=False)
    evm = EvmUsdcPayments("eip155:84532", "0x" + "ab" * 20, "", rpc=lambda m, a: None)  # tx not found
    assert built.commerce.process_payment(o["order_key"], evm, {"tx_hash": "0x" + "2" * 64})["status"] == "pending"
    assert built.db.one("SELECT status FROM orders WHERE id=?", (o["id"],))[0] == "payment_pending"


def test_delivery_failure_and_retry(built):
    p, o = _paper_order(built)
    built.commerce.process_payment(o["order_key"], built.paper, built.paper.issue_receipt(o["order_key"], p["price_usd"], "x"))

    def broken_channel(**kw):
        raise ConnectionError("buyer endpoint down")
    r = built.commerce.deliver(o["order_key"], channel=broken_channel)
    assert r["status"] == "failed_retryable"
    out = built.commerce.retry_failed_deliveries()
    assert out and out[0]["status"] == "delivered"
    assert built.commerce.deliver(o["order_key"])["status"] == "already_delivered"  # no duplicate fulfillment
    assert built.db.one("SELECT COUNT(*) FROM deliveries")[0] == 1


def test_crash_recovery_paid_not_delivered(built):
    from mintmogul.agents import CEO
    p, o = _paper_order(built)
    built.commerce.process_payment(o["order_key"], built.paper, built.paper.issue_receipt(o["order_key"], p["price_usd"], "x"))
    built.db.x("INSERT INTO runs (job, started_at, status) VALUES ('cycle', '2026-01-01', 'running')")  # killed run
    s = CEO(built).run_cycle(["recover", "fulfill"])
    assert s["recover"]["crashed_runs_recovered"] == 1
    assert built.db.one("SELECT status FROM orders WHERE id=?", (o["id"],))[0] == "delivered"


def test_tampered_package_not_delivered(built):
    p, o = _paper_order(built)
    built.commerce.process_payment(o["order_key"], built.paper, built.paper.issue_receipt(o["order_key"], p["price_usd"], "x"))
    with open(p["package_path"], "ab") as f:
        f.write(b"tamper")
    assert built.commerce.deliver(o["order_key"])["status"] == "failed_retryable"


def test_download_token_security(built):
    r = paper_transaction(built, "json-repair-guard")
    assert r["download_token_valid"]
    assert built.commerce.check_token("1.abc.9999999999.deadbeef") is None
    assert built.commerce.check_token("garbage") is None


def test_refunds_require_owner_approval(built):
    p, o = _paper_order(built)
    built.commerce.process_payment(o["order_key"], built.paper, built.paper.issue_receipt(o["order_key"], p["price_usd"], "x"))
    ref = built.commerce.request_refund(o["order_key"], "did not work for me")
    assert ref["status"] == "pending_approval"
    with pytest.raises(PermissionDenied):
        built.commerce.decide_refund(ref["id"], True, "sales")
    ok = built.commerce.decide_refund(ref["id"], True, "owner")
    assert ok["status"] == "approved"
    built.commerce.record_refund_executed(ref["id"], "manual-tx", "owner")
    from mintmogul.analytics import finance
    assert finance(built.db)["simulated"]["refunds"] == p["price_usd"]


def test_financial_calculations(built):
    for _ in range(2):
        paper_transaction(built, "x402-receipt-verifier")
    from mintmogul.analytics import finance
    f = finance(built.db)["simulated"]
    price = _product(built)["price_usd"]
    assert f["verified_revenue"] == pytest.approx(2 * price)
    assert f["net_profit"] == pytest.approx(2 * price - f["delivery_costs"] - f["marketplace_fees"])
    assert f["repeat_customers"] == 1


def test_x402_facilitator_flow(built):
    p = _product(built)
    pay_to = "0x" + "ab" * 20

    class H:
        def post_json(self, url, source, body):
            if url.endswith("/verify"):
                return {"isValid": True}
            return {"success": True, "transaction": "0x" + "88" * 32, "payer": "0x" + "cd" * 20}
    x = X402Facilitator(H(), "https://fac.example", "eip155:84532", pay_to, evm=None)
    o = built.commerce.create_order(p["id"], "b", "x402_storefront", "x1", p["price_usd"], simulated=False)
    req = x.requirements(p["price_usd"], "https://me/buy", "d")
    r = built.commerce.process_payment(o["order_key"], x, {"payment_payload": {"x402Version": 2}, "requirements": req})
    assert r["status"] == "verified"
    # requirements altered to pay someone else -> rejected before contacting facilitator
    bad = dict(req, payTo="0x" + "ee" * 20)
    o2 = built.commerce.create_order(p["id"], "b", "x402_storefront", "x2", p["price_usd"], simulated=False)
    assert built.commerce.process_payment(o2["order_key"], x, {"payment_payload": {}, "requirements": bad})["status"] == "failed"
