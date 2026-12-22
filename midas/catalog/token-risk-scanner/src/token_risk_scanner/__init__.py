"""token-risk-scanner: fast, explainable red-flag checks for an ERC-20 token contract, before an agent buys, swaps,
approves or accepts it as payment.

    from token_risk_scanner import handle
    handle({"token": "0x...", "chain": "base"})
    -> {"ok": true, "risk_score": 0-100, "verdict": "low|medium|high", "flags": [...], "facts": {...}}

Checks (all read-only RPC calls; nothing is signed or sent):
  not_a_contract, missing/odd ERC-20 metadata, zero supply, EIP-1967 upgradeable proxy, live owner (not renounced),
  currently paused, owner mint function present, blacklist function present, tiny bytecode.
It is a HEURISTIC screen, not a security audit: a low score is not a guarantee.
"""
from __future__ import annotations

import json
import os
import re
import urllib.request

__version__ = "1.0.0"
CHAINS = {"base": "https://mainnet.base.org", "base-sepolia": "https://sepolia.base.org",
          "ethereum": "https://ethereum-rpc.publicnode.com", "arbitrum": "https://arb1.arbitrum.io/rpc",
          "optimism": "https://mainnet.optimism.io", "polygon": "https://polygon-rpc.com"}
ADDR = re.compile(r"^0x[0-9a-fA-F]{40}$")
IMPL_SLOT = "0x360894a13ba1a3210667c828492db98dca3e2076cc3735a920a3ca505d382bbc"
ADMIN_SLOT = "0xb53127684a568b3173ae13b9f8a6016e243e63b6e8ee1178d6a717850b5d6103"
# Legacy OpenZeppelin/zos unstructured-storage slot keccak256("org.zeppelinos.proxy.implementation"), used by e.g. USDC
LEGACY_IMPL_SLOT = "0x7050c9e0f4ca769c69bd3a8ef740bc37934f8e2c036e5a723fd8ee048ed3f8c3"
SEL = {"name": "06fdde03", "symbol": "95d89b41", "decimals": "313ce567", "totalSupply": "18160ddd",
       "owner": "8da5cb5b", "paused": "5c975abb"}
CODE_SELECTORS = {"mint(address,uint256)": "40c10f19", "blacklist(address)": "f9f92be4",
                  "addToBlacklist(address)": "44337ea1", "setFee(uint256)": "69fe0e2d"}
WEIGHTS = {"not_a_contract": 90, "zero_supply": 40, "paused": 50, "missing_metadata": 20, "odd_decimals": 15,
           "upgradeable_proxy": 25, "owner_not_renounced": 10, "owner_can_mint": 20, "blacklist_function": 25,
           "fee_setter": 15, "tiny_bytecode": 10}


def rpc_for(chain: str):
    if chain not in CHAINS:
        raise ValueError(f"unsupported chain '{chain}'")
    url = os.environ.get(f"TOKEN_RISK_RPC_{chain.upper().replace('-', '_')}", CHAINS[chain])
    if not url.startswith("https://"):
        raise ValueError("RPC must be https")

    def call(method, params):
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json",  # noqa: S310
                                                              "User-Agent": "token-risk-scanner/1.0"})
        with urllib.request.urlopen(req, timeout=15) as r:  # noqa: S310  # nosec B310 - https enforced above
            d = json.loads(r.read())
        if "error" in d:
            raise ValueError(str(d["error"]))
        return d.get("result")
    return call


def _call(rpc, to, sel):
    try:
        return rpc("eth_call", [{"to": to, "data": "0x" + sel}, "latest"])
    except Exception:  # a reverting call is information (function absent), not a failure
        return None


def _uint(h):
    try:
        return int(h, 16) if h and h != "0x" else None
    except ValueError:
        return None


def _str(h):
    if not h or h == "0x":
        return None
    b = h[2:]
    try:
        if len(b) >= 128:
            off, = (int(b[:64], 16) * 2,)
            ln = int(b[off:off + 64], 16)
            return bytes.fromhex(b[off + 64:off + 64 + ln * 2]).decode("utf-8", "replace")
        return bytes.fromhex(b).rstrip(b"\x00").decode("utf-8", "replace") or None
    except ValueError:
        return None


