# Tailproof Validation — Parts 5 & 7
## Token Identity Resolution · Product Experience

**Scope:** Parts 5 and 7 of the Tailproof product-validation report.
Research only. No interface, bot, MCP server or Blink was built.
**Date:** 2 December 2026. All live checks below were run on 2 Dec 2026
unless stated otherwise; web sources are cited with the date they were
read, because verification status, API hosts and client support change.

**Labels used on major conclusions:**
- **VERIFIED** — checked against a primary source (official docs, a live
  API response saved in evidence, or the feasibility study's cached raw
  responses) on 2 Dec 2026.
- **INFERRED** — follows from verified facts but was not directly observed.
- **HYPOTHESIS** — a reasoned claim with no direct evidence yet.
- **UNKNOWN** — could not be established from the sources available.

**Grounding note on the feasibility study.** The feasibility report
(`~/workspace/tailproof-feasibility/REPORT.md`) repeatedly says "22 pools".
That is wrong. Its own `sample.json` contains **18** pools
(5 active + 5 inactive + 4 graduated bonding-curve + 5 migrated
destinations, counting M5 once, + 2 LaunchLab + 1 inactive other-DEX =
18; the manifest lists 18 rows), `evidence/ohlcv_results.json` has 18
keys, and the Part 1 audit (`~/workspace/tailproof-validation/evidence/audit_checks.json`)
recomputed the same 18. All counts in this document use 18. The
"22/22 pools returned data" claim in the report should be read as
**18/18**. The 4 PumpSwap migration pairs and the ACT copycat pools
cited below are unaffected by the counting error — they were
re-verified against the cached evidence and, for the ACT family, against
a live Jupiter Tokens API call on 2 Dec 2026
(`~/workspace/tailproof-validation/evidence/jupiter_tokens_act_family.json`).

---

# PART 5 — Token Identity Resolution

## 5.1 The one rule

**A token is its mint address. Everything else — name, ticker, logo,
website, social accounts, market cap, volume — is a claim about that
mint, and every one of those claims can be copied, bought, or changed.**

**VERIFIED:** On Solana, anyone can mint a token with any name or symbol;
Jupiter's own documentation states this ("anyone can mint a token with
any name" — VRFD FAQ, docs.jup.ag). The SPL mint account stores only
supply, decimals, mint authority and freeze authority. Name, symbol and
logo live in a separate Metaplex metadata account (or, for Token-2022,
a metadata extension), and are changeable while the update authority is
live and `isMutable` is true. The mint address is permanent and the
decimals are immutable after creation. **INFERRED:** any identity method
that starts from a ticker or a name instead of a mint is building on the
most forgeable field in the system.

## 5.2 What each identity primitive actually proves

