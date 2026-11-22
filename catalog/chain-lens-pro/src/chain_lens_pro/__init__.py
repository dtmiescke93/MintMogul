"""Chain Lens Pro: the on-chain read API built for agents that move money.

  * portfolio   native + major tokens across up to 5 chains in one call, with USD values and a total
  * batch       up to 100 reads (balances, allowances, metadata, NFT owners, native) in ONE call, executed as a
                single Multicall3 request per chain
  * token_info  metadata, supply and USD price for up to 25 tokens
  * every read in a call is pinned to ONE block (number + hash returned), so results are mutually consistent
  * verify=true cross-checks the same block on a second, independent RPC provider and returns "verified"
  * automatic failover across independent public RPC providers per chain

Read-only: never signs or sends transactions. Upstream failures are reported as retryable, never guessed.
"""
from __future__ import annotations

import json
import os
import re
import urllib.request

__version__ = "1.0.0"

CHAINS = {
    "base": {"id": 8453, "rpcs": ["https://mainnet.base.org", "https://base-rpc.publicnode.com"], "llama": "base",
             "native": "ETH", "wrapped": "0x4200000000000000000000000000000000000006"},
    "ethereum": {"id": 1, "rpcs": ["https://ethereum-rpc.publicnode.com", "https://cloudflare-eth.com"],
                 "llama": "ethereum", "native": "ETH", "wrapped": "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2"},
    "arbitrum": {"id": 42161, "rpcs": ["https://arb1.arbitrum.io/rpc", "https://arbitrum-one-rpc.publicnode.com"],
                 "llama": "arbitrum", "native": "ETH", "wrapped": "0x82af49447d8a07e3bd95bd0d56f35241523fbab1"},
    "optimism": {"id": 10, "rpcs": ["https://mainnet.optimism.io", "https://optimism-rpc.publicnode.com"],
                 "llama": "optimism", "native": "ETH", "wrapped": "0x4200000000000000000000000000000000000006"},
    "polygon": {"id": 137, "rpcs": ["https://polygon-bor-rpc.publicnode.com"], "llama": "polygon", "native": "POL",
                "wrapped": "0x0d500b1d8e8ef31e21c99d1db9a6444d3adf1270"},
}
# Major tokens per chain (addresses verified on-chain via symbol()/decimals() when this release was built)
TOKENS = {
    "base": {"USDC": "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913", "WETH": "0x4200000000000000000000000000000000000006",
             "cbBTC": "0xcbb7c0000ab88b473b1f5afd9ef808440eed33bf", "DAI": "0x50c5725949a6f0c72e6c4a641f24049a917db0cb",
             "USDbC": "0xd9aaec86b65d86f6a7b5b1b0c42ffa531710b6ca", "AERO": "0x940181a94a35a4569e4529a3cdfb74e38fd98631",
             "cbETH": "0x2ae3f1ec7f1f5012cfeab0185bfc7aa3cf0dec22", "EURC": "0x60a3e35cc302bfa44cb288bc5a4f316fdb1adb42"},
    "ethereum": {"USDC": "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48", "USDT": "0xdac17f958d2ee523a2206206994597c13d831ec7",
                 "WETH": "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2", "DAI": "0x6b175474e89094c44da98b954eedeac495271d0f",
                 "WBTC": "0x2260fac5e5542a773aa44fbcfedf7c193bc2c599", "LINK": "0x514910771af9ca656af840dff83e8264ecf986ca",
                 "UNI": "0x1f9840a85d5af5bf1d1762f925bdaddc4201f984", "cbBTC": "0xcbb7c0000ab88b473b1f5afd9ef808440eed33bf"},
    "arbitrum": {"USDC": "0xaf88d065e77c8cc2239327c5edb3a432268e5831", "USDT": "0xfd086bc7cd5c481dcc9c85ebe478a1c0b69fcbb9",
                 "WETH": "0x82af49447d8a07e3bd95bd0d56f35241523fbab1", "ARB": "0x912ce59144191c1204e64559fe8253a0e49e6548",
                 "WBTC": "0x2f2a2543b76a4166549f7aab2e75bef0aefc5b0f", "DAI": "0xda10009cbd5d07dd0cecc66161fc93d7c9000da1"},
    "optimism": {"USDC": "0x0b2c639c533813f4aa9d7837caf62653d097ff85", "USDT": "0x94b008aa00579c1307b0ef2c499ad98a8ce58e58",
                 "WETH": "0x4200000000000000000000000000000000000006", "OP": "0x4200000000000000000000000000000000000042",
                 "DAI": "0xda10009cbd5d07dd0cecc66161fc93d7c9000da1"},
    "polygon": {"USDC": "0x3c499c542cef5e3811e1192ce70d8cc03d5c3359", "USDT": "0xc2132d05d31c914a87c6611c10748aeb04b58e8f",
                "WETH": "0x7ceb23fd6bc0add59e62ac25578270cff1b9f619", "WPOL": "0x0d500b1d8e8ef31e21c99d1db9a6444d3adf1270",
                "DAI": "0x8f3cf7ad23cd3cadbd9735aff958023239c6a063"},
}
MULTICALL3 = "0xca11bde05977b3631167028862be2a173976ca11"  # same address on every supported chain
SEL = {"balanceOf": "70a08231", "decimals": "313ce567", "symbol": "95d89b41", "name": "06fdde03",
       "totalSupply": "18160ddd", "ownerOf": "6352211e", "allowance": "dd62ed3e", "getEthBalance": "4d2301cc",
       "aggregate3": "82ad56cb"}
