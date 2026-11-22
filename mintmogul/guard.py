"""Permission guard + hash-chained audit log.

Every meaningful action goes through `Guard.require()` (or `Guard.spend()`), which checks
(1) the agent's role permissions, (2) the owner policy, and records an audit entry whether
the action was allowed or denied. Audit entries are hash-chained so tampering is detectable.
"""
from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta

from .config import Policy
from .db import DB, dumps, now


class PermissionDenied(Exception):
    pass


class ApprovalRequired(PermissionDenied):
    def __init__(self, msg: str, approval_id: int):
        super().__init__(msg)
        self.approval_id = approval_id


# Role -> actions. The CEO can only orchestrate; it cannot itself publish or pay.
ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "ceo": frozenset({"orchestrate", "read"}),
    "discovery": frozenset({"fetch_external", "write_signals", "read"}),
    "market_intel": frozenset({"fetch_external", "read", "write_opportunities"}),
    "prediction": frozenset({"read", "write_opportunities"}),
    "invention": frozenset({"read", "write_opportunities"}),
    "builder": frozenset({"read", "build_product", "write_products"}),
    "qa": frozenset({"read", "validate_product", "write_products"}),
    "marketplace": frozenset({"read", "create_draft_listing", "publish_listing", "write_listings"}),
    "sales": frozenset({"read", "respond_inquiry", "negotiate", "create_order"}),
    "payment": frozenset({"read", "verify_payment", "fetch_external", "request_refund"}),
    "fulfillment": frozenset({"read", "deliver_product"}),
    "finance": frozenset({"read", "write_ledger"}),
    "learning": frozenset({"read", "write_calibration"}),
    "nft": frozenset({"read", "build_product", "mint_nft"}),
    "social": frozenset({"read", "fetch_external", "social_read", "social_comment", "social_post", "social_vote",
                         "social_follow", "write_signals", "respond_inquiry", "negotiate", "create_offer"}),
    "affiliates": frozenset({"read", "affiliate_enroll", "affiliate_accrue", "request_payout"}),
    "owner": frozenset({"*"}),
}

# Actions that additionally need a policy autonomy flag.
POLICY_FLAGS = {
    "fetch_external": "research",
    "write_signals": "demand_discovery",
    "build_product": "product_generation",
    "validate_product": "product_testing",
    "create_draft_listing": "draft_listings",
    "publish_listing": "public_publishing",
    "mint_nft": "nft_minting",
    "wallet_transfer": "wallet_transfers",
    "paid_service": "paid_services",
    "access_private_key": "private_key_access",
    "social_comment": "social_outreach",
    "social_post": "social_outreach",
    "social_vote": "social_outreach",
    "social_follow": "social_outreach",
    "affiliate_enroll": "affiliate_program",
}
# Outward social actions additionally require public_publishing.
REQUIRES_PUBLISHING = {"social_comment", "social_post", "social_vote", "social_follow"}


