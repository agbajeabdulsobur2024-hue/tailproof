# Workstream A — Deployed Product Verification (Phase A1 + B)

**Repo:** `~/workspace/tailproof`, branch `main`.
**HEAD verified against:** `08ac15b` (A1+B code at `6deea60`; the two
commits after it are docs-only — `1d2f325` capability baseline,
`08ac15b` frontend design brief — so the deployed code is the
`6deea60` tree).
**Deployed app:** https://accomplished-optimism-production-d09a7522.up.railway.app
**API service:** `tailproof`; **Postgres service:** `Postgres`;
**API private domain:** `accomplished-optimism.railway.internal`.
**Status of this report:** COMPLETE except items 13–15, which need
the second browser pass (viewports, transcript restore,
pre-existing-investigation survival, hung-investigation status).
That pass could not be run by this workstream — see §E for the
exact pass specification for the parent agent. Nothing below is
claimed passed without supporting evidence quoted in this report.
$0 spent. No Scout touched. Read-only on the repository: no code
edits, commits, pushes, deploys, restarts, or configuration changes
were made by this workstream. The two defects below are being
fixed by a separate workstream in its own worktree
(`~/workspace/tailproof-gemini-fix`, branch
`fix/gemini-tool-schema`); this workstream verified, it did not fix.

**How to read the statuses:** each item carries a verdict
(PASSED / FAILED / INCONCLUSIVE / NOT YET TESTED) and the
baseline's exact classification (IMPLEMENTED AND VERIFIED /
IMPLEMENTED BUT NOT VERIFIED / PARTIALLY IMPLEMENTED /
NOT IMPLEMENTED / BLOCKED BY DATA OR INTEGRATION /
DEFERRED BY APPROVED DECISION / INCONCLUSIVE / NOT VALIDATED).
A check is marked passed only where the evidence is quoted here.

## Defects found (summary)

- **DEFECT 1 — BLOCKING. Gemini fails live: HTTP 400
  INVALID_ARGUMENT, `additionalProperties` rejected in function
  declarations.** Every assistant reply on the deployed app is
  deterministic fallback; zero tool calls executed. Root cause
  verified in code (see §C.1). The key reaches the API (a 400, not
  a 401) and the model ID is valid — the payload is malformed.
  Fix owned by the separate fix workstream.
- **DEFECT 2 — MAJOR. Intermittent hung investigation, no timeout,
  no error surfaced.** First fresh JOB investigation
  `dc65ba55…` ran 15+ minutes against a stated ~25 s, still
  "Investigation running…", assistant disabled, two reloads
  confirming server-side status. Retry completed in 6.4 s.
  Mechanism verified in code (see §C.2); trigger UNKNOWN without
  server logs. Fix workstream is investigating.
- **DEFECT 3 — MINOR. Misleading fallback banner.** The deployed
  app shows "No language model is configured for this deployment"
  whenever the reply is a deterministic quote — including when a
  model IS configured but failing (Defect 1). The banner conflates
  "no provider" with "provider failed".
- **DEFECT 4 — MINOR. Raw error JSON dumped to the user.** Every
  fallback reply opens with a preamble containing the truncated
  Gemini error payload (`Invalid JSON payload received. Unknown
  name "additionalProperties"...`). The failure is honestly
  labelled, but the raw payload is user-facing.
- **DEFECT 5 — MINOR. Evidence-refs duplication + mint omission
  on evidence questions.** The "Show me the evidence" reply lists
  12 refs: the 5 stored files twice (once plain, once prefixed
  "evidence ") and omits the mint ref. Mechanism verified in code
  (see §C.3).

**Resolved, NOT a defect — shared walk-page sha256.** The browser
check asked whether the two walk pages per vault sharing a sha256
was a pagination/evidence-store bug. It is not. Verified locally
against the repo's own evidence files (same hashes as deployed):
p1 files hold real signature rows (293 + 291 = 584, exactly the
deployed "584 rows examined"); p2 files are empty lists (`[]`) —
the page-exhaustion terminator proving the walk reached the end.
Every p2 across all runs and both vaults shares sha256
`4f53cda1…` because it is the hash of the same empty-list
serialisation. Expected and correct; the walk code saves pages
write-once and proves completeness by page exhaustion
(`src/tailproof/liquidity/walk.py:136-174`).

## A. Deployed product verification

### Item 1 — Deployed commit and source revision
**Verdict: PASSED. Classification: IMPLEMENTED AND VERIFIED.**
**Evidence (browser check, 3 Dec 2026 10:57–11:13 UTC):** the
redeploy LANDED. Home page shows the new A1 design live: left
sidebar (Investigate / Recent / About / Compare — SOON), a large
hero mint input ("Paste a Solana mint address…", green
"Investigate" button) NOT inside a card, and the four features
(Identity, Pools, Market, Liquidity & evidence) as a plain
four-column strip with divider lines under "What an investigation
covers", not cards. The investigation report (aa440eb7…) shows
the KPI strip, no tabs, the window coverage bar and the pool
composition strip (item 6). The assistant returns question-aware,
section-filtered replies (items 9–11) — behaviour that exists
only in the A1+B code. **Limit, stated plainly:** the application
exposes no commit hash (`/health` returns `version: "0.1.0"` with
no revision field), so the exact SHA cannot be confirmed from
outside Railway. What is proven is that the A1+B code
(`6deea60`) is live; what is not proven is the literal SHA
string. A revision field in `/health` would close this gap
(suggested follow-up, not a defect).

