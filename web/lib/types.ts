/**
 * Typed contract for the Tailproof backend API (backend/main.py).
 *
 * The frontend NEVER implements investigation logic: every figure on
 * screen comes from the backend's deterministic engine
 * (src/tailproof/service.py::check_mint) via this contract. Fields
 * the backend does not return are rendered as unknown — never
 * invented, never zero-filled.
 */

export type InvestigationStatus = "running" | "completed" | "failed";

export interface HealthResponse {
  status: string;
  version?: string;
  coingecko?: {
    status?: string;
    used: number | null;
    limit: number;
  };
}

export interface InvestigationSummary {
  investigation_id: string;
  status: InvestigationStatus;
  mint: string;
  pool: string | null;
  verdict: string | null;
  verdict_reason: string | null;
  coingecko_calls_this_run: number | null;
  duration_s: number | null;
  error: string | null;
  created_at: string | null;
  /** WS6: WS3 completion status from the stored classification
   *  (complete / partial / failed / unknown) — null until the run
   *  completes and the classification is attached. */
  completion_status?: string | null;
}

export interface DiscoveredPool {
  address: string;
  name: string | null;
  dex: string | null;
  program: string | null;
  base_token_address: string | null;
  quote_token_address: string | null;
  pool_created_at: string | null;
  fdv_usd: string | null;
  reserve_in_usd: string | null;
  is_base_side: boolean;
  quote_is_wsol: boolean;
  measurable_candidate: boolean;
  not_measured_reason: string | null;
}

export interface IdentitySection {
  mint: string;
  name: string | null;
  symbol: string | null;
  decimals: number | string | null;
  confidence: string | null;
  pools: DiscoveredPool[];
  launchpad_hint: Record<string, unknown> | null;
  launchpad_note: string | null;
  /** Attested migration links (F3). Absent on records that predate
   *  the backend fix — never invented, never backfilled. */
  migration_links?: MigrationLink[] | null;
  token_lookup_error: string | null;
  pools_error: string | null;
  pools_complete: boolean;
}

/** One attested Pump.fun migration link, as serialised in the report JSON. */
export interface MigrationLink {
  source_pool: string;
  destination_pool: string;
  slot: number | null;
  signature: string | null;
  evidence_ref: string | null;
}

/** One hourly OHLCV candle from the report data
 *  (`MarketSummary.ohlcv_candles`): money fields are strings
 *  (Decimal serialised), timestamps are unix + ISO. The candle
 *  volume is a cross-check only, never the window volume. */
export interface OhlcvCandle {
  timestamp_unix: number;
  timestamp_iso: string;
  open: string;
  high: string;
  low: string;
  close: string;
  volume_usd: string;
}

export interface MarketSummary {
  pool: string;
  token_mint: string;
  from_iso: string;
  to_iso: string;
  trade_count: number | null;
  volume_usd: string | null;
  volume_complete: boolean;
  volume_data_quality: string | null;
  pages_fetched: number | null;
  current_price_usd: string | null;
  current_fdv_usd: string | null;
  current_reserve_in_usd: string | null;
  current_as_of: string | null;
  ohlcv_status: string | null;
  /** Hourly candles when the OHLCV attempt retrieved them; null
   *  when no OHLCV was attempted or the lookup failed, [] when
   *  attempted and empty. Optional: records completed before the
   *  GeckoTerminal OHLCV path (8 Dec 2026) do not carry the
   *  OHLCV fields below. */
  ohlcv_candles?: OhlcvCandle[] | null;
  ohlcv_hours_expected?: number | null;
  ohlcv_candles_received?: number | null;
  ohlcv_candle_volume_usd?: string | null;
  ohlcv_error?: string | null;
  /** "coingecko" | "geckoterminal" — which provider supplied (or
   *  was attempted for) the candles; null when none attempted. */
  ohlcv_source?: string | null;
  /** True when the earliest candle starts before the window
   *  (the partial creation-hour candle); true when the latest
   *  candle's hour runs past the window end. */
  ohlcv_first_candle_partial?: boolean | null;
  ohlcv_last_candle_overlaps_window_end?: boolean | null;
  reserve_warning: string | null;
  error: string | null;
  skipped_missing_volume: number | null;
}

/** Route 2 narrow: the CURRENT liquidity for the measured pool
 *  (report.py `LiquidityObservation.current_liquidity`) — the two
 *  vault balances now, priced with the pool's current prices.
 *  Classification is always OBSERVED; `liquidity_usd` is null
 *  when a side could not be priced (native balances still
 *  reported, never an invented USD figure). Null `current_liquidity`
 *  on the observation means no read ran. */
export interface CurrentLiquidity {
  pool: string;
  classification: "OBSERVED";
  sol_vault: string;
  token_vault: string;
  sol_amount: number;
  sol_decimals: number;
  sol_ui_amount: string;
  token_amount: number;
  token_decimals: number;
  token_ui_amount: string;
  token_symbol: string | null;
  sol_price_usd: string | null;
  token_price_usd: string | null;
  sol_usd: string | null;
  token_usd: string | null;
  liquidity_usd: string | null;
  unpriced_reason: string | null;
  sol_slot: number | null;
  token_slot: number | null;
  observed_at_utc: string;
  error?: string;
}

export interface LiquidityObservation {
  pool: string;
  token_mint: string;
  horizon_iso: string | null;
  boundary_tx_hash: string | null;
  boundary_liquidity_usd: string | null;
  side_gap_pct: string | null;
  data_quality: string | null;
  classification: string | null;
  classification_reasons: string[];
  classification_version: string | null;
  limitation: string | null;
  walk_complete: boolean | null;
  deposit_detection_verified: boolean | null;
  boundary_verified_onchain_last: boolean | null;
  lp_event_count: number | null;
  unknown_event_count: number | null;
  error: string | null;
  evidence_refs: string[];
  /** BEI-2026-12-04-01 on-chain locators: the boundary slot,
   *  block time (unix seconds), and vault addresses. Null when
   *  the measurement failed or the RPC did not return them. */
  boundary_slot?: number | null;
  boundary_block_time?: number | null;
  sol_vault?: string | null;
  token_vault?: string | null;
  /** Route 2 narrow: current liquidity for this pool, or null
   *  when no current vault-balance read ran (e.g. records
   *  predating Route 2). Carries `error` when the read failed. */
  current_liquidity?: CurrentLiquidity | { error: string } | null;
}

export interface EvidenceEntry {
  filename: string;
  sha256: string;
  size_bytes?: number;
  timestamp_utc?: string;
  label?: string;
  note?: string;
}

/** One structured finding from the engine (report.py §6:
 *  `label, subject, text, evidence_refs, limitation`). */
export interface StructuredFinding {
  label: string;
  subject: string | null;
  text: string;
  evidence_refs: string[];
  limitation: string | null;
}

/** Independent on-chain mint facts (report.py: `solana_mint` —
 *  supply, decimals, authorities from `getAccountInfo`). */
export interface SolanaMintFacts {
  supply?: number | null;
  decimals?: number | null;
  is_initialized?: boolean | null;
  mint_authority?: string | null;
  freeze_authority?: string | null;
  account_owner?: string | null;
  error?: string | null;
}

/** One of the 20 largest token accounts (Route 1, report.py:
 *  `largest_accounts.accounts[]` — raw amount, share of supply,
 *  and whether it is a known pool vault). */
export interface LargestTokenAccount {
  address: string;
  amount_raw: number;
  share_of_supply_pct: number | null;
  is_pool_vault: boolean;
  vault_label: string | null;
}

