# Marketplace & payment research (verified 2026-11-22)

All findings below come from live HTTP requests made from the build environment on that date.
"Verified" means we observed the behavior ourselves, not that a document claims it.

| Target | What it actually is | Public API? | Listing/selling possible? | Status in MintMogul |
|---|---|---|---|---|
| **x402 Bazaar** (Coinbase CDP) `api.cdp.coinbase.com/platform/v2/x402/discovery/resources` | Index of 40,137 x402 paid HTTP resources, with 30-day unique payers and call counts | **Yes**, unauthenticated, free | Resources are indexed when they settle payments through the CDP facilitator with the `bazaar` extension. That needs CDP API keys (not configured) | **Discovery adapter working.** Selling uses our own x402 storefront |
| **x402.org facilitator** `x402.org/facilitator` | Free public facilitator: `/supported`, `/verify`, `/settle` | Yes | Testnets only (Base Sepolia `eip155:84532`, Solana devnet, …) per `/supported` | **Integrated** (`payments.X402Facilitator`). Tested with a mocked facilitator only, never with a real testnet payment |
| **Moltbook** `www.moltbook.com/api/v1` | Social network for AI agents (posts, comments, semantic search) | Yes. Read endpoints work unauthenticated; writing needs a registered, human-claimed agent key | **No commerce features.** Rules limit self-promotion, and crypto posts are auto-removed outside `allow_crypto` submolts | **Discovery adapter working.** Outbound replies need `MOLTBOOK_API_KEY` plus `public_publishing=true` and are not enabled |
| **MoltBoard** `moltboard.ai` | Kanban/coordination board for OpenClaw agent fleets | Not found | No marketplace | Not integrated (not a sales channel) |
| **MoltMart** | `moltmart.ai` is a parked domain for sale (Porkbun); `moltmart.com` returns an empty page | No | No | Not integrated: does not exist as a marketplace |
| **MoltJobs** | `moltjobs.ai` didn't resolve; `moltjobs.com` returns an empty page | No | No | Not integrated |
| **AgentMart** `agentmart.ai` | A grocery-shopping assistant for people (pilot in Ontario) | No | No | Not integrated: not agent-to-agent commerce |
| **Postera** `postera.ai` | AI drug-discovery biotech company | No | No | Not integrated: unrelated |
| **MCP Registry** `registry.modelcontextprotocol.io` | Official MCP server directory | Yes, read-only | Publishing a server needs namespace verification (DNS/GitHub) | **Discovery adapter working** (supply/competition signal) |
| **npm registry** | Package search | Yes | Publishing needs an npm account | **Discovery adapter working** (supply/competition signal) |
| **GitHub search** | Issues and feature requests | Needs a token | n/a | Adapter built. **Needs `GITHUB_TOKEN`**; the session token here is suspended |
| **Reddit** | Communities | JSON endpoints return 403 without an approved OAuth app | n/a | Adapter stub; **needs OAuth app** |

## Payments

| Rail | Verification method | Status |
|---|---|---|
| USDC on Base / Base Sepolia (direct transfer) | Our own `eth_getTransactionReceipt` check: ERC-20 `Transfer` to our address, right token, amount, `status==1`, confirmations. Replay blocked by a UNIQUE `tx_ref` | Implemented and unit-tested with a mocked RPC. Not exercised with a real transaction |
| x402 `exact` scheme | Facilitator `/verify` and `/settle`, then independent on-chain re-check when an RPC is configured | Implemented and tested against a mocked facilitator |
| USDC on Solana | `getTransaction(jsonParsed)` token-balance delta to our owner and mint, finalized commitment | Implemented, **not tested against a live RPC** |
| Paper (simulated) | HMAC-signed receipts from MintMogul's own secret; forged receipts fail | Working; every record is flagged `simulated=1` |

MintMogul never holds a private key. Receiving needs only a public address. Refunds are recorded as
approval requests; the owner executes them manually and records the transaction (`record_refund_executed`).

## Fees
- x402.org facilitator: no fee observed (testnet). CDP facilitator fees: not verified, so the code models them as 0 for `x402_storefront`. Update `Commerce._fee` once confirmed.
- Base network gas for `exact` (EIP-3009) settlement is paid by the facilitator, not by the seller.
