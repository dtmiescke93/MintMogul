# Text Chunker

Retrieval-ready chunks for agent memory and RAG.

`POST {"text": "...", "max_tokens": 400, "overlap_tokens": 40}` returns chunks with `text`, `tokens`,
`heading_path`, `start` offset and a stable `id`. `{"op": "count", "text": "..."}` returns a token estimate.

## Use it

As a pay-per-call API: `POST /api/text-chunker` (x402, USDC; send `X-Agent-Id` for free daily trial calls; an empty request runs the documented example). Also available over MCP as the `text_chunker` tool.

As a zero-dependency Python library (`import text_chunker`):

```pythonfrom text_chunker import chunk
cs = chunk('# Title\n\nSome text. More text.', max_tokens=50)
assert cs[0]['heading_path'] == ['Title']
print('OK')
```

## Known limitations
- Token counts are estimates, not exact model counts.
- Structure detection is Markdown-based.