| Primitive | What it proves | What it does NOT prove |
|---|---|---|
| **Mint address** (base58, 32 bytes) | Uniqueness. Two different mints are two different tokens, full stop. | Nothing about legitimacy, ownership, or which of two mints is "the" token for a name. |
| **Token creation transaction** (first tx creating the mint) | When the mint came into existence and which wallet paid/created it (the creation signature, slot, block time). | That the creator is the project team — creation can be done by anyone, including a copycat, a deployer-for-hire, or a bot. |
| **Launchpad** (pump.fun / LaunchLab / etc.) | The launch mechanism and therefore the lineage rules that apply (bonding curve → graduation → destination pool). Jupiter's Tokens API returns a `launchpad` field (e.g. `"pump.fun"`) and, for graduated pump.fun tokens, `graduatedPool` + `graduatedAt`. **VERIFIED** for ACT (see §5.5). | That the launch was legitimate. Launchpads are permissionless. |
| **Creator / dev address** | Which wallet created the mint (Jupiter returns `dev`, plus `devMints` / `devMigrations` counts). Useful as a *corroborating* link between tokens by the same creator. | Identity. **VERIFIED:** ACT's dev (`6P2XrFUBfm6qGSadmopSMovtqNDN5hWj3JJ3bqjaL2NP`) has `devMints: 3` and `devMigrations: 3` — the same creator launched three tokens. A creator address links tokens; it does not pick the original among them. Serial deployers exist: the ACTII dev (`2rr5j1FfWfULP78HwL8pvHL5sY3i3Ya9u27HVSndKSk6`) has `devMints: 181`. |
| **Pool creation history** (first pool, pool creation time) | When the token first became tradable and on which DEX. Jupiter returns `firstPool.createdAt` and `createdAt` for the token. **VERIFIED:** ACT `firstPool.createdAt` = 2024-10-19T11:27:09Z; its graduated pool was created 9 minutes later, 11:36:39Z. | That the first pool is the bonding curve. For pump.fun tokens Jupiter's `firstPool.id` is the mint address itself, not a pool address (observed for all four ACT-family tokens) — do not treat it as a pool address. **UNKNOWN:** why Jupiter records it this way. |
| **Bonding-curve lineage** (curve pool → destination pool) | That a token graduated, when, and to which pool. **VERIFIED** for 4 pairs in the feasibility study (JOB, GROKTIMUS, Chadmas, KarenBench): same base mint, same creation timestamp (Chadmas +50 min), curve reserve $0.00, curve h24 tx 0. | That the curve phase is fully observable. 3 of the 4 curve pools have exactly one 1-minute candle (the migration minute). Lineage proves *that* it migrated, not *how it traded* before. |
| **Graduation / migration** (`graduatedPool`, `graduatedAt`) | The destination pool and migration time, from a second provider (Jupiter), independent of GeckoTerminal. **VERIFIED:** Jupiter's ACT `graduatedPool` (`B4PHSkL6CeZbxVqm1aUPQuVpc5ERFcaZj7u9dhtphmVX`) and `graduatedAt` (2024-10-19T11:36:39Z) match the feasibility study's A4 pool and creation timestamp exactly. | Anything about tokens that never graduated, or LaunchLab migrations (unverified in the feasibility study). |
| **Metaplex / Token-2022 metadata** (name, symbol, URI, update authority, `isMutable`) | What the token is currently called, and whether that can still change. | Identity or legitimacy. A mutable-metadata token can be renamed to impersonate another token after launch; an immutable one can still be a copycat that was *born* with a copied name. |
| **Mint / freeze authority status** | Whether supply can still be inflated or holders frozen (Jupiter `audit.mintAuthorityDisabled` / `freezeAuthorityDisabled`). | Identity. **VERIFIED:** ACT and all three ACT copycats have both authorities disabled. A clean audit does not distinguish original from copycat. |
| **Jupiter verification (`isVerified`, VRFD)** | That Jupiter judges this mint to be the canonical token for its ticker. **VERIFIED** (official VRFD FAQ, docs.jup.ag, updated 2026-11-12): "Verification confirms that a token is the canonical version of a given ticker. It is not an endorsement of the project, the team, or the token's quality or safety." Verified status can be removed (no liquidity, stopped trading, migrated to a new contract, ticker conflict). | Safety, legitimacy, quality, or that the project is real. Also: verification is *per ticker*, decided holistically (market cap, organic score, holders, ticker uniqueness, liquidity, social support), by human review plus data — it is a curation judgement, not an on-chain fact. The old GitHub token-list PR process is archived (April 2025) and replaced by Jupiter Verify (V3); applications go through verified.jup.ag (Standard: free, no guaranteed timeline; Express: 1,000 JUP burned, first review in 24–48h, fee buys speed, not verification). |
| **Jupiter Organic Score (0–100)** | A current measure of "genuine trading activity" (Jupiter docs). | Almost anything stable. **VERIFIED:** ACT — verified, 45,516 holders, $6.44M market cap — has `organicScore: 0`, label `low`, on 2 Dec 2026. The score is time-varying and can be 0 for a verified token. It must never be used as an identity signal or a safety proxy, and its formula is not public. |
| **Holder count / top-holder %** | Corroboration: the original usually (not always) has far more holders. **VERIFIED:** ACT 45,516 holders vs ACT3 4, ACTII 1, Actlll 1. | Identity on its own. A copycat can accumulate holders; an original can have few. Top-holder % is also polluted by LP, bonding-curve and exchange wallets (Part 4's problem, not solved here). |
| **Social links / website** | Corroboration when the link is a project-owned account that predates the copycats and is referenced by the project itself. | Identity. Links in off-chain metadata are editable by the update authority, and copycats routinely link to other people's posts. **VERIFIED:** ACT3's "twitter" link is a Polymarket status post; ACTII's is a @QuantsDev1223 status post; Actlll has no links at all. A link to someone else's post is not a project account. |

## 5.3 Definitions (decision rules, not vibes)

| Class | Definition | How it is established |
|---|---|---|
| **Original token** | The mint that is the canonical token for a name/ticker *by lineage and verification*, i.e. the earliest-created mint for that project that graduated (where applicable) and is Jupiter-verified, with pool lineage and creator/social evidence agreeing. | All of: earliest `createdAt` among the candidate set; launchpad + graduation lineage consistent; `isVerified: true` where available; no contradictory evidence. Originality is a *conclusion from converging evidence*, never a single field. |
| **Copycat** | A different mint that reuses (or closely mimics) another token's name, symbol, logo or narrative, created later, with no lineage or verification link to the original project. | Different mint + later `createdAt` + name/symbol similarity + no shared creator/graduation/social evidence with the original. Visual spoofs count: `Actlll` (lowercase L's standing in for I's) vs `ACTII`. |
| **Migrated token** | The *same mint* after graduation — the bonding-curve pool is dead and the destination pool is live, but the token is unchanged. "Migrated" describes the pool, not the token. | Same mint, curve pool reserve $0 / inactive + destination pool for the same mint created at/after the curve pool. **VERIFIED** for JOB, GROKTIMUS, Chadmas, KarenBench. A migrated token is the original token, not a new one. |
| **Rebranded token** | The *same mint* whose name/symbol/logo changed via a metadata update (update authority still live, `isMutable: true`). | Same mint + metadata history showing a name/symbol change (on-chain metadata account history or provider metadata snapshots at different times). A rebrand is not a new token and not a copycat — but after a rebrand, the *old* name may be re-used by a copycat mint, which is where confusion starts. |
| **Unverified token** | A mint that is not Jupiter-verified. | `isVerified: false` (or absent) in the Jupiter Tokens API. This is a statement about Jupiter's list, not about the token: most legitimate new tokens are unverified, and verification takes time and review. Unverified ≠ fake and unverified ≠ high risk on its own. |
| **Ambiguous identity** | The candidate set contains two or more mints and the evidence does not separate them (e.g. same ticker, similar ages, neither verified, or the verified one cannot be confirmed because the user supplied only a ticker). | The resolution procedure (§5.4) ends without a HIGH or MEDIUM confidence winner. The correct output is AMBIGUOUS + the candidate list, never a guess. |

Two distinctions that must never be blurred in the product:

1. **Same mint, new pool ≠ new token.** Graduation, re-listing on another
   DEX, and duplicate pools (ABR has an inactive PumpSwap pool I5 and
   an active one M5 for the same mint) do not create a new token.
   **VERIFIED** in the feasibility study.
2. **New mint, same name ≠ same token.** A new mint is a new token even
   if everything else matches. A "migration to a new contract address"
   is, by definition, a new token; Jupiter explicitly removes
   verification when a token "has migrated to a new contract address"
   (VRFD FAQ). Any product copy that calls a new-mint relaunch "the same
   token, migrated" is wrong and must be corrected at the source.

## 5.4 Proposed identity-resolution methodology

### Step 0 — Input normalisation (never skip)

1. If the user supplied a **mint address**: use it as the primary key.
   Validate it is a base58 44-character Solana address; if it is not,
   say so and stop — do not fuzzy-match it.
2. If the user supplied a **ticker/name only**: do NOT resolve to a
   token. Return the candidate set (see Step 3) and ask the user to
   pick by mint, or present the candidates with their distinguishing
   evidence. A ticker-only query can never produce a HIGH-confidence
   identity. **VERIFIED:** Jupiter's own search returns up to 20
   matches for a name/symbol; the API is designed for disambiguation,
   not for single-answer lookup.
3. If the user supplied a **pool address**: resolve pool → base mint
   first (GeckoTerminal pool endpoint returns `base_token`), then
   proceed as a mint query. Record that the entry point was a pool,
   because the user may have meant the *quote* token (see §5.6,
   example 3).

### Step 1 — Exact mint lookup (authoritative sources, in order)

1. **Jupiter Tokens API v2** `GET /tokens/v2/search?query={mint}`
   — returns name, symbol, decimals, `tokenProgram`, `launchpad`,
   `firstPool`, `graduatedPool`, `graduatedAt`, `createdAt`,
   `isVerified`, `organicScore`, `audit`, `holderCount`, `mcap`,
   `liquidity`, socials, `dev` (+ `devMints`, `devMigrations`).
   **VERIFIED 2 Dec 2026:** this endpoint returned HTTP 200 with no
   API key for single-mint queries (see §5.5). Note the docs disagree
   with each other on whether a key is required; treat keyless access
   as currently working but not guaranteed — the build must handle a
   401 by falling back to a keyed call, and must never present a
   failed lookup as "token not found".
2. **GeckoTerminal** `GET /networks/solana/pools/{address}` and
   `GET /networks/solana/tokens/{mint}/pools` — pool lineage and
   creation times. **Filter to `base_token == mint`** before using
   anything from token→pools: the endpoint returns pools where the
   token is base **or quote** (feasibility study, VERIFIED), and
   unfiltered use manufactures false pairs.
3. **On-chain mint account** (SPL Token / Token-2022 program) —
   supply, decimals, mint/freeze authority status, token program.
   This is the ground truth for authority flags; provider `audit`
   fields are a convenience copy and must agree with it. **INFERRED:**
   where they disagree, the on-chain account wins and the
   disagreement itself is evidence (stale provider data).
4. **On-chain metadata account** (Metaplex PDA, or Token-2022
   metadata extension) — name, symbol, URI, `isMutable`,
   `update_authority`. Record whether the name/symbol *can still
   change*; if it can, the identity conclusion must be dated
   ("as of {timestamp}") and re-checked on later queries.

### Step 2 — Lineage check (for launchpad tokens)

- pump.fun: bonding-curve pool → graduation (`graduatedPool`,
  `graduatedAt`) → destination pool. Confirm the three timestamps
  order correctly: `createdAt` (first pool) ≤ `graduatedAt`
  (destination pool creation). **VERIFIED for ACT:** first pool
  11:27:09Z, graduated 11:36:39Z, 9 minutes later.
- LaunchLab: curve pool → CPMM destination. **UNKNOWN** whether
  either Jupiter or GeckoTerminal reliably links these; the
  feasibility study found no CPMM destination in token→pools pages
  1–2 for 10 LaunchLab tokens. Until that linkage is verified,
  LaunchLab tokens get at most MEDIUM confidence on lineage, and
  the product must say the destination is unverified rather than
  asserting there is none.
- If a token claims a launchpad but has no curve pool and no
  graduation record, record "launchpad claim unverified" — do not
  infer a launchpad from the mint's `pump` suffix (the suffix is a
  naming convention of pump.fun mints, not proof of launchpad;
  **INFERRED** from the fact that any mint can end in `pump`).

