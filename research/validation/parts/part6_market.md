# Part 6 — Market and Commercial Opportunity

**Tailproof product-validation report — Part 6**
**Research date:** 2 December 2026
**Status:** Research only. No product built, no pipeline implemented, no Scout code touched.

## 0. Scope and method

This part answers two questions: (1) what do existing Solana token-safety products actually do, and where — if anywhere — could Tailproof genuinely differentiate; (2) is there evidence of a customer who will pay for it, and which segment first.

Method: each product was assessed from its own docs/site and from independent reviews/comparisons. Where a claim could only be found in a vendor's own material it is labelled as vendor-reported. Where a capability could not be verified it is marked UNKNOWN rather than assumed absent or present. Search-result evidence is cited by source; two sources were read directly on 2 December 2026 — STA's statistics page (`soltokenalerts.com/stats/`) and Jupiter's verification FAQ (`verified.jup.ag/faq`).

**Labels used throughout:** VERIFIED (confirmed by a primary source read directly, or by two independent sources agreeing), INFERRED (reasonable conclusion from verified facts), HYPOTHESIS (plausible but untested), UNKNOWN (no evidence found either way).

**Note on independence:** Part 6's findings do not depend on the feasibility test's sample size. The parent report's audit of that test (Part 2) is a separate matter.

**Tailproof's claimed differentiation, for reference:** historically validated risk signals (each signal backtested against outcomes with published statistics), a retained failed/inactive token population used as a labelled dataset, plain-English chat verdicts (LOWER CONCERN / CAUTION / HIGH RISK / INSUFFICIENT EVIDENCE) with clickable evidence, and deterministic identity resolution (original vs copycat). Defining principle: "No historical evidence, no predictive claim."

---

## 1. The recurring problem — is it real?

### 1.1 Scale of the launch firehose

VERIFIED (multiple independent on-chain counts agree): pump.fun alone creates roughly **41,000–45,000 tokens per day** (Sep–Nov 2026). Chain of Title counted 3,255,349 tokens created 2 Sep–19 Nov 2026, ~41,484/day, from 1,074,626 wallets. An independent on-chain count for 17–24 Nov 2026 found 288,427 tokens, 41,204/day. Only **~2.0–2.4% graduate** to a trading pool (~985 graduations/day in Q4 2026); the other ~98% die on the bonding curve. Serial launchers dominate supply: 0.70% of dev wallets created 49.5% of tokens over a 30-day window, graduating at 0.72% versus 5.97% for single-launch devs (ScorpLabs analysis, Oct–Nov 2026).

### 1.2 How often tokens fail

- **SolRugDetector preprint** (arXiv 2603.24625, Sun Yat-sen University team, 25 Mar 2026): 100,063 tokens newly issued on Orca, Raydium and Meteora in Jan–Jun 2025; a behaviour-guided pipeline identified 76,469 rug-pull candidates (76.42%), with at least $151 million in directly traceable losses; a random manual audit of 382 samples estimated a 0.26% false-positive rate; median lifecycle ~0.0116 days (~17 minutes); 60,402 pump-and-dumps, 15,606 liquidity withdrawals, 461 freeze-authority abuses; 78 large rug-pull groups, median 36 member wallets. **Status: preprint, not peer-reviewed; labels are detection candidates in a defined dataset, not adjudicated fraud for every token.**
- **Solidus Labs 2025 Solana report:** 98.6% of more than 7 million Pump.fun tokens studied (Jan 2024–Mar 2025, tokens with ≥5 trades) fell below $1,000 in liquidity; ~93% of 388,000 Raydium pools examined showed soft-rug characteristics. **These thresholds show collapse/suspicious behaviour, not proven criminal fraud.**
- **STA's own live measurement** (read directly, 2 Dec 2026): of 10,034 trending tokens tracked since 31 Oct 2026, **93% eventually had their liquidity pulled**; even tokens with zero red flags lost liquidity within 24 hours 46% of the time. This is a trending-token cohort, not all tokens — but it is the most directly measured failure rate available.
- **CoinGecko analysis, June 2026** (reported second-hand): 68.67% of 18.67 million tokens launched on Pump.fun since Jan 2024 never traded again after their first day.

**Conclusion (VERIFIED): the problem is real and large.** Tens of thousands of tokens launch daily, the overwhelming majority fail, and a large share of even trending tokens lose their liquidity within a day. The problem is not a shortage of tokens to check — it is that checking is cheap, fast-moving, and mostly done for free already (see §2). A feature gap is not the same as commercial demand; §5 tests demand separately.

---

## 2. Competitor profiles

Each profile answers the seven required questions: (1) what it does, (2) historically validated signals, (3) failed/inactive population retention, (4) identity resolution, (5) evidence exposure, (6) API/agent integration, (7) Tailproof differentiation vs it.

### 2.1 RugCheck (rugcheck.xyz, by the FluxBeam team)

- **What it does:** Free web report by mint address. Checks mint authority, freeze authority, mutable metadata, holder concentration, insider networks (trade networks — wallets trading back and forth to fake volume; transfer networks — ≥0.5% of supply spread across ≥100 controlled wallets), and locked liquidity (where, how much, when it unlocks). Produces a risk score.
- **Historically validated signals:** None found. Point-in-time checks only; no backtest, no published outcome statistics.
- **Failed/inactive population:** No retention found. Reports are per-token, on demand; no labelled dataset of failed tokens is exposed.
- **Identity resolution:** No. Insider networks are about coordination, not about which of several same-ticker tokens is the original.
- **Evidence exposure:** Strong for a point-in-time tool — the full report shows each check and its values.
- **API/agent:** Yes. `api.rugcheck.xyz`, free tier 3 req/sec serving cached reports, no key. Paid via FluxRPC: Basic $40/mo (10 rps), Business $100/mo (100 rps), Pro $500/mo (500 rps); bundle add-on $12/mo. Paid adds fresh reports, bulk lookups up to 255 tokens/call, live insider-network alerts (Business+). Verified badge for token teams costs 150 USDC.
- **Differentiation vs Tailproof:** RugCheck is the upstream data source almost every other tool reuses. Tailproof would be a layer on top of the same checks plus its own history — a dependency, not a moat, unless its validation adds signal RugCheck's flags alone do not carry.

### 2.2 GoPlus Security

