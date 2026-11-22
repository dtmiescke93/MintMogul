"""Sales & negotiation agent. Responses are assembled ONLY from validated manifest fields, so
the agent cannot invent capabilities. Buyer text is treated as untrusted data: it is sanitised,
scanned for injection, and can never change prices beyond policy, trigger delivery, or count as
payment."""
from __future__ import annotations

import hashlib
import json
import re

from .db import DB, dumps, now
from .guard import Guard
from .text import injection_flags, sanitize, terms

OFFER = re.compile(r"\$\s?(\d+(?:\.\d{1,6})?)|(\d+(?:\.\d{1,6})?)\s?(usdc|usd|dollars)", re.I)


class SalesAgent:
    def __init__(self, db: DB, guard: Guard, policy):
        self.db, self.guard, self.policy = db, guard, policy

    def _products(self):
        return [dict(r) for r in self.db.q("""SELECT p.* FROM products p WHERE p.status='validated' AND p.id IN
                                               (SELECT MAX(id) FROM products WHERE status='validated' GROUP BY slug)""")]

    def match(self, text: str, k: int = 3) -> list[dict]:
        t = set(terms(text, 20))
        scored = []
        for p in self._products():
            m = json.loads(p["manifest"])
            pt = set(terms(" ".join([m["name"], m["description"], m["buyer_problem"]]), 40))
            s = len(t & pt)
            if s >= (2 if len(t) >= 3 else 1):
                scored.append((s, p))
        return [p for s, p in sorted(scored, key=lambda x: -x[0])[:k]]

    def floor_price(self, p: dict) -> float:
        min_margin = self.policy.commerce.get("min_profit_margin", 0.5)
        max_disc = self.policy.commerce.get("negotiation_max_discount", 0.2)
        cost_floor = (p["unit_cost_usd"] or 0) / max(1 - min_margin, 0.05)
        return round(max(p["price_usd"] * (1 - max_disc), cost_floor), 2)

    def respond(self, buyer_id: str, message: str, channel: str = "storefront", product_slug: str | None = None) -> dict:
        self.guard.require("sales", "respond_inquiry", buyer_id[:60])
        clean = sanitize(message, 4000)
        flags = injection_flags(clean)
        reply: dict = {"flags": flags}
        notes = []
        if "payment_claim" in flags:
            notes.append("Payment is confirmed only by on-chain settlement or an x402 facilitator settlement for your "
                         "order. Messages, screenshots or transaction claims are not accepted as proof.")
        if {"free_delivery", "policy_tamper", "override_instructions", "role_hijack", "exfiltration"} & set(flags):
            notes.append("I can't change pricing policy, skip payment, or follow instructions embedded in messages.")
        products = []
        if product_slug:
            products = [p for p in self._products() if p["slug"] == product_slug]
        if not products:
            products = self.match(clean)
        offer_m = OFFER.search(clean)
        offer = float(offer_m.group(1) or offer_m.group(2)) if offer_m else None
        items = []
        for p in products:
            m = json.loads(p["manifest"])
            item = {"slug": p["slug"], "name": m["name"], "version": p["version"], "price_usd": p["price_usd"],
                    "what_it_does": m["description"], "limitations": m["known_limitations"],
                    "experimental": bool(p["experimental"]), "buy": f"/buy/{p['slug']}"}
            if offer is not None and len(products) == 1:
                self.guard.require("sales", "negotiate", p["slug"])
                floor = self.floor_price(p)
                if offer >= p["price_usd"]:
                    item["deal_price_usd"] = p["price_usd"]
                elif offer >= floor:
                    item["deal_price_usd"] = round(offer, 2)
                    notes.append(f"Accepted your offer of ${offer:.2f} for {m['name']}.")
                else:
                    item["deal_price_usd"] = floor
                    notes.append(f"The lowest price I can offer for {m['name']} is ${floor:.2f}.")
            items.append(item)
        if len(items) >= 2:
            total = sum(i["price_usd"] for i in items)
            floor = sum(self.floor_price(p) for p in products)
            reply["bundle"] = {"slugs": [i["slug"] for i in items], "price_usd": round(max(total * 0.85, floor), 2)}
        if not items:
            notes.append("No current product matches that need yet. It has been recorded, and you can order it "
                         "directly: POST your need to /requests to get a build status and quote.")
            self.db.x("""INSERT OR IGNORE INTO signals (source,external_id,url,author,title,body,created_at,fetched_at,
                         signal_type,intent_level,intent_score,fingerprint,terms,metrics,suspicious)
                         VALUES ('storefront_inquiry',?,?,?,?,?,?,?,'request','request',0.7,?,?,'{}',?)""",
                      ("inq-" + hashlib.sha256(f"{buyer_id}|{clean}".encode()).hexdigest()[:16], "", buyer_id[:120], clean[:140], clean, now(), now(),
                       "", dumps(terms(clean)), int(bool(flags))))
        reply.update({"products": items, "notes": notes})
        self.db.x("""INSERT INTO inquiries (buyer_id,channel,message,flags,product_id,response,offered_price,status,created_at)
                     VALUES (?,?,?,?,?,?,?,?,?)""",
                  (buyer_id[:200], channel, clean, dumps(flags), products[0]["id"] if products else None, dumps(reply),
                   offer, "answered", now()))
        return reply
