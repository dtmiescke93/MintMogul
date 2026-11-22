# JSON Diff & Schema

- `{"op": "diff", "a": ..., "b": ...}` returns an RFC 6902 JSON Patch.
- `{"op": "apply", "doc": ..., "patch": [...]}` applies one (add, remove, replace).
- `{"op": "infer", "examples": [...]}` returns a draft 2020-12 JSON Schema all examples satisfy.

## Use it

As a pay-per-call API: `POST /api/json-diff-schema` (x402, USDC; send `X-Agent-Id` for free daily trial calls; an empty request runs the documented example). Also available over MCP as the `json_diff_schema` tool.

As a zero-dependency Python library (`import json_diff_schema`):

```pythonfrom json_diff_schema import diff, apply, infer
p = diff({'a': 1}, {'a': 2})
assert apply({'a': 1}, p) == {'a': 2}
assert infer([{'a': 1}])['required'] == ['a']
print('OK')
```

## Known limitations
- Array diffs are positional (no move detection).
- Inferred schemas describe the examples; no format or range guessing.
