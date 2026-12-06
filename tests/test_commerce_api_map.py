"""Coverage tests for the 99-target commerce/API map."""
from hq.commerce_api_map import build_target_map


def test_all_99_targets_are_reconciled_to_shared_api_families():
    result = build_target_map()
    assert result["target_count"] == 99
    assert result["program_count"] == 90
    assert result["platform_adapter_count"] == 9
    assert result["provider_api_family_count"] >= 20
    assert result["provider_mapped_target_count"] >= 90
    assert result["mapped_api_target_count"] >= 9
    assert result["program_only_count"] > 0
    assert result["enabled_count"] == 0
    assert result["write_enabled_count"] == 0


def test_every_platform_adapter_has_a_provider_and_is_read_only():
    result = build_target_map()
    platforms = [row for row in result["targets"] if row["kind"] == "platform_adapter"]
    assert len(platforms) == 9
    assert all(row["provider_key"] in result["providers"] for row in platforms)
    assert all(row["enabled"] is False and row["write_access"] is False for row in platforms)


def test_affiliate_networks_are_not_confused_with_cj_dropshipping():
    result = build_target_map()
    providers = result["providers"]
    assert "cj_affiliate" in providers
    assert "cj_dropshipping" in providers
    assert providers["cj_affiliate"]["name"] != providers["cj_dropshipping"]["name"]


def test_no_auction_targets_are_added():
    result = build_target_map()
    assert not any("auction" in row["name"].lower() for row in result["targets"])



def test_shopify_free_sales_channels_map_to_their_own_external_apis():
    result = build_target_map()
    target = next(
        row for row in result["targets"]
        if row["kind"] == "program" and "Free sales channels" in row["name"]
    )
    assert {"shopify_admin", "tiktok_shop", "meta_graph", "google_merchant", "pinterest_catalog"} <= set(
        target["provider_keys"]
    )
