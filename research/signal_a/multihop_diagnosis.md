# Multi-hop Raydium vault discovery — initial diagnosis

**Date:** 3 December 2026
**Track:** (a) Diagnosis + multi-hop Raydium vault discovery fix
**Status:** diagnosis only — no code changed yet (this commit).
**Labels:** **VERIFIED** (ran it / read the primary source),
**INFERRED** (follows from verified facts; what would confirm it is
stated), **UNKNOWN** (cannot be established).

## 0. Bottom line

`find_vaults` identifies vaults by **owner + mint only**. That is
enough when a transaction touches one pool, but the Raydium AMM V4
authority (`5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1`) owns the
vaults of **every** Raydium AMM V4 pool, so any Jupiter multi-hop
route through two Raydium pools puts **two** authority-owned WSOL
balances in `meta.postTokenBalances` and the function refuses.
**VERIFIED:** running the current code on the real multi-hop
transaction `5foM9iCjg4…` (ACT, saved evidence) raises
`VaultIdentificationError: ... found 2 SOL and 1 token vaults` for
both pools in the route. The fix is vault-by-address identification:
bind each vault to its pool through the pool's own swap instruction
in the transaction, then verify the bound vaults against
`postTokenBalances` (owner + mint). The evidence needed for that
binding exists in the transaction already — the current code simply
never reads the instructions.

## 1. What the code does today

`src/tailproof/liquidity/route_c.py::find_vaults` (lines 126–169)
scans `meta.postTokenBalances` and keeps every balance whose
`owner` is the pool account (PumpSwap semantics — the pool owns its
vaults) or the Raydium AMM V4 authority, and whose `mint` is WSOL or
the target token mint. It then requires exactly one WSOL vault and
exactly one token vault. `measure_boundary_liquidity` (line 241)
calls it after fetching the boundary transaction via public RPC
(`getTransaction`, `maxSupportedTransactionVersion: 1`).

The rule is correct for the five measured pools: each boundary
transaction touches exactly one pool, so owner+mint is unambiguous
there. It is also deliberately fail-loud: ambiguity raises
`VaultIdentificationError` (a `MissingDataError`) instead of
guessing, so the defect costs coverage (missing data), never a
wrong value.

## 2. Exact refusing code path

**File:** `src/tailproof/liquidity/route_c.py`
**Function:** `find_vaults(tx, pool_address, token_mint)`, lines 126–169.
**Refusing lines:** 162–168:

```python
if len(sol_vaults) != 1 or len(token_vaults) != 1:
    raise VaultIdentificationError(
        f"expected exactly 1 SOL vault and 1 token vault for pool "
        f"{pool_address}; found {len(sol_vaults)} SOL and "
        f"{len(token_vaults)} token vaults among pool/authority-owned "
        "balances"
    )
```

The candidate collection that feeds it is lines 139–161: the owner
set is `{pool_address, RAYDIUM_AMM_V4_AUTHORITY}` (line 139) and
there is no use of the transaction's instructions anywhere in the
function — no read of `transaction.message.instructions` or of
`meta.innerInstructions`. Address resolution for the balances is
`_account_address` (lines 115–123), which maps `accountIndex` onto
`transaction.message.accountKeys` only (see §5 for its second,
latent defect).

**Reproduction (VERIFIED, this session, repo `.venv`):**

```
$ python -c "find_vaults(tx_5foM9iCjg4, pool=B4PH…, mint=GJAF…)"
VaultIdentificationError: ... found 2 SOL and 1 token vaults ...
$ python -c "find_vaults(tx_5foM9iCjg4, pool=EwDa…, mint=4kJw…)"
VaultIdentificationError: ... found 2 SOL and 1 token vaults ...
```

Both pools in the same route refuse, for the same reason.

## 3. Why it refuses — the failing transaction, read directly