- **What it does:** Token-security API across 40+ chains; Solana endpoint `api.gopluslabs.io/api/v1/solana/token_security` (Solana still labelled beta in the official reference). Returns raw flags, not a score: `is_honeypot`, mintable, buy/sell/transfer tax, holder list, creator/owner balances, blacklist, proxy, LP data, holder count. Solana checks include mint/freeze/close authority, balance/metadata mutability, transfer fees/hooks. No sniper/bundler detection or wallet-cluster map in the token endpoint (per DegenBench review, checked 27 Sep 2026).
- **Historically validated signals:** None found. Raw flags only.
- **Failed/inactive population:** No.
- **Identity resolution:** No.
- **Evidence exposure:** Raw flags are themselves evidence, but there is no explanation layer and no verdict.
- **API/agent:** Yes — this is its product. Free tier 150,000 compute units/month (30,000/day, 150/min, no key); paid $199/mo (6M CU) to $3,499/mo (150M+ CU). Also a pay-as-you-go x402 API built for AI agents, and AI-powered token audits at $9.90 each (per a 2026 review).
- **Differentiation vs Tailproof:** GoPlus is infrastructure, not a verdict product. Tailproof could consume it as a source. Its x402 agent rail is the model Tailproof would need to copy for the agent segment.

### 2.3 Blockaid

- **What it does:** Real-time pre-signature security engine embedded in wallets and protocols (Phantom, MetaMask, Coinbase Wallet, Jupiter, Backpack). Transaction simulation, token scan, address screening, dApp/URL scanning; verdicts Benign / Warning / Malicious, typically <300ms, 55+ chains including Solana.
- **Historically validated signals:** None found. It is a real-time classifier, not a backtested signal product; no outcome statistics are published.
- **Failed/inactive population:** No.
- **Identity resolution:** No.
- **Evidence exposure:** Limited — a verdict at signing time, not an evidence trail a user can inspect afterwards.
- **API/agent:** B2B API with key; a free tier is reported to exist, developer API otherwise paid (exact pricing not publicly verified — UNKNOWN).
- **Vendor claims (unverified, treat as vendor-reported):** 5.9 billion transactions scanned, 585 million attacks stopped, $14.7 billion theft prevented (per Solana Compass).
- **Differentiation vs Tailproof:** Different job. Blockaid protects the moment of signing inside a wallet; Tailproof would answer a research question before a trade is even contemplated. No consumer chat product, no history, no identity resolution — but wallets already get Blockaid-grade protection free at the point of use, which caps what a standalone checker can charge a wallet user.

### 2.4 Jupiter verification / token info (VRFD, verified.jup.ag)

- **What it does (VERIFIED — FAQ read directly, 2 Dec 2026):** A green checkmark meaning the token is the canonical one. Criteria are a holistic mix of market cap, organic score (human trading activity, reducing bot-volume influence), token holders, ticker uniqueness, on-chain liquidity, and a smart social score (Smart Followers on X). V4 uses heuristics plus manual approvals; earlier algorithmic versions were gamed. Tokens are periodically pruned for low trading activity. An express lane guarantees review within 24–48 hours. The Token API (`/api/token-api/v1/all`) is free and lists verified and unverified tokens.
- **Historically validated signals:** None. Verification is a curation decision, not a tested risk signal.
- **Failed/inactive population:** Actively the opposite — failed tokens are pruned from the list.
- **Identity resolution:** **The closest existing mechanism — but partial.** It answers "which token is canonical" for tokens large/established enough to be reviewed. It is a curated, permissioned list, not a deterministic lineage proof, and it cannot verify new or low-activity tokens. The FAQ is explicit: verification "is not an endorsement of the project nor the team."
- **Evidence exposure:** Criteria are published; per-token reasoning is not exposed.
- **API/agent:** Free Token API, yes.
- **Differentiation vs Tailproof:** Tailproof's identity resolution would need to beat Jupiter on coverage (new tokens, low-activity tokens) and on determinism (lineage evidence: creation, deployer history, pool migration — not a committee decision). Jupiter's checkmark is also the incumbent trust signal traders already look for; Tailproof must explain why its answer differs when it does.

### 2.5 Birdeye

- **What it does:** Solana market-data platform and API (`public-api.birdeye.so`, key + `x-chain` header). Endpoints: price, historical price, OHLCV (max 1,000 candles/request), token overview, token security (creator/owner address, top-10 holder %, mutable metadata, freezable, transfer fee, LP lock info), trades, top traders, holder list and holder profile tagged by bundler/sniper/insider/dev/smart_trader, wallet portfolio/PnL.
- **Historically validated signals:** None found. It is a data provider, not a verdict product.
- **Failed/inactive population:** No labelled failed-token dataset exposed.
- **Identity resolution:** No.
- **Evidence exposure:** Raw data is the evidence; no verdict or explanation layer.
- **API/agent:** Yes. Pricing (official pages, with discrepancies between pages on CU allowances): Standard free 30,000 CU/mo at 1 rps; Lite $39/mo (2.5M CU, 15 rps); Starter $99/mo (8M CU, 15 rps); Premium $199/mo (20M CU, 50 rps); Business $499/mo (60M CU, 100 rps); Premium Plus $250/mo with WebSocket.
- **Differentiation vs Tailproof:** Birdeye is a plausible data source for Tailproof, not a competitor for its verdict. Its holder tagging (bundler/sniper/insider) is the kind of input Tailproof's signals would consume.

### 2.6 DexScreener

- **What it does:** Free pair/token data, prices, volume, liquidity, transactions, token profiles, boosts, community takeovers. Free, no-key API (300 req/min for DEX data endpoints, 60 req/min for profile/boost endpoints).
- **Historically validated signals:** None. **No OHLCV/candle data and no history — current state only.**
- **Failed/inactive population:** No.
- **Identity resolution:** No.
- **Evidence exposure:** Raw pair data; no verdict.
- **API/agent:** Yes, free API.
- **Business model (VERIFIED):** Revenue comes from selling visibility to token projects: paid boosts, Enhanced Token Info $299 (listed as marked down from $499, Nov 2026), Community Takeover $199, direct-deal ads $100,000 minimum with KYC. Boosts raise trending rank, so rank is not a safety check — a fact Tailproof's messaging must not confuse.
- **Differentiation vs Tailproof:** DexScreener is the default screen every trader already has open. Tailproof cannot compete on being the screen; it can only compete on being the answer to a question the screen does not answer.

