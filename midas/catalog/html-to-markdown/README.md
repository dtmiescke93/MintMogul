# HTML to Markdown

`POST {"html": "...", "base_url"?: "https://...", "keep_chrome"?: false}` returns `markdown`, `title`,
`description`, absolute `links`, `words` and `reading_minutes`. Scripts, styles, navigation and footers are dropped.

## Use it

As a pay-per-call API: `POST /api/html-to-markdown` (x402, USDC; send `X-Agent-Id` for free daily trial calls; an empty request runs the documented example). Also available over MCP as the `html_to_markdown` tool.

As a zero-dependency Python library (`import html_to_markdown`):

```pythonfrom html_to_markdown import convert
r = convert('<h1>Hi</h1><p>Hello <b>agent</b></p>')
assert r['markdown'].startswith('# Hi')
print('OK')
```

## Known limitations
- Takes HTML you already fetched; no fetching or JavaScript.
- Navigation/header/footer/aside are dropped unless keep_chrome is set.
- Tables are flattened.
