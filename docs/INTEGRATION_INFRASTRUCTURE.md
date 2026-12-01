# Integration infrastructure (pre-connection phase)

## Policy

This layer prepares the system for integrations; it does not connect or activate them.
No API requests, OAuth flows, credential creation, account enrollment, purchases, publishing,
refunds, or payouts are performed here. Secrets remain in the deployment secret store.

## Central registry

`hq/integrations.py` is the inventory contract for external providers. Each record carries
a stable key, category, required environment-variable names, adapter code location, auth mode,
and a default-disabled policy. The registry reports only whether required variable names are
present; it never returns secret values.

Credential presence is not authentication. An integration remains unverified until an approved,
read-only probe succeeds and the result is recorded. A successful probe is not permission to
perform writes. Every provider must later define scopes, terms/allowed-use, rate limits, data
freshness, timeout/retry policy, idempotency, and an owner-approval policy before activation.

The registry persists probe status, timestamps, latency, consecutive failures, and sanitized
error class in its own SQLite database. It performs no network calls itself. All integrations
remain disabled by default.

## Dedicated Grok/X intelligence lane

`hq.grok_x` is a separate, opt-in xAI Responses API client using the `x_search`
server-side tool. It is not registered in or used by `hq.freebrain`, so it cannot
be selected as a general-purpose LLM fallback. It is read-only: no X publishing,
replies, likes, follows, DMs, ads, or account-management operations are implemented.

Required deployment settings:
- `XAI_API_KEY`: xAI API key, stored only in the deployment secret manager.
- `GROK_X_ENABLED=true`: explicit runtime opt-in; otherwise every search is rejected.
- `GROK_X_MAX_REQUESTS_PER_DAY`: request-count guard (defaults to 2).
- `GROK_X_MODEL`: optional model override (defaults to `grok-4.7`).

The client limits each request to at most two model turns and records xAI-reported
post/profile fetch counts and estimated X Search charges. This request-count guard is
not a guaranteed dollar cap: fetched-item counts vary and token charges are additional.
xAI currently documents X Search pricing per fetched post and user profile; review
current pricing before enabling. Do not enable this lane without an owner-approved
spending limit and monitoring. No credentials are created or activated by this commit.

## Adapter contract required before activation

Each future adapter must:
1. expose a stable identifier and version;
2. declare required credentials/scopes without exposing values;
3. validate inputs and normalize output to internal schemas;
4. enforce timeout, bounded retry, rate limiting, and circuit-breaker behavior;
5. distinguish unavailable, unauthorized, stale, empty, and successful results;
6. attach source lineage, timestamps, external IDs, and idempotency keys;
7. default to read-only; writes require a separate explicit owner approval;
8. emit structured health and audit records;
9. have contract tests, mocked failure tests, and a read-only smoke test;
10. document terms, data retention, image/content rights, and permitted use.

## Inventory accuracy

The registry is a starting inventory of named providers already referenced in project context.
It is not a claim that every historical secret reference has a complete adapter. The deployment
secret inventory must be reconciled against workflow files and runtime code before declaring
coverage complete. Never infer a working integration from a secret name or a registry row.

## Operational states

- `unknown`: no successful/failed probe has been recorded.
- `healthy`: last recorded probe succeeded.
- `failed`: last recorded probe failed.
- `configured`: all declared environment variable names are present (not validated).
- `enabled`: always false in this pre-connection implementation.
