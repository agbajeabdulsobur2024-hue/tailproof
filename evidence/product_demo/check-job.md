# Tailproof check — `9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump`

> **CORRECTION NOTE (added 3 Dec 2026, Phase A1/D3 — the report below is NOT regenerated).**
> This artifact was generated 2026-12-03T07:51:47Z, before the walk-evidence
> limitation override existed in the code. Its §4 still carries the stale
> Route C limitation *"that check has not been done"*, which contradicts §6's
> finding. Current `src/tailproof/service.py:406-435` overrides that limitation
> text whenever the classifier returns EXACT: the intervening vault walk over
> (boundary, T] is then stated as complete, with rows examined and LP/unknown
> event counts. The correct statement for JOB is the one in the latest
> `evidence/checks/` run (`20261203T082911Z_check-9Pq7aLAb.md`, 08:29:11Z):
> *"Boundary-trade balance: liquidity seconds before T. The intervening vault
> walk over (boundary, T] is complete: 584 rows examined, 0 LP events,
> 0 unknown events — no vault-affecting event was found between the boundary
> trade and T."* Classification EXACT (rules 2026-12-03.3), boundary liquidity
> $131,859.82, and the walk evidence are unaffected. Do not quote the stale
> §4 limitation from this file; quote the 08:29:11Z run instead. The original
> text below is preserved unchanged as a historical record.

Generated (UTC): 2026-12-03T07:51:47Z
Verdict: **Checks run as described below; no risk conclusion is drawn.**

> Every liquidity measurement in this check classified EXACT under the current rules, and the identity is resolved. That states what was checked — it is not a safety claim, a numeric score, or a Signal A outcome (no signal is validated).

## 1. Token identity

- Mint: `9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump`
- Name / symbol (CoinGecko token endpoint, provider-supplied metadata — a matching name/symbol is NOT proof of identity): DogWifJob / JOB
- Decimals: 6
- Identity confidence: MEDIUM
- Launchpad hint (CoinGecko `launchpad_details`, hint only — verified wrong for JOB, never lineage proof): {'graduation_percentage': None, 'completed': False, 'completed_at': None, 'migrated_destination_pool_address': None}
- LaunchLab lineage: LaunchLab lineage is UNKNOWN: no verified linkage from a LaunchLab curve pool to a destination pool exists in the evidence available to this check. A destination is neither asserted nor ruled out.
- Claim: the token's identity is its mint address. No claim is made here that the token is original or authentic.

## 2. Pool overview

Discovered 17 pool(s) (9 base-side, 8 quote-side).

