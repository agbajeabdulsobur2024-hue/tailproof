# Delivery — Gemini defect fix + hung investigation + layout + information audit

**Date:** 3 Dec 2026
**Branch:** `fix/gemini-tool-schema` (worktree `~/workspace/tailproof-gemini-fix`)
**Base:** `origin/main` at `cd37d50` (C1 checkpoint-resume merge)
**Head:** `e5fbb52` + this note
**Status:** Implemented and tested locally. NOT merged, NOT deployed.
Merge and redeploy are founder decisions. Nothing closes on a code
change or a passing test alone — deployed-behaviour verification
is required (P0 closure rule, 3 Dec 2026).

## Defects fixed

### D1 — Gemini live call fails HTTP 400 (BLOCKING, fixed)

Root cause (verified against Google's own Schema reference):
`backend/tools.py` puts `"additionalProperties": False` in all four
tool parameter schemas and `GeminiProvider` passed them through
verbatim; Gemini's function-declaration Schema subset does not
accept `additionalProperties`. Fix at the provider boundary only
(`src/tailproof/ai/providers.py`): an allowlist of Gemini's
documented Schema fields + uppercase type mapping + a recursive
sanitizer that drops anything else at every nesting level and
never mutates the input. `backend/tools.py` stays the source of
truth; Groq/OpenRouter keep full schemas. Regression test with a
mocked endpoint capturing the payload: no `additionalProperties`
anywhere in `functionDeclarations`, nested schemas stripped,
source schemas unmutated.

### D2 — Hung investigation (P0, fixed forward; exact trigger for dc65ba55 UNKNOWN)

Evidence position: a 21-minute "running" record with no pool,
duration, or error is consistent with three mechanisms — (a) an
acquisition stall (thread inside `check_mint`), (b) a process
death/restart mid-run orphaning the record, (c) a failed terminal
save after the runner completed. All three are indistinguishable
without server logs, and there was NO stage logging to consult.
What the code proved:

- The terminal-save path could leave "running" forever: if
  `store.save_investigation` raised in the success or failure
  branch, the exception escaped the daemon thread uncaught.
- Process death orphans "running" records (daemon thread, no
  startup reconciliation). Timing fits the redeploy window.
- Per-call transports ARE bounded (Solana RPC 30s × 6 attempts;
  CoinGecko 30s/120s with 5 retries). No unbounded call was found
  except `_retry_after`, which returned the server's `Retry-After`
  header uncapped (a 3600s value would sleep an hour per attempt).
- NO bounded execution timeout existed anywhere in the path.

Fixes (all tested):

- `_save_terminal`: terminal save retried once, then logged loudly
  (`investigation_save_failed`); the in-memory record still carries
  the terminal status.
- Startup reconciliation: any pre-existing "running" record is
  marked "failed" with "Interrupted by a service restart before
  completion; no report was produced — please retry." Never
  completed, never hidden.
- 600s bounded execution timeout (`INVESTIGATION_TIMEOUT_S`):
  the runner runs in a child thread joined with a timeout; on
  expiry the record is "failed" with a truthful timeout message.
  The child cannot resurrect the record.
- `_retry_after` capped at 60s.
- Stage progress logging: `run_investigation` passes a `progress`
  callback to `check_mint`; each stage line is logged
  (`investigation_progress`, mint, stage) — the next stall is
  diagnosable from Railway logs.
- Retry button on the failed state: starts a NEW investigation
  for the same mint; the failed record stays in Recent with its
  own status/error, never mutated.

After merge + redeploy, the stale record `dc65ba55` becomes
"failed" with the retry message automatically via startup
reconciliation (founder-controlled redeploy; no restart by this
workstream).

### D3/D4 — Misleading banner + raw error JSON (fixed, superseded by audit B6/B7)

The banner now distinguishes "not_configured" from
"provider_failed" (kept — the audit §8 does not re-litigate the
banner, and the distinction was explicitly required by the task).
The reply carries ONE fixed preamble (audit B6) and ONE fixed
quote label (audit B7); provider names and raw error payloads go
to server logs only. Deterministic fallback CONTENT is unchanged
in substance.

### D5 — Evidence-refs duplication/omission (fixed)

Refs are now deduped: mint first, then boundary tx + pool, then
file entries — no duplicates, no "evidence " prefix. The
"evidence" reply body now shows the 3 on-chain references via a
top-level `evidence_refs` key rendered as "On-chain references:".

### D6 — 1919px assistant-panel overflow (fixed; measured locally)

Root cause VERIFIED by local rendered measurement (headless
Chromium, production Tailwind CSS, exact DOM/classes, real JOB
content): the panel wrapper was correctly 380px (left 1179.5,
right 1559.5), but the panel root was **2435.1px wide** (right
edge 3614.6) — `lg:flex-none` (shrink 0, basis auto) let it size
to max-content, driven by unbroken tokens (88-char boundary-tx
signature, 64-char sha256, long JSON text) inside Markdown `<p>`
elements with no break rules. 34 elements crossed the viewport
edge; `overflow-x: clip` hid the scrollbar, so the right-hand
part of every message was unreachable — exactly the live defect.
Fix: panel root `w-full min-w-0` (drop `lg:flex-none`), messages
container `min-w-0`, Markdown root + user-message text
`break-words`. After the fix, measured: panel root **380px**
(right 1559.5), **0 overflowing elements**, before and after
scrolling messages to the bottom. The close control (X) is now
visible at all widths; closing at lg hides the panel (new
`panelDismissed` state — the resting state stays panel-visible
at lg, sheet-closed below lg) and the floating "Ask assistant"
button reopens it at every width. The "sticky amber notice
overlaps messages" claim did NOT reproduce: the banner is static
in code and no overlap was measured; the half-hidden bubble in
the live report was the horizontal clipping, not a vertical
overlap.

### D7 — Transcript does not follow the user (evaluated; NOT fixed)

Fresh browser profile opens an empty panel; the transcript is
localStorage-only. Server-side restore is NOT a small fix: there
is no session-discovery endpoint and no list-by-investigation
store method (either store), and which of several sessions is
"the" transcript is a product decision. Recorded as a follow-up
with this recommendation; localStorage behaviour untouched.

## Part 1 — internal-status displays removed

`web/components/HealthStatus.tsx` deleted (HealthCard "Backend
{status} · v{version}", "CoinGecko {used} / {limit} calls this
month", "Backend status unknown"; HealthDot "Backend ok" /
"Backend unreachable"); both usages + "Checking backend…"
fallbacks removed from `AppShell.tsx`. `/api/health` endpoint and
contract untouched. Per-investigation CoinGecko context was kept
at the time and then removed by the audit items below.

## Part 2 — customer-facing information audit (all 36 items implemented)

Source mapping at the engine (plain-language kinds, raw
exceptions logged server-side only): `market.py`
("Market data for this pool couldn't be retrieved",
"Current pool state couldn't be retrieved"),
`identity/resolve.py` ("Pool discovery failed"),
`service.py` ("Liquidity measurement failed for this pool").
`report.py` verdict reason no longer appends the pools error
(it would duplicate the kind). `backend/main.py`
`_plain_investigation_error` maps runner exceptions to three
plain kinds; the raw exception is logged, never stored.
`backend/assistant.py` B6/B7/B8/B9 verbatim. `web/lib/api.ts`
`parseError` returns one stable plain message and logs the
status to the console; it no longer reads the backend
`detail`/`error`. Every listed frontend render site updated
with the audit's exact wordings (InvestigationPage A7/B1/D3,
ReportView B2/B3/B4/B5/C1/C4/D1/D2/D4/D5/D6, RecentInvestigations
A6/B12/C2, MintForm B11/D10, AssistantPanel B10/D7/D8,
EvidenceExplorer D9, page.tsx C3/D11/D12, not-found A8).
Two renderer strings in `src/tailproof/ai/fallback.py` stating
"No LLM is configured" were also removed: they contradicted the
B7 label the audit mandates (the reply would have carried both
the single quote label and a configuration claim two lines
below). The 19 affirmed keeps (§4) are untouched. No backend
architecture, methodology, evidence record, or API contract was
changed. One known remaining raw string, out of audit scope:
`identity/resolve.py:333` `token_lookup_error`, rendered only in
stored report markdown, not in the UI — left as is.

