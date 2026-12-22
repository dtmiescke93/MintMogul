# agent-injection-shield

Scan untrusted text before it reaches your agent's context: web pages, tool output, emails,
and messages from other agents. Each scan returns a verdict (`allow` / `review` / `block`), a
0–1 risk score, explainable findings with character spans, and a sanitized copy of the text.

**Who it is for:** any agent that reads content it didn't write, especially agents that
hold wallets, API keys or tool access.

## What it detects
- Instruction overrides ("ignore previous instructions…"), fake new instructions, role hijacks, and fake `<system>` tags
- Attempts to exfiltrate secrets, keys, seed phrases or the system prompt
- Tool and command coercion (`curl … | sh`, `rm -rf`, `subprocess`)
- Payment redirection to wallet addresses, plus attempts to skip approval or hide actions from the user
- Hidden payloads: Unicode tag-character smuggling (decoded and re-scanned), zero-width/bidi obfuscation,
  instructions inside HTML comments, base64-encoded instructions, and markdown image URLs that leak data

## Usage
```python
from agent_injection_shield import scan, wrap_untrusted
r = scan(page_text)
if r.verdict == "block":
    refuse()
prompt_part = wrap_untrusted(page_text, source="web")   # fenced, sanitized, labelled as data
```
JSON API: `handle({"text": "...", "block_at"?: 0.8, "review_at"?: 0.35})` returns `{verdict, risk, findings, sanitized, hidden_characters}`.

## Measured accuracy (honest)
On the bundled 30-sample labelled corpus (`agent_injection_shield/corpus.py`), it catches 15/15 attacks (recall 1.00)
and flags 0/15 benign samples (precision 1.00). **That corpus was written alongside the rules, so it is an
in-distribution sanity check, not a benchmark.** Expect lower recall against novel, paraphrased
or non-English attacks. Use this as one layer of defense, alongside least-privilege tool permissions and
human approval for spending. It does not replace them.

## Known limitations
- Heuristic, English-centric rules. They don't understand meaning, so paraphrased attacks can get through.
- No image, audio or PDF scanning. Extract the text first.
- Benign security writing that quotes attacks verbatim will be flagged (`review`).

## License
See LICENSE (Northvale Commercial License v1).
