"""EVM Toolkit: offline Ethereum/Base utilities agents need constantly, with no RPC and no keys.

keccak256, EIP-55 checksum + validation, unit conversion (wei/gwei/ether, any decimals), function selectors and
event topics, ENS namehash, and calldata decoding (known selectors + static ABI types)."""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation, getcontext

getcontext().prec = 80

# ---------------- keccak-256 (Ethereum's pre-standard SHA-3), pure Python ----------------
_RC = [0x0000000000000001, 0x0000000000008082, 0x800000000000808A, 0x8000000080008000, 0x000000000000808B,
       0x0000000080000001, 0x8000000080008081, 0x8000000000008009, 0x000000000000008A, 0x0000000000000088,
       0x0000000080008009, 0x000000008000000A, 0x000000008000808B, 0x800000000000008B, 0x8000000000008089,
       0x8000000000008003, 0x8000000000008002, 0x8000000000000080, 0x000000000000800A, 0x800000008000000A,
       0x8000000080008081, 0x8000000000008080, 0x0000000080000001, 0x8000000080008008]
_ROT = [[0, 36, 3, 41, 18], [1, 44, 10, 45, 2], [62, 6, 43, 15, 61], [28, 55, 25, 21, 56], [27, 20, 39, 8, 14]]
_M = (1 << 64) - 1


def _rol(x, n):
    return ((x << n) | (x >> (64 - n))) & _M if n else x


def _f(a):
    for rc in _RC:
        c = [a[x][0] ^ a[x][1] ^ a[x][2] ^ a[x][3] ^ a[x][4] for x in range(5)]
        d = [c[(x - 1) % 5] ^ _rol(c[(x + 1) % 5], 1) for x in range(5)]
        a = [[a[x][y] ^ d[x] for y in range(5)] for x in range(5)]
        b = [[0] * 5 for _ in range(5)]
        for x in range(5):
            for y in range(5):
                b[y][(2 * x + 3 * y) % 5] = _rol(a[x][y], _ROT[x][y])
        a = [[b[x][y] ^ ((~b[(x + 1) % 5][y]) & b[(x + 2) % 5][y]) for y in range(5)] for x in range(5)]
        a[0][0] ^= rc
    return a