Reconciliation note (banner vs label): the banner keeps two
wordings (not_configured / provider_failed) while the reply
label is unified per B7. The audit §8 says it does not
re-litigate the banner, and the banner distinction was explicitly
required by the original task; banner and label agree in
substance (both say the reply quotes the report, not generated
AI).

## Tests

- Full suite (rebased tree): **760 passed, 1 skipped, 1 warning**
  (the skip is the live-engine test, gated behind
  `TAILPROOF_LIVE_TEST=1`, never set).
- `npm run build` + `npm run lint` in `web/`: both pass;
  `break-words` confirmed in the production CSS.
- D6: local headless-browser measurement before/after (above).
- Rebase onto `cd37d50`: two conflicts resolved
  (`backend/engine.py` — C1 `market_checkpoint_dir` + this
  branch's `progress` callback both kept in the `check_mint`
  call; `src/tailproof/market.py` — `json`/`re`/`logging`
  imports combined). One test stub updated for the merged
  signature (`test_engine_logging.py` now asserts the checkpoint
  dir is passed through).

## CoinGecko usage statement

**This workstream made zero live CoinGecko requests** — see
`docs/COINGECKO_USAGE_STATEMENT_2026-12-03.md` (filed in this
branch). Mocked transports and fake runners only; the
Gemini schema was verified from Google's public docs; the
layout repro ran from `file://` with production CSS. The +74
unattributed requests since 11:13 UTC are not from this
workstream. No keys rotated, no counters reset, no production
infrastructure touched. (Operational note: `/root/.ssh/known_hosts`
was missing after a VM replacement; restored after verifying both
github.com fingerprints against the recorded values.)

## Still needs live verification (after merge + redeploy)

1. Real Gemini call returning provider `"gemini"`, fallback
   `false`, non-empty tool calls (no key exists in this
   environment by design).
2. A fresh investigation completing with a status update, and
   `dc65ba55` reconciled to "failed" with the retry message.
3. D6 rendered check at 1919px: panel fully reachable, no text
   cut at the right edge, close control visible, reopen button
   works; also check 360px (mobile was never measurable here).
4. Audit items' rendered check per audit §6 pending-captures list.
5. Fallback behaviour live (deterministic reply with the B6/B7
   wording) — verifiable without a key by observing a provider
   failure, as Workstream A did for the 400.

## Open questions (not this workstream's to close)

- CoinGecko +74 unattributed successful requests since 11:13 UTC
  (3 Dec 2026) — under separate reconciliation; needs the
  CoinGecko dashboard per-request log (founder access) and the
  deployed accounting file.
- Six-vs-four Recent investigations (incl. GIGACHAD) — under
  separate reconciliation; recorded as observation only.
- Transient Railway 502, 11:19–11:20 UTC, Request ID
  `VK-gC1CZSqybhChUO8poTA` — what would settle it: Railway HTTP
  logs filtered by that request ID, correlated with deployment
  logs + CPU/memory metrics around the incident (founder holds
  dashboard access). No infra change from one occurrence.
- Live Groq verification still blocked (no Groq key).
