# STA (Solana Token Alerts) — Methodology Comparison for Tailproof Signal A

**Research date:** 2 December 2026 (all pages read live on this date; STA's
figures are live and move — the numbers below are a snapshot, cited with
their as-of date).
**Purpose:** establish what STA actually measures, whether its published
81%-vs-46% result is independently validated and out-of-sample, and whether
it is a fair benchmark for Tailproof's Signal A (abnormal volume relative
to liquidity predicting subsequent adverse outcomes).
**Method:** `browser.search` + `browser.open` on STA's own pages; one daily
proof log read directly; Wilson confidence intervals computed from STA's
published Ns. No STA data was re-analysed beyond the published aggregates;
no independent replication of STA's pipeline was attempted (see §7 on what
that would require).

**Labels:** VERIFIED (read on STA's own pages), INFERRED (follows from
verified facts), HYPOTHESIS (plausible, untested), UNKNOWN (cannot be
established from the source).

## Sources actually opened

- Stats page: https://soltokenalerts.com/stats/ (crawled 02 Dec 2026
  17:54 UTC; "data as of 02 Dec 2026 17:53 UTC")
- Methodology: https://soltokenalerts.com/history/methodology (updated
  02 Dec 2026)
- About / how STA works: https://soltokenalerts.com/about.html
- Guide: https://soltokenalerts.com/guides/do-red-flags-predict-a-rug-pull.html
  (data as of 13 Nov 2026)
- Proof log index: https://soltokenalerts.com/proof (22 daily fingerprints)
- One daily proof log: https://soltokenalerts.com/proof/2026-12-01.jsonl
  (1,812 lines read; first 169 lines inspected in detail)
- Risk API: https://soltokenalerts.com/api
- Three token proof pages (via search results):
  https://soltokenalerts.com/t/EerBfBZFyrCun9HXbo2DScLAd4tZ22qPAVnTPrmF1RDs.html (RH),
  https://soltokenalerts.com/t/5wzysQcqMtWQ3479zP2ZpF2GvpT749Zyv1bfe5tRwZd.html (HCAT),
  https://soltokenalerts.com/t/4Lsj5K7JZbA2UaKzRVUnr9CwQtuVsgy4BKUSiVK3h14d.html (LUMI)

## 1. What STA actually measures (VERIFIED)

**Population.** "Every Solana token that reaches the trending lists"
(stats page). Entry rule (about page): "Tokens with at least $20K of
liquidity and under $100M market cap enter our watch list." STA reads
"the trending, new and top-volume Solana pool lists continuously, and
every tracked token is checked every minute." Data sources:
GeckoTerminal, DexScreener, RugCheck (about page, footer). **Trending
tokens only** — stated as a limit on the stats page itself.

**The "flag".** A token is "flagged" when it shows ≥1 red flag at the
moment STA first sees it. The flag list (about page, VERIFIED):
- **Copycat name:** other Solana tokens already use the same ticker.
- **Concentrated holders:** the top 10 wallets hold 40% or more of supply.
- **Low trust score:** GeckoTerminal trust score below 40/100.
- **RugCheck risks:** risks reported by RugCheck, such as unlocked
  liquidity.
- **Disguised name:** hidden Unicode characters in the name.

Note: **no flag is a volume/liquidity ratio.** STA's flags do not include
anything resembling Signal A. The risk-score model's exact signals and
weights are kept private ("What we keep private: the exact signals and
their weights, so they cannot be gamed" — about page).

**The outcome ("liquidity pull").** "Two readings in a row below 30% of
peak liquidity and under $1K traded in 5 minutes" (stats page,
methodology page, about page — identical wording everywhere). A price
crash alone never counts. Since 15 Nov 2026 every pull is checked
against **all** of the token's pools before confirmation. STA states
explicitly: "A liquidity pull is a measured on-chain event, not proof
of anyone's intent; some pulls can be migrations."

**Observation window.** 24 hours after STA starts tracking the token
("Window: 24 hours after STA starts tracking a token" — stats page).
The secondary metric, "eventual pull rate", has no time limit.

## 2. The 81% vs 46% figures — verified, with exact wording

From the stats page (02 Dec 2026 17:53 UTC), VERIFIED verbatim:

> **24h pull rate — 81% vs 46%**
> - Flagged tokens (N = 9,392) vs zero red flags (N = 324)
> - Window: 24 hours after STA starts tracking a token
> - Cohort: tokens tracked 31 Oct – 01 Dec 2026 (each needs a full 24h)

> **Eventual pull rate — 93%** — All trending tokens tracked
> (N = 10,034), red flags or not. Window: any time after tracking, no
> time limit. Period: 31 Oct – 02 Dec 2026.

