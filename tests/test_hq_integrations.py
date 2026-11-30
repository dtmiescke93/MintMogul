import pytest

from hq.integrations import IntegrationRegistry, IntegrationSpec


def test_registry_is_passive_and_reports_unknown_without_probe(tmp_path, monkeypatch):
    monkeypatch.delenv("DEMO_TOKEN", raising=False)
    registry = IntegrationRegistry(
        [IntegrationSpec("demo", "test", ("DEMO_TOKEN",), "demo.adapter", "token")],
        tmp_path / "health.sqlite3",
    )
    row = registry.snapshot()[0]
    assert row["configured"] is False
    assert row["health"] == "unknown"
    assert row["enabled"] is False
    assert registry.summary()["network_calls_made"] == 0


def test_registry_records_probe_history_without_secret_values(tmp_path, monkeypatch):
    monkeypatch.setenv("DEMO_TOKEN", "do-not-return-this")
    registry = IntegrationRegistry(
        [IntegrationSpec("demo", "test", ("DEMO_TOKEN",), "demo.adapter", "token")],
        tmp_path / "health.sqlite3",
    )
    registry.record_probe("demo", False, latency_ms=12.5, error_class="TimeoutError", checked_at=100)
    row = registry.snapshot()[0]
    assert row["configured"] is True
    assert row["health"] == "failed"
    assert row["consecutive_failures"] == 1
    assert "do-not-return-this" not in repr(row)


def test_registry_rejects_duplicate_keys(tmp_path):
    spec = IntegrationSpec("demo", "test")
    with pytest.raises(ValueError, match="duplicate"):
        IntegrationRegistry([spec, spec], tmp_path / "health.sqlite3")


def test_registry_rejects_unknown_probe_target(tmp_path):
    registry = IntegrationRegistry([], tmp_path / "health.sqlite3")
    with pytest.raises(KeyError):
        registry.record_probe("missing", True)