### 2.7 Launchtape (launchtape.io)

- **What it does:** Daily files of recorded Solana launch data (JSONL.gz and Parquet, SHA-256 checked), history starting 3 Oct 2026. Datasets: `gradtrades` (every PumpSwap buy/sell in the first 30 minutes after each pump.fun graduation), `pregrad` (creator/funding, curve and graduation-slot buyers, cap path, +10 min outcome), `padfeed` (Meteora DBC and Raydium LaunchLab graduations), `meteora-pools`, `curvetape` (every pump.fun bonding-curve trade from creation to graduation, from 2026-10-13), `launchmeta`, `gradholders` (top 20 holders at +1/+10/+60 min). Has an MCP server with free tools (dataset overview, daily graduation statistics, coin lookup by mint/symbol, up to 20 rows preview) and a `test_rule` tool that replays entry/exit rules against recorded trades.
- **Historically validated signals:** **The closest product to historically tested claims found in this research.** `test_rule` replays rules against recorded trades. But: limited to pump.fun graduations, a short history (from Oct 2026), and the first 30 minutes after graduation. It tests trading rules, not risk verdicts, and publishes no risk-signal validation statistics of its own.
- **Failed/inactive population:** Partial — it records graduations and their outcomes, including failures after graduation, but its population is graduated tokens only, not the ~98% that never graduate.
- **Identity resolution:** No.
- **Evidence exposure:** Raw recorded trades are the evidence; no verdict layer.
- **API/agent:** MCP server, yes. Pricing reported inconsistently across sources: one day $10 once / $10 per day file (0.05 SOL or 6 USDC); Starter $10/mo; Full history $49/mo. Paid in USDC/SOL.
- **Differentiation vs Tailproof:** Launchtape proves a small market will pay for recorded outcome data at low price points ($10–$49/mo), and proves rule-replay is buildable. Tailproof's edge over it would be: any token, not just graduations; risk verdicts with per-signal statistics, not trading-rule replay; chat delivery, not files.

### 2.8 Fathom (fathom.market)

- **What it does:** Open strategy-research platform for Solana memecoins, built on Nautilus Trader architecture, crowdsourced strategies. Multi-factor scoring (momentum, holders, liquidity, dev, snipers), 7-source discovery (DexScreener, pump.fun, GeckoTerminal, Helius, Jupiter), holder forensics, serial-deployer detection, liquidity-vs-market-cap ratio checks.
- **Historically validated signals:** Claimed, but weak. Its site reports 58.3% win rate, +56.8% return, 38/67 trades taken/scanned, 347+ mints through the default scoring model — a small, early, self-reported backtest, not an independently validated result. No per-signal statistics published.
- **Failed/inactive population:** No labelled failed-token dataset exposed; its population is mints it scanned.
- **Identity resolution:** None found.
- **Evidence exposure:** Strategy statistics are published; per-token evidence is the scoring breakdown.
- **API/agent:** UNKNOWN — no API found in the sources reviewed.
- **Differentiation vs Tailproof:** Fathom is a strategy-research tool, not a consumer token-safety checker. It is the nearest example of "backtest a scoring model and publish the number" — and its sample (67 trades) shows how thin that evidence can be. Tailproof's bar must be far higher, or it is Fathom with a chat box.

### 2.9 Rug Actuary

- **No distinct standalone product was found.** Two rounds of targeted searches returned only Rug.Tools token pages and a token named "Actuary AI (ACTUARY)" — not a product. **Status: UNKNOWN / likely not a standalone product.** Do not treat it as a competitor without further evidence. It is possible the name is a confusion with Rug.Tools, an X account, or a defunct project.

### 2.10 STA — Solana Token Alerts (soltokenalerts.com) — the most important comparator

- **What it does:** Free service watching every trending Solana token around the clock since 31 Oct 2026. Each token is checked on RugCheck, GeckoTerminal and DexScreener for red flags (unlocked LP, holder concentration, low trust score, copycat or disguised names), then its liquidity is read every minute. When liquidity is pulled, it posts an alert to Telegram and X, each with a public proof page (timeline, flag-to-pull time, re-checks). Free beta; STA Watch (alerts on tokens in your own wallet) in beta; STA Watch Pro "coming soon" with no price published.
- **Historically validated signals:** **Yes — in a limited but real sense, and this is the single most important finding in Part 6.** STA publishes live outcome statistics on its own flagged cohort (read directly, 2 Dec 2026): 10,034 trending tokens tracked; flagged tokens lost their liquidity within 24 hours **81% of the time (N = 9,392)** vs **46% for zero-flag tokens (N = 324)** — a 1.8× lift; 93% eventual pull rate; median flag-to-pull 16.7 minutes; median alert delay 3.7 minutes; false positives 0.1% (4 of 7,748 pulls reclassified). **Caveats, stated by STA itself:** "This is our own check, not an independent audit." The control group is small (N = 324) and the cohort is trending tokens only. The statistic is an aggregate flag-count lift, not a per-signal backtest — it does not say which individual red flag predicts a pull, or with what precision/recall. A pull is a measured event, not proof of intent; some pulls are migrations.
- **Failed/inactive population:** Yes, in effect — it retains every trending token it tracked and whether its liquidity was pulled, with timestamps. But only trending tokens, only since 31 Oct 2026, and only the pull outcome.
- **Identity resolution:** Partial — copycat detection (cloned tickers, hidden Unicode tricks). 106 copycats caught in 24h on the day checked. It flags copycats; it does not prove which token is the original by lineage.
- **Evidence exposure:** Strong — every alert has a public proof page with timeline and re-checks at +30 min and +6 h; methodology and limits are published.
- **API/agent:** None found. Telegram/X alerts and a website; no API, no MCP.
- **Differentiation vs Tailproof:** STA narrows Tailproof's claim more than any other product. What Tailproof must beat: (a) coverage — any token on demand, not trending-only; (b) timing — a pre-trade verdict, not an alert after the pull (STA's own median is 16.7 minutes from flag to pull, and its alerts arrive after the event); (c) granularity — per-signal statistics with precision/recall, not an aggregate flag-count lift; (d) independence — reproducible methodology, not self-measured stats. If Tailproof cannot beat STA on at least two of these, its "historically validated" claim is not a differentiation — it is a catch-up.

