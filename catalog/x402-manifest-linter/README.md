# x402 Manifest Linter

Find the mistakes that stop agents paying you or crawlers indexing you.

`POST {"document": {...}, "kind"?: "payment_required" | "crawler_manifest" | "agent_card" | "mcp_result"}`
returns `passes`, error/warning counts and `findings` (severity, where, issue, fix). The kind is auto-detected.

## Use it

As a pay-per-call API: `POST /api/x402-manifest-linter` (x402, USDC; send `X-Agent-Id` for free daily trial calls; an empty request runs the documented example). Also available over MCP as the `x402_manifest_linter` tool.

As a zero-dependency Python library (`import x402_manifest_linter`):

```pythonfrom x402_manifest_linter import handle
r = handle({'document': {'x402Version': 2, 'accepts': []}})
assert not r['passes']
print('OK')
```

## Known limitations
- Lints documents you pass in; it does not fetch URLs or simulate payments.
- Canonical asset checks cover USDC on Base and Base Sepolia.
