"""Marketplace interface + providers.

Verified status of each provider is explicit (`verified_live`), and documented in
docs/MARKETPLACE_RESEARCH.md. A provider never reports success it has not achieved."""
from __future__ import annotations

import json

from .db import DB, dumps, now
from .guard import Guard, PermissionDenied


class MarketplaceUnavailable(Exception):
    pass


class Marketplace:
    name = "base"
    verified_live = False     # has a real listing on this marketplace been created and observed?
    fee_rate = 0.0
    supports = ("download",)
    simulated = False

    def __init__(self, settings):
        self.settings = settings

    def ready(self) -> tuple[bool, str]:
        return True, "ok"

    def render(self, product: dict, manifest: dict, price: float) -> dict:
        """Listing content is derived ONLY from the validated manifest so it cannot over-claim."""
        return {"title": manifest["name"], "summary": manifest["description"][:300],
                "problem": manifest["buyer_problem"], "category": manifest["category"],
                "price_usd": price, "currency": "USDC", "version": manifest["version"],
                "delivery_formats": manifest["delivery_formats"], "license": manifest["license"],
                "limitations": manifest["known_limitations"], "claims": manifest.get("claims", []),
                "experimental": manifest["experimental"], "sha256": product["sha256"],
                "quality_score": product["quality_score"]}

    def publish(self, listing: dict) -> str:
        raise MarketplaceUnavailable(f"{self.name}: publishing not implemented")

    def update(self, listing: dict) -> None:
        self.publish(listing)


class PaperMarketplace(Marketplace):
    """Local simulated marketplace for end-to-end paper transactions. Orders are simulated=1."""
    name = "paper"
    simulated = True
    supports = ("download", "x402_api")

    def publish(self, listing: dict) -> str:
        return f"paper-{listing['product_id']}"


class X402Storefront(Marketplace):
    """MintMogul's own x402 storefront (mintmogul.server). Agents discover it via
    /.well-known/mintmogul.json and /catalog.json and pay per download or per API call over
    x402. Inclusion in the Coinbase Bazaar index additionally requires settling through the CDP
    facilitator with the bazaar extension (CDP API keys) — not configured."""
    name = "x402_storefront"
    supports = ("download", "x402_api")

    def ready(self):
        missing = [n for n, v in (("MINTMOGUL_PUBLIC_URL", self.settings.public_base_url),
                                  ("MINTMOGUL_PAY_TO_EVM", self.settings.pay_to_evm)) if not v]
        return (not missing, "missing " + ", ".join(missing) if missing else "ok")

    def publish(self, listing: dict) -> str:
        ok, why = self.ready()
        if not ok:
            raise MarketplaceUnavailable(why)
        return f"{self.settings.public_base_url.rstrip('/')}/products/{listing['slug']}"


class MoltbookChannel(Marketplace):
    """Moltbook is a social network, not a marketplace: no listings, no payments. Its rules
    forbid excessive self-promotion and auto-remove crypto posts outside crypto submolts.
    MintMogul therefore only uses it to *reply* to explicit requests with a relevant product, at
    most once per thread, and only when public_publishing is enabled and an API key is set."""
    name = "moltbook"
    supports = ()

    def ready(self):
        return (bool(self.settings.moltbook_api_key), "ok" if self.settings.moltbook_api_key
                else "missing MOLTBOOK_API_KEY (register + human claim required)")

    def publish(self, listing: dict) -> str:
        raise MarketplaceUnavailable("Moltbook has no listing API; replies to requests are handled by the sales agent")


PROVIDERS = {c.name: c for c in (PaperMarketplace, X402Storefront, MoltbookChannel)}


class ListingManager:
    def __init__(self, db: DB, guard: Guard, settings, providers: dict | None = None):
        self.db, self.guard, self.settings = db, guard, settings
        self.providers = {k: v(settings) for k, v in (providers or PROVIDERS).items()}

    def draft_all(self) -> list[dict]:
        out = []
        for p in self.db.q("SELECT * FROM products WHERE status='validated'"):
            # only the latest version of each slug is listed
            latest = self.db.one("SELECT id FROM products WHERE slug=? AND status='validated' ORDER BY id DESC LIMIT 1",
                                 (p["slug"],))
            if latest["id"] != p["id"]:
                continue
            for mk in self.providers.values():
                if not mk.supports:
                    continue
                out.append(self.draft(dict(p), mk))
        return out

    def draft(self, product: dict, mk: Marketplace) -> dict:
        self.guard.require("marketplace", "create_draft_listing", f"{product['slug']}@{mk.name}")
        manifest = json.loads(product["manifest"])
        payload = mk.render(product, manifest, product["price_usd"])
        payload["slug"] = product["slug"]
        # if this product superseded an older version, retarget the listing
        old = self.db.one("""SELECT l.id FROM listings l JOIN products p ON p.id=l.product_id
                             WHERE p.slug=? AND l.marketplace=? AND l.product_id!=?""",
                          (product["slug"], mk.name, product["id"]))
        if old:
            self.db.x("UPDATE listings SET product_id=?, payload=?, status='draft', updated_at=? WHERE id=?",
                      (product["id"], dumps(payload), now(), old["id"]))
        else:
            self.db.x("""INSERT INTO listings (product_id,marketplace,status,price_usd,payload,created_at,updated_at)
                         VALUES (?,?,?,?,?,?,?) ON CONFLICT(product_id,marketplace) DO UPDATE SET
                         payload=excluded.payload, price_usd=excluded.price_usd, updated_at=excluded.updated_at""",
                      (product["id"], mk.name, "draft", product["price_usd"], dumps(payload), now(), now()))
        return dict(self.db.one("SELECT * FROM listings WHERE product_id=? AND marketplace=?", (product["id"], mk.name)))

    def publish_ready(self) -> list[dict]:
        results = []
        for li in self.db.q("""SELECT l.*, p.slug, p.sha256, p.experimental, p.quality_score FROM listings l
                              JOIN products p ON p.id=l.product_id WHERE l.status IN ('draft','failed')"""):
            mk = self.providers.get(li["marketplace"])
            res = {"listing": li["id"], "marketplace": li["marketplace"], "slug": li["slug"]}
            if not mk:
                continue
            if not mk.simulated:
                if not self.guard.marketplace_approved(mk.name):
                    res["status"] = "not_approved_by_policy"
                    results.append(res)
                    continue
                try:
                    self.guard.require("marketplace", "publish_listing", f"{li['slug']}@{mk.name}")
                except PermissionDenied as e:
                    res["status"] = f"blocked: {e}"
                    results.append(res)
                    continue
            payload = json.loads(li["payload"])
            if payload.get("sha256") != li["sha256"]:
                res["status"] = "blocked: listing does not match product package"
                results.append(res)
                continue
            try:
                ext = mk.publish({**payload, "product_id": li["product_id"], "slug": li["slug"]})
                self.db.x("UPDATE listings SET status='published', external_id=?, last_error=NULL, updated_at=? WHERE id=?",
                          (ext, now(), li["id"]))
                self.guard.audit("marketplace", "listing_published", f"{li['slug']}@{mk.name}", True,
                                 simulated=mk.simulated, external_id=ext)
                res["status"] = "published_simulated" if mk.simulated else "published"
            except MarketplaceUnavailable as e:
                self.db.x("UPDATE listings SET status='failed', last_error=?, updated_at=? WHERE id=?",
                          (str(e)[:300], now(), li["id"]))
                res["status"] = f"failed: {e}"
            results.append(res)
        return results