/** The Route 1 largest-accounts read (report.py:
 *  `largest_accounts`). Absent on records completed before
 *  Route 1; `error` when the lookup failed. The accounts are
 *  the largest token accounts — pool vaults included — never
 *  verified human holders, and they establish no holder count. */
export interface LargestAccounts {
  observed_at_utc?: string | null;
  source?: string | null;
  accounts?: LargestTokenAccount[];
  accounts_returned?: number | null;
  total_share_of_supply_pct?: number | null;
  supply_known?: boolean | null;
  error?: string | null;
}

/** One Route 4 risk-relevant fact (report.py: `risk_facts[]` —
 *  value, evidence, observation time, classification, and the
 *  plain-language lines saying what it means and what it does
 *  not establish). `address` carries a pubkey the fact is about
 *  (a mint or freeze authority), so renderers can show it
 *  mode-aware; `value` itself stays plain text. Facts only —
 *  no score, tier, verdict, or trade recommendation. */
export interface RiskFact {
  id: string;
  subject: string;
  classification: "VERIFIED" | "OBSERVED" | "INFERRED" | "UNKNOWN";
  value: string;
  address?: string | null;
  evidence: string;
  observed_at_utc: string;
  means: string;
  does_not_establish: string;
}

/** One source of one disagreement pair (report.py: §11 —
 *  `disagreements[]`, Insight 03). Copied from
 *  `web/components/DisagreementSection.tsx`, the component that
 *  renders these records; the two shapes mirror the Python
 *  detector output (`src/tailproof/disagreement.py`). */
export type DisagreementOutcome =
  | "agree"
  | "disagree"
  | "one_side_unmeasured"
  | "both_unmeasured";

export interface DisagreementSource {
  source: string;
  measured: boolean;
  value: string | number | string[] | null;
  value_text: string;
  observed_at_utc: string | null;
  complete?: boolean;
}

export interface PriceVerification {
  comparable: boolean;
  difference: {
    gap_bps: string | null;
    impact_bps: string | null;
    residual_bps: string | null;
  } | null;
  observed_at_utc: {
    gap_seconds: number | null;
    comparison_window_seconds: number;
  };
  materiality: {
    threshold_bps: string;
    large_threshold_bps: string;
    band: string;
  };
  resolution_status: string;
  resolution_reason: string;
  confidence: string;
}

export interface DisagreementRecord {
  pair_id: string;
  subject: string;
  outcome: DisagreementOutcome;
  classification: "VERIFIED" | "OBSERVED" | "INFERRED" | "UNKNOWN" | null;
  sources: DisagreementSource[];
  note: string;
  price_verification?: PriceVerification;
}

/** The deployer/creator record (report.py: `creator` — from
 *  tailproof.identity.creator). Only "complete" names a creator;
 *  every other status renders as UNKNOWN with its reason.
 *  `holding` is the creator's current holding for this run (a
 *  fresh snapshot, never carried forward). Absent on records
 *  completed before the creator fact. */
export interface CreatorRecord {
  status:
    | "complete"
    | "incomplete"
    | "failed"
    | "unsupported"
    | "unconfirmed"
    | "not_attempted";
  mint: string;
  creator?: string | null;
  creation_signature?: string | null;
  creation_slot?: number | null;
  creation_block_time?: string | null;
  creation_block_time_unix?: number | null;
  token_name?: string | null;
  token_symbol?: string | null;
  confirmations?: string[];
  first_purchase_amount_raw?: number | null;
  first_purchase_token_account?: string | null;
  pages_walked?: number | null;
  signatures_walked?: number | null;
  walk_complete?: boolean | null;
  observed_at_utc?: string | null;
  error?: string | null;
  holding?: {
    source: "largest_accounts" | "token_accounts_by_owner";
    balance_raw: number;
    token_account?: string | null;
    observed_at_utc?: string | null;
  } | null;
  holding_error?: string | null;
}

/** One of the top owners in a holder census (report.py:
 *  `holder_census.distribution[]` — owner, summed raw balance
 *  across its accounts for this mint, share of supply, and
 *  whether any of its accounts is a known pool vault). */
export interface CensusTopOwner {
  owner: string;
  amount_raw: number;
  share_of_supply_pct: number | null;
  account_addresses?: string[];
  is_pool_vault: boolean;
  vault_label: string | null;
}

/** The holder census (report.py: `holder_census` — from
 *  Helius DAS `getTokenAccounts`, normalized). Only "complete"
 *  names a holder count: the distinct-owner non-zero count,
 *  supply cross-checked when supply was known. Every other
 *  status renders as UNKNOWN with its reason. The census is a
 *  snapshot at `observed_at_utc` — never a historical count —
 *  and it does not establish bundling or entity-level
 *  concentration. Absent on records completed before the
 *  census. */
export interface HolderCensus {
  status: "complete" | "incomplete" | "failed" | "not_attempted";
  mint?: string | null;
  observed_at_utc?: string | null;
  source?: string | null;
  holder_count?: number | null;
  account_count?: number | null;
  zero_balance_account_count?: number | null;
  distinct_owners_all?: number | null;
  total_share_of_supply_pct?: number | null;
  top_10_share_pct?: number | null;
  /** Top-10 concentration over non-vault holders only (founder
   * ruling 11 Dec 2026): labelled pool vaults stay labelled in
   * the census but are excluded from this figure. */
  top_10_non_vault_share_pct?: number | null;
  pool_vault_share_pct?: number | null;
  labelled_pool_vault_owner_count?: number | null;
  top_25_share_pct?: number | null;
  top_50_share_pct?: number | null;
  top_100_share_pct?: number | null;
  long_tail_share_pct?: number | null;
  supply_match?: boolean | null;
  supply_known?: boolean | null;
  non_zero_supply_sum_raw?: number | null;
  distribution?: CensusTopOwner[];
  pages_walked?: number | null;
  /** Full walks performed in the run that produced this record:
   *  1 normally, 2 when the supply cross-check failed once and
   *  the walk was re-walked from page 1. */
  walk_attempts?: number | null;
  retrieved_from?: string | null;
  error?: string | null;
}

/** One LP holder of a pool (report.py:
 *  `liquidity_lock.pools[].lp_top_holders[]` — owner, summed
 *  raw LP balance across its accounts for the LP mint, share
 *  of LP supply, and whether the owner is the identified
 *  creator wallet). */
export interface LiquidityLockTopHolder {
  owner: string;
  amount_raw: number;
  share_of_lp_supply_pct: number | null;
  account_addresses?: string[];
  is_creator: boolean;
}

/** One pool's lock determination (report.py:
 *  `liquidity_lock.pools[]` — pool address, program, LP mint,
 *  status, LP mint supply and authorities, holder walk, top LP
 *  holders, supply reconciliation, evidence references,
 *  reason, and the locker-registry limitation). Only "locked"
 *  and "unlocked" are determinations; "unresolved" is the
 *  honest outcome when the evidence does not decide. */
export interface LiquidityLockPool {
  pool: string;
  dex?: string | null;
  lp_mint?: string | null;
  status: "locked" | "unlocked" | "unresolved";
  lp_mint_supply?: number | null;
  lp_mint_decimals?: number | null;
  lp_mint_authority?: string | null;
  lp_mint_freeze_authority?: string | null;
  lp_holder_count?: number | null;
  lp_accounts_walked?: number | null;
  lp_pages_walked?: number | null;
  lp_walk_complete?: boolean | null;
  lp_top_holders?: LiquidityLockTopHolder[];
  lp_non_zero_sum_raw?: number | null;
  lp_supply_reconciled?: boolean | null;
  evidence?: string[];
  observed_at_utc?: string | null;
  reason?: string | null;
  limitation?: string | null;
}