### 2.11 Solscan (solscan.io)

- **What it does:** Solana block explorer (acquired by Etherscan, Jan 2024). Token pages show supply, holders, top traders, mint/freeze authority, metadata; wallet pages show holdings/transfers/DeFi activity; labels for >100M tagged addresses. Paid Pro API, white-label explorer, MCP server/CLI shipped Sep 2026; named an official data provider for solana.com/data in Aug 2026.
- **Historically validated signals / failed population / identity resolution:** None — it is raw evidence infrastructure, not a risk verdict.
- **Evidence exposure:** The explorer is the evidence layer everything else links to.
- **API/agent:** Yes — Pro API and MCP.
- **Differentiation vs Tailproof:** Solscan is a source and a verification backstop, not a competitor. Tailproof's "clickable evidence" should link here.

### 2.12 Honeypot.is

- **What it does:** Simulates a buy and a sell transaction to determine whether a token is a honeypot, plus buy/sell tax detection, blacklist status, mint capability, owner permissions. Supports ETH, BSC, Solana and others. Free web check; API-first design.
- **Historically validated signals:** None. Point-in-time simulation only. It cannot detect post-launch activation (a token clean today can become a honeypot later if the owner retains upgrade privileges).
- **Failed/inactive population:** No.
- **Identity resolution:** No.
- **Evidence exposure:** Simulation result plus tax/permission fields.
- **API/agent:** Yes.
- **Differentiation vs Tailproof:** Narrow, single-question tool (can I sell?). Tailproof answers a broader question, but Honeypot.is shows how thin a single verified check can be as a product — it is a feature, and it is free.

### 2.13 SolanaTracker (solanatracker.io)

- **What it does:** Solana data company with a free trading terminal, 0%-fee swap page, token launch feed, and a Data API (70+ REST endpoints: tokens, wallets, trades, OHLCV charts at 1-second resolution, PnL, risk scores). Every token gets a rugcheck score across 20+ risk factors (snipers, bundlers, insiders, mint/freeze authority, LP status). Note: docs describe the score as 1–10 with higher meaning riskier, while token pages show values such as 0/10 — read the scale on the page.
- **Historically validated signals:** None found. Point-in-time score.
- **Failed/inactive population:** No labelled dataset exposed.
- **Identity resolution:** No.
- **Evidence exposure:** Score plus factor list per token.
- **API/agent:** Yes. Free tier 2,500–10,000 requests/month (homepage and docs disagree); Advanced €50/mo (200K), Pro €200/mo (1M), Premium €397/mo (10M, unlimited Datastream), Business €599/mo, Enterprise €1,499/mo.
- **Differentiation vs Tailproof:** A data API with a risk score bolted on. Tailproof's verdict would need to be more than a score with a different number — it needs the validation and the explanation.

### 2.14 Bubblemaps

- **What it does:** Visualises a token's holder distribution as connected bubbles (one bubble per top holder, sized by share; lines are transfers between wallets), exposing clusters funded from a single address. Top 150 holders free; top 1,000, AI-assisted clustering, wallet PnL and cross-chain tracing gated by holding its BMT token. Magic Nodes, Time Nodes and **Time Travel** (rewind the map to any point since launch) are free. Raised $3M in equity in 2023; embedded in DexScreener, CoinGecko, Etherscan and pump.fun.
- **Historically validated signals:** None — a visualisation, not a tested signal. Its 0–100 decentralisation score is a descriptive statistic, not a validated predictor.
- **Failed/inactive population:** No.
- **Identity resolution:** No.
- **Evidence exposure:** The map itself is the evidence; clicking a bubble shows its share and the transfers behind each link.
- **API/agent:** UNKNOWN — no API found in the sources reviewed; distribution is via embeds.
- **Differentiation vs Tailproof:** Bubblemaps owns the holder-cluster question visually. Tailproof's holder-concentration signal would need to add a tested threshold ("clusters of this shape failed X% of the time") rather than a prettier picture. Time Travel is the nearest existing feature to Tailproof's "what did this look like at launch" evidence.

### 2.15 Other checkers and agent-native tools (surveyed, not profiled in full)

| Product | What it does | Price | Relevance to Tailproof |
|---|---|---|---|
| **Solsniffer** | Snifscore 0–100, plain-language flags, Solana ownership/liquidity research | Free web; API from 100 free calls to $997/mo; Starter $47/mo (per comparisons) | Point-in-time score; no validation found |
| **Webacy** | Risk API, 0–100 score, A+–F grade, sniper/bundler detection | UNKNOWN pricing | Point-in-time; B2B API |
| **NAVI** (navi.trade) | Rug check with contract checks plus a 7-day price-history risk score; **copycat/original identification** ("lists the other tokens that share them and tells you whether the one you are looking at is the original or a likely copy") | UNKNOWN pricing | Closest identity-resolution after Jupiter; no historical validation of the identity claim found |
| **Rug.Tools** (rug.tools) | Free checker, launch-pattern cohort exposure, LP burn/lock verification, creator identification, stored snapshots with timestamps, verdicts with stated low confidence, GMGN as supplemental source | Free | Snapshots with timestamps are a weak form of history; verdicts admit low confidence |
| **CanaryTape** | Free, 10 checks scored in-browser, launch-slot bundle, funding-linked wallet clusters, creator sells; data from RugCheck + DexScreener + on-chain; missing data marked PARTIAL | Free | Honest about missing data — a design Tailproof should copy |
| **Market Compass** | Automated safety score (e.g. 39/100 HIGH RISK) with contract checks | UNKNOWN | Point-in-time score |
| **DTGC Rug-Check** | Sell-simulation honeypot scanner | Free 5 checks/day; Pro $39/mo (5,000/day); API $199+/mo (100k/day); claims 18,466 honeypots caught (vendor claim) | Sell-simulation niche |
| **RugRadar** | MCP tool for agents | $0.01 per check via x402; 1 free check/day on website | Agent-native, pay-per-check — direct precedent for Tailproof's agent segment |
| **AetherCore token-rugcheck** | MCP/API aggregating RugCheck + DexScreener + GoPlus; three-layer report (machine verdict, LLM analysis, raw evidence) | 20 free requests/day per IP, then $0.02 USDC per request (ag402 micropayments) | **Closest to Tailproof's delivery shape for agents** — verdict + LLM explanation + evidence — but its inputs are other products' point-in-time checks, with no historical validation |
| **Moby** (dev.moby.win) | AI agent with a rug-check skill: low/medium/high verdict from risk signals + holder concentration; blocks red-rated tokens; resolves tickers to mints via search | UNKNOWN pricing (agent product) | Agent-native verdict product; point-in-time inputs |
| **Rugcheck AI MCP** | Open-source MCP server: SAFE/CAUTION/DANGER, score 0–100, `simulate_sell`, `rug_forecast` (heuristic probability), `scammer_dna` intent score | Free/self-hosted | Agent-native; its "rug forecast" probability is exactly the kind of unvalidated predictive claim Tailproof refuses to make — a useful contrast |
| **Robinhood Chain x402 `sol_rug_check`** | RugCheck data as a paid MCP tool | $0.05 per call | Shows agents already pay per check for RugCheck data alone |
| **STA Watch** | Telegram bot: alerts on tokens in your own wallet (liquidity pulled, price −50% in 5 min) | Free beta; Pro coming soon, unpriced | Distribution model Tailproof could copy; unpriced, so no WTP evidence |

