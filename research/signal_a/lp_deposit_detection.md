# LP deposit detection investigation (track (b), 3 Dec 2026)

**Scope:** Raydium AMM V4 and PumpSwap, SOL-quote pools only (D-19 pilot
scope). Question: can the intervening-event detector demonstrate that
it identifies LP **deposits**, not only withdrawals? The founder's
requirement: a detector that identifies withdrawals but has not
demonstrated it can identify deposits is not a complete
intervening-event detector, and until completeness is established a
measurement must NOT be silently classified EXACT merely because no
deposit was found.

**Labels:** **VERIFIED** (ran it / read the primary source),
**INFERRED** (follows from verified facts; what would confirm it is
stated), **UNKNOWN** (cannot be established). All on-chain evidence
below was fetched live from the public Solana RPC
(`https://api.mainnet-beta.solana.com`) on 3 Dec 2026, $0 spent.
CoinGecko usage at the last check during this track: **4,262 /
500,000** (prior reading 4,206).

**Code:** `src/tailproof/liquidity/events.py` — the
discriminator-first vault-event classifier, walk-ordering and
walk-completeness checks. **Rules:**
`src/tailproof/liquidity/classifications.py`, version
**v2026-12-03.3** (D-21). **Tests:**
`tests/unit/test_lp_deposit_detection.py` (38 tests, all passing).
**Decision:** D-21 in `docs/DECISIONS.md`.

**Headline result:** deposit detection is now demonstrated for both
programs with real transactions, and the classifier is
discriminator-first — but the historical "zero LP events" claims rest
on shape-only classification, which has a VERIFIED blind spot in
mixed transactions. The seven EXACT classifications recorded under
D-20 therefore become APPROXIMATE as recorded (values unchanged)
until each pool's in-window transactions are re-checked with the
discriminator-aware classifier and the walk completeness is
attested. Details and the restoration path are in §6.

---

## Q1 — How LP deposits are represented on-chain (VERIFIED)

### PumpSwap deposit

Real transaction **`3Vx2b7bCFLGYfDjoEG4N6UXYd5HHDFH5WzoPDZEqorQ1D1Y7vAGYQ65TbkR3555TcrfugMTDyujdBK6xKQhQQ1Ko`**,
slot 471377609, blockTime 1795100292 (2026-11-19T14:58:12Z), err None.
A1 (CLAUDIA) pool `Fe7bpDYCs74GqiCUF14HwgUMToPKV1d9mDYVX5BTohFr`.
Its blockTime matches the CoinGecko `liquidity_events` 'add' event
timestamp to the second (VERIFIED cross-check; CoinGecko lists only
4 events for A1 while the LP mint has 8 signatures — see §2).

- Program `pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA` (Anchor).
  Top-level instruction #4, 15 accounts: [0] pool, [1] globalConfig
  `ADyA8hdefvWN2dbGGWFotbzWxrAvLW83WG6QCVXvJKqw`, [2] user
  `5X6aRgy8uuff8xZk77F1XYtyiJJChpkSbkWoCZBFTgN4`, [3] baseMint
  (CLAUDIA), [4] quoteMint (WSOL), [5] LP mint
  `9oN2o4RMwPQ1gWvommeCFgnFPwUo4HeZRWanXtH4HR8X`, [6] user base
  token account, [7] user quote (WSOL) account, [8] user LP token
  account, **[9] pool base vault (token), [10] pool quote vault
  (SOL)**, [11] Token program, [12] Token-2022, [13]
  `GS4CU59F31iL7aR2Q8zVS8DRrcRnXX1yjQ66TqNVQnaR`, [14] PumpSwap
  program. Log: "Instruction: Deposit".
- Discriminator (first 8 data bytes) `f223c68952e1f2b6` =
  `sha256("global:deposit")[:8]`. Args (exact, VERIFIED):
  `lp_amount` = 172,690,638 (= LP minted in base units exactly),
  `max_base` = 1,194,384,191 (≥ token deposited 1,182,558,605),
  `max_quote` = 99,215,299 (≥ SOL deposited 98,232,970 lamports).
- Vault deltas: SOL vault **+0.098232970 SOL**, token vault
  **+1,182.558605 CLAUDIA** (both up). LP minted 0.172690638 to the
  user's LP account. User's native SOL −99,751,810 lamports (=
  98,232,970 deposited + 1,513,840 rent + 5,000 fee — closes
  exactly). CoinGecko volume $14.79 is consistent.

### Raydium AMM V4 deposit

Real transaction **`4dA2R5u986jKnDHJ8rMKHBS1Vhd7DwvEmyCGmeHsTvm1htGxer5UJYWHpkPqQg3tMLhzUMkDy8yvB5z7ZMo5mNAg`**,
slot 476621420, blockTime 1796225831 (2026-12-02T15:37:11Z), err None.
ACT pool `B4PHSkL6CeZbxVqm1aUPQuVpc5ERFcaZj7u9dhtphmVX`.

