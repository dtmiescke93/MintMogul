"""Central, credential-safe inventory for future external integrations.

This module is deliberately passive: it never makes network calls, enables a provider,
or exposes secret values. A provider is only "configured" when all declared environment
variables are present; that is not proof that credentials work or that access is approved.
"""
from __future__ import annotations

import os
import sqlite3
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable

DATA = Path(os.environ.get("MINTMOGUL_DATA", "/data"))
DB_PATH = Path(os.environ.get("GOLDLOOP_INTEGRATION_DB", DATA / "integration_health.sqlite3"))


@dataclass(frozen=True)
class IntegrationSpec:
    key: str
    category: str
    secret_env: tuple[str, ...] = ()
    adapter_path: str | None = None
    auth_mode: str = "none"
    enabled_by_default: bool = False
    notes: str = ""


# Inventory records are architecture metadata, not active integrations. Keep this list
# aligned with the actual code and deployment secret references as those are audited.
SPECS = (
    IntegrationSpec("gemini", "ai", ("GEMINI_API_KEY", "GOOGLE_API_KEY"), "hq.freebrain", "api_key"),
    IntegrationSpec("groq", "ai", ("GROQ_API_KEY",), "hq.freebrain", "api_key"),
    IntegrationSpec("cerebras", "ai", ("CEREBRAS_API_KEY",), "hq.freebrain", "api_key"),
    IntegrationSpec("sambanova", "ai", ("SAMBANOVA_API_KEY",), "hq.freebrain", "api_key"),
    IntegrationSpec("nvidia", "ai", ("NVIDIA_API_KEY",), "hq.freebrain", "api_key"),
    IntegrationSpec("mistral", "ai", ("MISTRAL_API_KEY",), "hq.freebrain", "api_key"),
    IntegrationSpec("deepseek", "ai_metered", ("DEEPSEEK_API_KEY",), "hq.freebrain", "api_key",
                    notes="Optional metered DeepSeek API. Requires DEEPSEEK_ENABLED=true; disabled by default. Not a free API tier."),
    IntegrationSpec("openrouter", "ai", ("OPENROUTER_API_KEY", "FREE_LLM_API_KEY"), "hq.freebrain", "api_key"),
    IntegrationSpec("cohere", "ai", ("COHERE_API_KEY",), None, "api_key"),
    IntegrationSpec("huggingface", "ai", ("HUGGINGFACE_API_KEY",), None, "api_key"),
    IntegrationSpec("zai", "ai", ("ZAI_API_KEY",), "hq.freebrain", "api_key"),
    IntegrationSpec("ollama", "ai", (), "hq.freebrain", "local_endpoint"),
    IntegrationSpec("longcat", "ai", ("LONGCAT_API_KEY",), None, "api_key"),
    IntegrationSpec("openai", "ai", ("OPENAI_API_KEY",), None, "api_key"),
    IntegrationSpec("anthropic", "ai", ("ANTHROPIC_API_KEY",), None, "api_key"),
    IntegrationSpec("together", "ai", ("TOGETHER_API_KEY",), None, "api_key"),
    IntegrationSpec("cloudflare_workers_ai", "ai", ("CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN"), None, "api_token"),
    IntegrationSpec("replicate", "ai_media", ("REPLICATE_API_TOKEN",), None, "api_token"),
    IntegrationSpec("muapi", "ai_media", ("MUAPI_API_KEY",), None, "api_key"),
    IntegrationSpec("tavily", "research", ("TAVILY_API_KEY",), None, "api_key"),
    IntegrationSpec("google_search", "research", ("GOOGLE_SEARCH_API_KEY", "GOOGLE_SEARCH_ENGINE_ID"), None, "api_key"),
    IntegrationSpec("rapidapi", "research", ("RAPIDAPI_KEY",), None, "api_key"),
    IntegrationSpec("youtube", "research_media", ("YOUTUBE_API_KEY",), None, "api_key"),
    IntegrationSpec("github", "developer", ("GITHUB_TOKEN",), None, "token"),
    IntegrationSpec("moltbook", "community", ("MOLTBOOK_API_KEY",), None, "api_key"),
    IntegrationSpec("zapier", "automation", ("ZAPIER_MCP_TOKEN",), "hq.bridges", "bearer"),
    IntegrationSpec("composio", "automation", ("COMPOSIO_API_KEY",), "hq.bridges", "api_key"),
    IntegrationSpec("n8n", "automation", ("N8N_WEBHOOK_URL",), "midas.midas.n8n", "webhook"),
    IntegrationSpec("ntfy", "notifications", ("NTFY_TOPIC",), None, "topic"),
    IntegrationSpec("coinbase_cdp", "payments", ("CDP_API_KEY_ID", "CDP_API_KEY_SECRET"), None, "key_pair"),
    IntegrationSpec("shopify", "commerce", ("SHOPIFY_STORE", "SHOPIFY_TOKEN"), "hq.commerce_adapters", "token"),
    IntegrationSpec("ebay", "commerce", ("EBAY_CLIENT_ID", "EBAY_CLIENT_SECRET", "EBAY_REFRESH_TOKEN", "EBAY_FULFILLMENT_POLICY", "EBAY_PAYMENT_POLICY", "EBAY_RETURN_POLICY", "EBAY_LOCATION_KEY"), "hq.commerce_adapters", "oauth"),
    IntegrationSpec("etsy", "commerce", ("ETSY_API_KEY", "ETSY_TOKEN", "ETSY_SHOP_ID", "ETSY_TAXONOMY_ID"), "hq.commerce_adapters", "oauth"),
    IntegrationSpec("gumroad", "commerce", ("GUMROAD_TOKEN",), "midas.midas.connectors", "token"),
    IntegrationSpec("amazon_sp_api", "commerce", ("AMAZON_SP_CLIENT_ID", "AMAZON_SP_CLIENT_SECRET", "AMAZON_SP_REFRESH_TOKEN", "AMAZON_SELLER_ID"), "hq.commerce_adapters", "oauth"),
    IntegrationSpec("walmart", "commerce", ("WALMART_CLIENT_ID", "WALMART_CLIENT_SECRET"), "hq.commerce_adapters", "oauth"),
    IntegrationSpec("printify", "commerce", ("PRINTIFY_TOKEN", "PRINTIFY_SHOP_ID"), "midas.midas.connectors", "token"),
    IntegrationSpec("lulu", "commerce", ("LULU_CLIENT_KEY", "LULU_CLIENT_SECRET"), None, "oauth"),
    IntegrationSpec("cj_dropshipping", "commerce", ("CJ_DROPSHIP_KEY",), "hq.commerce_adapters", "api_key"),
    IntegrationSpec("cloudflare", "hosting", ("CLOUDFLARE_API_TOKEN",), None, "api_token"),
    IntegrationSpec("fly_io", "hosting", ("FLY_API_TOKEN",), None, "token"),
    IntegrationSpec("smtp", "communications", ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD"), None, "credentials"),
    IntegrationSpec("wordpress", "publishing", ("WORDPRESS_URL", "WORDPRESS_USERNAME", "WORDPRESS_APP_PASSWORD"), None, "app_password"),
    IntegrationSpec("freelancer", "services", ("FREELANCER_API_KEY",), None, "api_key"),
    IntegrationSpec("meta", "marketing", ("META_ACCESS_TOKEN", "META_CATALOG_ID"), "midas.midas.connectors", "oauth"),
    IntegrationSpec("pinterest", "marketing", ("PINTEREST_ACCESS_TOKEN",), None, "oauth"),
    IntegrationSpec("pexels", "media", ("PEXELS_API_KEY",), None, "api_key"),
    IntegrationSpec("pixabay", "media", ("PIXABAY_API_KEY",), None, "api_key"),
    IntegrationSpec("freesound", "media", ("FREESOUND_API_KEY",), None, "oauth"),
    IntegrationSpec("grok_x", "x_intelligence", ("XAI_API_KEY",), "hq.grok_x", "bearer", notes="Separate metered X intelligence; disabled until GROK_X_ENABLED=true."),
    IntegrationSpec("amazon_creators", "affiliate_commerce", ("AMAZON_CREATORS_CLIENT_ID", "AMAZON_CREATORS_CLIENT_SECRET", "AMAZON_ASSOCIATES_TAG"), None, "oauth", notes="Amazon Creators API; requires Associates eligibility and approved credentials."),
    IntegrationSpec("amazon_ads", "advertising", ("AMAZON_ADS_CLIENT_ID", "AMAZON_ADS_CLIENT_SECRET", "AMAZON_ADS_REFRESH_TOKEN", "AMAZON_ADS_PROFILE_ID"), None, "oauth", notes="Read/reporting scope first; ad spend and campaign writes remain separately gated."),
    IntegrationSpec("walmart_supplier", "supplier", ("WALMART_SUPPLIER_CLIENT_ID", "WALMART_SUPPLIER_CLIENT_SECRET"), None, "oauth", notes="Requires a Walmart supplier relationship and authorized scopes."),
    IntegrationSpec("walmart_connect", "advertising", ("WALMART_CONNECT_CLIENT_ID", "WALMART_CONNECT_CLIENT_SECRET"), None, "oauth", notes="Advertising reporting; campaign changes and spend remain separately gated."),
    IntegrationSpec("walmart_affiliate", "affiliate_commerce", ("WALMART_CREATOR_TOKEN",), None, "token", notes="Publisher/creator account approval required."),
    IntegrationSpec("ebay_buy_browse", "market_research", ("EBAY_CLIENT_ID", "EBAY_CLIENT_SECRET"), None, "oauth", notes="Public catalog search and Browse API family; subject to developer limits."),
    IntegrationSpec("ebay_partner", "affiliate_commerce", ("EBAY_PARTNER_CAMPAIGN_ID", "EBAY_PARTNER_TOKEN"), None, "token", notes="Partner Network publisher approval required."),
    IntegrationSpec("target_plus", "commerce", ("TARGET_PLUS_CLIENT_ID", "TARGET_PLUS_CLIENT_SECRET"), None, "oauth", notes="Invite-only partner access; remain disabled until approved."),
    IntegrationSpec("tiktok_shop", "commerce", ("TIKTOK_SHOP_APP_KEY", "TIKTOK_SHOP_APP_SECRET", "TIKTOK_SHOP_ACCESS_TOKEN"), None, "oauth", notes="Seller/app approval and seller authorization required."),
    IntegrationSpec("impact", "affiliate_network", ("IMPACT_ACCOUNT_SID", "IMPACT_AUTH_TOKEN"), None, "basic_auth", notes="Publisher approval and advertiser partnership approval required."),
    IntegrationSpec("cj_affiliate", "affiliate_network", ("CJ_AFFILIATE_API_KEY",), None, "api_key", notes="Distinct from CJdropshipping supplier API; publisher approval required."),
    IntegrationSpec("awin", "affiliate_network", ("AWIN_PUBLISHER_TOKEN", "AWIN_PUBLISHER_ID"), None, "token", notes="Publisher account and advertiser approvals required."),
    IntegrationSpec("rakuten", "affiliate_network", ("RAKUTEN_WEB_SERVICE_TOKEN", "RAKUTEN_SID"), None, "token", notes="Publisher account access and advertiser approvals required."),
    IntegrationSpec("flexoffers", "affiliate_network", ("FLEXOFFERS_API_KEY",), None, "api_key", notes="Publisher approval and feed access required."),
    IntegrationSpec("avantlink", "affiliate_network", ("AVANTLINK_API_KEY", "AVANTLINK_MERCHANT_ID"), None, "api_key", notes="Publisher and merchant approval required."),
    IntegrationSpec("partnerize", "affiliate_network", ("PARTNERIZE_API_KEY", "PARTNERIZE_PARTNER_ID"), None, "api_key", notes="Partner account-issued credentials required."),
    IntegrationSpec("partnerstack", "affiliate_network", ("PARTNERSTACK_API_KEY",), None, "api_key", notes="Partner approval required; exact API scopes depend on account."),
    IntegrationSpec("skimlinks", "affiliate_network", ("SKIMLINKS_PUBLISHER_ID", "SKIMLINKS_API_KEY"), None, "api_key", notes="Publisher approval required."),
    IntegrationSpec("sovrn", "affiliate_network", ("SOVRN_API_KEY", "SOVRN_PUBLISHER_ID"), None, "api_key", notes="Publisher approval required."),
    IntegrationSpec("google_merchant", "commerce_channel", ("GOOGLE_MERCHANT_CLIENT_ID", "GOOGLE_MERCHANT_CLIENT_SECRET", "GOOGLE_MERCHANT_REFRESH_TOKEN", "GOOGLE_MERCHANT_ACCOUNT_ID"), None, "oauth", notes="Google Merchant Center account and OAuth authorization required."),
    IntegrationSpec("pinterest_catalog", "commerce_channel", ("PINTEREST_ACCESS_TOKEN", "PINTEREST_BUSINESS_ID"), None, "oauth", notes="Pinterest business account and catalog permissions required."),
)


class IntegrationRegistry:
    """Registry + durable probe history. No provider is called by this class."""

    def __init__(self, specs: Iterable[IntegrationSpec] = SPECS, db_path: str | Path = DB_PATH):
        specs = tuple(specs)
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._specs = {s.key: s for s in specs}
        if len(self._specs) != len(specs):
            raise ValueError("duplicate integration key")
        self._init_db()

    def _connect(self):
        con = sqlite3.connect(str(self.db_path), timeout=15)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA busy_timeout=15000")
        return con

    def _init_db(self):
        with self._connect() as con:
            con.execute("""CREATE TABLE IF NOT EXISTS integration_health (
                integration_key TEXT PRIMARY KEY,
                status TEXT NOT NULL DEFAULT 'unknown',
                last_checked REAL,
                last_success REAL,
                last_failure REAL,
                latency_ms REAL,
                consecutive_failures INTEGER NOT NULL DEFAULT 0,
                error_class TEXT
            )""")

    def register(self, spec: IntegrationSpec) -> None:
        if spec.key in self._specs:
            raise ValueError(f"integration already registered: {spec.key}")
        if not spec.key or not spec.category:
            raise ValueError("integration key and category are required")
        self._specs[spec.key] = spec

    def record_probe(self, key: str, ok: bool, latency_ms: float | None = None,
                     error_class: str | None = None, checked_at: float | None = None) -> None:
        if key not in self._specs:
            raise KeyError(key)
        now = float(checked_at if checked_at is not None else time.time())
        with self._connect() as con:
            row = con.execute("SELECT consecutive_failures,last_success,last_failure FROM integration_health WHERE integration_key=?", (key,)).fetchone()
            failures = 0 if ok else (int(row["consecutive_failures"]) + 1 if row else 1)
            last_success = now if ok else (row["last_success"] if row else None)
            last_failure = now if not ok else (row["last_failure"] if row else None)
            con.execute("""INSERT INTO integration_health
                (integration_key,status,last_checked,last_success,last_failure,latency_ms,consecutive_failures,error_class)
                VALUES(?,?,?,?,?,?,?,?)
                ON CONFLICT(integration_key) DO UPDATE SET
                status=excluded.status,last_checked=excluded.last_checked,last_success=excluded.last_success,
                last_failure=excluded.last_failure,latency_ms=excluded.latency_ms,
                consecutive_failures=excluded.consecutive_failures,error_class=excluded.error_class""",
                (key, "healthy" if ok else "failed", now, last_success, last_failure,
                 max(0.0, float(latency_ms)) if latency_ms is not None else None, failures,
                 None if ok else (error_class or "ProbeFailed")[:120]))

    def snapshot(self) -> list[dict]:
        with self._connect() as con:
            health = {r["integration_key"]: dict(r) for r in con.execute("SELECT * FROM integration_health")}
        result = []
        for spec in sorted(self._specs.values(), key=lambda x: (x.category, x.key)):
            row = health.get(spec.key, {})
            missing = [name for name in spec.secret_env if not os.environ.get(name)]
            result.append({
                **asdict(spec),
                "secret_env": list(spec.secret_env),
                "configured": not missing if spec.secret_env else False,
                "missing_secret_names": missing,
                "enabled": False,
                "health": row.get("status", "unknown"),
                "last_checked": row.get("last_checked"),
                "last_success": row.get("last_success"),
                "last_failure": row.get("last_failure"),
                "latency_ms": row.get("latency_ms"),
                "consecutive_failures": row.get("consecutive_failures", 0),
                "error_class": row.get("error_class"),
            })
        return result

    def summary(self) -> dict:
        rows = self.snapshot()
        return {
            "total_registered": len(rows),
            "configured_credentials": sum(1 for r in rows if r["configured"]),
            "unconfigured": sum(1 for r in rows if not r["configured"]),
            "healthy_probes": sum(1 for r in rows if r["health"] == "healthy"),
            "failed_probes": sum(1 for r in rows if r["health"] == "failed"),
            "untested": sum(1 for r in rows if r["health"] == "unknown"),
            "enabled": sum(1 for r in rows if r["enabled"]),
            "network_calls_made": 0,
        }
