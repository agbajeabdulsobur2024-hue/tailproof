# Part 3 — Data-Provider Architecture: Can CoinGecko Support Tailproof's Evidence Requirements?

**Scope:** Part 3 of the Tailproof product-validation report. Research only.
No pipeline built, no integration code written, no models implemented.
**Date:** 2 December 2026.
**Basis:** (a) the prior feasibility investigation
(`~/workspace/tailproof-feasibility/REPORT.md`, `evidence/ohlcv_results.json` —
**18 pools, not 22**; see Part 1, Finding 1 — the report's headline "22" is
a counting error, the results file contains 18 pool codes A1–A5, I1–I5,
M1–M5, L1, L2, X1, and every "22/22" in it should read "18/18");
(b) new keyless API probes run for this part on 2 Dec 2026 (recorded in §1);
(c) official documentation and pricing pages opened 2 Dec 2026;
(d) three delegated research passes (Birdeye/DexScreener/Solscan;
Helius/QuickNode/Alchemy; Moralis/Bitquery/Dune/Flipside/Goldsky/Allium)
whose findings are synthesised here — no provider is credited on a
marketing claim alone, and every price is either from an official page
opened in this research or explicitly labelled secondary-sourced.

**Labels used throughout:** VERIFIED (seen in official docs or a live probe
I or a delegated researcher ran), INFERRED (follows from verified facts),
HYPOTHESIS, UNKNOWN. Prices are dated 2 Dec 2026 and change; re-check
before budgeting.

## 1. CoinGecko / GeckoTerminal — capability-by-capability verdict

### 1.1 What I probed myself (2 Dec 2026, keyless, from this VM)

| Probe | Result |
|---|---|
| `GET /networks/solana/pools/{M1}/trades` (JOB destination) | HTTP 200, **300 trades**, newest first, with `block_number`, `block_timestamp`, `tx_hash`, `tx_from_address`, `kind`, amounts |
| `GET /networks/solana/pools/{I1}/trades` (inactive pump-fun pool) | HTTP 200, **0 trades** (`data: []`) |
| `GET /networks/solana/tokens/{JOB mint}` | HTTP 200 — name/symbol/decimals/supply/price/FDV/market cap/h24 volume/total reserve; `launchpad_details`: `graduation_percentage: null, completed: false, migrated_destination_pool_address: null` |
| Same token endpoint for GROKTIMUS, Chadmas, OTIME | HTTP 200 each. GROKTIMUS: `completed: true, completed_at: 2026-11-29T22:22:07, migrated_destination_pool_address: 2ubbtHUH…` — **correct**. Chadmas: `completed: true, completed_at: 2026-11-30T06:34:25, migrated: 4xhLMdWLP…` — **correct**. OTIME (ungraduated LaunchLab): `graduation_percentage: 3.52, completed: false` — **correct** |
| `GET /networks/solana/tokens/{JOB}/top_holders` | **HTTP 401 Unauthorized** |
| `GET /networks/solana/tokens/{JOB}/top_traders` | **HTTP 401 Unauthorized** |
| `GET /networks/solana/pools/{M1}/liquidity_events` | **HTTP 401 Unauthorized** |
| `GET /networks/solana/pools/{M1}/trades/range?from=…&to=…` | **HTTP 401 Unauthorized** |
| `GET /networks/solana/tokens/{JOB}/ohlcv/day?aggregate=1&limit=5` | **HTTP 401 Unauthorized** |
| `GET /networks/solana/pools/{M1}/info` | HTTP 200 — token metadata incl. `gt_score: 85.45`, `gt_verified: true`, categories, `holders: {count: 2586, distribution_percentage: {top_10: 9.4955, 11_20: 4.865, 21_40: 8.319, rest: 77.3205}}`, `mint_authority: "no"`, `freeze_authority: "no"`, `is_honeypot: "unknown"`, `developer_address`, `developer_holding_percentage: 1.04`, and the same (wrong) `launchpad_details` as the token endpoint |

### 1.2 Verdicts

