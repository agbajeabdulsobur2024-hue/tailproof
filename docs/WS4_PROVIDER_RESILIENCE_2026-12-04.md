# WS4 — Provider resilience (freeze removal, usage-cache seeding, Solana continuation, attribution)

- **Status:** implemented + tested. NOT merged, NOT pushed, NOT deployed.
- **Branch:** `fix/ws4-provider-resilience`, base `origin/main` `80eb98a`.
- **Date:** 4 Dec 2026.
- **Founder decisions:** FD-2026-12-04-05 (all seven, plus the decision-1
  revision of 22:04 WAT, which SUPERSEDES the 22:03 provider-boundary
  freeze wording). WS4 item (a) is freeze REMOVAL, not a guard move.
- **Go-ahead:** founder, 4 Dec ~22:10 WAT ("Continue WS4 independent
  work without modifying WS1") — covers the execution-risk flag that
  stopped the first WS4 attempt. The worktree
  `~/workspace/tailproof-ws4-agent` was verified from scratch: it
  existed at detached HEAD `80eb98a`, clean — the flagged
  fetch + worktree-add step had in fact completed.
- **Constraints honoured:** zero live CoinGecko calls (mocks/fixtures
  only); $0; no new accounts; WS1 untouched (no changes to
  `backend/tasks.py`, `backend/task_service.py`, `backend/store.py`
  or any WS1 test); no WS2 started; no merge/push/deploy.

## What was built

### (a) Freeze removal (revised decision 1)

- `backend/engine.py`: deleted the global freeze guard
  (`live_coingecko_allowed`, `CoinGeckoFrozenError`,
  `COINGECKO_FROZEN_MESSAGE`, `TAILPROOF_ALLOW_LIVE_COINGECKO`
  check in `run_investigation`). The module docstring records the
  removal and names the breaker as the cost control that stays.
  The env var is now ignored anywhere it is still set.
- `backend/main.py`: removed the `CoinGeckoFrozenError` import and
  its branch in `_plain_investigation_error`; the stale
  "freeze-gated" note on the missing comparison-refresh endpoint
  now reads "explicitly excluded".
- `docs/AI_INVESTIGATOR.md`: the "CoinGecko freeze stands" line
  now records the removal (FD-2026-12-04-05).
- The breaker (`backend/circuit_breaker.py`) is UNCHANGED in
  behaviour: it still refuses new CoinGecko SPEND when usage is
  unknown or at/above 90% of the monthly allowance, and the
  reconciliation (refuse the spend, not the investigation) stands.
  Quota exhaustion is reported, not a silent removal.

### (b) Usage-cache seeding (decision 2)

- `backend/engine.py`: persisted last-known usage snapshot.
  - `usage_snapshot_path(config)`: next to the accounting ledger
    when configured (Railway: `/app/evidence/`), else next to the
    evidence dir. Holds counts + observation timestamp only.
  - `get_coingecko_usage_live` persists the snapshot on every
    successful live `/key` read (best-effort, never raises), and
    a cached value satisfies a live read ONLY when it is itself a
    live read within the 60 s TTL — a seeded snapshot never stands
    in for a live read.
  - `seed_coingecko_usage_cache(config)`: seeds the in-memory cache
    at startup only when the snapshot is within the freshness
    window (`USAGE_SNAPSHOT_FRESHNESS_S = 3600`, 1 hour — rationale
    in code: within an hour, drift is bounded against the breaker's
    90% threshold). A stale snapshot is never seeded as live usage.
  - `get_cached_usage()`: the breaker's usable value — a live read
    within 60 s, or a seeded snapshot within the window. Legacy
    cache entries (no `source`/`observed_at`) are treated as live
    reads under the 60 s TTL, so existing tests seeding
    `{"used", "limit"}` keep working.
  - `coingecko_usage_status(config)`: labelled state for /health —
    live `{"used", "limit"}`; `"snapshot"` (last-known, within
    window); `"stale"` (past the window, with `observed_at`);
    `"unavailable"` (nothing known). Stale usage is never
    presented as live.
- `backend/circuit_breaker.py`: `check_coingecko_budget` now reads
  via `get_cached_usage()` — the breaker accepts a seeded snapshot
  within its window, still refuses on unknown/stale.
- `backend/main.py`: `create_app` seeds at startup (best-effort,
  never fails startup, logs the outcome); `/health` reports the
  labelled status when the live read is off. No automatic live
  `/key` on startup.
- `.gitignore`: `coingecko_usage_snapshot.json` added (local copies
  are runtime state, never committed).

### (c) Solana continuation (decision 4)

- `src/tailproof/providers/solana_rpc/client.py`: `get_account_info`
  (base64) + `get_mint_info` + `parse_spl_mint_account` (82-byte SPL
  Token / Token-2022 mint layout: supply, decimals, mint/freeze
  authority) + a small stdlib `base58_encode`. Missing data is
  never a zero or a fabricated authority; unparseable accounts
  return None; RPC errors propagate.
- `src/tailproof/service.py`: when pool discovery fails
  (`resolution.pools_error` — the CoinGecko-unavailable path),
  `check_mint` collects the independent on-chain mint facts and
  carries them into the `could_not_run` report. The report still
  records the CoinGecko failure, keeps verdict INSUFFICIENT
  EVIDENCE, and claims no market intelligence from the Solana
  facts. The lookup never raises: an RPC failure is recorded as
  `{"error": "Solana mint lookup failed"}`.
- Scope note: this is mint-facts continuation only. Full
  degraded-mode investigation (identity/pools from an independent
  source) is new pipeline work and is NOT built here — decision 4
  approves continuation only with evidence actually collectable
  and verifiable.

### (d) Attribution (decision 3)

- `src/tailproof/report.py`: the report is the single attribution
  point — a footer on every stored Markdown report and an
  `"attribution"` field in the report JSON:
  - CoinGecko data present: `Market data: Powered by CoinGecko
    (https://www.coingecko.com).`
  - CoinGecko data absent: `Market data: CoinGecko data was
    unavailable in this check; no CoinGecko-derived market data is
    presented.` (no attribution for data that is not there)
  - Solana evidence present: `On-chain evidence: independent
    Solana RPC observations.`
  - The footer travels with the stored Markdown + JSON to the web
    interface (report rendering), Telegram reports (the formatter
    renders `report_markdown`), API responses (`report_markdown` +
    `report` JSON) and MCP outputs, and is preserved on
    retrieval/sharing. MCP does not exist yet — its surface follows
    the WS6 integration; the wording is settled.
- `backend/tools.py`: `get_market_overview` and
  `get_liquidity_observations` now return the report's
  `"attribution"`, so assistant answers carry it.
- The Solana-mint evidence (§1, §5, §6, §7, JSON `solana_mint`)
  is labelled as Solana RPC throughout, distinct from CoinGecko
  data. Markdown and structured §6 findings agree in count and
  label order (existing test invariant, extended by the new tests).

## Files changed (12)

- `backend/engine.py` — freeze removal; snapshot persist/seed/status.
- `backend/main.py` — freeze branch removed; seed at startup;
  /health labelled usage status.
- `backend/circuit_breaker.py` — budget check via `get_cached_usage()`.
- `backend/tools.py` — attribution in two tool results.
- `src/tailproof/report.py` — attribution footer + JSON; `solana_mint`.
- `src/tailproof/service.py` — Solana mint collection on pool-discovery failure.
- `src/tailproof/providers/solana_rpc/client.py` — `get_account_info`,
  `get_mint_info`, mint parsing, base58.
- `docs/AI_INVESTIGATOR.md` — freeze line updated.
- `.gitignore` — snapshot file excluded.
- `tests/backend/test_backend_integration.py` — freeze tests removed,
  replaced with no-freeze + generic-error tests.
- `tests/backend/test_engine_logging.py` — env-var setup removed.
- `tests/backend/test_ws4_provider_resilience.py` — NEW, 22 tests.

No migrations. No schema changes. No WS1 files touched.

## Tests

- Baseline (this worktree, `origin/main` `80eb98a`, before changes):
  **1,138 passed / 4 skipped / 1 warning, 0 failures.**
- After changes, full suite (live files excluded):
  **1,157 passed / 4 skipped / 1 warning, 1 failed** in 42.13 s.
  - The 1 failure is `test_connect_via_proxy_issues_connect_and_tunnels`
    (`tests/unit/test_websocket_capture.py`) — the KNOWN pre-existing
    flaky test (fails intermittently on clean main; unrelated to WS4:
    websocket proxy tunnelling). Re-run alone: 1 passed; whole file:
    29 passed. Not a regression.
  - Net: +22 new WS4 tests, −4 deleted freeze tests, +2 replacement
    tests (1,138 − 4 + 2 + 22 = 1,158 total).
- New tests (`tests/backend/test_ws4_provider_resilience.py`, 22):
  freeze removal (2), usage-cache seeding (8), Solana continuation
  (9), attribution (3). All pass.
- Targeted files re-run green: WS4 + backend-integration +
  engine-logging + health-usage + circuit-breaker = 69 passed.
- Provider usage: **zero live CoinGecko calls.** All new tests use
  mocks/fixtures; the live files were excluded from every run.

## Acceptance IDs (§17 of the autonomous-agent spec)

- **21 Stale/cached data is labelled — PASS.** /health labels
  snapshot/stale with observation time; the report labels PARTIAL
  and unavailable; tested.
- **24 Missing evidence is not described as evidence of absence —
  PASS** (preserved + strengthened). A failed Solana lookup is
  recorded UNKNOWN, never zero; tested.
- **25 CoinGecko attribution is present in relevant outputs — PASS.**
  Report Markdown footer + JSON + assistant tool results; tested.
  Web/Telegram inherit from the report; MCP follows WS6.
- **46 CoinGecko blocked while Solana evidence remains available —
  PARTIAL.** The mint-facts continuation is implemented and tested
  (pool-discovery failure → on-chain mint facts in the report).
  A full degraded-mode investigation (identity/pools from an
  independent source) is NOT built — that is new pipeline work.
- **47 Report marks CoinGecko coverage unavailable/blocked — PASS.**
  §7 specifics, attribution footer, verdict reason; tested.
- **48 Agent does not silently substitute another source as
  CoinGecko — PASS.** Solana facts are labelled Solana RPC;
  no substitution; tested.
- **50 Hard budget block prevents CoinGecko calls — PASS
  (preserved).** Breaker behaviour unchanged; existing breaker
  tests pass.
- **51 No default test makes uncontrolled live CoinGecko requests —
  PASS.** Zero live calls in the suite.
- **52 Every fixture/live request is accounted for correctly —
  PARTIAL.** Aggregate accounting + breaker preserved. Per-request
  accounting (timestamp/task ID per request) remains NOT
  implemented (WS0 §11.3 gap, not in WS4 scope).
- **54 Provider outage is not interpreted as token safety/risk —
  PASS.** The `could_not_run` report carries INSUFFICIENT EVIDENCE
  with no risk claim; tested.
- **61 API health and worker health are reported separately —
  PARTIAL.** /health now reports CoinGecko status (live/snapshot/
  stale/unavailable) separately from store/database. Worker health
  remains WS7 work.
- **49, 53 — NOT VERIFIED by this task.** 49 (rate-limit bounded
  backoff) is pre-existing client behaviour, not in WS4 scope.
  53 (unknown attribution unresolved) concerns entity originality,
  not CoinGecko attribution.

## Remaining gaps / risks

1. **WS1 merge conflict (flagged, not resolved — WS1 must not be
   modified here).** WS1 (`feat/ws1-durable-tasks` @ `8ac94c5`)
   and WS4 both modify `backend/main.py`:
   - WS1 inserts `_queue_status()` immediately before
     `_cached_coingecko_usage()` — which WS4 DELETED. The rebase
     anchor is gone.
   - WS1 inserts `recover_tasks(store)` after
     `_reconcile_running_investigations(store)` — WS4 inserted the
     seed call after the same line.
   - WS1 adds `"queue": _queue_status(store)` to the /health
     return dict that WS4 rewrote around the `coingecko` block.
   Both changes are additive and independent; the rebase is
   mechanical but MUST be done at merge time by the merge
   coordinator. Merge order recommendation: merge WS1 first
   (awaiting founder approval), then rebase WS4 onto it. WS4 does
   not touch `backend/store.py`, `backend/tasks.py` or
   `backend/task_service.py`; WS1 does not touch
   `backend/engine.py`, `backend/circuit_breaker.py`,
   `src/tailproof/report.py`, `src/tailproof/service.py` or the
   Solana client.
2. **WS1 test-clock failure (separate track, not WS4).** The WS1
   live-Postgres verification found 21 WS1 unit tests failing on a
   hardcoded clock; a fix was authorised by the founder
   (4 Dec ~22:20 WAT) on the WS1 branch. Unrelated to WS4; the
   WS4 suite baseline in this worktree is unaffected (no WS1 code
   here).
3. **Snapshot freshness window is a judgement call.** 1 hour,
   documented in code with its rationale (drift bounded against
   the 90% breaker threshold). Revisit with real usage data.
4. **Live verification not performed.** The freeze removal, seeding
   and Solana continuation are verified with mocks/fixtures only.
   Production verification (real restart → seeded breaker allows
   spend; real CoinGecko outage → mint-facts report) needs a
   deployed run and a fresh bounded authorisation.
5. **`TAILPROOF_ALLOW_LIVE_COINGECKO` is now ignored.** Any
   deployment still setting it is harmless, but the variable no
   longer gates anything. The bounded-verification ledger still
   records it as the unblock mechanism for the 4 Dec runs —
   historical, not current behaviour.
6. **Attribution on web/Telegram/MCP surfaces is inherited, not
   separately implemented.** Web renders the report Markdown;
   Telegram renders `report_markdown`; MCP does not exist yet.
   If a future surface presents CoinGecko data outside a report,
   it needs its own attribution line.