### Item 2 — Web → API → PostgreSQL connectivity
**Verdict: PASSED. Classification: IMPLEMENTED AND VERIFIED.**
**Evidence:** home page renders and serves the investigation flow;
`/api/health` at 11:13 UTC verbatim:
`{"status":"ok","version":"0.1.0","coingecko":{"used":5088,"limit":500000},"store":"postgres","database":{"status":"ok"}}`.
An identical fetch at 11:01 UTC differed only in `used: 5048`.
`store: "postgres"` (not MemoryStore) with `database: "ok"` is
the D-30 guard proving itself live. Web → API private networking
is proven by the proxied `/api/health` payload and by completed
investigations served through the web app.

### Item 3 — Real token investigation, submission to completed report
**Verdict: FAILED (intermittent). Classification: PARTIALLY
IMPLEMENTED.**
**Evidence:** reference token JOB mint
`9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump`. First fresh
investigation `dc65ba556bc849b3b77c6849f193954f`, started
2026-12-03 10:58:10 UTC, still "Investigation running…" at
11:13 UTC (15+ minutes against a stated ~25 s), no error, the
assistant disabled; two page reloads confirmed the server-side
status. Retry via the site's own "Try the JOB demo token" button
created `aa440eb7c9ec487884b20011717af3f9`, started 11:06:31 UTC,
**completed in 6.4 s**. The two earlier same-mint investigations
today (10:03, 10:06 UTC) completed in 6.5 s / 6.9 s. So the
capability works — 3 of 4 attempts today completed in ~7 s — but
one attempt hung indefinitely with no timeout and no error. A
user hitting that attempt sees a broken investigation. This is
Defect 2; see §C.2 for the verified mechanism and the unknown
trigger. A second real token was not attempted; the hang took
priority and the CoinGecko budget is not the constraint (item 4).

### Item 4 — CoinGecko data retrieval and actual usage
**Verdict: PASSED. Classification: IMPLEMENTED AND VERIFIED.**
**Evidence:** `/key` used count across the browser check: 5,037
(footer, 10:57 UTC) → 5,048 (`/api/health`, 11:01 UTC) → 5,088
(`/api/health`, 11:13 UTC). The count is monotonic — no reset —
and rises as investigations run. Per-investigation cost on the
deploy remains **15 calls** (the completed aa440eb7… run; the
two 10:03/10:06 runs were also 15 each). The 5,088 figure is
0.99% of the 500,000/month cap (4,948 at the 11:19 WAT reading
earlier today). No CoinGecko calls were made from this
workstream's own environment during verification.

### Item 5 — Solana evidence acquisition and evidence persistence
**Verdict: PASSED (acquisition and write); survival across the
redeploy NOT YET TESTED. Classification: PARTIALLY IMPLEMENTED.**
**Evidence:** the completed aa440eb7… report carries 3 on-chain
references (boundary tx, pool, mint) and 5 stored files, all
listed with sha256:
`20261203T110635Z_boundary-trade-HAUVBmNt-52uZBtUy.json` sha256
`848f027f…`; `20261203T110636Z_walk-page-HAUVBmNt-DdMN1AS2-p1.json`
sha256 `37009abf…`; `-p2.json` sha256 `4f53cda1…`;
`20261203T110637Z_walk-page-HAUVBmNt-58wMRxQs-p1.json` sha256
`36220760…`; `-p2.json` sha256 `4f53cda1…`. The three walk-page
hashes match the repo's own local evidence files byte-for-byte
(see the resolved sha256 note above) — the deployed walk is the
same deterministic historical walk. Acquisition (Route C
boundary-trade + vault walk) and the write-once store are
therefore verified live. Whether these files survive a redeploy
on the Railway volume is NOT YET TESTED here (they were written
after the redeploy); the second browser pass checks the
pre-existing evidence entries.

