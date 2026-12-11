# Persistence, failure survival and CoinGecko accounting

Criterion 10 ("everything persists and survives failures"),
resolved as far as fault injection and code evidence allow,
11 Dec 2026. Zero live CoinGecko calls were made for this note;
provider behaviour below is proven by scripted fake transports in
`tests/backend/test_persistence_failure_survival.py` plus the
existing suites named at the end. Live production behaviour that
still needs a production observation is listed explicitly — it is
not claimed here.

## Three CoinGecko counters — they measure different things

The 10 Dec gap (record itemised 68 vs `/health` +39) and the
11 Dec fresh-run gap (record 69 vs `/health` +37) compared two
different counters over unaligned windows:

1. **`/health` `coingecko.used`** — CoinGecko's server-side
   monthly total (`/key` `current_total_monthly_calls`), covering
   every consumer of the shared key. It only moves when a live
   `/key` read happens: by default `/health` never reads live
   (E2 no-live-cost mode) and reports the 60 s cache or the
   persisted snapshot, labelled `snapshot`/`stale` with
   `observed_at`. With `TAILPROOF_HEALTH_LIVE_USAGE=1` a reading
   inside the 60 s TTL is still served from cache. A reading
   taken during or just after a ~67 s investigation can therefore
   be a cached **mid-run** value, and its delta across the run
   understates the run — both historical deltas are roughly half
   the record figure, consistent with that mechanism. Whether
   CoinGecko's server total also excludes some attempt classes
   (retries, 429/5xx, `/key` itself) cannot be established from
   this codebase and is not claimed.
2. **Local accounting `total_calls`** — live HTTP attempts this
   deployment recorded in the shared ledger
   (`TAILPROOF_ACCOUNTING_PATH`), every writer included
   (investigations and live `/key` reads). Cached and
   breaker-refused records cost 0. Per-request records reconcile
   exactly against it (`RequestAccounting.reconcile`).
3. **`coingecko_calls_this_run`** — live attempts made through
   that run's own client instance, retries and failures included,
   equal to the sum of `cost_calls` over the run's attributed
   `coingecko_request_records`. This is the only figure that
   states what one investigation spent.

Defects fixed 11 Dec 2026:

- `coingecko_calls_this_run` was a before/after delta of the
  **shared** ledger total, so any concurrent writer (another
  investigation, a live `/key` read) during the run inflated the
  record. It now reads the run's own client counter
  (`CoinGeckoClient.calls_made`, incremented per attempt);
  regression-tested with a concurrent writer.
- `/health` presented a cached live value identically to a fresh
  one (no status, no observation time). It now reports
  `status: "live" | "cached" | "snapshot" | "stale" |
  "unavailable"` with `observed_at` whenever the value has one.

What cannot be established retrospectively: the exact split of
the 10/11 Dec gaps between cache timing, concurrent writers and
any server-side counting differences. The stored records'
`coingecko_request_records` (endpoint/outcome/attempt per call)
are the evidence that would itemise the local side; the
`/health` readings' `observed_at` (now reported) itemises the
server side for future runs. Reconcile future runs as: record
figure vs its own request records (must match exactly), and
server total only between two `live` readings bracketing a
quiet window.

## CoinGecko failure behaviour (Step M M-B analogue)

Proven by fault injection, no production disruption:

- Pool discovery failure — HTTP 500 exhaustion, 401
  (disabled/invalid key), transport timeout, malformed 200 body —
  degrades to the Solana-evidence investigation: status
  `could_not_run`, on-chain mint facts collected, verdict
  INSUFFICIENT EVIDENCE, attribution stating CoinGecko data
  unavailable (or attributing token metadata when that lookup
  alone succeeded). No crash, no invented market conclusion.
- Empty pool list (200, zero pools): report produced, verdict
  insufficient, nothing invented.
- Partial success is kept: token-lookup failure does not discard
  successful pool discovery, and vice versa.
- Failure after partial success in the market window (page 1 ok,
  page 2 fails): summary error recorded, numeric fields `None`
  — never zero, never a partial sum presented as complete. The
  page-1 checkpoint stays on disk; the next run discards the
  inconsistent checkpoint/aggregate pair and re-fetches cleanly
  (designed: the filtered aggregate is unrecoverable from the
  raw checkpoint, so resuming would risk a silently incomplete
  volume). This re-spends the fetched pages; changing that is a
  methodology decision, not done here.
- Budget refusal (usage unknown or ≥90%) still refuses the spend
  and runs degraded; breaker thresholds unchanged.

Not proven: the live Step M M-B observation itself (API service
unreachable for 4+ min after the key was disabled on Railway).
Nothing in startup builds a CoinGecko client, so the code path
does not require the key to boot; whether that unreachability
was redeploy latency or a platform healthcheck effect cannot be
established from the repo. Proving it needs a controlled
production test, which is founder-gated.

## Checkpoint and persistence map

- **Investigation records, sessions, tasks, subscriptions**:
  Postgres (D-30 guard: production requires `DATABASE_URL`, no
  silent MemoryStore fallback; `/health` reports
  `store`/`database`). Stored records and citations have been
  fetched byte-identical across many redeploys (closure
  evidence); a monitoring subscription completed a real
  observation cycle across worker ticks.
- **Evidence files + accounting ledger + usage snapshot**:
  Railway volume at `/app/evidence`
  (`TAILPROOF_EVIDENCE_DIR=/app/evidence/checks`,
  `TAILPROOF_ACCOUNTING_PATH=/app/evidence/accounting.json`).
- **Checkpoints** (market window, creator/census/trace/
  pool-creation walks): `BackendConfig.checkpoint_dir` =
  `evidence_dir.parent / "checkpoints"` =
  `/app/evidence/checkpoints` in the production layout — on the
  same volume, so checkpoint files survive a redeploy there.
  Earlier docstrings calling them ephemeral container storage
  were wrong for that layout and are corrected; durability
  follows the evidence-dir layout. Independently of layout,
  completed/incomplete walk records stored in Postgres reports
  are the durable resume path.
- Proven by tests: checkpoint write/read round-trip (atomic
  tmp+replace, no residue), corrupt/missing checkpoint loads as
  `None` and re-fetches, completed window reused by a fresh
  client instance with zero `trades/range` calls, mismatch
  pairs discarded and re-fetched, accounting totals/sequence/
  ledger survive a fresh accounting instance, reconciliation
  exact after mixed traffic and concurrent writers.

Still unproven live: checkpoint reuse across an actual
production redeploy (a partially-fetched window resumed by the
next build). The path analysis above says the files are on the
volume; the observation that would prove it is a redeploy
between two checks of the same mint with the second check
making zero `trades/range` calls for the completed window (or
resuming the partial one), read from its request records. That
needs a production redeploy + investigation, founder-gated and
outside the zero-call constraint of this lane.

## Existing suites relied on

`test_ws7_gap52_accounting.py`, `test_coingecko_per_request_accounting.py`
(per-attempt records, cache/breaker zero cost, restart recovery,
reconciliation, concurrent writers), `test_ws4_provider_resilience.py`
(Solana continuation, snapshot seeding/labelling),
`test_market_checkpoint_resume*.py` (resume, reuse, mismatch
recovery), `test_production_guard.py` (D-30), `test_store.py`
(Postgres round-trips where a live Postgres is available),
`test_health_usage.py` (no-live-cost `/health`).
