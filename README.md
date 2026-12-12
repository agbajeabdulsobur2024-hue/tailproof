# Tailproof

**An autonomous Solana token investigation agent that shows its
evidence and its blind spots — no safety score, no fake "safe" or
"scam" tag.**

You ape because a tool showed $2M liquidity. You try to exit and the
real number is a fraction of that. That gap is where people get
trapped: tools add up pools they never measured and call it total
liquidity. Tailproof separates what was **measured** from what was
only **identified**, and refuses to conclude more than the evidence
allows.

- **Live app:** https://accomplished-optimism-production-d09a7522.up.railway.app
- **Judge path (no account, no key):** https://accomplished-optimism-production-d09a7522.up.railway.app/judge
- **Demo video (2:54):** https://www.youtube.com/watch?v=cK4C4aK0uEc
- **Build-in-public post:** https://x.com/TheWordWeaver_/status/2131680536275915179
- **Repo:** https://github.com/agbajeabdulsobur2024-hue/tailproof
- **API:** https://tailproof-production.up.railway.app (`/health`
  reports the deployed commit)
- **Telegram:** @tailproof_bot

Built for the CoinGecko × Superteam Long Tail hackathon, AI Agents
track. Market data is powered by CoinGecko.
Powered by CoinGecko (https://www.coingecko.com).

> Current build when this README was restructured (12 Dec 2026):
> `c171a4e` on `main` (PR #53). This restructure lands on top of it;
> `/health` always names the exact deployed commit.

## See it

First open, Tailproof introduces itself, asks your name, and lets you
choose Beginner (recommended) or Professional. Then the same
investigation reads two ways — plain gist first, or full detail.
Same evidence, same conclusion either way.

![Onboarding welcome — Tailproof types out what it does and its blind spots, with a skip option](docs/screenshots/onboarding-welcome.png)

*First open: the typing welcome, with "Skip — take me straight in"
always available.*

![Onboarding mode choice — Beginner recommended or Professional](docs/screenshots/onboarding-mode-choice.png)

*Choose Beginner (plain words, gist first) or Professional (full
detail first), then take the six-step tour or skip it.*

![JOB in Beginner mode — cannot call JOB safe or risky yet, 1 of 27 pools measured, blind spots and next step](docs/screenshots/job-beginner.png)

*Beginner (default): "We cannot call JOB safe or risky yet" — 1 of
27 pools measured, blind spots named, concrete next step.*

![JOB in Professional mode — same record, full figures and coverage limits](docs/screenshots/job-professional.png)

*Professional, same JOB record, same Inconclusive conclusion:
27 pools discovered, 1 measured; $131,859.82 EXACT in the measured
pool; identity MEDIUM.*

Screens captured 11 Dec 2026 from the live app, genuine stored
records shown from storage — not live market data, no mockup
figures. More screens (CASH High risk beside INSUFFICIENT EVIDENCE,
interactive bubble map): [docs/PRODUCT-DETAIL.md](docs/PRODUCT-DETAIL.md).

## What it does

1. **Paste a mint.** One Solana token address is the whole start.
   No account, no wallet connection.
2. **Investigate.** CoinGecko identifies the token and its pools;
   Solana RPC independently verifies liquidity, holders, creator
   and mint/freeze authority on-chain.
3. **Show the evidence.** Every finding is classified VERIFIED /
   OBSERVED / INFERRED / UNKNOWN, with its sources and limits next
   to the numbers they limit. Blind spots are named, never hidden.
4. **Argue with itself.** Before serving a conclusion, Tailproof
   attacks its own findings. When a challenge lands, the report
   says so. Survival never means safe.
5. **Keep watching.** Monitoring subscriptions re-check tokens on a
   schedule and alert you in the app and on Telegram when something
   crosses your threshold — with what changed and why it matters.
6. **Speak your level.** Beginner gets the gist in plain words;
   Professional gets every figure and source. The choice is
   product-wide and switchable any time. Neither mode hides danger.

A first-time reader put it plainly: other checkers "throw fake safe
or scam tags" while Tailproof shows "wetin the data really prove
and where blind spots dey" — and asked for simpler words and the
gist first. That feedback is why Beginner is the default.

## How CoinGecko API is used

CoinGecko is the foundational data layer, not decoration. Without
it there is no investigation. It drives:

- **Token identity** — `/onchain/networks/solana/tokens/{mint}`
- **Pool discovery** — `/onchain/networks/solana/tokens/{mint}/pools`
- **Pool detail** — `/onchain/networks/solana/pools/{network}/{pool}`
- **Trading activity** — `/onchain/networks/solana/pools/{pool}/trades/range`
- **Hourly OHLCV** — `/onchain/networks/solana/pools/{pool}/ohlcv/hour`

Every call is accounted per run, and a circuit breaker refuses
spend above 90% of the monthly quota. CoinGecko figures are
attributed wherever shown and never presented as on-chain evidence.
Plan, cost and budget detail: [docs/PRODUCT-DETAIL.md](docs/PRODUCT-DETAIL.md).

Powered by CoinGecko (https://www.coingecko.com).

## How Solana is used

Solana is the independent check on the market data:

- **Route C measurement** — boundary liquidity verified trade by
  trade with `getTransaction` against Solana RPC.
- **Mint facts** — supply, decimals, mint/freeze authority read
  on-chain with `getAccountInfo`.
- **Holder census and creator** — Helius DAS census and a bounded
  earliest-signature walk identify holders and the creator.
- **Capture** — a `logsSubscribe` filter records PumpSwap
  `create_pool` events (PumpSwap-only; the asymmetry is stated
  wherever capture is described).

Where on-chain measurement is incomplete, Tailproof says UNKNOWN
instead of estimating. Detail: [docs/PRODUCT-DETAIL.md](docs/PRODUCT-DETAIL.md).

## Run it

**Judge verification, 60–90 seconds, zero keys.** Open the
[judge path](https://accomplished-optimism-production-d09a7522.up.railway.app/judge)
and press "Run the live JOB investigation →", or replay the frozen
demo record with no network at
https://accomplished-optimism-production-d09a7522.up.railway.app/judge?demo=1
From a checkout: `python scripts/judge.py fixture` prints the same
classifications table offline. Full judge guide:
[docs/VERIFICATION.md](docs/VERIFICATION.md).

**Local setup.** Backend (Python 3.12):

```sh
python3 -m venv .venv && . .venv/bin/activate
pip install -r backend/requirements.txt
pip install -e .
pip install pytest
cp .env.example .env   # placeholders only, no real keys; add COINGECKO_API_KEY; never commit .env
python3 -m pytest -q --ignore=tests/integration/test_route_c_live.py --ignore=tests/integration/test_route_c_accuracy_live.py
uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

The two excluded test files call the real CoinGecko API and spend
quota; they need an explicit live run.

Frontend (Node 24, in `web/`):

```sh
npm ci
API_INTERNAL_URL=http://127.0.0.1:8000 npm run build
API_INTERNAL_URL=http://127.0.0.1:8000 npm run start
```

`API_INTERNAL_URL` is needed at build time and runtime. With no
backend running, the frontend serves the frozen demo replay only.
Deployment detail: [docs/ARCHITECTURE-DETAIL.md](docs/ARCHITECTURE-DETAIL.md).

## Limits — read before judging

- **Pool coverage is partial.** JOB: 27 pools discovered, 1
  measured. Token-wide liquidity and manipulation cost are UNKNOWN
  behind an 80% coverage gate — never estimated.
- **Validation is incomplete.** Risk-model rows 1, 2 and 5 were
  exercised on genuine fresh investigations (row 2 twice); rows
  3, 4, 6 and 7 are unvalidated, with reasons in
  [docs/BUILD-LOG.md](docs/BUILD-LOG.md).
- **Identity is MEDIUM.** The mint is verified; whether it is the
  original token or a copycat is UNKNOWN.
- **Acceptance is 11 DONE / 3 PARTIAL** (auth/ownership, API,
  independent verification), disclosed in
  [docs/BUILD-LOG.md](docs/BUILD-LOG.md).
- **No safety score, ever.** Signal A is UNVALIDATED; its
  experiment verdict is INCONCLUSIVE.

## What was built from 1 Dec onwards

The repo was created 2 Dec 2026; pre-1-Dec research is frozen in
`research/` with provenance and is not December product work.
Built during the hackathon: the investigation engine (CoinGecko
identity/pools/market data checked against Solana on-chain
evidence), the AI investigator with number validation, adversarial
self-challenge, executable-liquidity and manipulation-cost
reporting, monitoring with Telegram alerts, the interactive bubble
map, product-wide Beginner/Professional mode, and first-open
onboarding with a guided tour. Full dated build log:
[docs/BUILD-LOG.md](docs/BUILD-LOG.md).

## Go deeper

- [Product detail](docs/PRODUCT-DETAIL.md) — full screenshots,
  reading modes, CoinGecko/Solana detail, quick start.
- [Verification and limitations](docs/VERIFICATION.md) — judge
  guide, validation status, every disclosed limit.
- [Architecture detail](docs/ARCHITECTURE-DETAIL.md) — deployment,
  agent autonomy, AI investigator, Telegram, classifications, rules.
- [Build log](docs/BUILD-LOG.md) — what was built from 1 Dec
  onwards, in progress, what's next.

Understand what was found. See why it matters. Verify the evidence
yourself.
