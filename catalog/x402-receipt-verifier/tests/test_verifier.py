import threading

from x402_receipt_verifier import TRANSFER_TOPIC, ReplayGuard, handle, verify_payment

PAY_TO = "0x" + "ab" * 20
PAYER = "0x" + "cd" * 20
USDC = "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913"
TX = "0x" + "11" * 32


def pad(a):
    return "0x" + "0" * 24 + a[2:]


def fake_rpc(amount=50_000, status="0x1", block=100, head=105, token=USDC, to=PAY_TO, missing=False):
    def rpc(method, params):
        if method == "eth_getTransactionReceipt":
            if missing:
                return None
            return {"status": status, "blockNumber": hex(block), "logs": [
                {"address": token, "topics": [TRANSFER_TOPIC, pad(PAYER), pad(to)], "data": hex(amount)}]}
        if method == "eth_blockNumber":
            return hex(head)
        raise AssertionError(method)
    return rpc


def test_valid_payment():
    v = verify_payment(TX, PAY_TO, 50_000, rpc=fake_rpc())
    assert v.ok and v.amount_atomic == 50_000 and v.payers == (PAYER,) and v.confirmations == 6


def test_underpaid():
    v = verify_payment(TX, PAY_TO, 50_001, rpc=fake_rpc())
    assert not v.ok and "underpaid" in v.reason


def test_wrong_recipient():
    v = verify_payment(TX, PAY_TO, 1, rpc=fake_rpc(to="0x" + "ee" * 20))
    assert not v.ok and "no matching" in v.reason


def test_wrong_token_is_rejected():
    v = verify_payment(TX, PAY_TO, 1, rpc=fake_rpc(token="0x" + "99" * 20))
    assert not v.ok


def test_reverted():
    assert verify_payment(TX, PAY_TO, 1, rpc=fake_rpc(status="0x0")).reason == "transaction reverted"


def test_pending():
    assert not verify_payment(TX, PAY_TO, 1, rpc=fake_rpc(missing=True)).ok


def test_confirmations():
    v = verify_payment(TX, PAY_TO, 1, min_confirmations=10, rpc=fake_rpc())
    assert not v.ok and "confirmations" in v.reason


def test_invalid_inputs():
    assert verify_payment("0x123", PAY_TO, 1, rpc=fake_rpc()).reason == "invalid transaction hash"
    assert verify_payment(TX, "nope", 1, rpc=fake_rpc()).reason == "invalid pay_to address"
    assert not verify_payment(TX, PAY_TO, 0, rpc=fake_rpc()).ok


def test_rpc_error_is_not_a_verdict():
    def boom(m, p):
        raise OSError("down")
    v = verify_payment(TX, PAY_TO, 1, rpc=boom)
    assert not v.ok and v.reason.startswith("rpc_error")


def test_replay_guard():
    g = ReplayGuard()
    assert g.claim("eip155:8453", TX, "order-1")
    assert g.claim("eip155:8453", TX.upper().replace("0X", "0x"), "order-1")  # idempotent
    assert not g.claim("eip155:8453", TX, "order-2")
    assert g.owner("eip155:8453", TX) == "order-1"


def test_replay_guard_concurrent():
    g = ReplayGuard()
    wins = []
    threads = [threading.Thread(target=lambda i=i: wins.append(g.claim("n", TX, f"o{i}"))) for i in range(20)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sum(wins) == 1


def test_handle_api():
    r = handle({"tx_hash": TX, "pay_to": PAY_TO, "min_amount_atomic": 10}, rpc=fake_rpc())
    assert r["ok"] is True
    assert handle({"min_amount_atomic": "x"})["ok"] is False