- `HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8` — JOB / SOL — program/launchpad: pumpswap — created: 2026-10-27T19:13:28Z — measurable candidate (D-19)
- `6rWq9TXFEZsdLAFd5ePBw7q4LwVQvJkK6AkfAskixacA` — JOB / JOB — program/launchpad: pump.fun bonding curve — created: 2026-10-27T23:55:17Z — identified, not measured — the token is the quote asset of this pool, not the base asset
- `B9MM4bJ4WKs5SWZqg7f6MeP4i4bpB7kJrhV6hHgnbVTB` — job / JOB — program/launchpad: pump.fun bonding curve — created: 2026-12-02T21:38:07Z — identified, not measured — the token is the quote asset of this pool, not the base asset
- `tYoPSeumYEAYmbvACHem9ZECGs44w3fEPGDeZiJfNUV` — JOB / JOB — program/launchpad: pump.fun bonding curve — created: 2026-12-02T21:45:07Z — identified, not measured — the token is the quote asset of this pool, not the base asset
- `C6TKiorZc6XT4Nh6vvj9kGceTTyMRY34CUefawtqbjgw` — JOB / SOL — program/launchpad: orca — created: 2026-10-28T01:24:03Z — identified, not measured — dex orca is outside the D-19 Route C measurement scope (Raydium AMM V4 / PumpSwap SOL-quote only)
- `J5XUyytCTjoeNKze7GQrNftzLCJYx5aY5VX4rAgpLjST` — JOB / SOL — program/launchpad: meteora — created: 2026-10-29T19:13:03Z — identified, not measured — dex meteora is outside the D-19 Route C measurement scope (Raydium AMM V4 / PumpSwap SOL-quote only)
- `CULF4cT5XpRRiDHc36fCp7vzmndtZ572MfaAtcZR5vDk` — DWH / JOB — program/launchpad: pump.fun bonding curve — created: 2026-11-05T14:08:22Z — identified, not measured — the token is the quote asset of this pool, not the base asset
- `EztZpbs2C3up6ohj6XkM9oVGY8KiPiKwUME9jQqRR43C` — Puppy / JOB — program/launchpad: pump.fun bonding curve — created: 2026-11-05T14:12:53Z — identified, not measured — the token is the quote asset of this pool, not the base asset
- `FELQQMh5USiaSGKWBxqLb3iFY6q7Sh8c3fE9io26JdTC` — JOB / JOB — program/launchpad: pump.fun bonding curve — created: 2026-11-30T16:27:37Z — identified, not measured — the token is the quote asset of this pool, not the base asset
- `EnYEM9YCBV3fLDbb4kYkEMWDdSgz6vfC5BLducncBnAN` — JOB2 / JOB — program/launchpad: pump.fun bonding curve — created: 2026-11-30T16:15:24Z — identified, not measured — the token is the quote asset of this pool, not the base asset
- `GDKUcB68w4154akJwsYBrh1bz2yNv7NEvzkdXj2WKyvS` — JOBLESS / JOB — program/launchpad: pump.fun bonding curve — created: 2026-11-05T09:05:49Z — identified, not measured — the token is the quote asset of this pool, not the base asset
- `2G7kr5bUGm2o3s32HuXHW1W1rnTZFw4EgXDfMLii7wSM` — JOB / USDC — program/launchpad: manifest — created: 2026-12-01T22:11:22Z — identified, not measured — dex manifest is outside the D-19 Route C measurement scope (Raydium AMM V4 / PumpSwap SOL-quote only)
- `Uz7KXYnnPVoZNdwt9MkKtVm39rgig2zcSyrQ32CbgEg` — JOB / SOL — program/launchpad: meteora-damm-v2 — created: 2026-10-28T01:06:32Z — identified, not measured — dex meteora-damm-v2 is outside the D-19 Route C measurement scope (Raydium AMM V4 / PumpSwap SOL-quote only)
- `FBues4vVQHQPWGdRPbJ9n5yTH1Jtd1Z5xyq8sWPjuzve` — JOB / SOL — program/launchpad: manifest — created: 2026-10-30T19:41:50Z — identified, not measured — dex manifest is outside the D-19 Route C measurement scope (Raydium AMM V4 / PumpSwap SOL-quote only)
- `GxTmE6dZZt79NF1G67ra7dNVbHi8QhaxCftWa3kvccYJ` — JOB / SOL — program/launchpad: pump.fun bonding curve — created: 2026-10-27T19:13:28Z — identified, not measured — dex pump-fun is outside the D-19 Route C measurement scope (Raydium AMM V4 / PumpSwap SOL-quote only)
- `BXTVU4WmxS79EJCwdfp7L9egrkaqAVMrgGigPBnQNdQt` — JOB / SOL — program/launchpad: manifest — created: 2026-10-28T01:45:50Z — identified, not measured — dex manifest is outside the D-19 Route C measurement scope (Raydium AMM V4 / PumpSwap SOL-quote only)
- `2BKNVmSEVoMVcUktzmjwquaysoVKyQ81ZUqZ6HRpBvDV` — JOB / SOL — program/launchpad: meteora-damm-v2 — created: 2026-10-27T23:46:50Z — identified, not measured — dex meteora-damm-v2 is outside the D-19 Route C measurement scope (Raydium AMM V4 / PumpSwap SOL-quote only)

## 3. Market activity

### Pool `HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8`

- Window: 2026-10-27T19:13 → 2026-10-28T19:13:28Z
- Trade count: 999 (PARTIAL — page-capped fetch, volume is a lower bound, not the window total)
- Window volume (USD): 53796.66289089655007565247499 (PARTIAL — page-capped fetch, volume is a lower bound, not the window total; data quality: ok)
- Current price (USD): 0.00636529715867528046852889507093076406111010199588247504696086496 — CURRENT, pool state at check time, never used as history
- Current FDV (USD): 6243865.19483192 — CURRENT, pool state at check time, never used as history
- Current reserve_in_usd: 281282.8013 — WARNING: current reserve_in_usd is unreliable on long-tail pools (verified: ABR $3.5B reserve vs $3.2k FDV). It is shown for completeness only and is never used as historical liquidity; historical liquidity must not be inferred from trading volume either.
- OHLCV: OHLCV not available in this check: hourly pool OHLCV is verified to work for Raydium pools only and returns empty for PumpSwap pools, and no OHLCV path was verified live for this pool. No OHLCV is synthesised or substituted.


## 4. Liquidity observations

### Pool `HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8`

- Boundary transaction: `52uZBtUyRxXG1B6u9S6i7YhmW1qHZuNFtpLsbSscMjYsrK2Wq796m9Wa2bW2bFL3nCA9iug2RA4cBV8iuM1aLYp` (horizon T: 2026-10-28T19:13:28Z)
- Boundary liquidity (USD, seconds before T — NOT proven exact L(T)): 131859.8152311924669298374029
- Side gap: 1.450401192055322914918573072%
- Data quality: ok
- Classification: **EXACT** (rules 2026-12-03.3)
- Walk complete: True; deposit detection verified: True; boundary verified on-chain-last: True; LP events in (boundary, T]: 0; unknown events: 0
- Limitation: Boundary-trade balance: liquidity seconds before T, NOT proven exact L(T). An intervening deposit/withdrawal between the boundary trade and T would change it; that check has not been done.
- Evidence: boundary tx 52uZBtUyRxXG1B6u9S6i7YhmW1qHZuNFtpLsbSscMjYsrK2Wq796m9Wa2bW2bFL3nCA9iug2RA4cBV8iuM1aLYp; pool HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8; evidence 20261203T075142Z_boundary-trade-HAUVBmNt-52uZBtUy.json sha256 848f027f843699f0f6ee7176cb6f775d5c2a110edf331d9add34d204a7db5e9d; evidence 20261203T075144Z_walk-page-HAUVBmNt-DdMN1AS2-p1.json sha256 37009abfb1cd86e9a2e4a7533b07adffeaf65999ad763935eb166e5861015bde; evidence 20261203T075145Z_walk-page-HAUVBmNt-DdMN1AS2-p2.json sha256 4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945; evidence 20261203T075146Z_walk-page-HAUVBmNt-58wMRxQs-p1.json sha256 36220760f1d7d862bb246aaddd1efddf629ae28b72e28d350117a64d8943453f; evidence 20261203T075147Z_walk-page-HAUVBmNt-58wMRxQs-p2.json sha256 4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945


