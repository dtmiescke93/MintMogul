from __future__ import annotations

from hq import commerce_targets


def test_all_99_commerce_program_and_platform_targets_are_catalogued():
    data = commerce_targets.snapshot()
    assert data["target_count"] == 99
    assert data["program_count"] == 90
    assert data["platform_adapter_count"] == 9
    assert len({row["id"] for row in data["targets"]}) == 99


def test_all_targets_default_disabled_and_read_only():
    data = commerce_targets.snapshot()
    assert data["enabled_count"] == 0
    assert data["write_enabled_count"] == 0
    assert all(row["enabled"] is False for row in data["targets"])
    assert all(row["write_access"] is False for row in data["targets"])


def test_retail_source_universe_is_separate_and_excludes_auctions():
    data = commerce_targets.snapshot()
    keys = {row["key"] for row in data["sources"]}
    assert data["source_count"] >= 65
    assert "whatnot" not in keys
    assert not data["auction_sources_included"]


def test_programs_are_loaded_from_canonical_midas_registry():
    from midas import programs
    data = commerce_targets.snapshot()
    assert data["program_count"] == len(programs.P)


def test_unknown_target_cannot_publish():
    import pytest
    with pytest.raises(KeyError):
        commerce_targets.publish_target_event("platform:unknown", "commerce.program.discovered", {}, "test")