| Capability | Free public API | Verdict |
|---|---|---|
| **Pool OHLCV** | VERIFIED — 18-pool sample: daily complete to creation for pools <~183 days; 1m at 1,000 candles/call, paginable via `before_timestamp` (1-candle overlap, dedupe required); inactive pools return old candles (up to 21 months). Limits: daily capped at 183 candles for older active pools (ACT/Pnut stop at 2026-06-03); 1m backfill is ~40+ calls per active pool per month; transient empty HTTP-200 responses (4 in ~130 calls, all resolved on retest); 429s below the documented 30/min; one 504, one read timeout, one 401 on pagination. | **Usable, with a retry/verification layer. Central.** |
| **Historical trades** | VERIFIED, narrow — last **300 trades from the last 24h only** (docs: TrenchClaw notes; probe returned exactly 300 for M1, 0 for inactive I1). No pagination on the free endpoint. `trades/range` (time-ranged) is **401 — Pro only**. | **Insufficient for history. Recent-only.** |
| **Token information** | VERIFIED — name, symbol, decimals, supply, price, FDV, market cap, h24 volume, total reserve, image, CoinGecko coin id. Pool `info` adds websites/socials, description, `gt_score`/`gt_verified`, categories. | **Usable. Central.** |
| **Launchpad information** | VERIFIED, **unreliable as a sole source** — `launchpad_details` (`graduation_percentage`, `completed`, `completed_at`, `migrated_destination_pool_address`) is correct for 2 of 3 graduated tokens tested and **wrong for JOB** (`completed: false`, no destination, despite migration on 2026-10-27 with bonding-curve reserve $0 and an active destination pool). No separate graduation/migration endpoint exists; migration must be corroborated via token→pools + pool state. | **Hint only. Never sole evidence.** |
| **Graduation / migration information** | No dedicated endpoint. INFERRED from `launchpad_details` + `tokens/{mint}/pools` (base-side filtering required — the endpoint returns quote-side pools too) + `pool_created_at` matching. Worked for 4/4 PumpSwap pairs in the feasibility sample; LaunchLab linkage unverified. | **Derivable, not native.** |
| **Top traders** | **401 on the free API — Pro only.** Docs example shows owner/volume/trades/tags. Which paid tier unlocks it: UNKNOWN. | **Not available free.** |
| **Holder information and history** | Split verdict. **Free snapshot exists:** pool `info` returns holder *count* and *distribution buckets* (top-10 / 11–20 / 21–40 / rest %) — verified for JOB (2,586 holders, top-10 9.5%). **Individual top holders: 401 — Pro only** (docs: Beta, max 40 holders for Solana, optional PnL details). **Holder history (`holders_chart`): Pro only** (not probed keyless; listed in the Pro endpoint overview). No free holder history of any kind. | **Snapshot only, free. History and identities are paid.** |
| **Liquidity-related events** | **401 on the free API — Pro only** (`liquidity_events`: add/remove events by pool). Free gives only the *current* level: `reserve_in_usd` on the pool endpoint. Liquidity *change* over time must be derived from repeated reserve snapshots (current-only each time) or from a secondary source. | **Not available free.** |
| **Discovery of inactive pools** | VERIFIED absent — dex-pool/new-pool/trending lists are activity-ranked (page 10 of pump-fun pools still ≥1,633 trades/24h; 0 inactive pools in 232 discovered). Token→pools needs base-side filtering and paging (20/page). | **Not usable for discovery.** |
| **Token-level OHLCV** | **401 on the free API — Pro only.** Pool-level OHLCV is the free route; token-level aggregation must be built by joining pools. | **Not available free.** |
| **Pool metadata / security flags** | VERIFIED free via pool `info`: mint/freeze authority, `is_honeypot` (returned `"unknown"` for JOB — i.e. the field exists but is frequently unpopulated), developer address + holding %, GT score/verification. Useful as *corroboration*, not as a verdict. | **Usable, weak on honeypot.** |

### 1.3 CoinGecko pricing (what is known, and what is not)

- Official pricing page (`coingecko.com/en/api/pricing`, opened 2 Dec 2026)
  confirms the structure: call credits/month 10k / 100k / 500k / 2M / custom;
  rate limits 100 / 300 / 500 / 500 / 1,000 per min; overage $0.0005/call;
  pool OHLCV history **6 months on lower tiers, from 2021 on higher tiers**;
  "Top & Historical Token Holders" and "Top Token Traders" listed as Pro
  features; WebSocket from Basic plan up. The page's extracted text did
  not expose plan names or dollar prices, so dollar figures below are
  **secondary-sourced** (multiple independent pages citing the official
  page, checked Nov 2026, mutually consistent): Demo $0 (10k credits,
  100/min); Basic **$35/mo** (100k, 300/min); Analyst **$129/mo** (500k,
  500/min); Lite **$499/mo** (2M, 500/min); Pro **$999/mo** (5M, 1,000/min);
  Enterprise custom. Annual billing ~17–20% lower.
- **UNKNOWN:** which paid tier unlocks `top_holders` / `top_traders` /
  `liquidity_events` / `trades/range`. Do not budget on the assumption that
  Analyst ($129) includes them — verify against the plan's endpoint list
  before committing. The free public GeckoTerminal endpoint
  (`api.geckoterminal.com/api/v2`, keyless, documented 30 req/min) is
  distinct from the Demo Pro API key (10k credits/mo, 100/min); the
  feasibility test used the keyless endpoint.
- **INFERRED:** even on a paid tier, CoinGecko does not solve discovery
  of inactive pools, bonding-curve trade history, or holder history
  beyond its (Beta) holders chart. Paying CoinGecko buys rate limit,
  depth (OHLCV from 2021), and the gated endpoints — not a different
  data model.

### 1.4 Is "CoinGecko as a meaningful, central provider" defensible?

**Yes, conditionally — VERIFIED with limits.** CoinGecko is the only
provider in this research with *verified* OHLCV for inactive pools
(including 21-month-old candles), the only free source of pool/token
current state and metadata, and the only source whose launchpad hint
(`launchpad_details`) sometimes directly names the migration
destination. That is a genuine centre: price history, pool state,
identity metadata, and discovery of *active* pools. But it is
**not defensible as CoinGecko-only**: the two signals that most need
evidence — liquidity removal (Signal B) and holder concentration
(Signal C) — require endpoints that are 401 on the free API; historical
trades stop at 300/24h; discovery of inactive pools is absent; and
bonding-curve history is thin (3 of 4 graduated pools: 1 one-minute
candle). "CoinGecko-first, not CoinGecko-only" is the defensible
architecture. Any design that claims CoinGecko alone covers Signals B
and C on the free tier is false.

