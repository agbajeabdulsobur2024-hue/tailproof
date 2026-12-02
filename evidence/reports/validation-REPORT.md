# Tailproof — Product Validation & Research Report

**Date:** 2 December 2026
**Question:** Is Tailproof — an evidence-backed Solana token-intelligence
product, chat-first, whose defining principle is "no historical evidence,
no predictive claim" — technically, analytically and commercially viable?
**Method:** Seven parts (see below). No application was built, no data
pipeline implemented, no historical dataset constructed, no predictive
model trained — per the mission boundary. Where a claim could be checked
against primary evidence (cached API responses, live keyless probes,
official docs), it was; where it could not, it is labelled UNKNOWN.
**Workspace:** `~/workspace/tailproof-validation/` — this report,
`parts/part1_audit.md`, `parts/part2_population.md`,
`parts/part3_providers.md`, `parts/part4_signals.md`,
`parts/part5_7_identity_experience.md`, `parts/part6_market.md`,
`scripts/audit_recompute.py`, `evidence/audit_checks.json`,
`evidence/jupiter_tokens_act_family.json`.
Prior work audited: `~/workspace/tailproof-feasibility/` (REPORT.md,
sample.json, evidence/, raw/ — 136 cached responses).

**Labels used throughout:** VERIFIED (checked against primary evidence),
INFERRED (follows from verified facts), HYPOTHESIS (plausible, untested),
UNKNOWN (cannot be established from available evidence).

---

## 1. Executive verdict

### CONDITIONAL GO

Tailproof is promising, but its central differentiation is unproven and
specific gates remain. The product is buildable, the combination of its
four claimed differentiators is genuinely unoccupied, the operating cost
is low (MVP $0, operating ~$88/month), and the most defensible element —
deterministic token-identity resolution — is already demonstrable on
real tokens. **But no predictive signal has been validated, no historical
population exists yet, willingness to pay is UNKNOWN in every customer
segment, and the nearest rival already publishes outcome statistics.**
A GO would overstate the evidence; a NO-GO would ignore that the
hardest parts (identity, CoinGecko-first data, chat/MCP delivery) check
out.

**Conditions required to move to GO** (all five, in order):

1. **One validated risk claim (Gate 1, the next milestone).** Signal A
   (abnormal volume relative to liquidity) beats the cohort base rate
   out-of-sample on a defined launch cohort, with thresholds frozen
   before the test cohort is touched, and the result is published with
   precision, recall and confidence intervals. If it cannot beat the
   base rate, the central claim fails at the first gate.
2. **A survivorship-bias-free population exists and cross-checks.**
   A creation-event population frame (Part 2 method) built for at least
   one full cohort, with two independent sources agreeing on creation
   counts within a stated tolerance, and inactive/failed tokens retained.
3. **Keyed provider probes confirm depth on old/inactive tokens.**
   Birdeye (liquidity history, time-ranged trades) and Helius/Alchemy
   (per-token curve history, point-in-time state) verified on 3–5
   old/inactive tokens; the CoinGecko tier that unlocks
   top-holders/top-traders/liquidity-events confirmed in writing.
4. **Identity resolution validated on a sample including LaunchLab.**
   The Part 5 methodology correctly resolves original vs copycat on a
   labelled sample, and the LaunchLab curve→CPMM linkage question is
   resolved (currently UNKNOWN).
5. **A paying-segment test.** Demonstrable agent/API demand at a price
   above the $0.01–$0.02/check incumbents charge, or a terminal/wallet
   letter of intent — not a feature-gap argument.

Until Gate 1 passes, Tailproof must not claim validated risk warnings.
Until Gates 2–3 pass, it must not claim historical coverage it does not
have. Until Gate 5 passes, it has a product, not a business.

---

## 2. Audit of the initial feasibility investigation

**Full audit:** `parts/part1_audit.md`. Method: independent recomputation
from the original cached raw responses (136 files), run logs and
`sample.json`, via `scripts/audit_recompute.py` (16/18 checks passed).

**Finding 1 — MATERIAL, VERIFIED: the sample is 18 pools, not 22.**
`sample.json` contains 18 pools (5 active, 4 graduated bonding-curve +
1 inactive destination, 5 migrated destinations, 2 LaunchLab, 1 inactive
other-DEX). The report's "22 real Solana pools", "22/22" headline and the
memory note repeating it are arithmetic errors (5+5+5+2+1 = 18). Every
"22/22" claim becomes "18/18". The error is counting, not fabrication:
every pool is real and its results recompute correctly.

