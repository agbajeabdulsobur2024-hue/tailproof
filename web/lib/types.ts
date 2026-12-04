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
  token_lookup_error: string | null;
  pools_error: string | null;
  pools_complete: boolean;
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
  reserve_warning: string | null;
  error: string | null;
  skipped_missing_volume: number | null;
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
}

export interface EvidenceEntry {
  filename: string;
  sha256: string;
  size_bytes?: number;
  timestamp_utc?: string;
  label?: string;
  note?: string;
}

/** The engine's JSON report (src/tailproof/report.py::build_report). */
export interface CheckReport {
  mint: string;
  generated_at_utc: string;
  verdict: string;
  verdict_reason: string;
  verdict_rule: string;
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
}

export interface AssistantToolCall {
  name: string;
  arguments?: Record<string, unknown>;
}

export interface AssistantResponse {
  session_id: string;
  reply: string;
  tool_calls: AssistantToolCall[];
  evidence_refs: string[];
  provider: string;
  fallback: boolean;
  /** Why the reply fell back, when it did: "not_configured" (no LLM
   *  set up for this deployment) or "provider_failed" (a configured
   *  model failed this turn). Null when no fallback happened. */
  fallback_reason?: "not_configured" | "provider_failed" | null;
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
  fallback_reason?: "not_configured" | "provider_failed" | null;
  superseded?: boolean;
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
  fallback_reason?: "not_configured" | "provider_failed" | null;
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