## 2. Alternative providers — what was verified

All prices dated 2 Dec 2026, from official pages opened in this research
unless labelled secondary-sourced. No provider was credited on a marketing
claim alone; where only docs (no keyed probe) support a capability, that
is stated. **No keyed/authenticated data probe succeeded for any
alternative provider** (no API keys held or requested) — so depth on
old/inactive tokens is UNKNOWN for every alternative except where a
keyless probe or an explicit docs statement settles it.

### 2.1 Birdeye — the cheap REST workhorse (best secondary overall)

- **VERIFIED (official docs, `data.birdeye.so`):** OHLCV v3 —
  intervals 1s–1M, `count_limit` up to **5,000 candles/call**, on the
  free Standard tier; `chart_type=price|mcap`. Historical trades via
  `seek_by_time` (**Lite+ only**, 12 CU/call, `before_time`/`after_time`,
  `tx_type=swap|add|remove|all`, limit 1–100, offset ≤10,000 per window;
  docs example shows `"source": "pump_dot_fun"`). Liquidity history
  (**Lite+**, Solana-only, resolutions 1m–1D, max 100 records/call,
  **data from 2024-01-01**). Holder-count chart (**Lite+**, 30 CU,
  max 100 points/call, intervals 1d/1h/1m/1s). Top traders (Standard/free
  tier). `token_security` — creator/owner, top-10 holder %, mint/freeze
  authority (**Lite+**). Token creation info (**Lite+**), new listings
  (all tiers). DEX coverage lists Pump.fun, Pump AMM, Raydium LaunchLab,
  Meteora DBC (300+ venues).
- **Pricing (official pricing page, opened 2 Dec 2026):** Standard (free)
  $0, 30,000 CU/mo, 1 rps, no WebSocket; Lite **$39/mo**, 2.5M CU,
  15 rps; Starter $99/mo, 8M CU; Starter Plus $125/mo, 10M CU;
  Premium $199/mo, 20M CU; Business $499/mo, 60M CU; B-15/B-30/B-50
  $899/$1,350/$2,050. Overage $15/$12/$9.90/$6.90 per 1M CU
  (Lite/Starter/Premium/Business). **Conflict flagged:** Birdeye's own
  FAQ lists Lite 1.5M CU / Starter 5M CU vs 2.5M/8M on the pricing page;
  pricing-page figures used here. Free tier is thin: 30k CU ≈ ~750–1,200
  small OHLCV calls/month, and seek-by-time + liquidity history are
  **not** on the free tier.
- **Auth:** API key required on every call (`X-API-KEY` + `x-chain:
  solana`); keyless probe returned 401. **UNKNOWN:** real OHLCV depth on
  old/inactive tokens; no dedicated migration/graduation endpoint found;
  outage history (search returned the unrelated birdeye.com company).
- **Fit:** the only alternative that plausibly covers all three gaps —
  bonding-curve trades, liquidity history, holder-count history — at a
  $39/mo entry. Gate: run a keyed probe on old/inactive tokens before
  relying on it for depth.

### 2.2 DexScreener — free cross-check only

- **VERIFIED (official reference + live keyless probes):** current pair
  snapshot only — price, `liquidity.usd`, FDV, market cap,
  `pairCreatedAt`, txns/volume/price-change for m5/h1/h6/h24. No trades
  endpoint, no OHLCV, no holders, no top traders, no liquidity history
  (**verified absent** from the reference). A live `…pump` mint returned
  a pair with `"dexId":"pumpfun"` — bonding-curve tokens *are* visible
  as pairs (older guides claiming otherwise are outdated for pump.fun);
  LaunchLab/Meteora DBC coverage UNKNOWN (only pump.fun probed).
- **Pricing:** free, keyless, no signup; 300 req/min (pairs/search),
  60 req/min (profiles/boosts). No paid tier documented in the
  reference; paid pricing UNKNOWN. **Legal flag:** API Terms §1 forbids
  using the API "to construct, enhance, or market a product or service
  whose primary purpose is to compete directly with DEX Screener's
  product" — Tailproof is chat-first token intelligence, not a screener
  clone, but this is a grey area to clear, not decide here.
- **Fit:** corroboration layer only (does this token exist, what is it
  doing right now). Cannot serve as a history secondary.

### 2.3 Solscan Pro — on-chain ground truth, poor price history

- **VERIFIED (official docs, `pro-api.solscan.io`):** 70 endpoints v2.0.
  Token OHLCV **only from 2026-01-01** (official docs) and **Level 2+
  only** — no pre-2026 history at all. Token historical data: daily rows
  (supply, holders, transfers, buy/sell volume, buyers/sellers).
  Token DeFi activities: time-filtered (`from_time`/`to_time`,
  `activity_type`) — liquidity-event coverage INFERRED, not enumerated.
  Token holders endpoint exists; page limits UNKNOWN. No top-traders
  endpoint found. No bonding-curve-specific endpoint; no migration
  endpoint (inferable only from new markets/activities).