/** The liquidity-lock check (report.py: `liquidity_lock` —
 *  from the LP mint read + DAS holder walk, R4). Only
 *  "complete" means every attempted pool was determined;
 *  "incomplete" means some were, the rest unresolved with
 *  their reasons. Every pool carries its own status and
 *  reason; unresolved is never a guess. Absent on records
 *  completed before the lock check. */
export interface LiquidityLock {
  status: "complete" | "incomplete" | "failed" | "not_attempted";
  mint?: string | null;
  observed_at_utc?: string | null;
  pools?: LiquidityLockPool[];
  pools_attempted?: number | null;
  pools_determined?: number | null;
  pools_unresolved?: number | null;
  pools_skipped?: number | null;
  retrieved_from?: string | null;
  error?: string | null;
}

/** One in-scope pool found by the owner scan (report.py:
 *  `owner_scan.pools[]` — pool address, program, mints, vaults,
 *  whether it is in the provider lists, and vault balances as
 *  read). An on-chain-only pool carries no boundary-liquidity
 *  figure: its boundary liquidity is UNAVAILABLE, not a number. */
export interface OwnerScanPool {
  address: string;
  dex?: string | null;
  base_mint?: string | null;
  quote_mint?: string | null;
  base_vault?: string | null;
  quote_vault?: string | null;
  lp_mint?: string | null;
  pool_open_time?: number | null;
  pool_created_at?: string | null;
  in_provider_lists: boolean;
  base_vault_amount_raw?: number | null;
  quote_vault_amount_raw?: number | null;
  vault_balances_observed_at?: string | null;
  vault_balances_verified?: boolean | null;
  vault_balance_error?: string | null;
}

/** The on-chain owner scan (report.py: `owner_scan` — batched
 *  `getMultipleAccounts` over the census owners, program checked
 *  before parsing). Only "complete" names a pool list: every
 *  in-scope pool that exists on-chain, each marked in provider
 *  lists or on-chain-only. The scan covers Raydium AMM V4 and
 *  PumpSwap only, and pools whose vaults were closed are
 *  invisible to it — the `coverage` statement says so verbatim.
 *  Absent on records completed before the owner scan. */
export interface OwnerScan {
  status: "complete" | "incomplete" | "failed" | "not_attempted";
  mint?: string | null;
  observed_at_utc?: string | null;
  source?: string | null;
  pools?: OwnerScanPool[];
  pool_count?: number | null;
  on_chain_only_count?: number | null;
  in_provider_lists_count?: number | null;
  provider_lists_complete?: boolean | null;
  owners_scanned?: number | null;
  batches?: number | null;
  census_observed_at_utc?: string | null;
  retrieved_from?: string | null;
  coverage?: string | null;
  error?: string | null;
}

/** One wallet in a transfer trace (report.py: `transfer_trace`
 *  — the `targets[]` entry for one traced wallet). A target is
 *  one wallet whose direct token transfers were walked; the
 *  window fields say exactly which signature window was
 *  walked. `window_complete` is false when the walk hit the
 *  per-run signature budget — the window is then BOUNDED, not
 *  the wallet's full history. */
export interface TransferTraceTarget {
  wallet: string;
  role: "creator" | "creation_transaction_signer" | string;
  status: "complete" | "incomplete" | "failed" | string;
  token_accounts?: string[];
  signatures_walked?: number | null;
  signatures_walked_this_run?: number | null;
  transactions_fetched?: number | null;
  transactions_fetched_this_run?: number | null;
  transfers_found?: number | null;
  pages_walked?: number | null;
  pages_walked_this_run?: number | null;
  window_newest_signature?: string | null;
  window_oldest_signature?: string | null;
  /** Window bounds as ISO timestamps (module field names
   *  `window_newest` / `window_oldest` — the report normalizer
   *  keeps them verbatim). */
  window_newest?: string | null;
  window_oldest?: string | null;
  window_complete?: boolean | null;
  error?: string | null;
}

/** One observed direct token transfer (report.py:
 *  `transfer_trace` — the `transfers[]` entry for one SPL
 *  token-program instruction). `traced` says which side of the
 *  transfer belongs to a traced wallet ("in" = received by it,
 *  "out" = sent by it, "self" = between two traced wallets).
 *  A counterparty is a wallet only when its token-account
 *  owner was established (`*_owner_established` true); otherwise
 *  the token-account address is reported and the owner is
 *  explicitly not established — never presented as a wallet. */
export interface TransferTraceEvent {
  signature: string;
  instruction_index: string;
  instruction_type: "transfer" | "transferChecked" | "transferCheckedWithFee" | string;
  slot?: number | null;
  block_time?: string | null;
  block_time_unix?: number | null;
  amount_raw: number;
  amount_ui?: number | null;
  decimals?: number | null;
  source_token_account: string;
  source_owner?: string | null;
  source_owner_established: boolean;
  destination_token_account: string;
  destination_owner?: string | null;
  destination_owner_established: boolean;
  traced: Record<string, "in" | "out" | "self" | string>;
}

/** The transfer trace (report.py: `transfer_trace` — the
 *  bounded `getSignaturesForAddress` walk of the creator wallet
 *  and the other creation-transaction signers, with each
 *  transaction decoded for JOB token transfers). Only
 *  "complete" or "incomplete" names observed transfers; an
 *  incomplete trace is still a walked window with real
 *  transfers, stated with its window. Observed transfers are
 *  transfers only: they do not establish a relationship,
 *  common control, or coordination between the wallets
 *  involved. Absent on records completed before the trace. */
export interface TransferTrace {
  status: "complete" | "incomplete" | "failed" | "not_attempted" | string;
  mint?: string | null;
  observed_at_utc?: string | null;
  targets?: TransferTraceTarget[];
  transfers?: TransferTraceEvent[];
  transfer_count?: number | null;
  wallets_traced?: number | null;
  signatures_walked?: number | null;
  transactions_fetched?: number | null;
  transactions_skipped_failed?: number | null;
  transactions_fetch_failed?: number | null;
  transfers_skipped_unverified?: number | null;
  instructions_unparsed?: number | null;
  derivation?: {
    creator_wallet?: string | null;
    creation_transaction_signers?: string[];
    note?: string | null;
  } | null;
  creation_signature?: string | null;
  retrieved_from?: string | null;
  error?: string | null;
}

/** Exit simulation (insight 04, report.py: `executability`, §B).
 *  One quoted exit tier: what a sell of `sell_usd` would realise,
 *  quoted on the Jupiter Swap API v1 endpoint (quote only — no
 *  swap executed). All money figures are exact decimal strings.
 *  Absent on records completed before the exit simulation. */
export interface ExitTier {
  sell_usd: string;
  token_amount_raw: string;
  token_amount_ui: string;
  out_amount_sol: string;
  realised_usd: string;
  slippage_pct: string;
  jupiter_price_usd: string;
  gap_bps: string;
  price_impact_pct: string | null;
  price_impact_raw: string | null;
  route_pool_addresses: string[];
  route_uses_measurable_pool: boolean;
  jupiter_swap_usd_value: string | null;
  quoted_at_utc: string;
  endpoint: string;
}