> "Flagged tokens lost their liquidity within 24h 81% of the time
> (N = 9,392), vs 46% with zero flags (N = 324)."

Other verified figures on the same page: 10,034 trending tokens tracked
since 31 Oct 2026; median flag-to-pull 16.7 min ("Most pulls happen
fast"); median alert delay 3.7 min from the last normal liquidity
reading (max 59.4 min); false positives 0.1% — "4 of 7,748 pulls recorded
since 8 Nov 2026 … were reclassified after we re-checked every pool of
the token. A daily audit re-checks 100 random recorded pulls across all
pools: latest result, 0 of 100 still active."

**Confidence intervals (computed here from STA's published Ns, Wilson
95%):** flagged 81% (N=9,392) → [80.2%, 81.8%]; clean 46% (N=324) →
[40.7%, 51.4%]. Risk ratio 1.76 [1.56, 1.98]; absolute risk difference
35.0pp [29.5pp, 40.5pp]. The difference is statistically robust — but
see §5 for why statistical significance is not the same as a useful
benchmark.

## 3. What the comparison actually shows — and what it does not

**The flagged group is ~97% of the population.** Red-flag distribution
(last 24h, stats page): no flags 3%, 1 flag 25%, 2 flags 53%, 3+ flags
19%. The methodology page states the overall 24h pull rate for tokens
tracked ≥24h is **80%** — essentially identical to the flagged group's
81%. Implied overall rate from the two groups: 0.97×81% + 0.03×46% =
80.0%, consistent. **INFERRED: the "signal" is not that flagged tokens
are unusually risky; it is that the rare clean tokens (3%) are less
risky.** A naive "always predict pull" rule would be ~80% accurate on
this population. STA's flagged precision (81%) barely beats the base
rate (80%). The informative part of the comparison is the clean group,
and it rests on only N=324 tokens with a ±5pp confidence interval.

**Red-flag count does not predict risk monotonically (VERIFIED).** STA's
own guide (13 Nov 2026, N=3,128): "with 2 or more [flags], 53% were
pulled; with 3 or more, 45%." More flags ≠ more risk. The guide's
earlier numbers (≥1 flag 54% vs no flag 31%) also show the absolute
rates moved sharply over the month while the relative lift stayed near
1.75× (54/31 = 1.74; 81/46 = 1.76). **INFERRED: the absolute rates are
regime-dependent; the ratio is more stable than the levels.** Any
Tailproof benchmark that copies the 81% figure without its date and
regime is meaningless — by 30 Nov, "more than 9 in 10 tracked tokens
had their liquidity pulled within 24 hours, and about 8 in 10 within
the first hour after STA first saw them" (about page).

**The timing is reactive, not predictive in any usable sense
(VERIFIED + INFERRED).** Median flag-to-pull is 16.7 min — but that
median is computed over pulls *posted to the channel*, i.e. tokens with
$50K+ at stake (stats page: "Pulls posted to our channel (tokens with
$50K+ at stake)"). The flag is measured when STA first sees the token,
which is when it is already trending; most pulls happen within an hour
of launch, and STA's own methodology page says "Most pulls happen within
an hour of launch; a score is not a substitute for checking before you
buy." A user acting on a flag has minutes, and the flag arrives after
the token has already attracted enough attention to trend. STA's product
is a real-time alert ("pings you the minute its liquidity is pulled"),
not a pre-trade prediction with usable lead time. Its 3.7-minute median
alert delay is a detection latency, not a forecast horizon.

**Migration is not separated from pulls (VERIFIED).** STA states that
some pulls can be migrations, and that a pull followed by a re-add still
counts as a pull. The 81% therefore includes benign migration events.
Tailproof's experiment must do better on this point (migration is an
explicit exclusion in its outcome definitions).

## 4. Is the comparison out-of-sample? (VERIFIED, with a distinction)

Two different things must not be conflated:

**(a) The 81%-vs-46% flag comparison is descriptive, not a train/test
result.** The flag rules are fixed, pre-defined third-party checks
(RugCheck findings, GeckoTerminal trust score, top-10 ≥40%, copycat
ticker). They were not fitted to the outcome cohort, so there is no
optimisation-on-test-set problem — but there is also no holdout: the
rates are computed on the same full cohort (31 Oct–01 Dec) that STA
operates on. This is a cohort outcome rate by flag status, not an
out-of-sample prediction test. **VERIFIED as descriptive; it is not an
out-of-sample validation of the flag comparison.**