## 5. Relevant on-chain evidence

- Boundary transaction for `HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8`: `52uZBtUyRxXG1B6u9S6i7YhmW1qHZuNFtpLsbSscMjYsrK2Wq796m9Wa2bW2bFL3nCA9iug2RA4cBV8iuM1aLYp`

## 6. Findings

- VERIFIED — token identity (mint): the mint address is the token's identity, with 9 base-side pool(s) returned by CoinGecko. Evidence: token→pools response for this mint. Limitation: name/symbol matching is not identity proof; no creation signature was available, so confidence is at most MEDIUM.
- OBSERVED — pool set: 17 pool(s) discovered, of which 1 are D-19 measurable candidates. Evidence: pool addresses listed in §2. Limitation: the search is provider-bounded; an incomplete search is not proof no other pools exist.
- VERIFIED — boundary liquidity for `HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8`: 131859.8152311924669298374029 USD at the boundary transaction `52uZBtUyRxXG1B6u9S6i7YhmW1qHZuNFtpLsbSscMjYsrK2Wq796m9Wa2bW2bFL3nCA9iug2RA4cBV8iuM1aLYp`, classified EXACT under rules 2026-12-03.3. Limitation: the boundary balance is the liquidity seconds before T as verified by the intervening walk; it is a measurement, not a safety claim.

## 7. Unknowns and limitations

- LaunchLab lineage is UNKNOWN (see §1). No destination pool is asserted or ruled out.
- The pool list is provider-bounded: an incomplete search is not proof no other pools exist, and pools outside the D-19 scope were identified but not measured.
- Current reserve_in_usd is unreliable on long-tail pools and is never used as historical liquidity; historical liquidity must not be inferred from trading volume.
- OHLCV was not available in this check (see §3).
- Verdict rule: when token identity is unresolved, required evidence is missing, a required retrieval fails, or any liquidity measurement is not EXACT, the verdict is INSUFFICIENT EVIDENCE; otherwise the verdict is a plain-language summary of the checks actually run.
- No signal is validated. This report contains no numeric score, no Signal A outcome, and no risk tier.
- A matching name/symbol is not proof of identity, and nothing here declares the token original or authentic.

## 8. Evidence references

- `20261203T075142Z_boundary-trade-HAUVBmNt-52uZBtUy.json` — sha256 `848f027f843699f0f6ee7176cb6f775d5c2a110edf331d9add34d204a7db5e9d` — boundary-trade-HAUVBmNt-52uZBtUy (boundary trade for pool HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8)
- `20261203T075144Z_walk-page-HAUVBmNt-DdMN1AS2-p1.json` — sha256 `37009abfb1cd86e9a2e4a7533b07adffeaf65999ad763935eb166e5861015bde` — walk-page-HAUVBmNt-DdMN1AS2-p1 (getSignaturesForAddress page 1 for vault DdMN1AS238XbjwWwX32AymdVtPwMRR9ELCtkRbj5N39D)
- `20261203T075145Z_walk-page-HAUVBmNt-DdMN1AS2-p2.json` — sha256 `4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945` — walk-page-HAUVBmNt-DdMN1AS2-p2 (getSignaturesForAddress page 2 for vault DdMN1AS238XbjwWwX32AymdVtPwMRR9ELCtkRbj5N39D)
- `20261203T075146Z_walk-page-HAUVBmNt-58wMRxQs-p1.json` — sha256 `36220760f1d7d862bb246aaddd1efddf629ae28b72e28d350117a64d8943453f` — walk-page-HAUVBmNt-58wMRxQs-p1 (getSignaturesForAddress page 1 for vault 58wMRxQsqXFpvDNw7sFru43U8StJD4P5jHh8d18AR7Ww)
- `20261203T075147Z_walk-page-HAUVBmNt-58wMRxQs-p2.json` — sha256 `4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945` — walk-page-HAUVBmNt-58wMRxQs-p2 (getSignaturesForAddress page 2 for vault 58wMRxQsqXFpvDNw7sFru43U8StJD4P5jHh8d18AR7Ww)

Jupiter link-out (not a swap): https://jup.ag/tokens/9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump (full mint shown)
