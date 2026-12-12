from token_risk_scanner import IMPL_SLOT, LEGACY_IMPL_SLOT, handle

T = "0x" + "11" * 20


def abi_str(s):
    return "0x" + hex(32)[2:].rjust(64, "0") + hex(len(s))[2:].rjust(64, "0") + s.encode().hex().ljust(64, "0")


def rpc_for(code="0x" + "60" * 500, name="Good", supply=10**24, decimals=18, impl=0, owner=0, paused=0, extra="",
            legacy=0, impl_code=""):
    def rpc(method, params):
        if method == "eth_getCode":
            return code + extra if params[0] == T else "0x" + impl_code
        if method == "eth_getStorageAt":
            return hex(impl if params[1] == IMPL_SLOT else legacy if params[1] == LEGACY_IMPL_SLOT else 0)
        sel = params[0]["data"][2:10]
        return {"06fdde03": abi_str(name) if name else "0x", "95d89b41": abi_str("GD") if name else "0x",
                "313ce567": hex(decimals), "18160ddd": hex(supply),
                "8da5cb5b": "0x" + hex(owner)[2:].rjust(64, "0"), "5c975abb": hex(paused)}[sel]
    return rpc


def test_clean_token_low_risk():
    r = handle({"token": T}, rpc=rpc_for())
    assert r["ok"] and r["verdict"] == "low" and r["flags"] == [] and r["facts"]["name"] == "Good"


def test_eoa_is_high_risk():
    r = handle({"token": T}, rpc=rpc_for(code="0x"))
    assert r["verdict"] == "high" and r["flags"] == ["not_a_contract"]


def test_proxy_owner_paused_mint_blacklist():
    r = handle({"token": T}, rpc=rpc_for(impl=0xABC, owner=0xDEAD, paused=1, extra="40c10f19f9f92be4"))
    assert {"upgradeable_proxy", "owner_not_renounced", "paused", "owner_can_mint", "blacklist_function"} <= set(r["flags"])
    assert r["verdict"] == "high" and r["risk_score"] == 100


def test_metadata_problems():
    r = handle({"token": T}, rpc=rpc_for(name=None, supply=0, decimals=0))
    assert {"missing_metadata", "zero_supply", "odd_decimals"} <= set(r["flags"])


def test_validation_and_outage():
    assert not handle({"token": "nope"})["ok"]
    assert not handle("x")["ok"]
    assert "unsupported chain" in handle({"token": T, "chain": "mars"})["error"]

    def down(m, p):
        raise OSError("down")
    r = handle({"token": T}, rpc=down)
    assert not r["ok"] and r["retryable"]


def test_legacy_proxy_scans_implementation_code():
    r = handle({"token": T}, rpc=rpc_for(legacy=0xBEEF, impl_code="60" * 300 + "f9f92be4"))
    assert "upgradeable_proxy" in r["flags"] and "blacklist_function" in r["flags"]  # USDC-style
