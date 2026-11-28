# Everything connected, and how Goldloop uses it (Nov 28, 2026)

## Claude connectors
| Connector | Status | How Goldloop uses it |
|---|---|---|
| Zapier | connected | **Server bridge** (`hq/bridges.py`, `ZAPIER_MCP_TOKEN`): 9,000+ apps; reads run, writes wait for your yes |
| Composio | connected | **Server bridge** (`COMPOSIO_API_KEY`): 500+ apps, same rule |
| Flashloop | connected, 0 credits | Premium video engine later (docs/flashloop.md) |
| Shopify | connected | Server uses `SHOPIFY_TOKEN`; Claude-side for store previews, names, analytics |
| Supermetrics | connected | Claude-side weekly report (ads/social numbers) into knowledge/claude-reports/ |
| G2 | connected | Claude-side: software categories buyers research, for SaaS affiliate picks |
| Floot | connected | Optional: host a storefront/app with payments (costs Floot credits) |
| Tavily | needs reconnect | Server uses `TAVILY_API_KEY` directly (1,000 free searches/month) |
| Canva | needs reconnect | Claude-side: book covers, pins from templates |
| Amazon Selling Partner, Metricool, MailerLite, Mailchimp, Shippo | not finished connecting | Finish in Claude settings if you want them; MailerLite (free plan) would be a good email list |
| Alpha Vantage, FMP, Twelve Data, Zacks, Bigdata, Crypto.com, Gemini, Quartr, Clear Street, Moody's, viaNexus, Coinversa, Massive, IBKR, CoinDesk, LunarCrush | various | For your trading/Kalshi bots, not Goldloop |
| CB Insights, Harmonic, ChartMogul, Intercom, monday.com, MuleSoft, MyChatBot, OneSignal, Local Falcon, MT Newswires, v0, Windsor.ai | various | Not needed for Goldloop now |

## Repos and tools already inside Goldloop
claude-video (Watch), obsidian-skills, marketingskills, agency-agents, impeccable, last30days, humanizer,
mattpocock skills, awesome-mcp-servers + Resource Bible catalog (1,744 tools, checked weekly by the tool hunter),
Open Higgsfield (Muapi, paid per use: only after sales), Pollinations, Cloudflare Workers AI, Kokoro, Piper, espeak-ng.

## Optional Claude scheduled task (weekly analyst)
Prompt: "Use Supermetrics, G2 and Shopify. Write a short report of last week's ad/social numbers, store sales and
the software categories buyers are researching. Save it as knowledge/claude-reports/<date>.md in
dtmiescke93/MintMogul and push. Read only; change nothing in any account."
