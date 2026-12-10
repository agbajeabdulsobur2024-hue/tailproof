# R1 V2 validation report — genuine investigations (§10)

Branch `feat/readability-r1-risk-model`, model commit `db67172`
(builder + two V2-driven fixes; V1 58 tests incl. CASH golden).
Methodology: `R1-METHODOLOGY-PROPOSAL.md` (amended, founder D1).

## How V2 was run

- Token selection first, from real listings (GeckoTerminal trending /
  new / top-pools, keyless). Pre-screened free via Solana public RPC:
  mint/freeze authority from `getAccountInfo`, concentration from
  `getTokenLargestAccounts` (rate-limited, partial), extensions from a
  raw-byte TLV parse at offset 166 (the authority — see the pre-screen
  correction below). 0 CoinGecko-key calls spent on discovery.
- Investigations through the live product (`POST /api/investigate` on
  `https://tailproof-production.up.railway.app`, poll
  `GET /api/investigations/{id}` until completed/failed). Each record's
  JSON saved under `evidence/r1-validation/`. The R1 builder was applied
  to each report offline; the expected assessment was hand-computed from
  the record's raw evidence fields BEFORE comparing with the model output.
- Spend is tracked by per-record `coingecko_calls_this_run` only.
  `/health` deltas are polluted by concurrent lanes and known to
  under-count (R3 discrepancy) — they are reported for context, never
  used as the V2 total.

## The set (completed genuine investigations)

| # | Token | Mint | Investigation | Build | CG calls | Dur. | Expected (hand-computed) | Model output | Match |
|---|-------|------|---------------|-------|----------|------|--------------------------|--------------|-------|
| 01 | CASH | `CASHx9KJUStyftLFWGvEVf59SGeG9sh5FfcnZMVPCASH` | `dc5def94cebb49a496de2f35ca868f8d` | ac86f39e | 67 | 394.6s | High risk / not_established / limited (row 1; M=2, R=1) | High risk / not_established / limited | YES (after 2 fixes) |
| 03 | FIGHT | `2LyCECCnaGtYQxhxowFkn6gaGgzDew8Fw2jt9sGH1DrM` | `d960a7157c064396b9da21c8f9681407` | ac86f39e | 81 | 32.6s | Inconclusive / not_established / limited (row 5 X2; M=0, S=2, R=3) | Inconclusive / not_established / limited | YES |
| 04 | QEPE | `A5uLjxNRJEJeR7gUGYGJJePXkFC6Wijq7neJnh3s5AaL` | `9cae07c5a0b24039817e8f442e814072` | ac86f39e | 78 | 331.1s | Inconclusive / not_established / limited (row 5 X2; M=0, S=1, R=3) | Inconclusive / not_established / limited | YES |

- CASH: mint + freeze authority present VERIFIED (A1+A2 Material, two
  independent mechanisms) → row 1 High risk. Extensions audit complete,
  all four restrictive absent (default account state present-initialized,
  not frozen) → R=1; direction not_established (genuinely mixed, §7);
  X3 sentence served. Coverage {0, 72, False, 2}. Verdict INSUFFICIENT
  EVIDENCE — the methodology defines no verdict gate (observed
  consequence of the spec as written, not a defect).
- FIGHT: census complete, 7 holders — top-10 100.00% and largest
  non-vault 99.51% (both Significant B); mint/freeze disabled + clean
  audit → R=3; flow 0/10 outflow-only → no C1. Row 5 X2 Inconclusive.
  Identity HIGH, 0/1 pools, volume partial.
- QEPE: census complete, 4,265 holders — top-10 24.58% (Noting, just
  below the 25% threshold), largest non-vault 8.66% (Significant B);
  R=3; flow 0/10. Row 5 X2 Inconclusive. Identity MEDIUM, 0/111 pools.

## Failed attempts (kept as provenance, NOT in the set)

| # | Token | Investigation | Failure |
|---|-------|---------------|---------|
| 02 | MU | `dcad0229ad64441a937c68bfadbcf913` | 600s engine timeout, no report |
| 05 | Fartcoin | `a0ac6e969c4d4dfd926d0a55950e26d6` | Service restart mid-run (deploy ac86f39e → 333cae9e) |
| 06 | USDT | `527a1c2077dd49a9955ea979f5268a92` | 600s engine timeout, no report |
| 07 | USDC | `8d3bffcae96245f3bb606d5ed76ee86e` | 600s engine timeout, no report |
| 08 | SI | `3e6acaf2f5d0402cb3be8d30f3c0e907` | Service restart mid-run (110.9s in) |
| 09 | STONK | `5bbe6a734476491f9f885b0fc620ab06` | Service restart mid-run (501.0s in) |
| 10 | SI (retry) | `57f54dad7c5e4424933a9d08646bcc5e` | Service restart mid-run (424.8s in; main moved eba04b3f → 8ade577b) |

Two environmental findings, both outside the model:
1. **The engine's 600s per-run cap binds on large tokens.** MU, USDT,
   USDC all timed out with no report. Large established tokens cannot
   currently be validated end-to-end through the live path.
