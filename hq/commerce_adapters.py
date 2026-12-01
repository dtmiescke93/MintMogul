"""Read-only facades for existing MIDAS commerce connectors.

These facades deliberately expose only read operations to HQ's adapter runtime.
Provider terms and owner read-only approval remain false until explicitly reviewed.
No connector is instantiated with network side effects and no request runs at import.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Mapping

from hq.adapter_contract import AdapterSpec, PermanentIntegrationError

_ROOT = Path(__file__).resolve().parent.parent
_MIDAS_PATH = str(_ROOT / "midas")
if _MIDAS_PATH not in sys.path:
    sys.path.insert(0, _MIDAS_PATH)

from midas import connectors  # noqa: E402


class ConnectorReadAdapter:
    """Expose a small allowlist of connector methods as HQ read operations."""

    key = ""
    required_env: tuple[str, ...] = ()
    operations: tuple[str, ...] = ()
    connector_class: type | None = None

    def __init__(self, connector: Any | None = None) -> None:
        if self.connector_class is None:
            raise TypeError("connector_class must be configured")
        self.connector = connector if connector is not None else self.connector_class()
        self.spec = AdapterSpec(
            key=self.key,
            version="1",
            required_env=self.required_env,
            read_operations=self.operations,
            read_only=True,
            terms_reviewed=False,
            approved_read_only=False,
            rate_limit_per_minute=30,
        )

    def healthcheck(self, *, timeout: float) -> Mapping[str, Any]:
        del timeout
        return {
            "configured": bool(self.connector.configured()),
            "network_probe_performed": False,
            "approval_required": True,
        }

    def read(self, operation: str, params: Mapping[str, Any], *, timeout: float) -> Any:
        del timeout
        if operation not in self.operations:
            raise PermanentIntegrationError("operation is not allow-listed")
        if operation == "sales_since":
            value = params.get("since")
            if not isinstance(value, str) or not value:
                raise ValueError("sales_since requires a non-empty since value")
            return self.connector.sales_since(value)
        if operation == "recommendations":
            return self.connector.recommendations(limit=int(params.get("limit", 50)))
        if operation == "restock":
            return self.connector.restock(limit=int(params.get("limit", 30)))
        if operation == "search":
            keyword = params.get("keyword")
            if not isinstance(keyword, str) or not keyword.strip():
                raise ValueError("search requires a non-empty keyword")
            return self.connector.search(keyword.strip())
        if operation == "feed_status":
            feed_id = params.get("feed_id")
            if not isinstance(feed_id, str) or not feed_id:
                raise ValueError("feed_status requires a feed_id")
            return self.connector.feed_status(feed_id)
        raise PermanentIntegrationError("operation has no read implementation")


class ShopifyReadAdapter(ConnectorReadAdapter):
    key = "shopify"
    required_env = ("SHOPIFY_STORE", "SHOPIFY_TOKEN")
    operations = ("sales_since",)
    connector_class = connectors.Shopify


class EtsyReadAdapter(ConnectorReadAdapter):
    key = "etsy"
    required_env = ("ETSY_API_KEY", "ETSY_TOKEN", "ETSY_SHOP_ID", "ETSY_TAXONOMY_ID")
    operations = ("sales_since",)
    connector_class = connectors.Etsy


class AmazonSPReadAdapter(ConnectorReadAdapter):
    key = "amazon_sp_api"
    required_env = ("AMAZON_SP_CLIENT_ID", "AMAZON_SP_CLIENT_SECRET", "AMAZON_SP_REFRESH_TOKEN", "AMAZON_SELLER_ID")
    operations = ("sales_since",)
    connector_class = connectors.AmazonSP


class WalmartReadAdapter(ConnectorReadAdapter):
    key = "walmart"
    required_env = ("WALMART_CLIENT_ID", "WALMART_CLIENT_SECRET")
    operations = ("sales_since", "recommendations", "restock", "feed_status")
    connector_class = connectors.Walmart


class EbayReadAdapter(ConnectorReadAdapter):
    key = "ebay"
    required_env = (
        "EBAY_CLIENT_ID", "EBAY_CLIENT_SECRET", "EBAY_REFRESH_TOKEN",
        "EBAY_FULFILLMENT_POLICY", "EBAY_PAYMENT_POLICY", "EBAY_RETURN_POLICY",
        "EBAY_LOCATION_KEY",
    )
    operations = ("sales_since",)
    connector_class = connectors.EBay


class CJDropshippingReadAdapter(ConnectorReadAdapter):
    key = "cj_dropshipping"
    required_env = ("CJ_DROPSHIP_KEY",)
    operations = ("search",)
    connector_class = connectors.CJDropship


# Register ready adapter instances, not classes: AdapterRuntime consumes the instance
# contract (including its immutable spec) and each connector constructor is side-effect free.
READ_ADAPTERS = {
    adapter.key: adapter()
    for adapter in (
        ShopifyReadAdapter,
        EtsyReadAdapter,
        AmazonSPReadAdapter,
        WalmartReadAdapter,
        EbayReadAdapter,
        CJDropshippingReadAdapter,
    )
}
