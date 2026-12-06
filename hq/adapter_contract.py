"""Provider-neutral adapter contract and guarded read-only execution runtime.

This module is infrastructure only. It performs no discovery or network work at import
or registration time. A caller must explicitly invoke a registered adapter operation.
Write-capable methods are intentionally outside this contract.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol


class IntegrationError(RuntimeError):
    """Base class for sanitized, provider-neutral integration failures."""


class TransientIntegrationError(IntegrationError):
    """A failure that may succeed after bounded retry."""


class PermanentIntegrationError(IntegrationError):
    """A failure that should not be retried without configuration or input changes."""


class CircuitOpenError(IntegrationError):
    """The adapter circuit is open after repeated transient failures."""


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 3
    base_delay_seconds: float = 0.25
    max_delay_seconds: float = 4.0
    timeout_seconds: float = 10.0

    def __post_init__(self) -> None:
        if not 1 <= self.max_attempts <= 8:
            raise ValueError("max_attempts must be between 1 and 8")
        if self.base_delay_seconds < 0 or self.max_delay_seconds < self.base_delay_seconds:
            raise ValueError("invalid retry delay bounds")
        if not 0.1 <= self.timeout_seconds <= 60:
            raise ValueError("timeout_seconds must be between 0.1 and 60")


@dataclass(frozen=True)
class AdapterSpec:
    key: str
    version: str
    required_env: tuple[str, ...] = ()
    required_scopes: tuple[str, ...] = ()
    read_operations: tuple[str, ...] = ()
    read_only: bool = True
    terms_reviewed: bool = False
    approved_read_only: bool = False
    rate_limit_per_minute: int = 60
    policy: RetryPolicy = field(default_factory=RetryPolicy)

    def __post_init__(self) -> None:
        if not self.key or not self.version:
            raise ValueError("adapter key and version are required")
        if not self.read_only:
            raise ValueError("integration adapters must be read-only")
        if any(not op or op.lower().startswith(("write", "create", "delete", "update", "publish", "purchase")) for op in self.read_operations):
            raise ValueError("read_operations must contain explicit read-only operation names")
        if not 1 <= self.rate_limit_per_minute <= 600:
            raise ValueError("rate_limit_per_minute must be between 1 and 600")


@dataclass(frozen=True)
class AdapterResult:
    adapter: str
    status: str
    data: Any = None
    source_id: str | None = None
    fetched_at: float = field(default_factory=time.time)
    latency_ms: float = 0.0
    attempts: int = 1
    stale: bool = False
    error_class: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


class ReadOnlyAdapter(Protocol):
    spec: AdapterSpec

    def healthcheck(self, *, timeout: float) -> Mapping[str, Any]: ...
    def read(self, operation: str, params: Mapping[str, Any], *, timeout: float) -> Any: ...


class AdapterRuntime:
    """Shared retry, per-adapter rate limiting, circuit breaking and audit lineage."""

    def __init__(
        self,
        db_path: str | Path | None = None,
        *,
        clock: Callable[[], float] = time.time,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        default = Path(os.environ.get("MINTMOGUL_DATA", "/data")) / "adapter_runtime.sqlite3"
        self.db_path = Path(db_path or os.environ.get("GOLDLOOP_ADAPTER_DB", default))
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.clock, self.sleeper = clock, sleeper
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(str(self.db_path), timeout=15)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA busy_timeout=15000")
        return con

    def _init_db(self) -> None:
        with self._connect() as con:
            con.execute("""CREATE TABLE IF NOT EXISTS adapter_state (
                adapter TEXT PRIMARY KEY, failures INTEGER NOT NULL DEFAULT 0,
                open_until REAL NOT NULL DEFAULT 0, last_request REAL NOT NULL DEFAULT 0
            )""")
            con.execute("""CREATE TABLE IF NOT EXISTS adapter_audit (
                id INTEGER PRIMARY KEY, adapter TEXT NOT NULL, operation TEXT NOT NULL,
                status TEXT NOT NULL, attempts INTEGER NOT NULL, latency_ms REAL NOT NULL,
                source_id TEXT, fetched_at REAL NOT NULL, error_class TEXT,
                request_fingerprint TEXT NOT NULL
            )""")
            con.execute("CREATE INDEX IF NOT EXISTS idx_adapter_audit_adapter ON adapter_audit(adapter,id)")

    @staticmethod
    def configured(spec: AdapterSpec, environ: Mapping[str, str] | None = None) -> bool:
        env = os.environ if environ is None else environ
        return bool(spec.required_env) and all(bool(env.get(k)) for k in spec.required_env)

    def _reserve(self, spec: AdapterSpec) -> None:
        now = self.clock()
        min_gap = 60.0 / spec.rate_limit_per_minute
        with self._connect() as con:
            row = con.execute("SELECT failures,open_until,last_request FROM adapter_state WHERE adapter=?",
                              (spec.key,)).fetchone()
            if row and float(row["open_until"]) > now:
                raise CircuitOpenError(f"circuit open for {spec.key}")
            last = float(row["last_request"]) if row else 0.0
            wait = max(0.0, min_gap - (now - last))
            if wait:
                self.sleeper(wait)
                now = self.clock()
            con.execute("""INSERT INTO adapter_state(adapter,last_request) VALUES(?,?)
                ON CONFLICT(adapter) DO UPDATE SET last_request=excluded.last_request""", (spec.key, now))

    def _record(self, spec: AdapterSpec, operation: str, result: AdapterResult,
                params: Mapping[str, Any]) -> None:
        # Hash only the canonical request shape; never persist tokens, payloads or secret values.
        fingerprint = hashlib.sha256(
            json.dumps(params, sort_keys=True, default=str).encode("utf-8")
        ).hexdigest()
        with self._connect() as con:
            if result.status == "ok":
                con.execute("UPDATE adapter_state SET failures=0,open_until=0 WHERE adapter=?", (spec.key,))
            elif result.status == "error":
                row = con.execute("SELECT failures FROM adapter_state WHERE adapter=?", (spec.key,)).fetchone()
                failures = (int(row["failures"]) if row else 0) + 1
                opened = self.clock() + min(300.0, 2.0 ** min(failures, 8)) if failures >= 5 else 0.0
                con.execute("""INSERT INTO adapter_state(adapter,failures,open_until) VALUES(?,?,?)
                    ON CONFLICT(adapter) DO UPDATE SET failures=excluded.failures,open_until=excluded.open_until""",
                    (spec.key, failures, opened))
            con.execute("""INSERT INTO adapter_audit
                (adapter,operation,status,attempts,latency_ms,source_id,fetched_at,error_class,request_fingerprint)
                VALUES(?,?,?,?,?,?,?,?,?)""",
                (spec.key, operation[:120], result.status, result.attempts,
                 max(0.0, result.latency_ms), result.source_id, result.fetched_at,
                 result.error_class, fingerprint))

    def run_read(
        self,
        adapter: ReadOnlyAdapter,
        operation: str,
        params: Mapping[str, Any] | None = None,
    ) -> AdapterResult:
        """Explicitly run one read operation; never performs writes or auto-discovers."""
        spec = adapter.spec
        if not spec.approved_read_only or not spec.terms_reviewed:
            raise PermanentIntegrationError("adapter requires terms review and explicit read-only approval")
        if spec.required_env and not self.configured(spec):
            raise PermanentIntegrationError("required credentials are not configured")
        if not operation or operation not in spec.read_operations:
            raise PermanentIntegrationError("operation is not on this adapter read allowlist")
        args = dict(params or {})
        self._reserve(spec)
        started = self.clock()
        attempts = 0
        while attempts < spec.policy.max_attempts:
            attempts += 1
            try:
                value = adapter.read(operation, args, timeout=spec.policy.timeout_seconds)
                result = AdapterResult(spec.key, "ok", value, latency_ms=(self.clock()-started)*1000,
                                       attempts=attempts)
                self._record(spec, operation, result, args)
                return result
            except PermanentIntegrationError as exc:
                result = AdapterResult(spec.key, "error", latency_ms=(self.clock()-started)*1000,
                                       attempts=attempts, error_class=type(exc).__name__)
                self._record(spec, operation, result, args)
                raise
            except TransientIntegrationError as exc:
                if attempts >= spec.policy.max_attempts:
                    result = AdapterResult(spec.key, "error", latency_ms=(self.clock()-started)*1000,
                                           attempts=attempts, error_class=type(exc).__name__)
                    self._record(spec, operation, result, args)
                    raise
                delay = min(spec.policy.max_delay_seconds,
                            spec.policy.base_delay_seconds * (2 ** (attempts - 1)))
                self.sleeper(delay)
        raise AssertionError("unreachable")

    def audit_summary(self) -> dict[str, int]:
        with self._connect() as con:
            row = con.execute("SELECT COUNT(*) total, COUNT(DISTINCT adapter) adapters FROM adapter_audit").fetchone()
            return {"audit_records": int(row["total"]), "adapters_seen": int(row["adapters"])}