- Program `675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8` (NOT
  Anchor: discriminator is the first data byte). Top-level
  instruction #3, 14 accounts: [0] Token program, [1] pool, [2]
  authority `5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1`, [3]
  openOrders `A58tgkNCUmgbBHLf7EUJmA8hNrJzqyhBoPvY5kjqAc7r`, [4]
  targetOrders `w3Jkzyk1oWRSunXeAtc7ALkZHUBrxXTmJ49cebSjyGF`, [5] LP
  mint `8xv9iqGoZoZojAzz9h8sRv6CcqbhtTvYuK4aYQW4yxiX`, **[6] SOL
  vault, [7] token vault**, [8] market, [9] user, [10] user base,
  [11] user LP token account, [12] user wallet, [13]
  `HVre3x22xrLCGNmVXB4QofFZvWUJsMBuMfM7zwfHx4X`. First data byte
  `03` = Deposit. Data (33 bytes), u64s after the tag:
  (511,256,045; 5,429,914,974; 1; 486,316,726) — `max_base`
  511,256,045 ≥ SOL deposited 498,786,386 lamports; `max_quote`
  5,429,914,974 equals the token deposited exactly; the last two
  u64s are UNKNOWN (recorded verbatim, not interpreted).
- Vault deltas: SOL vault **+0.498786386 SOL**, token vault
  **+5,429.914974 ACT** (both up). LP minted 0.294278068. User's
  ACT account 5,429.914974 → 0.

### Withdrawals (VERIFIED, for the complete detector)

- PumpSwap withdraw `LQ1TSwTfM6PmjM8mL9hKqTUCqqbfTNrk7y4ZJP6UmxV9kVPQHrj4VTAeGnksdXrS17Ju8p3eQXGLxNcRXoft8Lm`
  (I5, slot 476023077, blockTime 1796097603): top-level PumpSwap ix
  #3, 15 accounts, vaults [9]/[10], discriminator
  `b712469c946da122` = `sha256("global:withdraw")[:8]`, log
  "Instruction: Withdraw", LP burned, vaults **SOL −779.943253469 /
  token −10,095.465144** (both down), post-balances SOL 0.000000887
  / token 0.000037.
- Raydium withdraw `mDHQT6Q2MJjUjvw1otdMVvtYv8A9Hkh6LkS2YoGvxjqQjKhC4AepS9F3urfLsHbPZAdo1GUFXzNfnYfBoq2Gu8v`
  (ACT, slot 459029416, blockTime 1792455583): top-level Raydium ix
  #5, 22 accounts, vaults [6]/[7], first byte `04` = Withdraw,
  first arg = LP burned 40,360,939 base units exactly; vaults
  **SOL −0.063939954 / token −766.76534** (both down); LP account
  0.040360939 → 0.

### Layouts — the swap table must never be applied to LP instructions

| Program | Instruction | Pool | Vaults |
|---|---|---|---|
| PumpSwap | deposit / withdraw (15 accts) | [0] | **[9]/[10]** |
| PumpSwap | buy / sell / buy_v2 (17–26 accts) | [0] | [7]/[8] |
| Raydium AMM V4 | deposit (14 accts) / withdraw (22 accts) | [1] | **[6]/[7]** |
| Raydium AMM V4 | swap (17 accts) | [1] | [4]/[5] |
| Raydium AMM V4 | swap (18 accts) | [1] | [5]/[6] |

`route_c.py`'s comment claiming "Vault positions are also the vault
slots in the same programs' deposit/withdraw instructions" is
**VERIFIED FALSE for both programs**. `route_c.py` is track (a)'s
file — this track did not edit it; the coordinator should correct
the comment. Safety note: `_layout_for` never misinterprets LP
instructions in practice (Raydium LP counts 14/22 are not in the
swap table; a PumpSwap LP instruction matches the swap table by
count but the owner check fails loud because [7]/[8] are the user's
token accounts — `identify_vaults` raises `VaultIdentificationError`
on an LP transaction, so an LP transaction can never silently become
a boundary transaction; VERIFIED on the I5 remove transaction, and
covered by a test).

---

## Q2 — Vault-affecting transaction types: inventory and coverage

### The central finding: delta-shape-only classification misses LP events

Two real A1 transactions from the complete 8-signature LP-mint
census (VERIFIED):

