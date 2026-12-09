# Text Similarity & Dedupe

- `{"op": "compare", "a", "b"}`: Jaccard, cosine, SimHash distance, near_duplicate flag.
- `{"op": "dedupe", "texts": [...], "threshold": 0.8}`: unique indices and duplicate groups.
- `{"op": "keywords", "text", "n": 10}`: keywords and repeated key phrases.

## Use it

As a pay-per-call API: `POST /api/text-similarity` (x402, USDC; send `X-Agent-Id` for free daily trial calls; an empty request runs the documented example). Also available over MCP as the `text_similarity` tool.

As a zero-dependency Python library (`import text_similarity`):

```pythonfrom text_similarity import dedupe
assert dedupe(['a b c d', 'a b c d', 'x y z'])['removed'] == 1
print('OK')
```

## Known limitations
- Lexical similarity only; paraphrases score low.
- English stop-word list.
