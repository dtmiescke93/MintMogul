# Changes in this copy (MintMogul)

This is a modified copy of Sellbird (github.com/ethanplusai/sellbird, AGPL-3.0-only),
taken from upstream commit 6b118c6 and changed starting 2026-12-05.

What changed: Sellbird thinks with free and open-weight models by default
(`brain.provider: free`). Everything else works as upstream.

| File | Change |
|---|---|
| `sellbird/free_brain.py` | New. Free-model brain: OpenAI-compatible calls with failover across Gemini, Cerebras, Groq, SambaNova, NVIDIA, Mistral, OpenRouter ($0 models only), Cloudflare, Hugging Face, Ollama Cloud, a local Ollama or OmniRoute. Keyless public endpoints are never used. No tools, like the Claude call. |
| `sellbird/brain.py` | `free` provider: uses the free brain as its transport, records its calls and tokens, preflight reports a missing key. |
| `sellbird/config.py` | `free` added to the providers and made the default (`SELLBIRD_DEFAULT_PROVIDER` overrides it). |
| `sellbird/state.py` | Migration v24: `usage_log.free_calls`; free calls counted per day. |
| `sellbird/main.py` | Daily call cap for free models (`SELLBIRD_FREE_DAILY_CALLS`, default 1000). |
| `sellbird/cli.py` | `status`, `usage` and `train --provider` know the free provider. |
| `sellbird/setup.py` | The setup wizard offers free models first and asks for a Gemini key. |
| `sellbird/dashboard.py`, `sellbird/web/app.js` | Free-model call count and a free-models usage card. |
| `.env.example` | Free model keys. |
| `tests/conftest.py`, `tests/test_free_brain.py` | Upstream tests keep their Claude default; new tests for the free brain. |
| `.github/` | Removed (MintMogul runs these tests in its own workflow). |

## Humanizer on by default (MintMogul)

- `sellbird/humanize.py`, `sellbird/config.py`: the Humanizer editing pass runs on every draft unless `writer.humanizer: false` or `SELLBIRD_HUMANIZER=off`; the skill text falls back to the repo copy in `vendor/playbooks/humanizer/humanizer.md`.

## Shared MintMogul skills (skillmesh)

- `sellbird/free_brain.py`: when Sellbird runs inside the MintMogul repo, every free-brain prompt gets the same expert
  skills the rest of the project uses (hq.skillmesh: cold email, copywriting, prospecting...) and each call's result is
  logged for MintMogul's toolsense learning. `SELLBIRD_SKILLS=off` turns it off; tests run with it off.
