# Goldloop brain provider routing

Goldloop uses a free-first LLM router. Existing free-tier providers and self-hosted models remain the default.

## DeepSeek

- Cloud API: optional, metered provider at `https://api.deepseek.com`.
- Default model: `deepseek-flash`; the official model alias currently resolves to DeepSeek V4.1 Flash.
- Reasoning: thinking mode enabled with high reasoning effort.
- Opt-in only: set `DEEPSEEK_ENABLED=true` and store `DEEPSEEK_API_KEY` in the deployment secret manager.
- Request guard: 5 successful requests per UTC day by default; override with `BRAIN_DAILY_DEEPSEEK`.
- The request guard is not a dollar-spend cap. Token charges vary with input/output volume and current provider pricing. Do not enable unless API billing is acceptable.
- No key is created, no credit is purchased, and no request is made by this code change.

## Zero-API-cost DeepSeek option

Use the existing Ollama provider with a locally hosted DeepSeek model and set `OLLAMA_URL` and `OLLAMA_MODEL`. This avoids DeepSeek API token charges, but requires compute and memory on the machine running Ollama; it is not a free hosted cloud service.

Official API documentation: https://api-docs.deepseek.com/