- **`28EmYgXMJDFW5ar5…`** (2026-11-09T23:30:10Z): top-level
  PumpSwap **Buy** (ix #4, 26 accts, `66063d…`) AND top-level
  PumpSwap **Deposit** (ix #6, 15 accts, `f223c6…`) in one
  transaction. Net vault deltas are trade-shaped (SOL +0.089073136,
  token −1.856782), but **0.089486704 LP tokens were minted**.
  Shape-only says "trade"; the deposit is missed. (CoinGecko 'add'
  $7.71 corresponds to the deposit component.)
- **`3RPrzZe8YcM5hoDx…`** (2026-11-10T00:20:38Z): top-level
  PumpSwap **Withdraw** (ix #4, 15 accts, `b71246…`) AND top-level
  PumpSwap **Sell** (ix #6, 24 accts, `33e685…`) in one
  transaction. Net vault deltas are trade-shaped (SOL −0.086566936,
  token +0.603105999), but **0.089486704 LP tokens were burned**
  (LP account `EfH6eQzc4PzSY2sHWkWYrG2AhPN8zJCs4Ts2RdwB9MVu`
  0.089486704 → closed). Shape-only says "trade"; the withdrawal
  is missed. Its logs also contain "Instruction: Withdraw" — log
  matching alone is also unreliable.

**Consequence, stated precisely:** the historical L(T) VALUES are
unaffected (walks reconciled net deltas to endpoint balances, and
net deltas capture the balance effect), but the historical "zero LP
events" CLAIMS rest on shape-only classification and are weaker
than stated — a mixed deposit/withdrawal in-window would have been
labelled "trade". Hence EXACT requires discriminator-aware
classification (or a re-check), not shape-only absence.

### A1 LP-mint census (8 signatures total, all fetched and classified)

| Signature (prefix) | Time (UTC) | What it is |
|---|---|---|
| `2gzXesHDnraUbvf8` | 2026-10-07T01:44:30Z | CreatePool; vaults +67.405854117 SOL / +206,900,000 token (initial seed) |
| `28EmYgXMJDFW5ar5` | 2026-11-09T23:30:10Z | **Mixed buy + deposit** (above) |
| `3RPrzZe8YcM5hoDx` | 2026-11-10T00:20:38Z | **Mixed withdraw + sell** (above) |
| `3Vx2b7bCFLGYfDjo` | 2026-11-19T14:58:12Z | **Deposit** (§Q1) |
| `29UKTEnFk5K2` | 2026-11-19T22:18:46Z | Withdraw; SOL −0.0946 / token −1,230.71 (matches CoinGecko remove $13.79) |
| `2T4S9R14XQac` | 2026-11-08T11:48:38Z | Program `4wA3M1Wdwq8E1Aavr4KVnGJM79yYRagGndnhLX1B4FRY`, log "Instruction: ListMarket", vaults absent from balances (market-listing tx referencing the mint) |
| `3wcPDPkHh9Fm` | 2026-12-02T17:57:55Z | Success, NO top-level PumpSwap ix, zero vault deltas (programs `L2TExMFKdjpN9kozasaurPirfHy9P8sbXoAN1qA3S95` ×8 and `7gEoq4YMZyJiyiJ7fN72h7zSpmRNMGsQWFg2vVsAvt52` — unknown bot/aggregator programs referencing the LP mint) |
| `53i4TU2PT8hd` | 2026-12-03T02:02:11Z | **FAILED deposit attempt** (disc `f223c6…`, err InstructionError [4, Custom 1], zero vault deltas) |

CoinGecko `liquidity_events` listed only 4 events for A1 but the LP
mint has 8 signatures — **CoinGecko undercounts LP events
(VERIFIED)**. The LP-mint list is a useful cross-check, not a pure
LP-event list: each entry must be classified by
discriminator+deltas, not counted.

Raydium LP-mint page 1 (100 sigs, ACT): newest `4dA2R5u9…` (the
deposit, Dec 2), `2pBdST34s5q9BREG` (Nov 17, also a deposit, byte
3), `4fUwqsGoTEVYpfGeDUCN4xvnX2pVbwC42C7vufzVEP8Aq9RD7yT4J6n7uMU5o5yXjDS7bssRH1LF7Nb16Nt4eRgv`
(Nov 8, program `4wA3M1Wdwq8E1Aavr4KVnGJM79yYRagGndnhLX1B4FRY`,
log "Instruction: ListAmmMarket", no vault deltas — market-listing
tx, same program as A1's `2T4S9R14`), `mDHQT6Q2…` (Oct 20 withdraw,
byte 4).

### Inventory table (per program)

| Type | PumpSwap | Raydium AMM V4 | Current detector (shape-only walk) | Discriminator-aware classifier (`events.py`) |
|---|---|---|---|---|
| Swap (buy / sell / buy_v2 / sell_v2) | VERIFIED (`66063d…`, `33e685…`, `b817ee…`; `sell_v2` `5df6823ce7e940b2` computed, unobserved) | VERIFIED SwapBaseIn byte 9; SwapBaseOut byte 11 INFERRED | Recognised as trade by delta shape | `trade` (VERIFIED on JOB buy_v2, ACT multi-hop) |
| LP deposit | VERIFIED (`f223c6…`, §Q1) | VERIFIED (byte 3, §Q1) | **MISSED when mixed** with a swap; recognised only when both vaults up alone | `deposit` (VERIFIED, both programs) |
| LP withdrawal / remove | VERIFIED (`b71246…`, I5) | VERIFIED (byte 4) | **MISSED when mixed**; recognised only when both vaults down alone | `withdrawal` (VERIFIED, both programs) |
| Fee claim | Fees settle INSIDE swap txs (VERIFIED: `3RPrzZe8…` sell carries inner `GetFeesWithQuoteMint` calls from fee program `pfeeUxB6jkeY1Hxd7CsFCAjcbHA9rWtchMGdZ6VojVZ` plus micro-transfers to fee accounts); standalone fee pull UNKNOWN | `WithdrawPnl` byte 7 INFERRED to move vault balances (fees accrue in-vault; pool state carries `base_need_take_pnl` / `quote_need_take_pnl`); no byte-7 tx observed | A standalone fee pull would move both vaults down with no recognised AMM instruction → `unknown` (conservative) | `fee_claim` when byte 7 is seen; otherwise `unknown` |
| Protocol fee pull | No separate instruction observed | No separate instruction observed | UNKNOWN — would be `unknown` by the no-instruction rule | `unknown` (conservative) |
| Pool creation / initial seed | VERIFIED (`e992d1…` CreatePool, A1) | Not observed in this track | Both vaults up at creation — shape-only would call it a deposit; it is not an intervening event | `creation` (not an LP event) |
| Direct SPL transfer to a vault | No AMM instruction; vaults move | Same | Walk sees the balance change; shape-only would call both-up a "deposit" and one-sided a "trade" | `unknown` → classifier UNAVAILABLE (VERIFIED by synthetic test; see §Q3) |
| Failed transaction | VERIFIED: cannot change vault balances (state rollback; only fee payer's native SOL moves). Evidence: failed I5 tx `FgyvcgiK…` (err InstructionError [3, Custom 100], zero token-balance changes, only 5,300 lamports native SOL fee) and the failed A1 deposit attempt (zero vault deltas). Failed txs DO appear in signature lists (err set) — walks must check err/deltas, not mere presence. | Same | Shape-only with a zero-delta check handles them | `failed` (VERIFIED, both programs) |

**Unidentified inner instruction (PumpSwap):** discriminator
`e445a52e51cb9a1d`, 1 account
(`GS4CU59F31iL7aR2Q8zVS8DRrcRnXX1yjQ66TqNVQnaR`), 272–508 bytes of
data, appears in buy, deposit AND withdraw transactions; name
UNKNOWN (no Anchor name tried matches it — 40 candidates tried
including update/sync/collect/record/update_pool/collect_fee/
claim_fee). It never moves either vault, so it does not affect
classification; it is recorded in `unidentified_instructions`.

**Anchor sighashes computed** (`sha256("global:<name>")[:8]`):
deposit `f223c68952e1f2b6`, withdraw `b712469c946da122`, buy
`66063d1201daebea`, sell `33e685a4017f83ad`, buy_v2
`b817ee6167c5d33d`, sell_v2 `5df6823ce7e940b2` (computed,
unobserved), create_pool `e992d18ecf6840bc`, collect_fee
`3cadf767045d8230` and claim_fee `a9204f8988e84689` (guessed names —
do NOT treat as verified).

---

## Q3 — Deposits through paths the current detector does not cover

| Path | Verdict |
|---|---|
| **Jupiter aggregator deposits** | No deposit-via-Jupiter transaction exists: Jupiter routes swaps only (INFERRED). Jupiter swaps ARE covered — the pool instruction appears as an inner instruction and the detector scans inner instructions exactly as `route_c._all_instructions` does (VERIFIED on the JOB boundary tx, whose PumpSwap `buy_v2` is an inner instruction of a Jupiter top-level instruction `DF1ow4tspfHX9JwWJsAb9epbkA8hmpSEAtxXy1V27QBH`). |
| **Multi-instruction transactions** | COVERED (VERIFIED) — both real deposits are multi-instruction transactions (compute budget + ATA creates + deposit); the detector scans all instructions. |
| **Nested CPI deposits** | COVERED by construction (VERIFIED pattern on swaps; INFERRED for deposits — no real nested DEPOSIT transaction was observed, so the deposit case is demonstrated by a synthetic test, labelled synthetic, not by a real transaction). |
| **Direct SPL transfer to a vault** | NOT covered as a trade — correctly classified `unknown` (no AMM instruction for the pool + nonzero vault deltas → `unknown` → classifier UNAVAILABLE). This is the conservative design: a direct transfer can never be silently treated as a trade. (Synthetic test, labelled.) |
| **LP-mint signature list as cross-check** | VERIFIED as a feasible deposit detector for hot pools (see §Q4): surfaces LP events efficiently (8 signatures for A1's whole life vs ~105,000 vault signatures for the same span) but contains non-LP transactions (market listings, bot transactions, failed attempts, creation) — each entry must be classified by discriminator+deltas, not counted. |

---

## Q4 — Can the event walk reliably detect both deposits and withdrawals?

### Walk mechanics (VERIFIED where stated)

- `getSignaturesForAddress` rows carry `signature`, `slot`,
  `blockTime`, `transactionIndex`, `err` (VERIFIED on saved I5
  walk evidence and live pages). Ordering within a slot is by
  `transactionIndex` (VERIFIED: M3 slot 476066353 txIdx 93→161→169;
  ACT slot 476838700, eight vault transactions in one second, txIdx
  56–218). Pages are newest-first by (slot, transactionIndex)
  (VERIFIED on the PumpSwap walk page: sorted newest-first).
  `until` is EXCLUSIVE (VERIFIED, prior work).
- **Same-slot ordering:** determinable via (slot,
  transactionIndex) when present; ambiguous when transactionIndex
  is missing in a shared slot — the classifier must not yield EXACT
  then (see §Q5; covered by tests).

### Raydium walk test — VERIFIED: the vault walk surfaces the deposit

Walk on the ACT SOL vault from newest signature `3wS4B86YPHRkatUc…`
(blockTime 1796272656) with `until` = Nov 17 deposit signature
`2pBdST34…`, limit 1000: deposit `4dA2R5u9…` found on **page 5**
(cumulative 5,001 signatures), slot 476621420, txIdx 313, blockTime
1796225831, err None. ACT activity Dec 2–3 ≈ 260 signatures/hr.
Note: page 1 returned 1001 rows for limit=1000 (one extra row;
cause UNKNOWN, immaterial — pagination continued correctly); the
saved page has 1000 rows, 1000 unique signatures.

### PumpSwap walk test — NOT completed in-session (infeasible); deposit membership INFERRED, LP-mint route VERIFIED

Bounded walk on the A1 SOL vault (before = Nov 19 22:18 remove
signature, until = Nov 9 23:30 buy+deposit signature, limit 100):
page 1 = 100 signatures covering only Nov 19 22:03:39–22:18:38;
deposit NOT in page. Limit-1000 pagination: 6 pages × 1000
signatures covered only Nov 19 21:53:13–22:18:38 (~25 min for 6,000
signatures; ~240 signatures/min, bursty — pages 2–6 each covered
~1 min); reaching the Nov 19 14:58 deposit needs ~105,000
signatures ≈ 105 pages. The deposit's membership in the vault's
signature list is INFERRED from its accountKeys including both
vaults ([9]/[10], VERIFIED from the raw transaction) plus
documented RPC semantics (getSignaturesForAddress returns
transactions by accountKeys membership). The LP-mint list DOES
surface it (VERIFIED, 1 call, 8 signatures).

**Implication: for hot pools the vault walk is impractical as the
sole deposit check; the LP-mint cross-check is the feasible deposit
detector.**

### Public-RPC failure modes (VERIFIED, repeatedly)

- A limit-1000 `getSignaturesForAddress` page failed after all 6
  client retries with `IncompleteRead` (first A1 walk attempt).
- Limit-100 pages also needed walk-level retries (10–60 s sleeps,
  up to 6 attempts); a 1000-page fetch failed once with
  `RpcTransportError` then succeeded on retry.
- An A1 vault walk (limit 100, from Dec 3 back toward Nov 19) was
  killed by the investigator after ~12 min with zero pages
  completed — superseded by the LP-mint route. This is itself a Q5
  finding: burst failures are normal; a walk needs walk-level
  retries and a recorded completeness outcome.

---

## Q5 — Can incomplete RPC history ever yield EXACT?

**Before this track: yes, in principle.** The classifier
(v2026-12-03.1/2) trusted `intervening_check_performed=True`
blindly: there was NO walk-completeness field, so a truncated or
partial walk could present as a complete check. The only guards
were the live-test assertion `len(sigs) < 1000` and the I5
extra-page probe — both ad-hoc, not in `src/`.

**After this track (v2026-12-03.3): no.** Walk incompleteness is a
first-class input and downgrades the measurement (see §6). The
convention is documented in the classifier: negative flags
(`intervening_check_partial`) default to pass when absent; positive
attestations (`walk_complete`, `deposit_detection_verified`)
default to fail when absent. Demonstrated by tests (synthetic,
labelled): truncated walk / `walk_complete=False` → APPROXIMATE;
missing blockTime → APPROXIMATE; same-slot ambiguity →
APPROXIMATE with a bound, UNAVAILABLE without one; contradictory
walk evidence (complete claimed while truncated or errored) →
UNAVAILABLE.

There is NO committed walk/detector code in `src/` from prior
work — walks were ad-hoc probe scripts in `/tmp` (not committed)
plus live-test code using `rpc.call("getSignaturesForAddress",...)`
in `tests/integration/test_route_c_accuracy_live.py`. This track
adds the reusable classifier (`events.py`) and the walk helpers
(`order_vault_signatures`, `check_walk`); a production walk driver
that records `walk_complete` / `walk_truncated` / `walk_error` /
`walk_missing_blocktime` per walk is still to be written by the
coordinator's re-measurement work.

---

## Q6 — Classification-rule change (v2026-12-03.3) and before/after

### The change

`src/tailproof/liquidity/classifications.py`,
`CLASSIFICATION_VERSION = "2026-12-03.3"` (D-21). New rules, on top
of track (a)'s v2026-12-03.2 (D-20):

1. **Deposit-detection gate.** When `intervening_check_performed`
   is True, EXACT requires `deposit_detection_verified is True` —
   OR the empty-window exemption: `intervening_events` is an empty
   list AND `intervening_lp_events == 0` (the walk found no
   in-window vault transactions at all, so no event classification
   was needed — a deposit cannot occur without touching a vault).
   Otherwise → APPROXIMATE `deposit_detection_unverified`.
   The attestation is program-level and demonstrated, not asserted:
   a real deposit transaction for the pool's program, saved raw,
   classified `deposit` by the discriminator-aware classifier
   (`events.py` `DEPOSIT_DETECTION_ATTESTATIONS`: PumpSwap
   `3Vx2b7bC…`, Raydium AMM V4 `4dA2R5u9…`).
2. **Walk-completeness gate.** `walk_complete is False` /
   `walk_truncated is True` / `walk_error` non-empty /
   `walk_missing_blocktime` truthy → APPROXIMATE
   `walk_incomplete`; `walk_complete` absent while the check was
   performed → APPROXIMATE `walk_completeness_unverified`;
   contradictory `walk_complete is True` AND (`walk_truncated is
   True` or `walk_error`) → UNAVAILABLE
   `walk_evidence_contradictory`.
3. **§4 LP-event kinds extended** with `fee_claim`, `collect_fee`,
   `mixed`, `mixed_lp` (in addition to `deposit` / `withdrawal` /
   `add_liquidity` / `remove_liquidity` / `lp`). `unknown` /
   `unexplained` already → UNAVAILABLE (covers direct transfers).
4. Docstring (input contract, EXACT definition) and EXACT detail
   text updated. All other D-15/D-20 rules unchanged.

Note on provenance: the v2026-12-03.3 code was committed in
`b4f54a1` ("Track (a): classification reconciliation…") together
with track (a)'s v2026-12-03.2 work — the commit message names
only track (a), but the committed `classifications.py` already
contains the v2026-12-03.3 rules, and the working tree is clean
against it. This track's own commit adds the detector, tests,
evidence, this document, and D-21; it does not re-edit
`classifications.py`.

### Before/after — computed programmatically

Method: the fifteen corrected measurement dicts are track (a)'s
reconciliation constructions
(`tests/integration/test_classification_reconciliation_evidence.py`:
`_corrected_original`, `_measured_new_pool`, `_corrected_m3`,
`_corrected_i5`, `_unavailable`), as recorded — no new attestation
fields. "Before" is a copy of the current `classifications.py`
with only the v2026-12-03.3 additions stripped (gates removed,
kind tuple reverted, version relabelled v2026-12-03.2; verified no
`_add()` call references a new reason constant). Script:
`/tmp/lp_probe/before_after.py` (scratch, not committed). Baseline
is D-20's corrected tally **7 EXACT / 4 APPROXIMATE / 4
UNAVAILABLE**.

| Pool | Value (USD) | Before (v2026-12-03.2) | After (v2026-12-03.3) |
|---|---|---|---|
| JOB | 131,859.82 | EXACT | APPROXIMATE — `walk_completeness_unverified`, `deposit_detection_unverified` |
| ABR | 3,802,282.52 | EXACT | APPROXIMATE — same two reasons |
| GROKTIMUS | 84,453.72 | EXACT | APPROXIMATE — same two reasons |
| Pnut | 93,302.44 | EXACT | APPROXIMATE — same two reasons |
| ACT | 749,580.66 | APPROXIMATE — `same_second_ordering_ambiguity` | APPROXIMATE — + the two new reasons |
| A1 (CLAUDIA) | 65,865.05 | APPROXIMATE — `large_side_gap` | APPROXIMATE — + the two new reasons |
| A2 (CATE) | 325,756.07 | EXACT | APPROXIMATE — the two new reasons |
| A3 (ANSEM) | 35,446.26 | EXACT | APPROXIMATE — the two new reasons |
| M4 (KarenBench) | 175,011.88 | EXACT | APPROXIMATE — the two new reasons |
| M3 (Chadmas) | 32,070.13 | APPROXIMATE — `large_side_gap` | APPROXIMATE — + the two new reasons |
| I5 (ABR-duplicate) | 0.00028 | APPROXIMATE — `large_side_gap`, `intervening_check_partial`, `stale_boundary` | APPROXIMATE — + the two new reasons |
| L1 (OTIME) | — | UNAVAILABLE — `measurement_failed` | UNAVAILABLE (unchanged) |
| L2 (FOMOGUY) | — | UNAVAILABLE — `measurement_failed` | UNAVAILABLE (unchanged) |
| X1 (ACT/USDC) | — | UNAVAILABLE — `measurement_failed` | UNAVAILABLE (unchanged) |
| I4 (KarenBench curve) | — | UNAVAILABLE — `measurement_failed` | UNAVAILABLE (unchanged) |

**Tally: before 7 EXACT / 4 APPROXIMATE / 4 UNAVAILABLE → after 0
EXACT / 11 APPROXIMATE / 4 UNAVAILABLE. Values are NOT changed —
only labels, on the evidence standard.** (A2/A3/M4 do not qualify
for the empty-window exemption as recorded: their walks saw
in-window zero-delta/failed transactions, so event classification
was needed and the deposit gate applies.)

### Restoration path (for the coordinator / track (a))

An EXACT label can be restored for a pool only by attaching, to
that pool's measurement record: (a) `walk_complete=True` where the
walk's completeness is proven in the investigation record, and (b)
either `deposit_detection_verified=True` (program-level attestation
from this track) with a discriminator-aware re-check of the saved
in-window transactions, or the empty-window exemption where the
walk genuinely found no in-window vault transaction. Note D-19
already makes all fifteen inadmissible until re-measured with the
boundary Trade saved, so this reclassification changes recorded
labels, not cohort admission. No pool's classification was changed
silently: the change is the rule, applied uniformly and reported
here with the full before/after table.

### Expected breakage in other tracks' tests (reported, not fixed by this track)

The new gates break existing EXACT expectations whose fixtures
carry no attestation fields: `tests/unit/test_classifications.py`
(track (c)'s `_measurement()` baseline) and
`tests/integration/test_classifications_evidence.py` (constructed
corrected measurements for JOB/ABR/GROKTIMUS/Pnut), and possibly
track (a)'s reconciliation tests
(`tests/integration/test_classification_reconciliation_evidence.py`,
`tests/unit/test_classification_reconciliation.py`). This track did
NOT edit track (a)/(c) test files. The coordinator should decide
whether those fixtures gain the attestation fields (where the
underlying evidence supports them) or their expectations change to
APPROXIMATE. Exact failures are listed in the final report after
the affected tests are run.

---

## Remaining limitations (explicit)

1. **PumpSwap standalone fee pull: UNKNOWN.** Whether a
   standalone PumpSwap fee-pull transaction exists is unknown; any
   such transaction would move both vaults down with no recognised
   AMM instruction and be classified `unknown` (conservative).
2. **Raydium `WithdrawPnl` (byte 7) and `SwapBaseOut` (byte 11):
   INFERRED enum positions; no live transaction observed.** If
   the enum positions were wrong, the failure mode is conservative
   (unrecognised instruction + nonzero deltas → `unknown`).
3. **PumpSwap deposit walk membership: INFERRED, not directly
   verified by a completed vault walk.** The deposit is VERIFIED
   via the LP-mint list and its accountKeys; the ~105-page vault
   walk to it was not completed in-session. A completed vault walk
   to the deposit (or a bounded walk on a quieter pool) would
   close this.
4. **No nested-CPI DEPOSIT observed in the wild.** The nested
   case is demonstrated by a synthetic test only; the swap case
   (JOB boundary tx) is real.
5. **Unidentified PumpSwap inner instruction** `e445a52e51cb9a1d`
   (name UNKNOWN). It never moves a vault, so it does not affect
   classification, but its purpose is unestablished.
6. **LP-mint cross-check needs per-transaction classification.**
   The list contains non-LP transactions; counting signatures
   without checking err/discriminator/deltas would falsely count a
   failed deposit attempt (VERIFIED: `53i4TU2PT8hd…`).
7. **No CPMM/CLMM coverage.** Out of scope per D-19; only Raydium
   AMM V4 and PumpSwap SOL-quote are covered.
8. **No production walk driver yet.** `events.py` provides the
   classifier and the walk checks; a driver that pages
   `getSignaturesForAddress` with walk-level retries and records
   `walk_complete` / `walk_truncated` / `walk_error` /
   `walk_missing_blocktime` per walk is still to be written (by the
   coordinator's re-measurement work).
9. **`route_c.py`'s vault-slot comment is VERIFIED FALSE** (see
   §Q1) and was not corrected by this track (track (a)'s file).
10. **Deposit detection is demonstrated at the program level, not
    per pool.** The attestation says the METHOD detects deposits
    for the program; per-pool completeness still requires the
    walk-completeness attestation plus a discriminator-aware
    re-check of that pool's in-window transactions.

---

## Evidence files (new; write-once, under `evidence/route_c_validation_20261203/`)

| File | sha256 |
|---|---|
| `pumpswap_deposit_tx_3Vx2b7bC.json` | `1a8cf141918959cb913dca19fd96b17ee7a8662d0f5091481537ce61d02b07a8` |
| `raydium_deposit_tx_4dA2R5u9.json` | `e5a1ae7575fe040d04c8f26e49597564766ed841c364ee66573996264bd2d833` |
| `raydium_withdraw_tx_mDHQT6Q2.json` | `5659e7d9ad5e1b79eb066eca4e0a677253db04b894cc75da2244f2aadb55169a` |
| `pumpswap_mixed_buy_deposit_tx_28EmYgXM.json` | `62c1b7deff734d5163b867a0310bf235fc9af15f1c83c4c1d23d0aa40f48809a` |
| `pumpswap_mixed_withdraw_sell_tx_3RPrzZe8.json` | `6561ba372999d825bd1c0edc4b83f54ab319f2e778cd0ea491d856827d8eb285` |
| `pumpswap_failed_deposit_tx_53i4TU2P.json` | `673d6bcb2ad1d8416162395a2c8af02f12e40ce8c27e90361d740400075d280e` |
| `pumpswap_swap_buy_v2_tx_JOB.json` | `5b04c08b11161e0c99267041bad1c91382f77e09dbc516447eb68ecd1a3ace7e` |
| `a1_lp_mint_census.json` | `d43020185b1af2d416861c3ccd0032cb955cd6e02abe40a75e9a930118617f99` |
| `a1_lp_mint_signatures.json` | `a3ea4a33c09a1515812da4823aa0a5bf33cb933ed6fcff2943d2884a53534246` |
| `raydium_deposit_walk_signatures.json` | `a5c687e9a1e389f0c9122ae7cf5d87095dd29c1b6368ba908ae697c5a95fed96` |
| `raydium_lp_mint_signatures.json` | `5ff7c3b77bf38a304b579a9079a4099b396b74b41607593857ab7b74cc98b3ba` |

Pre-existing evidence reused (not duplicated): the I5 remove
transaction in `I5_firsthour_txs.json` / `I5_correction.json`; the
ACT multi-hop transaction in
`evidence/route_c_accuracy_20261202/ACT_multihop_tx_5foM9iCjg4.json`.

## Tests

`tests/unit/test_lp_deposit_detection.py` — 38 tests, all passing
(offline, no network):

- HISTORICAL EVIDENCE (real saved transactions): PumpSwap deposit
  → `deposit`; Raydium deposit → `deposit`; PumpSwap withdraw (I5)
  → `withdrawal`; Raydium withdraw → `withdrawal`; JOB buy_v2 swap
  → `trade`; ACT multi-hop swap → `trade` for the ACT pool only;
  mixed buy+deposit → `mixed` with LP event; mixed withdraw+sell
  → `mixed` with LP event; failed deposit attempt → `failed` with
  no LP event; failed I5 transaction → `failed`; Raydium walk page
  contains the deposit; LP-mint list surfaces the PumpSwap deposit;
  `identify_vaults` fails loud on the PumpSwap LP transaction;
  deposit-detection attestations name the real transactions.
- Walk ordering/completeness: same-slot ordering by transaction
  index (M3-style rows); missing transaction index / missing
  blockTime → ambiguous; `check_walk` complete on short last page
  and on extra empty page; incomplete at page cap and on error.
- SYNTHETIC (labelled): direct SPL transfer to a vault →
  `unknown`; both vaults up without an instruction → `unknown`;
  nested-CPI deposit → `deposit`; deposit for another pool →
  `unknown`.
- Classification rules v2026-12-03.3: zero deposits found without
  attestation → APPROXIMATE (the founder's requirement as a test);
  attested measurement → EXACT; empty-window exemption → EXACT;
  exemption needs walk completeness; truncated walk / walk error /
  missing blockTime → not EXACT; same-slot ambiguity → not EXACT;
  fee-claim and mixed kinds → UNAVAILABLE; unknown event →
  UNAVAILABLE; version stamp `2026-12-03.3`.
