# token-risk-scanner

Fast, explainable red-flag checks on an ERC-20 token contract before your agent buys it, swaps it, approves a
spender or accepts it as payment. You get one JSON answer: a 0–100 risk score, a verdict, every flag that fired,
and the facts behind each one.

**Who it's for:** trading, payment and wallet agents that touch tokens they didn't create.

## Checks
| Flag | Meaning |
|---|---|
| `not_a_contract` | No code at the address (a wallet, or a wrong address) |
| `missing_metadata` / `odd_decimals` / `zero_supply` | Doesn't behave like a normal ERC-20 |
| `upgradeable_proxy` | EIP-1967 proxy: whoever controls the admin can swap the code (the implementation and admin are reported) |
| `owner_not_renounced` | An owner address still holds privileges |
| `paused` | Transfers are currently paused |
| `owner_can_mint` / `blacklist_function` / `fee_setter` | Privileged functions are present in the bytecode |
| `tiny_bytecode` | Unusually small contract |

## Usage
```python
from token_risk_scanner import handle
handle({"token": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913", "chain": "base"})
```
Chains: `base` (the default), `base-sepolia`, `ethereum`, `arbitrum`, `optimism` and `polygon`. To use your own RPC, set `TOKEN_RISK_RPC_BASE=...`.

## Known limitations
- This is a heuristic screen, **not a security audit**. A low score is not a guarantee of safety.
- Function detection looks for selectors in the bytecode, so renamed or obfuscated functions can be missed.
- It doesn't analyze holder concentration or liquidity, because that needs an indexer.
- Public RPCs are rate-limited. When an upstream fails, you get `retryable: true`, never a made-up score.

## License
See LICENSE (Northvale Commercial License v1).
