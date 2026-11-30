"""Reconcile every commerce target to the API family it actually depends on.

The 99 target records are 90 programs + 9 platform surfaces. They are not 99
independent APIs. This module maps them to reusable provider integrations and
marks program-only/manual enrollment items honestly. It performs no network I/O.
"""
from __future__ import annotations

from typing import Any

# Provider API families. Several programs share the same authenticated API.
PROVIDERS: dict[str, dict[str, Any]] = {
    "amazon_sp_api": {"name": "Amazon Selling Partner API", "auth": "LWA OAuth + AWS signing", "access": "seller/developer approval", "cost": "API access; seller plan and marketplace fees separate", "tier": "owner_credentials"},
    "amazon_creators": {"name": "Amazon Creators API", "auth": "Amazon Associates credentials", "access": "Associates enrollment and qualifying-sales threshold", "cost": "no separate API fee documented; eligibility applies", "tier": "owner_credentials"},
    "amazon_ads": {"name": "Amazon Ads API", "auth": "OAuth + advertising profile", "access": "advertiser account and API approval", "cost": "API access subject to approval; ad spend separate", "tier": "owner_credentials"},
    "walmart_marketplace": {"name": "Walmart Marketplace APIs", "auth": "OAuth 2.0", "access": "approved seller or approved solution provider", "cost": "API access; marketplace fees separate", "tier": "owner_credentials"},
    "walmart_supplier": {"name": "Walmart Supplier APIs", "auth": "supplier-authorized credentials", "access": "Walmart supplier relationship and permissions", "cost": "contract-specific", "tier": "owner_enrollment"},
    "walmart_connect": {"name": "Walmart Connect APIs", "auth": "advertising OAuth", "access": "advertiser account and API access", "cost": "API access; ad spend separate", "tier": "owner_credentials"},
    "walmart_affiliate": {"name": "Walmart Creator / affiliate reporting", "auth": "program account access", "access": "creator/publisher approval", "cost": "commission model", "tier": "owner_enrollment"},
    "ebay_buy_browse": {"name": "eBay Buy/Browse APIs", "auth": "OAuth client credentials", "access": "developer app and API compliance", "cost": "usage limits apply", "tier": "owner_credentials"},
    "ebay_sell": {"name": "eBay Sell APIs", "auth": "OAuth authorization code", "access": "seller consent and scopes", "cost": "usage limits apply", "tier": "owner_credentials"},
    "ebay_partner": {"name": "eBay Partner Network", "auth": "publisher account / reporting API", "access": "publisher approval", "cost": "commission model", "tier": "owner_enrollment"},
    "meta_graph": {"name": "Meta Graph / Commerce APIs", "auth": "Meta OAuth and app permissions", "access": "business, catalog and app review where required", "cost": "API access; advertising spend separate", "tier": "owner_credentials"},
    "target_plus": {"name": "Target Plus partner APIs", "auth": "partner-issued credentials", "access": "invite-only marketplace approval", "cost": "contract-specific", "tier": "owner_enrollment"},
    "tiktok_shop": {"name": "TikTok Shop Partner APIs", "auth": "app key/secret and seller authorization", "access": "seller onboarding and app permissions", "cost": "marketplace and commission fees separate", "tier": "owner_credentials"},
    "etsy_open": {"name": "Etsy Open API v3", "auth": "OAuth 2.0 + API key", "access": "developer app and shop authorization", "cost": "listing and transaction fees separate", "tier": "owner_credentials"},
    "shopify_admin": {"name": "Shopify Admin API", "auth": "OAuth / app access token", "access": "store owner authorization and scopes", "cost": "Shopify plan and transaction fees separate", "tier": "owner_credentials"},
    "cj_dropshipping": {"name": "CJdropshipping supplier API", "auth": "API key/token", "access": "supplier account and API access", "cost": "product, shipping and service costs", "tier": "owner_credentials"},
    "impact": {"name": "impact.com Partnerships API", "auth": "account-specific API credentials", "access": "publisher account and advertiser approvals", "cost": "commission model", "tier": "owner_enrollment"},
    "cj_affiliate": {"name": "CJ Affiliate APIs / product feeds", "auth": "publisher API credentials", "access": "publisher and advertiser approvals", "cost": "commission model", "tier": "owner_enrollment"},
    "awin": {"name": "Awin Publisher APIs / product feeds", "auth": "publisher token", "access": "publisher account and advertiser approvals", "cost": "commission model", "tier": "owner_enrollment"},
    "rakuten": {"name": "Rakuten Advertising APIs", "auth": "Web Services / security token", "access": "publisher account and advertiser approvals", "cost": "commission model", "tier": "owner_enrollment"},
    "flexoffers": {"name": "FlexOffers publisher tools / feeds", "auth": "publisher credentials", "access": "publisher and advertiser approvals", "cost": "commission model", "tier": "owner_enrollment"},
    "avantlink": {"name": "AvantLink publisher API / feeds", "auth": "publisher credentials", "access": "publisher and merchant approvals", "cost": "commission model", "tier": "owner_enrollment"},
    "partnerize": {"name": "Partnerize partner APIs", "auth": "account-issued credentials", "access": "partner approval", "cost": "contract-specific", "tier": "owner_enrollment"},
    "partnerstack": {"name": "PartnerStack partner APIs", "auth": "account-issued credentials", "access": "partner approval", "cost": "commission model", "tier": "owner_enrollment"},
    "skimlinks": {"name": "Skimlinks APIs / link monetization", "auth": "publisher credentials", "access": "publisher approval", "cost": "commission share", "tier": "owner_enrollment"},
    "sovrn": {"name": "Sovrn Commerce APIs", "auth": "publisher credentials", "access": "publisher approval", "cost": "commission share", "tier": "owner_enrollment"},
    "printify": {"name": "Printify API", "auth": "Bearer token", "access": "merchant account and shop authorization", "cost": "production and shipping charged per order", "tier": "owner_credentials"},
    "lulu": {"name": "Lulu Direct API", "auth": "OAuth 2.0", "access": "Lulu account and API credentials", "cost": "print and shipping costs per order", "tier": "owner_credentials"},
    "google_merchant": {"name": "Google Merchant API", "auth": "Google OAuth 2.0 / service account where supported", "access": "Merchant Center account and API access", "cost": "API access; advertising spend separate", "tier": "owner_credentials"},
    "pinterest_catalog": {"name": "Pinterest API / Catalogs", "auth": "OAuth 2.0", "access": "Pinterest business account and app permissions", "cost": "API access; ad spend separate", "tier": "owner_credentials"},
}