/** Exit simulation record (insight 04). `status` is "ok" (all
 *  tiers quoted), "partial" (some quoted, the rest failed — see
 *  `failed_tiers`) or "unknown" (nothing quoted — see `reason`).
 *  `classification` is OBSERVED when at least one tier was quoted,
 *  else UNKNOWN. Never a score, risk tier, or safe/scam verdict. */
export interface ExecutabilityResult {
  mint: string;
  pool: string | null;
  status: "ok" | "partial" | "unknown" | string;
  classification: string;
  spot_price_usd: string | null;
  spot_source: string | null;
  sol_price_usd: string | null;
  decimals: number | null;
  tiers: ExitTier[];
  failed_tiers: { sell_usd: string; reason: string }[];
  reason: string | null;
  evidence_refs: string[];
}

/** Executable exit depth for the measured pool (Ko-Rema slice 1,
 *  report.py: `executable_liquidity`). Derived deterministically
 *  from the stored exit tiers; one pool only, never whole-market.
 *  `token_wide.statement` is always null in this lane: the 80%
 *  gate (D-3) governs manipulation-cost aggregation elsewhere,
 *  not liquidity coverage, so no token-wide claim can render.
 *  Absent on records served before the section existed; the API
 *  derives it at serve time from the stored tiers. */
export interface ExecutableLiquidity {
  status: "ok" | "partial" | "unknown" | string;
  classification: string;
  pool: string | null;
  pool_identity: {
    address: string | null;
    dex: string | null;
    base_asset: string | null;
    quote_asset: string | null;
    measurable_candidate: boolean | null;
  };
  reserves: {
    boundary_liquidity_usd: string | null;
    boundary_classification: string | null;
    boundary_at_utc: string | null;
    current_liquidity_usd: string | null;
    current_observed_at_utc: string | null;
    current_classification: string | null;
    status: string;
    alignment_with_quotes?: string;
    alignment_delta_seconds?: number | null;
    note: string;
  };
  what_was_measured: string;
  how_measured: string;
  spot_price_usd: string | null;
  spot_source: string | null;
  coverage: {
    pools_measured: number;
    pools_discovered: number | null;
    fraction_pct: string | null;
    gate_pct: string;
    gate_passed: boolean;
    identity_verified?: boolean | null;
    duplicate_pool_identities_removed?: number;
    token_wide_claim_allowed: boolean;
    gate_applies_to: string;
  };
  scope_statement: string;
  represents: string;
  does_not_establish: string;
  sensitivity: {
    sell_usd: string;
    realised_usd: string | null;
    slippage_pct: string | null;
    price_impact_pct: string;
    quoted_at_utc: string | null;
    wording: string;
  } | null;
  depth_estimates: {
    target_impact_pct: string;
    method: "interpolated" | "lower_bound" | "upper_bound" | "measured_tier" | "unknown" | string;
    capital_usd: string | null;
    bracketing_tiers_usd: string[];
    quote_times_utc: (string | null)[];
    wording: string;
  }[];
  token_wide: {
    status: string;
    statement: string | null;
    reason: string;
  };
  confidence: {
    per_pool: { level: string; basis: string };
    market_scope: { level: string; basis: string };
  };
  duplicate_tiers?: { sell_usd: string; resolution: string }[];
  unresolved: string[];
  evidence_refs: string[];
}

/** Manipulation cost for the measured pool (Ko-Rema lane,
 *  report.py: `manipulation_cost`). What moving the measured
 *  pool's price by the material 10% would have cost, from the
 *  stored tiers (interpolation between tiers, lower bound
 *  beyond the largest — never extrapolated) and the
 *  impact-adjusted spot-vs-execution residuals. Scope and
 *  coverage render before any figure; below the 80% gate
 *  (D-3) `token_wide.statement` is null and the token-wide
 *  cost is UNKNOWN. `finding_kind` is vulnerability or
 *  insufficient evidence — cost alone never demonstrates
 *  manipulation. Absent on records served before the section
 *  existed; the API derives it at serve time. */
export interface ManipulationCost {
  status: "ok" | "partial" | "unknown" | string;
  classification: string;
  finding_kind: "vulnerability" | "insufficient_evidence" | string;
  demonstrated_manipulation: string;
  pool: string | null;
  scope_statement: string;
  coverage: {
    pools_measured: number;
    pools_discovered: number | null;
    fraction_pct: string | null;
    gate_pct: string;
    gate_passed: boolean;
    identity_verified?: boolean | null;
    duplicate_pool_identities_removed?: number;
    token_wide_claim_allowed: boolean;
    gate_applies_to: string;
  };
  reference_price_usd: string | null;
  reference_source: string | null;
  material_move_pct: string;
  midpoint_pct: string;
  sensitivity: ExecutableLiquidity["sensitivity"];
  observations: {
    sell_usd: string;
    realised_usd: string | null;
    price_impact_pct: string;
    quoted_at_utc: string | null;
    route_uses_measurable_pool: boolean;
  }[];
  assumptions: string[];
  cost_estimates: (ExecutableLiquidity["depth_estimates"][number] & {
    workings?: string;
  })[];
  residuals: {
    tier_usd: string | number | null;
    comparable: boolean;
    observed_gap_bps: string | null;
    impact_bps: string | null;
    residual_bps: string | null;
    band: string;
    exceeds_materiality: boolean;
    resolution_status: string | null;
    spot_observed_at_utc: string | null;
    quoted_at_utc: string | null;
    gap_seconds: number | null;
    equivalence_reasons: string[];
  }[];
  residual_interpretation: string;
  price_verification: {
    band: string;
    disputed: boolean;
    comparable_tiers: number;
    usable_tiers: number;
    basis: string;
  };
  reserve_check: {
    boundary_liquidity_usd: string | null;
    boundary_classification: string | null;
    boundary_at_utc: string | null;
    agrees_with_tiers: string;
    note: string;
  };
  excluded_tiers: { sell_usd: string | null; reason: string }[];
  duplicate_tiers: { sell_usd: string; resolution: string }[];
  failed_tiers: { sell_usd: string; reason: string }[];
  token_wide: {
    status: string;
    statement: string | null;
    reason: string | null;
  };
  confidence: ExecutableLiquidity["confidence"];
  unresolved: string[];
  does_not_establish: string;
  evidence_refs: string[];
}

/** Adversarial review (Ko-Rema bounded first slice, report
 *  §12; `src/tailproof/adversarial.py`). Deterministic
 *  challenges derived from evidence in the record. Surviving a
 *  challenge never means safe; `not_run` establishes nothing;
 *  a failed challenge records the conclusion as not retained
 *  as stated and revision goes through R6 — the review never
 *  edits the conclusion. Absent on records served before the
 *  review existed; the API derives it at serve time. */
export interface AdversarialChallenge {
  id: string;
  subject: string;
  finding: string;
  challenge: string;
  evidence_in_record: string;
  outcome: "survived" | "did_not_survive" | "not_run";
  outcome_reason: string;
  effect_on_conclusion: string;
  evidence_refs: string[];
  /** Unknowns this challenge could not close; any open item
   * keeps the disposition at retained_with_open_challenges. */
  open_items?: string[];
}

export interface AdversarialReview {
  status: string;
  method: string;
  challenges: AdversarialChallenge[];
  excluded: string[];
  summary: {
    challenges_run: number;
    survived: number;
    did_not_survive: number;
    not_run: number;
  };
  conclusion_disposition:
    | "retained"
    | "retained_with_open_challenges"
    | "not_retained_as_stated"
    | string;
  conclusion_disposition_reason: string;
  revision_route: string;
  does_not_establish: string;
}

