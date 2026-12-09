# AGENTS.md — Tailproof repo

Operating rules for work in this repository. Tailproof is a memecoin
risk-check concept, NOT the Scout product. Do not touch Scout, its
VPS, its code, config, services, or automations. Scout (assistant) is
the Muse environment; Scout (product) is the intelligent trading
operating system; Tailproof is a separate project — keep the three
distinct in every message and file, and never use "the product" as a
way to avoid saying which one you mean when it matters.

Before building, modifying or refactoring any UI, read and follow the repository-root DESIGN.md. Its design rules are mandatory unless explicitly superseded by a founder decision.

## Identity and scope

- Founder: Abdulsobur Oladipupo Agbaje, Lagos, Nigeria, WAT (UTC+1).
  Final authority on product direction and on every decision listed
  in `docs/DECISIONS.md`.
- This repo is Tailproof: evidence-backed Solana token intelligence.
  Two tracks run in it. (1) **Research track** — Signal A validation and
  the measurement-integrity work (D-01–D-22): research infrastructure,
  frozen Signal A definition, no backtest with inadmissible
  measurements, no Feb–Sep indexer before a compute/host decision.
  (2) **Product track** — the working investigation workflow (Stage 1
  engine, now built) and the P0 web application (Next.js + FastAPI +
  Railway) governed by `docs/PRODUCT_BLUEPRINT.md` and
  `docs/ARCHITECTURE_DEPLOYMENT_UI_BRIEF.md`.
- **Supersession (D-23, founder, 3 Dec 2026):** the earlier scope lines
  — "This repo is research infrastructure and Signal A validation" and
  "The next milestone is one validated risk claim (Gate 1), not a
  working product surface" — are SUPERSEDED for the product track by
  the founder's product mission (3 Dec 2026) and the product blueprint.
  The founder is the final authority; where documentation conflicts,
  the latest explicitly approved decision governs. The conflict is
  named here deliberately: the repo is no longer research-only. What
  still stands, unchanged: no universal safety score, no Signal A
  claims as validated, no swaps, no subscriptions, no paid services,
  no automated trading, no four-signal scoring, no Blink. Telegram /
  MCP / API are P1/P2 product work on the shared engine, not forbidden
  — they are staged, not banned. The research track's boundaries
  (§21 of the blueprint) are unchanged.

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
- **GitHub remote exists; push with the dedicated key.** The private
  repo `agbajeabdulsobur2024-hue/tailproof` exists (created manually
  by the user, 3 Dec 2026) with remote `origin`
  (`git@github.com:agbajeabdulsobur2024-hue/tailproof.git`), branch
  `main`, pushed and in sync. Git remote operations REQUIRE the
  dedicated GitHub-only key
  (`~/.ssh/id_github_tailproof`, fingerprint
  `SHA256:Cb87Kf//zqnrWpPITyrnwZ4+s3hHDsiyq+FvtYXjMCU`) via the env
  var `GIT_SSH_COMMAND='ssh -i /home/hatch/.ssh/id_github_tailproof
  -o IdentitiesOnly=yes'` on every invocation. The default key
  (`~/.ssh/id_ed25519`) is the VPS key; GitHub rejects it, and it
  must never be used for GitHub. Do NOT try to persist
  `core.sshCommand` in `.git/config` — the runtime sanitises the
  config file and drops it; use the env var each time. Tailproof
  stays totally away from the Scout VPS environment.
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
  during synthesis, with the change noted in the commit message —
  except that during a milestone a track may edit a shared file
  only when the coordinator explicitly assigned it that file, and
  the coordinator reconciles it at synthesis (this exception was
  exercised in the Route C milestone, 3 Dec 2026; the coordinator
  reconciled it in the synthesis commit).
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
  4,206 used at Route C milestone synthesis (3 Dec 2026). Birdeye free key:
  Standard, 30,000 CU/mo; liquidity endpoints 401-gated to Lite.
- Population frame: unsolved. Active work is the Route A one-day Old
  Faithful test (1 Oct 2026) — see `docs/DECISIONS.md` D-05.
- Local repo: branch `main`, remote `origin`, pushed and in sync
  (see the GitHub bullet above). Route C milestone complete
  3 Dec 2026: multi-hop vault fix verified, 15-pool validation,
  EXACT/APPROXIMATE/UNAVAILABLE classifications; verdict CONDITIONAL
  NO for unrestricted cohort scale, CONDITIONAL GO for a scoped
  pilot (D-16).
