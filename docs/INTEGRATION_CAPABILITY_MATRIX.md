# Tailproof — Integration Capability Matrix

**Reconciled:** 6 Dec 2026 (master-closure workstream E) against
`main` HEAD `8554a5b` (32 routes — see `docs/API.md`) and the frontend
integration closure (`INTEGRATION_CLOSURE.md`, 6 Dec 2026 ~13:31 WAT,
branch `feat/proper-frontend`, HEAD `979eafa`).

**How to read it.** IMPLEMENTED (code exists) / CONNECTED (frontend calls
the correct backend capability) / FUNCTIONAL (the complete interaction
works) / VERIFIED (independent testing confirms it) / BLOCKED (a specific
external configuration or dependency prevents completion). Backend PASS /
Frontend PASS / Integration PASS are three different responsibilities;
only the third is the product. "Dev server" means verified through the
local dev server + bridge on stored records — not live-render verified
(D1, live-browser check, still owed).

**Branch warning:** the matrix describes the proper-frontend branch
(`979eafa`), which is NOT merged into `main`, NOT deployed, NOT pushed.
The deployed app serves `main` `8554a5b` with the OLD frontend. Nothing
in this matrix claims the deployed app has the proper frontend.

## The 17 capabilities

| # | Capability | IMPLEMENTED | CONNECTED | FUNCTIONAL | VERIFIED | Note (6 Dec 2026) |
|---|---|---|---|---|---|---|
| 1 | Investigation (`POST /api/investigate`) | Yes | Yes (home mint form → rewrite) | Proven at backend (run 3); NOT re-proven through this frontend build (deliberate — zero new CoinGecko calls) | Backend-level only | Submission path code-verified. A real investigation through the frontend build needs a fresh founder authorisation (~16 CoinGecko calls) once merged/deployed. |
| 2 | Investigation history | Yes | Yes | Yes (stored records load) | Yes (dev server) | |
| 3 | Investigation report | Yes | Yes | Yes (stored ABR/JOB) | Yes (dev server) | Figures exact: $3,802,282.52 EXACT, 39 pools / 28 measurable, 998 trades, $17,662.62 PARTIAL. |
| 4 | Evidence retrieval | Yes | Yes | Yes | Yes (dev server) | Jupiter links 200; Solscan 403 via sandbox curl (bot-wall, needs live browser). |
| 5 | Evidence exploration | Yes | Yes | Yes (M-09 locators now render) | Yes (dev server) | Slot 475844949, block time, both vaults render from the ABR record. |
| 6 | Assistant | Yes | Yes | Yes | Yes (dev server, after D-INT-1 fix) | Q1 200 in 9.53 s, follow-up 2.70 s, Groq, real tool calls. See `docs/ASSISTANT_ASYNC_TURNS.md` — turns over 120 s still 500 at the proxy (D-INT-2). |
| 7 | Assistant tools | Yes | Yes | Yes (M-05 trace now displayed) | Yes (dev server) | `interpretation` null on Groq turns (only set on deterministic path) — code-verified, unobserved live. |
| 8 | Comparisons | Yes | Yes | Yes (M-03 reuse) | Yes (dev server, live) | One comparison created live (JOB→ABR, 201, id 1f99e0d0…); reuse confirmed, total stays 1. M-01 OPEN (see below). |
| 9 | Agent tasks | Yes | Yes | Yes (live) — lifecycle exercisable | Verified live 7 Dec 2026 | `public_api_enabled: true`; external-key PAPI tests PASS (task lifecycle: create/get/progress/result/continue/cancel). |
| 10 | Task continuation/cancellation | Yes | Yes (wired) | Yes (live) — continuation/cancellation exercisable | Verified live 7 Dec 2026 | Same backend (public API enabled). Replan/continuation also unproven at backend level (no closable-gap run yet). |
| 11 | Monitoring subscriptions | Yes | Yes | Yes (live) — lifecycle exercisable | Verified live 7 Dec 2026 | Public API enabled; monitor worker deployed and running (live observation proven 7 Dec). |
| 12 | Monitoring events | Yes | Yes (list) | Yes (live) | Verified live 7 Dec 2026 | `GET /api/events/{id}` has no frontend caller (audit G8, agreed). |
| 13 | Authentication | Yes | Yes (rewrites + /signin + header) | Full login deployed (F3 closed) | Verified live | Sign-in verified live twice (6–7 Dec 2026); OIDC configured (issuer `tailproof.eu.auth0.com`). |
| 14 | Telegram identity linking | Yes (backend) | No web surface possible | BLOCKED on the `/link` round-trip (G7) | — | Needs a code issued for the real OIDC tenant via the HTTP route, then the founder sends `/link <code>`; not simulated in the frontend. `/link` round-trip never run live. |
| 15 | System health | Yes | Yes | Yes (live values) | Yes (dev server) | M-14: any-provider recognition. |
| 16 | LLM health | Yes | Yes | Yes (live values) | Yes (dev server) | Groq ok; `too_large_hits: 0`. |
| 17 | Persistence | Yes | Yes | Code-verified; reload-restore needs a browser | Partial | `tailproof.currentInvestigationId` write/read + transcript restore verified in code; transcript is a server resource (`GET /api/investigations/{id}/transcript`). |

## Mismatches M-01–M-14 (status at closure, reconciled 6 Dec)