**Finding 2 — VERIFIED, with a methodological weakness.** Pool endpoint
18/18 (base mint and `pool_created_at` match the sample for all 18);
OHLCV retrievable for 18/18 after retests; daily counts recomputed from
raw rows (A4/A5: 183 candles, earliest 2026-06-03; A1: 57, complete to
creation; M1: 37; X1: 44, back to Nov 2024); migration timestamps
verified (3 pairs same-second, Chadmas +50 min, all PF reserves $0.00);
pagination overlap verified (A1 paginated page returns the boundary
candle again). The "significant gaps" count is wrong — it is **9** pools
with >100 omitted minutes, not 8 — and "significant" was never defined,
so the category is not reproducible.

**Finding 3 — transient empties: supported by logs, not by the cache.**
The report's 4 transient empty OHLCV responses are corroborated by
`ohlcv_run.log` (five `n=0` lines: 1 genuine + 4 transient), but the
raw cache contains only 1 empty response — the retests overwrote the
cached empties with full-data responses. The same flaw affects the error
evidence (only one 429 survives in cache; the 504 and 401 survive only
in logs). **Future tests must use write-once evidence** (no cache
overwrites, request timestamps logged); the single most consequential
reliability finding currently rests on logs alone.

**Finding 4 — migration linkage is INFERRED, not VERIFIED on-chain.**
Same-mint + same-timestamp + zero reserve is strong API evidence, but
no migration instruction was decoded. Tailproof must label such claims
API-inferred until an on-chain migrate event is matched.

**Verdict on the original CONDITIONAL GO: it survives, with corrected
numbers.** The core evidence recomputes correctly; each condition
attached to the GO is supported by a verified finding; the audit adds a
write-once-evidence condition. But n=18 with 4 graduated pairs is a
thinner base than n=22 implied — the verdict should be read as
"conditional go on a small, non-representative sample".

---

## 3. Historical population construction

**Full research:** `parts/part2_population.md` (14 sources, mission's 10
questions each; program IDs verified against multiple sources).

**The problem (VERIFIED):** Tailproof cannot validate signals against
tokens that remain discoverable today. GeckoTerminal's lists never
surface inactive pools; public RPC returns only the most recent
signatures (3 signatures, one slot, in the feasibility probe). A
population built from any live/ranked/trending list is survivorship-
biased by construction.

**Recommended method (INFERRED):**
- **Primary discovery source: Triton Old Faithful + Anza Jetstreamer +
  Superbank (self-hosted).** The only route simultaneously complete from
  genesis, free as data (own compute/bandwidth only), content-addressed
  and hash-verifiable, and built on open-source tooling — so the
  population can be re-derived independently. Decode five program IDs
  over the full slot range (Pump.fun
  `6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P`, PumpSwap
  `pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA`, LaunchLab
  `LanMV9sAd7wArD4vJFi2qDdfnVhFxYSUg6eADduJ3uj`, CPMM
  `CPMMoo8L3F4NbTegBCKVNunggL7H1ZpdTHKxQB5qKP1C`, AMM v4
  `675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8`), recording slot range,
  CAR epoch CIDs and IDL versions with the dataset.
- **Independent cross-check: QuickNode archive RPC** over sampled epochs
  with the same parser.
- **Cheaper/faster path if full-ledger replay is deferred:** Bitquery
  Data Store Pump.fun Parquet (from $300, last 12 months only) + Solana
  DEX Trades/Pools (from $600); Dune Analyst ($65/mo annual) for
  exploratory SQL and publicly reproducible queries; Helius archive for
  per-known-mint enrichment only (it cannot enumerate the population).
- **Going-forward capture is mandatory, whichever backfill is chosen:**
  Yellowstone gRPC on the five program IDs into Tailproof's own
  database, running continuously — replay buffers are ≤ ~4 days, and
  gaps beyond that are lost.
- **CoinGecko's role: price/market metadata and OHLCV enrichment only
  — never population discovery.**

**Identity and migration rules (INFERRED):** token identity = mint
address; pool address read from the creating instruction (never derived
from mints alone for CPMM); key graduations on the *inner* `create_pool`
/ `initialize_with_permission`, never on `migrate` alone (permissionless,
idempotent); match program ID + discriminator together (`initialize`
collides across programs); handle v1 transactions; match `create_v2`
and LaunchLab `initialize_v2`.