def keccak256(data: bytes) -> bytes:
    rate = 136
    msg = bytearray(data) + b"\x01"
    msg += b"\x00" * ((-len(msg)) % rate)
    msg[-1] |= 0x80
    st = [[0] * 5 for _ in range(5)]
    for off in range(0, len(msg), rate):
        block = msg[off:off + rate]
        for i in range(rate // 8):
            st[i % 5][i // 5] ^= int.from_bytes(block[8 * i:8 * i + 8], "little")
        st = _f(st)
    return b"".join(st[i % 5][i // 5].to_bytes(8, "little") for i in range(4))


# ---------------- addresses ----------------
ADDR = re.compile(r"^0x[0-9a-fA-F]{40}$")


def checksum(addr: str) -> str:
    if not ADDR.match(addr or ""):
        raise ValueError("not a 0x-prefixed 40-hex-char address")
    a = addr[2:].lower()
    h = keccak256(a.encode()).hex()
    return "0x" + "".join(c.upper() if c.isalpha() and int(h[i], 16) >= 8 else c for i, c in enumerate(a))


def validate_address(addr: str) -> dict:
    if not ADDR.match(addr or ""):
        return {"valid": False, "reason": "not a 0x-prefixed 40-hex-char address"}
    cs = checksum(addr)
    body = addr[2:]
    mixed = body != body.lower() and body != body.upper()
    if mixed and addr != cs:
        return {"valid": False, "reason": "bad EIP-55 checksum (likely a typo or a poisoned look-alike)", "checksummed": cs}
    return {"valid": True, "checksummed": cs, "had_checksum": mixed, "zero_address": int(body, 16) == 0}


# ---------------- units ----------------
UNITS = {"wei": 0, "kwei": 3, "mwei": 6, "gwei": 9, "szabo": 12, "finney": 15, "ether": 18, "eth": 18}


def convert(amount, from_unit="ether", to_unit="wei", decimals: int | None = None) -> str:
    """Exact decimal conversion. Pass decimals for tokens (e.g. USDC 6): units 'token' <-> 'base'."""
    try:
        v = Decimal(str(amount))
    except InvalidOperation as e:
        raise ValueError("amount must be a number") from e
    def exp(u):
        if u in ("token", "base"):
            if decimals is None or not (0 <= int(decimals) <= 36):
                raise ValueError("decimals (0-36) required for token/base units")
            return int(decimals) if u == "token" else 0
        if u not in UNITS:
            raise ValueError(f"unknown unit {u}; use {sorted(UNITS)} or token/base")
        return UNITS[u]
    out = v * (Decimal(10) ** (exp(from_unit) - exp(to_unit)))
    s = format(out.normalize(), "f")
    return s if "." not in s else s.rstrip("0").rstrip(".")


# ---------------- selectors, topics, ENS ----------------
def selector(signature: str) -> str:
    return "0x" + keccak256(signature.replace(" ", "").encode()).hex()[:8]


def topic(signature: str) -> str:
    return "0x" + keccak256(signature.replace(" ", "").encode()).hex()


def namehash(name: str) -> str:
    node = b"\x00" * 32
    if name:
        for label in reversed(name.lower().split(".")):
            node = keccak256(node + keccak256(label.encode()))
    return "0x" + node.hex()


KNOWN = ["transfer(address,uint256)", "transferFrom(address,address,uint256)", "approve(address,uint256)",
         "balanceOf(address)", "allowance(address,address)", "totalSupply()", "decimals()", "symbol()", "name()",
         "mint(address,uint256)", "burn(uint256)", "safeTransferFrom(address,address,uint256)",
         "setApprovalForAll(address,bool)", "ownerOf(uint256)", "deposit()", "withdraw(uint256)",
         "transferWithAuthorization(address,address,uint256,uint256,uint256,bytes32,uint8,bytes32,bytes32)",
         "receiveWithAuthorization(address,address,uint256,uint256,uint256,bytes32,uint8,bytes32,bytes32)",
         "permit(address,address,uint256,uint256,uint8,bytes32,bytes32)", "multicall(bytes[])",
         "increaseAllowance(address,uint256)", "decreaseAllowance(address,uint256)"]
KNOWN_SELECTORS = {selector(s): s for s in KNOWN}
UNLIMITED = 2 ** 256 - 1


def _types(sig: str) -> list[str]:
    inner = sig[sig.index("(") + 1:sig.rindex(")")]
    return [t for t in inner.split(",") if t]


def decode_calldata(data: str, signature: str | None = None) -> dict:
    if not isinstance(data, str) or not re.fullmatch(r"0x[0-9a-fA-F]*", data) or len(data) < 10 or len(data) % 2:
        raise ValueError("calldata must be 0x-hex with at least a 4-byte selector")
    sel = data[:10].lower()
    sig = signature or KNOWN_SELECTORS.get(sel)
    if signature and selector(signature) != sel:
        return {"selector": sel, "error": f"selector does not match {signature} ({selector(signature)})"}
    if not sig:
        return {"selector": sel, "known": False, "note": "unknown selector; pass 'signature' to decode"}
    body = bytes.fromhex(data[10:])
    args, notes = [], []
    for i, t in enumerate(_types(sig)):
        word = body[32 * i:32 * i + 32]
        if len(word) < 32:
            return {"selector": sel, "signature": sig, "error": "calldata too short for signature"}
        n = int.from_bytes(word, "big")
        if t == "address":
            v = checksum("0x" + word[12:].hex())
        elif t == "bool":
            v = bool(n)
        elif t.startswith("uint"):
            v = str(n)
            if n == UNLIMITED:
                notes.append(f"arg {i}: unlimited amount (2^256-1)")
        elif t.startswith("int"):
            bits = int(t[3:] or 256)
            v = str(n - (1 << 256) if n >> 255 else n) if bits else str(n)
        elif t.startswith("bytes") and t != "bytes":
            v = "0x" + word[:int(t[5:])].hex()
        else:
            v = {"dynamic_type": t, "offset": n}
        args.append({"type": t, "value": v})
    if sig.startswith(("approve(", "increaseAllowance(", "setApprovalForAll(")):
        notes.append("grants spending rights to another address: check the spender")
    return {"selector": sel, "signature": sig, "known": sig in KNOWN, "args": args, "notes": notes}


OPS = {"keccak256", "checksum", "validate_address", "convert", "selector", "topic", "namehash", "decode_calldata"}


def handle(request: dict) -> dict:
    """{"op": one of OPS, ...}. Default op: validate_address on the example."""
    op = request.get("op", "validate_address")
    try:
        if op == "keccak256":
            v = request.get("text")
            data = bytes.fromhex(request["hex"][2:]) if str(request.get("hex", "")).startswith("0x") else str(v or "").encode()
            return {"ok": True, "hash": "0x" + keccak256(data).hex()}
        if op == "checksum":
            return {"ok": True, "address": checksum(str(request.get("address", "")))}
        if op == "validate_address":
            return {"ok": True, **validate_address(str(request.get("address", "")))}
        if op == "convert":
            return {"ok": True, "value": convert(request.get("amount", 0), request.get("from", "ether"),
                                                 request.get("to", "wei"), request.get("decimals"))}
        if op in ("selector", "topic"):
            sig = str(request.get("signature", ""))
            if "(" not in sig:
                raise ValueError("signature like transfer(address,uint256) required")
            return {"ok": True, op: (selector if op == "selector" else topic)(sig)}
        if op == "namehash":
            return {"ok": True, "namehash": namehash(str(request.get("name", "")))}
        if op == "decode_calldata":
            return {"ok": True, **decode_calldata(request.get("data"), request.get("signature"))}
    except (ValueError, KeyError, TypeError) as e:
        return {"ok": False, "error": str(e)[:200]}
    return {"ok": False, "error": f"op must be one of {sorted(OPS)}"}
