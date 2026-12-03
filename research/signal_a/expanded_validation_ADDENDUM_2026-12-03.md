# Addendum — Queued re-measurement after the vault fix (coordinator, 3 Dec 2026)

Addendum to `research/signal_a/expanded_validation.md` (track (b)).
The original report is NOT rewritten; this addendum records what
happened to the three cases it queued for re-measurement.

## What was queued

- **L1 OTIME** and **L2 FOMOGUY** — Jupiter multi-hop boundaries
  through LaunchLab pools; vaults delta-matched from the raw tx by
  hand (INFERRED), manual boundary-time totals $2,109.65 / $14,600.23
  with 88%/94% side gaps.
- **I4 KarenBench bonding curve** — no WSOL vault; manual $7,610.10
  from native SOL + token vault.

## What the re-measurement found (VERIFIED)

Script `scripts/remeasure_queued_pools.py` (committed) runs the fixed
`identify_vaults` (commit `3e7ab60`) against the saved boundary
transactions, offline, no network calls, $0. Results in
`evidence/route_c_validation_20261203/remeasure_L1_L2_I4_20261203T041500Z.json`
(sha256 `e102e92f3bdef9431beb36607cd41aa768756b227dcf05dfc8f6941776239791`):

- **L1 — REFUSED.** No swap instruction names the pool; 0 SOL and
  0 token vaults among pool/authority-owned balances. LaunchLab
  instruction shapes are not in `_layout_for`.
- **L2 — REFUSED.** Same reason as L1.
- **I4 — REFUSED.** No swap instruction names the pool; 0 SOL and
  1 token vaults. Bonding curve: no WSOL vault exists (native SOL),
  so the two-sided vault model cannot apply.

## Consequence

The queue is closed, not by success but by a determined outcome:
**the vault fix covers Raydium AMM V4 + PumpSwap only.** LaunchLab
pools and bonding curves remain UNAVAILABLE under Route C as
implemented. Whether that is acceptable depends on a methodology
decision (D-17): either add LaunchLab instruction shapes (with the
LaunchLab IDL re-verified, the same way track (a) verified PumpSwap),
or define the pilot cohort to exclude LaunchLab pools and bonding
curves explicitly. Bonding curves additionally break the two-sided
USD valuation (59–94% side gaps) — a methodology decision, not a
measurement defect.

X1 ACT/USDC (Meteora) was never queued: CoinGecko `trades/range`
returns 400 and it is a USDC-quote pool outside Route C's SOL-quote
design. It needs a different source/method, not the vault fix.