**(b) STA's risk-score model does have a time-based test (VERIFIED).**
Methodology page: "We train on the oldest 70% of tokens and test on
the most recent 30%, which the model has never seen. This time-based
test is stricter than a random split, and it is the number we publish:
**AUC 0.68** (95% CI 0.64 to 0.72), measured on 2,829 tokens first seen
between 22 Nov and 01 Dec 2026. It is recomputed every night."
Calibration on that test period: Medium (n=39) predicted 43% / observed
59%; High (n=510) predicted 57% / observed 85%; Very high (n=2,280)
predicted 86% / observed 93%. **The model systematically under-predicts
in the test period** (observed exceeds predicted in every band) — the
regime shifted faster than the model. The API page confirms AUC 0.68
(95% CI 0.64–0.72); an earlier search snippet showing AUC 0.70
(0.65–0.73) reflects an older crawl, superseded by the live 0.68.

**But the live score is not a frozen out-of-sample model (VERIFIED).**
The model is "retrained every night on 9,429 tokens" and the displayed
rates are "recalibrated every hour" against the latest tokens with a
known 24-hour outcome. The published AUC describes a specific frozen
evaluation; the live product continuously refits. That is legitimate
operations, but it means the live score's accuracy is not the published
AUC — the hourly recalibration is what keeps the displayed rates honest
as the regime moves.