- **Pricing (official packages doc):** Lite $49/mo (20M CU), Level 2
  $199/mo (150M CU), Level 3 $399/mo, Level 4 $1,099/mo, Enterprise
  custom; flat 100 CU/call; rate limits 1,000–3,000 req/60s. Free
  Level 1 key VERIFIED to exist, but its CU allowance/rate limit are
  UNKNOWN (secondary sources conflict). Old public API v1 is dead
  (keyless probe: HTTP 404).
- **Fit:** credible corroboration for holder history (daily) and
  liquidity events; poor for bonding-curve or price history
  (OHLCV starts 2026, costs $199/mo). Complements, does not substitute.

### 2.4 Helius — best cheap per-token history engine

- **VERIFIED (official docs, `helius.dev`):** genesis-depth transaction
  history per known address (custom archive). Parsed Events API (GA, all
  plans incl. Free, 10 credits/req; Scan 10 + 1 credit per 1,000 txns
  scanned) decodes 3,600+ program IDLs; official guide decodes pump.fun
  `create`/`create_v2` — **but explicitly per-creator only: "program-wide
  scans are not supported"**. Parsed Streams WebSocket for live
  discovery (pump.fun `create`, 1 credit/event, all plans).
  `getTransactionsForAddress` (signatures + full txns, time/slot
  filters) is **Developer plan and above only — not on Free**.
  DAS `getTokenAccounts` = current holder snapshot by mint.
  Historical Accounts API (beta, Business+): point-in-time account
  state, but **coverage only from slot 444,959,999 (7 Sep 2026)**.
  **No OHLCV endpoint. No liquidity-events endpoint. No migration
  endpoint** (derivable per-token from `migrate` instructions).
  LaunchLab decoding UNKNOWN (not in the published decoded-program list).
- **Pricing (official, updated 2026-11-20):** Free $0, 1M credits/mo
  (10 RPC rps, 2 DAS rps); Developer $49/mo, 10M credits; Business
  $499/mo, 100M; Professional $999/mo, 200M. Overage $/credit not
  stated on the pricing page (secondary source: $5/1M — unverified).
- **Fit:** strongest cheap source for per-token bonding-curve history
  and pump.fun decoding; **cannot** build a dead-token population
  (every method is address-scoped; live capture only covers tokens
  created after you start listening).

### 2.5 QuickNode — archive RPC + expensive block-range backfill

- **VERIFIED (official docs/pricing):** mainnet full archive, no pruning,
  on all plans. `getTransactionsForAddress` with server-side filtering.
  **Streams** can replay a historic block range with filters —
  **paid plans only, 30 credits/block**. Cost arithmetic from the
  published rate (INFERRED, not a vendor quote): ~216k slots/day →
  ~6.5M credits/day unfiltered; a 30-day sweep ≈ 194M credits, ~2.4×
  the Build plan's 80M monthly allowance — filters reduce what is
  delivered, not the per-block charge. Yellowstone gRPC included on
  Scale ($499) / Business ($999), $499/mo add-on otherwise, replay
  only 3,000 slots (~11–20 min). **No native parsed-transaction API,
  no OHLCV.** DAS is a marketplace add-on (price unverified).
- **Pricing (official):** no permanent free tier — 1-month trial only
  (10M credits, then deactivation). Build $49/mo ($34 annual, 80M
  credits); Accelerate $249/mo (450M); Scale $499/mo (950M); Business
  $999/mo (2B). Every Solana call 30 credits; overage $0.50–$0.62/1M.
- **Fit:** the only documented block-range backfill mechanism that could
  in principle enumerate dead-token creations — but prohibitively
  expensive for chain-wide sweeps on self-serve tiers. Plausible for
  **narrow, targeted ranges only**.

### 2.6 Alchemy — best historical *state* source

- **VERIFIED (official docs/pricing):** genesis-depth transaction history
  over standard JSON-RPC. **Account Archive: `getAccountInfo` /
  `getBalance` / `getTokenAccountBalance` with a `slot` parameter,
  coverage back to July 2025, backfill extending further** — pool
  reserves, holder snapshots and wallet balances at any past slot
  without replaying transactions. `getTokenHoldersAtSlot` (40 CU);
  enhanced `getTokenLargestAccounts` returns **1,000+ accounts/call**
  (50× the standard 20). **No parsed-transaction API; no verified
  OHLCV for arbitrary Solana memecoin mints** (a historical-prices
  endpoint exists; interval/span/coverage for memecoins UNKNOWN —
  third-party detail only). No migration endpoint; no discovery endpoint.
  gRPC $75/TB, not on Free.
- **Pricing (official):** Free $0, **30M CU/mo, permanent**. Pay As You
  Go $0.50 per 1M CU for the first 300M/mo, then $0.45/1M; 300 RPS
  included. CU weights: standard reads 10, history calls 40,
  `getTransactionsForAddress` 100, `getAsset_v2` 160.
- **Fit:** the best source for point-in-time liquidity and holder
  evidence (Signal B/C "what was true at time T"), and the most generous
  free tier. Not a discovery source; decoding/indexing is yours.

### 2.7 Bitquery — best bonding-curve / migration lifecycle source (paid depth)

- **VERIFIED (official site/docs/pricing):** `Solana.DEXTrades`
  (Raydium, Orca, Meteora, Jupiter, Pump.fun, PumpSwap, 100+ venues),
  `DEXTradeByTokens` aggregates 1m/5m/1h candles. **Dedicated Pump.fun
  API: every launch (create instruction), bonding-curve trades decoded
  (vendor claim: 100%), curve progress, graduations/migrations to
  PumpSwap and Raydium via migrate instruction.** Liquidity & Pools API
  (LP events for Raydium named). Wallet trade history and per-token
  trader ranking. `BalanceUpdates` give holder counts/balance changes.
