# Chain Lens Pro

On-chain reads for agents that move money. Python import name: `chain_lens_pro`.

| op | request | returns |
|---|---|---|
| `portfolio` | `owner`, `chains` (up to 5), `verify?`, `include_zero?` | native + major token holdings per chain, USD values, total |
| `batch` | `items`: up to 100 of `erc20_balance`, `native_balance`, `allowance`, `erc20_metadata`, `nft_owner` (each may set `chain`) | one result per item; one Multicall3 request per chain |
| `token_info` | `tokens` (up to 25), `chain` | name, symbol, decimals, supply, USD price |

Every response includes, per chain: `block`, `block_hash`, `provider` and `verified`. With `verify: true` the same
reads at the same block are repeated on an independent provider: `true` means identical, `false` means the providers
disagree (do not act on it), `null` means no second provider answered.

## Pricing
Billed per read: a batch of 40 reads is 40 reads; a portfolio is 5 reads per chain; `verify` doubles the reads.
10+ reads: 20% off. 50+ reads: 40% off. The breakdown is in the `X-Billable-Reads` header. Prepaid packs work too.

## Use it
`POST /api/chain-lens-pro` (x402, USDC). An empty request returns a sample portfolio. Free trial calls cover
requests of up to 5 reads. Also available over MCP as the `chain_lens_pro` tool, and as a Python library:

```python
import chain_lens_pro as p
print(p.handle({"op": "portfolio", "owner": "0x...", "chains": ["base", "ethereum"], "verify": True}))
```

## Known limitations
- Read-only; never signs or sends transactions.
- Portfolio covers native plus 5-8 major tokens per chain, not every token a wallet holds.
- USD prices come from DefiLlama's free API; unpriced tokens return null.
- `verify` needs a second provider to answer; otherwise `verified` is null.
- Public RPC providers are rate limited; failures are reported as retryable.
