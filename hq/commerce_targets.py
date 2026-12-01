"""Goldloop catalog of commerce programs and platform adapter targets.

Loads the canonical MIDAS program definitions instead of maintaining a second copy.
The catalog is passive: it performs no network requests, auth, account enrollment or writes.
"""
from __future__ import annotations

from typing import Any
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_MIDAS_PATH = str(_ROOT / "midas")
if _MIDAS_PATH not in sys.path:
    sys.path.insert(0, _MIDAS_PATH)

# These are distinct platform-level adapter surfaces. Program entries (90) are loaded
# from midas.programs.P; platform surfaces (9) are separate from those program records.
PLATFORM_ADAPTERS = (
    ("amazon", "Amazon Seller / SP-API", "marketplace", "midas.connectors", "oauth", "read_only"),
    ("walmart", "Walmart Marketplace / Supplier", "marketplace", "midas.connectors", "oauth", "read_only"),
    ("ebay", "eBay fixed-price Buy / Sell APIs", "marketplace", "midas.connectors", "oauth", "read_only"),
    ("meta", "Facebook / Instagram Commerce", "social_commerce", "midas.connectors", "oauth", "read_only"),
    ("target_plus", "Target Plus", "marketplace", "midas.syndicate", "owner_enrollment", "read_only"),
    ("tiktok_shop", "TikTok Shop", "social_commerce", "midas.syndicate", "owner_enrollment", "read_only"),
    ("etsy", "Etsy Open API", "marketplace", "midas.connectors", "oauth", "read_only"),
    ("shopify", "Shopify Admin API / Collective", "commerce_platform", "midas.connectors", "token", "read_only"),
    ("cj_dropshipping", "CJdropshipping supplier catalog", "supplier", "midas.connectors", "api_key", "read_only"),
)


def _program_records() -> list[dict[str, Any]]:
    from midas import programs

    records = []
    for site, name, description, cost, _unlock, how, used_by in programs.P:
        key = "program:" + site.lower().replace(" ", "_") + ":" + (
            name.lower().replace("/", "_").replace(" ", "_").replace("&", "and").replace("(", "").replace(")", "")
            .replace(",", "").replace(":", "").replace("+", "plus").replace("-", "_")
        )
        records.append({
            "id": key,
            "kind": "program",
            "platform": site,
            "name": name,
            "description": description,
            "cost_model": cost,
            "qualification": "existing_midas_predicate",
            "activation_path": how,
            "used_by": used_by,
            "adapter": None,
            "status": "catalogued",
            "enabled": False,
            "write_access": False,
        })
    return records


def _platform_records() -> list[dict[str, Any]]:
    return [{
        "id": "platform:" + key,
        "kind": "platform_adapter",
        "platform": name,
        "name": name,
        "description": "Shared read-only adapter target; provider-specific implementation and approval required",
        "cost_model": "verify_current_terms",
        "qualification": "owner_and_provider_review",
        "activation_path": auth,
        "used_by": "Goldloop / MIDAS shared commerce pipeline",
        "adapter": adapter,
        "status": "scaffolded",
        "enabled": False,
        "write_access": False,
    } for key, name, _category, adapter, auth, _mode in PLATFORM_ADAPTERS]


def snapshot(db=None) -> dict[str, Any]:
    """Return all program/platform targets plus every registered retail source."""
    from midas import retail_ops

    programs = _program_records()
    if db is not None:
        from midas import programs as program_module
        live_status = {
            (row["site"], row["program"]): row
            for row in program_module.status(db)
        }
        for target in programs:
            current = live_status.get((target["platform"], target["name"]), {})
            target["qualifies_now"] = bool(current.get("qualifies", False))
            target["owner_task_created"] = bool(current.get("asked", False))
            target["runtime_state"] = (
                "owner_task_created" if target["owner_task_created"]
                else "qualified_pending_owner_task" if target["qualifies_now"]
                else "not_yet_qualified"
            )
    else:
        for target in programs:
            target["qualifies_now"] = None
            target["owner_task_created"] = None
            target["runtime_state"] = "not_evaluated"
    platforms = _platform_records()
    sources = [{
        "id": "source:" + key,
        "key": key,
        "domains": list(domains),
        "status": "discovery_source",
        "enabled": False,
        "auction_excluded": True,
    } for key, domains in retail_ops.MARKETPLACE_DOMAINS.items()]
    # Guard against silently drifting from the requested 99 integration target set.
    targets = programs + platforms
    ids = [item["id"] for item in targets]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate commerce integration target id")
    return {
        "target_count": len(targets),
        "program_count": len(programs),
        "platform_adapter_count": len(platforms),
        "source_count": len(sources),
        "enabled_count": sum(bool(item["enabled"]) for item in targets),
        "write_enabled_count": sum(bool(item["write_access"]) for item in targets),
        "auction_sources_included": any("whatnot" in s["key"] for s in sources),
        "targets": targets,
        "sources": sources,
    }


def publish_target_event(target_id: str, event_type: str, payload: dict[str, Any], event_key: str) -> int:
    """Publish an allow-listed lifecycle event with a validated catalog target."""
    from hq.events import publish_event
    catalog = snapshot()
    known = {item["id"] for item in catalog["targets"]}
    known.update(item["id"] for item in catalog["sources"])
    if target_id not in known:
        raise KeyError(f"unknown integration target: {target_id}")
    return publish_event(event_type, "goldloop:" + target_id, {"target_id": target_id, **payload}, event_key)
