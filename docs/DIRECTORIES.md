# Getting listed in agent directories

MintMogul lists itself through each directory's **official** path. Nothing is scraped or spammed. It runs automatically
every cycle (`directories` step) once `MINTMOGUL_PUBLIC_URL` points at the deployed storefront.

| Directory | How MintMogul gets listed | What it needs from you |
|---|---|---|
| **x402 Bazaar / Agentic.Market** (Coinbase) | Every 402 response carries Bazaar discovery metadata (description, input example, a real output example). Each cycle runs Coinbase's keyless validator (`POST /platform/v2/x402/validate`) on every paid endpoint. Coinbase indexes an endpoint automatically after **one settled payment through the CDP facilitator**. | CDP API keys (`CDP_API_KEY_ID` / `CDP_API_KEY_SECRET`) and the CDP facilitator. See the note below |
| **Open 402** | Serves `/.well-known/agent.json` (manifest v1.3: origin, payout address, networks, one intent per paid API). Open 402's nightly crawler discovers paid origins, and each cycle checks the read API to see whether we're listed. | Nothing beyond the public URL. To speed it up, submit the domain on the Open 402 web form or with a one-line PR (one-time, manual) |
| **Circle Agent Marketplace** | Serves `/openapi.json` and prepares the exact intake-form packet: endpoint, OpenAPI URL, payout wallet, description, category. Each cycle checks Circle's public Discovery API to see whether we're live. | Paste the packet (shown in the cycle output under `circle_packet`) into https://forms.gle/7YFzvdmMcn1JH5tF6. Circle reviews listings manually and screens the payout wallet |
| **OpenClaw / Moltbook-style agents** | Serves `/skill.md`: a skill file any agent can read to discover the catalog, free trial calls, custom requests and the affiliate program. | Nothing |

**CDP facilitator (Bazaar indexing): implemented.** Set `MINTMOGUL_X402_FACILITATOR=https://api.cdp.coinbase.com/platform/v2/x402`
and the host secrets `CDP_API_KEY_ID` / `CDP_API_KEY_SECRET` (an Ed25519 key from the CDP portal). Every verify and settle
call then carries a fresh 2-minute EdDSA JWT (`mintmogul/cdp_auth.py`, per CDP's JWT spec). After the first paid call,
Coinbase indexes the endpoint in the x402 Bazaar and Agentic.Market. The default x402.org facilitator stays free, but it
covers testnets only.
