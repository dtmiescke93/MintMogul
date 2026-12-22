"""chain-lens: one small, dependency-free JSON API for the on-chain reads agents pay for most:
ERC-20 balances and metadata, native balances, allowances, NFT ownership, contract detection,
transaction receipts (with decoded ERC-20 transfers) and chain head.

    from chain_lens import handle
    handle({"op": "erc20_balance", "chain": "base", "token": "0x8335...", "owner": "0xabc..."})

Every response states the chain and chain id. Reads only; never signs or sends transactions.
"""
from __future__ import annotations

import json
import os
import re
import urllib.request

__version__ = "1.0.0"

CHAINS = {
    "base": {"id": 8453, "rpc": "https://mainnet.base.org"},
    "base-sepolia": {"id": 84532, "rpc": "https://sepolia.base.org"},
    "ethereum": {"id": 1, "rpc": "https://ethereum-rpc.publicnode.com"},
    "arbitrum": {"id": 42161, "rpc": "https://arb1.arbitrum.io/rpc"},
    "optimism": {"id": 10, "rpc": "https://mainnet.optimism.io"},
    "polygon": {"id": 137, "rpc": "https://polygon-bor-rpc.publicnode.com"},
}
ADDR = re.compile(r"^0x[0-9a-fA-F]{40}$")
TXH = re.compile(r"^0x[0-9a-fA-F]{64}$")
TRANSFER = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
SEL = {"balanceOf": "70a08231", "decimals": "313ce567", "symbol": "95d89b41", "name": "06fdde03",
       "totalSupply": "18160ddd", "ownerOf": "6352211e", "allowance": "dd62ed3e"}


class ChainLensError(ValueError):
    pass


def rpc_for(chain: str):
    if chain not in CHAINS:
        raise ChainLensError(f"unsupported chain '{chain}'; supported: {sorted(CHAINS)}")
    url = os.environ.get(f"CHAIN_LENS_RPC_{chain.upper().replace('-', '_')}", CHAINS[chain]["rpc"])
    if not url.startswith("https://"):
        raise ChainLensError("RPC URL must be https")

    def call(method, params):
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json",  # noqa: S310
                                                              "User-Agent": "chain-lens/1.0"})
        with urllib.request.urlopen(req, timeout=15) as r:  # noqa: S310  # nosec B310 - https enforced above
            d = json.loads(r.read())
        if "error" in d:
            raise ChainLensError(f"rpc error: {d['error']}")
        return d.get("result")
    return call


def _addr(v, field):
    if not isinstance(v, str) or not ADDR.match(v):
        raise ChainLensError(f"'{field}' must be a 0x-prefixed 20-byte address")
    return v.lower()


def _pad(addr: str) -> str:
    return addr[2:].rjust(64, "0")


def _uint(hexv) -> int:
    return int(hexv or "0x0", 16) if hexv not in (None, "0x") else 0


def _decode_string(hexv: str) -> str | None:
    h = (hexv or "0x")[2:]
    if not h:
        return None
    try:
        if len(h) >= 128:
            off = int(h[:64], 16) * 2
            ln = int(h[off:off + 64], 16)
            return bytes.fromhex(h[off + 64:off + 64 + ln * 2]).decode("utf-8", "replace")
        return bytes.fromhex(h).rstrip(b"\x00").decode("utf-8", "replace")  # bytes32-style tokens
    except ValueError:
        return None


def _call(rpc, to, data, block="latest"):
    return rpc("eth_call", [{"to": to, "data": "0x" + data}, block])


def op_erc20_balance(rpc, req):
    token, owner = _addr(req.get("token"), "token"), _addr(req.get("owner"), "owner")
    raw = _uint(_call(rpc, token, SEL["balanceOf"] + _pad(owner)))
    dec_hex = _call(rpc, token, SEL["decimals"])
    dec = _uint(dec_hex) if dec_hex not in (None, "0x") else None
    out = {"token": token, "owner": owner, "balance_raw": str(raw), "decimals": dec}
    if dec is not None and dec <= 36:
        out["balance"] = str(raw / 10 ** dec) if dec else str(raw)
    return out


def op_erc20_metadata(rpc, req):
    token = _addr(req.get("token"), "token")
    dec_hex = _call(rpc, token, SEL["decimals"])
    return {"token": token, "name": _decode_string(_call(rpc, token, SEL["name"])),
            "symbol": _decode_string(_call(rpc, token, SEL["symbol"])),
            "decimals": _uint(dec_hex) if dec_hex not in (None, "0x") else None,
            "total_supply_raw": str(_uint(_call(rpc, token, SEL["totalSupply"])))}


