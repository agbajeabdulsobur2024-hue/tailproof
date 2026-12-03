# Tailproof

Evidence-backed Solana token risk checks. Stage 1 investigation engine
built (mint → identity → pools → market data → on-chain evidence →
report); P0 web application (Next.js + FastAPI + Railway) in progress
per `docs/ARCHITECTURE_DEPLOYMENT_UI_BRIEF.md`. Signal A is UNVALIDATED;
the experiment verdict is INCONCLUSIVE. See `docs/RESEARCH_STATUS.md`.

**Status (3 Dec 2026):** product milestone complete; 641 tests passing.
See `docs/DELIVERY_2026-12-03_PRODUCT.md`.

**Repo status:** private GitHub repository
`agbajeabdulsobur2024-hue/tailproof`, branch `main`, pushed and in sync.
Remote operations require the dedicated GitHub-only key
(`~/.ssh/id_github_tailproof`) via `GIT_SSH_COMMAND` — the default key
is the VPS key and GitHub rejects it.

## Layout

- `docs/` — product, architecture, research status, data sources, decisions.
- `research/` — imported prior research (frozen, with provenance).
- `src/tailproof/` — providers (CoinGecko, Solana RPC), liquidity (Route C),
  identity, experiments, population, config.
- `tests/` — unit (synthetic fixtures), integration (live-data verification).
- `scripts/` — runnable tools. `evidence/` — reports and manifests.

## Quick start

```sh
python3 -m venv .venv && . .venv/bin/activate
pip install -e .  # once packaging lands
cp .env.example .env  # fill in COINGECKO_API_KEY outside Muse only
python3 -m pytest tests/unit -q
```

## Rules

- $0 budget: no purchases, subscriptions, paid datasets, new accounts.
- Frozen Signal A: R = trailing-24h volume / liquidity at creation+24h,
  flag R > 50. Never change the denominator, threshold or outcome.
- Never interpret missing data as zero. Never present synthetic tests as
  historical validation. Never put credentials in code, commits or logs.
- Tailproof is separate from Scout (product). Do not touch Scout.
