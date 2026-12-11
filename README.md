# Tailproof

Paste a Solana token mint. Tailproof checks it and shows, in plain
words first: what it found, what it still cannot see, and what to do
next. No fake "safe" or "scam" tag, and no safety score.

Beginner view (the default) leads with that gist. Professional view
opens the full evidence, classifications, figures and methodology.
Both views use the same evidence and the same conclusion. The
Beginner / Professional choice is product-wide — it applies across
the app's pages, not only the report — and can be switched at any
time from the bar above the content or in Settings.

**First open:** a new visitor is met by a short welcome that types
out what Tailproof does and what it cannot see, asks their name,
lets them choose Beginner (recommended) or Professional, and then
offers a six-step guided tour over the real interface (paste a token
address; read the conclusion gist first; blind spots shown, never
hidden; check the evidence yourself; keep watching after the check;
switch Beginner / Professional). Every step can be skipped — "Skip —
take me straight in" is always there — and no account is needed to
investigate.

**Live app / demo:** https://accomplished-optimism-production-d09a7522.up.railway.app
(judge path: https://accomplished-optimism-production-d09a7522.up.railway.app/judge)

**API:** https://tailproof-production.up.railway.app (`/health` reports the deployed commit)

**Repo:** public — https://github.com/agbajeabdulsobur2024-hue/tailproof, branch `main`.

**Demo video:** ≤3 minutes, public link to be added by the founder once recorded
(Long Tail deadline 15 Dec 2026, 23:59 UTC). Recording script: `web/DEMO_SCRIPT.md`.

**Current build on `main`:** `55ce569` (11 Dec 2026; live `/health` reported `55ce569`, status ok, store postgres, worker healthy, 11 Dec 2026 ~23:57 WAT; PR #52 first-open onboarding — typing welcome, name, Beginner/Professional choice, six-step tour). This README refresh itself lands on top of `55ce569`; `/health` names the exact deployed commit at any moment. Landed since
`8ade577b` (10 Dec 2026; Phase 2 readability lanes R7, R4, F3, F4, R2,
R5 merged and live on that build — R5 deployment `2922464c`
live-verified): PR #19 (README header to `8ade577b`), PR #20 (R1
evidence-governed risk-conclusion model), PR #21 (README "What's
next"), PR #22 (R2 relationship-map mobile readability), PR #23 (R4
conclusion / liquidity-lock contradiction fix), PR #18 (R3 demo-record
pointer swap to `7d9b7560…`), PR #24 (R1 serve-time re-derivation of
pre-R1 stored conclusions), PR #25 (R2 relationship-map hub-and-spoke
redesign), PR #26 (stale lib-test expectations updated to the
landed R1/R4 wording), PR #27 (stale demo/seeded copies fixed),
PR #28 (R1 validation limits kept visible; README header refreshed
to `5c423a1`), PR #29 (README header refreshed to `2d8628d`;
fallback example question fixed), PR #30 (R6 conclusion revision
on new evidence, history preserved), PR #31 (R5 presentation gaps
— compare hydration, AgentStrip task wording, monitoring price
precision), PR #32 (persistence/accounting — per-run CoinGecko
counter, labelled `/health` usage, failure-survival evidence),
PR #33 (relationship-map bubble clusters; recorded lock state in
the bubble, accurate cluster captions), PR #34 (Ko-Rema price
verification — spot vs execution price pairs in the §11
disagreement module; since rendered on a fresh record with a
genuine material disagreement, residual about 120 bps),
PR #35 (Ko-Rema executable liquidity — coverage 1 of 27 pools,
token-wide liquidity UNKNOWN, aggregation gate not passed),
PR #36 (relationship-map hub intro copy fix), PR #37 (README
refresh), PR #38 (adversarial investigation — deterministic
challenges to its own conclusion before serving; survival never
means safe), PR #39 (manipulation-cost report section, measured
pool only; token-wide cost UNKNOWN behind the 80% coverage gate),
PR #40 (CoinGecko-key-absent degradation fix — health answers
promptly reporting the key not configured, monitor worker
survives health timeouts), PR #41 (vault-concentration ruling —
labelled pool vaults excluded from the top-10 concentration
figure; non-SOL-quote pool-vault labelling fixed), PR #42
(interactive Bubblemaps-style bubble clusters — clickable bubbles
with detail, no invented holder links) and PR #43 (vault
serve-text correction — served report text consistent with the
corrected conclusion), PR #44 (README header to `90fcc1e`,
validation passage, criterion 10, acceptance totals), PR #45
(monitoring signed-in session sent to the monitoring API;
footer/settings sign-in state kept current) and PR #46
(monitoring create reconciled instead of a false failure), PR #47
(README Long Tail judge-first refresh) and PR #48 (large-token
timeout fix — heuristic budget scaling; live mSOL proof completed
in 187.2 s with partial coverage disclosed, see Validation limits),
PR #49 (README large-token proof), PR #50 (plain-language gist —
Beginner gist first, Beginner/Professional toggle), PR #51
(Beginner/Professional presentation mode product-wide) and PR #52
(first-open onboarding: typing welcome, name, mode choice, six-step
guided tour).
Signed-in monitoring was proven live 11 Dec 2026, 18:09–18:11 WAT.
This header names the build current when it
was written; it does not claim live verification of `55ce569` beyond the `/health` read above and the mSOL proof at `cc587ad` —
the verification figures below keep their own builds and dates (plan-copy fix 4/4 PASS
on `c608984`, panel-freeze fix 7 PASS / 0 FAIL / 0 INCONCLUSIVE on
`b6bfdbc`, objective/stale 7 PASS / 0 PARTIAL / 0 FAIL on `e97e9be` —
static checks only; the typed-objective live run is still owed).
Dated status and verification figures below are as of 6 Dec 2026 at
`8554a5b` unless a later date is stated.

**Demo record (10 Dec 2026, R3 pointer swap; D2):** the demo JOB record — a genuine investigation, not a seeded replay — is now investigation `7d9b7560e66d43beaeb0bc0062ca3cdb`, generated 2026-12-10T18:28:00Z (live build `ac86f39e`; 47.5 s, 68 CoinGecko calls). It carries the fields the retired record predates: 18 risk facts (§10), 4 next steps (§9), 5 disagreements (§11), 9/9 resolved citations, a complete first-24h window (16,910 trades / $903,181.48), 27 pools with 1 measured, holder census 2,858, and an identified creator. The 3 Dec 2026 record `aa440eb7c9ec487884b20011717af3f9` is retired as the demo and retained for audit history — in Postgres, and as the frozen file `evidence/judge/job-fixture-aa440eb7-2026-12-03.json`. Figures below that name a 3 Dec date stay true as 3 Dec history.

**Track:** AI Agents — CoinGecko × Superteam Long Tail hackathon.

**Status (6 Dec 2026):** Stage 1 investigation engine shipped and live-verified;
workstreams WS1–WS6 all merged to `main` (see "What was built"), the WS7
gaps (46, 52, 65) and frontend audit fixes are merged too, G55 (shared
monitoring worker + unified identity) is **merged** (`8d8085a`) and
deployed, the AI-layer Stage 2 + autonomous-agent gaps are merged
(`316ed92`), and the D-A4 mint-less-follow-up fix (`9653283`), the D-A6
"What about X" guard (`a59559d`), the Groq 413 prompt-budget fix
(`22c1b44`) and the live-test-subset-isolation cleanup merge (`8554a5b`)
are all on `main`. The proper frontend rework is merged (`600d688`,
6 Dec 2026) and deployed, and the Precision spec rework is merged
(`d0cde4a`) and deployed — the deployed app serves the current
frontend.