/** R1 conclusion block (readability programme; founder D1, 10 Dec
 *  2026). The JSON contract — field names are stable. The
 *  assessment is one of the five R1 values, derived by the §7
 *  decision table in src/tailproof/report.py; `direction` is the
 *  extended D4 direction (one unified conclusion object, one
 *  direction signal — D4 subsumed, no separate `lean` key);
 *  confidence level is "limited" | "moderate" | "substantial"
 *  (confidence in the assessment's evidential basis, not
 *  confidence the token is safe or dangerous). No risk tier, no
 *  score, no recommendation. Absent on records served before the
 *  conclusion existed — the API derives it at serve time, so the
 *  frontend treats absence as "not served", never as a conclusion
 *  of its own. */
export interface ReportConclusionReason {
  title: string;
  detail: string;
  evidence_refs: string[];
}

/** One severity finding (§2): the finding, its severity class
 *  (Material | Significant | Noting) and its evidence refs. */
export interface ReportConclusionSeverityFinding {
  finding: string;
  severity_class: "Material" | "Significant" | "Noting" | string;
  evidence_refs: string[];
}

/** One reassuring finding (§5 left column). */
export interface ReportConclusionReassuring {
  text: string;
  evidence_refs: string[];
}

/** One check that simply found nothing (§5 middle column),
 *  recorded with its scope. */
export interface ReportConclusionFoundNothing {
  text: string;
  scope: string;
  evidence_refs: string[];
}

/** Coverage (§3 C5): what the assessment does and does not
 *  rest on, shown in the same block as the assessment. */
export interface ReportConclusionCoverage {
  pools_measured: number;
  pools_discovered: number;
  volume_complete: boolean;
  material_unknown_count: number;
}

export interface ReportConclusion {
  assessment: string;
  /** Extended D4 direction, shown for all five outcomes. */
  direction:
    | "towards_risk"
    | "away_from_identified_risk"
    | "not_established";
  summary: string;
  stance: string;
  confidence: {
    level: string;
    basis: string;
  };
  meaning: {
    established: string[];
    not_established: string[];
    why_caution: string;
  };
  reasons: ReportConclusionReason[];
  /** Severity findings (Classes A–C), Material first. */
  severity: ReportConclusionSeverityFinding[];
  /** Reassuring findings (§5 left column). */
  reassuring: ReportConclusionReassuring[];
  /** Checks that simply found nothing (§5 middle column). */
  found_nothing: ReportConclusionFoundNothing[];
  /** Coverage (§3 C5). */
  coverage: ReportConclusionCoverage;
  /** Unresolved questions, most-material first (§4 M5). */
  unresolved: string[];
}

/** R6 conclusion revision provenance (report.py:
 *  `conclusion_revision`): present on a report whose conclusion
 *  was re-evaluated against a prior investigation for the same
 *  mint. `changed` false is the explicit no-change record. */
export interface ReportConclusionRevision {
  changed: boolean;
  revised_at: string;
  prior_investigation_id?: string | null;
  source_investigation_id?: string | null;
  source?: string | null;
  previous_assessment?: string | null;
  current_assessment?: string | null;
  changes: string[];
}

/** One superseded conclusion preserved in `conclusion_history`. */
export interface ReportConclusionHistoryEntry {
  conclusion: ReportConclusion;
  investigation_id?: string | null;
  superseded_at: string;
  superseded_by_investigation_id?: string | null;
  changes: string[];
}

/** R6 supersession marker on a prior report
 *  (`conclusion_superseded_by`): its conclusion is preserved but
 *  no longer authoritative; a later investigation revised it. */
export interface ReportConclusionSupersededBy {
  investigation_id?: string | null;
  revised_at: string;
  changed: boolean;
  current_assessment?: string | null;
  changes: string[];
}

/** One pool's attested creation record (report.py:
 *  `pool_creations.pools[address]`). `status` is "complete" when
 *  the creation was attested on-chain (oldest-signature match or
 *  a creation instruction); "unattested" when first appearance
 *  is not creation evidence (e.g. Manifest market accounts are
 *  not program-derived addresses). `migration` is present only
 *  when the pool was created by a migration from another pool —
 *  the source pool, destination pool and the migration
 *  transaction. Absent on records completed before pool
 *  creations were recorded. */
export interface PoolCreationRecord {
  pool: string;
  dex: string | null;
  status: "complete" | "unattested" | string;
  creation_block_time: string | null;
  creation_slot: number | null;
  creation_signature: string | null;
  verification_method: string | null;
  evidence: string | null;
  error: string | null;
  migration: {
    slot: number | null;
    signature: string | null;
    source_pool: string | null;
    destination_pool: string | null;
    evidence_ref: string | null;
  } | null;
  walk_complete?: boolean | null;
}

/** Pool-creation attestation for the report (report.py:
 *  `pool_creations`). `pools` is keyed by pool address. Absent
 *  on records completed before the attestation. */
export interface PoolCreations {
  status: string;
  pool_count?: number | null;
  attested_count?: number | null;
  pools: Record<string, PoolCreationRecord>;
  observed_at_utc?: string | null;
  error?: string | null;
}

/** Same-name / same-symbol candidate discovery (report.py:
 *  `candidate_discovery`). `error` carries the incompleteness
 *  reason when the search hit a page cap — the candidate set is
 *  then incomplete and no earlier-mint claim can be made from
 *  it. Absent on records completed before candidate discovery. */
export interface CandidateDiscovery {
  status?: string | null;
  candidate_count?: number | null;
  error: string | null;
}

/** Originality outcome (report.py: `originality`). `is_earliest`
 *  is the engine's verdict among the candidates checked; it is
 *  not a proof that no earlier mint exists when
 *  `candidate_discovery.error` records an incomplete search.
 *  Absent on records completed before originality. */
export interface OriginalityRecord {
  status: string;
  is_earliest?: boolean | null;
  earliest_mint?: string | null;
  earlier_mint?: string | null;
  candidate_count?: number | null;
  complete?: boolean | null;
  error?: string | null;
}