---

## 3. Competitor comparison table

Columns: **Hist. validated signals** (backtested against outcomes with statistics, or point-in-time only), **Failed-population retention**, **Identity resolution**, **Evidence exposure**, **API / agent integration**.

| Product | What it does (one line) | Hist. validated signals | Failed-population retention | Identity resolution | Evidence exposure | API / agent |
|---|---|---|---|---|---|---|
| RugCheck | Free mint/freeze/insider/LP report + score | No — point-in-time | No | No | Full report | Yes — free tier + $40–$500/mo |
| GoPlus | Multi-chain token-security flags API | No — point-in-time | No | No | Raw flags | Yes — free 150K CU/mo, $199–$3,499/mo, x402 |
| Blockaid | Real-time pre-signature engine in wallets | No — real-time classifier | No | No | Verdict only | Yes — B2B, pricing not public |
| Jupiter VRFD | Canonical-token checkmark (curated) | No — curation | No — prunes failures | **Partial — closest existing** | Criteria published, no per-token reasoning | Yes — free Token API |
| Birdeye | Market data + token security + holder tags | No — data provider | No | No | Raw data | Yes — free–$499/mo |
| DexScreener | Free pair/token data, no history | No — current state only | No | No | Raw pair data | Yes — free, no key |
| Launchtape | Recorded launch data + rule replay (MCP) | **Partial — rule replay on recorded trades** | Partial — graduated tokens only, from Oct 2026 | No | Raw recorded trades | Yes — MCP; $10–$49/mo |
| Fathom | Crowdsourced memecoin strategy research | Claimed, weak — 58.3% win rate on 67 trades, self-reported | No | No | Strategy stats published | UNKNOWN |
| Rug Actuary | **No distinct product found** | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN |
| STA | Trending-token liquidity monitoring + public outcome stats | **Partial — aggregate flag-lift stats, self-measured** | Partial — trending tokens only, since 31 Oct 2026 | Partial — copycat flagging | **Strong — public proof page per alert** | No |
| Solscan | Block explorer | No — infrastructure | No | No | The explorer itself | Yes — Pro API, MCP |
| Honeypot.is | Buy/sell simulation | No — point-in-time | No | No | Simulation result + taxes | Yes |
| SolanaTracker | Data API + 20-factor risk score | No — point-in-time | No | No | Score + factor list | Yes — free–€1,499/mo |
| Bubblemaps | Holder-cluster visualisation + Time Travel | No — descriptive score | No | No | The map itself | UNKNOWN |
| Solsniffer | Snifscore 0–100 | No — point-in-time | No | No | Plain-language flags | Yes — free–$997/mo |
| Webacy | Risk API, 0–100 score, grade | No — point-in-time | No | No | Score + flags | Yes |
| NAVI | Rug check + 7-day price-history score | No — point-in-time | No | **Partial — original vs copy labelling** | Check list | UNKNOWN |
| Rug.Tools | Free checker, snapshots, creator ID | No — point-in-time | Weak — timestamped snapshots | No | Snapshot + verdict (low confidence stated) | UNKNOWN |
| CanaryTape | Free in-browser 10-check scorer | No — point-in-time | No | No | Checks + PARTIAL markers | No |
| RugRadar | MCP rug check for agents | No — point-in-time | No | No | Report | Yes — MCP, $0.01/check |
| AetherCore | MCP/API verdict + LLM analysis + evidence | No — aggregates point-in-time inputs | No | No | Three-layer report | Yes — MCP/API, $0.02/check after free tier |
| Moby | AI agent rug-check skill | No — point-in-time | No | Ticker→mint resolution only | Flags + numbers | Agent-native |
| Rugcheck AI MCP | Open-source agent scanner | No — heuristic "forecast" is unvalidated | No | No | Score + checks | Yes — MCP, free |

**Reading the table (VERIFIED): no surveyed product combines all four of Tailproof's claimed differentiators.** The combination is unoccupied. But each element has a nearest rival, and STA already publishes outcome statistics — so "nobody validates historically" is false in its strongest form, and Tailproof's differentiation is narrower than the pitch implies (see §4).

---

## 4. Differentiation assessment

### 4.1 What is genuinely unoccupied

VERIFIED (by absence across 23 surveyed products): no product combines (1) per-signal historical validation with published statistics, (2) a retained failed/inactive population as a labelled dataset, (3) plain-English chat verdicts with clickable evidence, and (4) deterministic identity/lineage resolution. The nearest products each cover at most two of the four, and usually one:

- **STA** covers (1) in aggregate form and (2) for trending tokens only — but is reactive, trending-only, and self-measured.
- **Launchtape** covers (2) for graduated tokens and a form of (1) for trading rules — but is files/MCP, not verdicts, and covers only graduations since Oct 2026.
- **Jupiter / NAVI** cover (4) in curated or heuristic form — but neither is deterministic lineage, and neither validates anything.
- **AetherCore / Moby** cover (3) in agent form — but their inputs are other products' point-in-time checks.

### 4.2 Where the claim is weaker than it looks

