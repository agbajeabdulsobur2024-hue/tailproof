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
- **Demo video (2:57):** https://www.youtube.com/watch?v=v-v_xagB9zI
- **Build-in-public post:** https://x.com/TheWordWeaver_/status/2131680536275915179
- **Repo:** https://github.com/agbajeabdulsobur2024-hue/tailproof
- **API:** https://tailproof-production.up.railway.app (`/health`
  reports the deployed commit)
- **Telegram:** @tailproof_bot

Built for the CoinGecko × Superteam Long Tail hackathon, AI Agents
track. Market data is powered by CoinGecko.
Powered by CoinGecko (https://www.coingecko.com).

> `/health` always names the exact deployed commit; compare it
> there rather than trusting a build line in this README.

## See it

First open, Tailproof introduces itself, optionally asks your name, and lets you
choose Beginner (recommended) or Professional. Then the same
investigation reads two ways — plain gist first, or full detail.
Same evidence, same conclusion either way.

![Onboarding welcome — Tailproof types out what it does and its blind spots, with a skip option](docs/screenshots/onboarding-welcome.png)

*First open: the typing welcome, with "Skip — take me straight in"
always available.*

<img src="docs/screenshots/autonomy-watch-specimen.png" width="380" alt="Autonomous watching recorded specimen — plain-words rule, strict preview confirmed before anything runs, baseline and skipped check logged">

*Autonomous watching, top of the recorded specimen on the judge path: plain-words rule, strict preview, check log. Recorded replay of stored 3 Dec JOB observations — not live data, no alert went out in the replay. Full fired/skipped/gap log, withheld claim and evidence receipt are on the judge path.*

![JOB in Beginner mode — cannot call JOB safe or risky yet, 1 of 27 pools measured, blind spots and next step](docs/screenshots/job-beginner.png)

*Beginner (default), stored 10 Dec 2026 JOB record: "We cannot call JOB safe or risky yet" — 1 of 27 pools found then was measured, blind spots named, concrete next step.*

![JOB in Professional mode — same record, full figures and coverage limits](docs/screenshots/job-professional.png)

*Professional, same stored 10 Dec 2026 JOB record, same
Inconclusive conclusion: 27 pools found then, 1 measured;
$131,859.82 in the measured pool; identity checked with medium
confidence. A fresh check can find more pools.*

Screens captured 11–13 Dec 2026 from the live app, genuine stored records — not live market data, no mockup figures. More screens (onboarding mode choice, CASH High risk, bubble map): [docs/PRODUCT-DETAIL.md](docs/PRODUCT-DETAIL.md).

## What it does

1. **Paste a mint.** One Solana token address is the whole start.
   Investigating needs no account or wallet connection. Creating
   your own watch rule and receiving alerts needs sign-in.
2. **Investigate.** CoinGecko identifies the token and its pools;
   Solana RPC independently verifies measured liquidity, creator
   and mint/freeze authority on-chain, and Helius DAS supplies the
   holder census. Jupiter Swap API exit quotes are stored as
   evidence where an exit-cost check runs; they are quotes, not
   trades, and Tailproof never executes them.
3. **Show the evidence.** Every finding is classified VERIFIED /
   OBSERVED / INFERRED / UNKNOWN, with its sources and limits next
   to the numbers they limit. Blind spots are named, never hidden.
4. **Argue with itself.** Tailproof attacks its own findings before serving a conclusion, and says so when a challenge lands. Claims it cannot support are shown struck through, with why they were withheld and what evidence would change that. Survival never means safe.
5. **Keep watching.** Write a watch rule in plain words; Tailproof shows the strict preview of exactly what it will check, how often, when it stops, and what it will never do. You confirm, then it checks on its own and logs every check — fired, skipped or gap, with the reason and evidence values.
6. **Speak your level.** Beginner gets the gist in plain words;
   Professional gets every figure and source. The choice is
   product-wide and switchable any time. Neither mode hides danger.

A first-time reader put it plainly: other checkers "throw fake safe
or scam tags" while Tailproof shows "wetin the data really prove
and where blind spots dey" — and asked for simpler words and the
gist first. That feedback is why Beginner is the default.

## It keeps watching on its own

You leave. The token changes. Nobody is watching — and the investigation goes stale the moment you close it. So Tailproof keeps watching after you leave, within bounds you set. Write the rule in plain words; before anything runs, the strict preview states what it will check, how often, the cap and expiry, and what it will never do: no buying, selling, swapping or blocking, no safety score. Pause, resume or cancel any time; it also stops itself at the cap or the previewed expiry, which is stored exactly as previewed. Creating a rule returns at once with the baseline collecting; the watch activates on its own when the baseline lands, and stays honestly paused if it cannot be collected. Retrying the same create returns the existing rule, never a duplicate.

Every check is logged, fired, skipped or gap, with the reason, the measured values, and the Solana slot and measured pool liquidity where measured — absent shown as absent, never filled in. A skipped check is shown, not hidden. When a rule fires, Tailproof re-investigates the token itself — holder concentration, creator and mint authority, executable liquidity re-checked on Solana — then alerts you in the app and on Telegram if your account is linked, with the updated conclusion, evidence and blind spots. Stored evidence files carry sha256 fingerprints on an evidence receipt. Verify checks those files have not changed since storage — internal consistency, not independent proof the original data was correct, and watch-rule measured values are logged with their check rather than covered by that receipt. Shared investigations preview the conclusion gist and main blind spot, not price hype.

The judge path shows this as a recorded specimen, no account needed: a replay of stored 3 Dec JOB observations, minutes apart, labelled recorded. No alert went out in the replay; on a live rule, that firing would re-investigate and alert. Signed-in users create their own rules.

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
- **Autonomous checks** — each watch-rule log entry carries the Solana slot and measured pool liquidity where measured, absent shown absent. A firing re-checks holder concentration, creator and mint authority, and executable liquidity on-chain.

Where on-chain measurement is incomplete, Tailproof says UNKNOWN
instead of estimating. Detail: [docs/PRODUCT-DETAIL.md](docs/PRODUCT-DETAIL.md).

## Run it

**Judge verification, zero keys.** A live run can take a few minutes; the recorded specimen and frozen replay are instant. Open the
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

- **Pool coverage is partial.** In the stored 10 Dec 2026 JOB
  demo record, 27 pools were found and 1 measured; a fresh check
  can find more (30 on 13 Dec). Token-wide liquidity and manipulation cost are UNKNOWN
  behind an 80% coverage gate — never estimated.
- **Validation is incomplete.** Risk-model rows 1, 2 and 5 were
  exercised on genuine fresh investigations (row 2 twice); rows
  3, 4, 6 and 7 are unvalidated, with reasons in
  [docs/BUILD-LOG.md](docs/BUILD-LOG.md).
- **Identity confidence is medium.** The mint identity was
  checked; whether it is the original token or a copycat is
  unknown.
- **Some checks are still incomplete** (account ownership paths,
  API surface, independent verification), disclosed in
  [docs/BUILD-LOG.md](docs/BUILD-LOG.md).
- **No safety score, ever.** No research signal here is validated
  as a safety or risk claim.
- **Watching is scheduled, not real-time.** Rules check at the previewed interval and alert in the app, and on Telegram only if your account is linked; the baseline collects in the background after creation, so a rule activates when it lands, not instantly. A rule can only watch what Tailproof can measure, so partial pool coverage limits it exactly as it limits investigations.
- **The judge specimen is recorded.** It proves the mechanism and log format from stored observations; not live market data, not a promise about any token.

## What was built from 1 Dec onwards

The repo was created 2 Dec 2026; pre-1-Dec research is frozen in
`research/` with provenance and is not December product work.
Built during the hackathon: the investigation engine (CoinGecko
identity/pools/market data checked against Solana on-chain
evidence), the AI investigator with number validation, adversarial
self-challenge, executable-liquidity and manipulation-cost
reporting, monitoring, autonomous watch rules with a fired/skipped/gap evidence log, withheld-claim and evidence-receipt surfaces, share previews, the interactive bubble map, product-wide Beginner/Professional mode, and first-open onboarding whose tour names the watching. Full dated build log:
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