/** The engine's JSON report (src/tailproof/report.py::build_report). */
export interface CheckReport {
  mint: string;
  generated_at_utc: string;
  verdict: string;
  verdict_reason: string;
  verdict_rule: string;
  /** L1 conclusion block (see ReportConclusion). Absent on records
   *  completed before the conclusion was added to the report JSON. */
  conclusion?: ReportConclusion | null;
  /** R6: how this conclusion relates to the prior investigation
   *  for the same mint, plus every superseded conclusion. Absent
   *  on a first investigation and on older records. */
  conclusion_revision?: ReportConclusionRevision | null;
  conclusion_history?: ReportConclusionHistoryEntry[] | null;
  conclusion_superseded_by?: ReportConclusionSupersededBy | null;
  /** Engine's own structured findings (§6) — the authoritative
   *  finding list, rendered in ReportView next to the locally
   *  derived findings. Absent on records completed before the
   *  structured findings were added to the report JSON. */
  findings?: StructuredFinding[];
  /** Source attribution from the record itself: market data is
   *  CoinGecko ("Powered by CoinGecko …") when CoinGecko data was
   *  present, on-chain evidence is the Solana RPC line when
   *  on-chain evidence exists. Rendered verbatim; never assumed. */
  attribution?: {
    market_data?: string | null;
    on_chain_evidence?: string | null;
  };
  /** True when the check ran degraded (CoinGecko unavailable —
   *  pools discovered via independent Solana RPC). */
  degraded_mode?: boolean;
  coingecko_coverage?: string | null;
  solana_mint?: SolanaMintFacts | null;
  largest_accounts?: LargestAccounts | null;
  /** Holder census (report.py: `holder_census`, §10). Absent
   *  on records completed before the census. */
  holder_census?: HolderCensus | null;
  /** Liquidity-lock check (report.py: `liquidity_lock`, §10).
   *  Absent on records completed before the lock check. */
  liquidity_lock?: LiquidityLock | null;
  /** Owner scan (report.py: `owner_scan`, §B/§10). Absent on
   *  records completed before the owner scan. */
  owner_scan?: OwnerScan | null;
  /** Transfer trace (report.py: `transfer_trace`, §E/§10).
   *  Absent on records completed before the trace. */
  transfer_trace?: TransferTrace | null;
  /** Exit simulation (report.py: `executability`, §B). Absent
   *  on records completed before the exit simulation. */
  executability?: ExecutabilityResult | null;
  /** Executable exit depth, measured pool (Ko-Rema slice 1). */
  executable_liquidity?: ExecutableLiquidity | null;
  /** Manipulation cost, measured pool (Ko-Rema lane). */
  manipulation_cost?: ManipulationCost | null;
  /** Route 4 risk-relevant facts (report.py: `risk_facts`,
   *  §10). Absent on records completed before Route 4. */
  risk_facts?: RiskFact[] | null;
  /** Source disagreements (report.py: `disagreements`, §11).
   *  Absent on records completed before Insight 03. */
  disagreements?: DisagreementRecord[] | null;
  /** Adversarial review (report §12). Absent on records
   *  served before the review existed. */
  adversarial_review?: AdversarialReview | null;
  /** Deployer/creator record (report.py: `creator`, §10).
   *  Absent on records completed before the creator fact. */
  creator?: CreatorRecord | null;
  /** Pool-creation attestation (report.py: `pool_creations`).
   *  Absent on records completed before the attestation. */
  pool_creations?: PoolCreations | null;
  /** Same-name / same-symbol candidate discovery (report.py:
   *  `candidate_discovery`). Absent on records completed before
   *  candidate discovery. */
  candidate_discovery?: CandidateDiscovery | null;
  /** Originality outcome (report.py: `originality`). Absent on
   *  records completed before originality. */
  originality?: OriginalityRecord | null;
  solana_pools?: unknown;
  sections: string[];
  identity: IdentitySection;
  market: MarketSummary[];
  liquidity_observations: LiquidityObservation[];
  errors: string[];
  evidence_entries: EvidenceEntry[];
}

export interface Investigation extends InvestigationSummary {
  verdict_reason: string | null;
  report_markdown: string | null;
  report: CheckReport | null;
  evidence_entries: EvidenceEntry[];
  /** WS6: WS3 classified output attached to the stored report
   *  (claims, coverage matrix, completion status, action trace).
   *  Absent on records completed before WS6 attached it. */
  classification?: ReportClassification | null;
  /** F4 (readability programme, Phase 2): the agent task that
   *  produced this investigation, when one did — written by the
   *  runtime when the investigation reaches a terminal state
   *  (with finish-path backstops). Absent on direct engine
   *  checks and on records completed before F4; absence is
   *  honest, never backfilled. */
  task_id?: string | null;
  /** F4: the objective as the agent understood it (the task's
   *  objective request, verbatim), when the producing task had
   *  one. Absent on direct engine checks and pre-F4 records. */
  objective?: string | null;
}

/** WS6: WS3 report-level classification (backend/agent_classification.py).
 *  Claims carry VERIFIED / OBSERVED / INFERRED / UNKNOWN; coverage
 *  statuses are available / partial / unavailable / not_collected;
 *  completion is complete / partial / failed / unknown (unknown when
 *  no evaluator record exists — never assumed complete). */
export interface ClassificationClaim {
  id: string;
  subject: string | null;
  classification: "VERIFIED" | "OBSERVED" | "INFERRED" | "UNKNOWN" | string;
  text: string;
  evidence_refs: string[];
  evidence_status: string | null;
  inference_basis: string | null;
  observed_at: string | null;
  limitation: string | null;
}

export interface ClassificationCoverage {
  area: string;
  status: "available" | "partial" | "unavailable" | "not_collected" | string;
  source: string | null;
  observed_at: string | null;
  freshness: string | null;
  note: string | null;
}

export interface ClassificationCompletion {
  status: "complete" | "partial" | "failed" | "unknown" | string;
  reason: string | null;
}

export interface ClassificationAction {
  action_id: string | null;
  tool: string | null;
  kind: string | null;
  status: string | null;
  created_at: string | null;
}

export interface ReportClassification {
  mint: string | null;
  generated_at_utc: string | null;
  verdict: string | null;
  completion: ClassificationCompletion;
  claims: ClassificationClaim[];
  coverage: ClassificationCoverage[];
  conflicts: unknown[];
  unknowns: string[];
  action_trace: ClassificationAction[];
  attribution: {
    status?: string;
    market_data?: string;
    on_chain_evidence?: string;
  };
  violations: { rule: string; detail: string }[];
}

/** WS6: an agent task (WS1 record, public-safe summary). */
export interface AgentTask {
  task_id: string;
  state: string;
  objective: string;
  owner: string;
  subject: { kind?: string; mint?: string | null } | null;
  success_criteria: string[] | null;
  budgets: Record<string, number> | null;
  source: string | null;
  created_at: string | null;
  updated_at: string | null;
}

/** WS6: §13.2 progress view for one task. */
export interface TaskPlanStep {
  action_id: string | null;
  tool: string | null;
  purpose: string | null;
  /** done: a completed tool record matches this step's tool +
   *  arguments. in_progress: the step the agent is executing
   *  now. planned: neither yet. */
  status: "done" | "in_progress" | "planned";
}

/** Gap 1: the agent's current plan, from the stored task
 *  checkpoint (backend/progress.py build_plan_view). Null until
 *  the agent has planned its first step. */
export interface TaskPlan {
  reasoning_summary: string | null;
  planner: string | null;
  steps: TaskPlanStep[];
  expected_evidence: string[];
  known_gaps: string[];
  stop_conditions: string[];
}

export interface TaskProgress {
  task_id: string;
  state: string;
  stage: string;
  objective: string | null;
  trying_to_establish: string[];
  purpose: string | null;
  plan: TaskPlan | null;
  completed_actions: {
    action_id: string | null;
    tool: string | null;
    arguments: Record<string, unknown> | null;
    status: string | null;
  }[];
  actions_completed: number;
  tool_calls: number;
  sources: { area: string | null; status: string | null; detail: string | null }[];
  waiting: string | null;
  needs_user_input: boolean;
  needs_input_reason: string | null;
  remaining_budget: {
    tool_calls: number;
    actions: number;
    max_tool_calls: number;
    max_actions: number;
  };
  investigation_id: string | null;
  investigation_status: string | null;
  completion: ClassificationCompletion | null;
  updated_at: string | null;
}

/** WS6: a monitoring subscription (WS5 record). */
export interface WatchRulePreview {
  version: string;
  rule_text: string;
  conditions: { type: string; threshold_pct?: number }[];
  cadence_seconds: number;
  cadence_label: string;
  duration_days: number;
  expires_at: string;
  max_checks: number;
  checks: string[];
  never_does: string[];
  preview_lines: string[];
}

