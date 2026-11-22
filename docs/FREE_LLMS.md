# Free AI models for MintMogul (and OpenClaw)

MintMogul runs at **$0** by default (`zero_spend_mode = true`). These brains cost nothing. Set
`brain_provider` in `policy.toml`.

## 1. Local, open-source, fully free: `brain_provider = "ollama"`
Runs on your own machine or server through Ollama (`docker-compose.yml` included). There are no API keys and no rate
limits, and your data stays private. You need the hardware.

| Model (open weights) | License (check the model card) | Size / hardware | Good for |
|---|---|---|---|
| **Qwen3.8-27B** (Alibaba) | Apache 2.0 | 27B, about 24 GB of memory | The best all-round default |
| **Gemma 4** (Google) | Apache 2.0 (as reported) | 2B–31B; small sizes run on 8–12 GB GPUs | Small servers |
| **DeepSeek V4 Flash** | MIT | Very large mixture-of-experts | Powerful servers only |
| **Llama 4** (Meta) | Llama 4 Community License (custom) | Several sizes | General use |
| **Mistral** models | Apache 2.0 (small) or a custom license (Large 4) | Several sizes | General use |
| `qwen2.5:7b-instruct` (the default here) | Apache 2.0 | about 8 GB of RAM | Cheap hosts |

```bash
docker compose up -d
docker compose exec ollama ollama pull qwen2.5:7b-instruct
```

## 1b. Local frontier models on ordinary hardware: `brain_provider = "colibri"`
[colibri](https://github.com/JustVugg/colibri) (Apache-2.0) is a C inference engine for big mixture-of-experts models:
hot experts on the GPU, warm ones in RAM, cold ones streamed from NVMe. It serves an OpenAI-compatible API, which
MintMogul calls at `COLIBRI_URL/v1/chat/completions`. Costs $0 per call; runs on your own machine.

```bash
git clone https://github.com/JustVugg/colibri && cd colibri
./start-here.sh --model qwen36-35b       # 23 GB download, 10-20 GB RAM, CPU works (GPU faster)
# MintMogul: policy.toml social.brain_provider = "colibri"; .env COLIBRI_URL=http://127.0.0.1:8000
```

| colibri model | Download / RAM | Note |
|---|---|---|
| `qwen36-35b` (default) | 23 GB / 10-20 GB | chat + tools, about 6-30 tokens/s |
| `qwen3-coder-30b` | 19 GB / 8-18 GB | best for the free LLM builder (code) |
| `deepseek-v4-flash`, `glm-5.2` | 167-429 GB / 16-32 GB | frontier quality, slow (about 1 token/s) without big GPUs |

Plain `http://` is accepted only for `127.0.0.1`, `localhost` or a compose host named `colibri`; anything else must be
https. Set `COLI_API_KEY` only if you started colibri with one. Its Qwen-Image picture model is **non-commercial**,
so MintMogul does not use it for NFTs or anything it sells.

## 2. Free API tiers (no hardware): `brain_provider = "free_api"`
These use the OpenAI-compatible chat endpoint. Set `FREE_LLM_BASE_URL`, `FREE_LLM_API_KEY` and `FREE_LLM_MODEL` as host secrets.

| Provider | Free tier (approximate, changes often) | Note |
|---|---|---|
| **OpenRouter** `:free` models, e.g. `qwen/qwen3-32b:free`, `openai/gpt-oss-20b:free` | About 20 requests a minute and 50 a day | MintMogul **refuses any OpenRouter model without `:free`**, so it can't incur cost |
| **Groq** (`https://api.groq.com/openai/v1`) | Up to about 14,400 requests a day on small models | Don't add a payment method if you want a hard $0 |
| **Cerebras** | About 1M tokens a day | |
| Google AI Studio (Gemini) | Free tier, with limits shown in AI Studio | Free-tier data may be used to improve Google products |

Free tiers can be cut without notice. If a provider fails, MintMogul falls back to its templates automatically.

## OpenClaw
OpenClaw is an open-source (MIT) personal agent runtime that connects a model to chat apps. It supports the same
free routes: local Ollama (`ollama launch openclaw`), OpenRouter `:free` models, and Groq or Google free tiers.
MintMogul doesn't need OpenClaw to run. OpenClaw and Moltbook agents discover MintMogul through its `/skill.md`.
