"""x402-receipt-verifier: independently verify a USDC (or any ERC-20) payment on an EVM chain
from its transaction hash, and stop the same transaction being redeemed twice.

Zero dependencies. Works against any standard Ethereum JSON-RPC endpoint (Base, Base Sepolia,
Ethereum, Arbitrum, Optimism, Polygon...).

    from x402_receipt_verifier import verify_payment, ReplayGuard
    v = verify_payment("0xabc...", pay_to="0xYourAddress", min_amount_atomic=10_000,
                       network="eip155:8453")
    if v.ok and ReplayGuard("used.db").claim(v.network, v.tx_hash, order_id="order-42"):
        deliver()
"""
from __future__ import annotations

import json
import re
import sqlite3
import threading
import urllib.request
from dataclasses import asdict, dataclass
from typing import Callable

__version__ = "1.0.0"

TRANSFER_TOPIC = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"

NETWORKS = {
    "eip155:8453": {"rpc": "https://mainnet.base.org", "usdc": "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913"},
    "eip155:84532": {"rpc": "https://sepolia.base.org", "usdc": "0x036cbd53842c5426634e7929541ec2318f3dcf7e"},
    "eip155:1": {"rpc": "https://ethereum-rpc.publicnode.com", "usdc": "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48"},
    "eip155:42161": {"rpc": "https://arb1.arbitrum.io/rpc", "usdc": "0xaf88d065e77c8cc2239327c5edb3a432268e5831"},
    "eip155:10": {"rpc": "https://mainnet.optimism.io", "usdc": "0x0b2c639c533813f4aa9d7837caf62653d097ff85"},
    "eip155:137": {"rpc": "https://polygon-rpc.com", "usdc": "0x3c499c542cef5e3811e1192ce70d8cc03d5c3359"},
}

HEX_TX = re.compile(r"^0x[0-9a-fA-F]{64}$")
HEX_ADDR = re.compile(r"^0x[0-9a-fA-F]{40}$")

Rpc = Callable[[str, list], object]


class RpcError(Exception):
    pass


def http_rpc(url: str, timeout: float = 15) -> Rpc:
    if not url.startswith("https://"):
        raise ValueError("RPC URL must be https")

    def call(method: str, params: list):
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json",  # noqa: S310
                                                              "User-Agent": "x402-receipt-verifier/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310  # nosec B310 - https enforced above
            d = json.loads(r.read())
        if "error" in d:
            raise RpcError(str(d["error"]))
        return d.get("result")
    return call


@dataclass
class Verdict:
    ok: bool
    reason: str
    tx_hash: str
    network: str
    token: str = ""
    pay_to: str = ""
    amount_atomic: int = 0
    payers: tuple = ()
    block: int | None = None
    confirmations: int = 0

    def to_dict(self) -> dict:
        d = asdict(self)
        d["payers"] = list(self.payers)
        return d


def _topic_addr(topic: str) -> str:
    return "0x" + topic[-40:].lower()


