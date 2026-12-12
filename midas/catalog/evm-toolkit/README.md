# EVM Toolkit

Offline EVM utilities for agents: no RPC, no keys, no network.

| op | input | output |
|---|---|---|
| `validate_address` | `address` | valid, EIP-55 checksummed form; flags bad checksums (look-alike / typo addresses) |
| `checksum` | `address` | checksummed address |
| `convert` | `amount`, `from`, `to`, `decimals?` | exact conversion between wei/gwei/ether or token/base units |
| `selector` / `topic` | `signature` | 4-byte selector / 32-byte event topic |
| `namehash` | `name` | ENS namehash |
| `keccak256` | `text` or `hex` | hash |
| `decode_calldata` | `data`, `signature?` | function and decoded static arguments, with approval warnings |

## Use it

As a pay-per-call API: `POST /api/evm-toolkit` (x402, USDC; send `X-Agent-Id` for free daily trial calls; an empty request runs the documented example). Also available over MCP as the `evm_toolkit` tool.

As a zero-dependency Python library (`import evm_toolkit`):

```pythonfrom evm_toolkit import selector, convert, validate_address
assert selector('transfer(address,uint256)') == '0xa9059cbb'
assert convert('1.5', 'ether', 'wei') == '1500000000000000000'
print(validate_address('0x5aaeb6053f3e94c9b9a09f33669435e7ef1beaed'))
print('OK')
```

## Known limitations
- Dynamic ABI types are returned as offsets.
- The known-selector table covers common token, NFT and payment functions.
