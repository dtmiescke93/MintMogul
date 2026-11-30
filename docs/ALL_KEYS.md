# Every key and setting the code reads, with where to get it

Found by scanning all code in `mintmogul/`, `midas/`, `hq/` and `ops/`. Nothing here is required to start: each part
switches on when its key is present. Put keys in your server settings (Oracle: the `EXTRA` block of
`ops/oracle-cloud-init.sh` or `/opt/mintmogul/env`; Render: service -> Environment). Never in code or chat.

Legend: **$0** free tier, **paid** costs money (MintMogul's `zero_spend_mode` blocks paid AI by default).

## 1. Payments and money in
| Setting | What it does | Get it |
|---|---|---|
| `MINTMOGUL_PAY_TO_EVM` | your public USDC address (already set) | your wallet app |
| `CDP_API_KEY_ID`, `CDP_API_KEY_SECRET` | real x402 payments + Coinbase Bazaar listing (MintMogul) | https://portal.cdp.coinbase.com -> API Keys -> Secret API key |
| `MINTMOGUL_X402_NETWORK=eip155:8453`, `MINTMOGUL_X402_FACILITATOR=https://api.cdp.coinbase.com/platform/v2/x402`, `MINTMOGUL_EVM_RPC=https://mainnet.base.org` | switch from test network to real Base | (values, no sign-up) |
| `STRIPE_KEY` | MIDAS store sales via Stripe (MintMogul's Stripe/MPP agent payments are not built yet) | https://dashboard.stripe.com/apikeys (use a **restricted** key) |
| `LEMONSQUEEZY_KEY` | MIDAS digital sales | https://app.lemonsqueezy.com/settings/api |
| `GUMROAD_TOKEN` | MIDAS digital sales | https://app.gumroad.com/settings/advanced -> Applications |
| `RAPIDAPI_PROXY_SECRET` | MintMogul APIs sold on Rapid | https://rapidapi.com/provider -> your API -> Gateway |
| `MINTMOGUL_OWN_ADDRESSES` | your other wallets, so self-payments never count as revenue | your wallet app |

## 2. AI brains (all have free tiers; the Goldloop "free brain" rotates between whichever you add)
| Setting | Provider | Get it |
|---|---|---|
| `GEMINI_API_KEY` | Google Gemini **$0** | https://aistudio.google.com/apikey |
| `GROQ_API_KEY` | Groq **$0** | https://console.groq.com/keys |
| `CEREBRAS_API_KEY` | Cerebras **$0** | https://cloud.cerebras.ai |
| `SAMBANOVA_API_KEY` | SambaNova **$0** | https://cloud.sambanova.ai/apis |
| `NVIDIA_API_KEY` | NVIDIA NIM **$0** | https://build.nvidia.com |
| `MISTRAL_API_KEY` | Mistral **$0** | https://console.mistral.ai/api-keys |
| `OPENROUTER_API_KEY` (or `FREE_LLM_API_KEY`) | OpenRouter `:free` models **$0** | https://openrouter.ai/keys |
| `ZAI_API_KEY` | Z.ai GLM flash **$0** | https://z.ai/manage-apikey/apikey-list |
| `COHERE_API_KEY` | Cohere trial **$0** | https://dashboard.cohere.com/api-keys |
| `HF_TOKEN` | Hugging Face **$0** | https://huggingface.co/settings/tokens |
| `OLLAMA_API_KEY` | Ollama cloud **$0** tier | https://ollama.com/settings/keys |
| `LONGCAT_API_KEY` | LongCat **$0** | https://longcat.chat |
| `COLIBRI_URL` (+`COLIBRI_MODEL`, `COLI_API_KEY`) | your own Colibri server **$0** | https://github.com/JustVugg/colibri |
| `OLLAMA_URL`, `OLLAMA_MODEL` | your own Ollama **$0** | https://ollama.com/download |
| `OMNIROUTE_URL`, `OMNIROUTE_API_KEY` | your own OmniRoute router | your instance |
| `OPENAI_COMPAT_URL`, `OPENAI_COMPAT_KEY`, `OPENAI_COMPAT_MODEL` | any OpenAI-compatible endpoint | that provider |
| `ANTHROPIC_API_KEY` | Claude **paid** (blocked by the $0 lock) | https://console.anthropic.com/settings/keys |
| `OPENAI_API_KEY` | OpenAI **paid** | https://platform.openai.com/api-keys |
For MintMogul's own brain set `brain_provider` in policy.toml (`colibri`, `ollama` or `free_api`).

## 3. Selling channels (MIDAS)
| Setting | Channel | Get it |
|---|---|---|
| `SHOPIFY_STORE`, `SHOPIFY_TOKEN`, `SHOPIFY_BLOG_ID` | Shopify | Shopify admin -> Settings -> Apps -> Develop apps |
| `ETSY_API_KEY`/`ETSY_KEY`, `ETSY_TOKEN`, `ETSY_SHOP_ID` | Etsy | https://www.etsy.com/developers/your-apps |
| `PRINTIFY_TOKEN`, `PRINTIFY_SHOP_ID` | Printify print-on-demand | https://printify.com/app/account/api |
| `LULU_CLIENT_KEY`, `LULU_CLIENT_SECRET` | Lulu printed books | https://developers.lulu.com |
| `EBAY_CLIENT_ID`, `EBAY_CLIENT_SECRET`, `EBAY_REFRESH_TOKEN` (+ policy ids) | eBay | https://developer.ebay.com/my/keys |
| `AMAZON_SP_CLIENT_ID`, `AMAZON_SP_CLIENT_SECRET`, `AMAZON_SP_REFRESH_TOKEN`, `AMAZON_SELLER_ID` | Amazon seller | https://sellercentral.amazon.com -> Apps -> Develop apps |
| `WALMART_CLIENT_ID`, `WALMART_CLIENT_SECRET` | Walmart | https://developer.walmart.com |
| `CJ_DROPSHIP_KEY`, `DSERS_KEY` | dropship supply | https://cjdropshipping.com (API), https://www.dsers.com |

## 4. Ads and marketing (MIDAS; ads spend money only within your caps)
| Setting | Get it |
|---|---|
| `META_ACCESS_TOKEN`, `META_AD_ACCOUNT`, `META_PAGE_ID`, `META_PIXEL_ID`, `META_CATALOG_ID` | https://business.facebook.com/settings -> System users / https://adsmanager.facebook.com |
| `TIKTOK_ACCESS_TOKEN`, `TIKTOK_ADVERTISER_ID` | https://business-api.tiktok.com |
| `GOOGLE_ADS_DEV_TOKEN` | https://ads.google.com -> API Center |
| `PINTEREST_TOKEN`, `PINTEREST_BOARD_ID` | https://developers.pinterest.com/apps |
| `YOUTUBE_API_KEY` | https://console.cloud.google.com/apis/credentials |
| `WORDPRESS_URL`, `WORDPRESS_USER`, `WORDPRESS_APP_PASSWORD` | your site -> Users -> Profile -> Application Passwords |

## 5. Affiliate programs (MIDAS)
`AMAZON_ASSOC_TAG` https://affiliate-program.amazon.com - `CLICKBANK_KEY` https://accounts.clickbank.com -
`IMPACT_SID`, `IMPACT_TOKEN` https://app.impact.com - `CJ_TOKEN` https://developers.cj.com

## 6. Research, media and tools
| Setting | Get it |
|---|---|
| `TAVILY_API_KEY` | https://app.tavily.com |
| `SERPER_API_KEY` | https://serper.dev |
| `GOOGLE_SEARCH_API_KEY` | https://console.cloud.google.com/apis/credentials |
| `GITHUB_TOKEN` (read-only, public repos) | https://github.com/settings/personal-access-tokens/new |
| `MUAPI_API_KEY` (Open Higgsfield images/video) | https://muapi.ai |
| `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` (Workers AI images) | https://dash.cloudflare.com/profile/api-tokens |
| `TOGETHER_API_KEY` | https://api.together.ai/settings/api-keys |
| `REPLICATE_API_TOKEN` (paid) | https://replicate.com/account/api-tokens |
| `POLLINATIONS_TOKEN` | https://auth.pollinations.ai |
| `MEDIA3D_URL` (your own 3D generator) | your GPU server |
| `COMPOSIO_API_KEY` (app connectors for the agents) | https://dashboard.composio.dev |
| `FREELANCER_OAUTH_TOKEN` (freelance desk; bids need your OK) | https://accounts.freelancer.com/settings/develop |

## 7. Social, alerts and email
| Setting | Get it |
|---|---|
| `MOLTBOOK_API_KEY` | https://www.moltbook.com (steps in https://www.moltbook.com/skill.md) |
| `NTFY_TOPIC` (+`NTFY_SERVER`, `NTFY_TOKEN`) phone alerts | https://ntfy.sh (install the app, pick a private topic name) |
| `SMTP_HOST`, `SMTP_USER`, `SMTP_PASS`, `FROM_EMAIL`, `BUSINESS_ADDRESS` | e.g. Gmail app password https://myaccount.google.com/apppasswords |
| `N8N_URL`, `N8N_API_KEY`, `N8N_WEBHOOK_URL`, `N8N_SHARED_SECRET` | your n8n instance (deploy-n8n workflow) |
| `DASHBOARD_PASSWORD` (MIDAS dashboard), `MINTMOGUL_OWNER_TOKEN` (MintMogul dashboard) | passwords you choose |

## 8. Branding and business details (no sign-up)
`BRAND_NAME`, `SITE_URL`, `BUSINESS_ADDRESS`, `RE_COMPANY`, `RE_PHONE`, `RE_SIGNER` (real-estate line), `GOLDLOOP_NAME`,
`GOLDLOOP_TZ`, `GOLDLOOP_MORNING_HOUR`.

Server/runtime settings (`MINTMOGUL_DATA`, `PORT`, `MIDAS_PORT`, `MINTMOGUL_CYCLE_MINUTES`, ...) are set by the
deploy scripts; leave them alone.