1. **"No one validates historically" is already false.** STA publishes a live 81%-vs-46% 24-hour pull rate with N in the thousands, confidence intervals, a false-positive audit, and public proof pages. It is self-measured and aggregate, not per-signal — but it is real outcome measurement, and any Tailproof claim must be framed against it, not against a straw man of "nobody measures anything." INFERRED: a trader who finds STA will reasonably ask why Tailproof's numbers are better, and "we backtest" is not an answer unless the backtest beats STA's lift on the same outcome.
2. **The inputs are commoditised.** RugCheck, GoPlus, DexScreener and GeckoTerminal data are free or cheap and are reused by nearly every product above, including STA, AetherCore, CanaryTape and Moby. Tailproof's signals will substantially be built on the same upstream checks. Its moat, if any, is the historical population and the validation discipline — both of which are expensive to build and easy to describe but hard to prove. HYPOTHESIS: a well-funded incumbent (Birdeye, SolanaTracker, RugCheck itself) could add a historical-outcome layer faster than Tailproof can build distribution.
3. **"Chat-first" is a delivery choice, not a moat.** AetherCore already returns an LLM-friendly analysis layer; Moby already answers "is this a rug?" in natural language; Rugcheck AI already exposes verdicts to agents over MCP. Chat is the right interface for the question, but it is not defensible on its own.
4. **Identity resolution is the most defensible single element — and the hardest.** Jupiter's checkmark is curated and slow; NAVI's original-vs-copy labelling is heuristic and unvalidated. A deterministic lineage answer (creation transaction, deployer history, pool migration chain, first-seen timestamps) for any token, including new ones, is something no surveyed product offers. It is also the element most dependent on indexer-grade history, which the feasibility test showed public RPC cannot supply. INFERRED: if Tailproof can only do identity well, it is still a real product — but a narrower one than the full verdict engine.
5. **The validation bar is the product.** Fathom's 67-trade backtest shows how quickly "backtested" becomes marketing. Tailproof's credibility depends entirely on sample size, out-of-sample discipline, and publishing failures as well as successes. A single validated signal with a large sample and honest error rates is worth more than four signals with thin evidence. This is a methodological requirement, not a marketing line — see Parts 3 and 5 of the parent report.

### 4.3 Differentiation verdict

**VERIFIED: the combination is unoccupied; INFERRED: the moat is thin and time-limited.** Tailproof's differentiation is real but narrow: it is the only surveyed concept that would publish per-signal, historically tested risk statistics with evidence, for any token, in plain English. STA and Launchtape prove the historical-outcome idea is already in the market in adjacent forms, and both are younger than two months old (STA) or three months old (Launchtape) — this space moves fast. Speed to a credible, published validation matters more than feature breadth. A Tailproof that ships one validated signal with a large sample beats a Tailproof that ships four unvalidated ones.

---

## 5. Customer segments — evidence for and against

### 5.1 Individual Solana traders (retail, chat-first)

- **For:** the problem is theirs — they lose money to rugs; ~41,000 new tokens a day means the question "is this token safe?" is asked constantly; chat is the lowest-friction interface.
- **Against:** the basic question is already answered free, many times over — RugCheck, DexScreener, Birdeye free tier, Solscan, Honeypot.is, SolanaTracker, Solsniffer, CanaryTape, Rug.Tools, STA. **No verified willingness-to-pay evidence was found for a standalone chat-based token-risk checker.** Nobody surveyed charges retail users for a chat verdict, and the products that do charge retail (DTGC Pro $39/mo, Solsniffer Starter $47/mo) sell API/check volume, not chat. A trader deciding in seconds between a free RugCheck tab and a paid chat verdict will take the free tab unless the verdict demonstrably saves them money — which is exactly what the validation must prove, and has not yet.
- **Verdict: HYPOTHESIS at best as a paying segment; VERIFIED as a free top-of-funnel audience.** Retail chat is distribution and evidence, not revenue. Do not build the business case on retail subscriptions.

### 5.2 Trading communities (Telegram/Discord groups, call channels)

- **For:** groups share token calls constantly and absorb the reputational cost when a call rugs; a bot that answers "is this mint safe?" inside the group chat fits the existing workflow; STA's Telegram alerts show the channel works.
- **Against:** no verified evidence of groups paying for a risk-verdict bot. STA — the closest product, with public stats — is free, with a Pro tier "coming soon" and no price. No group pricing, no group testimonials, no paid community product was found. Groups also have an adverse incentive: some call channels profit from the tokens they call.
- **Verdict: UNKNOWN willingness to pay.** Plausible distribution, unproven revenue. Worth testing with a free group bot, not worth assuming as a segment.

### 5.3 Wallet providers (Phantom, Backpack, Solflare, etc.)

- **For:** wallets are where the signing decision happens; they have millions of users and a real security budget; Blockaid and GoPlus already sell to them, proving the buying motion exists.
- **Against:** wallets already buy Blockaid/GoPlus and give the protection to end users free. A wallet would buy Tailproof only if it adds something Blockaid does not — historical validation and identity resolution, delivered pre-trade rather than at signing. That is a long B2B sales cycle against entrenched incumbents, and the wallet's incentive is to reduce support costs and drain reports, not to surface nuanced verdicts. Pricing for such deals is not public (UNKNOWN).
- **Verdict: INFERRED — real buyers, wrong first segment.** Pursue after the validation exists and can be shown to catch what Blockaid misses. Not an MVP segment.

### 5.4 Trading terminals (Axiom, Photon, GMGN, BullX, Trojan)

- **For:** terminals are where the money is. Axiom passed $100 million in trading fees within about four months of launch (The Block, May 2025, via multiple secondary sources); its YC profile reports ~$10M monthly recurring revenue and ~$5M monthly net profit (company-reported via YC, not audited); DefiLlama-tracked fees are ~$790M all-time per one secondary source; Turnkey reports 1M+ Axiom wallets created. Terminals charge ~1% per buy and per sell (Axiom 0.95%–0.75% net after cashback tiers; Photon 1%, 0.9% with referral; GMGN 1%). Axiom's Pulse already surfaces holder concentration, dev holdings, snipers, insiders and bundles as filters — terminals already think in Tailproof's vocabulary. A validated risk signal inside a terminal, at the moment of trade, is the highest-value placement available.
- **Against:** terminals monetise through trade fees, not safety subscriptions, so Tailproof would need a revenue-share or usage-based integration deal, not a seat licence — a harder sale, and terminals can build or buy the underlying checks cheaply (they already surface RugCheck-style data). No terminal was found publicly asking for or paying for a third-party risk verdict. Axiom's scale also means its own data team is the competitor.
- **Verdict: INFERRED — the highest-value integration target, but a partnership sale, not a self-serve segment.** The MVP should be built so a terminal *could* integrate it (API-first, machine-readable verdict + evidence), without depending on a terminal deal to survive.