### Step 3 — Candidate set (only when the input is not an exact mint)

Build the set of mints sharing the ticker/name (Jupiter search,
GeckoTerminal search), then score each candidate on the evidence in
§5.2. The candidate set, with its scores, is itself part of the
answer — the user must be able to see why the winner won and who
lost. Drop candidates only on hard evidence (different mint + later
creation + no lineage link), never on "lower market cap" alone.

### Step 4 — Confidence rules

| Confidence | Required evidence (ALL must hold) | What the product may say |
|---|---|---|
| **HIGH — original identified** | Exact mint supplied or uniquely selected from candidates; Jupiter `isVerified: true` for that mint; lineage consistent (launchpad → graduation where applicable, timestamps ordered); on-chain authority flags match provider audit; no other candidate in the set is verified for the same ticker. | "This mint is the Jupiter-verified canonical token for {ticker}." + the evidence list. Still not a safety claim. |
| **MEDIUM — likely original** | Exact mint; lineage consistent (earliest `createdAt` in the candidate set, graduated where applicable, holder count / age clearly ahead); Jupiter verification absent or pending; no verified competitor for the ticker; no contradictory evidence. | "This is most likely the original: earliest launch, graduated, {N} holders vs {M} for the closest copycat. It is not Jupiter-verified, so this is our assessment, not Jupiter's." |
| **LOW — probable copycat / cannot confirm original** | Mint supplied but it is later-created than the known original, or it has ~0–few holders, no graduation, no verification, and a same/similar name to a verified token. | "This looks like a copycat of {original}: created {date}, {N} holders, not verified. The original is {mint}." (Only name the original if it meets HIGH/MEDIUM itself.) |
| **UNRESOLVED — ambiguous** | Two or more candidates and none separates on the evidence; OR the user gave only a ticker; OR key sources disagree (e.g. Jupiter says verified, on-chain metadata says a different name); OR the token is too new for any lineage/verification to exist. | "We cannot identify the original from this. Candidates: …" + the distinguishing evidence per candidate. No verdict on legitimacy may be built on an unresolved identity — the risk verdict for that query is INSUFFICIENT EVIDENCE. |

Rules that apply at every level:

- **Never identify the original solely by ticker, name, market cap or
  volume.** Those are ranking signals inside a candidate set, never
  identity proof. Market cap and volume are the easiest fields to
  manufacture and the most likely to mislead on a copycat that has
  been wash-traded.
- **Verification is not safety.** A HIGH-confidence identity plus a
  Jupiter checkmark still says nothing about whether the token is a
  good or safe trade. Identity and risk are separate verdicts, shown
  separately, and a HIGH identity confidence must never upgrade a
  risk verdict.
- **Identity is dated.** Record `identity_as_of` (timestamp) and the
  exact field values used. Metadata can change; verification can be
  removed; a token can migrate to a new mint. A cached identity older
  than the product's freshness window must be re-checked, not reused.
- **A rebrand creates an identity event, not a new token.** If the
  metadata history shows a name change for the same mint, keep one
  identity record with a name history, and flag that the old name is
  now free for copycats to claim.

## 5.5 Worked examples (verified, 2 Dec 2026)

### Example 1 — ACT: the original, and three copycats (VERIFIED)

Live Jupiter Tokens API v2 calls, no API key, HTTP 200, saved in
`~/workspace/tailproof-validation/evidence/jupiter_tokens_act_family.json`.
GeckoTerminal pool data from the feasibility study's cached evidence
(`probe_pages.json`, token ACT page 2).

**The original — ACT, mint `GJAFwWjJ3vnTsrQVabjBVK2TYB1YtRCQXRDfDgUnpump`:**

- Name "Act I : The AI Prophecy", symbol `ACT`, 6 decimals, SPL Token
  program (`TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA`).