def op_native_balance(rpc, req):
    owner = _addr(req.get("owner"), "owner")
    wei = _uint(rpc("eth_getBalance", [owner, "latest"]))
    return {"owner": owner, "balance_wei": str(wei), "balance": str(wei / 1e18)}


def op_allowance(rpc, req):
    token, owner, spender = (_addr(req.get(k), k) for k in ("token", "owner", "spender"))
    raw = _uint(_call(rpc, token, SEL["allowance"] + _pad(owner) + _pad(spender)))
    return {"token": token, "owner": owner, "spender": spender, "allowance_raw": str(raw),
            "unlimited": raw >= 2 ** 255}


def op_nft_owner(rpc, req):
    contract = _addr(req.get("contract"), "contract")
    try:
        tid = int(str(req.get("token_id")), 0)
    except ValueError as e:
        raise ChainLensError("'token_id' must be an integer") from e
    if tid < 0 or tid >= 2 ** 256:
        raise ChainLensError("'token_id' out of range")
    res = _call(rpc, contract, SEL["ownerOf"] + hex(tid)[2:].rjust(64, "0"))
    if not res or res == "0x":
        return {"contract": contract, "token_id": str(tid), "owner": None, "note": "token does not exist or not ERC-721"}
    return {"contract": contract, "token_id": str(tid), "owner": "0x" + res[-40:].lower()}


def op_is_contract(rpc, req):
    a = _addr(req.get("address"), "address")
    code = rpc("eth_getCode", [a, "latest"]) or "0x"
    return {"address": a, "is_contract": code not in ("0x", "0x0"), "bytecode_bytes": max(0, (len(code) - 2) // 2)}


def op_tx_receipt(rpc, req):
    h = req.get("tx_hash")
    if not isinstance(h, str) or not TXH.match(h):
        raise ChainLensError("'tx_hash' must be a 0x-prefixed 32-byte hash")
    r = rpc("eth_getTransactionReceipt", [h])
    if not r:
        return {"tx_hash": h.lower(), "found": False, "note": "not found or still pending"}
    transfers = []
    for log in r.get("logs") or []:
        t = [x.lower() for x in log.get("topics") or []]
        if len(t) == 3 and t[0] == TRANSFER:
            transfers.append({"token": log.get("address", "").lower(), "from": "0x" + t[1][-40:],
                              "to": "0x" + t[2][-40:], "amount_raw": str(_uint(log.get("data")))})
    head = _uint(rpc("eth_blockNumber", []))
    blk = _uint(r.get("blockNumber"))
    return {"tx_hash": h.lower(), "found": True, "success": _uint(r.get("status")) == 1, "block": blk,
            "confirmations": max(0, head - blk + 1), "from": r.get("from"), "to": r.get("to"),
            "gas_used": str(_uint(r.get("gasUsed"))), "erc20_transfers": transfers}


def op_block_number(rpc, req):
    return {"block": _uint(rpc("eth_blockNumber", []))}


OPS = {"erc20_balance": op_erc20_balance, "erc20_metadata": op_erc20_metadata, "native_balance": op_native_balance,
       "allowance": op_allowance, "nft_owner": op_nft_owner, "is_contract": op_is_contract,
       "tx_receipt": op_tx_receipt, "block_number": op_block_number}


def handle(request: dict, rpc=None) -> dict:
    """JSON API entrypoint. {"op": <one of OPS>, "chain": "base"|..., ...op fields}."""
    if not isinstance(request, dict):
        return {"ok": False, "error": "request must be a JSON object"}
    op = request.get("op")
    if op not in OPS:
        return {"ok": False, "error": f"'op' must be one of {sorted(OPS)}", "chains": sorted(CHAINS)}
    chain = str(request.get("chain", "base"))
    try:
        r = rpc or rpc_for(chain)
        data = OPS[op](r, request)
        return {"ok": True, "op": op, "chain": chain, "chain_id": CHAINS.get(chain, {}).get("id"), **data}
    except ChainLensError as e:
        return {"ok": False, "op": op, "error": str(e)}
    except Exception as e:  # network/RPC failure: explicit, retryable, never a fabricated value
        return {"ok": False, "op": op, "error": f"upstream_unavailable: {type(e).__name__}", "retryable": True}