### Item 6 — Identity, pool discovery, market and liquidity findings vs stated limitations
**Verdict: PASSED. Classification: IMPLEMENTED AND VERIFIED.**
**Evidence (aa440eb7…, verified live):** KPI strip "Key figures"
present — CURRENT PRICE $0.005436 (CURRENT); 24H VOLUME
$53,796.66 (PARTIAL — lower bound); BOUNDARY LIQUIDITY
$131,859.82 (EXACT); POOLS 17 (1 measurable under D-19); CURRENT
FDV $5.3M (CURRENT). No tabs — single scroll: Findings,
Identity, Market activity, Pools (17), Liquidity, Unknowns and
limitations, Evidence, collapsed "Engine output" disclosure.
Token DogWifJob/JOB, identity MEDIUM ("no creation signature was
available — a resolver-only record caps at MEDIUM"), decimals 6,
17 pools, LaunchLab lineage Unknown, pool list complete Yes.
Verdict: "Checks run as described below; no risk conclusion is
drawn." Market: 999 trades, volume $53,796.66 PARTIAL, pages 10,
data quality ok, current price $0.005436 CURRENT, current FDV
$5,295,310.45 CURRENT, current reserve_in_usd $255,611.44 with a
warning that it is unreliable on long-tail pools and never used
as historical liquidity. Liquidity: boundary $131,859.82 EXACT,
boundary tx
`52uZBtUyRxXG1B6u9S6i7YhmW1qHZuNFtpLsbSscMjYsrK2Wq796m9Wa2bW2bFL3nCA9iug2RA4cBV8iuM1aLYp`;
vault walk over (boundary, T] complete: 584 rows examined, 0 LP
events, 0 unknown events. Window coverage bar present: lime
progress bar under pool `HAUVBmNt…sC2cx4C8`, "999 trades
retrieved of a 1,000-trade fetch cap (10 pages × 100)", window
2026-10-27 18:13:00.000 UTC → 2026-10-28 19:13:28.000 UTC. Pool
composition strip present: segmented bar, legend Pump.fun bonding
curve 9, Manifest 3, Meteora DAMM v2 2, PumpSwap 1 (measurable,
lime), Orca 1, Meteora 1.
**Deviations from the reference facts, all expected:** price
moved $0.006365 → $0.005436 and FDV $6.24M → $5.3M — both are
CURRENT values and move with the market; historical figures
(volume $53,796.66, boundary $131,859.82 EXACT) are unchanged.
The current reserve figure is shown only with its warning, never
as a KPI — correct.

### Item 7 — Gemini live integration (server-side GEMINI_API_KEY)
**Verdict: FAILED. Classification: IMPLEMENTED BUT NOT VERIFIED
(live).**
**Evidence:** every assistant reply in the browser check is
deterministic fallback. Banner: "No language model is configured
for this deployment, so answers are quoted from the deterministic
investigation report — not generated." Provider line on each
reply: "Tailproof via deterministic-fallback" with a
"deterministic quote" badge. **No tool calls shown in any
reply.** The Gemini error, truncated mid-JSON in the UI: HTTP
400, `Invalid JSON payload received. Unknown name
"additionalProperties" at
'tools[0].function_declarations[0].parameters': Cannot find
field.` — the same for `[1]` (and `[2]` on one question), status
`INVALID_ARGUMENT`. This is Defect 1. Two things the 400 proves:
the key reaches the Google API (a 400 validation error, not a
401), and the model ID is accepted (the error is about the
payload, not the model). Root cause verified in code (§C.1). The
key was never seen, printed, logged, or stored by any agent in
this workstream. The fix workstream owns the repair; live
re-verification happens after merge + redeploy. A deterministic
response is NOT counted as a Gemini pass anywhere in this report.

### Item 8 — Actual Gemini function/tool calling
**Verdict: FAILED (no live execution observed; blocked by
Defect 1). Classification: IMPLEMENTED BUT NOT VERIFIED (live).**
**Evidence:** zero tool calls in any deployed reply (item 7).
The code path is verified (bounded tool loop, per-category tool
restriction — see §C) and mock-tested, but no live Gemini call
has ever executed, so no live tool execution exists to verify.
This item cannot pass until Defect 1 is fixed and a live
question produces non-empty `tool_calls` (expected:
`get_market_overview` for the volume question).

### Item 9 — Conversational follow-ups in the same investigation context
**Verdict: PASSED (deterministic path); Gemini path NOT YET
TESTED. Classification: PARTIALLY IMPLEMENTED.**
**Evidence:** follow-up "what about its liquidity?" asked without
repeating the mint, in the same session, was answered from the
liquidity section: boundary liquidity
131859.8152311924669298374029 USD, EXACT, 584 rows, 0 LP events
(evidence refs 7: boundary tx, pool, 5 files). Context was kept
— the session resolved the investigation without the mint being
repeated. Follow-up suggestion buttons are offered after each
reply ("What remains unverified?", "What should we investigate
next?", "Explain this in plain English."). The Gemini-path
follow-up is untested because Gemini never ran (Defect 1).

### Item 10 — Evidence references in AI responses
**Verdict: PASSED (subsets work), with minor Defect 5.
Classification: PARTIALLY IMPLEMENTED.**
**Evidence:** refs are question-relevant subsets, not the full
dump — the pre-A1+B failure mode is fixed live: volume question
→ 5 refs (the stored files); liquidity follow-up → 7 refs
(boundary tx, pool, 5 files); copycat → 5; coordinated trading
→ 5. **Defect 5:** the "Show me the evidence" reply lists 12
refs — the 5 stored files twice (once plain, once prefixed
"evidence ") and omits the mint; its reply body also omits the
3 on-chain refs while the "Evidence refs (12)" disclosure adds
boundary tx + pool. Mechanism verified in code (§C.3). Minor:
the subsets are correct; the presentation duplicates and drops
one ref.

### Item 11 — Honest UNKNOWN / PARTIAL / INCONCLUSIVE / NOT VALIDATED behaviour
**Verdict: PASSED. Classification: IMPLEMENTED AND VERIFIED.**
**Evidence:** "Is this the original token or a copycat?" →
UNKNOWN: "identity confidence caps at MEDIUM without a creation
signature, and lineage is UNKNOWN. What would resolve it: an
attested creation/lineage link. No copycat verdict is drawn."
(evidence refs 5). "Are there signs of coordinated trading?" →
UNKNOWN: "no coordinated-trading detection exists in the engine,
and the trade records used here carry no trader or wallet field…
Volume alone is not evidence of coordination. What would close
the gap: trader-level clustering across wallets —
coordinated-trading detection is a later-milestone capability,
not built yet." (evidence refs 5). "Is the volume suspicious?" →
market section, 999 trades, PARTIAL lower bound, "no validated
signal exists… no conclusion is drawn about whether the volume
or trading activity is unusual or suspicious". PARTIAL / CURRENT /
EXACT / UNKNOWN labels are used consistently across the report
(item 6). No safety verdict, no risk score, no validated-signal
claim appears anywhere in the live replies.

### Item 12 — Deterministic fallback when Gemini is unavailable
**Verdict: PASSED (live, demonstrated by a real provider
failure). Classification: IMPLEMENTED AND VERIFIED.**
**Evidence:** Gemini failed live with a real HTTP 400 on every
question (item 7), and every reply fell back to the deterministic
report with the honest label and report-grounded, question-aware
content — never a fabricated answer (items 9–11). The live
failure path is therefore demonstrated by a genuine failure, not
by removing the key; the founder action contemplated in the
interim report (temporarily removing `GEMINI_API_KEY`) is no
longer needed for this item. The fallback itself behaved
correctly in every reply. Two presentation defects ride on it:
Defect 3 (banner) and Defect 4 (raw error JSON in the preamble).
**Code-grounded facts (VERIFIED, suite green):**
- `tests/backend/test_assistant.py::test_assistant_provider_failure_degrades_to_fallback`
  — a provider raising on `complete()` yields HTTP 200,
  `fallback: true`, a reply containing "failed", and report-grounded
  content (`131859.82` present).
- `tests/backend/test_provider_chain.py::test_gemini_api_key_alone_resolves_to_gemini`
  — `GEMINI_API_KEY` alone (no `LLM_API_KEY`) resolves to Gemini
  (D-32).
- `tests/backend/test_assistant.py::test_assistant_no_provider_deterministic_fallback`
  and `test_assistant_no_provider_replies_differ_by_question` —
  no-provider path returns distinct, section-filtered replies.
- `tests/unit/test_ai_providers.py::test_complete_with_tools_runs_one_round_then_final_answer`
  and `test_complete_with_tools_stops_after_max_rounds` — the tool
  loop is bounded; failure after a tool call never retries
  (mock-verified).
- Provider resolution in code: `src/tailproof/ai/providers.py:74`
  (`"gemini": ("GEMINI_API_KEY", "LLM_API_KEY")`); chain Gemini →
  Groq → deterministic in `get_provider` (~L430-439).
These are mocked-test facts, kept separate from live evidence.
**Live Groq verification is BLOCKED** — no Groq key provided; no
Groq account created; do not claim live Groq verified.

### Item 13 — Investigation, transcript, evidence and accounting persistence
**Verdict: NOT YET TESTED (second browser pass). Classification:
PARTIALLY IMPLEMENTED.**
**Supporting evidence (not a pass):** the fresh investigation
aa440eb7… was created, completed, and its report served; the
CoinGecko `/key` count is continuous across the check (5,037 →
5,088, no reset), which evidences the accounting counter did not
reset — but the ledger file itself
(`/app/evidence/accounting.json`) cannot be inspected from the
browser, so ledger survival is indirect evidence only and is
stated as such. What the second pass must establish: the two
pre-A1+B deployed JOB investigations
(`f72811d33a0645fdb2bc06f86bc30b27`,
`d7a890d53b9a4f7981f0113c78149f1e`, created 3 Dec 2026 10:03/10:06Z)
are still listed after the redeploy; the fresh investigation's
transcript survives a page reload; its evidence entries resolve.

### Item 14 — Restart / redeployment survival, where safely testable
**Verdict: NOT YET TESTED (restart occurred; survival evidence
pending). Classification: NOT YET TESTED.**
No restart was performed by this workstream (read-only; restarts
are founder-handled). The safely testable event HAS occurred:
the Railway redeploy that followed the A1+B push restarted the
api service, and the redeploy is confirmed landed (item 1).
Survival of the two pre-existing JOB investigations across that
restart is the evidence — it is exactly what the second browser
pass checks via `/api/investigations` (see §E). If they are
listed, this item passes; if they are gone, it fails and the
D-30/Postgres persistence claim is broken in production.

### Item 15 — Frontend behaviour at 360 / 768 / 1024 / 1280 / 1440 px
**Verdict: NOT YET TESTED. Classification: NOT YET TESTED.**
No browser pass at these widths has run. The first browser check
covered the default viewport only. A second browser pass is
required, reporting actual visual and interaction findings per
width (layout, overflow, KPI strip behaviour, assistant sheet vs
side panel, touch targets), not CSS or build checks — see §E for
the exact pass. Structural facts already verified in code by the
main agent: a real `md:` tier now exists (6 usages, was 0); the
side panel switches at `lg` (1024px); 0 `<Card` usages in the
report and home page; exactly one `AssistantPanel` instance.
None of that is viewport verification.

## B. Full test suite — re-run and transient-failure investigation

**Result (first Workstream A coordinator, repo `.venv`,
3 Dec 2026 ~12:10 WAT): 722 passed, 1 skipped, 1 warning in
108.92 s.** The 1 skipped test is the gated live-engine test.
The 1 warning is the pre-existing Starlette deprecation warning
(`httpx` with `starlette.testclient`; install `httpx2` instead).
This continuation did not re-run the suite: the code under test
has not changed since that run (only docs commits `1d2f325`,
`08ac15b` after `6deea60`), and re-running it would add no new
evidence. The suite result stands as verified for the `6deea60`
code tree.

**The transient failure — investigated, not glossed over.**
The A1+B coordinator's run reported **721 passed, 1 failed,
1 skipped**: the failure was
`test_live_vault_walk_net_delta_matches_investigation[Pnut]` with
`http.client.IncompleteRead`. It passed on a single re-run. The
main agent's own clean run before that was also 722 passed.
The first Workstream A coordinator's run is the third full run:
722 passed, 0 failed. Score across the three runs: 2 clean, 1
with a single transient failure that passed on re-run.

**Root-cause class: public-RPC transport flakiness (burst
connection drops), NOT a code defect.** Evidence:
- The failing test (`tests/integration/test_route_c_accuracy_live.py:179`)
  calls the public Solana RPC directly: `rpc.call(
  "getSignaturesForAddress", ...)` then `rpc.get_transaction(...)`
  for the Pnut vault walk. No fixtures, no mocks — live network.
- The client (`src/tailproof/providers/solana_rpc/client.py:102-141`)
  already retries `http.client.HTTPException` — which covers
  `IncompleteRead` (a large response cut mid-read) — up to
  5 retries (6 attempts) with exponential backoff, and requests
  gzip because a ~13 KB `getTransaction` response was cut mid-read
  on ~5/6 attempts without it (measured 2 Dec 2026). The retry was
  itself the fix for a live failure on the ACT pool
  (`tests/unit/test_route_c_accuracy.py::test_rpc_incomplete_read_retries_then_succeeds`:
  a 465-signature page, ~120 KB, cut mid-read; the client did NOT
  retry then and the probe crashed).
- The A1+B failure therefore means all 6 attempts failed inside
  one burst — the retry budget was exhausted by transport, not by
  logic. The client code measured 2 Dec 2026 that the public
  endpoint "drops connections in bursts" and that 3 retries still
  failed ~1 in 10 calls under load.
- No code changed between the failing run and the two clean runs,
  and the failure is non-deterministic and load-dependent — the
  signature of transport flakiness, not a deterministic bug.
- **Residual risk (stated plainly):** the 6-attempt retry mitigates
  but does not eliminate the failure mode. Any live-RPC-dependent
  test or measurement can still fail this way under a sufficiently
  long burst. Cohort-scale work must treat public-RPC live tests
  as flaky by design. No code fix is in scope for this read-only
  workstream; the failure mode is already documented in code,
  in the unit test above, and in this report.

## C. Code-grounded facts (verified, not live evidence)

- Provider chain and D-32 env resolution: verified in code and
  tests (see item 12). `GEMINI_API_KEY` alone resolves to Gemini.
- Model `gemini-3.8-flash`: verified real against Google's own
  model pages by the main agent (GA, released 2 Sep 2026,
  1,048,576-token context). Free-tier behaviour with the founder's
  key is proven only by the live call (item 7 — FAILED on the
  payload, not on the model or the key).
- Redesign structural facts (main agent, verified in code):
  0 `<Card` usages in `ReportView.tsx` / `app/page.tsx`;
  exactly one `AssistantPanel` instance
  (`InvestigationPage.tsx:183`); `md:` tier present (6 usages);
  stock `next.svg` / `vercel.svg` / `globe.svg` deleted from
  `public/`. These are build/code facts, not viewport evidence.
- JOB reference facts in the pushed code and evidence files are
  unchanged (MEDIUM, 17 pools, 999 trades PARTIAL, $131,859.82
  EXACT rules 2026-12-03.3, $53,796.66, FDV $6.24M, price
  $0.006365). Whether the DEPLOYED app reproduces them is item 6,
  now PASSED live (price/FDV moved as CURRENT values; historical
  figures unchanged).

### C.1 Defect 1 root cause — Gemini 400, verified in code
`backend/tools.py` puts `"additionalProperties": False` in all
four tool schemas (lines 197, 213, 230, 251 — OpenAI-style strict
schemas). `src/tailproof/ai/providers.py::_gemini_tools`
(lines 324–342) copies `function["parameters"]` verbatim into
the Gemini function declaration with no sanitisation. Gemini's
`generateContent` API rejects `additionalProperties` in function
declarations — exactly the live error (`Unknown name
"additionalProperties" at
'tools[0].function_declarations[0].parameters'`). The fix is to
strip `additionalProperties` (and any other Gemini-unsupported
fields) at the Gemini provider boundary; that work is owned by
the separate fix workstream (`fix/gemini-tool-schema`). No other
provider path is affected: the Groq/OpenAI path uses the schemas
as-is, which is valid for OpenAI-form tools.

### C.2 Defect 2 mechanism — hung investigation, verified in code
`backend/main.py:191–228` (`start_investigation`): the engine
runs in a daemon `threading.Thread` with **no timeout** —
`_run()` calls `runner(mint, pool)` unbounded — and the record
is written once as "running" and only updated on completion or
exception. There is no watchdog, no interim status write, and no
way for the record to leave "running" if the thread blocks. The
per-call transports ARE bounded (Solana RPC 30 s per call with
retries; CoinGecko transport with timeout and up to 5 retries),
so the hang is not a single unbounded HTTP call: the trigger is
UNKNOWN without server logs (candidates include retry-exhaustion
across many pages, a rate-limit backoff loop, or a thread-level
block). What is verified is the failure mode: once hung, the
investigation never errors, never times out, and disables the
assistant for that investigation indefinitely. The fix workstream
is investigating the trigger; a thread-level timeout and a
stale-"running" reaper are the evident mitigations.

### C.3 Defect 5 mechanism — evidence-refs duplication, verified in code
`src/tailproof/service.py:448–453` builds each liquidity
observation's `evidence_refs` as `["boundary tx {hash}", "pool
{address}", *("evidence {filename} sha256 {sha}" for each
evidence entry)]` — note the "evidence " prefix and **no mint
ref**. `backend/assistant.py::_section_evidence_refs` (lines
708–726) builds plain `"{filename} sha256 {sha}"` entries from
the record's evidence entries and, for the evidence question,
returns `entries + obs_refs` with no dedup: 5 plain + 7
(boundary tx, pool, 5× "evidence "-prefixed) = 12, the 5 files
duplicated in two formats, the mint absent because the engine
never adds it to the observation refs.

### C.4 Defects 3–4 mechanism — banner and error preamble
`web/components/AssistantPanel.tsx:347` shows "No language model
is configured for this deployment" whenever the reply is a
deterministic quote — including a configured-but-failing provider.
`backend/assistant.py` (fallback branch, ~L996–1000) prepends
`"All configured LLM providers failed ({'; '.join(failed_providers)}); falling back to the stored report."`
where `failed_providers` carries the raw provider exception
strings — i.e. the truncated Gemini error JSON reaches the user
verbatim. Both are presentation defects in the failure path;
the failure itself is honestly labelled and the fallback content
is correct.

## D. Founder decisions required

1. **Gemini fix merge + redeploy (blocks items 7–8).** The fix
   workstream is repairing Defect 1 in its own branch
   (`fix/gemini-tool-schema`). Merging it and redeploying are
   founder-handled (deployment is never done by the team). After
   redeploy, items 7–8 must be re-verified live with the same
   checks (volume question → `provider: "gemini"`,
   `fallback: false`, non-empty `tool_calls`).
2. **Hung investigation (Defect 2).** Root-cause trigger is
   unknown; it needs either server-log inspection or a
   reproduction. Decision: whether the fix workstream
   investigates the trigger now, or the team ships a timeout /
   stale-"running" mitigation and treats the trigger as an open
   item. Either way, do not treat the 3-of-4 success rate as a
   pass — a user-facing hang with no error is a real defect.
3. **Live Groq verification — still BLOCKED.** No Groq key has
   been provided; no Groq account was created. Decision: provide
   a Groq key for live fallback verification, or accept Groq as
   mock-tested only.
4. **Second browser pass (items 13–15).** No founder action is
   needed to run it — but if it shows the pre-existing
   investigations did not survive the redeploy, that is a
   production-persistence failure needing a founder decision on
   remediation. The pass specification is in §E.
5. **Revision field in `/health` (suggested, not blocking).** The
   deployed commit can only be proven by design/behaviour markers
   today. A commit-SHA field in `/health` would make item 1 a
   direct check. Small, safe, and worth doing with the next
   backend change.

## E. Next actions for this workstream

1. **Second browser pass — REQUIRED, not run by this workstream.**
   This workstream is a subagent and cannot operate a live
   browser; the parent agent must run it. Exact pass (read-only
   plus the investigation-form submissions already authorised
   for verification; no settings changes, no purchases):
   a. Open `/api/investigations` and record the full list: are
      `f72811d33a0645fdb2bc06f86bc30b27` and
      `d7a890d53b9a4f7981f0113c78149f1e` still present and
      completed? What is the status of `dc65ba556bc849b3b77c6849f193954f`
      now — still "running", failed, or completed late? What is
      the status of `aa440eb7c9ec487884b20011717af3f9`? (Items
      13–14.)
   b. Open the aa440eb7… investigation, reload the page, and
      confirm the assistant transcript (the Q3–Q7 questions and
      replies) survives the reload. (Item 13.)
   c. Viewport pass at 360, 768, 1024, 1280 and 1440 px on the
      home page and on the aa440eb7… report: actual visual and
      interaction findings per width — layout, horizontal
      overflow, KPI strip behaviour, assistant sheet vs side
      panel, touch targets, long mint-address handling. Screenshots
      per width. (Item 15.)
   d. Open `/api/health` and record the verbatim payload and the
      CoinGecko `used` count.
   e. If the pass shows the pre-existing investigations are gone,
      report it as a FAILED persistence check with the full
      listing as evidence.
2. **After the Gemini fix merges and redeploys:** re-run the
   item 7–8 checks live (volume question → `provider: "gemini"`,
   `fallback: false`, non-empty `tool_calls` with
   `get_market_overview`; evidence question → refs without
   duplication; copycat/coordinated-trading still UNKNOWN).
   That re-verification is a new Workstream A round, not an edit
   to this report's verdicts.
3. **No further action from this workstream.** The report is
   complete as far as it can be without a live browser. Return
   the file path and per-item summary to the main agent for
   verification and commit.

## F. Per-item summary

| Item | Verdict | Classification |
|---|---|---|
| 1 Deployed commit / revision | PASSED (markers; no hash exposed) | IMPLEMENTED AND VERIFIED |
| 2 Web → API → Postgres | PASSED | IMPLEMENTED AND VERIFIED |
| 3 Real investigation end-to-end | FAILED (intermittent hang) | PARTIALLY IMPLEMENTED |
| 4 CoinGecko retrieval + usage | PASSED (5,088/500,000; 15/investigation) | IMPLEMENTED AND VERIFIED |
| 5 Solana evidence + persistence | PASSED (acquisition/write); survival NOT YET TESTED | PARTIALLY IMPLEMENTED |
| 6 Findings vs limitations | PASSED | IMPLEMENTED AND VERIFIED |
| 7 Gemini live integration | FAILED (HTTP 400 additionalProperties) | IMPLEMENTED BUT NOT VERIFIED |
| 8 Gemini tool calling | FAILED (zero live tool calls) | IMPLEMENTED BUT NOT VERIFIED |
| 9 Follow-ups in context | PASSED (fallback path); Gemini path NOT YET TESTED | PARTIALLY IMPLEMENTED |
| 10 Evidence refs in replies | PASSED (subsets); minor duplication defect | PARTIALLY IMPLEMENTED |
| 11 Honest UNKNOWN / PARTIAL / NOT VALIDATED | PASSED | IMPLEMENTED AND VERIFIED |
| 12 Deterministic fallback | PASSED (live, via real failure) | IMPLEMENTED AND VERIFIED |
| 13 Persistence (investigations/transcript/evidence/accounting) | NOT YET TESTED | PARTIALLY IMPLEMENTED |
| 14 Restart / redeploy survival | NOT YET TESTED (restart occurred; evidence pending) | NOT YET TESTED |
| 15 Viewports 360/768/1024/1280/1440 | NOT YET TESTED | NOT YET TESTED |
| Full suite (12:10 WAT run) | 722 passed, 1 skipped, 1 warning | — |
| Transient RPC failure | Investigated: public-RPC burst flakiness, not a code defect | — |

**Headline:** the deployed product works as an investigation
engine — the redesign is live, the report is correct and honest,
the fallback is correct and honest, and persistence tooling is in
place. It does NOT yet work as an AI product: Gemini has never
completed a live call (Defect 1, blocking), and one in four
investigation attempts today hung with no error (Defect 2,
major). Items 13–15 remain untested pending the second browser
pass. Phase A1 + B cannot be called accepted until Defects 1–2
are fixed and re-verified live and the second browser pass
completes.

## G. Addendum — second browser pass results (3 Dec 2026, 11:19–11:26 UTC)

Added by the main agent from two live browser windows (Environment 2
then Environment 1). The pass was specified in §E above.

### Results

- **Item 13 — Persistence: PASSED.** `GET /api/investigations` at
  11:19 UTC returned exactly 4 investigations, all for the JOB mint.
  `f72811d3…` and `d7a890d5…` are present, completed, with their
  stated created times — both survived the redeploy. The home page
  Recent list matches the API exactly. The hung `dc65ba55…` is still
  "running" (~21 min after creation, no pool, no duration, no
  error) — the hang is unresolved, not cleared; that is Defect 2's
  evidence, not a persistence failure.
- **Item 13 — Transcript restore: PASSED within one browser.**
  On aa440eb7… the assistant panel showed all five exchanges before
  reload and the same five after reload and fresh navigation.
  QUALIFICATION (new finding): in a fresh browser profile the panel
  opens EMPTY — none of the five exchanges. The transcript is stored
  locally in the browser (localStorage), not restored from the
  server, so conversations do not follow the user across browsers or
  devices. The backend session record exists in Postgres, but the
  frontend does not fetch it. Recorded as a limitation (see Defect 7
  below); the within-browser reload criterion passes.
- **Item 14 — Restart / redeploy survival: PASSED for redeploy.**
  The redeploy restarted both services and the pre-existing
  investigations, evidence and sessions survived it. A standalone
  API restart (without redeploy) has not been directly tested.
- **Item 15 — Viewports: NOT YET TESTED (blocked in both
  environments).** The 360/768/1024/1280/1440 sweep could not run:
  both cloud browser windows are fixed at 1919×998 and give no way
  to resize (DevTools shortcuts, zoom, menus, window dragging all
  without effect; no resize control exists on the agent side).
  Remaining routes: a person resizing the browser window (takeover)
  or real-device testing. What WAS verified at 1919px: home page
  clean (no overflow, centred ~920px column); KPI strip in one row,
  no wrap/clipping; verdict banner fully visible; Identity, Findings,
  Liquidity and Evidence sections readable; pool composition strip
  NOW VISUALLY VERIFIED (segmented bar, lime segment for the 1
  measurable pool, full legend, D-19 caption — all visible); window
  coverage bar NOW VISUALLY VERIFIED (full-width lime bar, "999
  trades retrieved of a 1,000-trade fetch cap", window shown —
  renders correctly, no clipping); market metrics table in three
  readable columns.
- **Health (11:20 UTC, verbatim):**
  `{"status":"ok","version":"0.1.0","coingecko":{"used":5112,"limit":500000},"store":"postgres","database":{"status":"ok"}}`.
  CoinGecko counter rose 5,112 → 5,113 → 5,123 during the pass.
  The 5,113 → 5,123 rise (+10) occurred with no investigation
  submitted in that window — unexplained; open question, not
  attributed to any cause.
- **Transient outage:** the first reload during the transcript check
  returned a Railway 502 Bad Gateway ("Application failed to
  respond", Request ID VK-gC1CZSqybhChUO8poTA), persisted through a
  30-second wait, then recovered on the next reload (~1 min total).
  Cause unknown.

### New defects

- **DEFECT 6 — MAJOR. Assistant panel clipped at desktop width.**
  At 1919px the assistant panel runs off the right edge of the
  viewport: heading, intro, notice and message text cut mid-word;
  the page does not scroll horizontally and shows no horizontal
  scrollbar, so the right-hand part of every assistant message is
  unreachable. The sticky amber notice overlaps messages scrolling
  beneath it (the coordinated-trading reply bubble half-hidden).
  Reproduced in two separate browser windows at 1919px. Whether it
  occurs at other widths is untested. Passed to the fix workstream.
- **DEFECT 7 — LIMITATION (not yet classified as a defect).
  Transcript is browser-local.** Conversations persist across
  reloads within one browser but do not follow the user across
  browsers or devices. Passed to the fix workstream to evaluate:
  wiring restore from the server-side session vs accepting
  browser-local behaviour.

### Updated per-item summary (changes only)

| Item | Verdict | Classification |
|---|---|---|
| 13 Persistence | PASSED (investigations survive redeploy; transcript restores within one browser) | IMPLEMENTED AND VERIFIED, with the Defect 7 limitation |
| 14 Restart / redeploy survival | PASSED for redeploy; standalone API restart not directly tested | IMPLEMENTED AND VERIFIED for redeploy |
| 15 Viewports | NOT YET TESTED at 360/768/1024/1280/1440; 1919px partially verified (pool strip + coverage bar verified; Defect 6 found) | NOT YET TESTED |

**Updated headline:** the deployed product works as an investigation
engine and its persistence survives a redeploy. It still does NOT
work as an AI product (Defect 1, blocking), one investigation in
four hung with no error and the hung record is still unresolved
(Defect 2, major), and the assistant panel is unreadable at desktop
width (Defect 6, major). Viewports below 1919px remain untested.
Phase A1 + B still cannot be called accepted.