def verify_payment(tx_hash: str, pay_to: str, min_amount_atomic: int, network: str = "eip155:8453",
                   token: str | None = None, min_confirmations: int = 2, rpc: Rpc | None = None) -> Verdict:
    """Verify that `tx_hash` transferred at least `min_amount_atomic` units of `token` (default: USDC
    for `network`) to `pay_to`, succeeded, and has `min_confirmations` confirmations.

    Never trusts anything except the chain: buyer messages, screenshots or facilitator claims are
    not inputs to this function."""
    base = Verdict(False, "", tx_hash or "", network)
    if not tx_hash or not HEX_TX.match(tx_hash):
        base.reason = "invalid transaction hash"
        return base
    if not pay_to or not HEX_ADDR.match(pay_to):
        base.reason = "invalid pay_to address"
        return base
    if min_amount_atomic <= 0:
        base.reason = "min_amount_atomic must be positive"
        return base
    net = NETWORKS.get(network, {})
    token = (token or net.get("usdc") or "").lower()
    if not HEX_ADDR.match(token):
        base.reason = f"unknown token for network {network}; pass token="
        return base
    rpc = rpc or http_rpc(net.get("rpc", ""))
    base.token, base.pay_to, base.tx_hash = token, pay_to.lower(), tx_hash.lower()
    try:
        receipt = rpc("eth_getTransactionReceipt", [tx_hash])
    except Exception as e:  # network/RPC failure is NOT a negative verdict about the payment
        base.reason = f"rpc_error: {e}"
        return base
    if not receipt:
        base.reason = "transaction not found or still pending"
        return base
    if int(receipt.get("status", "0x0"), 16) != 1:
        base.reason = "transaction reverted"
        return base
    total, payers = 0, set()
    for log in receipt.get("logs") or []:
        topics = [t.lower() for t in log.get("topics") or []]
        if (log.get("address", "").lower() == token and len(topics) == 3 and topics[0] == TRANSFER_TOPIC
                and _topic_addr(topics[2]) == pay_to.lower()):
            total += int(log.get("data") or "0x0", 16)
            payers.add(_topic_addr(topics[1]))
    base.amount_atomic, base.payers = total, tuple(sorted(payers))
    base.block = int(receipt["blockNumber"], 16)
    if total == 0:
        base.reason = "no matching token transfer to pay_to in this transaction"
        return base
    if total < min_amount_atomic:
        base.reason = f"underpaid: {total} < {min_amount_atomic}"
        return base
    try:
        head = int(rpc("eth_blockNumber", []), 16)
    except Exception as e:
        base.reason = f"rpc_error: {e}"
        return base
    base.confirmations = max(0, head - base.block + 1)
    if base.confirmations < min_confirmations:
        base.reason = f"insufficient confirmations: {base.confirmations} < {min_confirmations}"
        return base
    base.ok, base.reason = True, "verified"
    return base


class ReplayGuard:
    """Durable one-transaction-one-order ledger (SQLite). `claim` is atomic: concurrent callers
    cannot both succeed for the same transaction."""

    def __init__(self, path: str = ":memory:"):
        self._lock = threading.Lock()
        self.db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS used_tx (network TEXT, tx_hash TEXT, order_id TEXT, "
                        "PRIMARY KEY(network, tx_hash))")

    def claim(self, network: str, tx_hash: str, order_id: str) -> bool:
        with self._lock:
            return self._claim(network, tx_hash, order_id)

    def _claim(self, network: str, tx_hash: str, order_id: str) -> bool:
        try:
            self.db.execute("INSERT INTO used_tx VALUES (?,?,?)", (network, tx_hash.lower(), order_id))
            return True
        except sqlite3.IntegrityError:
            row = self.db.execute("SELECT order_id FROM used_tx WHERE network=? AND tx_hash=?",
                                  (network, tx_hash.lower())).fetchone()
            return bool(row and row[0] == order_id)  # idempotent for the same order, refused otherwise

    def owner(self, network: str, tx_hash: str) -> str | None:
        with self._lock:
            row = self.db.execute("SELECT order_id FROM used_tx WHERE network=? AND tx_hash=?",
                                  (network, tx_hash.lower())).fetchone()
        return row[0] if row else None


def handle(request: dict, rpc: Rpc | None = None) -> dict:
    """JSON API entrypoint: {tx_hash, pay_to, min_amount_atomic, network?, token?, min_confirmations?}."""
    try:
        amt = int(request.get("min_amount_atomic", 0))
        conf = int(request.get("min_confirmations", 2))
    except (TypeError, ValueError):
        return {"ok": False, "reason": "min_amount_atomic and min_confirmations must be integers"}
    return verify_payment(str(request.get("tx_hash", "")), str(request.get("pay_to", "")), amt,
                          str(request.get("network", "eip155:8453")), request.get("token"),
                          max(0, min(conf, 1000)), rpc=rpc).to_dict()