**Inactivity definitions (HYPOTHESIS — founder decisions, not facts):**
curve-inactive (no curve trades for N days, N proposed 30), graduated-
but-dead (destination pool no trades for N days and/or ~zero liquidity),
failed (never graduated and curve-inactive, or migrated then rugged).
Thresholds must be versioned with the dataset.

**Survivorship-bias avoidance (INFERRED):** build the frame from creation
events only; retain every created token even if it never trades again;
join outcomes onto the frame, never filter by an outcome; record the
coverage window; cross-check creation counts per day/week from two
independent sources within a stated tolerance.

**Known coverage gaps (VERIFIED/UNKNOWN):** no single source yields a
complete, reproducible, bias-free population alone; pre-June-2024
pump.fun history has no cheap ready-made source (Bitquery's archive
starts June 2024); bonding-curve price history is thin by construction;
daily OHLCV caps at ~183 days for older active pools; Helius Historical
Accounts start 7 Sep 2026; Flipside is dead (sold to SonarX, shut
17 June 2026) — any plan assuming it must be re-based; TopLedger's
genesis-Parquet claim and SolanaFM's liveness are unverified; all
LaunchLab/CPMM discriminators and the `migrate_v2` discriminator are
single-source and must be re-verified against current IDLs before any
parser is built.

---

## 4. Data-provider comparison

**Full research:** `parts/part3_providers.md` (10 providers; CoinGecko
verdicts from live keyless probes on 2 Dec 2026).

**CoinGecko — central, but not sufficient (VERIFIED).** Free tier
working: pool OHLCV (daily + recent 1m), pool/token current state,
pool `info` (including a holder-distribution snapshot, mint/freeze
authority, developer holding). But the endpoints Tailproof needs most
for Signals B and C — `top_holders`, `top_traders`,
`liquidity_events`, `trades/range`, token-level OHLCV — are **401 on
the free API** (gated to a paid tier whose identity is UNKNOWN and must
be confirmed in writing before paying). Recent trades stop at the last
300 / 24h. And `launchpad_details` is **wrong for JOB** (`completed:
false`, no destination, despite its 27 Oct migration) while correct for
GROKTIMUS and Chadmas — usable as a hint only, never sole evidence.
**CoinGecko-central is defensible as "CoinGecko-first, not
CoinGecko-only":** it is the only verified OHLCV source for inactive
pools, but CoinGecko-only on the free tier cannot support
liquidity-removal or holder-concentration evidence, discovery, or
bonding-curve history.

**Secondary providers (VERIFIED where stated):**
- **Birdeye — best secondary overall.** Free 30k CU/mo; Lite $39/mo
  unlocks time-ranged trades (including `pump_dot_fun` source),
  liquidity history from 2024-01-01, holder-count history, 5,000-candle
  OHLCV. Depth on old/inactive tokens still UNKNOWN — needs a keyed probe.
- **Helius — best cheap per-token history engine.** Free 1M credits;
  Parsed Events Scan for bonding-curve history; live discovery going
  forward. Cannot enumerate a population (address-scoped).
- **Alchemy — best historical state.** Free 30M CU; pool reserves and
  holder snapshots at any slot since Jul 2025 — the "what was true at
  time T" evidence for Signals B and C.
- **Bitquery — best lifecycle source** (decoded create/trades/migrate),
  but ~$279/mo (Pro $69 + $210/mo Solana trading archive); self-service
  plans are real-time only (30-day trades).
- **Dune — batch research only** (6–7h stale; decoded pump.fun tables
  back to 2022, secondary-sourced).
- **DexScreener — free corroboration** (flagged API-terms grey area).
- **Moralis — weakest fit** (no free tier; holder/launchpad endpoints
  disputed). **Flipside — out** (dead). **Allium — candidate** (named
  `liquidity_events` schema, genesis balances; paid pricing undisclosed
  — probe with its 20k free credits before budgeting).

**Recommended split:** CoinGecko — OHLCV, pool/token state, identity
metadata, launchpad hints, recent trades. Birdeye Lite — time-ranged
trades, liquidity history, holder-count history, top traders. Helius
free → Developer — per-token bonding-curve history and live discovery.
Alchemy free — reserves/holders at past slots. Bitquery archive — gated
last resort for lifecycle ground truth. Dune — offline backtesting only.

