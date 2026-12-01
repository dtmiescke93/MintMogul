# Shared integration adapter infrastructure

This runtime is the common execution layer for every provider, source, marketplace, social
channel, research feed, automation bridge and media service in the MintMogul integration
inventory. It is deliberately provider-neutral so the same controls apply consistently.

## Implemented in this phase

- Stable adapter metadata and versioning.
- Read-only operation contract; write-like operation names are rejected.
- Credential-presence helper that never returns or stores credential values.
- Bounded retry for explicitly classified transient errors; permanent errors are not retried.
- Per-adapter request pacing.
- Persistent circuit-breaker state after repeated failures.
- Durable audit metadata: adapter, operation, outcome, attempts, latency, source ID,
  timestamp, sanitized error class and a SHA-256 request-shape fingerprint.
- No automatic provider calls, account linking, OAuth, publishing, purchases, payment,
  refund, payout, or secret creation.

## Applying it across the full integration inventory

Every inventory record must have a thin provider adapter implementing `spec`,
`healthcheck(timeout=...)`, and `read(operation, params, timeout=...)`. Provider-specific
parsing belongs in that adapter; retry, pacing, circuit state and audit belong here.
Adapters are registered disabled until credentials, terms, scopes and read-only probes are
approved. This lets all 99 integration slots share one operational standard without
pretending that an unimplemented provider adapter is already connected.

## Status semantics

- `inventoried`: provider/source is named in the integration catalog.
- `scaffolded`: adapter contract and metadata exist, but provider-specific calls are absent.
- `implemented`: provider-specific read adapter exists and has contract tests.
- `configured`: required credential names are present; not proof they authenticate.
- `verified_read`: an approved read-only probe succeeded.
- `enabled`: operational activation approved; defaults to false.

Never upgrade a status because a package, secret name, URL, or workflow file merely exists.


## Exact 99-target reconciliation

The commerce target catalog is generated from the canonical MIDAS program registry:
- 90 existing seller, fulfillment, brand, advertising, creator, publishing and affiliate program records.
- 9 distinct platform adapter surfaces: Amazon, Walmart, eBay fixed-price, Meta, Target Plus, TikTok Shop, Etsy, Shopify and CJdropshipping.
- The current retail discovery registry contributes 65 non-auction source entries, reported separately from the 99 targets, so a store domain is not incorrectly counted as an authenticated API integration.

All 99 targets appear in the Goldloop status snapshot. Program qualification continues to use MIDAS's existing predicates. Platform adapter records remain scaffold-only. Every target is disabled and read-only; no network call is made by catalog loading. Auction sources remain excluded.


## 99-target API reconciliation (2026-11-30)

`hq/commerce_api_map.py` maps the canonical 90 programs and 9 platform surfaces to
shared provider API families. Multiple programs intentionally reuse one provider API;
programs that require account enrollment or a Seller Center setting are marked
`program_enrollment_only`, not falsely represented as API endpoints.

The provider map includes marketplace APIs (Amazon SP-API/Creators/Ads, Walmart
Marketplace/Supplier/Connect, eBay Buy/Browse/Sell/Partner, Meta Graph/Commerce,
Target Plus, TikTok Shop, Etsy Open API, Shopify Admin), supplier/print APIs
(CJdropshipping, Printify, Lulu), and affiliate networks (impact.com, CJ Affiliate,
Awin, Rakuten, FlexOffers, AvantLink, Partnerize, PartnerStack, Skimlinks and Sovrn),
plus Google Merchant and Pinterest Catalog APIs for Shopify's multi-channel distribution.

The integration registry now inventories credential requirements for the additional
provider families. Inventory is not implementation: these new records remain disabled,
and most still require provider-specific read adapters, approved scopes, credentials,
terms review and contract tests. Existing connector classes in MIDAS are audited
separately; their presence does not authorize their write-capable methods.

No credentials were added, no accounts were enrolled, no API calls were made, and no
paid service was activated in this phase. Inventory rule (owner's choice): no home fulfillment;
seller-owned stock is allowed only in a marketplace warehouse (e.g. Walmart WFS) inside the capped
stock budget in walmart_gaps. Setting inventory_free_only=true switches to supplier-direct only.


## First provider read-adapter wave

`hq/commerce_adapters.py` now wraps the existing Shopify, Etsy, Amazon SP-API,
Walmart Marketplace, eBay Sell and CJdropshipping connectors behind a strict read
allowlist. Available operations are limited to sales/order reporting, Walmart
assortment/restock reporting and CJ supplier catalog search. Existing create/list,
publish, offer, order and ad methods are not exposed through these HQ facades.

All six wrappers deliberately ship with `terms_reviewed=False` and
`approved_read_only=False`. The shared runtime blocks calls until both gates are
explicitly reviewed and approved. Tests use fakes only; no provider network call is
made by importing or testing the adapters.

The credential inventory was reconciled to the actual connector environment-variable
names for Amazon SP-API, Walmart, eBay, Etsy, Shopify, Meta catalog, Printify and
CJdropshipping. This avoids the dangerous state where the dashboard says credentials
are configured under names the code never reads.