SITE_PROVIDER = {
    "Amazon": "amazon_sp_api", "Walmart": "walmart_marketplace",
    "eBay": "ebay_sell", "Facebook": "meta_graph",
    "Target Plus": "target_plus", "TikTok Shop": "tiktok_shop",
    "Etsy": "etsy_open", "Shopify": "shopify_admin",
    "Impact.com affiliate network": "impact", "CJ Affiliate network": "cj_affiliate",
    "Awin affiliate network": "awin", "Rakuten Advertising": "rakuten",
    "FlexOffers": "flexoffers", "AvantLink": "avantlink",
    "Partnerize": "partnerize", "PartnerStack": "partnerstack",
    "Skimlinks": "skimlinks", "Sovrn Commerce": "sovrn",
}

def _provider_for(site: str, program: str, default: str | None) -> str | None:
    n = program.lower()
    if "creator" in n or "associates" in n or "influencer storefront" in n:
        return "amazon_creators" if site == "Amazon" else "walmart_affiliate" if site == "Walmart" else default
    if "ads" in n or "promoted listings" in n or "boosted" in n:
        return "amazon_ads" if site == "Amazon" else "walmart_connect" if site == "Walmart" else default
    if "supplier" in n or "open call" in n or "supplier academy" in n:
        return "walmart_supplier" if site == "Walmart" else default
    if "buy / browse" in n:
        return "ebay_buy_browse"
    if "partner network" in n:
        return "ebay_partner"
    if "dropshipping" in n or "printify" in n:
        return "cj_dropshipping" if site == "CJdropshipping" else default
    return default


def _additional_providers(site: str, program: str) -> list[str]:
    name = program.lower()
    if site == "Shopify" and "free sales channels" in name:
        return ["tiktok_shop", "meta_graph", "google_merchant", "pinterest_catalog"]
    return []


def build_target_map() -> dict[str, Any]:
    from hq.commerce_targets import snapshot
    catalog = snapshot()
    mapped = []
    for target in catalog["targets"]:
        if target["kind"] == "platform_adapter":
            key = {
                "amazon": "amazon_sp_api", "walmart": "walmart_marketplace",
                "ebay": "ebay_sell", "meta": "meta_graph",
                "target_plus": "target_plus", "tiktok_shop": "tiktok_shop",
                "etsy": "etsy_open", "shopify": "shopify_admin",
                "cj_dropshipping": "cj_dropshipping",
            }[target["id"].split(":", 1)[1]]
            mode = "platform_api"
        else:
            key = _provider_for(target["platform"], target["name"], SITE_PROVIDER.get(target["platform"]))
            is_api_program = (
                target.get("activation_path") == "api"
                or "api" in target["name"].lower()
                or "product opportunity explorer" in target["name"].lower()
            )
            mode = "api_backed_program" if key and is_api_program else "program_enrollment_only"
        provider_keys_for_target = list(dict.fromkeys(([key] if key else []) + _additional_providers(target["platform"], target["name"])))
        provider = PROVIDERS.get(key) if key else None
        mapped.append({
            **target,
            "provider_key": key,
            "provider_keys": provider_keys_for_target,
            "provider_names": [PROVIDERS[p]["name"] for p in provider_keys_for_target],
            "provider_name": provider["name"] if provider else None,
            "integration_mode": mode,
            "auth_method": provider["auth"] if provider else "none",
            "access_requirement": provider["access"] if provider else "program enrollment / account setting",
            "cost_model": provider["cost"] if provider else target.get("cost_model", "verify_current_terms"),
            "activation_tier": provider["tier"] if provider else "owner_enrollment",
            "implementation_status": "inventory_only",
            "enabled": False,
            "write_access": False,
        })
    provider_keys = sorted({key for row in mapped for key in row["provider_keys"]})
    return {
        "target_count": len(mapped),
        "program_count": sum(r["kind"] == "program" for r in mapped),
        "platform_adapter_count": sum(r["kind"] == "platform_adapter" for r in mapped),
        "provider_api_family_count": len(provider_keys),
        "mapped_api_target_count": sum(r["integration_mode"] in {"platform_api", "api_backed_program"} for r in mapped),
        "provider_mapped_target_count": sum(bool(r["provider_keys"]) for r in mapped),
        "program_only_count": sum(r["integration_mode"] == "program_enrollment_only" for r in mapped),
        "enabled_count": 0,
        "write_enabled_count": 0,
        "providers": {key: PROVIDERS[key] for key in provider_keys},
        "targets": mapped,
    }
