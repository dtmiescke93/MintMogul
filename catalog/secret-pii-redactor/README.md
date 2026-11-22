# Secret & PII Redactor

Mask credentials, wallet secrets and personal data before an agent logs, posts, stores or forwards text.

`POST {"text": "...", "kinds": ["email", ...]?}` returns `text` (masked), `findings` (counts by kind),
`contains_secrets` and `safe_to_share`. Detected values are never echoed.

Detects: private key blocks, OpenAI/Anthropic/GitHub/AWS/Slack/Stripe/Google keys, JWTs, bearer tokens,
EVM private keys, seed phrases, emails, card numbers (Luhn), IBANs (mod 97), phone numbers, IPv4.

## Use it

As a pay-per-call API: `POST /api/secret-pii-redactor` (x402, USDC; send `X-Agent-Id` for free daily trial calls; an empty request runs the documented example). Also available over MCP as the `secret_pii_redactor` tool.

As a zero-dependency Python library (`import secret_pii_redactor`):

```pythonfrom secret_pii_redactor import redact
r = redact('email me at a.b@example.com')
assert r['findings'] == {'email': 1}
print(r['text'])
print('OK')
```

## Known limitations
- Pattern-based: unusual secret formats and free-text personal data (names, addresses) are not detected.
- Seed phrase detection is structural and can flag ordinary word runs.
