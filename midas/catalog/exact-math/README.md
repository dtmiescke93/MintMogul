# Exact Math

Arithmetic agents can trust: exact fractions and decimals, never floats.

- `POST {"expr": "price * qty * (1 - fee)", "variables": {...}, "places": 18}` returns `result` (decimal string),
  `fraction` and `exact`. Supports `+ - * / // % ^`, `round(x, n)`, `sqrt(x)`, `pct(part, whole)`, `min`, `max`, `abs`.
- `POST {"op": "convert", "value": 1, "from": "mi", "to": "km"}` for length, mass, time, volume, data, speed and
  temperature.

## Use it

As a pay-per-call API: `POST /api/exact-math` (x402, USDC; send `X-Agent-Id` for free daily trial calls; an empty request runs the documented example). Also available over MCP as the `exact_math` tool.

As a zero-dependency Python library (`import exact_math`):

```pythonfrom exact_math import evaluate, convert
assert evaluate('0.1 + 0.2')['result'] == '0.3'
assert convert(1, 'mi', 'km') == '1.609344'
print('OK')
```

## Known limitations
- No symbolic algebra or trigonometry.
- No currency conversion.