Transaction `5foM9iCjg4…` (slot 296675469, blockTime 1729424191,
version 0; `evidence/route_c_accuracy_20261202/ACT_multihop_tx_5foM9iCjg4.json`,
`result` object) is a Jupiter `SharedAccountsRoute` (top-level
instruction 3, program `JUP6LkbZbjS1jKKwapdHNy74zcZ3tLUZoi5QNyVTaV4`)
that routes ACT → SOL → a second token. The user sells ACT
(`GJAFwWjJ3vnTsrQVabjBVK2TYB1YtRCQXRDfDgUnpump`, 6,251.84 units)
for SOL in Raydium pool `B4PHSkL6CeZbxVqm1aUPQuVpc5ERFcaZj7u9dhtphmVX`
(the ACT pool), then spends that SOL in Raydium pool
`EwDaM7Nup7S3yAz3m7Ni6JAznLLA1sWiqGV8tc8avQXk` to buy token
`4kJwwTMiUXPrU4K8c9AMxBTaAWkh4MUnXWoWqig7pump`.

`postTokenBalances` contains four authority-owned vault balances:

| accountIndex | address | mint | owner | post balance |
|---|---|---|---|---|
| 14 | `3p4g779bBFKvcKEJJSMofm5uvxCAkoM8KkMDhXzQFo55` | GJAF… (ACT) | `5Q54…` | 31,363,840.162034 |
| 16 | `EbD6DssjaFdV1NyJkNcfJy545g2ATbHKnG515FwC1X6Z` | WSOL | `5Q54…` | 2,356.54774341 |
| 17 | `8mXxnbZGq9zLqqbS925fgnBhtDGArqBkPnq2zL11LziN` | WSOL | `5Q54…` | 106.845426785 |
| 18 | `96X7x4QZjzdmgYi2TQUNbisbbvgQviRChyBjFW3P9Hy5` | 4kJw… | `5Q54…` | 844,763.795342 |

The correct vaults for the ACT pool (`B4PH…`) are `EbD6…` (SOL)
and `3p4g…` (ACT); the correct vaults for the second pool
(`EwDa…`) are `8mXx…` (SOL) and `96X7…` (4kJw). **VERIFIED** from
`preTokenBalances` deltas: `EbD6…` −0.468656193 SOL /
`3p4g…` +6,251.840188 ACT (trade-shaped, matches the accuracy
investigation §4 correction), and `8mXx…` +0.468656193 SOL /
`96X7…` −844,763.795342 4kJw. The two SOL vaults are
indistinguishable by owner+mint — only the instruction that moved
each one tells them apart. The token side happens to be unique
here (only one GJAF balance), so the failure is entirely the
duplicated WSOL side; a route through two pools sharing the
*token* mint (or two hops in the same token) would duplicate the
token side too.

**Why "pick the first" would be wrong:** the two SOL vaults differ
by ~22× in size (2,356 vs 107 SOL). Picking the wrong one would
corrupt L(T) by ~$350k at the boundary trade's SOL price. The
fail-loud behaviour is correct as a stopgap; the fix must not
replace it with a silent heuristic.

## 4. What evidence the code lacks — and where it already exists

The transaction already contains the pool↔vault binding; the code
never reads it:

- **Inner swap instructions.** Under top-level instruction 3
  (Jupiter), `meta.innerInstructions` index 3 holds two Raydium
  AMM V4 swap instructions (program
  `675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8`), one per hop,
  each with 17 accounts. **VERIFIED layout (Raydium AMM V4 swap,
  from this transaction and the ACT/Pnut boundary transactions,
  §6):** `accounts[1]` = pool, `accounts[2]` = the `5Q54…`
  authority, `accounts[4]` = first vault, `accounts[5]` = second
  vault. Hop 1: pool `B4PH…`, vaults `EbD6…` / `3p4g…`. Hop 2:
  pool `EwDa…`, vaults `8mXx…` / `96X7…`. Which of the two vaults
  is SOL vs token is determined by the balance mint, not by
  position — position 4 is WSOL in both hops here, but pool
  coin/pc orientation is not guaranteed in general, so the fix
  must classify by mint after binding by address.
