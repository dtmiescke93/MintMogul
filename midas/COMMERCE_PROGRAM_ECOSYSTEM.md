# Commerce Program Ecosystem — MintMogul

## Purpose

This is the central inventory of commerce programs, seller tools, supplier routes, APIs, and monetization channels MintMogul can use. The goal is broad coverage without assuming that a program is available, free, approved, or connected merely because it exists.

**Hard exclusion:** no auction sourcing, auction listings, bidding, auction marketplaces, or auction-based liquidation. eBay's ordinary fixed-price Buy It Now research and sales remain in scope. Auction functionality is not.

## Status vocabulary

- **Wired (conditional):** code path exists, but credentials, account eligibility, and a successful live test are still required.
- **Partially wired:** some workflow or credential detection exists; the relevant data/API capability is incomplete.
- **Not wired:** identified opportunity; no confirmed working connector in this branch.
- **Owner enrollment:** a human must apply, register, accept terms, or complete seller verification.
- **Not an API:** a Seller Center / Seller Central research feature that a human account must access; do not represent it as a public API.

## Amazon ecosystem

| Program / capability | MintMogul use | Current status / gate |
|---|---|---|
| Seller Central — Individual / Professional | Seller account, listings, orders, reports | Owner enrollment; no seller account assumed |
| Selling Partner API (SP-API) | Seller-authorized listings, inventory, orders, fees, reports | Not wired as a verified production integration; seller authorization required |
| Product Opportunity Explorer | Demand, search, conversion, reviews, returns, unmet needs | Not an API; Seller Central tool; currently Professional-seller gated |
| Brand Analytics | Search and shopper insights for eligible brands | Not wired; brand/account eligibility |
| FBA | Amazon fulfillment | Existing planning references only; no live inventory movement |
| AWD | Bulk storage and replenishment into Amazon and other channels | Not wired; fees and account eligibility |
| Multi-Channel Fulfillment | Fulfill non-Amazon orders from Amazon inventory | Not wired end-to-end |
| Buy with Prime | Prime checkout and fulfillment on external stores | Not wired; merchant approval/integration |
| Global Selling / Global Logistics | International marketplaces and inbound freight | Not wired; country/product compliance required |
| Amazon Business | Business buyers, quantity pricing, bulk opportunities | Seller setup required |
| Amazon Renewed | Approved refurbished inventory | Approval and sourcing standards required |
| Brand Registry / A+ Content / Brand Store | Build and protect an owned brand | Trademark/brand eligibility; owner enrollment |
| Amazon Associates / Influencer | Referral commissions and creator storefront | Application and policy approval |
| Amazon Ads / Coupons / Deals | Paid promotion and conversion tools | Not enabled; spend requires explicit owner approval |
| Vine / Transparency / Project Zero | Reviews, serialization, brand protection | Eligibility and/or per-unit costs; not enabled |
| Handmade / Merch on Demand / KDP | Handmade, print-on-demand, and publishing revenue | Separate account/application workflows |