**Since 6 Dec 2026 (on `main` as of `8ade577b`, 10 Dec 2026):**
landing polish and its caveats fix; deterministic fast-path for forced
planner steps (panel lag); market-overview data-path fix; P0
web-to-agent entry; evaluator P0 fix; pump.fun create/create_v2
decoder; transfer trace; owner scan (DAS census + vault-owner scan);
holder census via Helius DAS; census-cache DEFECT-1 fix; deployer /
creator fact; budget-await exclusion; GeckoTerminal hourly OHLCV for
PumpSwap pools; combined 10-branch frontend merge (`5310da3`):
design rules, history timestamps, landing hero proof, at-a-glance
strip, plan panel, follow-up latency, replanning, submission README,
judge path, executability tiers; insight mount-wiring and CoinGecko
badge (`c803f87`): freshness labels, source disagreement §H, time
dimension, “Powered by CoinGecko” badge; lanes 2 + 5 (`0dc99a3`):
UNKNOWN-first-class panel, LLM number validator, raw-payload
citations; lane 8 + D-19A (`e9aeaf5`): underused-evidence §10 facts,
candidate discovery (75 candidates; no originality verdict); Groq error-detail logging (`b04ba62`); 584 retrieval fix — trace and summary carry the walk counts (`d5d1908`); panel-freeze fix (`b6bfdbc`): panel Stage line follows the live investigation status; plan-copy fix (`c608984`): Plan step wording no longer reads as a live running status. These
are merged on `main`; end-to-end live re-verification for this README
passed 5 PASS / 0 PARTIAL / 0 FAIL on `0dc99a3` and 4 PASS / 1 PARTIAL
/ 0 FAIL on `e9aeaf5` (9 Dec 2026; the single partial is the seeded
record predating §10, so it carries 0 facts), and 7 PASS / 0 PARTIAL
/ 0 FAIL on `e97e9be` (9 Dec 2026; static checks only); Groq error-detail logging (`b04ba62`) 2 PASS / 0 FAIL / 2 AWAITING at verify time (end-to-end capture since proven by natural 429s); 584 retrieval fix (`d5d1908`) 2 PASS / 0 FAIL / 3 OWED-on-budget, rows fix proven end to end in the re-run; panel-freeze fix (`b6bfdbc`) 7 PASS / 0 FAIL / 0 INCONCLUSIVE and plan-copy fix (`c608984`) 4/4 PASS (9 Dec 2026); Phase 2 readability (10 Dec 2026): R7 validator-guided retry on figure mismatches (`333cae9`); R4 liquidity-lock status + holder-census gap probe (`eb95285`); F3 LaunchLab follow-through (`1abfe34`); F4 investigation-to-task link + objective persistence (`2f34d16`); R2 visual relationship map + cross-investigation timeline (`eba04b3`); R5 conclusion-led presentation across Telegram, compare, monitoring, judge, settings, evidence (`8ade577`).

No safety score, no trading, no signal. Signal A is UNVALIDATED; the
experiment verdict is INCONCLUSIVE — see `docs/RESEARCH_STATUS.md`.

