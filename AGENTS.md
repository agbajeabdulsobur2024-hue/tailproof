# AGENTS.md — Tailproof repo

Operating rules for work in this repository. Tailproof is a memecoin
risk-check concept, NOT the Scout product. Do not touch Scout, its
VPS, its code, config, services, or automations. Scout (assistant) is
the Muse environment; Scout (product) is the intelligent trading
operating system; Tailproof is a separate project — keep the three
distinct in every message and file, and never use "the product" as a
way to avoid saying which one you mean when it matters.

## Identity and scope

- Founder: Abdulsobur Oladipupo Agbaje, Lagos, Nigeria, WAT (UTC+1).
  Final authority on product direction and on every decision listed
  in `docs/DECISIONS.md`.
- This repo is research infrastructure and Signal A validation. No
  chatbot, no Telegram bot, no MCP server, no Blink, no swaps, no
  subscriptions, no four-signal scoring, no automated trading, no
  universal safety score. Do not build them and do not reopen them
  without a new explicit decision.
- The next milestone is one validated risk claim (Gate 1), not a
  working product surface.

## Evidence first

- Ground claims in the actual code, real market data, or a named
  source. Separate observed / inferred / uncertain. State what would
  invalidate a view. Never invent identifiers, data, trades, results,
  or catalysts.
- Label every claim: **VERIFIED** (ran it / read the primary source),
  **INFERRED** (follows from verified facts; say what would confirm
  it), **UNKNOWN** (cannot be established). HYPOTHESIS for plausible,
  untested claims.
- Never interpret missing data as zero. An empty API response is
  never evidence of absence — retry on a spaced schedule and only
  record absence after repeated retests. A 1m gap is "no trade
  observed", never a forward-filled close.
- Never present synthetic tests as historical validation. Self-tests
  on synthetic fixtures prove the code runs; they are not results.
- Distinguish **implemented, verified, merged, and deployed** — they
  are not the same thing. Do not claim a later stage on the evidence
  of an earlier one. Proof standard: Implemented → Connected →
  Verified → Proven in use.
- Write-once evidence: raw responses are cached once and never
  overwritten; retests are new timestamped files. Record provenance
  in `research/PROVENANCE.md` (source path, date, sha256).

## Frozen Signal A

- R = trailing-24h USD volume / USD liquidity at T = creation+24h;
  flag R > 50; secondary flag R > 50 AND unique traders < 100.
  Primary outcome O-A: severe liquidity deterioration (≤50% of L(T)
  within 7d and still ≤50% at T+7d). Cohorts: train Feb–Apr 2026,
  validation May–Jun 2026, test Jul–Sep 2026 (untouched).
- The manifest (`research/signal_a/EXPERIMENT_MANIFEST_v1_2026-12-02.md`)
  is frozen. Never edit it in place; any change needs a new version.
  The denominator stays liquidity — never FDV/market cap.
- Point-in-time integrity: signal functions take only data ≤ T;
  outcome functions only data > T; current pool state is never used
  as L(T); missing data is recorded as missing, never imputed.
- Signal A is UNVALIDATED; the experiment verdict is INCONCLUSIVE.
  Do not claim otherwise.

## Hard constraints

- **$0 budget.** No purchases, subscriptions, paid datasets, no new
  accounts, no exceptions unless explicitly approved later.
- **No credentials in the repo.** Never put API keys, tokens, or
  credentials in files, commits, logs, or docs. Keys live in the
  secure connectors (`custom.coingecko`, `custom.birdeye`) or in
  `.env`, which is gitignored. `.env.example` carries placeholders
  only.
- **No GitHub writes until the manual step is done.** The private
  repo `agbajeabdulsobur2024-hue/tailproof` could not be created via
  the GitHub App (403 "Resource not accessible by integration" on
  `create_repository`, 2 Dec 2026). The user must create the empty
  private repo on github.com first. Do not attempt any GitHub write.
  Local commits only; do not push (no remote exists).
- **Do not modify the research workspace.** Read
  `~/workspace/tailproof-feasibility/`, `~/workspace/tailproof-validation/`,
  `~/workspace/tailproof-experiment/`; copy from them, never edit
  them. Imported copies in `research/` are verbatim and frozen.
- **Do not commit large raw collections.** Survey raw pages (~36 MB),
  replay raw trade pages, JOB volume pages, and the Bitquery sample
  parquet stay in the research workspace — reference them by absolute
  path + sha256 in `research/PROVENANCE.md`. Respect `.gitignore`
  (`*.parquet`, `**/*_page*.json`, `*.log`).

## Ownership and coordination

- One owner per file. Do not create a second fix, register entry, or
  monitor for work that already exists — check first.
- Track ownership (parallel build, Dec 2026; coordinator maintains
  this file): docs + research imports — docs track; CoinGecko client
  + Route C — client track (`src/tailproof/providers/`,
  `src/tailproof/liquidity/`, `src/tailproof/config/client.py`);
  Route C accuracy + test verification — verification track;
  population discovery — population track
  (`src/tailproof/population/`, `research/population/`); reproducible
  experiment infrastructure — infra track
  (`src/tailproof/experiments/`, `src/tailproof/data/`,
  `src/tailproof/identity/`, `evidence/manifests/`). Shared files
  (`AGENTS.md`, `README.md`, `docs/DECISIONS.md`,
  `research/PROVENANCE.md`) are edited only by the coordinator
  during synthesis, with the change noted in the commit message.
  Earlier wording that assigned whole trees to one track is
  superseded by this split (corrected 3 Dec 2026).
- Read `docs/RESEARCH_STATUS.md`, `docs/DATA_SOURCES.md`, and
  `docs/DECISIONS.md` before starting work that touches research,
  providers, or past decisions. Where documentation conflicts, the
  latest explicitly approved decision governs — name the conflict.
- Present a genuine decision as options with consequences, ask for
  the specific call, then execute it without reopening it.
- Be direct, practical, and well structured. Exact file paths,
  configuration changes, test results, and clearly named blockers.
  A task stays open until its result reaches the user in a message.

## Key facts (2 Dec 2026)

- Route C is the measurement path for Signal A (CoinGecko
  `trades/range` with ISO dates + public-RPC `getTransaction`);
  VERIFIED on five pools, ground-truth accuracy still open.
- CoinGecko paid key: plan `"Other"`, 500 req/min, 500,000 calls/mo;
  3,744 used at end of the trade-count survey. Birdeye free key:
  Standard, 30,000 CU/mo; liquidity endpoints 401-gated to Lite.
- Population frame: unsolved. Active work is the Route A one-day Old
  Faithful test (1 Oct 2026) — see `docs/DECISIONS.md` D-05.
- Local repo: branch `main`, no remote. See `docs/DECISIONS.md` D-07
  for the exact remaining GitHub step.