export interface WatchCheckLogEntry {
  checked_at: string | null;
  status: "baseline" | "fired" | "skipped" | "gap";
  reason: string;
  observation_id: string | null;
  investigation_id: string | null;
  evidence_values: Record<string, Record<string, string | number | null>>;
  solana_evidence?: Record<
    string,
    {
      solana_slot: number | null;
      boundary_slot: number | null;
      measured_liquidity_usd: string | null;
      measured_liquidity_classification: string | null;
      measured_at_utc: string | null;
      boundary_tx_hash: string | null;
    }
  >;
  gaps: string[];
  event_ids: (string | null)[];
}

export interface MonitorSubscription {
  subscription_id: string;
  owner: string;
  mint: string;
  pool: string | null;
  objective: string;
  conditions: { type: string; threshold_pct?: number }[];
  cadence_seconds: number;
  cooldown_seconds: number;
  state: string;
  baseline_status: string | null;
  watch_rule?: WatchRulePreview | null;
  max_checks?: number | null;
  checks_done?: number | null;
  expires_at?: string | null;
  created_at: string | null;
  updated_at: string | null;
}

/** WS6: one monitoring observation (WS5 record, from
 *  backend/monitoring.py extract_observation). A failed observation
 *  carries no values — the detector can never compare against it.
 *  `current_reserve_in_usd` is recorded for context only: the engine
 *  has verified it unreliable on long-tail pools and it is never a
 *  detection input. */
export interface MonitorObservation {
  observation_id: string;
  subscription_id: string;
  owner: string;
  mint: string | null;
  status: "collected" | "failed";
  observed_at: string | null;
  investigation_id: string | null;
  source: string | null;
  coverage: {
    identity_resolved: boolean;
    pools_discovered: string[];
    pools_discovered_complete: boolean;
    market_pools: number;
    liquidity_pools: number;
  } | null;
  pools: { address: string; name: string | null; program: string | null }[];
  market: Record<
    string,
    {
      volume_usd: string | null;
      trade_count: number | null;
      volume_complete: boolean;
      window_from: string | null;
      window_to: string | null;
      current_price_usd: string | null;
      current_fdv_usd: string | null;
      current_reserve_in_usd: string | null;
      reserve_warning: string | null;
      error: string | null;
    }
  >;
  liquidity: Record<
    string,
    {
      boundary_liquidity_usd: string | null;
      classification: string | null;
      evidence_refs: string[];
      boundary_tx_hash: string | null;
    }
  >;
  gaps: string[];
  error: string | null;
}

/** WS6: a detected monitoring event (WS5 record). */
export interface MonitorEvent {
  event_id: string;
  subscription_id: string;
  mint: string;
  event_type: string;
  /** R5 (M1): plain-language description, derived at serve time by
   *  describe_event — the same wording the alert pipeline uses. */
  description?: string | null;
  scope: string | null;
  rule: string | null;
  baseline_value: string | null;
  current_value: string | null;
  delta: string | null;
  delta_pct: number | null;
  units: string | null;
  detected_at: string | null;
  status: string;
  follow_up_task_id: string | null;
  investigation_id: string | null;
  notification_id: string | null;
}

export interface AssistantToolCall {
  name: string;
  arguments?: Record<string, unknown>;
}

/** One step of the backend's plan for a turn
 *  (src/tailproof/ai/planner.py `PlanStep.to_dict`). */
export interface AssistantPlanStep {
  tool: string;
  arguments: Record<string, unknown>;
  purpose: string;
}

/** One thing the plan cannot establish
 *  (planner `PlanGap.to_dict`; same shape as an interpreter
 *  unknown). */
export interface AssistantPlanGap {
  topic: string;
  what: string;
  why: string;
  closes_gap: string;
}

/** The backend's plan for a turn
 *  (planner `InvestigationPlan.to_dict`). */
export interface AssistantPlan {
  category: string;
  categories: string[];
  steps: AssistantPlanStep[];
  gaps: AssistantPlanGap[];
  answerable: boolean;
  summary: string;
}

/** One compact tool result (backend/assistant.py
 *  `_compact_tool_result`): the tool, whether it succeeded, and
 *  the key scalars a reader needs to check the trace. The extra
 *  fields vary by tool (e.g. `pools_discovered` /
 *  `total_trades` / `total_volume_usd` on get_market_overview,
 *  `observations` on get_liquidity_observations, `found` /
 *  `matches` on get_evidence, `rows` / `warnings` on
 *  compare_tokens); the panel renders them generically. */
export interface AssistantToolResult {
  tool: string;
  ok: boolean;
  error?: string | null;
  [key: string]: unknown;
}

/** One interpreted claim (interpreter `Claim.to_dict`). */
export interface AssistantInterpretationClaim {
  text: string;
  classification: string;
  evidence_refs: string[];
}

/** The interpreter's reading of a turn's tool results
 *  (interpreter `Interpretation.to_dict`): claims with
 *  classifications, plus the unknowns the results leave open. */
export interface AssistantInterpretation {
  claims: AssistantInterpretationClaim[];
  unknowns: AssistantPlanGap[];
  text: string;
  evidence_refs: string[];
}

export interface AssistantResponse {
  session_id: string;
  reply: string;
  tool_calls: AssistantToolCall[];
  evidence_refs: string[];
  provider: string;
  fallback: boolean;
  /** Why the reply fell back, when it did: "not_configured" (no LLM
   *  set up for this deployment), "provider_failed" (a configured
   *  model failed this turn), "guided_question" (a guided
   *  question answered deterministically from the stored report —
   *  the same plain-language answer whether the LLM is available
   *  or not), or "number_validation" (insight 05: a figure the
   *  model wrote did not round-match the stored report, so the
   *  prose was replaced with a deterministic template quoted from
   *  the report). Null when no fallback happened. */
  fallback_reason?:
    | "not_configured"
    | "provider_failed"
    | "guided_question"
    | "number_validation"
    | null;
  /** Insight 05: the LLM number validation outcome for this turn
   *  ({ok, checked, skipped, mismatches, matched}), when a
   *  completed report was in context; null otherwise. */
  number_validation?: {
    ok: boolean;
    checked: number;
    skipped: number;
    mismatches: {
      prose: string;
      value: string;
      nearest_fact: string | null;
      nearest_fact_path: string | null;
    }[];
    matched: { prose: string; fact_path: string }[];
  } | null;
  /** WS6: the agent task this turn concerns (assistant rewired
   *  through task creation). Null on legacy Q&A turns. */
  task_id?: string | null;
  task_state?: string | null;
  /** WS6: §13.2 progress, present on task-progress turns. */
  progress?: TaskProgress | null;
  /** The plan the backend made for this turn, the compact results
   *  of the tools it ran, and the interpreter's reading of those
   *  results — the execution trace, rendered by AssistantPanel so
   *  tool execution is visible, not just claimed. Absent on turns
   *  from a backend without the trace, and on restored transcript
   *  entries (which carry the plan only). */
  plan?: AssistantPlan | null;
  tool_results?: AssistantToolResult[] | null;
  interpretation?: AssistantInterpretation | null;
}

/** PR 2 (web-to-agent, B1–B6): the compact terminal result of a
 *  linked investigation task, from the stored task result only
 *  (backend/assistant_turns.py `_linked_result_summary`). Null
 *  while the task is not terminal — never an invented summary. */
export interface LinkedTaskResultSummary {
  summary?: string | null;
  termination?: string | null;
  termination_reason?: string | null;
  gaps?: string[];
  unknowns?: string[];
  conflicts?: string[];
}