- `launchpad: "pump.fun"`, `createdAt` / first pool 2024-10-19T11:27:09Z,
  `graduatedPool: B4PHSkL6CeZbxVqm1aUPQuVpc5ERFcaZj7u9dhtphmVX`,
  `graduatedAt` 2024-10-19T11:36:39Z — the graduated pool and timestamp
  match the feasibility study's A4 pool exactly, from a second provider.
- `isVerified: true`, tags include `verified`, `moonshot-verified`,
  `community-assist`, `launchpad`, `meme`.
- 45,516 holders, market cap $6,440,135, liquidity $503,086.
- Mint and freeze authorities disabled; top holders 20.9%; dev
  `6P2XrFUBfm6qGSadmopSMovtqNDN5hWj3JJ3bqjaL2NP` (3 mints, 3 migrations);
  website `cyborgism.wiki/hypha/act_i`, X link to a repligate post.
- **But:** `organicScore: 0`, label `low`. A verified, heavily held
  token can score 0 on organic activity at the moment of checking.
  Any rule that treats organic score as a safety or identity signal
  would misclassify this token.
- **Confidence: HIGH (original identified).** Verified + earliest +
  graduated + 45k holders + no verified competitor for the ticker.

**Copycat 1 — ACT3, mint `Hwp9Ntr2P3cn4xL8YHEa5EtHW1pLHH9fAmAgv1M8pump`:**

- Name "ACT III : CODE RED", symbol `ACT3` (a *different* ticker —
  the confusion is in the name, not the ticker), Token-2022 program,
  created 2026-11-24T20:52:46Z — two years after ACT.
- 4 holders, market cap $3,466, liquidity $3,707, `organicScore: 0`,
  tags `unknown`, `token-2022`, not verified. Dev
  `Euct61CJW81PjEqmd1XnVPwSypzqZQPzKWQgcqPjFRzB` (1 mint).
  Its "twitter" link is a Polymarket status post, not a project account.
- Its GeckoTerminal pool is `ACT3 / ACT`
  (`86GJg5FBqbjDopf6QpGacyw6xUyBHuHc8uV11fk6kZFa`, created
  2026-11-24T20:52:46Z, 0 trades in 24h, reserve $2,806) — it trades
  *against* ACT as the quote currency. That is how it entered ACT's
  token→pools list and how a naive lookup mistakes it for an ACT pool.
- **Confidence: LOW (probable copycat).** Later, tiny, unverified,
  no graduation, no project links.

**Copycat 2 — ACTII, mint `EHsLjVK8ggvomyad6gw4Y8ZkaunEg6xGZzb1FnHSpump`:**

- Name "The AI Takeover", symbol `ACTII`, Token-2022, created
  2026-11-30T10:20:55Z. **1 holder**, market cap $3,156, not verified.
- Dev `2rr5j1FfWfULP78HwL8pvHL5sY3i3Ya9u27HVSndKSk6` with
  `devMints: 181` — a serial deployer. Its X link is a @QuantsDev1223
  status post.
- **Confidence: LOW (probable copycat).** The 181-mint dev is a
  further flag, but the classification does not depend on it.

**Copycat 3 — Actlll, mint `Ho17KvfAQ4PDLW7brPoJNaPgBaie5T2o6274CXxopump`:**

- Name "Act III: The Cyber Attack", symbol `Actlll` — lowercase L's
  visually impersonating capital I's in "ACTIII". Token-2022, created
  2026-11-02T17:33:46Z. **1 holder**, market cap $3,395, not verified,
  no social links at all.
- **Confidence: LOW (probable copycat).** The visual-spoof ticker is
  the strongest single tell here, and it is exactly the kind of thing
  a ticker-first lookup cannot catch: `Actlll` ≠ `ACTIII` as strings,
  but they are indistinguishable at a glance in most UIs.

**What is VERIFIED vs INFERRED in this example.** VERIFIED: all mints,
names, symbols, dates, holder counts, market caps, verification flags,
audit flags, dev addresses and dev-mint counts above (live Jupiter
responses, 2 Dec 2026); the GeckoTerminal pool addresses, creation
times and quote-side relationship (feasibility cached evidence).
INFERRED: that ACT3/ACTII/Actlll were created *in order to* impersonate
ACT. Their creators' intent is not observable; what is observable is
later creation + name/ticker mimicry + no project presence + negligible
holders. Tailproof must report the observable facts and label the
"copycat" classification as an assessment, not a proven intent.
Also INFERRED: the Polymarket/QuantsDev X links are not project
accounts — they are status-post URLs, which is consistent with
copycats borrowing someone else's post, but the product should say
"links to a third-party post, not a project account" rather than
"fake socials".

### Example 2 — The four graduated pairs (VERIFIED, feasibility study)

JOB (I1/M1), GROKTIMUS (I2/M2), Chadmas (I3/M3), KarenBench (I4/M4):
each is one mint with two pools — a dead pump.fun curve pool (reserve
$0.00, 0 trades in 24h) and a live PumpSwap destination. The token did
not change; the pool did. Any identity method that treats "the pump.fun
pool is dead" as "the token is dead" fails these four cases, and any
method that treats the destination pool as a *new* token double-counts
them. **Confidence: HIGH** that each pair is one token, two pools.

### Example 3 — The quote-side trap (VERIFIED, feasibility study)

ACT's token→pools page 2 lists seven pump-fun pools named
`ACT3 / ACT`, `ACTIII / ACT`, `Actlll / ACT`, `SHAI / ACT`,
`ACTVI / ACT`, `ACTzero / ACT`, `ACTII / ACT`. In every one, ACT is
the **quote** token; the base is a different mint. A resolver that
takes "pools for ACT" at face value will report ACT as having seven
extra pump-fun pools, some created in Nov 2026 — two years after ACT
graduated. The fix is mechanical (filter `base_token == mint`) and
must be a tested invariant, not a convention: a regression test with
the ACT mint must return exactly the base-side pools.

### Example 4 — ABR: one token, two PumpSwap pools (VERIFIED)

ABR (`R9Gr9oUoJYPSoudnAgWDQX1HY3Cbv3LQujToNE6pump`) has an inactive
PumpSwap pool I5 (`4EqpAhyVqux6M1pAjxmv2bfLbsruTFFt5bKvsVsdcPrv`,
created 2026-12-01, 0 trades, reserve $113,054) and an active one M5
(`5ogNiNC1Qv7cDojsGgJnPUBGDfyW1g8n177FGjpi1UQb`, created 2026-11-29).
Same mint, two destination pools. Identity is unaffected; the *pool*
choice for price/volume must be the active one, and the inactive one
must not be presented as the token's market. **INFERRED:** duplicate
destination pools for one mint are common enough that "the pool" is
not a well-defined concept for a token — the product must always name
which pool a figure comes from.

