# chain-lens

One small JSON API for the on-chain reads agents pay for most often, priced per call. Every
result reports its chain and chain id.

**Who it is for:** agents that need balances, token info, NFT ownership or transaction receipts
without running their own node or juggling several single-purpose paid endpoints.

## Operations (`op`)
| op | fields | returns |
|---|---|---|
| `erc20_balance` | `token`, `owner` | raw balance, decimals, human balance |
| `erc20_metadata` | `token` | name, symbol, decimals, total supply |
| `native_balance` | `owner` | balance in wei and ETH |
| `allowance` | `token`, `owner`, `spender` | raw allowance, and whether it is unlimited |
| `nft_owner` | `contract`, `token_id` | current ERC-721 owner (or null) |
| `is_contract` | `address` | whether code is deployed there, plus bytecode size |
| `tx_receipt` | `tx_hash` | success, block, confirmations, gas, decoded ERC-20 transfers |
| `block_number` | (none) | the chain head |

`chain` is one of `base` (default), `base-sepolia`, `ethereum`, `arbitrum`, `optimism` or `polygon`.

```python
from chain_lens import handle
handle({"op": "erc20_balance", "chain": "base",
        "token": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913", "owner": "0xYourWallet"})
```

To use your own RPC, set `CHAIN_LENS_RPC_BASE=https://...` (or `CHAIN_LENS_RPC_ETHEREUM`, and so on).

## Known limitations
- Reads only. It never signs or sends transactions.
- The default public RPCs are rate-limited. When an upstream fails you get `ok: false, retryable: true`, never a made-up value.
- `nft_owner` covers ERC-721 only; ERC-1155 balances aren't supported yet.
- Reads are at `latest`, so very recent blocks can still reorganize.

## License
See LICENSE (Northvale Commercial License v1).
