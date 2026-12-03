# Tailproof — Delivery Summary (3 Dec 2026)

Project-and-research-infrastructure mission: **complete**.
Full report: `docs/DELIVERY_2026-12-03.md`.

**$0 spent. No Scout changes. Signal A UNVALIDATED; experiment
INCONCLUSIVE.**

## Headlines

- **Repo:** local-only, branch `main`. GitHub remote **not created**
  — `create_repository` failed 403 ("Resource not accessible by
  integration"). Remaining step: the user creates the empty private
  repo `agbajeabdulsobur2024-hue/tailproof` on github.com, then
  `git remote add origin … && git push -u origin main`.
- **CoinGecko client + Route C:** working, tested, verified live.
  No silent truncation, checkpoint resume, request accounting.
- **Route C accuracy (track C):** the 2 Dec recorded L(T) values
  were **not exact** — minute truncation missed 2–62 trades in the
  final partial minute. Corrected: ACT $749,581; JOB $131,860;
  ABR $3,802,283; GROKTIMUS $84,454; Pnut $93,302. Four pools exact
  L(T) up to ~±0.8% valuation uncertainty; ACT a bounded
  approximation (~$3). No LP event in (boundary, T] for any pool.
- **Old Faithful (track D):** free access VERIFIED; decoder
  demonstrated on real blocks (12 controls) and **14/14 on a
  1,000-slot Old Faithful scan** with coverage audit passed.
  Complete one-day reconstruction **not yet established**.
  Measured throughput **1.37 slots/s** from this VM → ~464 days
  for Feb–Sep; Feb–Sep CAR transfer extrapolated ~90 TB (from
  HEAD-verified epoch sizes — an extrapolation, not a measured
  fact).
- **The 427 Bitquery records are PROVEN truncated** (~2.2 h, not a
  day). The trade-count survey's random group now describes a
  2.2-hour window's launches; its cost-per-pool measurement and
  fits-in-cap verdict survive. See the addendum in
  `evidence/reports/` — the original report was not rewritten.
- **Dune:** probe closed. Free access is view-only; no account
  created, and none will be without an explicit change of decision.
- **Bottleneck:** historical data acquisition and population
  completeness — not API pricing.
- **CoinGecko usage:** 3,989 / 500,000 calls used.
- **Tests:** full suite green on coordinator's independent run
  (see `docs/DELIVERY_2026-12-03.md` §10 for the final count).

## Next milestone (founder decides)

Do **not** build the Feb–Sep indexer yet. Next: create + push the
repo, then a founder decision on compute/host for historical
extraction (a host that demonstrably beats ~1.4 slots/s, a hosted
index, or the 427-pool pilot). The $3,000 Bitquery purchase stays
off the table unless explicitly approved.
