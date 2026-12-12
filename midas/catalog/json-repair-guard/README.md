# json-repair-guard

Turns the almost-JSON that LLMs produce into valid JSON, then checks it against a schema.
Errors come back as precise paths your agent can feed straight into a retry.

**Who it is for:** agents and pipelines that parse model output, where a single invalid
JSON response can break a tool call or a paid job.

## What it repairs
- Markdown code fences and leading or trailing prose ("Sure! Here you go: {...}")
- Single-quoted strings, SQL-style doubled quotes, and raw newlines or tabs inside strings
- Unquoted keys (`{name: "a"}`)
- Python/JS literals: `True`, `False`, `None`, `undefined`, `NaN` and `Infinity` become `true`/`false`/`null`
- Trailing commas, plus `//`, `/* */` and `#` comments
- Truncated output: open brackets are closed, and a dangling key with no value is **dropped, not invented**

## Validation
A practical JSON Schema subset: `type` (including lists of types), `required`, `properties`, `additionalProperties: false`,
`items`, `enum`, `const`, `minimum`/`maximum`, `minLength`/`maxLength`, `minItems`/`maxItems` and `pattern`.

```python
from json_repair_guard import parse_and_validate
r = parse_and_validate(llm_output, schema)
if not r["ok"]:
    retry_with(r["retry_hint"])   # "Your previous JSON had these problems: $.age: missing required property ..."
```
JSON API: `handle({"text": "...", "schema"?: {...}})`.

## Known limitations
- It doesn't implement full JSON Schema: no `$ref`, `oneOf`/`anyOf`/`allOf` or `format`. Use the `jsonschema` package if you need those.
- Repair is heuristic. Badly garbled text raises `RepairError` instead of returning a guess.
- The repaired value is your data. Always validate it before acting on it.

## License
See LICENSE (Northvale Commercial License v1).