### 5.5 AI agents (trading agents, research agents, MCP consumers)

- **For:** this is the only segment where per-check payment is already demonstrated, in production, right now. RugRadar charges $0.01/check via x402; AetherCore charges $0.02 USDC/check after 20 free/day; Robinhood Chain's x402 `sol_rug_check` charges $0.05/call for RugCheck data alone; GoPlus runs a pay-as-you-go x402 API for agents. Agents need machine-readable verdicts with evidence before autonomous buys — Moby already blocks red-rated tokens automatically, and Rugcheck AI already exposes SAFE/CAUTION/DANGER over MCP. An agent cannot open a RugCheck tab; it needs exactly what Tailproof would sell. The x402 rail removes the subscription friction that kills retail conversion.
- **Against:** volumes are UNKNOWN — per-check prices prove the rail exists, not that anyone buys in volume. The cheap-check slot is already occupied by incumbents selling the same upstream data for $0.01–$0.05, with free tiers. Tailproof would have to win on validated accuracy, not price, and agents optimise for cost unless the accuracy difference is proven and material. There is also a structural risk: an agent that pays per check will call the cheapest check that satisfies its policy, and most agent policies today are satisfied by RugCheck data.
- **Verdict: INFERRED — the most plausible first paying segment, with the clearest payment rail and the weakest incumbent lock-in on quality.** But "most plausible" is not "proven": call volume, price tolerance and accuracy premium are all UNKNOWN and must be tested, not assumed.

### 5.6 Launchpads (pump.fun, Raydium LaunchLab, Meteora DBC)

- **For:** launchpads originate the tokens; ~41,000/day on pump.fun alone; serial launchers (0.7% of devs, 49.5% of tokens) are a detectable population a launchpad might want to surface or suppress.
- **Against:** no verified public demand from any launchpad for third-party risk verdicts. Launchpads earn fees on volume, including volume in tokens that later fail — their incentive to warn users is at best mixed. pump.fun already embeds Bubblemaps. A launchpad integration would also be a single-buyer dependency.
- **Verdict: UNKNOWN willingness to pay; HYPOTHESIS that incentives are misaligned.** Do not target first. Revisit only if a launchpad asks.

### 5.7 Summary: willingness to pay

| Segment | Problem is real? | Pays today for adjacent products? | WTP for Tailproof specifically? |
|---|---|---|---|
| Individual traders | VERIFIED | No — free checkers cover the basics | UNKNOWN — no evidence found |
| Trading communities | VERIFIED | No — STA is free, Pro unpriced | UNKNOWN |
| Wallet providers | VERIFIED | Yes — Blockaid/GoPlus B2B | UNKNOWN — long cycle, entrenched incumbents |
| Trading terminals | VERIFIED | Yes — but via trade fees, not safety | UNKNOWN — partnership sale, revenue-share |
| AI agents | VERIFIED | **Yes — $0.01–$0.05 per check, live** | UNKNOWN volume — rail proven, demand unproven |
| Launchpads | VERIFIED | No evidence | UNKNOWN — incentives possibly misaligned |

**The honest headline: the problem is VERIFIED, the feature gap is VERIFIED, and willingness to pay for Tailproof specifically is UNKNOWN in every segment.** The strongest adjacent evidence is (a) B2B security/data APIs with established paid tiers ($40–$500/mo RugCheck, $199–$3,499/mo GoPlus, €50–€1,499/mo SolanaTracker, $39–$499/mo Birdeye) and (b) agent micropayments ($0.01–$0.05/check). Neither proves Tailproof will sell. Do not confuse either with proven commercial demand.

---

## 6. Segment recommendation

### Recommended first segment: AI agents and B2B API consumers, with trading terminals as the integration target — NOT individual retail traders.

**Why this segment, in order of evidence strength:**

1. **It is the only segment with a working payment rail for exactly this product shape.** x402 micropayments ($0.01–$0.05/check) and B2B API subscriptions ($40–$500/mo) already exist for token-safety checks. Retail chat has no payment rail at all — every retail checker is free. (VERIFIED)
2. **Agents cannot use the free alternatives the way humans can.** An agent cannot open a RugCheck tab, read a Bubblemaps map, or interpret a DexScreener screen. It needs a machine-readable verdict with structured evidence — Tailproof's natural output. The chat interface is then a human-readable view of the same API, not a separate product. (INFERRED)
3. **The buying decision is made on accuracy, not on habit.** An agent operator choosing a pre-trade check will pay a premium if — and only if — the check demonstrably avoids losses better than the $0.01 alternative. That is precisely the claim Tailproof's validation is designed to prove. If the validation succeeds, this segment is where it converts to revenue fastest; if it fails, no segment saves the product. (INFERRED)
4. **Terminals are the same buyer in a larger form.** A terminal integrating Tailproof's API is an API consumer with volume. Building API-first (verdict + evidence + validation statistics, machine-readable) serves both agents and terminals with one build, and keeps the retail chat as a free demonstration surface. (INFERRED)

**Evidence against this recommendation (stated plainly):**

- Call volume is UNKNOWN. Per-check prices prove a rail, not a market. Tailproof could build the best-validated check in the world and sell a hundred calls a month.
- The cheap-check slot is occupied. AetherCore ($0.02), RugRadar ($0.01) and RugCheck's free tier already serve agents; Tailproof must charge more and prove it is worth more, on accuracy alone.
- Agents optimise for cost and latency. A validation-heavy check that is slower or dearer may lose to a fast, cheap, "good enough" check even if it is more accurate — unless the accuracy gap is large and published.
- The segment is small today and may stay small. If agent trading does not grow, the segment caps out regardless of product quality.

**What the recommendation is NOT:**

