from chain_lens import TRANSFER, handle

TOKEN = "0x" + "11" * 20
OWNER = "0x" + "22" * 20
SPENDER = "0x" + "33" * 20


def abi_string(s):
    b = s.encode().hex()
    return "0x" + hex(32)[2:].rjust(64, "0") + hex(len(s))[2:].rjust(64, "0") + b.ljust(64, "0")


def fake_rpc(calls=None):
    def rpc(method, params):
        if calls is not None:
            calls.append(method)
        if method == "eth_call":
            data = params[0]["data"][2:]
            sel = data[:8]
            return {"70a08231": hex(1_500_000), "313ce567": hex(6), "95d89b41": abi_string("USDC"),
                    "06fdde03": abi_string("USD Coin"), "18160ddd": hex(10 ** 12),
                    "dd62ed3e": hex(2 ** 256 - 1),
                    "6352211e": "0x" + "0" * 24 + "44" * 20 if data[8:].lstrip("0") == "7" else "0x"}[sel]
        if method == "eth_getBalance":
            return hex(2 * 10 ** 18)
        if method == "eth_getCode":
            return "0x6080" if params[0] == TOKEN else "0x"
        if method == "eth_blockNumber":
            return hex(110)
        if method == "eth_getTransactionReceipt":
            return {"status": "0x1", "blockNumber": hex(100), "from": OWNER, "to": TOKEN, "gasUsed": hex(50000),
                    "logs": [{"address": TOKEN, "topics": [TRANSFER, "0x" + "0" * 24 + "22" * 20,
                                                           "0x" + "0" * 24 + "55" * 20], "data": hex(42)}]}
        raise AssertionError(method)
    return rpc


def test_erc20_balance():
    r = handle({"op": "erc20_balance", "token": TOKEN, "owner": OWNER}, rpc=fake_rpc())
    assert r["ok"] and r["balance_raw"] == "1500000" and r["decimals"] == 6 and r["balance"] == "1.5"


def test_metadata_decodes_strings():
    r = handle({"op": "erc20_metadata", "token": TOKEN}, rpc=fake_rpc())
    assert r["name"] == "USD Coin" and r["symbol"] == "USDC" and r["total_supply_raw"] == str(10 ** 12)


def test_native_allowance_contract():
    assert handle({"op": "native_balance", "owner": OWNER}, rpc=fake_rpc())["balance"] == "2.0"
    assert handle({"op": "allowance", "token": TOKEN, "owner": OWNER, "spender": SPENDER}, rpc=fake_rpc())["unlimited"]
    assert handle({"op": "is_contract", "address": TOKEN}, rpc=fake_rpc())["is_contract"]
    assert not handle({"op": "is_contract", "address": OWNER}, rpc=fake_rpc())["is_contract"]


def test_nft_owner():
    assert handle({"op": "nft_owner", "contract": TOKEN, "token_id": 7}, rpc=fake_rpc())["owner"] == "0x" + "44" * 20
    assert handle({"op": "nft_owner", "contract": TOKEN, "token_id": 8}, rpc=fake_rpc())["owner"] is None
    assert not handle({"op": "nft_owner", "contract": TOKEN, "token_id": "abc"}, rpc=fake_rpc())["ok"]


def test_receipt_decodes_transfers():
    r = handle({"op": "tx_receipt", "tx_hash": "0x" + "ab" * 32}, rpc=fake_rpc())
    assert r["success"] and r["confirmations"] == 11 and r["erc20_transfers"][0]["amount_raw"] == "42"


def test_validation_and_errors():
    assert not handle({"op": "nope"})["ok"]
    assert not handle({"op": "erc20_balance", "token": "x", "owner": OWNER}, rpc=fake_rpc())["ok"]
    assert "unsupported chain" in handle({"op": "block_number", "chain": "mars"})["error"]
    assert not handle("not a dict")["ok"]

    def down(m, p):
        raise OSError("down")
    r = handle({"op": "block_number"}, rpc=down)
    assert not r["ok"] and r["retryable"]
