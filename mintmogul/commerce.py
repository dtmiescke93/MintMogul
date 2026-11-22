"""Orders, idempotent payment processing, delivery, refunds, ledger.

Invariants (enforced here and checked by DB.integrity_check):
  * one order per (marketplace, external order id)                 -> duplicate requests/webhooks are no-ops
  * a transaction reference can pay for at most one order           -> replay protection (UNIQUE tx_ref)
  * no delivery without a verified payment                          -> never deliver before payment
  * one delivery record per order; retries reuse it                  -> no duplicate fulfillment
  * simulated orders only accept simulated payments and vice versa
"""
from __future__ import annotations

import hashlib
import hmac
import os
import sqlite3
import time
from pathlib import Path

from .db import DB, dumps, now
from .guard import ApprovalRequired, Guard
from .payments import PaymentResult

MAX_DELIVERY_ATTEMPTS = 5
TOKEN_TTL = 7 * 24 * 3600


class CommerceError(Exception):
    pass


class Commerce:
    def __init__(self, db: DB, guard: Guard, secret: bytes, base_url: str = "", affiliates=None):
        self.db, self.guard, self.secret, self.base_url = db, guard, secret, base_url.rstrip("/")
        self.affiliates = affiliates

    # ---------------- orders ----------------
    def create_order(self, product_id: int, buyer_id: str, marketplace: str, external_ref: str, amount_due: float,
                     simulated: bool, listing_id: int | None = None, referrer: str | None = None,
                     lead_id: int | None = None) -> dict:
        key = hashlib.sha256(f"{marketplace}:{external_ref}".encode()).hexdigest()[:32]
        prod = self.db.one("SELECT * FROM products WHERE id=?", (product_id,))
        if not prod or prod["status"] not in ("validated", "listed"):
            raise CommerceError("product not available for sale")
        if amount_due <= 0:
            raise CommerceError("amount must be positive")
        try:
            self.db.x("""INSERT INTO orders (order_key,product_id,listing_id,buyer_id,marketplace,amount_due,currency,status,
                         simulated,created_at,updated_at,referrer,lead_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                      (key, product_id, listing_id, buyer_id[:200], marketplace, round(amount_due, 6), "USDC",
                       "awaiting_payment", int(simulated), now(), now(), referrer, lead_id))
            self.guard.audit("sales", "order_created", key, True, product_id=product_id, simulated=simulated)
        except sqlite3.IntegrityError:
            pass  # idempotent: same external ref -> same order
        return dict(self.db.one("SELECT * FROM orders WHERE order_key=?", (key,)))

    # ---------------- payments ----------------
    def process_payment(self, order_key: str, provider, evidence: dict) -> dict:
        self.guard.require("payment", "verify_payment", order_key, provider=provider.name)
        order = self.db.one("SELECT * FROM orders WHERE order_key=?", (order_key,))
        if not order:
            raise CommerceError("unknown order")
        order = dict(order)
        if order["status"] in ("paid", "delivered"):
            return {"status": "already_paid", "order": order}  # duplicate webhook
        if bool(order["simulated"]) != bool(provider.simulated):
            self.guard.audit("payment", "payment_rejected", order_key, False, reason="simulated/live mismatch")
            return {"status": "rejected", "reason": "payment provider does not match order mode (simulated vs live)"}
        res: PaymentResult = provider.verify(order, evidence)
        if res.status == "verified":
            try:
                with self.db.tx():
                    self.db.x("""INSERT INTO payments (order_id,provider,tx_ref,network,amount,payer,status,simulated,
                                 verified_at,raw,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                              (order["id"], provider.name, res.tx_ref, res.network, res.amount, res.payer[:200], "verified",
                               int(res.simulated), now(), dumps(res.raw), now()))
                    self.db.x("UPDATE orders SET status='paid', updated_at=? WHERE id=?", (now(), order["id"]))
                    self._ledger("revenue", res.amount, order, f"payment {res.tx_ref}")
                    fee = self._fee(order["marketplace"], res.amount)
                    if fee:
                        self._ledger("marketplace_fee", -fee, order, "marketplace fee")
                    unit = self.db.one("SELECT unit_cost_usd FROM products WHERE id=?", (order["product_id"],))[0] or 0
                    self._ledger("delivery_cost", -unit, order, "unit delivery cost (estimate)")
            except sqlite3.IntegrityError:
                owner = self.db.one("SELECT order_id FROM payments WHERE tx_ref=?", (res.tx_ref,))
                self.guard.audit("payment", "replay_rejected", order_key, False, tx_ref=res.tx_ref,
                                 used_by=owner[0] if owner else None)
                return {"status": "rejected", "reason": "transaction already used for another order (replay)"}
            self.guard.audit("payment", "payment_verified", order_key, True, tx_ref=res.tx_ref, simulated=res.simulated)
            fresh = dict(self.db.one("SELECT * FROM orders WHERE id=?", (order["id"],)))
            if self.affiliates and not fresh["simulated"]:
                self.affiliates.accrue(fresh, min(res.amount, float(fresh["amount_due"])))  # never on overpayment
            if fresh.get("lead_id") and not fresh["simulated"]:
                self.db.x("UPDATE leads SET stage='won', order_id=? WHERE id=?", (fresh["id"], fresh["lead_id"]))
            return {"status": "verified", "tx_ref": res.tx_ref, "order": dict(self.db.one(
                "SELECT * FROM orders WHERE id=?", (order["id"],)))}
        self.db.x("UPDATE orders SET status=?, updated_at=? WHERE id=?",
                  ("payment_pending" if res.status == "pending" else "payment_failed", now(), order["id"]))
        self.guard.audit("payment", f"payment_{res.status}", order_key, False, reason=res.reason)
        return {"status": res.status, "reason": res.reason}

    def _fee(self, marketplace: str, amount: float) -> float:
        rates = {"paper": 0.0, "x402_storefront": 0.0}
        return round(amount * rates.get(marketplace, 0.0), 6)

    def _ledger(self, kind, amount, order, memo):
        self.db.x("INSERT INTO ledger (ts,kind,amount,order_id,product_id,marketplace,simulated,memo) VALUES (?,?,?,?,?,?,?,?)",
                  (now(), kind, round(amount, 6), order["id"], order["product_id"], order["marketplace"],
                   order["simulated"], memo))

    # ---------------- delivery ----------------
    def make_token(self, order_id: int, sha: str, exp: int | None = None) -> str:
        exp = exp or int(time.time()) + TOKEN_TTL
        msg = f"{order_id}.{sha[:16]}.{exp}"
        sig = hmac.new(self.secret, msg.encode(), "sha256").hexdigest()[:32]
        return f"{msg}.{sig}"

    def check_token(self, token: str) -> dict | None:
        try:
            oid, sha16, exp, sig = token.split(".")
            good = hmac.new(self.secret, f"{oid}.{sha16}.{exp}".encode(), "sha256").hexdigest()[:32]
            if not hmac.compare_digest(sig, good) or int(exp) < time.time():
                return None
        except ValueError:
            return None
        d = self.db.one("""SELECT d.*, p.package_path, p.sha256 FROM deliveries d JOIN products p ON p.id=d.product_id
                           WHERE d.order_id=? AND d.status IN ('delivered','confirmed')""", (int(oid),))
        if not d or not d["sha256"].startswith(sha16):
            return None
        return dict(d)

    def deliver(self, order_key: str, channel=None) -> dict:
        """Deliver the purchased product version. Idempotent and retry-safe."""
        self.guard.require("fulfillment", "deliver_product", order_key)
        order = self.db.one("SELECT * FROM orders WHERE order_key=?", (order_key,))
        if not order:
            raise CommerceError("unknown order")
        paid = self.db.one("SELECT * FROM payments WHERE order_id=? AND status='verified'", (order["id"],))
        if not paid:
            self.guard.audit("fulfillment", "delivery_blocked", order_key, False, reason="no verified payment")
            raise CommerceError("refusing to deliver: no verified payment")
        prod = self.db.one("SELECT * FROM products WHERE id=?", (order["product_id"],))
        self.db.x("""INSERT OR IGNORE INTO deliveries (order_id,product_id,version,status,attempts,simulated)
                     VALUES (?,?,?,?,0,?)""", (order["id"], prod["id"], prod["version"], "pending", order["simulated"]))
        d = self.db.one("SELECT * FROM deliveries WHERE order_id=?", (order["id"],))
        if d["status"] in ("delivered", "confirmed"):
            return {"status": "already_delivered", "url": self._url(order["id"], prod["sha256"])}
        if d["attempts"] >= MAX_DELIVERY_ATTEMPTS:
            return {"status": "needs_manual_attention", "error": d["last_error"]}
        try:
            pkg = Path(prod["package_path"])
            from .factory import sha256_file
            if not pkg.exists() or sha256_file(pkg) != prod["sha256"]:
                raise CommerceError("package missing or does not match listed sha256")
            token = self.make_token(order["id"], prod["sha256"])
            url = f"{self.base_url}/download/{token}"
            if channel:
                channel(order=dict(order), url=url, product=dict(prod))
            self.db.x("""UPDATE deliveries SET status='delivered', attempts=attempts+1, delivered_at=?, token_hash=?,
                         last_error=NULL WHERE order_id=?""",
                      (now(), hashlib.sha256(token.encode()).hexdigest(), order["id"]))
            self.db.x("UPDATE orders SET status='delivered', updated_at=? WHERE id=?", (now(), order["id"]))
            self.guard.audit("fulfillment", "delivered", order_key, True, version=prod["version"],
                             simulated=bool(order["simulated"]))
            return {"status": "delivered", "url": url, "token": token, "sha256": prod["sha256"], "version": prod["version"]}
        except Exception as e:
            self.db.x("UPDATE deliveries SET status='failed_retryable', attempts=attempts+1, last_error=? WHERE order_id=?",
                      (str(e)[:300], order["id"]))
            self.guard.audit("fulfillment", "delivery_failed", order_key, False, error=str(e)[:200])
            return {"status": "failed_retryable", "error": str(e)}

    def _url(self, order_id, sha):
        return f"{self.base_url}/download/{self.make_token(order_id, sha)}"

    def confirm_download(self, order_id: int) -> None:
        self.db.x("UPDATE deliveries SET status='confirmed', confirmed_at=? WHERE order_id=? AND status='delivered'",
                  (now(), order_id))

    def retry_failed_deliveries(self) -> list[dict]:
        out = []
        for r in self.db.q("""SELECT o.order_key FROM deliveries d JOIN orders o ON o.id=d.order_id
                              WHERE d.status='failed_retryable' AND d.attempts < ?""", (MAX_DELIVERY_ATTEMPTS,)):
            out.append(self.deliver(r["order_key"]))
        # paid but never attempted (e.g. crash between payment and delivery)
        for r in self.db.q("""SELECT o.order_key FROM orders o WHERE o.status='paid'
                              AND NOT EXISTS (SELECT 1 FROM deliveries d WHERE d.order_id=o.id)"""):
            out.append(self.deliver(r["order_key"]))
        return out

    # ---------------- refunds ----------------
    def refund_exposure(self) -> float:
        r = self.db.one("SELECT COALESCE(SUM(amount),0) FROM refunds WHERE status IN ('pending_approval','approved') "
                        "AND simulated=0")
        return float(r[0])

    def request_refund(self, order_key: str, reason: str, amount: float | None = None) -> dict:
        self.guard.require("payment", "request_refund", order_key)
        order = self.db.one("SELECT * FROM orders WHERE order_key=?", (order_key,))
        pay = order and self.db.one("SELECT * FROM payments WHERE order_id=? AND status='verified'", (order["id"],))
        if not pay:
            raise CommerceError("no verified payment to refund")
        amount = min(amount or pay["amount"], pay["amount"])
        existing = self.db.one("SELECT * FROM refunds WHERE order_id=? AND status!='rejected'", (order["id"],))
        if existing:
            return dict(existing)
        aid = self.guard.request_approval("payment", "refund", {"order_key": order_key, "amount": amount,
                                                                 "reason": reason[:500], "pay_to": pay["payer"]})
        rid = self.db.x("""INSERT INTO refunds (order_id,amount,reason,status,approval_id,created_at,simulated)
                           VALUES (?,?,?,?,?,?,?)""", (order["id"], amount, reason[:500], "pending_approval", aid, now(),
                                                       order["simulated"]))
        self.guard.audit("payment", "refund_requested", order_key, True, amount=amount, approval_id=aid)
        return dict(self.db.one("SELECT * FROM refunds WHERE id=?", (rid,)))

    def decide_refund(self, refund_id: int, approve: bool, decided_by: str) -> dict:
        r = self.db.one("SELECT * FROM refunds WHERE id=?", (refund_id,))
        self.guard.decide(r["approval_id"], approve, decided_by)  # raises unless owner
        self.db.x("UPDATE refunds SET status=?, decided_at=? WHERE id=?",
                  ("approved" if approve else "rejected", now(), refund_id))
        return dict(self.db.one("SELECT * FROM refunds WHERE id=?", (refund_id,)))

    def record_refund_executed(self, refund_id: int, tx_ref: str, decided_by: str) -> None:
        """The owner executes the refund transfer manually (wallet transfers are never automatic)
        and records it here."""
        if decided_by != "owner":
            raise ApprovalRequired("only the owner records executed refunds", 0)
        r = self.db.one("SELECT * FROM refunds WHERE id=?", (refund_id,))
        if r["status"] != "approved":
            raise CommerceError("refund not approved")
        order = self.db.one("SELECT * FROM orders WHERE id=?", (r["order_id"],))
        with self.db.tx():
            self.db.x("UPDATE refunds SET status='executed' WHERE id=?", (refund_id,))
            self.db.x("UPDATE orders SET status='refunded', updated_at=? WHERE id=?", (now(), order["id"]))
            self._ledger("refund", -r["amount"], dict(order), f"refund tx {tx_ref}")
        self.guard.audit("owner", "refund_executed", order["order_key"], True, tx_ref=tx_ref)


def new_secret() -> bytes:
    return os.urandom(32)
