"""Payment verification. Payment is ONLY ever established by:
  * on-chain settlement checked against our own RPC call (direct USDC on EVM / Solana), or
  * an x402 facilitator settlement response, re-checked on-chain when an RPC is configured, or
  * a PaperPayments receipt signed with MintMogul's own secret (simulated, flagged simulated=1).
A buyer's message, screenshot, or unsigned webhook is never proof of payment."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .config import USDC

_CAT = Path(__file__).resolve().parents[1] / "catalog" / "x402-receipt-verifier" / "src"
if str(_CAT) not in sys.path:  # dogfooding: MintMogul verifies its own revenue with its own product
    sys.path.insert(0, str(_CAT))
from x402_receipt_verifier import http_rpc, verify_payment  # noqa: E402

SOLANA_USDC = {"solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp": "EPjFWdd5AufqSSqeM2qr2BXmXXhTXGF9cU8gjr6Kr5Wy",
               "solana:EtWTRABZaYq6iMfeYKouRu166VU2xqa1": "4zMMC9srt5Ri5X14GAgXhaHii3GnPAEERYPJgZJDncDU"}


@dataclass
class PaymentResult:
    status: str               # verified | failed | pending
    tx_ref: str
    amount: float = 0.0
    payer: str = ""
    network: str = ""
    simulated: bool = False
    reason: str = ""
    raw: dict = field(default_factory=dict)


class PaperPayments:
    """Simulated payments for paper trading. Receipts are HMAC-signed so a forged 'paper' receipt
    (e.g. from a buyer message or spoofed webhook) fails verification."""
    name = "paper"
    simulated = True

    def __init__(self, secret: bytes):
        self.secret = secret

    def issue_receipt(self, order_key: str, amount: float, payer: str) -> dict:
        body = {"order_key": order_key, "amount": round(amount, 6), "payer": payer,
                "tx": "paper_" + hashlib.sha256(f"{order_key}:{amount}:{payer}".encode()).hexdigest()[:24]}
        body["sig"] = hmac.new(self.secret, json.dumps(body, sort_keys=True).encode(), "sha256").hexdigest()
        return body

    def verify(self, order: dict, evidence: dict) -> PaymentResult:
        ev = dict(evidence or {})
        sig = ev.pop("sig", "")
        good = hmac.new(self.secret, json.dumps(ev, sort_keys=True).encode(), "sha256").hexdigest()
        tx = str(ev.get("tx", ""))
        if not hmac.compare_digest(sig, good):
            return PaymentResult("failed", tx or "invalid", reason="bad signature: not a MintMogul paper receipt", simulated=True)
        if ev.get("order_key") != order["order_key"]:
            return PaymentResult("failed", tx, reason="receipt is for a different order", simulated=True)
        if float(ev.get("amount", 0)) + 1e-9 < float(order["amount_due"]):
            return PaymentResult("failed", tx, reason="underpaid", simulated=True)
        return PaymentResult("verified", tx, float(ev["amount"]), ev.get("payer", ""), "paper", True, "paper receipt ok")


class EvmUsdcPayments:
    """Direct USDC transfer on an EVM chain, verified from the tx hash via JSON-RPC."""
    name = "evm_usdc"
    simulated = False

    def __init__(self, network: str, pay_to: str, rpc_url: str, min_confirmations: int = 2, rpc=None):
        self.network, self.pay_to, self.min_conf = network, pay_to, min_confirmations
        self.rpc = rpc or (http_rpc(rpc_url) if rpc_url else None)

    def verify(self, order: dict, evidence: dict) -> PaymentResult:
        tx = str((evidence or {}).get("tx_hash", ""))
        if not self.pay_to:
            return PaymentResult("failed", tx or "none", reason="no receiving address configured")
        atomic = int(round(float(order["amount_due"]) * 1_000_000))
        v = verify_payment(tx, self.pay_to, atomic, self.network, USDC.get(self.network), self.min_conf, rpc=self.rpc)
        if v.ok:
            return PaymentResult("verified", v.tx_hash, v.amount_atomic / 1e6, ",".join(v.payers), self.network, False,
                                 v.reason, v.to_dict())
        pending = v.reason.startswith(("rpc_error", "transaction not found", "insufficient confirmations"))
        return PaymentResult("pending" if pending else "failed", (v.tx_hash or tx or "invalid").lower(),
                             v.amount_atomic / 1e6, ",".join(v.payers), self.network, False, v.reason, v.to_dict())


class SolanaUsdcPayments:
    """Direct USDC (SPL) transfer on Solana, verified via getTransaction(jsonParsed) token balance deltas."""
    name = "solana_usdc"
    simulated = False

    def __init__(self, network: str, pay_to_owner: str, rpc_url: str, rpc=None):
        self.network, self.owner = network, pay_to_owner
        self.mint = SOLANA_USDC.get(network, "")
        self.rpc = rpc or (http_rpc(rpc_url) if rpc_url else None)

    def verify(self, order: dict, evidence: dict) -> PaymentResult:
        sig = str((evidence or {}).get("signature", ""))
        if not (60 <= len(sig) <= 100) or not sig.isalnum():
            return PaymentResult("failed", sig or "invalid", reason="invalid signature")
        try:
            tx = self.rpc("getTransaction", [sig, {"encoding": "jsonParsed", "commitment": "finalized",
                                                   "maxSupportedTransactionVersion": 0}])
        except Exception as e:
            return PaymentResult("pending", sig, reason=f"rpc_error: {e}", network=self.network)
        if not tx:
            return PaymentResult("pending", sig, reason="not found or not finalized", network=self.network)
        meta = tx.get("meta") or {}
        if meta.get("err") is not None:
            return PaymentResult("failed", sig, reason="transaction failed", network=self.network)

        def bal(lst):
            return sum(int(b["uiTokenAmount"]["amount"]) for b in lst or []
                       if b.get("mint") == self.mint and b.get("owner") == self.owner)
        delta = bal(meta.get("postTokenBalances")) - bal(meta.get("preTokenBalances"))
        due = int(round(float(order["amount_due"]) * 1_000_000))
        if delta < due:
            return PaymentResult("failed", sig, delta / 1e6, reason=f"received {delta} < due {due}", network=self.network)
        return PaymentResult("verified", sig, delta / 1e6, "", self.network, False, "verified")


class X402Facilitator:
    """x402 'exact' scheme: forward the buyer's signed payment payload to the facilitator's /verify
    and /settle, then (if an RPC is configured) confirm the settlement tx on-chain ourselves."""
    name = "x402"
    simulated = False

    def __init__(self, http, facilitator_url: str, network: str, pay_to: str, evm: EvmUsdcPayments | None = None,
                 settings=None):
        self.http, self.url, self.network, self.pay_to, self.evm = http, facilitator_url.rstrip("/"), network, pay_to, evm
        self.settings = settings  # for CDP JWT auth (CDP facilitator => Bazaar / Agentic.Market indexing)

    def _post(self, path: str, body: dict) -> dict:
        from .cdp_auth import auth_headers
        url = f"{self.url}/{path}"
        hdrs = auth_headers(self.settings, "POST", url) if self.settings is not None else {}
        return self.http.post_json(url, "x402_facilitator", body, headers=hdrs) if hdrs else \
            self.http.post_json(url, "x402_facilitator", body)

    def requirements(self, amount_usd: float, resource: str, description: str, timeout: int = 300) -> dict:
        return {"scheme": "exact", "network": self.network, "amount": str(int(round(amount_usd * 1_000_000))),
                "maxAmountRequired": str(int(round(amount_usd * 1_000_000))), "asset": USDC.get(self.network, ""),
                "payTo": self.pay_to, "resource": resource, "description": description[:300],
                "mimeType": "application/json", "maxTimeoutSeconds": timeout,
                "extra": {"name": "USDC" if self.network == "eip155:84532" else "USD Coin", "version": "2"}}

    @staticmethod
    def decode_header(value: str) -> dict:
        try:
            return json.loads(base64.b64decode(value + "=" * (-len(value) % 4)))
        except (ValueError, json.JSONDecodeError) as e:
            raise ValueError(f"malformed payment header: {e}") from e

    def verify(self, order: dict, evidence: dict) -> PaymentResult:
        payload, req = evidence.get("payment_payload"), evidence.get("requirements")
        if not payload or not req:
            return PaymentResult("failed", "none", reason="missing payment payload")
        if str(req.get("payTo", "")).lower() != self.pay_to.lower() or \
                int(req.get("amount", 0)) < int(round(float(order["amount_due"]) * 1_000_000)):
            return PaymentResult("failed", "none", reason="requirements do not match order")
        body = {"x402Version": payload.get("x402Version", 2), "paymentPayload": payload, "paymentRequirements": req}
        try:
            v = self._post("verify", body)
            if not v.get("isValid"):
                return PaymentResult("failed", "none", reason=f"facilitator verify: {v.get('invalidReason')}", raw=v)
            s = self._post("settle", body)
        except Exception as e:
            return PaymentResult("pending", "none", reason=f"facilitator error: {e}")
        tx = s.get("transaction") or s.get("txHash") or ""
        if not s.get("success") or not tx:
            return PaymentResult("failed", tx or "none", reason=f"settle failed: {s.get('errorReason')}", raw=s)
        if self.evm and self.evm.rpc:
            onchain = self.evm.verify(order, {"tx_hash": tx})
            onchain.raw["facilitator"] = s
            return onchain
        return PaymentResult("verified", tx.lower(), float(order["amount_due"]), s.get("payer", ""), self.network, False,
                             "facilitator settlement (no independent RPC configured)", s)