| ID | Severity | Mismatch | Status |
|---|---|---|---|
| M-01 | Medium | "Explain the differences" answers from slot A only; UI claims it answers from the two stored reports | **OPEN — needs a product decision** (no frontend-only fix; comparison slots are set server-side only when `compare_tokens` executes). |
| M-02 | Medium | OIDC callback redirects to site root; only /signin handled the `auth` param | **FIXED + VERIFIED** (AuthReturnNotice on home). |
| M-03 | Medium | Every /compare?a=&b= visit POSTed a new comparison; fetchComparison had zero callers | **FIXED + VERIFIED** (reuse on exact same-order match; live: 1 record, reuse confirmed). `fetchComparison` now has a caller on this branch (`CompareView.tsx:668`); still zero callers on `main`. |
| M-04 | Low | 3 tools mislabelled in the assistant UI | **FIXED + VERIFIED**. |
| M-05 | Low–Medium | Backend returns plan/tool_results/interpretation/progress; frontend dropped all of them | **FIXED + VERIFIED** ("How this answer was reached" disclosure; interpretation null on Groq turns — code-verified only). |
| M-06 | Low | Candidate/measured confusion in two PoolCharts | **FIXED + VERIFIED** (at most one amber badge/dot, keyed to the measured pool). |
| M-07 | Low | Hard-coded "at most MEDIUM" vs the badge | **FIXED + VERIFIED** (renders only when confidence is MEDIUM). |
| M-08 | Low | Structured findings[], attribution, degraded-mode fields ignored | **FIXED + VERIFIED** (findings list, verbatim attribution; degraded notice code-level only — no degraded record exists). |
| M-09 | Low | BEI on-chain locators never shown | **FIXED + VERIFIED** (slot 475844949, block time, both vaults render). |
| M-10 | Low | Availability probe minted an orphan session per /signin visit | **FIXED + VERIFIED** (probe passes stored session id; residual: with no stored id the backend still creates one — needs a backend change). |
| M-11 | Low | Duplicate condition types allowed in monitoring form | **FIXED + VERIFIED** (code-level; form unreachable while gated). |
| M-12 | Low | Stale "endpoint hasn't landed" copy | **FIXED + VERIFIED** (removed). |
| M-13 | Low | Audit §3 coverage table overstates two routes | **CORRECTED in `docs/API.md` §9 (6 Dec 2026, B8)** — `GET /api/subscriptions/{id}` has no frontend caller on either branch; `GET /api/comparisons/{id}` has no caller on `main` but gained one on this branch via the M-03 fix. The audit document itself is a dated record and is not rewritten. |
| M-14 | Low | SystemStatus only recognised Groq | **FIXED + VERIFIED** (anyProviderOk). |

## Defects D-INT-1–D-INT-5 (status at closure, reconciled 6 Dec)

| ID | Severity | Defect | Status |
|---|---|---|---|
| D-INT-1 | High | Rewrite proxy `socket hang up` / ECONNRESET, hard ~30 s failure on slow upstreams | **FIXED + VERIFIED (with limitation).** `experimental.proxyTimeout: 120_000` in `web/next.config.ts` (frontend branch — NOT on `main`; ships with the frontend merge). 35 s stub: 500 in 30.02 s before → 200 in 35.01 s after. Limitation: no turn this session took >30 s, so ">30 s turn no longer 500s" was not directly re-proven live. |
| D-INT-2 | High | Assistant turns slow/variable server-side (2 s–180 s+) | **OPEN — backend/architecture** (async/polling needed; not a frontend fix). See `docs/ASSISTANT_ASYNC_TURNS.md`. |
| D-INT-3 | Medium | Deterministic fallback dumps the generic report for out-of-scope questions | **OPEN — backend** (stored transcript shows "What about BONK" answered with the ABR dump). |
| D-INT-4 | Low | A live Groq turn records `tool_calls: []` while citing tool facts | **OPEN — backend** (recording gap). |
| D-INT-5 | Observation | Groq 8k TPM rate limits hit during testing | **OPEN — provider constraint** (free/on_demand tier; $0 rules out a higher tier). |

## Acceptance verdict (unchanged from the closure)

**NOT YET ACCEPTED** as a complete product. The integration is proven for
the exercisable surface; the remaining acceptance blockers are:
live-browser visual + interaction verification (D1); M-01 (product
decision); Telegram identity linking (G7 — round-trip never run, blocked
on the founder's OIDC session id); D-INT-2; D-INT-3;
D-INT-4; M-13 (corrected in `docs/API.md` §9 by this refresh); M-10
residual; a real mint investigation through THIS frontend build (not
re-proven — deliberate, zero CoinGecko spend; proven at backend level in
run 3). Do not merge or deploy on the strength of the closure alone —
merge and deployment need separate founder approval, and the live-browser
check should land first.

## What changed in this reconciliation (6 Dec 2026)

- Backend route count corrected to 32 (the audit's "34" is wrong by two).
- M-13 corrected in `docs/API.md` §9 (this matrix records the correction;
  the audit document is a dated record).
- `GET /api/comparisons/{id}` caller status split by branch: caller on
  `feat/proper-frontend` (M-03 fix), none on `main`.
- D-INT-1's `proxyTimeout` fix noted as frontend-branch-only (not on `main`).
- Monitor-worker state added to capability 11: the worker is NOT deployed
  anywhere (live `/health`: `worker.status: "unknown"`, `tick_count: 0`).
- Run-3 / Groq re-proof evidence added to capabilities 1, 6, 7.