- **The trap: the Jupiter top-level instruction must NOT be used
  for this.** The `SharedAccountsRoute` instruction's account list
  (49 accounts) concatenates **both** hops' full account lists —
  it contains both pools and all four vaults. Any
  "pool appears in an instruction → take that instruction's vaults"
  rule applied to the top level would still be ambiguous. The
  disambiguation must come from the **inner swap instructions of a
  known AMM program**, one instruction per pool, never from an
  aggregator instruction. **VERIFIED** by reading the top-level
  account list of this transaction.
- **Balance verification still applies.** After binding by address,
  each candidate vault must still be checked in
  `postTokenBalances`: the balance entry for that address must have
  owner ∈ {pool, `5Q54…`} and mint ∈ {WSOL, target token mint},
  exactly one of each mint. A layout-derived address with no
  matching balance entry, or with a mismatched mint/owner, is a
  loud failure, not a fallback to owner-matching.

## 5. Second, latent defect in the same path: ALT account resolution

`_account_address` (route_c.py lines 115–123) resolves a
`postTokenBalances` `accountIndex` against
`transaction.message.accountKeys` only. For versioned transactions
that use address lookup tables (ALTs), the full account table is
static keys **followed by** `meta.loadedAddresses.writable` then
`meta.loadedAddresses.readonly`; an index pointing at a loaded
address would resolve to the wrong account (or raise out-of-range).
**VERIFIED:** none of the five saved boundary transactions uses an
ALT (GROKTIMUS is version 1 with `loadedAddresses: None`; the
others are version 0 / legacy), so this defect has not fired in
production evidence yet — but a multi-hop boundary trade is exactly
the kind of transaction likely to be versioned with an ALT, so the
fix must resolve accounts through the loaded-addresses table.
The ordering (static, then loaded-writable, then loaded-readonly)
is **INFERRED** from the Solana RPC transaction format; what would
confirm it is a real versioned transaction with a non-empty
`loadedAddresses` whose vault indices resolve correctly (see §8,
open item 1).

## 6. Investigation findings (how each source identifies the pool)

### 6.1 CoinGecko — identifies the pool, not the vaults

CoinGecko's `trades/range` returns trades for one pool address at a
time; the boundary trade's `tx_hash` is the boundary transaction
and its `from`/`to` token addresses give the two mints. CoinGecko
never names vault addresses. So the pool identity and the token
mint are inputs to vault discovery (already passed as
`pool_address` / `token_mint`), and the vaults must be found inside
the transaction itself. No CoinGecko call is needed for the fix.

### 6.2 Raydium AMM V4 — VERIFIED layout

Program `675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8`, 17-account
swap instruction: `[tokenProgram, pool, authority, openOrders,
vaultA, vaultB, serumProgram, serumMarket, serumBids, serumAsks,
serumEventQueue, serumCoinVault, serumPcVault, serumVaultSigner,
userSource, userDest, userOwner]`. In the Jupiter-routed hops the
Serum/openOrders slots are filled with the pool address itself, but
positions 1/4/5 are stable. **VERIFIED** on three real
transactions: the ACT multi-hop tx (both hops), the ACT boundary
tx `4bxhFXv9…` (inner@3, pool `B4PH…`, vaults `EbD6…` /
`3p4g…`, balances 2,345.17720524 SOL / 31,515,167.876312 ACT —
exactly the recorded boundary balances), and the Pnut boundary tx
(inner@5, pool `4AZRPNEf…`, vaults `AEwsZFbK…` / `2zxMeSRk…`,
balances 294.912976257 SOL / 78,995,523.1585 Pnut — exactly the
recorded boundary balances). A direct (non-Jupiter) Raydium swap
puts the same instruction at the top level; the fix must search
top-level **and** inner instructions.

### 6.3 PumpSwap — VERIFIED layout, not affected by this defect

