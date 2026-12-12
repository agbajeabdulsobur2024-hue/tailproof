# Tailproof — product detail

Moved from the README on 12 Dec 2026 so the README stays readable. Content preserved; dated figures keep their dates and builds.

## Screenshots

The four screens below are the submission set: first-open onboarding,
then the same JOB investigation read in Beginner and in Professional.
Captured 11 Dec 2026 from the live app (stored genuine records, shown from
storage — not live market data, no mockup figures). Market figures in these
screens are CoinGecko data as of each record's generation time; liquidity
figures are verified on-chain evidence. Powered by CoinGecko
(https://www.coingecko.com).

![Onboarding welcome — Tailproof types out what it does and its blind spots, with a skip option](screenshots/onboarding-welcome.png)

*First open (1 of 2): the typing welcome — "I investigate Solana
tokens and show you the evidence I find. I also show my blind spots"
— with "Skip — take me straight in" always available.*

![Onboarding mode choice — Beginner recommended or Professional, same evidence either way](screenshots/onboarding-mode-choice.png)

*First open (2 of 2): after asking your name (example name shown),
choose Beginner (recommended — plain words, gist first, blind spots
up front) or Professional (full detail first), then start the
six-step tour or skip it. Same evidence and figures either way.*

![JOB in Beginner mode — plain-words gist: cannot call JOB safe or risky yet, 1 of 27 pools measured, blind spots and next step](screenshots/job-beginner.png)

*Beginner mode (default), JOB record `c5a03af8…04a50c` (11 Dec 2026):
"We cannot call JOB safe or risky yet" — 1 of 27 pools measured, the
blind spots named, and a concrete next step. No score, no safe/scam
tag.*

![JOB in Professional mode — same record, full assessment text, figures, coverage limits](screenshots/job-professional.png)

*Professional mode, the same JOB record `c5a03af8…04a50c` and the
same Inconclusive conclusion: the full assessment, figures and
coverage limits behind the gist (27 pools discovered, 1 measured;
$131,859.82 EXACT in the measured pool; identity MEDIUM).*

### Further evidence screens (supplementary)


![JOB conclusion — Assessment: Inconclusive, 27 pools discovered, 1 measured, boundary liquidity $131,859.82 EXACT](screenshots/job-conclusion.png)

*Demo JOB record `7d9b7560…ca3cdb` (10 Dec 2026): the conclusion states what
was measured, what was only identified, and why the evidence cannot support
a reliable overall assessment.*

![CASH conclusion — Assessment: High risk beside an INSUFFICIENT EVIDENCE liquidity verdict](screenshots/cash-high-risk-insufficient-evidence.png)

*CASH record `dc5def94…868f8d`: a High risk assessment beside an
INSUFFICIENT EVIDENCE verdict, disclosed together — there is no verdict
gate that hides a material finding.*

![Interactive bubble map — wallet relationships, creator bubble selected](screenshots/interactive-bubble-map.png)

*Interactive relationship / bubble map on the fresh JOB record
`c703e259…411b3a` (11 Dec 2026): pools, liquidity, market activity and
wallets, each marked Verified, Partial or Unknown; tap a bubble for its
evidence. No holder links are invented.*

Signed-in monitoring is proven live (11 Dec 2026, 18:09–18:11 WAT) but no
signed-in screenshot is included here: it cannot be captured without the
founder's credentials, and a signed-out gate screen would not prove it.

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
  "Limitations" in VERIFICATION.md.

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