ADDR = re.compile(r"^0x[0-9a-fA-F]{40}$")
MAX_BATCH, MAX_TOKENS = 100, 25
NATIVE = "native"  # placeholder token id for the chain's native coin  # nosec B105 - not a credential
PRICES_URL = "https://coins.llama.fi/prices/current/"


class ProError(ValueError):
    pass


# ---------------- transport with failover ----------------
def _post(url: str, body: dict, timeout=12):
    if not url.startswith("https://"):
        raise ProError("RPC URL must be https")
    req = urllib.request.Request(url, data=json.dumps(body).encode(),  # noqa: S310
                                 headers={"Content-Type": "application/json", "User-Agent": "chain-lens-pro/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310  # nosec B310 - https enforced above
        return json.loads(r.read())


def providers(chain: str) -> list[str]:
    if chain not in CHAINS:
        raise ProError(f"unsupported chain '{chain}'; supported: {sorted(CHAINS)}")
    env = os.environ.get(f"CHAIN_LENS_RPC_{chain.upper()}")
    return ([env] if env else []) + CHAINS[chain]["rpcs"]


def make_rpc(url: str):
    def call(method, params):
        d = _post(url, {"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
        if "error" in d:
            raise ProError(f"rpc error: {str(d['error'])[:120]}")
        return d.get("result")
    call.url = url
    return call


class Chain:
    """One chain's read session: picks the first healthy provider and pins a block."""

    def __init__(self, chain: str, rpcs=None):
        self.chain = chain
        self.rpcs = rpcs or [make_rpc(u) for u in providers(chain)]
        self.rpc, self.block, self.block_hash, self.used = None, None, None, None
        self.verify_errors: list[str] = []
        errors = []
        for i, r in enumerate(self.rpcs):
            try:
                n = int(r("eth_blockNumber", []), 16)
                b = r("eth_getBlockByNumber", [hex(n), False]) or {}
                self.rpc, self.block, self.block_hash, self.used = r, n, b.get("hash"), i
                return
            except Exception as e:  # provider down: fail over to the next one
                errors.append(type(e).__name__)
        raise ProError(f"upstream_unavailable on {chain}: all providers failed ({', '.join(errors)})")

    def multicall(self, calls: list[tuple[str, str]], rpc=None) -> list[tuple[bool, bytes]]:
        data = "0x" + SEL["aggregate3"] + encode_aggregate3(calls)
        out = (rpc or self.rpc)("eth_call", [{"to": MULTICALL3, "data": data}, hex(self.block)])
        return decode_aggregate3(out)

    def second_opinion(self, calls) -> bool | None:
        """Same calls, same block, on an independent provider. None if no second provider answers."""
        for i, r in enumerate(self.rpcs):
            if i == self.used:
                continue
            try:
                return self.multicall(calls, rpc=r) == self.multicall(calls)
            except Exception as e:  # this provider failed: record it and try the next independent one
                self.verify_errors.append(type(e).__name__)
        return None


# ---------------- ABI for Multicall3.aggregate3 ----------------
def _w(n: int) -> str:
    return format(n, "064x")


def encode_aggregate3(calls: list[tuple[str, str]]) -> str:
    """aggregate3((address target, bool allowFailure, bytes callData)[]) with allowFailure = true."""
    heads, tails, offset = [], [], 32 * len(calls)
    for target, cd in calls:
        b = bytes.fromhex(cd[2:] if cd.startswith("0x") else cd)
        padded = b + b"\x00" * ((-len(b)) % 32)
        tup = _w(int(target, 16)) + _w(1) + _w(96) + _w(len(b)) + padded.hex()
        heads.append(_w(offset))
        tails.append(tup)
        offset += len(tup) // 2
    return _w(32) + _w(len(calls)) + "".join(heads) + "".join(tails)


def decode_aggregate3(hexdata: str) -> list[tuple[bool, bytes]]:
    d = bytes.fromhex(hexdata[2:])

    def word(o):
        return int.from_bytes(d[o:o + 32], "big")
    base = word(0)
    n = word(base)
    out = []
    for i in range(n):
        t = base + 32 + word(base + 32 + 32 * i)
        ok = bool(word(t))
        bo = t + word(t + 32)
        ln = word(bo)
        out.append((ok, d[bo + 32:bo + 32 + ln]))
    return out


def _pad(a: str) -> str:
    return a.lower()[2:].rjust(64, "0")


def _addr(v, field) -> str:
    if not isinstance(v, str) or not ADDR.match(v):
        raise ProError(f"'{field}' must be a 0x-prefixed 20-byte address")
    return v.lower()


def _uint(b: bytes) -> int | None:
    return int.from_bytes(b[:32], "big") if len(b) >= 32 else None


def _string(b: bytes) -> str | None:
    if len(b) >= 64:
        off = int.from_bytes(b[:32], "big")
        if off + 32 <= len(b):
            ln = int.from_bytes(b[off:off + 32], "big")
            return b[off + 32:off + 32 + ln].decode("utf-8", "replace") if ln < 256 else None
    if len(b) == 32:  # bytes32 symbols (e.g. old MKR-style tokens)
        return b.rstrip(b"\x00").decode("utf-8", "replace") or None
    return None


def _human(raw: int | None, dec: int | None) -> str | None:
    if raw is None or dec is None:
        return None
    s = str(raw).rjust(dec + 1, "0")
    whole, frac = s[:-dec] if dec else s, s[-dec:] if dec else ""
    frac = frac.rstrip("0")
    return f"{whole}.{frac}" if frac else whole


# ---------------- prices ----------------
def _get_json(url: str):
    if not url.startswith("https://"):
        raise ProError("https only")
    req = urllib.request.Request(url, headers={"User-Agent": "chain-lens-pro/1.0"})  # noqa: S310
    with urllib.request.urlopen(req, timeout=10) as r:  # noqa: S310  # nosec B310 - https enforced above
        return json.loads(r.read())


def prices(keys: list[str], fetch=None) -> dict:
    """USD prices from DefiLlama's free coins API ("chain:address" keys). Missing prices are simply absent."""
    if not keys:
        return {}
    try:
        d = (fetch or _get_json)(PRICES_URL + ",".join(keys[:150]))
        return {k.lower(): v["price"] for k, v in (d.get("coins") or {}).items() if isinstance(v.get("price"), (int, float))}
    except Exception:  # prices are an enrichment; reads stay valid without them
        return {}


# ---------------- ops ----------------
def _meta(chain: Chain, verified):
    return {"chain": chain.chain, "chain_id": CHAINS[chain.chain]["id"], "block": chain.block,
            "block_hash": chain.block_hash, "provider": chain.used, "verified": verified}


def op_portfolio(req, sessions, fetch_prices):
    owner = _addr(req.get("owner"), "owner")
    chains = req.get("chains") or ["base"]
    if not isinstance(chains, list) or not 1 <= len(chains) <= len(CHAINS):
        raise ProError(f"'chains' must list 1-{len(CHAINS)} of {sorted(CHAINS)}")
    out, keys, total = [], [], 0.0
    for c in chains:
        s = sessions(c)
        toks = TOKENS[c]
        calls = [(MULTICALL3, "0x" + SEL["getEthBalance"] + _pad(owner))]
        calls += [(a, "0x" + SEL["balanceOf"] + _pad(owner)) for a in toks.values()]
        calls += [(a, "0x" + SEL["decimals"]) for a in toks.values()]
        res = s.multicall(calls)
        verified = s.second_opinion(calls) if req.get("verify") else None
        n = len(toks)
        native = _uint(res[0][1]) if res[0][0] else None
        holdings = [{"symbol": CHAINS[c]["native"], "token": NATIVE, "raw": str(native) if native is not None else None,
                     "amount": _human(native, 18), "price_key": f"{CHAINS[c]['llama']}:{CHAINS[c]['wrapped']}"}]
        for i, (sym, addr) in enumerate(toks.items()):
            ok_b, b = res[1 + i]
            ok_d, dd = res[1 + n + i]
            raw, dec = (_uint(b) if ok_b else None), (_uint(dd) if ok_d else None)
            holdings.append({"symbol": sym, "token": addr, "raw": str(raw) if raw is not None else None,
                             "decimals": dec, "amount": _human(raw, dec), "price_key": f"{CHAINS[c]['llama']}:{addr}"})
        holdings = [h for h in holdings if h["raw"] not in (None, "0") or req.get("include_zero")]
        keys += [h["price_key"] for h in holdings]
        out.append({**_meta(s, verified), "holdings": holdings})
    px = fetch_prices(keys)
    for ch in out:
        for h in ch["holdings"]:
            p = px.get(h.pop("price_key").lower())
            h["usd_price"] = p
            h["usd_value"] = round(float(h["amount"]) * p, 2) if (p is not None and h["amount"]) else None
            total += h["usd_value"] or 0
    return {"owner": owner, "chains": out, "total_usd": round(total, 2),
            "priced_by": "DefiLlama coins API (free); unpriced tokens have usd_value null"}


ITEM_OPS = {"erc20_balance", "native_balance", "allowance", "erc20_metadata", "nft_owner"}


def _item_calls(it: dict) -> list[tuple[str, str]]:
    op = it.get("op")
    if op == "erc20_balance":
        t, o = _addr(it.get("token"), "token"), _addr(it.get("owner"), "owner")
        return [(t, "0x" + SEL["balanceOf"] + _pad(o)), (t, "0x" + SEL["decimals"])]
    if op == "native_balance":
        return [(MULTICALL3, "0x" + SEL["getEthBalance"] + _pad(_addr(it.get("address"), "address")))]
    if op == "allowance":
        t = _addr(it.get("token"), "token")
        return [(t, "0x" + SEL["allowance"] + _pad(_addr(it.get("owner"), "owner")) + _pad(_addr(it.get("spender"), "spender"))),
                (t, "0x" + SEL["decimals"])]
    if op == "erc20_metadata":
        t = _addr(it.get("token"), "token")
        return [(t, "0x" + SEL[k]) for k in ("name", "symbol", "decimals", "totalSupply")]
    if op == "nft_owner":
        tid = it.get("token_id")
        if not isinstance(tid, (int, str)) or not str(tid).isdigit():
            raise ProError("token_id must be a non-negative integer")
        return [(_addr(it.get("contract"), "contract"), "0x" + SEL["ownerOf"] + _w(int(tid)))]
    raise ProError(f"item op must be one of {sorted(ITEM_OPS)}")


def _item_result(it, rs):
    op = it["op"]
    if op in ("erc20_balance", "allowance"):
        raw, dec = (_uint(rs[0][1]) if rs[0][0] else None), (_uint(rs[1][1]) if rs[1][0] else None)
        key = "balance" if op == "erc20_balance" else "allowance"
        if raw is None:
            return {"ok": False, "error": "call reverted (not an ERC-20 or bad address)"}
        r = {"ok": True, f"{key}_raw": str(raw), "decimals": dec, key: _human(raw, dec)}
        if op == "allowance" and raw == 2 ** 256 - 1:
            r["unlimited"] = True
        return r
    if op == "native_balance":
        raw = _uint(rs[0][1]) if rs[0][0] else None
        return {"ok": raw is not None, "balance_raw": str(raw), "balance": _human(raw, 18)}
    if op == "erc20_metadata":
        n, s, d, ts = rs
        dec = _uint(d[1]) if d[0] else None
        sup = _uint(ts[1]) if ts[0] else None
        return {"ok": s[0] or n[0], "name": _string(n[1]) if n[0] else None, "symbol": _string(s[1]) if s[0] else None,
                "decimals": dec, "total_supply_raw": str(sup) if sup is not None else None, "total_supply": _human(sup, dec)}
    if op == "nft_owner":
        ok, b = rs[0]
        return {"ok": ok and len(b) >= 32, "owner": "0x" + b[12:32].hex() if ok and len(b) >= 32 else None}
    return {"ok": False}


def op_batch(req, sessions, fetch_prices):
    items = req.get("items")
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_BATCH:
        raise ProError(f"'items' must be a list of 1-{MAX_BATCH} reads")
    by_chain: dict[str, list[int]] = {}
    calls_for = []
    for i, it in enumerate(items):
        if not isinstance(it, dict):
            raise ProError(f"items[{i}] must be an object")
        calls_for.append(_item_calls(it))
        by_chain.setdefault(str(it.get("chain", req.get("chain", "base"))), []).append(i)
    results: list = [None] * len(items)
    meta = []
    for c, idxs in by_chain.items():
        s = sessions(c)
        flat = [cl for i in idxs for cl in calls_for[i]]
        res = s.multicall(flat)
        verified = s.second_opinion(flat) if req.get("verify") else None
        meta.append(_meta(s, verified))
        pos = 0
        for i in idxs:
            k = len(calls_for[i])
            results[i] = {"index": i, "op": items[i]["op"], "chain": c, **_item_result(items[i], res[pos:pos + k])}
            pos += k
    return {"results": results, "count": len(items), "blocks": meta}


def op_token_info(req, sessions, fetch_prices):
    chain = str(req.get("chain", "base"))
    toks = req.get("tokens") or ([req["token"]] if req.get("token") else None)
    if not isinstance(toks, list) or not 1 <= len(toks) <= MAX_TOKENS:
        raise ProError(f"'tokens' must list 1-{MAX_TOKENS} token addresses")
    b = op_batch({"items": [{"op": "erc20_metadata", "token": t, "chain": chain} for t in toks],
                  "verify": req.get("verify")}, sessions, fetch_prices)
    px = fetch_prices([f"{CHAINS[chain]['llama']}:{t.lower()}" for t in toks])
    for r, t in zip(b["results"], toks, strict=True):
        r["token"] = t.lower()
        r["usd_price"] = px.get(f"{CHAINS[chain]['llama']}:{t.lower()}")
    return {"tokens": b["results"], "blocks": b["blocks"]}


OPS = {"portfolio": op_portfolio, "batch": op_batch, "token_info": op_token_info}


def price_units(request: dict) -> int:
    """How many billable reads a request is: the storefront multiplies the per-read price by this."""
    if not isinstance(request, dict):
        return 1
    op = request.get("op")
    v = 2 if request.get("verify") else 1
    if op == "batch":
        return max(1, min(len(request.get("items") or []), MAX_BATCH)) * v
    if op == "portfolio":
        return 5 * max(1, min(len(request.get("chains") or ["base"]), len(CHAINS))) * v
    if op == "token_info":
        return max(1, min(len(request.get("tokens") or [1]), MAX_TOKENS)) * v
    return 1


def handle(request: dict, sessions=None, fetch_prices=None) -> dict:
    if not isinstance(request, dict):
        return {"ok": False, "error": "request must be a JSON object"}
    op = request.get("op", "portfolio")
    if op not in OPS:
        return {"ok": False, "error": f"'op' must be one of {sorted(OPS)}", "chains": sorted(CHAINS)}
    cache: dict[str, Chain] = {}

    def get(c):
        if c not in cache:
            cache[c] = sessions(c) if sessions else Chain(c)
        return cache[c]
    try:
        return {"ok": True, "op": op, "billable_reads": price_units(request),
                **OPS[op](request, get, fetch_prices or prices)}
    except ProError as e:
        msg = str(e)
        return {"ok": False, "op": op, "error": msg, **({"retryable": True} if "upstream" in msg else {})}
    except Exception as e:  # network/RPC failure: explicit, retryable, never a fabricated value
        return {"ok": False, "op": op, "error": f"upstream_unavailable: {type(e).__name__}", "retryable": True}