- **Critical coverage limit (official pricing page):** self-service plans
  are **real-time only — rolling 30-day trades, ~7 days for
  `DEXTradeByTokens`, ~12 hours for single `DEXTrades`**. Deep history
  is a paid add-on: **Solana trading pack $210/mo** (DEXTrades +
  DEXTradeByTokens); **Solana transfers pack $350/mo** (from March 2020).
  "No archive pack covers traces, Solana instructions or Solana balance
  updates." Holder history: partial — the Token Holders add-on ($175/mo)
  **explicitly excludes Solana**; holder history would have to be
  derived from BalanceUpdates/transfers.
- **Pricing (official):** Personal $29/mo billed annually (100k points
  ≈ 20k calls, 30 req/min, personal-use only); Pro $69/mo (1M points
  ≈ 200k calls, 90 req/min, streams included); Scale $199/mo (5M
  points); Enterprise custom, complete history. 7-day free trial, no
  card. (A Bitquery blog says paid plans start at $49/mo — the pricing
  page's $29 governs.)
- **Fit:** strongest single secondary for historical trades + the full
  bonding-curve → graduation lifecycle — **but only at ~$239–$279/mo
  minimum** (base plan + $210 archive pack), and holder history remains
  its gap.

### 2.8 Moralis — weakest fit

- **VERIFIED (official docs/pricing):** swaps by token/pair/wallet
  (buy/sell **plus add/remove liquidity** in pair swaps), `getCandleSticks`
  by pair (OHLCV depth UNKNOWN), token metadata/price/pairs, snipers.
  **No free plan** (removed 1 Sep 2026). Starter **$149/mo** (2M CU),
  Pro $249/mo (100M CU), Business $749/mo (500M CU).
- **CONFLICT / UNKNOWN:** a review citing Moralis's June 2026 changelog
  says Solana **token holder lists, new/bonding-curve/graduated
  launchpad tokens and Token Score were removed 31 Jul 2026**, while
  other docs still list holder endpoints. Do not rely on Moralis for
  holders or launchpad data until a keyed probe settles it.
- **Fit:** plausible for swaps/OHLCV, worst for Tailproof's launchpad
  focus; only worth a keyed probe if other options fail.

### 2.9 Dune — batch research only

- **VERIFIED (docs + live public queries):** Solana tables back to Feb
  2022: raw `transactions`, `blocks`, `instruction_calls`;
  `dex_solana.trades`; `tokens_solana.transfers` / `fungible`;
  decoded **`pumpdotfun_solana.pump_evt_create / buy / sell /
  complete` and `pump_call_migrate` / `migrate_v2`** (creation,
  bonding-curve trades, graduation — verified in a real 2026-10-22
  migration-cohort query); `prices.day`. No OHLCV table (derivable by
  aggregating trades). No dedicated liquidity table. No holder-history
  table (current snapshot only via `latest_balances`; history only by
  reconstructing from transfers — expensive).
- **Freshness (official docs):** curated Solana tables run on a
  **6-hour schedule — typically 6–7 hours old**. API is asynchronous
  (execute → poll → fetch); executions cost credits, failed executions
  are charged.
- **Pricing (secondary-sourced — official page JS-rendered, prices not
  directly verified):** Free $0, **view-only since 10 Sep 2026** (no
  query execution, no API); Analyst $75/mo ($65 annual, 4,000
  credits/mo); Plus $399/mo ($349 annual, 25,000 credits/mo);
  Enterprise custom (commercial redistribution needs Enterprise).
- **Fit:** best for deep offline/batch evidence and signal backtesting;
  **unusable on a live chat path** (stale + async + credit burn).

### 2.10 Flipside, Goldsky, Allium

- **Flipside — OUT (VERIFIED, secondary, consistent across sources):**
  sold its blockchain data business to SonarX in May 2026; analytics
  platform shut down June 2026 (data export ended 17 Jun 2026); no
  crypto-data pricing published. SonarX as successor NOT verified.
  Exclude from planning.
- **Goldsky — wrong fit (VERIFIED, official):** indexing infrastructure,
  not a data API. No ready-made token/trade/holder/OHLCV endpoints;
  you build subgraphs or Turbo pipelines and operate your own store.
  Starter $100 one-time credit; usage-based thereafter. Only sensible
  if Tailproof decides to own its Solana indexing long-term.
- **Allium — best on paper, commercially unverified (VERIFIED, official
  page):** named schemas include DEX `trades`, `aggregator_trades`,
  **`liquidity_events`, `liquidity_positions`, `pools`**, raw
  blocks/transactions/instructions, `spl_token_balances`,
  `credit_debit`, `pnl`; "available from genesis"; 30+ Solana protocols;
  real-time APIs (50–100 ms claimed), 99.9% SLA claimed. Holder history
  INFERRED derivable (point-in-time position reconstruction); OHLCV
  INFERRED (Prices API builds candles from DEX trades, not confirmed
  for Solana); pump.fun/bonding-curve coverage UNKNOWN (no pump.fun
  table named). **Pricing: free tier VERIFIED — 20,000 API credits, no
  card. Paid plans custom, sales-led — pricing UNKNOWN** (a secondary
  page claimed "paid from $200/mo" — unverified, do not rely on it).
  **Fit:** the only provider with a named `liquidity_events` schema +
  genesis balances; probe with the free credits before any sales
  conversation — do not budget or design around it until probed.

### 2.11 Public RPC — a nuance worth recording

A delegated probe (2 Dec 2026) found the public endpoint
`api.mainnet-beta.solana.com` returns `getBlock` for slot 150,000,000
(Sep 2022) successfully, with local ledger floor ~9 hours
(`minimumLedgerSlot` 81k slots behind tip). **INFERRED:** the binding
constraint is not "old blocks are unreachable" — it is discovery and
pagination cost (`getSignaturesForAddress` capped at 1,000/page, no
server-side filtering, one `getTransaction` per signature, under public
rate limits). Program-wide discovery is not possible from this pattern
alone; you need a seed list, a block-range scan, or live capture.

## 3. Provider comparison table

"Free" = what Tailproof can use without paying, as verified. "Depth" =
historical depth as verified. Costs are monthly unless stated.

| Need | CoinGecko free | CoinGecko Pro | Birdeye | Bitquery | Helius | Alchemy | Solscan | DexScreener | Dune | Allium |
|---|---|---|---|---|---|---|---|---|---|---|
| Pool OHLCV | ✅ 1m/1d, ≤183d daily, inactive OK | ✅ from 2021 | ✅ 5,000/call, free tier; depth UNKNOWN | ✅ 1m agg; 30d w/o archive | ❌ none | ❌ unverified for memecoins | ⚠️ from 2026-01-01 only, $199+ | ❌ none | ⚠️ derivable from trades | ⚠️ inferred |
| Historical trades | ⚠️ last 300 / 24h only | ✅ time-ranged (401-free) | ✅ seek-by-time, Lite+ | ✅ + archive $210 | ✅ per-token (Parsed/gTFA) | ✅ per-token raw | ⚠️ activity-level | ❌ none | ✅ `dex_solana.trades`, 6h stale | ✅ named schema |
| Bonding-curve history | ⚠️ 1 candle typical | ⚠️ same | ✅ `pump_dot_fun` trades, Lite+ | ✅ **best**: decoded create/trades/migrate | ✅ per-token, cheap | ⚠️ raw only | ❌ indirect | ⚠️ pair visible, no trades | ✅ decoded pump tables | ❓ unknown |
| Migration / graduation record | ⚠️ hint, 1-in-3 wrong | ⚠️ same | ❓ none found | ✅ **best**: migrate events | ⚠️ derivable per-token | ⚠️ derivable | ❓ inferable | ❌ none | ✅ `pump_call_migrate` | ❓ unknown |
| Liquidity events / changes | ❌ 401 free | ✅ Pro (tier unknown) | ✅ history from 2024, Lite+ | ✅ LP events | ❌ derivable only | ✅ state diffs from Jul 2025 | ⚠️ inferred via activities | ❌ current level only | ⚠️ derivable | ✅ **`liquidity_events` schema** |
| Top traders | ❌ 401 free | ✅ Pro (tier unknown) | ✅ free tier | ✅ | ❓ not verified | ❓ not verified | ❌ not found | ❌ none | ⚠️ derivable | ❓ unknown |
| Holder info (current) | ✅ snapshot buckets in pool info | ✅ top 40 + PnL (Beta) | ✅ snapshot + security | ⚠️ partial | ✅ DAS snapshot | ✅ 1,000+ accts/call | ✅ list + daily stats | ❌ none | ⚠️ snapshot only | ✅ balances |
| Holder history | ❌ none free | ✅ `holders_chart` (Pro) | ✅ count chart, Lite+ | ⚠️ via BalanceUpdates | ⚠️ beta, from Sep 2026 | ✅ at-slot, from Jul 2025 | ✅ daily rows | ❌ none | ⚠️ reconstruct from transfers | ✅ inferred, from genesis |
| Token creation records | ⚠️ `pool_created_at` only | ⚠️ same | ✅ new listing / creation info | ✅ create events | ✅ per-creator | ⚠️ raw only | ✅ latest/list | ⚠️ `pairCreatedAt` | ✅ decoded create | ❓ unknown |
| Discovery of dead/inactive | ❌ none | ❌ none | ⚠️ lists, activity-biased | ⚠️ needs seed/archive | ❌ per-address only | ❌ none | ⚠️ lists | ❌ none | ✅ **batch**: decoded tables | ❓ unknown |
| Free tier | ✅ keyless | — | ✅ 30k CU/mo, 1 rps | ❌ 7-day trial only | ✅ 1M credits/mo | ✅ 30M CU/mo | ⚠️ L1 key, limits unknown | ✅ keyless | ❌ view-only | ✅ 20k credits |
| Entry paid price | — | $35/mo (Basic)* | **$39/mo** (Lite) | $29/mo + $210 archive | $49/mo (Dev) | $0.50/1M CU PAYG | $49/mo (Lite) | — | $75/mo* | custom (unknown) |

\* Secondary-sourced (see §1.3, §2.9). All other prices from official
pages opened 2 Dec 2026.

## 4. Recommendation

### 4.1 CoinGecko responsibilities (central — defensible, see §1.4)

- **Pool OHLCV (daily + recent 1m)** — the evidence backbone for
  price/market-structure questions; the only verified OHLCV source for
  inactive pools.
- **Pool + token current state** — price, reserves, volume, tx counts,
  FDV/market cap, pool/token metadata, `pool_created_at`.
- **Identity metadata** — pool `info`: name/symbol, socials, GT score
  and verification, categories, mint/freeze authority, developer
  address and holding %, and the **holder distribution snapshot**
  (count + top-10/11–20/21–40/rest) — the free tier's only concentration
  evidence.
- **`launchpad_details` as a hint, never as sole evidence** — corroborate
  every graduation/migration claim against token→pools and pool state
  (the JOB false negative is the standing warning).
- **Recent trades** (last 300 / 24h) for "what just happened" questions.
- **Discovery of active pools only.**

### 4.2 Secondary-provider responsibilities

| Provider | Responsibility | Entry cost | Gate before relying on it |
|---|---|---|---|
| **Birdeye (Lite)** | Time-ranged historical trades (`seek_by_time`, incl. `add`/`remove` liquidity txns); liquidity history from 2024; holder-count history; top traders; 5,000-candle OHLCV fallback when CoinGecko pages are exhausted or empty | $39/mo (free tier first) | Keyed probe on 3–5 old/inactive tokens: confirm OHLCV/trade depth and that `seek_by_time` returns pre-2025 data |
| **Helius (Free → Developer)** | Per-token bonding-curve history (Parsed Events Scan; gTFA on Developer); live discovery going forward (Parsed Streams / webhooks); current holder snapshot via DAS | $0 → $49/mo | Keyed probe: confirm LaunchLab decoding in the IDL catalog; confirm Scan cost on a 5k-txn token |
| **Alchemy (Free)** | Point-in-time state: pool reserves and holder snapshots at any slot since Jul 2025 — the "what was true at time T" evidence for Signals B and C; cheap per-token raw tx history | $0 (PAYG $0.50/1M CU after 30M) | Keyed probe: confirm `getTokenHoldersAtSlot` + Account Archive behaviour on an inactive pool |
| **Bitquery (Pro + archive)** | Bonding-curve → graduation lifecycle as ground truth (decoded create/trades/migrate); historical trades and 1m OHLCV beyond 30 days | ~$279/mo ($69 Pro + $210 archive) | Only if Birdeye/Helius per-token reconstruction proves insufficient; confirm archive pack covers the tokens/periods needed, in writing |
| **Dune (Analyst)** | Offline population research and signal backtesting only — never on the live chat path | ~$75/mo* | Confirm commercial-use terms for the intended use; accept 6–7h staleness |
| **Allium** | Candidate to *replace* Birdeye + Alchemy for liquidity/holder history if its `liquidity_events` + genesis balances verify | $0 to probe (20k free credits); paid unknown | Probe first: run trades/liquidity/holder queries on known tokens; do not budget until paid pricing is disclosed |
| DexScreener | Free corroboration layer (current price/liquidity, `pairCreatedAt`, pump.fun pair visibility) | $0 | Clear the API-terms competing-product clause with counsel |
| Solscan | Corroboration for daily holder/supply history (only if the $199 Level 2 OHLCV is not needed — do not buy it for OHLCV) | $49/mo Lite if needed | Not a priority; revisit only if Birdeye holder history fails |
| Moralis, QuickNode, Goldsky, Flipside | **Not recommended**: Moralis (no free tier, holder/launchpad endpoints disputed); QuickNode (no free tier; Streams backfill ~194M credits per 30-day chain-wide sweep — narrow ranges only); Goldsky (indexing infra, not data); Flipside (business sold, product shut down) | — | — |

### 4.3 Data fallback strategy

Layered, in order, with caching at every layer (the feasibility test's
136 cached responses are the model — never re-pay for a fact already
established):

1. **CoinGecko free** — OHLCV, pool/token state, pool info, recent trades.
2. **CoinGecko Pro (Analyst, $129/mo secondary-sourced)** — only when a
   gated endpoint is actually needed (top holders/traders, liquidity
   events, time-ranged trades, OHLCV from 2021). Verify the tier
   unlocks those endpoints *before* paying; if Analyst does not include
   them, the upgrade buys rate limit and depth only, and the gated
   evidence must come from layer 3.
3. **Birdeye Lite** — trades, liquidity history, holder-count history,
   top traders, OHLCV fallback.
4. **Helius / Alchemy (free tiers)** — per-token bonding-curve history
   and point-in-time state; Alchemy is the fallback for "reserves /
   holders at slot T" when Birdeye liquidity history is silent.
5. **Bitquery archive** — last resort for lifecycle ground truth and
   deep trade history; gated behind a written confirmation of coverage.
6. **Dune** — offline only; never on the request path.

**Cross-check rules (from evidence, not preference):** a migration claim
requires ≥2 independent sources (e.g. CoinGecko `launchpad_details` +
token→pools, or Bitquery migrate event + Helius parsed event). An empty
response is never evidence of absence — the feasibility test's four
transient empties (all resolved on retest) make retry-then-record the
rule. A 1m gap is "no trade observed", never a forward-filled close.
Paginated OHLCV pages overlap by one candle — dedupe by timestamp.

### 4.4 Expected costs

| Configuration | Monthly cost | What it buys | What is still missing |
|---|---|---|---|
| **MVP (recommended start)** | **$0** | CoinGecko free + Birdeye free (30k CU) + Helius free (1M credits) + Alchemy free (30M CU) + DexScreener free | Birdeye Lite-only endpoints (trade seek, liquidity history, holder chart); Helius gTFA; CoinGecko gated endpoints; any deep archive |
| **Operating (recommended)** | **~$88/mo** | MVP + Birdeye Lite $39 + Helius Developer $49 (only if gTFA is needed; otherwise $39/mo) | CoinGecko gated endpoints; Bitquery archive; Dune |
| **Operating + CoinGecko Pro** | **~$217/mo** | Operating + CoinGecko Analyst $129* | Bitquery archive; Dune; LaunchLab decoding unverified |
| **Full evidence stack** | **~$500–575/mo** | Above + Bitquery Pro+archive ~$279 + Dune Analyst ~$75* | Holder history before Jul 2025 (Alchemy) / Sep 2026 (Helius); pre-2024 liquidity history (Birdeye from 2024); Allium paid pricing |
| **Allium if verified** | UNKNOWN (probe first) | Could replace Birdeye + Alchemy for liquidity/holder history | Paid pricing undisclosed |

\* Secondary-sourced prices (CoinGecko Analyst $129, Dune Analyst $75).
All other figures from official pages opened 2 Dec 2026. **UNKNOWNs
that move the budget:** the CoinGecko tier that unlocks
holders/traders/liquidity events; Allium paid pricing; Birdeye Lite CU
allowance (1.5M vs 2.5M conflict); whether Bitquery's archive pack
covers the specific tokens/periods Tailproof needs; Dune commercial-use
terms. None of these should be assumed in a budget — each needs a
written confirmation or a keyed probe.

**Cost driver to watch:** 1m OHLCV backfill. At 1,000 candles/call,
one active pool's 30-day 1m history is ~40+ CoinGecko calls (free but
rate-limited to an effective ~10/min observed) or ~9 Birdeye calls at
5,000 candles (225–900 CU). Backfilling a population, not a single
token, is where the bill and the rate limits bite — which is why the
population must be built once and cached (Part 2), never re-fetched
per user question.