def scan(token: str, chain: str = "base", rpc=None) -> dict:
    if not isinstance(token, str) or not ADDR.match(token):
        return {"ok": False, "error": "'token' must be a 0x-prefixed 20-byte address"}
    rpc = rpc or rpc_for(chain)
    t = token.lower()
    flags, facts = [], {}
    code = rpc("eth_getCode", [t, "latest"]) or "0x"
    facts["bytecode_bytes"] = max(0, (len(code) - 2) // 2)
    if facts["bytecode_bytes"] == 0:
        flags.append("not_a_contract")
        return _verdict(t, chain, flags, facts)
    name, symbol = _str(_call(rpc, t, SEL["name"])), _str(_call(rpc, t, SEL["symbol"]))
    decimals, supply = _uint(_call(rpc, t, SEL["decimals"])), _uint(_call(rpc, t, SEL["totalSupply"]))
    facts.update(name=name, symbol=symbol, decimals=decimals, total_supply_raw=str(supply) if supply is not None else None)
    if not (name and symbol and decimals is not None and supply is not None):
        flags.append("missing_metadata")
    if decimals is not None and (decimals == 0 or decimals > 18):
        flags.append("odd_decimals")
    if supply == 0:
        flags.append("zero_supply")
    impl = rpc("eth_getStorageAt", [t, IMPL_SLOT, "latest"]) or "0x0"
    if not _uint(impl):
        impl = rpc("eth_getStorageAt", [t, LEGACY_IMPL_SLOT, "latest"]) or "0x0"
    impl_code = ""
    if _uint(impl):
        flags.append("upgradeable_proxy")
        facts["implementation"] = "0x" + impl[-40:]
        admin = rpc("eth_getStorageAt", [t, ADMIN_SLOT, "latest"]) or "0x0"
        facts["proxy_admin"] = ("0x" + admin[-40:]) if _uint(admin) else None
        impl_code = (rpc("eth_getCode", [facts["implementation"], "latest"]) or "")  # privileged logic lives here
    owner = _call(rpc, t, SEL["owner"])
    if owner and _uint(owner):
        flags.append("owner_not_renounced")
        facts["owner"] = "0x" + owner[-40:]
    paused = _uint(_call(rpc, t, SEL["paused"]))
    facts["paused"] = bool(paused) if paused is not None else None
    if paused:
        flags.append("paused")
    low = (code + impl_code).lower()
    facts["functions_found"] = [sig for sig, s in CODE_SELECTORS.items() if s in low]
    if "mint(address,uint256)" in facts["functions_found"]:
        flags.append("owner_can_mint")
    if any("lacklist" in s for s in facts["functions_found"]):
        flags.append("blacklist_function")
    if "setFee(uint256)" in facts["functions_found"]:
        flags.append("fee_setter")
    if facts["bytecode_bytes"] < 200 and "upgradeable_proxy" not in flags:
        flags.append("tiny_bytecode")
    return _verdict(t, chain, flags, facts)


MEANING = {
    "not_a_contract": "no contract code at this address (a wallet or a wrong address)",
    "zero_supply": "total supply is zero", "paused": "transfers are paused right now",
    "missing_metadata": "name/symbol/decimals/totalSupply not all readable", "odd_decimals": "decimals is 0 or above 18",
    "upgradeable_proxy": "whoever controls the proxy admin can replace the token's code",
    "owner_not_renounced": "an owner address still holds privileges",
    "owner_can_mint": "a privileged mint function exists (supply can grow)",
    "blacklist_function": "a privileged account can block addresses from transferring",
    "fee_setter": "a privileged account can change transfer fees", "tiny_bytecode": "unusually small contract",
}


def _verdict(token, chain, flags, facts):
    score = min(100, sum(WEIGHTS[f] for f in flags))
    verdict = "high" if score >= 50 else "medium" if score >= 20 else "low"
    return {"ok": True, "token": token, "chain": chain, "risk_score": score, "verdict": verdict, "flags": flags,
            "explanations": {f: MEANING[f] for f in flags}, "facts": facts,
            "disclaimer": "Heuristic screen, not a security audit. The score measures privileged control and red flags, "
                          "not fraud: regulated stablecoins score high on control by design."}


def handle(request: dict, rpc=None) -> dict:
    """JSON API entrypoint: {"token": "0x...", "chain"?: "base"}."""
    if not isinstance(request, dict):
        return {"ok": False, "error": "request must be a JSON object"}
    try:
        return scan(request.get("token"), str(request.get("chain", "base")), rpc=rpc)
    except ValueError as e:
        return {"ok": False, "error": str(e)}
    except Exception as e:
        return {"ok": False, "error": f"upstream_unavailable: {type(e).__name__}", "retryable": True}