Official starting points: [Amazon Seller Programs](https://sell.amazon.com/), [Product Opportunity Explorer](https://sell.amazon.com/tools/product-opportunity-explorer), [SP-API](https://developer-docs.amazon.com/sp-api/).

## Walmart ecosystem

| Program / capability | MintMogul use | Current status / gate |
|---|---|---|
| Walmart Marketplace | Third-party seller channel | Owner enrollment; no seller account assumed |
| Walmart Marketplace APIs | Catalog, feeds, inventory, pricing, orders, returns, reports, WFS | Partially wired only where an authorized connector is configured; API keys and seller approval required |
| Walmart Assortment Growth / Customer Favorites | Demand and assortment-gap leads | Existing conditional Seller Center scanner; recommendations are not proof of sales or stockouts |
| Walmart Fulfillment Services (WFS) | Storage, pick/pack/ship | Research/planning only; no inventory or fulfillment actions |
| WFS Multichannel Solutions | Fulfill orders from other channels | Not wired end-to-end |
| Walmart 1P Supplier APIs | Supplier items, cost feeds, purchase orders, DSV fulfillment, EPCIS | Not wired; supplier onboarding and Retail Link credentials required |
| Walmart Drop Ship Vendor | Supply Walmart while shipping from supplier inventory | Not wired; supplier approval and operational readiness |
| Walmart Open Call | Pitch eligible U.S.-made products to Walmart/Sam's Club | Research/application lead only; owner must apply |
| Supplier Academy / Grow with US | Prepare emerging suppliers for retail readiness | Not wired; program eligibility and enrollment |
| Approved Solution Provider | Build seller software using Walmart APIs | Not wired; application and approval required |
| New-Seller Savings | Referral-fee/WFS/advertising incentives | Existing program task tracker; terms and eligibility must be checked at enrollment |
| Walmart Creator | Affiliate commissions | Existing program task tracker; application/approval required |
| Walmart Connect | Retail media advertising | Not enabled; paid spend prohibited without approval |
| Walmart Restored / Brand Portal / Review programs | Refurbished and brand growth capabilities | Not wired; program-specific approval |

Official starting points: [Walmart Marketplace APIs](https://developer.walmart.com/us-marketplace), [1P Supplier APIs](https://developer.walmart.com/suppliers/), [New-Seller Savings](https://marketplace.walmart.com/new-seller-savings-2026/).

## eBay ecosystem

| Program / capability | MintMogul use | Current status / gate |
|---|---|---|
| eBay Buy APIs / Browse API | Fixed-price listing discovery and product comparison | Not confirmed as a connected live research adapter |
| eBay Sell APIs | Seller-authorized inventory, listings, orders and fulfillment | Credential detection exists; full workflow is not verified |
| Feed API | Bulk listing and inventory workflows | Not wired |
| Marketing API / Promoted Listings | Eligible promotions | Not enabled; advertising fees require owner approval |
| eBay Partner Network | Affiliate commissions | Program tracked; application and attribution testing required |
| Terapeak / Product Research | Sold-price and sell-through research | Seller Hub research path; no completed-sale API integration confirmed |
| eBay Refurbished | Approved refurbished resale | Owner approval and standards required |
| Authenticity Guarantee | Authentication for eligible categories | Program-dependent; not a general supplier verification service |
| eBay International Shipping | International reach | Owner enrollment and shipping eligibility |
| eBay Stores / Markdown Manager / coupons | Storefront and seller promotions | Owner enrollment; fees/discounts must be modeled |
| eBay Partner Program for software providers | Recognition for seller software | **Intentionally excluded from current roadmap:** published 2027 baseline includes Auction listing support. MintMogul will not implement auction support to qualify. |

Ordinary fixed-price eBay listings remain in scope. No auctions, bidding, or auction search. Official starting points: [eBay Developers](https://developer.ebay.com/), [eBay Partner Network](https://partnernetwork.ebay.com/), [eBay Partner Program requirements](https://www.developer.ebay.com/grow/ebay-partner-program).

## Other commerce and supplier ecosystems

| Ecosystem | Opportunities to track | Current status |
|---|---|---|
| Shopify | Collective, Marketplace Connect, Shop app, affiliate/partner referrals, merchant storefronts | Store discovery exists for myshopify domains; custom domains and authenticated APIs need work |
| TikTok Shop | Seller, Affiliate, creator marketplace, fulfillment, ads | Source discovery only; seller/affiliate authorization not connected |
| Etsy | Seller, Share & Save, Offsite Ads, Etsy Ads, Star Seller | Source discovery only; no authenticated seller operations |
| Target Plus | Invite-only marketplace seller program | Research/application lead only |
| Alibaba / AliExpress | Wholesale supplier catalogs, Trade Assurance, dropship listings | Search leads only; supplier verification and API authorization required |
| CJdropshipping | Catalog, product sourcing, fulfillment | Existing optional connector is used in the Walmart gap workflow when configured; not a universal verified supplier feed |
| Direct Liquidation / BULQ / Via Trading | Non-auction bulk and overstock supply | Search discovery only; exact manifest, condition, freight and inventory must be verified |
| Impact, CJ Affiliate, Awin, Rakuten, FlexOffers, AvantLink, Partnerize, PartnerStack, Skimlinks, Sovrn | Affiliate merchant and software referral programs | Not wired as a unified network connector |
| Independent DTC stores | Brand-direct wholesale, affiliate, creator and reseller programs | Shopify-hosted discovery is partial; custom storefront and program discovery needs expansion |
| B2B distributors | Authorized dealer, reseller, dropship, volume and referral programs | Supplier search is generic; no broad verified distributor catalog integration |
| Refurbished / open-box / outlet retailers | Condition-graded inventory and clearance | Some named source channels exist; most feeds and condition-specific pricing are not connected |
| Digital products / SaaS / APIs | Templates, datasets, software, agent tools, recurring subscriptions and B2B licensing | Existing MIDAS digital-product capabilities; no unified demand/affiliate program registry |

## Revenue models to evaluate

1. Buy wholesale or authorized inventory and resell at a verified net margin.
2. Supplier / distributor referral and lead-generation fees where written terms permit them.
3. Affiliate commissions from approved networks and direct merchant programs.
4. Creator / social commerce commissions and seller-funded creator campaigns.
5. Seller software subscriptions for research, inventory, repricing, and sourcing intelligence.
6. B2B data products and paid research reports using licensed, permitted data.
7. Private-label and product improvement from validated unmet demand.
8. Print-on-demand, digital downloads, software tools, APIs, and agent-facing products.
9. Cross-channel fulfillment and inventory services after account and fee verification.

## Integration audit snapshot for this branch

- Retail source discovery: broad non-auction source registry and search-based lead intake exist.
- Retail supplier qualification: owner-supplied evidence, exact-match, stock, MOQ, and cost gates exist.
- Economics: basic screening calculator exists; fee defaults are placeholders, not actual category/account quotes.
- Walmart: conditional Assortment Growth scanner exists; direct Marketplace and 1P Supplier APIs are not broadly integrated.
- Amazon: Product Opportunity Explorer is a Seller Central research tool, not a public API; Amazon product research API is not connected. SP-API is not confirmed as production-connected.
- eBay: seller API credential detection exists; completed-sale research adapter is not integrated.
- Programs: `midas/midas/programs.py` already tracks a subset of programs and creates owner tasks when its internal qualification predicates pass. That is not proof of application approval or external integration.
- Program visibility: this endpoint and Retail Ops panel expose the existing program tracker. Programs not yet in the tracker are documented here as integration targets.
- Tests: this branch adds focused API coverage; tests must pass in CI before merging.
- Execution: zero-spend, no-purchase, no-supplier-contact, no-live-listing safeguards remain in force.

## Non-negotiable validation rules

- Never infer completed sales from search snippets, active listings, bestseller badges, or stockout claims.
- Never infer supplier authorization, exact model, live stock, MOQ, landed cost, or warranty from a search result.
- Keep source marketplace separate from destination sales channel when calculating fees.
- Replace fee placeholders with the current category/account fee schedule before a purchase decision.
- Store program URLs, application requirements, country restrictions, approval state, API scopes, terms, commission basis, cookie window, payout threshold, and last-verified timestamp.
- Do not store credentials in source control. Use environment secrets and authorized OAuth flows.
- No paid program, advertising, inventory purchase, payment, supplier outreach, or public listing is activated automatically.
- No auction source or auction functionality may be added.