### 4.5 Data-quality limitations (standing)

1. **CoinGecko `launchpad_details` is wrong sometimes** (JOB false
   negative, 1 of 3 graduated tokens tested) — treat as a hint.
2. **Transient empty responses** are a property of the free API (4 in
   ~130 calls); absence requires repeated spaced retests.
3. **Effective free-tier rate limit is below the documented 30/min**
   (429s at 6s pacing; 10s pacing + 65s backoff needed). Bulk work must
   be paced, cached and resumable.
4. **1m series are traded-minutes only**; gaps are no-trade minutes
   unless `include_empty_intervals` is proven to fill them (test was
   inconclusive).
5. **Daily history caps at ~183 days for older active pools** on the
   free tier (from 2021 on higher paid tiers, per the official pricing
   page); inactive pools retained older daily data, so the cap's exact
   rule is UNKNOWN.
6. **Bonding-curve history is thin everywhere on free tiers** — 3 of 4
   graduated pools have 1 one-minute candle on CoinGecko; Birdeye and
   Helius can reconstruct it per token, but depth on old/inactive tokens
   is UNKNOWN until keyed probes run.
7. **Holder data is Beta / snapshot-grade on every free tier** — current
   distribution buckets (CoinGecko), current lists (Helius/Alchemy);
   true holder *history* is paid everywhere (Birdeye Lite+, Solscan
   daily, Alchemy from Jul 2025, Helius beta from Sep 2026).
