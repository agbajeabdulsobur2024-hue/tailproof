# Addendum to the Trade-Count Survey Report (3 Dec 2026)

**This is an addendum, not an edit.** The original report at
`evidence/reports/trade-count-survey-REPORT.md` (verbatim import of
`~/workspace/tailproof-experiment/free-path/trade-count-survey/REPORT.md`)
is unchanged. This note records a reconsideration forced by new
evidence from the Old Faithful one-day test
(`research/population/old_faithful_one_day_report.md`).

## What changed

The survey's random group (28 pools, seed 20261202) was drawn from
the 427 successful `create_pool` rows in the Bitquery 1 Oct 2026
sample, and was described as "28 randomly drawn 1 Oct 2026 PumpSwap
launches" — i.e. a day's launches. That description is now known to
be wrong in scope:

- The 427 `create_pool` rows cover **00:00:27–02:13:20 UTC only**
  (~2.2 hours). Zero creation rows of any protocol exist after
  02:13:20 although other LP activity continues to 06:40:02.
- A stratified block sample found **6 real PumpSwap creations in
  hours 03–06 absent from the sample entirely**; ~770 pools are
  inferred missed in 03:00–06:40 alone.
- The 427 are therefore a **truncated ~2.2-hour slice**, not a day
  and not a complete window.

## What survives

- The **cost-per-pool measurement**: random-group median 1,686
  trades / 17.5 pages, mean ≥3,192 trades / 32.4 pages, p90 76.5
  pages (all measured by paginating real CoinGecko `trades/range`
  responses; censoring at the 250-page cap still applies).
- The **verdict**: a 3,000-pool cohort run fits the 500,000
  calls/month CoinGecko cap (median scenario 55,500 calls, 11.1%;
  mean 100,179, 20.0%; p90 232,500, 46.5%; break-even cohort mean
  165.7 pages/pool). The verdict rests on the per-pool cost
  distribution, which is unaffected by the time-window correction.
- The per-pool table (43 rows) and all call accounting (3,384 calls,
  `/key` 360 → 3,744) are unchanged.

## What is now bounded

- Any claim that the random group **represents a full day's
  launches** is withdrawn. The group describes a ~2.2-hour window's
  launches (00:00–02:13 UTC, 1 Oct 2026, PumpSwap only).
- **Era transfer is weaker than stated.** The extrapolation to a
  Feb–Sep 2026 cohort already carried an era-transfer caveat; it
  now carries a second one: the measured distribution comes from a
  single 2.2-hour window, not a full day, so intra-day variation
  (launch-rate and activity patterns across the day) is unmeasured.
  The break-even margin (165.7 vs measured 32.4 mean pages/pool)
  is wide, so the fits-in-cap verdict survives plausible variation
  — but it is a margin argument, not a proof about another era.
- The 427 remain usable as a **comparison dataset only**, never as
  ground truth and never as a population frame.

## Record

- Decided: founder assessment, 3 Dec 2026 (see `docs/DECISIONS.md`
  D-10). Original survey report: 2 Dec 2026, verbatim import,
  sha256 recorded in `research/PROVENANCE.md`.
