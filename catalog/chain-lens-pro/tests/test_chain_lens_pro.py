import chain_lens_pro as p
from chain_lens_pro import Chain, decode_aggregate3, encode_aggregate3, handle, price_units

OWNER = "0x" + "11" * 20
USDC = p.TOKENS["base"]["USDC"]


def _w(n):
    return format(n, "064x")


def encode_results(results):
    """Encode (bool success, bytes returnData)[] like Multicall3 does."""
    heads, tails, off = [], [], 32 * len(results)
    for ok, data in results:
        pad = data + b"\x00" * ((-len(data)) % 32)
        t = _w(1 if ok else 0) + _w(64) + _w(len(data)) + pad.hex()
        heads.append(_w(off))
        tails.append(t)
        off += len(t) // 2
    return "0x" + _w(32) + _w(len(results)) + "".join(heads) + "".join(tails)


def decode_calls(data):
    d = bytes.fromhex(data[10:])
    def word(o):
        return int.from_bytes(d[o:o + 32], "big")
    n = word(32)
    out = []
    for i in range(n):
        t = 64 + word(64 + 32 * i)
        target = "0x" + d[t + 12:t + 32].hex()
        bo = t + word(t + 64)
        out.append((target, "0x" + d[bo + 32:bo + 32 + word(bo)].hex()))
    return out


def fake_rpc(balances, tamper=False, down=False):
    def rpc(method, params):
        if down:
            raise OSError("down")
        if method == "eth_blockNumber":
            return hex(100)
        if method == "eth_getBlockByNumber":
            return {"hash": "0x" + "ab" * 32}
        assert method == "eth_call" and params[1] == hex(100)  # every read pinned to the same block
        res = []
        for target, cd in decode_calls(params[0]["data"]):
            sel = cd[2:10]
            if sel == p.SEL["getEthBalance"]:
                res.append((True, int(2 * 10 ** 18).to_bytes(32, "big")))
            elif sel == p.SEL["balanceOf"]:
                v = balances.get(target, 0) + (1 if tamper else 0)
                res.append((True, v.to_bytes(32, "big")))
            elif sel == p.SEL["decimals"]:
                res.append((True, (6 if target == USDC else 18).to_bytes(32, "big")))
            elif sel == p.SEL["allowance"]:
                res.append((True, (2 ** 256 - 1).to_bytes(32, "big")))
            elif sel == p.SEL["ownerOf"]:
                res.append((True, bytes(12) + bytes.fromhex("22" * 20)))
            elif sel in (p.SEL["symbol"], p.SEL["name"]):
                s = b"USDC"
                res.append((True, _w(32).encode() and bytes.fromhex(_w(32) + _w(len(s))) + s + bytes(28)))
            elif sel == p.SEL["totalSupply"]:
                res.append((True, (10 ** 12).to_bytes(32, "big")))
            else:
                res.append((False, b""))
        return encode_results(res)
    rpc.url = "fake"
    return rpc


def sessions_factory(primary, secondary=None):
    return lambda c: Chain(c, rpcs=[primary] + ([secondary] if secondary else []))


def test_abi_roundtrip():
    calls = [(USDC, "0x" + p.SEL["decimals"]), (OWNER, "0x70a08231" + "00" * 32)]
    assert decode_calls("0x82ad56cb" + encode_aggregate3(calls)) == [(c[0].lower(), c[1]) for c in calls]
    enc = encode_results([(True, b"\x01" * 33), (False, b"")])
    assert decode_aggregate3(enc) == [(True, b"\x01" * 33), (False, b"")]


def test_portfolio_values_and_verification():
    rpc = fake_rpc({USDC: 1_500_000})
    r = handle({"op": "portfolio", "owner": OWNER, "chains": ["base"], "verify": True},
               sessions=sessions_factory(rpc, fake_rpc({USDC: 1_500_000})),
               fetch_prices=lambda keys: {k.lower(): (1.0 if USDC in k.lower() else 2000.0) for k in keys})
    ch = r["chains"][0]
    assert r["ok"] and ch["block"] == 100 and ch["block_hash"] and ch["verified"] is True
    syms = {h["symbol"]: h for h in ch["holdings"]}
    assert syms["USDC"]["amount"] == "1.5" and syms["ETH"]["amount"] == "2" and r["total_usd"] == 4001.5
    bad = handle({"op": "portfolio", "owner": OWNER, "verify": True},
                 sessions=sessions_factory(rpc, fake_rpc({USDC: 1_500_000}, tamper=True)), fetch_prices=lambda k: {})
    assert bad["chains"][0]["verified"] is False  # providers disagree: reported, never hidden


def test_failover_and_errors():
    r = handle({"op": "portfolio", "owner": OWNER}, sessions=sessions_factory(fake_rpc({}, down=True), fake_rpc({})),
               fetch_prices=lambda k: {})
    assert r["ok"] and r["chains"][0]["provider"] == 1
    down = handle({"op": "portfolio", "owner": OWNER},
                  sessions=sessions_factory(fake_rpc({}, down=True)), fetch_prices=lambda k: {})
    assert not down["ok"] and down["retryable"]
    assert handle({"op": "portfolio", "owner": "0x12"})["ok"] is False
    assert handle({"op": "nope"})["ok"] is False


def test_batch_mixed_reads_single_block():
    items = [{"op": "erc20_balance", "token": USDC, "owner": OWNER},
             {"op": "native_balance", "address": OWNER},
             {"op": "allowance", "token": USDC, "owner": OWNER, "spender": "0x" + "33" * 20},
             {"op": "nft_owner", "contract": "0x" + "44" * 20, "token_id": 7},
             {"op": "erc20_metadata", "token": USDC}]
    r = handle({"op": "batch", "items": items}, sessions=sessions_factory(fake_rpc({USDC: 42})),
               fetch_prices=lambda k: {})
    res = r["results"]
    assert r["ok"] and res[0]["balance"] == "0.000042" and res[1]["balance"] == "2" and res[2]["unlimited"]
    assert res[3]["owner"] == "0x" + "22" * 20 and res[4]["symbol"] == "USDC" and res[4]["decimals"] == 6
    assert handle({"op": "batch", "items": [{}] * 101})["ok"] is False


def test_metering():
    assert price_units({"op": "batch", "items": [{}] * 40}) == 40
    assert price_units({"op": "batch", "items": [{}] * 40, "verify": True}) == 80
    assert price_units({"op": "portfolio", "chains": ["base", "ethereum"]}) == 10
    assert price_units({"op": "token_info", "tokens": ["a"] * 3}) == 3