8. **No provider offers a turnkey dead-token population** — discovery
   remains the structural gap (Part 2); every provider here is
   address-scoped, activity-biased, or batch-only.
9. **Vendor churn is real:** Flipside sold and shut down in 2026;
   Moralis removed Solana endpoints with ~1 month's notice; Solscan's
   old public API is dead. Any single-provider dependency needs a
   fallback for the provider itself, not just for its data.

## 5. Method and evidence notes

- CoinGecko probes: keyless `curl` from this VM, 2 Dec 2026, recorded
  in §1.1; raw responses in `/tmp/tp3/` (ephemeral) — the
  `launchpad_details` values are also independently visible in the
  feasibility `raw/` cache for the same tokens.
- Delegated research passes ran 2 Dec 2026 with instructions to verify
  from official docs/pricing pages and keyless probes, and to label
  verdicts VERIFIED / INFERRED / HYPOTHESIS / UNKNOWN. Their full
  reports (including probe logs, pricing-page URLs and unresolved
  conflicts) were delivered to this agent and are summarised here;
  where two passes conflicted (Birdeye Lite CU allowance; Helius
  overage rate), the conflict is flagged rather than resolved.
- Prices are point-in-time (2 Dec 2026). CoinGecko and Dune dollar
  figures are secondary-sourced (multiple independent pages citing the
  official pricing page); all other dollar figures come from official
  pages opened in this research.
- Nothing in this part required an API key, a signup, or a payment.
  Every "needs a keyed probe" item above is a named, bounded next step,
  not a gap papered over.
