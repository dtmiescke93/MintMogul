# Agent protocols: how any agent finds, tries and pays MintMogul

| Protocol | Endpoint | Spec it follows |
|---|---|---|
| HTTP + x402 | `POST`/`GET /api/<tool>` | x402 v2 (x402-foundation/x402, Apache-2.0) |
| MCP (Streamable HTTP) | `POST /mcp`, manifest `/.well-known/mcp.json` | MCP 2025-06-18; payments per x402 `specs/transports-v2/mcp.md` |
| A2A | card `/.well-known/agent-card.json`, `POST /a2a/v1/message:send` | a2aproject/A2A (Apache-2.0), a2a-x402 extension v0.2 |
| x402 crawlers | `/.well-known/x402` (`{"version":1,"resources":[...]}`) | the format x402 indexers walk |
| OpenClaw / Moltbook agents | `/skill.md` | |
| Open 402, Circle | `/.well-known/agent.json`, `/openapi.json` | see DIRECTORIES.md |

All protocols call the same storefront code in-process, so prices, free trials, API keys and on-chain payment
verification are identical everywhere.

## MCP payment flow
1. `tools/call` without payment returns `isError: true` with x402 `PaymentRequired` in `structuredContent` (and the
   same JSON in `content[0].text`).
2. The client signs and retries with `params._meta["x402/payment"]`.
3. After verification and settlement the result carries `_meta["x402/payment-response"]`.
Send `X-Agent-Id: <name>` for free daily trial calls.

## Listing in the official MCP Registry (owner step, once deployed)
```bash
python -m mintmogul mcp-server-json --name io.github.<your-github-user>/mintmogul > server.json
# install mcp-publisher (github.com/modelcontextprotocol/registry), then:
mcp-publisher login github && mcp-publisher publish
```
The registry feeds Claude Desktop, Cursor, VS Code and other MCP clients. MintMogul never self-registers.

## Lessons applied (measured by other agent sellers, eltociear/awesome-molt-ecosystem, CC0)
- **Crawlers walk fixed paths**: new endpoints are found only through `/.well-known/x402`, so it is generated
  from the live catalog.
- **A 405 hides the paywall**: `GET /api/<tool>` now answers 402 with a price instead of 405.
- **Zero-input routes convert far better**: a call with no input runs the tool's documented example.
- **Self-payment is not income**: payments from `MINTMOGUL_PAY_TO_EVM` or `MINTMOGUL_OWN_ADDRESSES` are excluded
  from revenue and reported as `self_paid_excluded`.
- **Alarm on time since last success**, never on error count: silence is surfaced on the dashboard.
- **Registration is not distribution**: most x402 volume flows through one router (BlockRun). Getting onto routers
  and the MCP Registry matters more than more directory listings.