Program `pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA`, 17-account
swap instruction: `[pool, user, globalConfig, baseMint, quoteMint,
userBase, userQuote, poolBaseVault, poolQuoteVault, ...]`.
`accounts[0]` = pool, `accounts[7]` / `accounts[8]` = vaults.
**VERIFIED** on three real transactions: ABR boundary (top-level,
pool `5ogNiNC1…`, vaults `DQFccStE…` /
`CFy4mJwTH…`), JOB boundary (inner@3, pool `HAUVBmNt…`, vaults
`58wMRxQs…` / `DdMN1AS2…`), GROKTIMUS boundary (inner@0, pool
`2ubbtHUH…`, vaults `EyEqiy1N…` / `BU49t5Zn…`) — in each case the
layout vaults equal the owner-matched vaults and the recorded
boundary balances. PumpSwap vaults are owned by the pool itself,
so owner+mint already disambiguates PumpSwap multi-hop routes
(each hop has a different pool owner); the layout path is still
worth applying there as a cross-check, because it also guards
against a same-pool double-count. Note: PumpSwap transactions also
contain shorter same-program inner instructions (1, 4 and 6
accounts — event/CPI calls, e.g. `GS4CU59F…` event authority)
whose `accounts[0]` is **not** a pool; the fix must only use
17-account swap-shaped instructions and must still verify
pool/vaults against balances, never trust position alone.

### 6.4 Raydium CPMM / CLMM — investigated, NOT implemented

- CPMM program `CPMMoo8L3F4NbTegBCKVNunggL7H1ZpdTHKxQB5qKP1C`,
  CLMM program `CAMMCzo5YL8w4VFF8KVHrK22GGUQ5nVpC9v5c1f3X2`.
  Their swap instructions also carry pool + both vaults as
  accounts, so the same *principle* (bind by instruction, verify
  by balance) applies — but their vault **ownership** is not
  established from repo evidence: CPMM/CLMM vaults are owned by a
  program-derived authority PDA, not by the pool and not
  necessarily by the V4 `5Q54…` authority, so the current owner set
  `{pool, 5Q54…}` may match zero CPMM/CLMM vaults. No CPMM/CLMM
  transaction exists in repo evidence, and no layout was verified
  against a real transaction in this session. **UNKNOWN:** the exact
  CPMM/CLMM vault-owner addresses and swap account positions.
  The fix therefore does **not** hard-code CPMM/CLMM layouts. A
  CPMM/CLMM boundary trade will continue to fail loud (missing
  data, never wrong data) if owner-matching finds no vaults, and
  will be resolved by the generic path below only if its vaults
  happen to be owner-matched and unambiguous. Verifying CPMM/CLMM
  against a real transaction is an open follow-up (see §8.3), not
  part of this fix.

### 6.5 Multiple swaps in one transaction

A Jupiter route is one top-level aggregator instruction whose inner
instructions contain one AMM swap instruction per hop, in route
order, each naming exactly one pool. Two hops through the **same**
pool would produce two swap instructions naming the same pool and
the same two vault addresses — the binding is still unique per
pool. A split route (same pool, two instructions) is likewise
unique by address. The fix keys everything by (pool address →
vault addresses), never by hop order or by "first match".

### 6.6 Versioned transactions and ALTs

`getTransaction` is already requested with
`maxSupportedTransactionVersion: 1` (client.py), so versioned
transactions are returned, not rejected. The gap is only in
`_account_address` (§5): it ignores `meta.loadedAddresses`.
The fix resolves the full table (static + loaded-writable +
loaded-readonly) and must also handle instructions whose
`accounts` are numeric indices (non-`jsonParsed` encoding) by
mapping them through the same table.

## 7. Fix design (to be implemented in the next commit)

1. **`resolve_account_keys(tx)`** (new, in
   `src/tailproof/providers/solana_rpc/client.py`, pure function):
   static `accountKeys` + `meta.loadedAddresses.writable` +
   `meta.loadedAddresses.readonly`, in that order. `route_c.py`
   uses it for every `accountIndex` → address mapping.
