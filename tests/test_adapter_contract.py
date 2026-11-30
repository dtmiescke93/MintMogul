from __future__ import annotations

import pytest

from hq.adapter_contract import (
    AdapterRuntime, AdapterSpec, PermanentIntegrationError,
    RetryPolicy, TransientIntegrationError,
)


class FakeAdapter:
    def __init__(self, failures=0):
        self.spec = AdapterSpec("fake", "1", read_operations=("search",), terms_reviewed=True,\n                                approved_read_only=True, rate_limit_per_minute=600,
                                policy=RetryPolicy(max_attempts=3, base_delay_seconds=0,
                                                   max_delay_seconds=0, timeout_seconds=2))
        self.failures = failures
        self.calls = 0

    def read(self, operation, params, *, timeout):
        assert timeout == 2
        self.calls += 1
        if self.calls <= self.failures:
            raise TransientIntegrationError("temporary")
        return {"items": [1], "operation": operation}


def test_read_retries_and_records_audit(tmp_path):
    runtime = AdapterRuntime(tmp_path / "runtime.sqlite3", sleeper=lambda _: None)
    adapter = FakeAdapter(failures=1)
    result = runtime.run_read(adapter, "search", {"q": "sample"})
    assert result.status == "ok"
    assert result.attempts == 2
    assert runtime.audit_summary() == {"audit_records": 1, "adapters_seen": 1}


def test_permanent_error_is_not_retried(tmp_path):
    class Bad(FakeAdapter):
        def read(self, operation, params, *, timeout):
            self.calls += 1
            raise PermanentIntegrationError("bad request")
    runtime = AdapterRuntime(tmp_path / "runtime.sqlite3", sleeper=lambda _: None)
    adapter = Bad()
    with pytest.raises(PermanentIntegrationError):
        runtime.run_read(adapter, "search", {})
    assert adapter.calls == 1


def test_write_like_operations_are_rejected(tmp_path):
    runtime = AdapterRuntime(tmp_path / "runtime.sqlite3", sleeper=lambda _: None)
    adapter = FakeAdapter()
    with pytest.raises(PermanentIntegrationError):
        runtime.run_read(adapter, "publish_listing", {})
    assert adapter.calls == 0


def test_policy_and_read_only_enforced():
    with pytest.raises(ValueError):
        RetryPolicy(max_attempts=9)
    with pytest.raises(ValueError):
        AdapterSpec("unsafe", "1", read_only=False)


def test_credentials_are_presence_only():
    spec = AdapterSpec("x", "1", required_env=("TOKEN",))
    assert AdapterRuntime.configured(spec, {"TOKEN": "secret"})
    assert not AdapterRuntime.configured(spec, {})



def test_unapproved_adapter_cannot_make_read_calls(tmp_path):
    runtime = AdapterRuntime(tmp_path / "runtime.sqlite3", sleeper=lambda _: None)
    adapter = FakeAdapter()
    adapter.spec = AdapterSpec("unapproved", "1", read_operations=("search",), terms_reviewed=True)
    with pytest.raises(PermanentIntegrationError):
        runtime.run_read(adapter, "search", {})
    assert adapter.calls == 0


def test_unreviewed_terms_cannot_make_read_calls(tmp_path):
    runtime = AdapterRuntime(tmp_path / "runtime.sqlite3", sleeper=lambda _: None)
    adapter = FakeAdapter()
    adapter.spec = AdapterSpec("unreviewed", "1", read_operations=("search",), approved_read_only=True)
    with pytest.raises(PermanentIntegrationError):
        runtime.run_read(adapter, "search", {})
    assert adapter.calls == 0