2. **Phase 2 landing deploys interrupt in-flight investigations.**
   Four runs (Fartcoin, SI ×2, STONK) were killed by service restarts
   as main moved ac86f39e → 333cae9e → eb95285a → 1abfe349 → 2f34d167 →
   eba04b3f → 8ade577b during the V2 window. The SI retry was started
   immediately after a deploy landed (the widest available gap) and
   was still interrupted 424.8s in. No further retry was attempted:
   the landing was still deploying at 21:29 WAT and the window does
   not exist tonight. The restrictive-extension class therefore stays
   unvalidated on a genuine record.

## Model defects found on genuine records (fixed, V1 tests added)

1. **CASH `dc5def94` — default-account-state initialized treated as
   restrictive.** `_r1_all_restrictive_absent` returned False for any
   present `default_account_state` entry, so a complete audit with the
   extension present-initialized never counted as reassuring R3 (R 0
   instead of 1). Per §2 A6 the restrictive case is
   `details.state == "frozen"` only. Fixed; the audit finding is now
   reassuring, direction becomes not_established per §7, X3 sentence
   served. Assessment unchanged (row 1). V1:
   `test_default_account_state_initialized_is_not_restrictive` +
   CASH golden test.
2. **CASH `dc5def94` — summary served the 0-pool sentence twice.**
   The verdict reason and the liquidity gap's detail are the same
   sentence; the risk-branch `why_caution` included both. Dedup added
   (gap details are dropped when they repeat the verdict reason or a
   driving finding). No change to either golden JOB summary. V1: CASH
   golden test asserts the sentence appears exactly once.

No other mismatch was found in the three completed records. The model
matched every hand computation exactly after these two fixes.

## Coverage of the §10 evidence classes

| Class | Covered? | Evidence |
|---|---|---|
| Authority present (mint and/or freeze) | YES ×1 | CASH (both present) |
| Restrictive extension present | NO | None found completed; SI is the carrier (retry owed) |
| Authority absent with complete audit | YES ×2 | FIGHT, QEPE (both authorities disabled + clean audit) |
| High concentration (above a §2 threshold) | YES ×2 | FIGHT (top-10 100%, largest 99.51%), QEPE (largest 8.66%) |
| Low concentration | PARTIAL | QEPE top-10 24.58% (Noting, just below threshold); no diffuse-holder case completed |
| Complete volume | NO | All three completed records have partial volume (0 pools measured) |
| Partial volume | YES ×3 | CASH, FIGHT, QEPE |
| Identity HIGH | YES ×1 | FIGHT |
| Identity MEDIUM | YES ×2 | CASH, QEPE |
| Genuine §11 conflict | NO | Zero `disagree` outcomes across all three records |

## Assessments exercised on genuine records — and those NOT

- Row 1 High risk: exercised (CASH).
- Row 5 Inconclusive (X2): exercised (FIGHT, QEPE).
- Row 2 Elevated risk, row 3 Caution advised (single Material), row 4
  Caution advised (Significant + R=0), row 6 top assessment, row 7
  Inconclusive: **NOT exercised on any genuine record — they remain
  unvalidated in the real world.** Synthetic V1 tests cover them; per
  §10 that does not establish real-world validity, and this report
  does not claim otherwise.
- No record in the set produced a measured pool (0 measured in all
  three), so row 4's complete-check path, the C3 gates, and the top
  assessment have no genuine evidence at all. Row 6 is additionally
  unvalidatable on today's engine (the §4 M2 facts — liquidity lock,
  deployer share — are always UNKNOWN, so the C3 gate "no material
  UNKNOWN" cannot pass on a genuine record; stated in the builder
  comments and in §10 V1, where row 6 is exercised only on a synthetic
  future-engine record).

## Spend

- Confirmed per-record total: **226 calls** (CASH 67 + FIGHT 81 + QEPE 78).
- Guard basis: 266 (226 + 40 allowance for MU's failed run, whose record
  carries no counter). Failed runs (Fartcoin, USDT, USDC, SI, STONK)
  consumed an unknown number of calls — their records carry no counter
  either, and `/health` cannot attribute them (see below). This is
  disclosed, not hidden: the true V2 window spend is 226 confirmed plus
  an unquantified failed-attempt spend.
- `/health` CoinGecko used: 11,431 at lane start → 15,093 at 21:10 WAT
  (+3,662). Concurrent lanes' live verifications dominate that counter;
  it is not usable for V2 accounting.
- The SI retry (attempt 10) was made and failed on a restart; no
  further retry was attempted. Confirmed spend stays 226.

## Pre-screen correction (applies to the whole lane)

Solana `getAccountInfo` jsonParsed `extensions` is NOT a reliable record
of the Token-2022 TLV extension area: it lists `permanentDelegate` +
`transferHook` for CASH while the raw TLV bytes (offset 166) contain
neither — verified live twice, and the engine's own audit agrees with
the raw bytes exactly. The raw-TLV parse is the authority for extension
pre-screening. All 25 small new-pool T22 mints checked carry only
`metadataPointer` + `tokenMetadata`. SI is the only genuine
restrictive-extension carrier found (transferFeeConfig, type 1).