2. **`identify_vaults(tx, pool_address, token_mint)`** (new, in
   `src/tailproof/liquidity/route_c.py`): deterministic, layered,
   fail-loud:
   - **Layer 1 — instruction layout (primary).** Scan top-level and
     inner instructions for a known AMM swap program (Raydium AMM
     V4, PumpSwap) whose pool position equals `pool_address`;
     take its two vault positions. If several such instructions
     name the pool they must agree on the same vault pair, else
     fail. Verify each vault in `postTokenBalances`: owner ∈
     {pool, `5Q54…`}, mint ∈ {WSOL, token_mint}, exactly one of
     each mint. Success → method `instruction_layout`.
   - **Layer 2 — owner-unique (legacy, preserved).** If no swap
     instruction for the pool is found, fall back to the current
     owner+mint scan, accepted **only** when it yields exactly one
     SOL and one token vault. Success → method `owner_unique`.
     This keeps every currently-passing case passing without an
     instruction dependency.
   - **Layer 3 — fail loud.** Ambiguous owner matches with no
     resolving instruction, layout vaults that fail balance
     verification, a pool named by no instruction and with no
     unique owner match, missing `postTokenBalances`, or an
     out-of-range account index all raise
     `VaultIdentificationError` with the counts and the method
     attempted. Never guess, never take the first match, never use
     another pool's balances.
3. **`find_vaults` keeps its current signature and return type**
   `(sol_vault, token_vault)` and delegates to `identify_vaults`,
   so existing callers (`measure_boundary_liquidity`, existing
   tests) are unchanged.
4. **`measure_boundary_liquidity` attaches the identification
   evidence** to the result (see §9 return contract) so the
   classifier track can inspect how the vaults were found.

## 8. Open items / limitations of the diagnosis

1. **ALT ordering not verified live.** No saved transaction uses
   an ALT. A live check (fetch a recent versioned transaction with
   non-empty `loadedAddresses` from the public RPC and confirm
   vault indices resolve) is still needed; the synthetic ALT test
   can only prove the code follows the documented ordering.
   **UNKNOWN** until that check runs.
2. **CPMM/CLMM unhandled** (§6.4). **UNKNOWN** whether their
   vaults are owner-matched by the current owner set.
3. **Multi-hop frequency at cohort scale UNKNOWN** (accuracy
   investigation §9.3) — this fix removes the failure mode; it
   does not measure how often it occurs. A frequency survey is a
   separate task.
4. **No new CoinGecko calls** are needed for this fix; CoinGecko
   usage in this session is zero so far.

## 9. Return contract (for track (c) — classifier on top of Route C)

`identify_vaults(tx, pool_address, token_mint)` returns a
`VaultIdentification` dataclass:

| field | type | meaning |
|---|---|---|
| `pool` | `str` | pool address as passed in |
| `token_mint` | `str` | token mint as passed in |
| `method` | `str` | `"instruction_layout"` (Layer 1) or `"owner_unique"` (Layer 2) |
| `sol_vault` | `VaultBalance` | WSOL vault (address, mint, owner, raw/ui amount, decimals) |
| `token_vault` | `VaultBalance` | token-mint vault, same shape |
| `pool_instructions` | `list[str]` | program ids of the swap instructions that named this pool (empty on Layer 2) |
| `candidate_sol_vaults` | `list[str]` | every owner+mint-matching SOL vault address seen in `postTokenBalances` |
| `candidate_token_vaults` | `list[str]` | every owner+mint-matching token vault address seen |
| `checks` | `dict[str, bool]` | per-vault verification outcomes, e.g. `sol_owner_ok`, `sol_mint_ok`, `token_owner_ok`, `token_mint_ok`, `layout_vaults_agree`, `balances_reconciled` |