**Leakage discipline (VERIFIED, and to STA's credit).** "On 10 Nov 2026
we found that creator data collected after the fact revealed part of
the outcome, which inflated accuracy. We removed it from the score and
published the lower, honest number instead." A 12 Nov correction rebuilt
395 tokens' outcomes after missed pulls on some pool types; the model
was retrained and "its AUC moved from 0.86 to 0.83" — i.e. the earlier
published AUC was higher, and the current 0.68 reflects both the
correction and a harder recent regime. A 19–21 Nov calibration flaw made
most tokens display 95–98%; it was corrected and disclosed in a
changelog whose "entries are never removed". **INFERRED: STA's
self-reporting is unusually transparent for this market — corrections,
false positives and calibration misses are published, not hidden. That
raises the credibility of the numbers while not constituting independent
validation.**

## 5. Can the methodology be independently reproduced?

**Partially — the strongest reproducibility in this market, but not
full (VERIFIED + INFERRED).**

What is reproducible:
- **Flag rules are published** (copycat, top-10 ≥40%, trust <40,
  RugCheck risks, disguised name) with exact thresholds.
- **Pull definition is published** with exact thresholds (two readings
  <30% of peak liquidity + <$1K traded in 5 min).
- **Every alert has a public proof page** with a timestamped timeline
  (checked: RH, HCAT, LUMI pages each show flag time, pull time,
  liquidity at flag, and re-check results at +30 min and +6h).
- **Daily prediction logs are downloadable with SHA-256 fingerprints**
  (proof page: 22 days, 10 Nov–01 Dec 2026; e.g. 2026-12-01
  sha256 27c81b357d258ee1a3e4682a09378aae941b620dc0563dd48934d036d58a9ac1,
  906 predictions). The 2026-12-01 log was read directly: 1,812 lines,
  each with mint, `seen`/`log` unix timestamps, pull probability `p`,
  model version, RugCheck score, and a `pulled_before_log` flag.

What is NOT reproducible:
- **The risk-score model's features and weights are private** (about
  page: "What we keep private: the exact signals and their weights, so
  they cannot be gamed"). The AUC 0.68 therefore cannot be
  independently recomputed from the published material — it can only be
  checked against the logged predictions *if* the outcomes are joined
  to them, which requires re-deriving pull outcomes per token.
- **The population (which tokens trended, and when) is STA's own
  record.** Trending/new/top-volume lists are live lists from
  DexScreener/GeckoTerminal; they are not archived publicly, so an
  independent party cannot reconstruct exactly which tokens entered
  STA's watch list on a given day, nor at what minute. The daily logs
  list the tokens STA saw, but only as predictions — an independent
  re-derivation of the *entry* decision is not possible from public data.
- **The proof logs contain post-pull entries.** The 2026-12-01 log has
  entries with `"pulled_before_log":true` — predictions logged after
  the pull had already happened (the same token appears multiple times
  as its RugCheck score fills in). Anyone validating the logged
  predictions must filter on this field and deduplicate by token; STA
  does not state in the log documentation whether its published AUC
  excludes these entries. **UNKNOWN whether the AUC computation excludes
  `pulled_before_log` entries — this is a material question for the
  validation, and the methodology page does not answer it.**
- **The full-file SHA-256 fingerprint was not independently verified in
  this research** (the log was read via the browser, which truncated it
  at 169 of 1,812 lines; no local download/hash check was run). The
  mechanism is sound and the instructions are published; verification
  requires downloading the file and running `sha256sum` against the
  published fingerprint.
- **No independent audit exists.** STA says so itself: "This is our own
  check, not an independent audit." The false-positive rate has two
  published values that must not be confused: **0.1%** (4 of 7,748
  pulls reclassified after re-checking every pool — the narrow
  definition) vs **~1% (95% CI 0.4%–3.5%)** (the methodology page's
  broader random-audit estimate, "puts the possible false-positive rate
  at about 1%"). The 0.1% is the headline; the ~1% is the honest
  uncertainty. Both are self-measured.

**Overall reproducibility verdict: the 81%-vs-46% flag comparison is
reproducible in design (published rules + published outcome definition)
but not in execution (the trending population is not independently
re-derivable); the risk-score AUC is not independently reproducible
(features/weights private, post-pull log entries unaccounted for).**
This is still far more transparent than any other product surveyed —
but transparency is not independent validation, and the numbers remain
self-measured.

## 6. Methodology comparison table — STA vs Tailproof Signal A

| Dimension | STA (as published) | Tailproof Signal A (experiment design) |
|---|---|---|
| Population | Trending Solana tokens only; ≥$20K liquidity, <$100M mcap; ~10,034 tokens in 33 days | Creation-event population (all launches in cohort), inactive/failed retained; trending lists explicitly excluded |
| Signal | ≥1 red flag at first sight (copycat, top-10 ≥40%, trust <40, RugCheck risks); no volume/liquidity ratio | Volume / liquidity ratio at a fixed pool age, threshold frozen before test-set evaluation |
| Signal timing | At first sight, when already trending; median 16.7 min before pull (posted pulls only) | Fixed observation time T (pool age); outcome measured only after T |
| Outcome | Liquidity pull: two readings <30% of peak liquidity + <$1K traded in 5 min; migrations NOT excluded; re-adds still count | Distinct outcomes (liquidity deterioration, inactivity, price deterioration, pool failure); migration explicitly excluded |
| Window | 24h after STA starts tracking | 7-day (and 30-day secondary) outcome window after T |
| Base rate | ~80% pulled within 24h (trending population) | Cohort base rate (expected ~27.5% rugged among traded pump.fun tokens, Anceta Oct 2026; to be measured on the experiment cohort) |
| Flagged rate | 81% pulled (N=9,392) | To be measured |
| Clean rate | 46% pulled (N=324) | To be measured |
| Relative lift | 1.76× [1.56, 1.98] | To be measured |
| Out-of-sample | Flag comparison: descriptive, no holdout. Risk-score model: time-based test, AUC 0.68 [0.64, 0.72], n=2,829, 22 Nov–01 Dec | Chronological train/validate/test; thresholds frozen before test; test period untouched |
| Reproducibility | Rules + outcome definition published; daily prediction logs + SHA-256; model features/weights private; trending population not re-derivable | Frozen manifest, data hashes, write-once raw responses; full reproducibility required by design |
| Independent audit | None (self-stated) | None yet — this experiment is the first independent test of Signal A |
| False positives | 0.1% narrow / ~1% (CI 0.4–3.5%) broad, self-measured | To be measured (false-positive rate is a required metric) |
| Lead time | Minutes (median 16.7 min flag-to-pull) | Days (outcome window starts at T; lead time to be reported) |

## 7. Is STA a valid benchmark for Signal A?

**No — not as a direct benchmark; yes — as a floor and a methodological
reference. (INFERRED)**

Reasons it is not a fair direct benchmark:
1. **Different populations.** STA measures trending tokens (base rate
   ~80% pulled in 24h). Signal A will be tested on all launches in a
   cohort (base rate ~27.5% rugged among traded tokens). A signal that
   looks weak against an 80% base rate can be strong against a 27.5%
   base rate, and vice versa. Comparing Tailproof's flagged rate to
   STA's 81% without adjusting for the base rate would be meaningless.
2. **Different signals.** STA's flags contain no volume/liquidity
   ratio. STA provides zero evidence about Signal A — neither for nor
   against it. Beating or losing to STA's 1.76× lift says nothing about
   whether volume/liquidity predicts outcomes.
3. **Different timing.** STA's flag precedes the pull by minutes, on a
   token already trending. Signal A is measured at a fixed pool age with
   a days-long outcome window. They answer different questions: STA
   answers "this trending token is about to lose liquidity"; Signal A
   answers "this pool's trading pattern at age T predicts deterioration
   over the next week."
4. **Different outcomes.** STA's pull definition includes migrations
   and re-adds; Tailproof's outcomes exclude migration. The outcome
   definitions are not comparable.
5. **STA's own numbers are self-measured and regime-dependent.** The
   absolute rates moved from 54% to 81% within a month; the live model
   is refit nightly and recalibrated hourly; the published AUC (0.68)
   describes one frozen evaluation, not the live product; and it is
   UNKNOWN whether post-pull log entries are excluded from the AUC.

What STA *is* useful for:
- **A methodological floor.** STA demonstrates that a time-based
  train/test split, published calibration, leakage testing, a public
  changelog of corrections, and tamper-evident prediction logs are all
  achievable by a small team in weeks. Tailproof's experiment should
  meet or exceed that bar — and STA's own leakage correction (10 Nov)
  is a cautionary example of exactly the failure mode Tailproof must
  avoid.
- **A base-rate warning.** In STA's population the base rate is so high
  that "predict pull" is nearly trivial (80%). Tailproof's experiment
  must report lift over its own cohort base rate, never a raw flagged
  percentage — the same trap STA's 81% headline illustrates.
- **A timing lesson.** STA's value is detection speed (3.7 min median
  alert delay), not forecasting. If Signal A's lead time turns out to
  be minutes rather than days, it is a detection product, not a
  prediction product, and should be positioned (and priced) as such.
- **A differentiation map.** Where Tailproof can add value beyond STA:
  (i) any token, not trending-only — STA covers ~300 tokens/day of
  ~41,000 launched; (ii) a per-signal, volume/liquidity-based claim
  STA does not test; (iii) migration-aware outcomes; (iv) longer
  horizons (7/30 days vs 24h, and 1-hour since 30 Nov); (v) a
  creation-event population without trending selection bias; (vi)
  independent reproducibility of the full pipeline, including the
  population. None of these is proven value yet — each is a gap STA
  leaves open that Signal A's experiment can test.

## 8. Conclusion

**The 81%-vs-46% figures are VERIFIED as STA's published numbers,
accurately cited in the validation report (flagged N=9,392, clean
N=324, cohort 31 Oct–01 Dec 2026, 24h window after tracking starts).
They are not independently validated: no independent audit exists, the
comparison is descriptive rather than out-of-sample, the risk-score
model's features are private, the trending population is not
re-derivable, and it is UNKNOWN whether post-pull entries are excluded
from the published AUC. The figures are also less impressive than the
headline suggests: the flagged rate (81%) barely exceeds the population
base rate (~80%), the clean control group is only 3% of tokens
(N=324), red-flag count does not predict risk monotonically, and the
absolute rates are strongly regime-dependent. STA's real achievement is
methodological transparency and detection speed, not a validated
predictive signal — its own time-based test gives AUC 0.68, its
calibration under-predicts in the test period, and its median lead time
is 16.7 minutes on an already-trending token.**

**For Tailproof's Signal A experiment, STA is not a valid benchmark.
The experiment must be judged against its own cohort base rate, with
its own chronological test set, its own migration-aware outcomes, and
its own lead-time reporting. STA's role is as a floor to clear on
method (time-based testing, published calibration, leakage checks,
tamper-evident logs) and as the incumbent whose gaps — any-token
coverage, a volume/liquidity signal, migration-aware outcomes, longer
horizons, and a bias-free population — define where Tailproof could add
value if Signal A validates.**

## 9. Open questions for the experiment

1. Does STA's published AUC exclude `pulled_before_log: true`
   entries? (UNKNOWN — ask STA or test by joining the public logs to
   independently derived outcomes.)
2. What is the full-file SHA-256 match for a downloaded proof log?
   (Not verified in this research — run `sha256sum` on a downloaded
   daily log against the published fingerprint.)
3. What are the risk-score model's features, and does any of them use
   volume or liquidity ratios? (UNKNOWN — STA keeps them private.)
4. How is "peak liquidity" defined when a token has multiple pools,
   and which pool's liquidity is tracked? (UNKNOWN — methodology page
   says pulls are checked against all pools since 15 Nov, but the
   tracked liquidity series' pool selection is not specified.)
5. What share of STA's 81% pulls are migrations rather than true
   liquidity removals? (UNKNOWN — STA does not separate them; this is
   the largest known contamination in the benchmark.)
6. Has STA's flag-to-pull median (16.7 min) changed since the 30 Nov
   switch to a 1-hour pull-probability headline? (UNKNOWN.)
7. Would STA's rates hold on a non-trending population? (UNKNOWN —
   by construction untestable from STA's data alone.)