## 5.6 Failure modes identity resolution must survive

1. **Ticker-only query with a verified and an unverified candidate.**
   → UNRESOLVED until the user supplies a mint. Never pick the
   verified one silently: the user may hold the unverified one, and
   a silent pick would launder the wrong token's risk verdict onto
   their holding.
2. **Metadata rebrand.** Same mint, new name/symbol. The product must
   show the name history and the date of the change, and must not
   treat the old name as a separate token. If the old name is later
   claimed by a new mint, both facts must be shown together.
3. **New-mint "migration".** A project abandons mint A and launches
   mint B. Mint B is a new token. Identity must show the break
   ("project X relaunched as a new mint on {date}; the old mint is
   not the same token") and must not carry mint A's history, holders
   or verification onto mint B. Whether the relaunch is legitimate is
   a risk question, not an identity one.
4. **Creator reuse / deployer wallets.** Same dev, many mints
   (ACTII dev: 181). Creator is corroboration only.
5. **Token-2022 vs SPL.** New pump.fun coins use Token-2022
   (secondary source, Solana Compass, Nov 2026 — treat as INFERRED
   until confirmed on-chain for a given mint). The token program is
   a useful discriminator between an old SPL original and a new
   Token-2022 copycat, but it is not proof: a legitimate new token
   is also Token-2022.
6. **Stale provider data.** Jupiter does not auto-sync on-chain
   metadata after verification (VRFD FAQ, VERIFIED); metadata
   updates go through manual review. GeckoTerminal and Jupiter can
   disagree on name/symbol for the same mint. Disagreement is
   evidence and must be surfaced, with both values and their
   as-of times, not resolved by picking the newer-looking one.
7. **No verification exists for the token.** Most tokens will never
   be Jupiter-verified. The methodology must work without
   verification (MEDIUM at best) and must not treat "unverified" as
   a risk verdict.

## 5.7 Part 5 — conclusions

- **VERIFIED:** Mint address is the only stable identity key; name,
  ticker and logo are mutable or copyable; Jupiter verification means
  "canonical for this ticker", not "safe"; the ACT family demonstrates
  the full method working end-to-end with live data.
- **VERIFIED:** The base-side filter on token→pools is mandatory; the
  ACT quote-side trap is real and reproducible.
- **INFERRED:** The staged method in §5.4 (exact mint → provider
  lookup → lineage → candidate scoring → confidence) is implementable
  from the APIs already used in the feasibility study plus the
  Jupiter Tokens API, which works keyless for single-mint search
  (verified 2 Dec 2026) — but the key requirement in the docs is
  contradictory, so keyed access must be built as the fallback.
- **UNKNOWN:** Whether LaunchLab lineage can be resolved the same way
  (no verified linkage yet); how often provider metadata disagrees
  with on-chain metadata in practice; how Jupiter's organic score is
  computed (not public), so it must not be used in identity or risk.

---

# PART 7 — Product Experience

## 7.1 The shared-engine assumption

All four interfaces below assume one evidence engine: a deterministic
analysis layer over a versioned evidence store, producing a structured
verdict object (verdict level, per-claim evidence with source, URL and
as-of timestamp, data-coverage statement, confidence, and the exact
inputs used). The interfaces are thin renderers of that object.
**INFERRED:** this is the only architecture in which "the same
evidence engine supports four interfaces" is true. If any interface
re-implements analysis, summarises evidence in its own words, or
caches a verdict without its as-of time, the interfaces will diverge
and the product's core promise ("every claim clickable to its
evidence") breaks. Consequences that follow:

- The verdict object must be serialisable and renderable in plain
  text (Telegram's 4,096-character message limit), in HTML (web),
  as MCP tool output (JSON), and as a shareable link (Blink/web).
- Evidence must be addressable by stable URLs (a report page per
  mint + verdict), because Telegram, MCP clients and Blinks cannot
  all render the same rich component.
- No interface may add, soften or drop a caveat that the engine
  produced. In particular, an LLM or agent paraphrasing the verdict
  in MCP or Telegram must be constrained to the structured fields;
  free-text rewording of risk is a product defect, not a feature.

## 7.2 Interface feasibility

| Interface | Feasibility | What it requires | What is hard / risky | Scope |
|---|---|---|---|---|
| **Web chat** | **High — the reference interface.** Build first. | A web app (chat UI + evidence pages), the engine behind an HTTP API, hosted over HTTPS. No wallet, no platform approval, no token. Evidence links are ordinary URLs. | Conversation state, rate limiting, abuse (mass mint lookups). None of these is novel. | MVP. Full verdict + clickable evidence + Pro mode. |
| **Telegram** | **High — same engine, thin adapter.** Build second. | A bot via @BotFather (token), a webhook or long-polling service, `sendMessage` + inline keyboards (`reply_markup`), HTML/MarkdownV2 formatting. Message limit 4,096 characters, so verdicts must be short with a link to the full report. Rate limits are roughly ~30 messages/second globally and ~1/second per chat (secondary sources converge on these; **INFERRED**, not verified against core.telegram.org in this research — confirm from the official Bot API docs before building). A Telegram Mini App (WebApp) is the way to render the full evidence view inside Telegram; it needs public HTTPS hosting and server-side verification of `initData` (HMAC-SHA-256 keyed by the bot token). | Telegram is a *distribution* surface the product does not control: bots can be rate-limited (429 + `retry_after`), blocked by users, and impersonated — fake Tailproof bots are a real attack vector and the official bot must be discoverable/verifiable. Long reports do not fit in chat; the Mini App is a second frontend, not a free rendering. Group-chat spam/mention handling and privacy (user mints are sensitive — do not log or echo them in groups) need explicit rules. | MVP-adjacent. Text verdict + evidence link in chat; Mini App as a later phase, not day one. |
| **MCP** | **High — small server, real distribution.** Build third, in parallel with web. | An MCP server exposing the engine as tools (e.g. `check_token(mint)`, `explain_claim(claim_id)`), resources (verdict reports, methodology docs) and prompts (standard questions). Transports: stdio (local) or Streamable HTTP (remote). **VERIFIED** (official spec, modelcontextprotocol.io, updated 2026-11-24): JSON-RPC 2.0, stateless self-contained requests, per-request capability negotiation, `server/discover`, and optional extensions including Tasks (async long-running work), Skills over MCP, and MCP Apps (interactive UI inline in conversations). OAuth-based authorisation for protected remote servers. Official SDKs exist for TypeScript, Python and others (secondary sources). | The model, not Tailproof, decides what the user sees. A host agent can summarise, truncate or reword the verdict, drop the INSUFFICIENT EVIDENCE caveat, or call the tool with the wrong mint (ticker instead of mint — the same identity trap as §5, now executed by an agent). Tool descriptions are treated as untrusted by hosts (spec security section, VERIFIED). The server must return the verdict as structured data with the evidence embedded, and must refuse ticker-only calls the same way the web UI does (return candidates, not a guess). Rate limiting / abuse by agent loops calling the tool repeatedly is a real cost vector. | A read-only MCP server is small (a handful of tools over the existing engine). No write tools, no swap tool, no wallet interaction — ever. |
| **Solana Blink** | **Technically buildable, distribution broken — deprioritise.** | An Actions API: `actions.json` at the domain root mapping URL patterns to API paths, CORS `Access-Control-Allow-Origin: *`, a GET endpoint returning `ActionGetResponse` (icon, title, description, label, linked actions) and a POST endpoint that takes the user's public key and returns a base64-encoded transaction. Spec is the `@solana/actions-spec` package (v1.0, Dec 2025 per secondary sources; **INFERRED** from the spec text reproduced in multiple sources). | **The client layer has collapsed.** **VERIFIED** (Phantom developer docs, docs.phantom.com): "Phantom has discontinued support for Blinks. Blink buttons no longer trigger transactions in Phantom, and there are no plans to resume support." Phantom was the largest Blink client. Backpack/OKX rendering on X was reported in July 2025 with no 2026 confirmation found (UNKNOWN). Dialect's own client/extension and dial.to interstitial still render Blinks on surfaces Tailproof controls (secondary sources). X unfurling cannot be relied on. A Blink also cannot express a read-only verdict: the spec is transaction-oriented — GET returns metadata, POST must return a transaction. There is no "show me the report" Blink. So a Tailproof Blink can only be a *transaction* (i.e. the swap), not the verdict — which is exactly the coupling §7.3 warns against. | Do not build for MVP. Revisit only if a Blink client with real distribution re-emerges. A shareable *link to the web verdict page* is the correct shareable artefact, not a Blink. |

**Sequencing recommendation (INFERRED):** web chat first (reference
implementation, owns the evidence rendering); MCP second (same engine,
smallest incremental code, reaches agents — a named customer segment);
Telegram third (largest distribution, but a second rendering surface
and a bot-impersonation risk to manage); Blink last or never, and only
as a transaction action, never as the verdict itself.

## 7.3 The Jupiter swap action — safety assessment

### How a swap action actually works (VERIFIED from Jupiter docs and
### secondary technical sources)

- Quote then swap: `GET /swap/v1/quote` (or v2 `GET /swap/v2/order`)
  with `inputMint`, `outputMint`, `amount` in **atomic units** and
  `slippageBps` as an integer (50 = 0.5%), then `POST /swap/v1/swap`
  with the whole `quoteResponse` echoed back, which returns a
  base64-encoded versioned transaction for the user's wallet to sign.
  The older `quote-api.jup.ag/v6` host is dead (secondary sources,
  consistent); current hosts are `lite-api.jup.ag/swap/v1` (keyless,
  low-volume) and `api.jup.ag/swap/v1` (free API key) / `/swap/v2`
  (recommended for new systems). A quote carries `priceImpactPct`,
  `otherAmountThreshold` (the on-chain minimum-receive guard) and a
  `contextSlot`; a transaction expires with its blockhash (~150 slots,
  ~1 minute, secondary source).
- Jupiter's Tokens API also exposes `audit` flags and, per secondary
  sources, a `/swap/v2/shield` safety check — the shield endpoint is
  **UNKNOWN** (reported in one secondary source, not verified against
  official docs here) and must be verified before it is relied on.
- Jupiter's own warnings exist: JupShield flags such as Not Sellable,
  Not Verified, Low Liquidity, Low Organic Activity, New Listing are
  surfaced on token pages (VRFD FAQ, VERIFIED), and unverified tokens
  trade with a warning banner. Jupiter verification is not an
  endorsement (VRFD FAQ, VERIFIED).

### The core safety problem

A swap button next to a verdict creates an implication the product
explicitly disclaims: "Tailproof checked this, so it is safe to buy."
That implication is created by *placement and adjacency*, not by
wording — a user who sees LOWER CONCERN + a prominent "Swap on
Jupiter" button will read the button as an endorsement, whatever the
fine print says. The risk is worst exactly where Tailproof is weakest:
a copycat mint the user pasted, a token whose identity is MEDIUM
confidence, or a verdict built on thin history. A swap executed on the
wrong mint is irreversible.

### Safeguards (mandatory, not optional)

**What must never be shown:**

1. Never show a swap action on a **HIGH RISK** verdict, or on any
   verdict where identity confidence is LOW or UNRESOLVED. The
   button must be absent, not greyed out with a tooltip — a disabled
   button still teaches the user that the swap is one tap away once
   the verdict improves.
2. Never show a swap action on an **INSUFFICIENT EVIDENCE** verdict.
3. Never pre-fill an amount, a slippage, or a direction. The user
   must choose the amount and the direction (buy/sell) on Jupiter's
   own surface or in an explicit confirmation step.
4. Never execute, sign, or hold keys. Tailproof must never touch a
   private key, never auto-sign, and never submit a transaction.
   The swap transaction is built by Jupiter and signed in the user's
   own wallet.
5. Never swap by ticker. The swap must be built from the exact mint
   in the verdict, displayed in full next to the button, and the
   user must confirm the mint matches the one they asked about.
6. Never show a swap for a token whose mint authority is live, or
   whose pool the engine has not verified as the pool the quote
   routes through. (Which pool a Jupiter quote routes through is
   Jupiter's routing decision; Tailproof must not claim the route
   is the pool it analysed.)
7. Never present a quote as a price guarantee. Quotes move; a
   quote shown in chat is stale within seconds.

**What must always be true when a swap action is shown:**

1. **Separation:** the verdict and its evidence come first and
   complete; the swap is a separate, visually subordinate section
   below a divider, labelled as a third-party action, not part of
   the verdict.
2. **Explicit disclaimer, adjacent to the button, in plain language:**
   "This is a link to swap on Jupiter. Tailproof's checks do not
   make this token safe. You can still lose money, including all of
   it. Verify the mint address matches the token you mean before
   you sign anything." Shorter is not better here — the disclaimer
   must be visible without tapping.
3. **Mint shown in full** next to the action, plus the pool the
   analysis used, plus the as-of time of the verdict. If the
   verdict is older than the product's freshness window, the swap
   action must be hidden until the verdict is refreshed.
4. **Fresh quote at signing time.** Any quote fetched for display
   must be re-fetched immediately before the transaction is built,
   and the user must see the live price impact and minimum-receive
   (`otherAmountThreshold`) before signing. A price impact above a
   stated threshold (e.g. >2% — **HYPOTHESIS**, to be set from
   validated data, not from this research) must block the action
   with an explicit warning, not a quiet default.
5. **JupShield / audit flags shown, not hidden.** If Jupiter flags
   the token (Not Sellable, Low Liquidity, Low Organic Activity,
   New Listing) or the audit shows live mint/freeze authority, the
   swap action must be hidden and the flag shown as evidence.
6. **Link out, don't embed, for MVP.** The safest MVP form is a
   link to the token's Jupiter page (`jup.ag/tokens/{mint}`), not
   an in-chat transaction builder. Embedding Jupiter's swap widget
   or building the transaction in-chat adds slippage, blockhash
   expiry, priority-fee and simulation failure modes that Tailproof
   would own without adding safety. In-chat swap construction is a
   later phase, gated on the safeguards above being tested.
7. **Logging:** every swap-action display and click is logged with
   the verdict level, identity confidence and as-of time, so that
   a later incident can be reconstructed. (Privacy: log the mint
   and the verdict, not the user's wallet or amount.)

**Riskiest finding (Part 7):** the most dangerous interface is not
the Blink — it is a *working* Jupiter swap button next to a
LOWER CONCERN verdict on a token whose identity was resolved at
MEDIUM confidence. That combination is likely in normal use (most
tokens are unverified, so MEDIUM is the common case), and it is
exactly where a user will mistake "lower concern" for "safe". If
the product cannot enforce the separation and the mint-confirmation
step, the swap action should be removed entirely and replaced with
a link. A risk-intelligence product that becomes a buy button has
failed its own premise.

## 7.4 The verdict taxonomy — assessment

The four levels: **LOWER CONCERN / CAUTION / HIGH RISK /
INSUFFICIENT EVIDENCE.**

### Is the taxonomy defensible?

**INFERRED: yes, with three fixes.** The four levels are the right
*shape*: three graded risk levels plus an explicit "we don't know"
level is the minimum honest set, and it avoids the two classic
failures — a binary safe/unsafe claim, and a numeric score that
invents precision (Tailproof's own principle forbids invented trust
scores and probabilities, and a 0–100 score would be exactly that).
But the taxonomy as stated has three weaknesses:

1. **"LOWER CONCERN" reads as "safe".** It is a comparative phrase
   ("lower [than what?]") that users will hear as approval. It
   should be rendered in the product as "Lower concern — based on
   the evidence checked" with the evidence list immediately
   attached, and never shortened to a green tick or a "safe" label
   in any interface. Consider renaming to "NO CONCERN FOUND (in the
   evidence checked)" — **HYPOTHESIS**, needs user testing; do not
   rename on the basis of this research alone.
2. **There is no level for "evidence points in opposite directions".**
   A token can have clean authorities and a verified badge *and* a
   collapsing market structure. Forcing that into CAUTION loses the
   disagreement, which is itself evidence. The fix is not a fifth
   level: it is a mandatory "conflicting evidence" note attached to
   any verdict where material claims disagree, with both sides
   shown. **INFERRED.**
3. **The levels have no published triggers yet.** A taxonomy without
   pre-registered trigger rules is a vibe. The triggers must come
   from Part 4's signal validation: each level must be defined by
   which validated signals fired, over which window, with what
   thresholds — and thresholds must be set on training data and
   frozen before evaluation. Until Part 4 validates at least one
   signal, **no verdict above INSUFFICIENT EVIDENCE can be
   defended for a predictive claim**, and the product must say so.
   (A verdict can still report *observed facts* — e.g. "mint
   authority is live" — without a predictive claim; the taxonomy
   must distinguish "observed risk factor present" from "adverse
   outcome predicted".)

### What should trigger each level (principles, not thresholds)

Thresholds are Part 4's job. The principles that constrain them:

- **HIGH RISK** — only on pre-registered, validated triggers, or on
  a single decisive observed fact whose meaning is not statistical
  (e.g. mint authority live *and* a large mint after launch;
  a pool whose liquidity was removed with no migration — each
  defined precisely in Part 4). HIGH RISK must never be triggered
  by a single unvalidated signal, by low volume alone, or by
  "unverified" alone. A HIGH RISK verdict must list the trigger
  rule it fired, verbatim, with its evidence.
- **CAUTION** — one or more validated risk factors present, or a
  validated signal firing below its HIGH threshold, or material
  disagreement between evidence sources. CAUTION is the default
  landing zone for "something is off but not decisive" — which is
  also why its triggers must be written down, or everything will
  drift into CAUTION and the level will mean nothing.
- **LOWER CONCERN** — the checks that could have fired, did not,
  *and the data needed to run them was actually present*. A token
  with no history cannot be LOWER CONCERN. The verdict must name
  the checks run and their coverage (e.g. "daily history complete
  to creation, 2026-10-27 → 2026-12-02; 1m history covers the last
  17h only").
- **INSUFFICIENT EVIDENCE** — the default when the required data is
  missing, stale, contradictory, or the identity is UNRESOLVED.
  It is not a mild CAUTION and must not be rendered as one. It
  must state *what is missing* ("no daily history before
  2026-06-03; bonding-curve phase has 1 candle") so the user can
  see what would change the verdict.

### What happens when evidence is missing

- Missing evidence **downgrades the verdict to INSUFFICIENT
  EVIDENCE** for any claim that depends on it; it never upgrades a
  verdict and never silently narrows the claim. If the volume
  signal needs 30 days of history and only 4 days exist, the
  volume claim is INSUFFICIENT EVIDENCE, and the overall verdict
  cannot be LOWER CONCERN on the strength of the other signals
  unless the verdict explicitly scopes itself ("lower concern on
  authority and holder checks only; volume not assessed").
- Every verdict carries: `verdict`, `as_of` (timestamp),
  `identity_confidence`, `checks_run` (with coverage per check),
  `checks_not_run` (with reason), `evidence` (per claim, with
  source + URL + as-of), and `conflicting_evidence` (possibly
  empty). A verdict without these fields is not a Tailproof
  verdict.
- Verdicts expire. A verdict is a snapshot at `as_of`; the product
  must show its age and must re-run the engine (not re-display a
  cached verdict) when the freshness window has passed or when new
  material evidence arrives. **INFERRED:** without expiry, a
  LOWER CONCERN verdict from before a rug will be screenshotted
  and used as if it were current — the product must make that
  misuse hard by dating every rendering.

## 7.5 Part 7 — conclusions and sequencing

- **VERIFIED:** Web chat and MCP are both buildable on the existing
  engine with small, standard components; Telegram is buildable
  with a thin adapter plus a later Mini App; the Blink client
  layer has collapsed (Phantom discontinued, VERIFIED) and the
  Actions spec cannot express a read-only verdict anyway.
- **VERIFIED:** Jupiter verification is not an endorsement, and
  Jupiter's own FAQ says so; any swap action must carry that
  meaning in its placement and wording, not just in fine print.
- **INFERRED:** The riskiest product decision is not which chat
  platform to pick, but whether to show a swap action at all. The
  recommendation is: link out to Jupiter for MVP, hide the action
  on HIGH RISK / INSUFFICIENT EVIDENCE / LOW or UNRESOLVED
  identity, never pre-fill, always show the full mint, and log
  every display.
- **HYPOTHESIS:** The verdict taxonomy is defensible once its
  triggers are pre-registered from validated signals (Part 4) and
  once LOWER CONCERN is always rendered with its evidence and
  coverage attached. Until then, verdicts must be labelled as
  provisional and scoped to the checks actually run.
- **UNKNOWN:** Whether Backpack/OKX still render Blinks on X in
  2026; whether the Jupiter `/swap/v2/shield` endpoint exists and
  is usable; the exact Telegram Bot API rate limits (secondary
  sources converge, official docs not checked in this research);
  whether the Jupiter Tokens API search stays keyless (docs
  conflict; verified working keyless on 2 Dec 2026).

---

## Sources

**Official docs (primary):**
- Jupiter VRFD FAQ — https://docs.jup.ag/user-docs/launch/vrfd/faq
  (updated 2026-11-12; read 2 Dec 2026)
- Jupiter Verify FAQ — https://verified.jup.ag/faq (read 2 Dec 2026)
- Jupiter Tokens API — https://developers.jup.ag/docs/tokens
  (read 2 Dec 2026)
- Jupiter token-list repository (deprecated) —
  https://github.com/jup-ag/token-list/ ("Deprecated — all PRs will
  be closed. This has been replaced by Jupiter Verify.")
- Phantom, "Blinks support discontinued" —
  https://docs.phantom.com/developer-powertools/solana-actions-and-blinks
  (read 2 Dec 2026)
- Model Context Protocol specification —
  https://modelcontextprotocol.io/specification (updated 2026-11-24;
  read 2 Dec 2026); versioned spec
  https://modelcontextprotocol.io/specification/2025-11-25
- Solana Actions specification (`@solana/actions-spec`) —
  https://socket.dev/npm/package/@solana/actions-spec/overview/2.1.0-beta
  (spec text as published in the package; read 2 Dec 2026)
- Orca, "How to verify your token on Jupiter" —
  https://docs.orca.so/create/listings/jupiter (read 2 Dec 2026)

**Secondary sources (used for technical detail, labelled as such
in the text):**
- Solana Compass, token verification and token metadata guides —
  https://solanacompass.com/solana/tokens/token-verification and
  https://solanacompass.com/solana/tokens/token-metadata
- Builderz, "Solana Blinks Guide: Ship an Action in 5 Steps" —
  https://builderz.dev/blog/solana-blinks-actions-guide
- Jupiter Swap API technical notes (hosts, atomic units, slippage,
  v1/v2) — https://github.com/ernanibmurtinho/solana-api-skill/blob/HEAD/skill/apis/jupiter.md
  and https://github.com/locallaunchsc-cloud/solana-dev-skills/blob/HEAD/jupiter-swap/SKILL.md
  and https://btb.finance/agents/protocols/jupiter-aggregator
- Telegram Bot API rate limits — https://www.tgt247.com/blog/telegram-mini-app-api-rate-limiting-2026.html
  and https://github.com/altsoph/altbbs/blob/HEAD/docs/02-telegram-apps-analysis.md
  (converging secondary claims; official core.telegram.org not
  checked in this research)
- Metaplex metadata mutability —
  https://www.alchemii.io/blog/what-is-metaplex-token-metadata and
  https://nolimitnodes.com/blog/solana-token-risk-scanner-mint-freeze-authority

**Live evidence generated for this document (2 Dec 2026):**
- `~/workspace/tailproof-validation/evidence/jupiter_tokens_act_family.json`
  — Jupiter Tokens API v2 responses (HTTP 200, no key) for ACT,
  ACT3, ACTII and Actlll.
- `~/workspace/tailproof-feasibility/REPORT.md`,
  `~/workspace/tailproof-feasibility/sample.json`,
  `~/workspace/tailproof-feasibility/evidence/probe_pages.json`,
  `~/workspace/tailproof-feasibility/evidence/ohlcv_results.json`
  (18 pools; the report's "22" is a counting error — see grounding
  note at the top of this document), and
  `~/workspace/tailproof-validation/evidence/audit_checks.json`
  (Part 1 audit recomputation).

## Open questions for the parent report

1. LaunchLab lineage: can Jupiter or GeckoTerminal link a LaunchLab
   curve to its CPMM destination? (UNKNOWN — blocks MEDIUM+
   identity confidence for LaunchLab tokens.)
2. Does the Jupiter Tokens API search stay keyless, and what is its
   rate limit? (Docs conflict; verified keyless on 2 Dec 2026.)
3. Backpack/OKX Blink rendering in 2026 — confirm or drop Blink
   from the roadmap entirely.
4. Does `/swap/v2/shield` exist and what does it return? (Reported
   in one secondary source only.)
5. Exact Telegram Bot API rate limits from core.telegram.org.
6. Should "LOWER CONCERN" be renamed to reduce the safe-reading?
   Needs user testing, not more research.
7. Verdict trigger rules — owned by Part 4; this document sets
   only the principles they must satisfy.
