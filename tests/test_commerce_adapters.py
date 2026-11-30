"""Tests for provider read facades; no external network calls are made."""
import pytest

from hq.adapter_contract import AdapterRuntime, PermanentIntegrationError
from hq.commerce_adapters import READ_ADAPTERS, ConnectorReadAdapter


def test_first_wave_read_adapters_are_registered_and_fail_closed(tmp_path):
    expected = {"shopify", "etsy", "amazon_sp_api", "walmart", "ebay", "cj_dropshipping"}
    assert expected <= set(READ_ADAPTERS)
    runtime = AdapterRuntime(tmp_path / "adapter.sqlite3", sleeper=lambda _: None)
    for key in expected:
        adapter = READ_ADAPTERS[key]
        assert adapter.spec.read_only is True
        assert adapter.spec.terms_reviewed is False
        assert adapter.spec.approved_read_only is False
        with pytest.raises(PermanentIntegrationError, match="terms review"):
            runtime.run_read(adapter, adapter.spec.read_operations[0], {})
    assert runtime.audit_summary() == {"audit_records": 0, "adapters_seen": 0}


def test_read_facade_rejects_unlisted_and_invalid_operations():
    class FakeConnector:
        def sales_since(self, since):
            return [{"since": since}]

    class FakeReadAdapter(ConnectorReadAdapter):
        key = "fake_read"
        operations = ("sales_since",)
        connector_class = FakeConnector

    adapter = FakeReadAdapter()
    assert adapter.read("sales_since", {"since": "2026-01-01"}, timeout=1) == [
        {"since": "2026-01-01"}
    ]
    with pytest.raises(PermanentIntegrationError, match="allow-listed"):
        adapter.read("create_listing", {}, timeout=1)
    with pytest.raises(ValueError, match="since"):
        adapter.read("sales_since", {}, timeout=1)
