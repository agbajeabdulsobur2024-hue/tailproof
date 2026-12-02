# Tailproof

Evidence-backed Solana token risk checks. Research infrastructure and
Signal A validation — not the product. No chatbot, no swaps, no trading.

**Status (2 Dec 2026):** research infrastructure in progress. Signal A is
UNVALIDATED; the experiment verdict is INCONCLUSIVE. See
`docs/RESEARCH_STATUS.md`.

**Repo status:** local Git repository. The private GitHub repository
`agbajeabdulsobur2024-hue/tailproof` could not be created via the GitHub
App integration (403 "Resource not accessible by integration" on
`create_repository`, 2 Dec 2026). Until the empty private repo is created
on github.com (or the App is granted repo-creation permission), this repo
has no remote — push is pending that one manual step. Nothing else is
blocked: all work below is local and reproducible.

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
