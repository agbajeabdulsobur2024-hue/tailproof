"""CoinGecko Pro API client.

Verified behaviour (see tailproof-experiment/evidence/coingecko_keyed_probes/
PROBE_REPORT_2026-12-02.md — this module implements, it does not re-probe):

- Base ``https://pro-api.coingecko.com/api/v3``, header ``x-cg-pro-api-key``.
- Paid key: 500 requests/min, 500,000 calls/month (plan reported as "Other").
- ``trades/range`` takes ISO date strings for ``from``/``to`` — NEVER unix
  timestamps (unix timestamps silently returned 0 trades for PumpSwap pools).
- Trades come newest-first, 100 per page, ``meta.next_cursor`` paginates.
- Hourly OHLCV works historically for Raydium only; ``liquidity_events``
  is untracked for Raydium and sparse/reserve-less for PumpSwap; the pool
  endpoint's ``reserve_in_usd`` is unreliable on long-tail pools (ABR:
  $3.5B reserve vs $3.2k FDV). None of those endpoints is used for
  liquidity here — Route C reads vault balances on-chain instead.

Credential handling: the key is NEVER in source, args or logs. Standalone
use reads it from the ``COINGECKO_API_KEY`` environment variable. Inside
this workspace the default transport shells out to the existing registered
helper (``custom.coingecko/bin/coingecko.py``), which reaches the key
through the surrogate mechanism; the key never appears in the subprocess
arguments either.
"""
