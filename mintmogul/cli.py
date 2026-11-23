"""mintmogul CLI.

  mintmogul cycle [--steps discover,predict,...]   run one autonomous business cycle
  mintmogul status                                 one-screen summary (JSON)
  mintmogul paper-transaction <slug>               end-to-end SIMULATED purchase + delivery
  mintmogul serve [--host H --port P]              run the x402 storefront
  mintmogul run                                    always-on: storefront + hourly cycle + social team
  mintmogul social                                 one social-team tick (read-only unless policy allows)
  mintmogul reset-breaker                          owner: re-arm Moltbook posting after checking failures
  mintmogul approve-product <slug>                 owner: allow an LLM-built product to be listed
  mintmogul autobuild                              build products for current demand now
  mintmogul dashboard                              write var/dashboard.html
  mintmogul approvals | approve <id> | reject <id> owner approval queue
  mintmogul integrity                              database + audit-chain integrity check
"""
from __future__ import annotations

import argparse
import json
import sys
import uuid

from .agents import CEO, Company


def paper_transaction(co: Company, slug: str, buyer: str = "paper-buyer-agent") -> dict:
    p = co.db.one("SELECT * FROM products WHERE slug=? AND status='validated' ORDER BY id DESC LIMIT 1", (slug,))
    if not p:
        raise SystemExit(f"no validated product '{slug}'")
    listing = co.db.one("SELECT * FROM listings WHERE product_id=? AND marketplace='paper'", (p["id"],))
    order = co.commerce.create_order(p["id"], buyer, "paper", f"paper-{uuid.uuid4()}", p["price_usd"], simulated=True,
                                     listing_id=listing["id"] if listing else None)
    receipt = co.paper.issue_receipt(order["order_key"], p["price_usd"], buyer)
    pay = co.commerce.process_payment(order["order_key"], co.paper, receipt)
    dup = co.commerce.process_payment(order["order_key"], co.paper, receipt)  # duplicate webhook
    delivery = co.commerce.deliver(order["order_key"])
    token_ok = bool(co.commerce.check_token(delivery.get("token", ""))) if delivery.get("token") else False
    return {"SIMULATED": True, "notice": "PAPER TRANSACTION: no real money moved; excluded from real revenue",
            "product": f"{slug}@{p['version']}", "order_key": order["order_key"], "payment": pay["status"],
            "duplicate_webhook": dup["status"], "delivery": delivery["status"], "download_token_valid": token_ok,
            "package_sha256": delivery.get("sha256")}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="mintmogul")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("cycle")
    c.add_argument("--steps", default="")
    sub.add_parser("status")
    pt = sub.add_parser("paper-transaction")
    pt.add_argument("slug")
    s = sub.add_parser("serve")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8402)
    sub.add_parser("dashboard")
    sub.add_parser("run")
    sub.add_parser("social")
    sub.add_parser("reset-breaker")
    sub.add_parser("autobuild")
    x = sub.add_parser("record-payout", help="record a marketplace payout that reached you (e.g. Rapid)")
    x.add_argument("market")
    x.add_argument("usd", type=float)
    x.add_argument("--ref", required=True, help="the marketplace's payout id")
    sub.add_parser("markets", help="readiness, listing status and owner to-dos for every market")
    x = sub.add_parser("mcp-server-json", help="server.json for the official MCP Registry (publish with mcp-publisher)")
    x.add_argument("--name", required=True, help="e.g. io.github.<your-github-user>/mintmogul")
    for nm in ("approve-partner", "reject-partner"):
        x = sub.add_parser(nm)
        x.add_argument("id", type=int)
    ap_ = sub.add_parser("approve-product")
    ap_.add_argument("slug")
    sub.add_parser("approvals")
    for name in ("approve", "reject"):
        a = sub.add_parser(name)
        a.add_argument("id", type=int)
    sub.add_parser("integrity")
    a = ap.parse_args(argv)

    if a.cmd == "run":
        from .runtime import main as run_main
        run_main()
        return 0
    if a.cmd == "serve":
        from .server import serve
        serve(a.host, a.port)
        return 0
    co = Company()
    if a.cmd == "cycle":
        steps = [x for x in a.steps.split(",") if x] or None
        out = CEO(co).run_cycle(steps)
    elif a.cmd == "status":
        from .analytics import finance
        out = {"finance": finance(co.db),
               "products": [dict(r) for r in co.db.q("SELECT slug, version, status, quality_score, price_usd, experimental "
                                                     "FROM products ORDER BY slug, id")],
               "listings": [dict(r) for r in co.db.q("SELECT p.slug, l.marketplace, l.status, l.last_error FROM listings l "
                                                     "JOIN products p ON p.id=l.product_id")],
               "sources": [dict(r) for r in co.db.q("SELECT name, status, reliability, last_error FROM sources")],
               "pending_approvals": co.db.one("SELECT COUNT(*) FROM approvals WHERE status='pending'")[0]}
    elif a.cmd == "paper-transaction":
        out = paper_transaction(co, a.slug)
    elif a.cmd == "social":
        from .social.team import Director
        out = Director(co).tick()
    elif a.cmd == "reset-breaker":
        from .social.client import CircuitBreaker, State
        CircuitBreaker(State(co.db), 1).reset_by_owner()
        co.guard.audit("owner", "reset_challenge_breaker", "moltbook", True)
        out = {"breaker": "reset"}
    elif a.cmd in ("approve-partner", "reject-partner"):
        from .broker import Broker
        out = Broker(co).decide(a.id, a.cmd == "approve-partner", "owner")
    elif a.cmd == "mcp-server-json":
        from .protocols import registry_server_json
        out = registry_server_json(co, a.name)
    elif a.cmd == "record-payout":
        from .markets import record_payout
        out = record_payout(co, a.market, a.usd, a.ref)
    elif a.cmd == "markets":
        from .markets import run_all
        out = run_all(co)
    elif a.cmd == "autobuild":
        from .autobuild import autobuild_cycle
        out = autobuild_cycle(co)
    elif a.cmd == "approve-product":
        aid = co.guard.request_approval("owner", "approve_product", {"slug": a.slug})
        co.guard.decide(aid, True, "owner")
        spec = next((s for s in co.registry.catalog_specs if s.slug == a.slug), None)
        out = co.factory.build(spec, {"db": co.db}) if spec else {"error": "unknown product"}
        out = {k: v for k, v in out.items() if k != "gates"}
    elif a.cmd == "dashboard":
        from .dashboard import write
        out = {"written": str(write(co))}
    elif a.cmd == "approvals":
        out = [dict(r) for r in co.db.q("SELECT * FROM approvals WHERE status='pending'")]
    elif a.cmd in ("approve", "reject"):
        co.guard.decide(a.id, a.cmd == "approve", "owner")
        out = {"approval": a.id, "decision": a.cmd}
    elif a.cmd == "integrity":
        out = {"db": co.db.integrity_check(), "audit_chain_valid": co.guard.verify_audit_chain()}
    print(json.dumps(out, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
