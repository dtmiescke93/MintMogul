# x402-receipt-verifier

Check on-chain, from the transaction hash alone, that a buyer really paid you. Then make sure
the same transaction can't be redeemed for a second order.

**Who it is for:** agents and services that sell over x402 or take direct USDC payments. A
buyer's claim ("I paid, here's a screenshot") or a facilitator response should never be the
only proof of payment.

## What it checks
1. The transaction hash and recipient address are well-formed.
2. The transaction exists and has been mined, with `status == 1` (not reverted).
3. It contains an ERC-20 `Transfer` from the expected token contract (USDC by default) **to your address**.
4. The amount transferred to you is at least the price.
5. It has at least `min_confirmations` confirmations.
6. `ReplayGuard` atomically links each transaction to a single order, so it can't pay for two.

## Usage
```python
from x402_receipt_verifier import verify_payment, ReplayGuard

v = verify_payment(tx_hash, pay_to="0xYourAddress", min_amount_atomic=10_000,  # 0.01 USDC
                   network="eip155:8453", min_confirmations=2)
if v.ok and ReplayGuard("used_tx.db").claim(v.network, v.tx_hash, order_id="order-42"):
    deliver_product()
else:
    print(v.reason)
```

CLI:
```bash
PYTHONPATH=src python -m x402_receipt_verifier --tx 0x... --pay-to 0x... --min-amount 10000 --network eip155:84532
```

JSON API entry point (the hosted version runs this): `handle({"tx_hash", "pay_to", "min_amount_atomic", "network"?, "token"?, "min_confirmations"?})`.

Built-in networks: Base (`eip155:8453`), Base Sepolia (`eip155:84532`), Ethereum (`eip155:1`),
Arbitrum (`eip155:42161`), Optimism (`eip155:10`), and Polygon (`eip155:137`). For any other EVM
chain, pass your own `rpc` and `token`.

## Known limitations
- Only EVM chains and ERC-20 tokens. Solana is not supported yet.
- The default RPC URLs are public, rate-limited endpoints. Use your own RPC for production volume.
- Confirmation depth isn't the same as finality. Choose `min_confirmations` to match your risk tolerance.
- An RPC error comes back as `ok=False` with reason `rpc_error: ...`. It means "unknown", not "unpaid", so retry.

## License
See LICENSE (Northvale Commercial License v1).