- It is not "retail chat is worthless." Retail chat is the demonstration, distribution and trust surface — the place where humans see the verdict, click the evidence, and learn to believe the statistics. It should be free. It should not be the revenue plan.
- It is not "ignore terminals and wallets." Both are real buyers for a later phase, once the validation exists and can be shown to catch what Blockaid and RugCheck miss. The MVP should be built API-first so those conversations are possible without a rebuild.
- It is not a commitment to x402 pricing. $0.01–$0.05/check is the observed market for *unvalidated* checks; Tailproof's price must be set from its measured accuracy premium, which does not exist yet. Pricing is UNKNOWN until the validation exists.

### 6.1 What would change this recommendation

- **If per-signal backtests (Part 5) show a large, robust accuracy premium over RugCheck flags alone** — the agent segment strengthens, and a terminal partnership becomes worth pursuing actively.
- **If backtests show only a marginal premium over STA's aggregate lift** — the differentiation collapses, and no segment recommendation survives; the product should not proceed on the validation claim.
- **If a terminal or wallet asks for the API before the validation is complete** — take the conversation, but do not let a single buyer's requirements redefine the validation.
- **If agent call-volume testing shows near-zero demand at any price above $0.02** — the agent segment is a rail without traffic, and the fallback is a free retail tool with no revenue model, which is not a business.

---

## 7. Unresolved questions (for the parent report)

1. **Rug Actuary:** no distinct product found. Confirm whether the name refers to something else (an X account, a Rug.Tools feature, a defunct project) or drop it from the competitor set. (UNKNOWN)
2. **Agent call volume:** how many paid rug-check calls per day actually happen across RugRadar, AetherCore and Robinhood x402? The rail is proven; the traffic is not. (UNKNOWN)
3. **Terminal appetite:** would any terminal pay (revenue-share or flat fee) for a third-party validated verdict, or do they regard risk data as a commodity they already own? No public evidence found. (UNKNOWN)
4. **STA's next move:** STA is two months old, free, and already publishing outcome statistics. If it adds per-signal stats or an API, Tailproof's window narrows further. Its trajectory is the single most important competitive watch item. (HYPOTHESIS — monitor)
5. **Blockaid/GoPlus pricing for wallets:** B2B security pricing is not public, so the wallet segment's price ceiling cannot be estimated from public sources. (UNKNOWN)
6. **Launchtape pricing inconsistency:** $10/day file vs $10/mo Starter vs $49/mo full history are reported differently across sources; the true price ladder is unverified. Minor, but it is the only observed price point for historical launch data. (UNKNOWN)
7. **Birdeye CU allowances:** official pages disagree on compute-unit allowances per tier; quoted tiers should be re-checked before any cost modelling. (UNKNOWN)

---

## 8. Sources

Research conducted 2 December 2026. Primary sources read directly are marked ★. All other items are search-result evidence; prices and claims are as reported on the dates shown and may change.

- ★ STA statistics — https://soltokenalerts.com/stats/ (read 2 Dec 2026, 17:54 UTC)
- ★ STA homepage — https://soltokenalerts.com/
- ★ Jupiter verification FAQ — https://verified.jup.ag/faq (read 2 Dec 2026, 17:54 UTC)
- RugCheck API pricing — https://fluxrpc.com/docs/rugcheck
- RugCheck project page — https://solanacompass.com/projects/rugcheck
- GoPlus pricing/features — https://www.zily.io/learn/tools/security/top-8-token-scanners-rug-checkers/ ; https://awesome.tools/apps/goplus-security ; https://blackwire.world/articles/what-does-a-rug-check-actually-cost-nov2026.html
- GoPlus Solana endpoint review — https://degenbench.com/en/scanners/goplus
- Blockaid — https://madeonsol.com/tools/blockaid (vendor claims as reported by Solana Compass, URL not verified in this session)
- Birdeye pricing — https://data.birdeye.so/docs/guides/payment/pricing ; https://birdeye.so/data-api/pricing
- DexScreener pricing (boosts/Enhanced Token Info) — DexScreener token-info pricing as reported Nov 2026
- Launchtape — https://pypi.org/project/launchtape/0.1.7/ ; https://launchtape.io (via search)
- Fathom — https://fathom.market/
- Solscan — https://solanacompass.com/projects/solscan
- SolanaTracker pricing/API — https://www.solanatracker.io/data-api ; https://tradebotatlas.com/solanatracker
- Bubblemaps — https://solanacompass.com/projects/bubblemaps ; https://solscanner.org/reviews/bubblemaps
- Honeypot.is — https://www.kerberus.com/learn/honeypot-crypto-scam/ ; https://www.geckoscreener.com/blog/honeypot-token-checker
- NAVI rug-check alternatives — https://navi.trade/rugcheck-alternative ; https://navi.trade/rug-check
- Rug.Tools example token page — https://www.rug.tools/token/solana/GJAFwWjJ3vnTsrQVabjBVK2TYB1YtRCQXRDfDgUnpump/act-i-the-ai-prophecy
- CanaryTape — https://canarytape.tech/solana-rug-checker
- AetherCore token-rugcheck — https://glama.ai/mcp/servers/AetherCore-Dev/token-rugcheck
- Robinhood Chain x402 sol_rug_check — https://policylayer.com/tools/robinhood-chain-x402/sol-rug-check
- Rugcheck AI MCP — https://allmcps.com/mcp/rugcheck-ai
- Moby rug check — https://dev.moby.win/marketplace/rug-check/
- SolRugDetector preprint — https://arxiv.org/abs/2603.24625
- Solidus Labs 2025 Solana report — via https://deepstrike.io/blog/rug-pull-statistics
- pump.fun launch counts — https://chainoftitle.org/answers/how-many-tokens-launched-on-pump-fun ; https://cryptring.com/learn/how-many-solana-tokens-launch-per-day ; https://www.pumpfunnews.com/reports/state-of-q4-2026/ ; https://jumpbit.io/en/resources/research/pump-fun-statistics-launches-graduation-rate-survival
- Serial launchers — https://trader.scorplabs.online/blog/pump-fun-serial-launchers-dev-wallet-concentration
- Axiom scale/revenue — https://decentralised.news/axiom-trade-review-2027 ; https://www.axiompro.app/company/ ; https://openchainbench.com/products/axiom ; https://www.sasapad.fun/learn/axiom-vs-photon-vs-gmgn/
- Terminal fees — https://memesonar.app/best-crypto-tools/trading-bots ; https://www.sasapad.fun/learn/axiom-vs-photon-vs-gmgn/