class Guard:
    def __init__(self, db: DB, policy: Policy):
        self.db = db
        self.policy = policy

    # ---------- audit ----------
    def audit(self, agent: str, action: str, target: str = "", allowed: bool = True, **detail) -> None:
        with self.db.tx():
            last = self.db.one("SELECT hash FROM audit_log ORDER BY id DESC LIMIT 1")
            prev = last["hash"] if last else "genesis"
            ts = now()
            body = dumps({"ts": ts, "agent": agent, "action": action, "target": target,
                          "allowed": allowed, "detail": detail, "prev": prev})
            h = hashlib.sha256(body.encode()).hexdigest()
            self.db.x("INSERT INTO audit_log (ts,agent,action,target,allowed,detail,prev_hash,hash) "
                      "VALUES (?,?,?,?,?,?,?,?)", (ts, agent, action, target, int(allowed), dumps(detail), prev, h))

    def verify_audit_chain(self) -> bool:
        prev = "genesis"
        for r in self.db.q("SELECT * FROM audit_log ORDER BY id"):
            import json
            body = dumps({"ts": r["ts"], "agent": r["agent"], "action": r["action"], "target": r["target"],
                          "allowed": bool(r["allowed"]), "detail": json.loads(r["detail"]), "prev": prev})
            if r["prev_hash"] != prev or hashlib.sha256(body.encode()).hexdigest() != r["hash"]:
                return False
            prev = r["hash"]
        return True

    # ---------- permissions ----------
    def check(self, agent: str, action: str) -> tuple[bool, str]:
        perms = ROLE_PERMISSIONS.get(agent, frozenset())
        if "*" not in perms and action not in perms:
            return False, f"role '{agent}' lacks permission '{action}'"
        if action == "access_private_key":
            return False, "private key access is prohibited"
        flag = POLICY_FLAGS.get(action)
        if flag and not self.policy.allows(flag):
            return False, f"policy flag '{flag}' is disabled"
        if action in REQUIRES_PUBLISHING and not self.policy.allows("public_publishing"):
            return False, "policy flag 'public_publishing' is disabled"
        return True, "ok"

    def require(self, agent: str, action: str, target: str = "", **detail) -> None:
        ok, why = self.check(agent, action)
        self.audit(agent, action, target, ok, reason=why, **detail)
        if not ok:
            raise PermissionDenied(why)

    def marketplace_approved(self, name: str) -> bool:
        return name in self.policy.commerce.get("approved_marketplaces", ())

    def category_approved(self, category: str) -> bool:
        cats = self.policy.commerce.get("approved_categories", ())
        return "*" in cats or category in cats

    # ---------- spending ----------
    def spent_since(self, since: datetime) -> float:
        r = self.db.one("SELECT COALESCE(SUM(amount),0) FROM spend WHERE ts >= ?", (since.isoformat(timespec="seconds"),))
        return float(r[0])

    def spend(self, agent: str, amount: float, category: str, memo: str = "") -> int:
        """Record an expenditure if within limits; otherwise create an approval request."""
        if amount < 0:
            raise ValueError("negative spend")
        s = self.policy.spending
        t = datetime.now(UTC)
        day = self.spent_since(t - timedelta(days=1))
        month = self.spent_since(t - timedelta(days=30))
        problems = []
        if self.policy.autonomy.get("zero_spend_mode", True):
            problems.append("zero_spend_mode is on")
        if not self.policy.allows("paid_services"):
            problems.append("paid_services disabled")
        if amount > s.get("max_single_expenditure", 0):
            problems.append("exceeds max_single_expenditure")
        if day + amount > s.get("max_daily_expenditure", 0):
            problems.append("exceeds max_daily_expenditure")
        if month + amount > s.get("max_monthly_expenditure", 0):
            problems.append("exceeds max_monthly_expenditure")
        if problems:
            aid = self.request_approval(agent, "spend", {"amount": amount, "category": category,
                                                         "memo": memo, "problems": problems})
            self.audit(agent, "spend", category, False, amount=amount, problems=problems, approval_id=aid)
            raise ApprovalRequired("; ".join(problems), aid)
        sid = self.db.x("INSERT INTO spend (ts,amount,category,agent,memo) VALUES (?,?,?,?,?)",
                        (now(), amount, category, agent, memo))
        self.audit(agent, "spend", category, True, amount=amount)
        return sid

    # ---------- approvals ----------
    def request_approval(self, agent: str, action: str, payload: dict) -> int:
        return self.db.x("INSERT INTO approvals (action,payload,requested_by,status,created_at) VALUES (?,?,?,?,?)",
                         (action, dumps(payload), agent, "pending", now()))

    def decide(self, approval_id: int, approve: bool, decided_by: str) -> None:
        if decided_by != "owner":
            self.audit(decided_by, "decide_approval", str(approval_id), False, reason="only owner may decide")
            raise PermissionDenied("only the owner may decide approvals")
        self.db.x("UPDATE approvals SET status=?, decided_at=?, decided_by=? WHERE id=? AND status='pending'",
                  ("approved" if approve else "rejected", now(), decided_by, approval_id))
        self.audit("owner", "decide_approval", str(approval_id), True, approved=approve)
