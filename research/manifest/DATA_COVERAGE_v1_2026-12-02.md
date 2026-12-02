# Signal A Experiment — Data Coverage Report v1 (2026-12-02)

**Status: no experiment data collected. This report records what each
field needs, what is available keylessly, what is missing, and the cost
of closing the gap. It is the coverage baseline the real run will be
measured against.**

## 1. Per-field coverage

| Field | Needed for | Keyless availability | Keyed source (cost) | Missing / limitation |
|---|---|---|---|---|
| Pool creation events (mint, pool address, launchpad, creation ts) | Population frame | NONE — `new_pools` capped at ~10 pages / ~5 min; RPC impractical; pump.fun API blocked | Bitquery Data Store ($300+ / $600 datasets) or Old Faithful replay (own compute); Dune cross-check ($65/mo) | Entire Feb–Sep 2026 frame uncovered |
| Migration lineage (source curve → destination pool, slot/signature) | Migration handling, token-level outcomes | NONE keylessly | Bitquery (decoded migrate events) or Helius Parsed Events (free tier, key needed) | LaunchLab→CPMM linkage UNKNOWN even with keys until probed |
| Trailing 24h volume at T | Signal numerator V | CoinGecko daily OHLCV volume (daily resolution only — cannot isolate [T−24h, T) for T = creation+24h except as the creation day's daily volume, which mixes pre- and post-T hours) | Birdeye time-ranged trades (Lite $39/mo) | Keyless volume is daily, not windowed; unique-trader counts unavailable keylessly |
| Liquidity at T | Signal denominator L | NONE — CoinGecko pool endpoint is current-state only; `liquidity_events` is 401 on free tier | Birdeye liquidity history from 2024-01-01 (Lite $39/mo); Alchemy Account Archive from Jul 2025 (free tier, key needed) | No keyless historical liquidity exists for the target population; DeFiLlama daily TVL covers only large tracked AMM pools (no PumpSwap, $10k floor, no pool address) |
| Unique traders in window | Secondary wash flag | NONE | Birdeye trade data (Lite) | — |
| Liquidity series after T | Primary outcome O-A | NONE keylessly (same as above) | Birdeye liquidity history (Lite) | — |
| Trade timestamps after T | Outcome O-B (inactivity), O-D | CoinGecko 1m OHLCV gives traded minutes only (gaps = no trade observed, not proven absence); daily OHLCV gives trading days | Birdeye time-ranged trades (Lite) | 1m gaps cannot distinguish no-trade from lost data |
| Daily close price | Outcome O-C | CoinGecko daily OHLCV — AVAILABLE, verified (18 pools; complete to creation for pools <~183 days, capped at 183 days for older active pools) | CoinGecko Analyst (~$129/mo, secondary-sourced) for deeper history | Daily history >183 days unavailable free for older active pools |
| Current pool/token state (reserves, volume, tx counts) | Corroboration only — NEVER as L(T) | CoinGecko pool endpoint, DexScreener, Jupiter — AVAILABLE | — | Current state must never be used as a historical feature (look-ahead) |
| Holder snapshots at T | Not needed for Signal A (needed for Signal C later) | NONE | Birdeye holder-count history (Lite); Alchemy holders at slot (free, key needed) | — |

## 2. Provider reconciliation

No two providers were combined in this run, because no experiment data
was collected. The standing rule (manifest §2): volume and liquidity
for one pool at one timestamp come from the same provider unless a
cross-check is recorded; a >5% discrepancy for the same field is logged
and the pool flagged for review, not averaged. One cross-check was
performed during source probing (keyless_sources.md): DeFiLlama ACT
pool TVL $1,001,143 vs DexScreener $997,640 vs CoinGecko $995,663 on
2 Dec 2026 — within ~0.5%, supporting but not proving identity (no
Solana pool address in the DeFiLlama record).

## 3. Costs

- **To run the experiment as specified:** Birdeye Lite $39/mo (minimum
  keyed spend) + Bitquery datasets from $300 + $600 one-off (or Dune
  Analyst $65/mo as the cross-check) + free-tier keys for Helius/Alchemy
  ($0). Cheapest credible path: Birdeye Lite + Dune Analyst ≈ $104/mo
  if Dune's pump.fun tables verify (they are secondary-sourced until
  confirmed in the catalog). Full stack per validation report:
  ~$500–575/mo.
- **Spent on this attempt:** $0. All probes keyless. No accounts created,
  no keys requested, no payments made.

## 4. What would change this report

A Birdeye API key (free tier first) enables the keyed probes Part 3
specified: liquidity history and time-ranged trades on 3–5 old/inactive
tokens. If the free tier includes those endpoints, the experiment runs
at $0 provider cost. If it needs Lite, $39/mo. Either way, the
population still needs Bitquery/Old Faithful (see population manifest).