**Fallback strategy:** CoinGecko free → CoinGecko Pro (only when a
gated endpoint is actually needed, tier verified first) → Birdeye Lite
→ Helius/Alchemy free tiers → Bitquery archive → Dune (offline only).
Cross-check rules: a migration claim requires ≥2 independent sources;
an empty response is never evidence of absence; a 1m gap is "no trade
observed", never a forward-filled close; paginated pages overlap by one
candle — dedupe by timestamp.

**Expected costs (VERIFIED from official pages unless noted):** MVP
**$0** (all free tiers); operating **~$88/mo** (Birdeye Lite $39 +
Helius Developer $49, the latter only if needed); operating + CoinGecko
Analyst **~$217/mo** (Analyst $129 secondary-sourced); full stack
**~$500–575/mo** (adding Bitquery ~$279 and Dune ~$75, both
secondary-sourced). Unknowns that move the budget: which CoinGecko tier
unlocks the gated endpoints, Allium paid pricing, Birdeye Lite CU
allowance (1.5M vs 2.5M conflict).

**Standing data-quality limitations:** transient empties (4 in ~130
calls); effective free-tier rate limit below the documented 30/min;
1m series are traded-minutes only; daily caps at ~183 days for older
active pools; bonding-curve history thin on every free tier; holder
data is snapshot-grade everywhere free; vendor churn is real (Flipside
dead; Moralis removed Solana endpoints with ~1 month's notice).

---

## 5. Predictive signal-validation matrix

**Full research:** `parts/part4_signals.md`. Shared protocol: creation-
event population; chronological train/validate/test cohorts; thresholds
frozen before the test cohort; known-at discipline (no feature may use
current-state values); baseline = cohort base rate; Wilson 95% CIs;
outcomes O1 (≥80% below post-observation peak, no recovery) and O2
(pool death, no trades for 30 days).

**Base rates (secondary sources, calibration only):** Anceta, Oct 2026 —
346,512 pump.fun launches in 8 days; 1.8% graduated; 27.5% of traded
tokens rugged; 65.4% of rugged tokens already ≥80% below peak within
1 minute of launch. Bitbase — 18.67M tokens Jan 2024–Jun 2026; 4.55%
actively traded beyond 90 days; 68.67% last traded on launch day.
**Most tokens die, most die fast, most die small** — a signal must
predict *which* die *before* they do, where death is the norm.

| Signal | Status | Why |
|---|---|---|
| A — Abnormal volume / liquidity | **UNVALIDATED** | Recognised screen (Birdeye flags volume >~50× liquidity; Kaiko >100× depth), but no out-of-sample predictive result found; needs trade-level data CoinGecko lacks. Most directly measurable — first-gate candidate. |
| B — Liquidity removal | **UNVALIDATED** | Testable for graduated tokens; timing data suggests it *describes* rather than *predicts* rugs for ungraduated tokens (65% already −80% at 1 min). Requires on-chain reserve series CoinGecko lacks. |
| C — Top-holder concentration | **UNVALIDATED** | Plausible mechanism, no known-at-time out-of-sample result; measurement is the hard part (LP/curve/exchange exclusions change the number by tens of points; bundler wallets split supply, so raw top-10 understates true concentration exactly where it matters). No historical holder snapshots in the current stack. |
| D — Market-structure breakdown | **NOT FEASIBLE WITH AVAILABLE DATA** | 1m series too sparse/gappy for the target population; bonding-curve phase has ~no history; Scout's detectors were built for liquid markets and do not transfer without re-validation. A narrowed daily/graduated-only version is testable in principle, but that is a different, survivor-only claim. |

**No signal is VALIDATED or PARTIALLY VALIDATED.** That is the honest
matrix. The product's central differentiation is currently an unproven
claim for all four signals. Scout's detectors contribute methodology
(event timestamps, known-at discipline, protected-swing invalidation),
not evidence — they must not be copied into a backtester on the
assumption they transfer.

**Recommended first proof (Gate 1):** Signal A on a defined cohort,
one claim — "tokens whose 24h volume exceeds N× pool liquidity at 24h
after creation, with fewer than M unique traders, rug or die within 7
days at a rate significantly above the cohort base rate" — thresholds
frozen before the test cohort. If it cannot beat the base rate, the
central claim fails at the first gate and that result must be reported,
not worked around by switching signals until one passes.

---

## 6. Token identity-resolution methodology

**Full research:** `parts/part5_7_identity_experience.md` (741 lines;
live Jupiter evidence in `evidence/jupiter_tokens_act_family.json`).

**The one rule (VERIFIED in method):** a token *is* its mint address.
Everything else — name, ticker, logo, socials, market cap, volume — is
a forgeable claim about that mint. Never identify the original solely
by ticker, name, market cap or volume.

**Proposed methodology (staged):**
0. **Normalise input** — a mint is the primary key; a ticker-only query
   never resolves to a token, it returns a candidate set.
1. **Exact-mint lookup** — Jupiter Tokens API v2 + GeckoTerminal (with
   the mandatory `base_token == mint` filter, since token→pools returns
   quote-side pools too) + on-chain mint/metadata accounts.
2. **Launchpad lineage check** — bonding curve → graduation → destination
   pool, timestamps ordered.
3. **Candidate-set scoring** — only when the input is not an exact mint.
4. **Confidence rules** — HIGH (verified + lineage + no verified
   competitor), MEDIUM (earliest + graduated, unverified), LOW (probable
   copycat), UNRESOLVED (ambiguous — no verdict on legitimacy may be
   built on it; that query's risk verdict is INSUFFICIENT EVIDENCE).

**Definitions:** original (earliest creation, launchpad lineage,
graduated); copycat (later mint, same/similar name-ticker, no lineage);
migrated token (same mint, new pool — the *token* did not change, the
pool did); rebranded token (same mint, changed metadata — metadata is
mutable, so a rebrand is a claim, not a new token); unverified token
(no Jupiter verification — verification means "canonical for this
ticker", not safe); ambiguous identity (multiple plausible originals,
lineage unresolved).

**Worked examples (VERIFIED, 2 Dec 2026, live Jupiter data):** real ACT
(`GJAFwWjJ3vnTsrQVabjBVK2TYB1YtRCQXRDfDgUnpump`, verified, 45,516
holders, graduated pool matching feasibility pool A4) vs ACT3 (symbol
ACT3, 4 holders), ACTII (1 holder, dev with 181 mints), Actlll (visual
spoof — lowercase L's for I's, 1 holder); plus the ACT quote-side trap
(seven copycat pools trading *against* ACT) and the four graduated
pairs. Two notable facts: ACT is verified yet has organicScore 0, so
organic score must never be an identity/safety signal; and all three
copycats have mint/freeze authorities disabled, so a clean audit does
not distinguish original from copycat.

**Identity is the most defensible single element of Tailproof**
(INFERRED, Part 6) — and the hardest, since it depends on indexer-grade
history. LaunchLab lineage linkage is UNKNOWN and blocks MEDIUM+
confidence for LaunchLab tokens.

---

## 7. Competitor comparison

**Full research:** `parts/part6_market.md` (23 products surveyed).

| Product | What it does | Historical signal validation | Retains failed/inactive population | Identity resolution | Evidence exposed | API / agent integration |
|---|---|---|---|---|---|---|
| RugCheck | Point-in-time risk checks + score | No | No | No | Partial (report) | Yes ($40–$500/mo API; MCP via Rugcheck AI) |
| GoPlus Security | Token/contract security API | No | No | No | Partial | Yes ($199–$3,499/mo; x402 pay-as-you-go) |
| Blockaid | Wallet/transaction security (B2B) | No | No | No | No (verdicts) | Yes (B2B) |
| Jupiter verification | Curated verified list + token info | No | No | Partial (checkmark = canonical, not safe) | Partial | Yes (Tokens API v2, keyless) |
| Birdeye | Market data, wash-trading detector | No | No | No | Partial | Yes (API, $39–$499/mo) |
| DexScreener | DEX screener, pair data | No | No | No | Partial | Yes (free API) |
| Launchtape | Recorded launch data + rule replay | Partial (graduations only, from Oct 2026; files/MCP, not verdicts) | Partial (graduated only) | Partial (launch lineage) | Yes (files) | Yes (MCP) |
| Fathom | Backtested trading signals | Weak (67-trade backtest cited as marketing) | No | No | Partial | Unknown |
| Rug Actuary | **No distinct standalone product found** (UNKNOWN — likely not a product) | — | — | — | — | — |
| STA (Solana Token Alerts) | Live outcome statistics on flagged trending tokens | **Yes, aggregate** — flagged tokens lost liquidity within 24h 81% of the time (N=9,392) vs 46% for zero-flag (N=324); 93% eventual pull rate; 0.1% false positives; public proof page per alert | Partial (trending only) | No | Yes (proof pages) | Telegram alerts; Pro "coming soon", unpriced |
| Solscan / Honeypot.is / Bubblemaps / SolanaTracker | Explorer / honeypot checks / wallet clustering / tracker | No | No | No (Bubblemaps: wallet clustering, not identity) | Partial | Yes (various) |
| AetherCore / Moby | Agent-native verdicts | No (unvalidated point-in-time inputs) | No | No | Partial | Yes (x402 $0.02/check; MCP) |

**Differentiation assessment (VERIFIED by absence across the survey):
the combination is unoccupied** — no product combines per-signal
historical validation with published statistics, a retained
failed/inactive population, plain-English chat verdicts with clickable
evidence, and deterministic identity resolution. **But the moat is thin
and time-limited (INFERRED):** STA already publishes live outcome
statistics and makes "nobody validates historically" false in its
strongest form — it is self-measured, aggregate (not per-signal),
trending-only, and reactive (alerts arrive after the pull, median
16.7 min flag-to-pull) — but it is real outcome measurement. Launchtape
is the other near-rival. The inputs are commoditised (nearly every
product reuses RugCheck/GoPlus/DexScreener/GeckoTerminal data); chat is
a delivery choice, not a moat; identity resolution is the most
defensible single element. Tailproof must beat STA on coverage (any
token, not trending-only), timing (pre-trade, not post-pull),
granularity (per-signal precision/recall, not aggregate flag lift), and
independent reproducibility — or its validation claim is catch-up, not
differentiation.

---

## 8. Customer and commercial opportunity

**The problem is VERIFIED; willingness to pay is UNKNOWN in every
segment.** ~41,000 new pump.fun tokens a day; 27.5% of traded tokens
rug; the question "is this token safe?" is asked constantly. But no
verified willingness-to-pay evidence was found for a standalone chat
token-risk checker in any segment.

| Segment | Problem real? | Pays today for adjacent products? | WTP for Tailproof? |
|---|---|---|---|
| Individual traders | VERIFIED | No — free checkers cover the basics | UNKNOWN — no evidence found |
| Trading communities | VERIFIED | No — STA free, Pro unpriced | UNKNOWN |
| Wallet providers | VERIFIED | Yes — Blockaid/GoPlus B2B | UNKNOWN — long cycle, entrenched incumbents |
| Trading terminals | VERIFIED | Yes — via trade fees, not safety | UNKNOWN — partnership sale, revenue-share |
| AI agents | VERIFIED | **Yes — $0.01–$0.05 per check, live** (RugRadar $0.01, AetherCore $0.02, Robinhood Chain $0.05) | UNKNOWN volume — rail proven, demand unproven |
| Launchpads | VERIFIED | No evidence | UNKNOWN — incentives possibly misaligned |

**Recommended initial segment: AI agents and B2B API consumers, with
trading terminals as the integration target — NOT individual retail
traders (INFERRED).** It is the only segment with a working payment
rail for exactly this shape (x402 micropayments and B2B API
subscriptions $40–$500/mo already exist); agents cannot use free
tabs/maps/screens and need machine-readable verdicts with evidence;
terminals are the same buyer at larger volume (Axiom ~$100M fees in
~4 months, ~1% per trade). Retail chat should be free distribution and
demonstration, not the revenue plan — the basic question is already
answered free by a dozen products. Honest caveats: agent call volume is
UNKNOWN (the rail is proven, the traffic is not); the cheap-check slot
($0.01–$0.02) is already occupied, so Tailproof must win on proven
accuracy, not price; the recommendation flips if backtests show only a
marginal premium over STA's aggregate lift.

---

## 9. Product and architecture recommendations

**Architecture (from Parts 2–3):** CoinGecko-first, not CoinGecko-only.
CoinGecko: OHLCV, pool/token state, identity metadata, launchpad hints,
recent trades. Birdeye Lite ($39/mo): time-ranged trades, liquidity
history, holder-count history, top traders. Helius free→Developer:
per-token bonding-curve history, live discovery. Alchemy free: reserves/
holders at past slots. Bitquery archive (~$279/mo): gated last resort
for lifecycle ground truth. Dune: offline backtesting only. Population:
Old Faithful backfill + Yellowstone live capture (or the cheaper
Bitquery path, validated first). Cache everything; never re-pay for an
established fact. Cross-check migrations against ≥2 sources.

**Product sequencing (from Part 7):** web chat first, MCP second,
Telegram third, Blink last or never. **Blink is effectively dead as a
distribution channel (VERIFIED):** Phantom officially discontinued
Blink support, and the Actions spec is transaction-only, so a Blink
cannot express a read-only verdict at all — it can only be the swap.
The shareable artefact is a link to the web verdict page.

**Verdict taxonomy (HYPOTHESIS — defensible in shape, triggers not
yet defined):** LOWER CONCERN / CAUTION / HIGH RISK / INSUFFICIENT
EVIDENCE is defensible, but "LOWER CONCERN" reads as "safe", there is
no slot for conflicting evidence (fix: a mandatory conflicting-evidence
note, not a fifth level), and no triggers exist yet — triggers must come
from Part 4's validated signals. Until then, verdicts must be labelled
provisional and scoped to the checks actually run. Missing evidence
always downgrades to INSUFFICIENT EVIDENCE, never narrows the claim
silently.

**Jupiter swap action — safety (VERIFIED facts + INFERRED risk):**
Jupiter verification is not an endorsement (Jupiter's own FAQ says so).
The most dangerous interface is a working swap button next to a LOWER
CONCERN verdict at MEDIUM identity confidence — the common case, since
most tokens are unverified — where users will read "lower concern" as
"safe". **Mandatory safeguards:** never show the swap on HIGH RISK /
INSUFFICIENT EVIDENCE / LOW-or-UNRESOLVED identity; never pre-fill
amount or direction; always show the full mint next to the button;
fresh quote at signing time with a price-impact guard; hide on
JupShield/audit flags; log every display. **MVP should link out to
Jupiter rather than build the transaction in-chat.** Tailproof informs;
it must never imply that passing its checks guarantees safety.

---

## 10. Technical and methodological risks

1. **No validated signal (highest risk).** All four signals are
   UNVALIDATED or NOT FEASIBLE; the product's core claim is currently
   an assertion. Mitigation: Gate 1 (Signal A backtest) before any
   product build.
2. **Population construction is the most expensive step.** Full-ledger
   replay (terabytes, engineering effort) or Bitquery (~$900+ for the
   datasets) — and pre-June-2024 history has no cheap source.
   Mitigation: start with one cohort, not all of history.
3. **Survivorship bias will re-enter through every shortcut.**
   Any frame built from a live list, a trending list, or a CoinGecko
   listing invalidates every downstream claim. Mitigation: creation-
   event frame, two-source cross-check, coverage window recorded.
4. **Look-ahead bias.** CoinGecko pool endpoints return current state;
   using them as historical features silently leaks the future.
   Mitigation: known-at discipline enforced in the backtest harness,
   with event/known-at/confirmation timestamps on every event.
5. **Transient API unreliability.** Empty 200s, 429s below the
   documented rate, a 504, a 401 — absence must be proven by repeated
   spaced retests. Mitigation: retry/verification layer, write-once
   evidence, caching.
6. **Vendor churn and gated endpoints.** Flipside died in 2026; Moralis
   removed Solana endpoints with ~1 month's notice; CoinGecko's
   holder/trader/liquidity endpoints are gated to an unconfirmed tier.
   Mitigation: fallback layers, no single-provider dependency.
7. **Identity failure modes.** Visual-spoof tickers (Actlll), quote-side
   pool traps, mutable metadata, LaunchLab lineage unresolved.
   Mitigation: mint-as-primary-key, UNRESOLVED → INSUFFICIENT EVIDENCE.
8. **Swap-button liability.** A LOWER CONCERN verdict next to a swap
   button will be read as "safe". Mitigation: Part 9 safeguards; MVP
   links out.
9. **Competitive speed.** STA and Launchtape are <3 months old and
   already publish outcome data; a well-funded incumbent could add a
   historical-outcome layer faster than Tailproof builds distribution.
   Mitigation: speed to one published, credible validation matters more
   than feature breadth.
10. **Base-rate trap.** With ~27.5% of traded tokens rugging and ~69%
    dead on launch day, a "risk" product that mostly says HIGH RISK is
    trivially right and commercially useless; precision on the tokens
    that *survive* matters as much as recall on the ones that die.

---

## 11. Recommended MVP scope

**Not a working chatbot, and not four signals.** The next milestone is
proof that Tailproof can make **at least one useful risk claim that
survives rigorous historical testing**. MVP scope, in order:

1. **Gate 1 — Signal A backtest** on one defined launch cohort
   (train/validate/test, thresholds frozen, published precision/recall/
   CIs vs the cohort base rate). Go/no-go on the product's central claim.
2. **Population frame for that cohort** (Part 2 method, one cohort only),
   cross-checked by two sources, inactive/failed tokens retained.
3. **Identity resolution for that cohort's tokens** (Part 5 method),
   validated on a labelled sample including LaunchLab.
4. **Provider probes** (Birdeye/Helius/Alchemy keyed probes on
   old/inactive tokens; CoinGecko gated-tier confirmation).
5. **A read-only demonstration surface** — web chat returning verdicts
   with clickable evidence for tokens in the validated cohort only,
   verdicts labelled provisional, INSUFFICIENT EVIDENCE wherever evidence
   is missing. No swap action in-chat (link out to Jupiter). No Telegram
   bot, no MCP server, no Blink until the validation exists.
6. **A paying-segment test** — API access for agents at a price above
   $0.02/check, measuring actual call volume and accuracy premium vs
   the $0.01 alternative.

**Explicitly out of MVP scope:** Signals B, C, D (until their data
exists); full-history population; Telegram/MCP/Blink; in-chat swap
transactions; retail subscriptions; any claim of a validated signal
before Gate 1 passes.

---

## 12. Unresolved questions

1. Can Signal A beat the cohort base rate out-of-sample? (Gate 1 —
   the decisive unknown.)
2. What is the effective free-tier rate limit, and which CoinGecko tier
   unlocks top-holders/top-traders/liquidity-events? (UNKNOWN.)
3. Do Birdeye/Helius/Alchemy return deep history for old/inactive
   tokens? (UNKNOWN — keyed probes needed.)
4. Can LaunchLab curve→CPMM lineage be established, and by which
   source? (UNKNOWN — blocks MEDIUM+ identity confidence for LaunchLab.)
5. What is the exact daily-OHLCV depth rule — 183-day window ending at
   the latest candle, or an inactive-pool exemption? (UNKNOWN.)
6. Did I1/I2/I4 graduate within ~a minute, or is their earlier curve
   history unindexed? (UNKNOWN.)
7. Does `include_empty_intervals` fill no-trade minutes? (UNKNOWN —
   feasibility test inconclusive.)
8. All LaunchLab/CPMM discriminators and the `migrate_v2`
   discriminator — single-source; re-verify against current IDLs.
   (UNKNOWN until verified.)
9. PumpSwap migrate-authority address; `migrate_to_amm` discriminator;
   `CreateEvent` discriminator. (UNKNOWN.)
10. Triton minimum deposit ($25 vs $125); Bitquery archive pricing
    ($210 vs $300 vs $70/mo); Goldsky worker rates; Allium paid
    pricing; Dune commercial-use terms. (UNKNOWN — verify at purchase.)
11. Does the Jupiter Tokens API search stay keyless, and at what rate
    limit? (Verified keyless 2 Dec 2026; docs conflict.)
12. Is there agent/API call volume at a price above $0.02/check?
    (UNKNOWN — the commercial gate.)
13. Should "LOWER CONCERN" be renamed? (Needs user testing, not
    research.)
14. Pre-June-2024 pump.fun history — is there any cheap ready-made
    source, or only Old Faithful/Dune/Goldsky? (UNKNOWN.)

---

## Sources and evidence

- Feasibility investigation: `~/workspace/tailproof-feasibility/REPORT.md`
  (note: its "22 pools" is corrected to 18 — see §2), `sample.json`,
  `evidence/ohlcv_results.json`, `evidence/true_1m_gaps.json`,
  `evidence/solana_rpc_probe.md`, `raw/` (136 cached responses).
- This validation: `~/workspace/tailproof-validation/parts/` (Parts 1–7),
  `scripts/audit_recompute.py`, `evidence/audit_checks.json`,
  `evidence/jupiter_tokens_act_family.json`.
- External sources are cited inside each part file (official docs,
  pricing pages, live probes, and secondary research with URLs).
  Key base-rate sources: Anceta, Solana Rug Pull Report, Oct 2026
  (https://anceta.com/research/solana-rug-pull-report-october-2026);
  Bitbase Research (https://www.cmnrdz.com/blog/meme-coin-community-analysis);
  Birdeye Wash Trading Detector
  (https://data.birdeye.so/docs/use-cases/risk-and-integrity/wash-trading-detector);
  Jupiter VRFD FAQ (https://docs.jup.ag/user-docs/launch/vrfd/faq);
  Phantom Blinks discontinuation
  (https://docs.phantom.com/developer-powertools/solana-actions-and-blinks).