Market data in this product is powered by CoinGecko.
Powered by CoinGecko (https://www.coingecko.com).

## Screenshots

The four screens below are the submission set: first-open onboarding,
then the same JOB investigation read in Beginner and in Professional.
Captured 11 Dec 2026 from the live app (stored genuine records, shown from
storage — not live market data, no mockup figures). Market figures in these
screens are CoinGecko data as of each record's generation time; liquidity
figures are verified on-chain evidence. Powered by CoinGecko
(https://www.coingecko.com).

![Onboarding welcome — Tailproof types out what it does and its blind spots, with a skip option](docs/screenshots/onboarding-welcome.png)

*First open (1 of 2): the typing welcome — "I investigate Solana
tokens and show you the evidence I find. I also show my blind spots"
— with "Skip — take me straight in" always available.*

![Onboarding mode choice — Beginner recommended or Professional, same evidence either way](docs/screenshots/onboarding-mode-choice.png)

*First open (2 of 2): after asking your name (example name shown),
choose Beginner (recommended — plain words, gist first, blind spots
up front) or Professional (full detail first), then start the
six-step tour or skip it. Same evidence and figures either way.*

![JOB in Beginner mode — plain-words gist: cannot call JOB safe or risky yet, 1 of 27 pools measured, blind spots and next step](docs/screenshots/job-beginner.png)

*Beginner mode (default), JOB record `c5a03af8…04a50c` (11 Dec 2026):
"We cannot call JOB safe or risky yet" — 1 of 27 pools measured, the
blind spots named, and a concrete next step. No score, no safe/scam
tag.*

![JOB in Professional mode — same record, full assessment text, figures, coverage limits](docs/screenshots/job-professional.png)

*Professional mode, the same JOB record `c5a03af8…04a50c` and the
same Inconclusive conclusion: the full assessment, figures and
coverage limits behind the gist (27 pools discovered, 1 measured;
$131,859.82 EXACT in the measured pool; identity MEDIUM).*

### Further evidence screens (supplementary)


![JOB conclusion — Assessment: Inconclusive, 27 pools discovered, 1 measured, boundary liquidity $131,859.82 EXACT](docs/screenshots/job-conclusion.png)

*Demo JOB record `7d9b7560…ca3cdb` (10 Dec 2026): the conclusion states what
was measured, what was only identified, and why the evidence cannot support
a reliable overall assessment.*

![CASH conclusion — Assessment: High risk beside an INSUFFICIENT EVIDENCE liquidity verdict](docs/screenshots/cash-high-risk-insufficient-evidence.png)

*CASH record `dc5def94…868f8d`: a High risk assessment beside an
INSUFFICIENT EVIDENCE verdict, disclosed together — there is no verdict
gate that hides a material finding.*

![Interactive bubble map — wallet relationships, creator bubble selected](docs/screenshots/interactive-bubble-map.png)

*Interactive relationship / bubble map on the fresh JOB record
`c703e259…411b3a` (11 Dec 2026): pools, liquidity, market activity and
wallets, each marked Verified, Partial or Unknown; tap a bubble for its
evidence. No holder links are invented.*

Signed-in monitoring is proven live (11 Dec 2026, 18:09–18:11 WAT) but no
signed-in screenshot is included here: it cannot be captured without the
founder's credentials, and a signed-out gate screen would not prove it.

## Judge verification (60–90 seconds, zero keys)

A judge with no account, no API key and no env config can verify
Tailproof end to end from the README, two ways. Both were measured
live on 9 Dec 2026 against the deployed app (build `7faa1dd`).

**Live — run a fresh JOB investigation.** Open
https://accomplished-optimism-production-d09a7522.up.railway.app/judge
and press **"Run the live JOB investigation →"**. The button starts
a live JOB investigation through the same web-to-agent path as
pasting the mint on the home page, then hands over to the report
when it lands. Measured 9 Dec 2026: **28.9 s** from button to
completed report (investigation `bc9ef79c96604aa5ad8e7922b1fd603a`,
generated 2026-12-09T07:22:41Z; a second run the same morning took
~28 s). Later fresh runs took 97–196 s, so the 60–90 s target is a warm-run target only; a cold first run after a deploy can exceed it.

What the judge should see on the report — the classifications
table (Section A, Overview), no score, no safe/scam verdict, ever:

| Finding | Classification | Figure |
| --- | --- | --- |
| Boundary liquidity | VERIFIED | **$131,859.82 EXACT** (rules 2026-12-03.3) |
| Trading activity, first 24 hours, measured pool | OBSERVED | 16,910 trades / $903,181.48, window complete |
| Pool set | OBSERVED | **27 pools** discovered, 1 measured |
| Token identity (mint) | VERIFIED | confidence **MEDIUM** |
| Whether this mint is the original token or a copycat | UNKNOWN | no mint chronology or manifest attestation — earliest-pool chronology is not mint chronology |

The table above is the demo record's own figures (investigation
`7d9b7560e66d43beaeb0bc0062ca3cdb`, generated 2026-12-10T18:28:00Z):
the pool count grows as new pools appear (27 on the demo record vs
17 on the retired 3 Dec record), and first-24h trading is complete
(16,910 trades / $903,181.48) where the retired record was
page-capped at 999 trades / $53,796.66 PARTIAL. Boundary liquidity
is identical in both — $131,859.82 EXACT — because Route C
re-measures it deterministically from the same boundary transaction.
The evidence-sufficiency verdict on every report is the engine's own text: "Checks run
as described below; no risk conclusion is drawn." Separately, the
conclusion carries an evidence-governed assessment (Inconclusive, Caution
advised, Elevated risk, High risk, or No major risks identified within
the checks completed — PR #20); assessment and verdict answer different
questions and are shown together, e.g. CASH serves High risk beside
INSUFFICIENT EVIDENCE with no verdict gate. There is no safety score.

**Frozen replay — check the classifications with no network.**
Open
https://accomplished-optimism-production-d09a7522.up.railway.app/judge?demo=1
(or run `python scripts/judge.py fixture` from a repo checkout).
It replays the frozen demo JOB record (investigation
`7d9b7560e66d43beaeb0bc0062ca3cdb`, generated 2026-12-10T18:28:00Z)
through the same report page, with zero network calls — the data is
bundled with the page, so it renders with the backend stopped and
the providers unreachable. The page shows the fixture's sha256
(`bf5301a7e73a7f10d5fe0b89d0c3e4aed26086e4226fbcf01bc9bb17ca5d3bc5`);
the same record is served by `GET /api/judge/fixture` with its
provenance, and the frozen file lives at
`evidence/judge/job-fixture-7d9b7560.json`. The replay's
classifications table is the same five rows as the live run, with
the demo figures: boundary $131,859.82 EXACT, 16,910 trades /
$903,181.48 complete, 27 pools, identity MEDIUM, original/copycat
UNKNOWN (creator identified — see §10). The retired 3 Dec record's
frozen file is preserved at
`evidence/judge/job-fixture-aa440eb7-2026-12-03.json`.

**From the command line.** `python scripts/judge.py live` runs the
live path above and prints the elapsed time plus the
classifications table. `python scripts/judge.py fixture` prints the
same table from the frozen record with zero network calls.
`python scripts/build_job_fixture.py --check` verifies the frozen
fixture against a rebuild from the repo's own evidence.

## Two ways to read the same investigation

Most token checkers give you a tag — safe, scam, a score out of 100 —
and ask you to trust it. Tailproof does not do that. It shows what the
data actually proves, where the blind spots are, and what to check
next. The same investigation can be read two ways, product-wide:

**Beginner (default).** Plain words. The main gist first, in the first
few lines, so you get the point quickly. Then the blind spots — what
the data could not confirm — and a concrete next step. No jargon you
have to decode before you can act, and no detail hidden from you: the
full evidence is one toggle away.

**Professional.** The full record behind the same conclusion: the
evidence, the figures, the sources and timestamps, the calculations
and assumptions, and the coverage limits stated next to the numbers
they limit. Built for checking the work, not just reading it.

Three rules hold in both modes: (1) same conclusion — two readings of
one investigation, not two verdicts; (2) no score, no tag in either
mode; (3) blind spots stay visible — a limit is never smoothed over
to make the gist read cleaner.

> A first-time reader, in his own words: "Guy I really like wetin you
> dey try build here Plenty of these token checkers just dey throw
> fake safe or scam tags give people but you dey actually try show
> wetin the data really prove and where blind spots dey Buh make I no
> lie to you right now If you trim the talk drop simpler words and
> make the main gist stand out quick people go grab am sharp sharp"

That feedback is why Beginner is the default: trim the talk, simpler
words, main gist first — with the full evidence still there for anyone
who wants to check it.

## What it does

1. **Paste a mint.** One Solana token mint address is the whole starting point.
   No account, no wallet connection.
2. **Identity resolution.** CoinGecko resolves the token (name, symbol,
   decimals, pools). The mint address itself is VERIFIED as the token's
   identity; confidence that this mint is the *original* rather than a
   copycat caps at MEDIUM — originality is UNKNOWN beyond name/symbol
   and metadata-authority checks. The engine also reads on-chain mint
   facts (supply, decimals, mint/freeze authority) and identifies the
   creator (bounded earliest-signature walk, Helius RPC only).
3. **Pool discovery.** CoinGecko lists the token's pools; the engine keeps
   measured pools apart from pools that were only identified.
4. **Market data.** CoinGecko supplies trading activity for the first 24
   hours after pool creation — page-capped, so volume is a lower bound unless the window completes — the live JOB run completed it (16,910 trades / $903,181.48).
5. **On-chain evidence.** Independent Solana RPC evidence verifies boundary
   liquidity trade by trade (Route C). The two sources are kept apart: a
   CoinGecko figure is never presented as on-chain evidence, and cached data
   is never presented as live.
6. **Report.** Findings carry classifications (VERIFIED / OBSERVED / INFERRED /
   UNKNOWN), evidence references, and stated limits. The verdict is always
   "Checks run as described below; no risk conclusion is drawn."
7. **Ask the investigator.** Follow-up questions stay in the investigation's
   context; answers cite the stored report and say when the evidence is not
   stored. When a draft fails the number validator, the reply is the exact stored quotation instead of a natural-language answer — the validator is the final gate and the tripwire is never weakened to make a reply read better.

What it cannot answer is stated up front: full price history is
unavailable (hourly OHLCV covers the first 24 hours only — CoinGecko's
endpoint serves Raydium pools and returns empty for PumpSwap pools,
which are covered instead by the keyless GeckoTerminal fallback,
probe-verified 8 Dec 2026), and holder distribution and wallet
relationships are reported only as far as the lookups that ran — the
holder census and creator walk need a Helius RPC endpoint, and the
transfer trace covers only traced wallets. No picture of data that was
never retrieved is ever drawn.

## How CoinGecko API is used

CoinGecko is central to Tailproof, not an optional integration. It drives
token identity, pool discovery and market intelligence.

- **Endpoints used:** token (`/onchain/networks/solana/tokens/{mint}`),
  token pools (`/onchain/networks/solana/tokens/{mint}/pools`),
  pool (`/onchain/networks/solana/pools/{network}/{pool}`),
  trades range (`/onchain/networks/solana/pools/{pool}/trades/range`),
  hourly OHLCV (`/onchain/networks/solana/pools/{pool}/ohlcv/hour`).
- **Plan:** the CoinGecko `/key` endpoint reports plan **`"Other"`** —
  limits 500 requests/min, 500,000 calls/month (verified 2 Dec 2026,
  and the limits are corroborated by the live usage figures since).
  The plan **name is UNRECONCILED and remains open**: the user
  describes the key as Analyst, but no account evidence in the repo
  records "Analyst" as the plan name, and `/key` — the authoritative
  account evidence — reports `"Other"`. An earlier README revision
  (merge `cb4964c`) claimed the mismatch was closed on the basis that
  the claimed complimentary Analyst key is the same key already
  connected; that inference is **withdrawn** — sameness of the key
  does not establish the plan name, and which tier unlocks the gated
  endpoints (`top_holders`, `top_traders`, `liquidity_events`) is
  **UNKNOWN** and must be confirmed in writing before paying. See
  `docs/DATA_SOURCES.md` (6 Dec 2026 refresh).
- **Measured cost:** 16 calls per fresh investigation with checkpoints present (ABR and GROKTIMUS, 4 Dec 2026 — the earlier 15-call assumption was falsified by measurement). A cold first run after a deploy previously cost 178–236 calls, but checkpoint reuse across a redeploy is now proven in use: Investigation A (record `419643d23a6e4b0da72b9cbd3b9839e6`) ran on build `8ecf916`; the bubble-map landing redeployed production to `99ac75e`; and Investigation B (record `4e2ff424980e4913bd269e5252cdcae8`), the first JOB investigation on the new build, reproduced identical figures (16,910 trades, $903,181.48 complete, 172 pages) with 2 trades/range calls versus roughly 171 for a full refetch, so the checkpoint/aggregate survived the redeploy on the evidence volume and was reused — although why 2 trades/range calls recur every run is unexplained and disclosed. Criterion 10 is DONE on founder ruling (11 Dec 2026) on the combined persistence and failure-survival evidence, with one disclosed limit: the live CoinGecko-key-disabled production observation was not completed (first attempt inconclusive; the defect it exposed was root-caused, fixed in PR #40, independently verified and deployed, with monitor-worker recovery observed live). The key reported 16,232 used / 500,000 at the last observed read (live `/health`, 11 Dec 2026 ~18:50 WAT, deployed SHA `c253c2d`, usage status `cached`, observed_at 2026-12-11T17:50:26Z; the earlier 15,532 reading at ~10:24 WAT on `0251ec8` is superseded). Note: successive `/health` reads drift by +1 per read
  even with no investigation between them — the read itself is
  counted, and `/health` itself can refresh usage on its cache
  cadence — so small deltas between reads are not investigations.
  The 4 Dec figures (6,579 used at ~21:55 WAT; derived 6,595 never
  observed) are superseded by the 16,232 reading above.
  Unattributed usage since the 5,172 reading totals 1,383 calls (542 at
  the R4 decision + 841 more to the 6,555 reading on 4 Dec 2026); per
  founder decision R4 (FD-2026-12-04-04) they are treated as consumed
  but unexplained — they count against the monthly quota and must not
  be retrospectively attributed.
- **Budget control:** a circuit breaker refuses CoinGecko spend above 90% of
  the monthly quota and refuses when usage cannot be established; per-attempt
  accounting counts every call including retries, and `/key` usage is cached
  (60 s) so `/health` never spends a call by default.
- **Live verification (4 Dec 2026):** two fresh end-to-end investigations ran
  on the deployed app — ABR, boundary liquidity **$3,802,282.52 EXACT**;
  GROKTIMUS, boundary liquidity **$84,453.72 EXACT**. The worked example
  (JOB, 3 Dec 2026) measured boundary liquidity **$131,859.82 EXACT**,
  999 trades / **$53,796.66 PARTIAL** in its first 24 hours.
- **Freeze:** the former global freeze guard was removed (merged 5 Dec 2026,
  commit `d0475d3`) following the founder's 4 Dec 2026 decision — CoinGecko
  is never deliberately blocked, frozen or disabled by Tailproof. Live
  investigations ran on the deployed app on 4 Dec 2026; the breaker above
  remains the cost control.

Powered by CoinGecko (https://www.coingecko.com). CoinGecko-derived market
data is attributed wherever it is shown; Solana evidence is labelled as
independent on-chain evidence, never as CoinGecko data.

## How Solana is used

Solana provides the independent on-chain check on market data — it
complements CoinGecko, it does not replace it.

- **Route C measurement:** boundary liquidity is verified trade by trade with
  `getTransaction` per pool against public Solana RPC; the vault walk over
  (boundary, T] is complete and stated in the report.
- **RPC (Helius connector + public RPC):** `getBlock`, `getSignaturesForAddress`,
  `getTransaction` for enumeration and verification support; evidence links
  point at Solscan.
- **Capture:** a `logsSubscribe` filter records PumpSwap `create_pool` events.
  Raydium `initialize2` is not identifiable from logs — the filter is
  PumpSwap-only, and the asymmetry is stated wherever capture is described.
- **On-chain mint read:** the engine reads supply, decimals and
  mint/freeze authority from Solana RPC (`getAccountInfo`) on the
  normal path and in degraded mode. **Holder census:** a full holder
  census via Helius DAS `getTokenAccounts` runs when the RPC endpoint
  is a Helius host; otherwise no census runs and holder distribution
  is UNKNOWN. **Creator:** the bounded earliest-signature walk
  identifies the creator (Helius RPC only). **Transfer trace:**
  observed direct transfers for traced wallets only — wallet
  relationships beyond the trace are UNKNOWN.
- **Not available:** full price history (hourly OHLCV covers the first
  24 hours only: CoinGecko's endpoint serves Raydium pools and returns
  empty for PumpSwap pools, which are covered instead by the keyless
  GeckoTerminal fallback, probe-verified 8 Dec 2026). Identity
  confidence on originality stays at MEDIUM for exactly the reasons in
  "Limitations" above.

## Quick start

Backend (Python 3.12):

```sh
python3 -m venv .venv && . .venv/bin/activate
pip install -r backend/requirements.txt
pip install -e .
pip install pytest   # not in requirements.txt; the test run below needs it
cp .env.example .env   # placeholders only in .env.example, no real keys; fill in COINGECKO_API_KEY in .env; never commit .env
python3 -m pytest -q --ignore=tests/integration/test_route_c_live.py --ignore=tests/integration/test_route_c_accuracy_live.py
```

The two excluded test files call the real CoinGecko API and spend quota;
they are excluded from routine runs and need an explicit live run.

```sh
uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Frontend (Node 24, in `web/`):

```sh
npm ci
API_INTERNAL_URL=http://127.0.0.1:8000 npm run build
API_INTERNAL_URL=http://127.0.0.1:8000 npm run start
```

`API_INTERNAL_URL` is needed at build time as well as runtime — the build
bakes the `/api/*` rewrite destinations from it. With no backend running,
the frontend serves the frozen demo replay only.

## Deployment

Railway: API service `tailproof` (FastAPI, `backend/Dockerfile`), Web
(Next.js), Postgres. Environment variables come from `.env.example`; in
production `DATABASE_URL` is mandatory — the app fails startup rather than
silently falling back to an in-memory store (D-30 guard). No `railway.json`
by design. See `docs/ARCHITECTURE_DEPLOYMENT_UI_BRIEF.md`.

### Health check

`GET /health` (proxied at `/api/health` on the web app) reports `status`,
`version`, `coingecko`, `store`, `database`, `queue`, `public_api` and
`monitoring`. By default it never spends a CoinGecko call: usage comes
from the 60 s cache or the persisted last-known snapshot, labelled
"snapshot" or "stale" — a live `/key` read happens only with
`TAILPROOF_HEALTH_LIVE_USAGE=1`.

Deployment identification (WS7 gap 65, spec §17 ID 65) is implemented
(commit `927cddd`), independently verified, and merged 5 Dec 2026
(merge `494fe03`). It adds an
additive `deployment` key to `/health`: the exact deployed commit SHA,
resolved `RAILWAY_GIT_COMMIT_SHA` → `TAILPROOF_DEPLOY_SHA` override →
build-time `backend/VERSION` → local git HEAD → honest `"unknown"`,
plus branch, environment, Railway environment/service/deployment ids,
and behaviour flags — names and booleans only, no secrets. All existing
health fields are unchanged. Two limits: the Dockerfile build-time step
was read-verified only (no Docker binary locally), and the live check —
deployed `deployment.commit_sha` against the Railway deploy log — is
still outstanding; it needs a fresh authorised `/health` hit.

## Architecture and agent autonomy

Next.js frontend (`web/`) over a FastAPI backend (`backend/`) and a
stdlib-only deterministic engine (`src/tailproof/`), on Railway with
Postgres and a write-once evidence volume. CoinGecko supplies market
intelligence; Solana RPC supplies the independent on-chain check; the
two are never blended into one figure. Investigations run as durable
tasks (queue, leases, checkpoints, recovery, idempotency) planned by
a deterministic planner, or by an LLM planner when Groq is configured
with deterministic fallback. The agent decides what to investigate
next and which registered tools to call; deterministic systems retain
authority over every factual claim and over what Tailproof is
permitted to conclude, and the number validator blocks any generated
figure that does not match a stored fact. Detail:
`docs/ARCHITECTURE.md`, `docs/AGENT_ARCHITECTURE.md`,
`docs/AI_INVESTIGATOR.md`.

## The AI investigator

The investigator interprets the objective, invokes registered tools, and presents the evidence the deterministic engine measured. The deterministic engine owns every factual claim; the number validator blocks any figure the LLM generates that does not match a stored fact, and the reply then falls back to the exact stored quotation. LLM planning (`LLMPlanner`) is wired but has not yet been observed producing a valid plan live.

- Provider: **Groq**, model `openai/gpt-oss-120b` (free tier, 8,000 TPM).
  **Eight** registered server-side tools (`investigate_token`,
  `await_investigation`, `get_market_overview`,
  `get_liquidity_observations`, `compare_tokens`, `get_evidence`,
  `get_risk_findings`, `analyse_volume_liquidity_relationship`); a
  two-round tool loop; a deterministic fallback when no provider is
  configured or the provider fails, clearly labelled as such. The
  autonomous loop runs investigations as durable WS1 tasks through the
  WS2 runtime (deterministic planner, or `LLMPlanner` when Groq is
  configured — live `/health` reports `llm_provider: groq`, but no live
  run has ever observed `LLMPlanner` producing a valid plan).
- **Gemini is stopped** by founder decision (4 Dec 2026) after five
  consecutive deployed failures — no Gemini calls are made while the stop
  stands, even when a Gemini key is set.
- Live turns verified on the deployed app (4 Dec 2026): Groq tool calls with
  evidence references, follow-up context retained across turns. Re-proven
  6 Dec 2026: acceptance run 3 (17 real retrieval tool calls across
  follow-ups, zero new CoinGecko calls) and the Groq re-proof (provider
  `groq`, fallback `false`, 4.13 s, quoting the exact boundary-liquidity
  figure). Groq 413s are fixed by prompt budgeting (merged `22c1b44`);
  `too_large_hits: 0` since. Groq 429 rate-limiting persists
  (`rate_limit_hits` 3→4 during integration verification) — a provider
  constraint at $0, not a defect. Full detail: `docs/AI_INVESTIGATOR.md`
  and `docs/AGENT_ARCHITECTURE.md`.

## Telegram

Telegram bot **@tailproof_bot** (id 9206581769, polling only, no webhook).
`/start` and `/help` answered live (5 Dec 2026 ~23:53 WAT); investigate
from chat with the same shared engine; completed results are published with
attribution. Per-user, per-group and per-channel rate limits sit on top of the
global budget gate. The worker is a separate Railway service (`python -m
backend.telegram.worker`) — the only worker service on the founder's
Railway — and makes no CoinGecko or LLM calls itself (thin client over
the FastAPI backend). Handler simulation: 40/40 tests pass. **Done live:**
`/investigate` ran 6 Dec 2026 22:47 WAT (investigation
`a06b6fdde532497692d57874dbda652d`, JOB mint). **Not yet
done live:** the `/link` round-trip
has never run (code must be issued for the real tenant, then the founder
sends `/link <code>` in a private chat); D1 — fix merged (durable update-id claim); live re-verification on the current build is owed if the submission claims it. D6 — `/setcommands` still owed (menu state as of 6 Dec: start, help, investigate, compare, evidence). `TAILPROOF_LINK_SECRET`
is set on both the Worker and API services (6 Dec ~02:11 WAT). Full detail:
`docs/TELEGRAM_DEPLOYMENT.md`.

## Evidence and classifications

- Findings: **VERIFIED** (required verification process) / **OBSERVED**
  (directly returned or recorded, no implied verification) / **INFERRED**
  (reasoned conclusion from available observations) / **UNKNOWN**
  (insufficient or unavailable evidence). An inference is never presented as a
  verified observation; UNKNOWN is never converted into a negative finding.
- Measurements: **EXACT** / **PARTIAL** / **UNAVAILABLE**. Missing data is
  shown as unknown, never zero. Coverage beyond the cap is unknown, not zero.
- Every finding carries its evidence: transaction signatures, pool addresses,
  and stored files with sha256 hashes. If a hash doesn't match, the evidence
  doesn't support the finding.

## Limitations — read before judging

- **Pool coverage is partial.** Only D-19-eligible pools are measured
  on-chain (Route C scope: Raydium AMM V4 / PumpSwap SOL-quote). JOB, live run 7 Dec 2026: 26 pools discovered, 1 measured (the boundary pool); the other 25 were rejected by the D-19 eligibility gate before measurement and are identified only. The 3 Dec 2026 JOB check measured 1 of 17 pools discovered then. Executable liquidity (PR #35) is landed and live-verified on stored records only: coverage 1 of 27 pools, token-wide liquidity UNKNOWN, aggregation gate not passed, and real-record (fresh-investigation) validation not yet achieved.
- **Identity is MEDIUM on originality.** The mint is the token
  (VERIFIED); whether it is the original rather than a copycat is
  UNKNOWN beyond name/symbol and metadata-authority checks. LaunchLab: Not applicable — launched on Pump.fun.
- **No safety score, no safe/scam verdict.** The verdict is always
  "Checks run as described below; no risk conclusion is drawn."
  Signal A is UNVALIDATED and its experiment verdict is INCONCLUSIVE.
- **Live verification of the newest merges.** The merges listed
  under "Since 6 Dec 2026" above are on `main` at `8ade577b`, and
  PRs #18–#52 have since landed on top of it (current build
  `55ce569` in the header above; live `/health` ok at that SHA,
  11 Dec 2026 ~23:57 WAT, and signed-in monitoring proven live
  18:09–18:11 WAT the same day); full end-to-end live
  re-verification of that newest build is not claimed here —
  end-to-end live re-verification for this README passed 5 PASS /
  0 PARTIAL / 0 FAIL on `0dc99a3` and 4 PASS / 1 PARTIAL / 0 FAIL on
  `e9aeaf5` (9 Dec 2026; the single partial is the seeded record
  predating §10), and 7 PASS / 0 PARTIAL / 0 FAIL on `e97e9be`
  (9 Dec 2026; static checks only); Groq error-detail logging (`b04ba62`) 2 PASS / 0 FAIL / 2 AWAITING at verify time (end-to-end capture since proven by natural 429s); 584 retrieval fix (`d5d1908`) 2 PASS / 0 FAIL / 3 OWED-on-budget, rows fix proven end to end in the re-run; panel-freeze fix (`b6bfdbc`) 7 PASS / 0 FAIL / 0 INCONCLUSIVE and plan-copy fix (`c608984`) 4/4 PASS (9 Dec 2026); Phase 2 readability lanes R7, R4, F3, F4, R2, R5 merged and live on `8ade577b` (R5 deployment `2922464c` live-verified).

## Verification status

- **Backend suite (6 Dec 2026, merged `main` `8554a5b`):** standard run (live files excluded) 1,659 passed,
  15 skipped, 0 failures; live-Postgres run (scratch
  database, local PostgreSQL 16) 1,673 passed, 1 skipped,
  0 failures. Zero live CoinGecko calls in either run — the two
  live files `tests/integration/test_route_c_live.py` and
  `test_route_c_accuracy_live.py` are always excluded from routine runs.
- **Backend suite (9 Dec 2026, `main` `d5d1908`, this README):**
  standard run (live files excluded) 2,540 passed, 19 skipped,
  0 failed, in 176.01 s. The known pre-existing websocket-proxy test
  (`tests/unit/test_websocket_capture.py::test_connect_via_proxy_issues_connect_and_tunnels`)
  passed in this run; it remains a documented flake — reproduced
  identically on base in prior lanes, and its failure mechanism (fake
  proxy `200` plus origin bytes in one TCP segment) was diagnosed at
  `e9aeaf5`. Zero live
  CoinGecko calls in this run. No live-Postgres run was done at
  `d5d1908` for this README. Frontend: `tsc` / `eslint` / `next build` clean on
  `d5d1908` (18/18 pages incl `/judge` and the evidence-viewer route);
  frontend unit tests were not run in that lane's gate (smoke check
  only: `tsc` / `eslint` / `next build`).
  The proper frontend is merged (`600d688`) and deployed, and the
  Precision spec rework is merged (`d0cde4a`) and deployed — the
  deployed app serves the current frontend.
- **Live verification (6 Dec 2026, acceptance run 3, deployed SHA
  `9653283`):** a fresh end-to-end investigation ran on the deployed
  app — ABR, boundary liquidity **$3,802,282.52 EXACT**, completed in
  7.5 s on 16 live CoinGecko calls, on the correct mint
  `R9Gr9oUoJYPSoudnAgWDQX1HY3Cbv3LQujToNE6pump`; full 9-section
  report, 2 VERIFIED / 1 OBSERVED / 1 UNKNOWN / 0 INFERRED. The
  deployed app has since moved to `8554a5b` (tests-only delta from
  `22c1b44`, so the investigation surface is unchanged). The Groq
  follow-up path was re-proven live the same day (provider `groq`,
  fallback `false`, 1 real retrieval tool call, 4.13 s, zero new
  CoinGecko calls, quoting the exact figure
  $3,802,282.516205977). Earlier live runs (4 Dec 2026): ABR and
  GROKTIMUS investigations completed end to end on the deployed app;
  breaker verified live; Groq-through-app verified live; restart
  persistence verified (all records survive an API restart). Evidence payloads persist across redeploys via the Railway volume (proven 9/9 after two redeploys, 9 Dec 2026), and checkpoint reuse across a redeploy is now proven in use: Investigation A (record `419643d23a6e4b0da72b9cbd3b9839e6`) ran on build `8ecf916`; the bubble-map landing redeployed production to `99ac75e`; and Investigation B (record `4e2ff424980e4913bd269e5252cdcae8`), the first JOB investigation on the new build, reproduced identical figures (16,910 trades, $903,181.48 complete, 172 pages) with 2 trades/range calls versus roughly 171 for a full refetch, so the checkpoint/aggregate survived the redeploy on the evidence volume and was reused — although why 2 trades/range calls recur every run is unexplained and disclosed. Criterion 10 is DONE on founder ruling (11 Dec 2026) on the combined persistence and failure-survival evidence, with one disclosed limit: the live CoinGecko-key-disabled production observation was not completed (first attempt inconclusive; the defect it exposed was root-caused, fixed in PR #40, independently verified and deployed, with monitor-worker recovery observed live).
- **Not yet verified:** live persistence failure-injection (code-verified
  only); the D-A6 live re-proof ("What about BONK" guard — zero CoinGecko
  calls, dispatch only); a replan/continuation for a closable gap (never
  demonstrated);
  LLMPlanner producing a valid plan live (wired to Groq in production,
  never observed). The CoinGecko identity-artifact gap is CLOSED: WS3 (merged
  5 Dec 2026, `596040c`) stores the CoinGecko token→pools response as an
  evidence artifact, so the identity finding now carries evidence refs.
  Known open items: D-INT-2 (async turns shipped and deployed; live re-proof on the current build owed), D-INT-3 (deterministic fallback dumps the generic
  report for out-of-scope questions), D-INT-4 (live Groq turn records
  `tool_calls: []` while citing tool facts), M-10 residual (backend creates a session on a bare
  availability probe). The monitor worker is deployed and running
  (live `/health` 7 Dec ~10:07 WAT: `worker.status: healthy`,
  `tick_count: 859` — on 6 Dec ~15:00 WAT it was not yet deployed:
  `worker.status: "unknown"`, `tick_count: 0`); the Telegram worker
  IS deployed as a separate Railway service; live `/investigate`
  ran 6 Dec 22:47 WAT; the `/link` round-trip has still never run
  (see "Telegram" below).

## What was built from 1 Dec onwards

The repository was created 2 Dec 2026 (first commit `32eb61e`); 289 commits
to 6 Dec 2026 (HEAD `8554a5b`). Research predating 1 Dec 2026 lives frozen in `research/`
(imported with provenance in `research/PROVENANCE.md`) — it is not December
product work.

- **3 Dec 2026:** Stage 1 investigation engine (mint → identity → pools →
  market data → on-chain evidence → report); P0 web application (Next.js +
  FastAPI + Railway); CoinGecko client with budget accounting and breaker;
  Route C measurement, verified on five pools; 15-pool validation.
- **4 Dec 2026:** AI investigator (Groq, including the D7 per-investigation
  transcript restore, merged `10c306c`); Telegram worker and channel
  publishing; safety breaker reconciliation; backend-integration package
  (evidence references, structured findings, on-chain locators, accounting
  enforcement); PR #3 frontend — evidence integrity, Understand/Verify
  modes, four-stage walkthrough, fixed worked-example links; autonomous-agent
  current-state mapping (WS0); bounded live verification (ABR, GROKTIMUS);
  identity-strip removal.
- **5 Dec 2026:** WS1 durable task foundation merged (objective/task model,
  13-state machine, durable queue, atomic claiming, leases, checkpoints,
  recovery, idempotency; suite green, 1,184 passed on the standard run —
  no live-Postgres run was done at WS1 merge (still owed then; the first
  green live run came at WS2, 1,256 passed); WS4 provider resilience merged (freeze guard removed
  — CoinGecko is never deliberately blocked, frozen or disabled; usage-cache
  seeding from a persisted snapshot; Solana mint-facts continuation on
  pool-discovery failure; "Powered by CoinGecko" attribution in stored
  reports; stale freeze banner corrected); WS2 autonomous runtime merged
  (deterministic planner + Groq LLM planner with deterministic fallback,
  policy validation, tool-call/time/retry budgets, evaluator, crash-resume;
  full flow completes in 5 tool calls; suite green, 1,251 passed, 1,256 with
  the live-Postgres flag; POST /api/assistant not yet rewired — WS6 seam);
  WS3 evidence and memory continuity merged (deterministic
  VERIFIED/OBSERVED/INFERRED/UNKNOWN report-level classification;
  CoinGecko token→pools response stored as an evidence artifact, closing
  the identity-finding evidence gap; cross-investigation memory continuity
  with token profiles and append-only history; "continue" resolves with
  zero additional tool calls; C18–C25 all passing; suite green, 1,314
  passed, 1,321 with the live-Postgres flag); WS5 autonomous monitoring merged
  (subscriptions with deterministic baselines, scheduled observations,
  deterministic threshold detection, dedup + 1-hour cooldown, follow-up
  tasks, notifications; E34–E45 all passing; suite green, 1,365 passed,
  1,374 with the live-Postgres flag; no worker loop wired in production
  yet; live liquidity movement not observable — separate future
  workstream); WS6 interface integration merged (assistant rewired
  through durable tasks, WS3 classification surfaced on web/Telegram/
  public API, authenticated tenant-isolated public API + MCP with the
  surface disabled by default, Telegram /monitor, /watch, /alerts;
  G56–G60 passing; suite green, 1,427 passed, 1,439 with the
  live-Postgres flag). G55 (shared monitoring worker + unified
  web/Telegram identity) merged 6 Dec 2026 (`8d8085a`, parents
  `75509dd` + `9be20c3`) and deployed — see "6 Dec 2026" below; the
  "G55 explicitly PARTIAL" wording in earlier revisions of this file
  is superseded.
  WS7 gaps 46 (degraded-mode investigations on Solana evidence when
  CoinGecko is blocked), 52 (per-request CoinGecko accounting) and 65
  (deployment version on `/health`) merged, all PASS (merges `b64236d`,
  `48470ac`, `494fe03`); frontend audit fixes merged (360px
  mobile-overflow fix, task-detail crash fix; merge `4b56f73`).
  Suite on merged `main`: 1,515 passed standard, 1,527 with the
  live-Postgres flag (at `cb4964c`; 1,659 / 1,673 at `8554a5b` — see
  "Verification status").

- **6 Dec 2026:** G55 merged (`8d8085a`) and deployed — one shared
  monitoring worker (`python -m backend.monitor_worker`, G55-A) and
  unified web/Telegram identity over Auth0 (G55-B); OIDC trailing-slash
  issuer fix (F4) merged; O2 live re-run PASSED (browser login,
  callback fail-closed, `/api/auth/me` anonymous). Full web login is
  still BLOCKED (F3 — no OIDC client secret on the deployed backend;
  founder-held). AI-layer Stage 2 + autonomous-agent gaps G1–G6 merged
  (`316ed92`); WS7 worker/scheduler health reporting merged
  (`165908a`); D-A4 mint-less-follow-up fix merged (`9653283`);
  A–M acceptance defects D-A1/D-A3 merged (`55254be`); D-A6 "What about
  X" guard merged (`a59559d`); Groq 413 prompt-budget fix merged
  (`22c1b44`); live-test-subset-isolation cleanup merge (`8554a5b`).
  Acceptance run 3 (6 Dec ~09:31 WAT) proved the autonomous loop end
  to end on the deployed app (see "Live verification" above); the Groq
  follow-up path was re-proven live the same day. Frontend integration
  closure (6 Dec ~13:31 WAT): the proper frontend
  (`feat/proper-frontend`, `979eafa`) correctly consumes the proof
  backend for every exercisable capability — 13 of 14 mismatches fixed
  and independently verified, proxy-timeout defect D-INT-1 fixed and
  proven in production mode — but the branch is NOT merged, NOT
  deployed, NOT pushed, and acceptance is NOT YET granted (live-browser
  check, M-01 product decision, F3, gated tasks/subscriptions lifecycle,
  D-INT-2/3/4, M-13 docs, and a real investigation through the frontend
  build are all still outstanding).

- **7 Dec 2026:** Public API enabled on the deployment (founder approval; `TAILPROOF_PUBLIC_API_ENABLED=1`, `TAILPROOF_API_KEYS` set; live `/health`: `public_api_enabled: true`, `keys_configured: 1`, `oidc_configured: true`, deployed SHA `409caf8`). Full web login deployed (F3 closed — OIDC client secret set and proven; sign-in verified live twice). Monitor worker deployed and running (live `/health`: `worker.status: healthy`, `tick_count: 502`); live subscription observation proven (baseline + worker-run, 7 Dec). External-key PAPI tests PASS (invalid key 401; full task/subscription lifecycle). Telegram `/investigate` run live (6 Dec 22:47 WAT). Proper frontend merged (`600d688`) and deployed, spec rework also merged (`d0cde4a`) and deployed; the deployed app serves the current frontend. A real investigation through the frontend build ran live 6 Dec 2026 (JOB, investigation `af7b9525fb434d489f5137c180ee1427`). Settings copy corrected (sign-in/session storage; the "no account" wording is superseded).

- **8–11 Dec 2026:** readability lanes (conclusion-led presentation,
  relationship map, validator-guided retry, LaunchLab follow-through);
  R1 evidence-governed risk-conclusion model (PR #20) with serve-time
  re-derivation (PR #24) and conclusion revision on new evidence (R6,
  PR #30, fired live 11 Dec); demo-record pointer swap to the genuine
  10 Dec JOB investigation `7d9b7560…` (PR #18); Ko-Rema price
  verification (PR #34 — §11 rendered on a fresh record with a genuine
  material disagreement, residual about +119.82 bps) and executable
  liquidity (PR #35 — coverage 1 of 27 pools, token-wide UNKNOWN behind
  the 80% aggregation gate); adversarial investigation (PR #38 —
  deterministic challenges to its own conclusion, a genuine
  did_not_survive on the fresh record; survival never means safe);
  manipulation-cost report (PR #39 — measured pool only, coverage
  1 of 27, token-wide cost UNKNOWN; low cost is economic vulnerability,
  not proof manipulation occurred); vault-concentration ruling
  (PR #41 — labelled pool vaults excluded from the top-10 figure,
  still labelled and visible) and serve-text correction (PR #43);
  interactive Bubblemaps-style bubble clusters (PR #42); monitoring
  signed-in fixes (PRs #45–#46, proven live 11 Dec 18:09–18:11 WAT).
  R1 validation: rows 1, 2 and 5 exercised on genuine fresh
  investigations (row 2 twice, both Elevated risk); rows 3, 4, 6 and 7
  remain unvalidated, disclosed in "What's next" below. Acceptance:
  11 DONE / 3 PARTIAL (criteria 9, 11, 14) / 0 NOT DONE, 11 Dec 2026.
  Plain-language Beginner gist with Beginner/Professional toggle
  (PR #50), Beginner/Professional presentation mode product-wide
  (PR #51), and first-open onboarding — typing welcome, name, mode
  choice, six-step guided tour (PR #52, merged `55ce569` and live
  11 Dec 2026) — all built in the same 1–11 Dec window.

## In progress — not yet shipped

The following work is not in the deployed app and is not described
as shipped anywhere above.

- **G55 — shared monitoring worker + unified identity: MERGED and
  DEPLOYED (`8d8085a`, 6 Dec 2026).** The shared monitoring worker
  (G55-A, `python -m backend.monitor_worker`) and unified web/Telegram
  identity (G55-B, Auth0 tenant `tailproof.eu.auth0.com`, EU) are on
  `main` and deployed. The O2 live re-run PASSED 6 Dec ~01:10 WAT
  (browser login, callback fail-closed, `/api/auth/me` anonymous).
  What is still outstanding: the `/link` round-trip has never run (O3).
  Resolved since: the monitor worker process is deployed and running
  (live `/health` 7 Dec: `worker.status: healthy`, `tick_count: 502`);
  full web login is deployed (F3 closed 6 Dec — OIDC client secret set
  and proven; sign-in verified live twice).
- **WS7 evaluation and production verification:** gaps 46, 52 and 65 are
  merged and PASS (see "What was built"). The public API
  and MCP stayed closed until the authentication mechanism, tenant
  boundaries and authorisation tests were implemented and verified
  (founder decision 6, 4 Dec 2026). That condition is now met: the
  public API is enabled on the deployment (live `/health` 7 Dec:
  `public_api_enabled: true`, `keys_configured: 1`, `oidc_configured:
  true`); the tasks/subscriptions lifecycle is proven live
  (external-key PAPI tests PASS, 7 Dec). MCP is not exposed.
- **Backend items formerly listed as open — RESOLVED (implemented and
  deployed, master-closure merge `5ca9541`, 6 Dec 2026):** D-INT-3
  (fallback generic dump for out-of-scope questions), D-INT-4
  (`tool_calls: []` recording gap), D-V-1/D-V-2, D-WS5V-1/D-WS5V-2,
  the step-B mistargeted call, and populating `solana_mint` in the
  report record. M-10 residual (session created on a bare probe):
  backend in `5ca9541`; the frontend one-liner merged separately as
  `921d1c8` (6 Dec 2026). `solana_pools` is populated on the normal path by the GeckoTerminal
  cross-check (Route 3, 7 Dec 2026 — each entry `source:
  "geckoterminal"`, no vault fields); in degraded mode it still
  carries RPC-discovered pool facts. **Decided 6 Dec ~16:32 WAT:** M-01
  ("Explain the differences" — build the both-reports seam; implementation per C1). D-INT-2 async turns shipped and deployed (`5ca9541`); live re-proof on the current build owed. **Open, needs a founder action:**
  Telegram D6 (`/setcommands` still owed; menu state as of 6 Dec: start, help, investigate, compare, evidence), the `/link` round-trip, deliberate step-M provider-failure induction, the demo video (after acceptance). D1 (double-reply on `/start`) is fixed and merged; live re-verification on the current build is owed if the submission claims it. **Resolved 6–7 Dec:** public-API enablement (enabled
  on the deployment, 7 Dec), monitor-worker deployment (deployed and
  running, 6 Dec), F3 client secret (set and proven, closed 6 Dec),
  live `/investigate` (ran live 6 Dec 22:47 WAT).

## What's next

Tailproof already investigates what a token is, where it trades, and what the evidence does and does not support. The next work follows from a capability audit conducted on 10 December 2026, which examined what the investigation still cannot answer. Some of this work has since been implemented and verified; the remaining capabilities are not yet built.

- The approved risk-conclusion model (R1) has landed. The methodology and implementation passed independent verification, and the change has been merged, deployed and live-verified (PR #20, with serve-time re-derivation of pre-R1 stored conclusions in PR #24; V4 fully re-passed on 11 Dec 2026). It enables Tailproof to draw an evidence-governed assessment — Inconclusive, Caution advised, Elevated risk, High risk, or No major risks identified within the checks completed — with the direction of the evidence shown separately. There is no safety score. The assessment must not be confused with the investigation's existing evidence-sufficiency verdict.
  - Validation limits, kept visible: decision rows 1, 2 and 5 have been exercised on genuine fresh investigations (row 2 twice, 11 Dec 2026, both Elevated risk as the table prescribes). Rows 3, 4, 6 and 7 remain unvalidated: row 3's candidates timed out, row 4 requires reassuring checks to be absent while a Significant finding completes, row 6 still cannot pass while the deployer's share is unknown and pool coverage is 1 of 27, and every completed Inconclusive record fell in row 5 rather than row 7. Five large/older tokens timed out at 600 s with no report during the validation exercise. That limitation is now addressed by heuristic budget scaling (PR #48, merged `cc587ad`, live 11 Dec 2026): shared pool-creation page budget, a soft time budget that scales stage budgets down for large tokens, tail reserves, and conditional partial-coverage disclosure — a heuristic, not a hard bound (transport retries can still overshoot). Live proof, 11 Dec 2026 ~20:34–20:37 WAT: mSOL, which previously timed out at 600 s with no report, completed in 187.2 s (investigation `67854da09c3c4f408bc0fa7e1ee406cd`, 36 CoinGecko calls) with partial coverage disclosed in the record — pool-creations budget reduced from 400 to 275 pages by the time budget, 289 pools discovered and 0 measured, assessment Elevated risk beside an INSUFFICIENT EVIDENCE verdict, confidence limited. One token proven; other large tokens are not thereby proven, and partial coverage on large tokens remains a disclosed limitation, not a hidden one. Labelled pool vaults are excluded from the top-10 concentration figure (founder ruling, 11 Dec 2026): a pool vault holds other people's liquidity, not supply under one holder's control; vaults stay labelled and visible in the census. CASH serves High risk beside INSUFFICIENT EVIDENCE; there is no verdict gate. FIGHT and QEPE serve Inconclusive (`not_established`, `limited`).

- Revising conclusions when evidence changes (R6) has landed (PR #30). A follow-up investigation that materially changes the evidence triggers reassessment and revision of the stored conclusion. Previous conclusions and their reasoning remain traceable; the current conclusion reflects the latest accepted evidence. It has fired live (11 Dec 2026: record `4e2ff424980e4913bd269e5252cdcae8` carries a `conclusion_revision` against `419643d23a6e4b0da72b9cbd3b9839e6`, the prior record is annotated superseded, and its stored conclusion is preserved).

- Executable Liquidity & Exit Intelligence has landed in part (PR #35): landed and live-verified on stored records, with coverage 1 of 27 pools, token-wide liquidity UNKNOWN, aggregation gate not passed, and real-record (fresh-investigation) validation not yet achieved. The exit evidence still covers one measured pool. The next capability will investigate what a sale could actually realise at realistic quantities across pools, how much can be sold before the price moves, and whether available liquidity supports the apparent valuation — comparing reported value against executable value.

- Market Manipulation & Resilience Intelligence has landed in part (PR #39): a manipulation-cost report section estimates the cost to move the measured pool's price by the approved 10% material threshold (5% scenario also shown), from Jupiter-tier interpolation and impact-adjusted residuals, with coverage stated before any figure. Coverage is 1 of 27 pools, token-wide cost is UNKNOWN behind the 80% aggregation gate, and a low estimated cost indicates economic vulnerability, not proof that manipulation has occurred.

- Adversarial Evidence Investigation has landed (PR #38): a deterministic pass tries to disprove the conclusion before serving — lock, concentration, price residuals, executable-depth coverage, source agreement, assessment versus material unknowns — and names every open challenge. Survival never means safe. Price verification (PR #34) has since rendered on a fresh record with a genuine material disagreement (residual about 120 bps), and the adversarial pass genuinely failed two challenges on that record.

Threading through all of this is evidence-governed autonomous investigation. The agent decides what to investigate next, but deterministic systems retain authority over what the evidence establishes and what Tailproof is permitted to conclude.

Acceptance status (11 Dec 2026): 11 DONE / 3 PARTIAL (criteria 9, 11, 14) / 0 NOT DONE against the founder's 14-point acceptance list. Criteria 9 and 11 remain PARTIAL with cross-tenant and external-key production tests disclosed as unrun (Railway free tier provides no API key; a second test account was skipped by founder decision). Criterion 14 remains PARTIAL pending independent fresh-reader verification.

## Demo video

Demo video (≤3 minutes, YouTube / Loom / X, viewable by anyone with the
link) — not yet recorded; the founder records it and adds the public link
here and in the submission. Deadline: 15 Dec 2026, 23:59 UTC (verified
Long Tail listing). Recording script with exact clicks, URLs and timing:
`web/DEMO_SCRIPT.md`. Screenshots are in "Screenshots" above (four-screen submission set plus supplementary evidence screens).

## Layout

- `docs/` — product, architecture, research status, data sources, decisions.
- `research/` — imported prior research (frozen, with provenance).
- `src/tailproof/` — providers (CoinGecko, Solana RPC), liquidity (Route C),
  identity, experiments, population, config. The engine is stdlib-only.
- `backend/` — FastAPI app, AI investigator, Telegram worker, circuit breaker.
- `web/` — Next.js frontend.
- `tests/` — unit (synthetic fixtures), integration (live-data verification).
- `scripts/` — runnable tools. `evidence/` — reports and manifests.

## Rules

- $0 budget: no purchases, subscriptions, paid datasets, new accounts.
- Frozen Signal A: R = trailing-24h volume / liquidity at creation+24h,
  flag R > 50. Never change the denominator, threshold or outcome. Signal A
  is UNVALIDATED; the experiment verdict is INCONCLUSIVE. Never present it
  as validated, and never build a safety score or a trade signal on it.
- Never interpret missing data as zero. Never present synthetic tests as
  historical validation. Never put credentials in code, commits or logs.
- Tailproof is separate from Scout (product). Do not touch Scout.

---

Powered by CoinGecko (https://www.coingecko.com). Solana data from independent
on-chain RPC (Helius / public Solana RPC).