`find_vaults(tx, pool, mint)` keeps returning
`(sol_vault, token_vault)` unchanged (backward compatible).
`measure_boundary_liquidity` additionally sets
`RouteCResult.vault_evidence: VaultIdentification | None`
(serialised by `RouteCResult.to_dict()` as a nested dict, Decimals
as strings), so evidence JSONs carry the method, the candidate
lists, and the checks. Track (c) can rely on: `method` naming how
the vaults were found; `candidate_*` lists showing whether the
transaction was ambiguous before resolution (length > 1 ⇒
multi-hop / multi-pool); `checks` all `True` on any returned
result — a returned result never carries a failed check.
`side_gap_pct` / `data_quality` semantics are unchanged.

## 10. Sources

- `src/tailproof/liquidity/route_c.py` lines 115–169, 241 (read,
  this session).
- `src/tailproof/providers/solana_rpc/client.py` (read; no ALT
  handling anywhere).
- `research/signal_a/route_c_accuracy_investigation.md` §4–§5
  (multi-hop case, probe-helper artifact correction).
- `evidence/route_c_accuracy_20261202/ACT_multihop_tx_5foM9iCjg4.json`
  (real transaction, read directly — balances, inner instructions,
  top-level Jupiter account list).
- `evidence/route_c_live_20261202/{ACT,JOB,ABR,GROKTIMUS,Pnut}.json`
  (real boundary transactions, read directly — layouts §6.2–6.3).
- `docs/DECISIONS.md` D-13 (open defect statement).
- Reproduction run of current `find_vaults` on the multi-hop
  transaction (this session, §2).

## 11. Addendum — the 17-account layout was incomplete (3 Dec 2026)

**Correction to §6.2 (VERIFIED, found by the live test suite after
the first implementation):** the Raydium AMM V4 swap instruction
has **two** account-list shapes, and §6.2 described only one. The
five saved boundary transactions and the multi-hop transaction are
all Jupiter-routed (17 accounts, vaults at [4]/[5]); the **corrected**
("true") boundary transactions for ACT (`3kBXwsNv…`) and Pnut
(`3e6oshYGGBtg…`) are **direct** top-level swaps with **18**
accounts, where `[4]` is `ammTargetOrders` (a non-token PDA with no
`postTokenBalances` entry) and the vaults sit at **[5]/[6]**. The
first implementation read vaults at [4]/[5] unconditionally and
failed loud on both direct transactions — which the full live suite
caught (6 failures, all ACT/Pnut live tests). Both instruction
forms carry the same instruction byte (`0x09`, SwapBaseIn, 17 bytes
of data: 1-byte index + two u64 amounts), so the shape is decided
by the account-list length, not by instruction type or caller.
**Why one program accepts both shapes is UNKNOWN** (the handler
must tolerate the targetOrders account being present or absent;
the mechanism was not established — it does not affect the fix,
because the length-keyed rule plus the owner+mint balance
verification fails loud on any shape it misreads). The corrected
rule, now implemented: 17 accounts → vaults [4]/[5]; 18 accounts →
vaults [5]/[6]; any other length → instruction skipped. PumpSwap
vaults at [7]/[8] are unchanged (verified at 17 and 26 accounts).

**New evidence saved (public RPC, 3 Dec 2026, $0):**
- `evidence/route_c_accuracy_20261202/ACT_true_boundary_tx_3kBXwsNv.json`
  (sha256 `ba3717e40a30b95f334bf772037c23146c2116357edb4964a8d806805248c7db`),
  slot 296675486, blockTime 1729424199, version 0.
- `evidence/route_c_accuracy_20261202/Pnut_true_boundary_tx_3e6oshYGGBtg.json`
  (sha256 `7941407619e9f55b59202159909f68748d1a18fb617217193c1650402fc87eda`),
  slot 298927699, blockTime 1730473607, version 0.
Their post-balances reconcile exactly with the investigation's net
deltas vs the recorded boundaries (ACT +15.59 SOL / −207,265.76 ACT
before the final same-slot 3aBo trade; Pnut −21.12 SOL /
+6,121,574.18 Pnut). These are `getTransaction` result objects, as
returned by the RPC client (same shape the tests load directly).