/** PR 2: the live view of the investigation task an async
 *  assistant turn started, as carried on the turn poll
 *  (`linked_task` — backend/assistant_turns.py
 *  `linked_task_view`). `progress` is the §13.2 progress view
 *  (stage, completed actions, investigation id/status);
 *  `evidence_refs` merges the stored result's refs with refs
 *  checkpointed mid-run. Absent entirely when the turn started
 *  no task. */
export interface LinkedTaskView {
  task_id: string;
  state: string;
  objective: string | null;
  investigation_id: string | null;
  investigation_status: string | null;
  progress: TaskProgress | null;
  evidence_refs: string[];
  result_summary: LinkedTaskResultSummary | null;
  updated_at: string | null;
}

/** PR 2: one async assistant turn (D-INT-2), as returned by
 *  POST /api/assistant with `async_turn: true` (202) and by
 *  GET /api/assistant/turns/{turn_id}. `result` is the full
 *  assistant response once the turn completes, else null.
 *  `linked_task` is the live view of the investigation task
 *  this turn started, when one exists. */
export interface AssistantTurn {
  turn_id: string;
  session_id: string | null;
  /** Turn vocabulary: queued / running / needs_input /
   *  completed / failed / cancelled. */
  state: string;
  task_state: string | null;
  /** The objective — the user's message, persisted on the turn
   *  task (B2). */
  message: string | null;
  mint: string | null;
  investigation_id: string | null;
  progress: {
    stage: string | null;
    state_label: string | null;
  };
  result: AssistantResponse | null;
  error: { kind?: string; message?: string } | null;
  /** The investigation task id, once the turn's response
   *  carries one. */
  task_id?: string | null;
  task_state_of_investigation?: string | null;
  linked_task?: LinkedTaskView | null;
  created_at: string | null;
  updated_at: string | null;
}

/** One stored transcript entry (backend/main.py transcript endpoint,
 *  D7). ``seq`` is the server-assigned order — never order by ``ts``.
 *  Assistant entries carry the display fields; ``superseded`` entries
 *  are never returned by the endpoint. */
export interface TranscriptEntry {
  seq: number;
  role: "user" | "assistant";
  content: string;
  ts: number;
  tool_calls?: AssistantToolCall[];
  evidence_refs?: string[];
  provider?: string;
  fallback?: boolean;
  fallback_reason?:
    | "not_configured"
    | "provider_failed"
    | "guided_question"
    | "number_validation"
    | null;
  superseded?: boolean;
  /** The plan the backend made for this turn (stored with the
   *  assistant entry; tool results and interpretation are not
   *  stored in the transcript, so restored turns show the plan
   *  only). */
  plan?: AssistantPlan | null;
  /** Insight 05: the LLM number validation outcome for this turn,
   *  when a completed report was in context. */
  number_validation?: {
    ok: boolean;
    checked: number;
    skipped: number;
    mismatches: {
      prose: string;
      value: string;
      nearest_fact: string | null;
      nearest_fact_path: string | null;
    }[];
    matched: { prose: string; fact_path: string }[];
  } | null;
}

export interface TranscriptResponse {
  investigation_id: string;
  entries: TranscriptEntry[];
  /** True when older turns were dropped by the 10-turn cap. */
  truncated: boolean;
}

export const INSUFFICIENT_EVIDENCE = "INSUFFICIENT EVIDENCE";

/* ------------------------------------------------------------------ */
/* D7 transcript restore + comparison list (Tier 1).                   */
/*                                                                     */
/* The contract below is the specified backend contract                */
/* (GET /api/investigations/{id}/transcript on the D7 branch,          */
/* GET /api/comparisons on the Tier 1 branch). Fields the backend      */
/* does not return are optional here so the UI renders defensively     */
/* — never invented, never zero-filled.                                */
/* ------------------------------------------------------------------ */

/** One stored transcript entry (D7). Entries are ordered by server
 *  `seq`, never by `ts` (`ts` is server ms at append time; `seq` is
 *  the monotonic per-investigation order). Assistant entries carry
 *  the same display fields as a live AssistantResponse; user entries
 *  carry only role/content/ts. `superseded` entries are excluded by
 *  the endpoint and never reach the UI. */
export interface TranscriptEntry {
  seq: number;
  role: "user" | "assistant";
  content: string;
  ts: number;
  tool_calls?: AssistantToolCall[];
  evidence_refs?: string[];
  provider?: string;
  fallback?: boolean;
  fallback_reason?:
    | "not_configured"
    | "provider_failed"
    | "guided_question"
    | "number_validation"
    | null;
  superseded?: boolean;
}

/** D7 transcript response. `entries: []` is an honest empty state
 *  (no stored turns — including all pre-D7 turns, which were never
 *  stored), not an error. `truncated` is true when the 10-turn cap
 *  dropped older turns (first returned entry has seq > 1). */
export interface TranscriptResponse {
  investigation_id: string;
  entries: TranscriptEntry[];
  truncated: boolean;
}

/** Stored-comparison list (Tier 1: GET /api/comparisons). The
 *  endpoint returns the same Comparison records as the single
 *  endpoints, newest first; the envelope is unwrapped in lib/api.ts,
 *  so the caller only ever sees the record array. */
export type ComparisonList = Comparison[];

/** True when the report verdict is the plain-language summary. */
export function isPlainLanguageSummary(report: CheckReport | null): boolean {
  return report !== null && report.verdict !== INSUFFICIENT_EVIDENCE;
}

/* ------------------------------------------------------------------ */
/* /compare — Screen D (Phase E, compare-design.md §§4–5).             */
/*                                                                     */
/* The contract below is the specified backend contract                */
/* (POST /api/comparisons, GET /api/comparisons/{id}); the Tier 1      */
/* backend worker implements it on its own branch. Fields the          */
/* backend does not return are optional here so the UI renders         */
/* defensively — never invented, never zero-filled.                    */
/* ------------------------------------------------------------------ */

/** Comparability of one field row: `yes` / `partial` / `no`. */
export type Comparability = "yes" | "partial" | "no";

/** One field-comparison row (compare-design §4.2). Values are the
 *  backend's display strings/numbers, or null when absent. */
export interface ComparisonFieldRow {
  field: string;
  label?: string | null;
  value_a: string | number | null;
  value_b: string | number | null;
  comparable: Comparability;
  comparability_reason: string | null;
  classification_a: string | null;
  classification_b: string | null;
  difference: "higher" | "lower" | "equal" | "not-comparable" | null;
}

/** One comparison slot: the investigation behind a column. */
export interface ComparisonSlot {
  investigation_id: string;
  mint: string | null;
  name: string | null;
  symbol: string | null;
  created_at: string | null;
  verdict?: string | null;
}

/** Staleness of the two slot reports (Tier 1 backend/comparison.py:
 *  a slot older than 24h makes the comparison `partial`). */
export interface ComparisonStaleness {
  slot_a_created_at: string | null;
  slot_b_created_at: string | null;
  slot_a_age_hours: number | null;
  slot_b_age_hours: number | null;
  slot_a_stale: boolean;
  slot_b_stale: boolean;
  note: string | null;
}

/** A stored comparison record (compare-design §4.1). */
export interface Comparison {
  comparison_id: string;
  slot_a_investigation_id: string;
  slot_b_investigation_id: string;
  created_at: string | null;
  updated_at?: string | null;
  basis: string;
  status: "complete" | "partial";
  field_comparisons: ComparisonFieldRow[];
  difference_summary: string | null;
  comparability_warnings: string[];
  staleness?: ComparisonStaleness | null;
  slot_a?: ComparisonSlot | null;
  slot_b?: ComparisonSlot | null;
}
