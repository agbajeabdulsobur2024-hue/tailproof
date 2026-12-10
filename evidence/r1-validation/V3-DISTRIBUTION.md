# R1 V3 threshold distribution study (§10)

Across the V2 completed set (3 genuine investigations: CASH, FIGHT,
QEPE). Thresholds are PROPOSED (methodology §2) and are NOT frozen by
this study — freezing needs a recorded founder decision after V3.
With n=3 the study is descriptive only; no threshold change is
recommended from this sample.

## Distributions

| Quantity | CASH | FIGHT | QEPE | §2 threshold |
|---|---|---|---|---|
| Creator holding (% of supply) | not established (walk incomplete) | not established (creator unconfirmed) | not established (walk incomplete) | 5% |
| Top-10 holders (% of supply) | not established (census incomplete; largest-accounts lookup failed) | 100.00% | 24.58% | 25% |
| Largest non-vault account (% of supply) | not established | 99.51% | 8.66% | 5% |
| Outflow-only traders (of top 10) | 0 | 0 | 0 | ≥2 traders |
| Combined outflow of outflow-only traders (USD) | $0.00 | $0.00 | $0.00 | > $10,000 |

## Observations

- **Creator holding: 0 of 3 established.** No record in the set
  identifies a creator wallet (two incomplete creation-signature walks,
  one unconfirmed creator). The creator-holding threshold (5%) has no
  genuine data point at all. Dev holding is likewise unestablished in
  all three (no developer-holding lookup ran / null).
- **Top-10 share: 2 of 3 established, at the extremes.** FIGHT 100.00%
  (7 holders, brand-new token) vs QEPE 24.58% — one point just below
  the 25% threshold. The threshold's discriminating power between a
  7-holder token and a 4,265-holder token is visible, but with one
  point on each side of the line no edge behaviour can be characterised.
- **Largest non-vault account: 2 of 3 established, both above the 5%
  threshold** (99.51%, 8.66%). No below-threshold genuine point exists
  in the set — the Noting side of this threshold is unobserved.
- **Outflow-only traders: 0 in all three records** (10 traders returned
  in each; combined outflow $0.00). The C1 rule (≥2 traders AND >
  $10,000 combined) has no genuine positive in the set; its only
  genuine exercise is the fresh-JOB golden fixture (2 traders,
  $24,050.10). No distribution can be drawn.
- **Coverage pattern:** 0 pools measured in all three records (0/72,
  0/1, 0/111). Every completed investigation in the set is a 0-measured
  record, so volume completeness and pool coverage contribute nothing
  to the distributions beyond "partial / 0%".

## What this study does NOT establish

- No threshold is validated, refined, or frozen by n=3 with two
  quantities entirely unobserved (creator holding, outflow-only flow).
- The 5% creator/dev and largest-account thresholds, the 25% top-10
  threshold, and the C1 $10,000 / ≥2-trader rule remain PROPOSED.
- A larger genuine set — in particular records with a measured pool,
  an established creator holding, and outflow-only flow — is needed
  before any threshold decision. That is blocked on the same
  environmental limits recorded in V2-REPORT.md (600s engine timeout
  on large tokens; deploy restarts interrupting runs).
