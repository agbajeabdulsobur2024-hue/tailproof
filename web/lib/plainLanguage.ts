/**
 * Plain-language layer for the investigation report (beginner
 * readability, slice 1).
 *
 * One shared module owns every plain line: the glossary (plan §2),
 * the KPI / verdict "so what" lines (plan §3.1–§3.2), and the
 * guided questions (plan §4). Every function is pure and derives
 * its figures from the report record it is given — nothing is
 * hardcoded to JOB, and no line rewords a classification, a
 * figure, or the verdict. The plain layer explains the SAME
 * findings; it never changes them.
 *
 * Rendering rule (plan §2): a plain line sits directly beneath
 * the term it explains, in the same card/section, in
 * `text-xs text-fg-muted` — never in a tooltip, never behind a
 * hover, never on a separate glossary page.
 *
 * Glossary entries are at most 25 words and contain no undefined
 * technical term. Where the plan's draft used a JOB-specific value
 * (a page count, a token name, a decimals example) the entry here
 * is generic, so the same glossary is correct on every report.
 */

import type {
  CheckReport,
  DiscoveredPool,
  LiquidityObservation,
  MarketSummary,
} from "./types";

/**
 * Money formatting, mirroring web/lib/format.ts (formatUsd)
 * exactly. Inlined here rather than imported so this module has
 * no runtime dependency on another local file: the node:test
 * runner (web/lib/*.test.mjs) imports .ts files directly through
 * Node's type stripping, which cannot resolve the bundler-style
 * extensionless imports ("./format"). The canonical formatting
 * lives in format.ts; this helper must stay identical to it.
 */
function formatMoney(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "Unknown";
  const n = typeof value === "string" ? Number(value) : value;
  if (!Number.isFinite(n)) return "Unknown";
  return n.toLocaleString("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 2,
  });
}

/* ------------------------------------------------------------------ */
/* Glossary (plan §2: 40 entries)                                      */
/* ------------------------------------------------------------------ */

export interface GlossaryEntry {
  /** The term exactly as the beginner meets it in the report. */
  term: string;
  /** One plain line, at most 25 words, no undefined technical term. */
  plain: string;
  /** The engine code or report field the definition was checked against. */
  source: string;
}

export const GLOSSARY: readonly GlossaryEntry[] = [
  {
    term: "Mint",
    plain: "The token's unique address on Solana — the one string that names this token and no other.",
    source: "walkthroughSteps.tsx stage 1; report.identity.mint",
  },
  {
    term: "Pool",
    plain: "A shared pot of two tokens that buyers and sellers trade against.",
    source: "walkthroughSteps.tsx stage 2",
  },
  {
    term: "Boundary liquidity",
    plain: "The money in ONE pool at ONE moment — 24 hours after that pool was created. Not the token's total, not live, not a price.",
    source: "classifications.py docstring; route_c.py",
  },
  {
    term: "T (horizon)",
    plain: "The moment 24 hours after the pool was created. Everything is measured as of this moment.",
    source: "route_c.py: to = T; ReportView renders 'T = … (creation+24h)'",
  },
  {
    term: "Boundary transaction / boundary trade",
    plain: "The last trade that touched the pool's money at or before the moment we measured it. Its record is the evidence for the figure.",
    source: "route_c.py: 'the newest trade ≤ T on page 1 — the boundary trade; its tx_hash is the boundary transaction'",
  },
  {
    term: "Vaults",
    plain: "The pool's own accounts on Solana that hold the two tokens being traded. The pool's money lives in its vaults.",
    source: "route_c.py vault identification; classifications.py",
  },
  {
    term: "Vault walk (walk)",
    plain: "Checking every transaction that touched the pool's vaults between the boundary trade and the measurement moment, to confirm nothing changed the money.",
    source: "classifications.py walk-completeness gate; JOB limitation text",
  },
  {
    term: "LP event",
    plain: "A liquidity provider adding money to, or taking money out of, a pool.",
    source: "classifications.py: LP event (deposit/withdrawal) in (boundary, T] → UNAVAILABLE",
  },
  {
    term: "EXACT",
    plain: "Every check passed — vaults identified, boundary trade confirmed as the last one, walk found nothing in between, both sides agree within 2%.",
    source: "classifications.py EXACT rules (v2026-12-03.3)",
  },
  {
    term: "APPROXIMATE",
    plain: "A defensible estimate with a known limitation — the two sides disagree by more than 2%, or part of the check could not be completed.",
    source: "classifications.py APPROXIMATE rules",
  },
  {
    term: "UNAVAILABLE",
    plain: "Required evidence is missing or contradictory, so no figure can be trusted — nothing is reported as a measurement.",
    source: "classifications.py UNAVAILABLE rules",
  },
  {
    term: "PARTIAL (volume)",
    plain: "The trade list stopped at a page limit, so the volume is a lower bound: the real total is at least this much, possibly more.",
    source: "ReportView trading finding; market.volume_complete === false",
  },
  {
    term: "Page-capped / page cap",
    plain: "The provider returns trades 100 at a time. Tailproof fetched a fixed number of pages and stopped; trades beyond that were not retrieved.",
    source: "ReportView trading finding ('200 pages × 100 trades'); market.pages_fetched",
  },
  {
    term: "Lower bound",
    plain: "A floor, not a total. The true figure is this much or more — never less.",
    source: "COVERAGE_CAPTION ('Coverage beyond the cap is unknown, not zero')",
  },
  {
    term: "FDV (fully diluted valuation)",
    plain: "What all the tokens would be worth together at the current price. A snapshot at check time, not history.",
    source: "MarketSummaryView 'Current FDV' (OBSERVED snapshot); price × total supply",
  },
  {
    term: "Reserve",
    plain: "The money in a pool's vaults right now. On small pools this number is proven wrong, so it is never used as the liquidity figure.",
    source: "market.reserve_warning ('current reserve_in_usd is unreliable on long-tail pools… never used as historical liquidity')",
  },
  {
    term: "Measurable candidate / measurable",
    plain: "A pool our measurement method can measure. Only certain pool types qualify.",
    source: "identity.pools[].measurable_candidate; D-19 Route C scope",
  },
  {
    term: "Identified-only",
    plain: "A pool we found and named, but did not measure. No liquidity figure was retrieved for it.",
    source: "ReportView §B; pool.not_measured_reason",
  },
  {
    term: "Base-side / quote-side",
    plain: "In a trading pair, the base is the token being priced and the quote is what it is priced in.",
    source: "pool.is_base_side, pool.quote_is_wsol; E2 detail",
  },
  {
    term: "Route C",
    plain: "The name of the measurement method: find the last trade before the measurement moment, then read the pool's vault balances from that trade's on-chain record.",
    source: "route_c.py module docstring",
  },
  {
    term: "CoinGecko / market observation",
    plain: "Figures from the CoinGecko data provider, saved when the investigation ran. Cached, not live — and not on-chain evidence.",
    source: "ReportView header comment (source separation); assistant.py tool labels",
  },
  {
    term: "On-chain evidence",
    plain: "Facts read directly from the Solana blockchain — vault balances and transactions — checked independently, not from a data provider.",
    source: "ReportView header comment; E4 storage",
  },
  {
    term: "VERIFIED / OBSERVED / INFERRED / UNKNOWN (finding labels)",
    plain: "How solid a finding is. VERIFIED: checked against its source. OBSERVED: seen in the data. INFERRED: concluded, not seen. UNKNOWN: not established.",
    source: "ReportView findings footer (defines VERIFIED only); assistant.py _SYSTEM_PROMPT",
  },
  {
    term: "MEDIUM confidence (identity)",
    plain: "Fairly sure this mint is the named token — but the pools have no creation signature of their own, so we cannot be more sure.",
    source: "identity.confidence === 'MEDIUM' + 'the pools have no creation signature of their own'",
  },
  {
    term: "Creation signature",
    plain: "The on-chain record of the token being created — the proof of which wallet created it and when.",
    source: "Finding 04/05 ('the pools have no creation signature of their own')",
  },
  {
    term: "Original vs copycat",
    plain: "Whether this mint is the original token or a copy someone else made with the same name.",
    source: "Finding 05; E1 doesNotEstablish",
  },
  {
    term: "Deployer / creator / authority",
    plain: "The wallet or wallets that created the token and that control it.",
    source: "Finding 05; §10 (deployer / creator fact)",
  },
  {
    term: "LaunchLab lineage",
    plain: "Whether the token was launched through Raydium LaunchLab or came from somewhere else — a Pump.fun launch is a different launchpad, not a LaunchLab launch.",
    source: "§A row 'LaunchLab lineage'",
  },
  {
    term: "Decimals",
    plain: "How finely the token can be split — how small the smallest unit is.",
    source: "identity.decimals",
  },
  {
    term: "OHLCV / price history",
    plain: "The price over time (open, high, low, close, volume per hour).",
    source: "market.ohlcv_status (CoinGecko for Raydium pools, GeckoTerminal for PumpSwap pools)",
  },
  {
    term: "Signal A",
    plain: "An unproven research experiment comparing trading volume with liquidity. It has no validated outcome and is not a finding about this token.",
    source: "'What was checked' ('Signal A: INCONCLUSIVE — no validated outcome')",
  },
  {
    term: "Degraded mode",
    plain: "CoinGecko was unavailable for this check, so pools were found through Solana itself instead.",
    source: "report.degraded_mode (renders only when the record carries it)",
  },
  {
    term: "Evidence E1–E5",
    plain: "The five evidence groups behind the report: E1 identity, E2 pools found, E3 pool measured, E4 the measured figure, E5 the trading count.",
    source: "EvidenceIndex.tsx buildEvidenceRefs",
  },
  {
    term: "sha256",
    plain: "A fingerprint of a stored file. If the fingerprint matches, the file has not been changed.",
    source: "EvidenceIndex.tsx stored-file rows; report.evidence_entries[].sha256",
  },
  {
    term: "Side gap",
    plain: "How far apart the two sides of the value are. Under 2% is required for EXACT.",
    source: "classifications.py SIDE_GAP_EXACT_MAX_PCT = 2%; JOB side_gap_pct: 1.45%",
  },
  {
    term: "Buy/sell split",
    plain: "How much of the trading was buys and how much was sells. This report does not show it.",
    source: "§D unknowns ('No buy/sell split is surfaced in this report')",
  },
  {
    term: "Holder census",
    plain: "A list of who holds the token and how much each holds.",
    source: "§C ('No holder census was retrieved')",
  },
  {
    term: "Funding graph / clustering rule",
    plain: "A map of which wallets funded or relate to each other, and the stated rule for grouping them. Neither exists for this investigation.",
    source: "§E ('No funding graph exists, no clustering rule is specified')",
  },
  {
    term: "Counterparty",
    plain: "The other wallet in a transaction. Sharing one does not make two wallets related.",
    source: "§E ('a shared counterparty establishes interaction, nothing more')",
  },
  {
    term: "Aggregates / time buckets",
    plain: "Totals for a whole window, not a breakdown over time. This report has one 24-hour total, not hour-by-hour figures.",
    source: "§D 'Aggregate measurement only'",
  },
  {
    term: "Venue",
    plain: "A place where a token trades — one pool on one exchange.",
    source: "PoolComparisonChart identified-only groups; ReportView §B",
  },
  {
    term: "Migration relationship",
    plain: "Whether a token moved from one pool to another.",
    source: "§B unknowns ('No migration relationship is asserted')",
  },
  {
    term: "Seniority breakdown",
    plain: "How long holders have held the token — new buyers versus long-term holders.",
    source: "§C ('no seniority breakdown')",
  },
  {
    term: "LP / curve / burn / exchange exclusions",
    plain: "Wallets left out of a holder count on purpose — the pool's own funds, burnt tokens, and exchanges.",
    source: "§C 'What would populate it' (HolderDistributionChart)",
  },
  {
    term: "Snapshot time",
    plain: "The moment a snapshot was taken. Figures called 'current' are as of this moment — not now.",
    source: "MarketSummaryView 'Snapshot time'",
  },
  {
    term: "SOL-quote",
    plain: "The pool prices the token in SOL — SOL is the other side of the pair.",
    source: "MarketSummaryView 'Venue — PumpSwap · SOL-quote'",
  },
  {
    term: "Insider / team wallet / fund / whale",
    plain: "Guesses about who owns a wallet — insider, team member, fund, or large holder. This report never labels a wallet this way.",
    source: "§C unknowns ('an address is never called an insider, team wallet, fund, or whale')",
  },
  {
    term: "Write-once",
    plain: "Stored once and never changed afterwards — the file cannot be edited or overwritten.",
    source: "EvidenceIndex.tsx E4 storage ('write-once, sha256')",
  },
  {
    term: "Largest token accounts",
    plain: "The 20 accounts holding the most of this token right now. They include pool vaults, not only individual holders.",
    source: "report.py Route 1 (getTokenLargestAccounts); §C",
  },
  {
    term: "Mint authority",
    plain: "The wallet allowed to create more of this token. When none is listed, no new tokens can be minted.",
    source: "report.py solana_mint (getAccountInfo); §C",
  },
  {
    term: "Freeze authority",
    plain: "The wallet allowed to freeze token accounts so they cannot move their tokens. When none is listed, no account can be frozen.",
    source: "report.py solana_mint (getAccountInfo); §C",
  },
  {
    term: "Share of supply",
    plain: "One account's holding as a part of all tokens that exist, shown as a percentage.",
    source: "report.py Route 1 (share_of_supply_pct); §C",
  },
  {
    term: "Long tail",
    plain: "All the smaller holders together — everyone outside the largest 100.",
    source: "report.py holder census (long_tail_share_pct); §C",
  },
  {
    term: "Liquidity lock",
    plain: "Whether a pool's LP tokens are burned or locked, so the liquidity cannot be removed. Locked means every LP token has been burned; unresolved means the check could not determine it from the available evidence.",
    source: "report.py Route 4 (risk_facts); §G",
  },
  {
    term: "Deployer share",
    plain: "The part of the supply held by the wallet that created the token. One wallet's holding is not the total share.",
    source: "report.py Route 4 (risk_facts); §G",
  },
];

/** The plain line for a glossary term, or null when the term has none. */
export function plainLine(term: string): string | null {
  const entry = GLOSSARY.find((g) => g.term === term);
  return entry ? entry.plain : null;
}

/* ------------------------------------------------------------------ */
/* Report derivation — mirrors deriveWalkthroughData                   */
/* (walkthroughSteps.tsx) and ReportView's KPI derivations, so the    */
/* plain layer and the walkthrough can never disagree about the       */
/* figures. A missing figure renders "Unknown", never zero, never     */
/* invented.                                                           */
/* ------------------------------------------------------------------ */

/** A pool's venue, as a readable name. Unknown programs pass through. */
const VENUE_NAMES: Record<string, string> = {
  pumpswap: "PumpSwap",
  raydium: "Raydium",
  "pump.fun": "Pump.fun",
  "pump-fun": "Pump.fun",
  "pump.fun bonding curve": "Pump.fun",
  "meteora-damm-v2": "Meteora",
  meteora: "Meteora",
  orca: "Orca",
  jupiter: "Jupiter",
};

export function venueDisplayName(
  program: string | null | undefined,
): string {
  if (!program) return "Unknown venue";
  return VENUE_NAMES[program.trim().toLowerCase()] ?? program;
}

export interface MeasuredPair {
  observation: LiquidityObservation;
  pool: DiscoveredPool;
}

/**
 * The usable boundary-liquidity measurement: the pool is a
 * measurable candidate, the observation has no error, its
 * classification is present and not UNAVAILABLE, and a figure
 * exists. Null when no pool was measured.
 */
export function measuredPair(
  report: CheckReport | null,
): MeasuredPair | null {
  if (!report) return null;
  const pools = report.identity.pools ?? [];
  const found = report.liquidity_observations
    .map((observation) => ({
      observation,
      pool:
        pools.find(
          (pool) =>
            pool.address === observation.pool &&
            pool.measurable_candidate,
        ) ?? null,
    }))
    .find(
      ({ observation, pool }) =>
        pool !== null &&
        !observation.error &&
        Boolean(observation.classification) &&
        observation.classification !== "UNAVAILABLE" &&
        observation.boundary_liquidity_usd !== null,
    );
  if (!found || !found.pool) return null;
  return { observation: found.observation, pool: found.pool };
}

/** How many pools carry a usable measurement. */
export function measuredCount(report: CheckReport | null): number {
  if (!report) return 0;
  const pools = report.identity.pools ?? [];
  return new Set(
    report.liquidity_observations
      .filter(
        (observation) =>
          !observation.error &&
          Boolean(observation.classification) &&
          observation.classification !== "UNAVAILABLE" &&
          observation.boundary_liquidity_usd !== null &&
          pools.some(
            (pool) =>
              pool.address === observation.pool &&
              pool.measurable_candidate,
          ),
      )
      .map((observation) => observation.pool),
  ).size;
}

/**
 * Route 1: the report carries a largest-accounts read with at
 * least one account. Old records (no lookup ran) and failed
 * lookups do not — both render the unpopulated holders state.
 */
export function hasLargestAccounts(report: CheckReport | null): boolean {
  if (!report) return false;
  const largest = report.largest_accounts;
  return Boolean(
    largest && !largest.error && (largest.accounts?.length ?? 0) > 0,
  );
}

/**
 * Holder census: the report carries a completed census — a
 * distinct-owner non-zero holder count. Old records (no lookup
 * ran) and failed/incomplete lookups do not — the holder count
 * renders as unknown for those.
 */
export function hasHolderCensus(report: CheckReport | null): boolean {
  if (!report) return false;
  const census = report.holder_census;
  return Boolean(
    census &&
      census.status === "complete" &&
      typeof census.holder_count === "number",
  );
}

/**
 * Owner scan: the report carries a completed scan — an on-chain
 * pool list with each pool marked in provider lists or
 * on-chain-only. Old records (no scan ran) and failed/incomplete
 * scans do not — pool-list completeness renders as unknown for
 * those.
 */
export function hasOwnerScan(report: CheckReport | null): boolean {
  if (!report) return false;
  const scan = report.owner_scan;
  return Boolean(
    scan &&
      scan.status === "complete" &&
      Array.isArray(scan.pools),
  );
}

/**
 * Transfer trace: the report carries a walked trace — complete
 * or incomplete. A walked window with 0 transfers is still a
 * populated trace (the wallets were walked and no direct
 * transfers were observed in the window), so an incomplete
 * record counts too. Old records (no trace ran) and
 * failed/not-attempted traces do not.
 */
export function hasTransferTrace(report: CheckReport | null): boolean {
  if (!report) return false;
  const trace = report.transfer_trace;
  return Boolean(
    trace &&
      (trace.status === "complete" || trace.status === "incomplete"),
  );
}

/**
 * The market summary for the measured pool (falling back to the
 * selected measurable candidate, as ReportView does). Null when
 * there is no market summary for it.
 */
export function marketForMeasuredPool(
  report: CheckReport | null,
): MarketSummary | null {
  if (!report) return null;
  const pools = report.identity.pools ?? [];
  const pair = measuredPair(report);
  const selectedPool =
    pair?.pool ?? pools.find((pool) => pool.measurable_candidate) ?? null;
  if (!selectedPool) return null;
  return (
    report.market.find((item) => item.pool === selectedPool.address) ??
    null
  );
}

function tokenLabel(report: CheckReport): string {
  return (
    report.identity.name ?? report.identity.symbol ?? "this token"
  );
}

/* ------------------------------------------------------------------ */
/* "So what" lines (plan §3) — templates filled from the report.      */
/* Each states what the finding MEANS for the reader — never a        */
/* recommendation, never a safety claim, never a trade call.          */
/* ------------------------------------------------------------------ */

export interface KpiSoWhats {
  identity: string;
  liquidity: string;
  volume: string;
  coverage: string;
}

/** The four KPI "so what" lines (plan §3.1). */
export function soWhatForKpi(report: CheckReport): KpiSoWhats {
  const name = tokenLabel(report);
  const confidence = report.identity.confidence ?? null;
  const pools = report.identity.pools ?? [];
  const measured = measuredPair(report);
  const count = measuredCount(report);
  const market = marketForMeasuredPool(report);

  let identity: string;
  if (confidence === "MEDIUM") {
    identity =
      report.creator?.status === "complete"
        ? `So what: we are fairly sure this mint is ${name}. We checked the token's creation record — the creator is identified in §10 — but the pools have no creation signature of their own, so this is as sure as we can be from the evidence we have.`
        : `So what: we are fairly sure this mint is ${name}, but we could not check the token's creation record, so this is as sure as we can be from the evidence we have.`;
  } else if (confidence === "HIGH") {
    identity = `So what: we checked the token's creation record, so we are as sure as this report can be that this mint is ${name}.`;
  } else {
    identity = `So what: we could not establish that this mint is ${name} — treat the name as unproven, and check the mint address itself.`;
  }

  let liquidity: string;
  if (!measured) {
    liquidity =
      "So what: no liquidity figure could be measured for this token, so nothing here can be used as a liquidity number — the absence is itself the finding.";
  } else if (count > 1) {
    liquidity = `So what: ${count} pools were measured. The one shown here held ${formatMoney(measured.observation.boundary_liquidity_usd)} at the moment we measured it (24 hours after it was created). That is not the token's total liquidity, and it is not what the pool holds now.`;
  } else if (measured.observation.classification === "EXACT") {
    liquidity = `So what: one pool held ${formatMoney(measured.observation.boundary_liquidity_usd)} at the moment we measured it (24 hours after it was created). That is the only pool we could measure — it is not the token's total liquidity, and it is not what the pool holds now.`;
  } else {
    liquidity = `So what: one pool held about ${formatMoney(measured.observation.boundary_liquidity_usd)} at the moment we measured it, but the figure is an estimate, not an exact measurement — and it is not the token's total liquidity, and not what the pool holds now.`;
  }

  let volume: string;
  if (!market || market.volume_usd === null) {
    volume =
      "So what: no trading was measured for this token, so there is no volume figure here — that is unknown, not zero.";
  } else if (market.volume_complete) {
    volume = `So what: ${formatMoney(market.volume_usd)} changed hands in the first 24 hours, and the count is complete — the page limit was not reached.`;
  } else {
    volume = `So what: at least ${formatMoney(market.volume_usd)} changed hands in the first 24 hours. The real total is higher — our count stopped at a page limit, so this is a floor, not the full amount.`;
  }

  let coverage: string;
  if (pools.length === 0) {
    coverage =
      "So what: no pools were found for this token, so there is nothing to measure.";
  } else if (count >= pools.length) {
    coverage = "So what: every pool we found was measured.";
  } else {
    coverage = `So what: we found ${pools.length} places this token trades, but we could measure only ${count}. Most of this token's trading is not visible in this report — treat every conclusion as partial.`;
  }

  return { identity, liquidity, volume, coverage };
}

/** The Verdict "so what" line (plan §3.2). */
export function soWhatForVerdict(report: CheckReport): string {
  if (/insufficient/i.test(report.verdict)) {
    return "So what: there is not enough evidence to draw even the plain summary above. Nothing in this report supports a conclusion about this token — the gaps listed below are the finding.";
  }
  return "So what: Tailproof checked what it could and is not saying whether this token is safe or risky. Use this report to understand what is known and what is not — not as a buy or sell signal.";
}

/* ------------------------------------------------------------------ */
/* Finding "so what" lines (plan §3.3) — one line under each         */
/* numbered finding in §A, in both modes. Each is a fixed sentence   */
/* per finding kind with the report's own figures slotted in.         */
/* ------------------------------------------------------------------ */

export type FindingKind =
  | "liquidity"
  | "liquidity-unmeasured"
  | "trading"
  | "pool-set"
  | "identity"
  | "originality";

export interface FindingContext {
  /** The finding's own figure (that observation's boundary
   *  liquidity), as the raw string/number from the record. */
  figure?: string | number | null;
  /** The finding's own classification (EXACT, APPROXIMATE, …). */
  classification?: string | null;
  /** Whether the trading window was fully retrieved. */
  volumeComplete?: boolean;
  /** Whether no market summary was produced at all. */
  noMarket?: boolean;
  /** Whether identity could not be resolved at all. */
  unresolved?: boolean;
}

/** The "so what" line for one numbered finding (plan §3.3). */
export function soWhatForFinding(
  kind: FindingKind,
  report: CheckReport,
  ctx: FindingContext = {},
): string {
  const name = tokenLabel(report);
  const symbol = report.identity.symbol ?? null;
  const pools = report.identity.pools ?? [];
  switch (kind) {
    case "liquidity": {
      const figure =
        ctx.figure !== null && ctx.figure !== undefined
          ? formatMoney(ctx.figure)
          : null;
      // UNAVAILABLE carries no usable figure, even when the engine
      // computed a number — the number is never reported as a
      // measurement, so the no-figure template applies.
      if (!figure || ctx.classification === "UNAVAILABLE") {
        return "So what: no liquidity figure could be measured for this pool, so nothing here can be used as a liquidity number — the absence is itself the finding.";
      }
      if (ctx.classification === "EXACT") {
        return `So what: the ${figure} figure passed every check we could run — the vaults were identified, the last trade before T was confirmed, and nothing changed the vaults in between. It is the most solid number in this report.`;
      }
      return `So what: the ${figure} figure carries the ${ctx.classification ?? "unclassified"} label — it is an estimate, not an exact measurement, and cannot support a conclusion beyond insufficient evidence.`;
    }
    case "liquidity-unmeasured":
      return "So what: no liquidity figure could be measured for this pool, so nothing here can be used as a liquidity number — the absence is itself the finding.";
    case "trading":
      if (ctx.noMarket) {
        return "So what: no trading was measured for this token in its first 24 hours — that is unknown, not zero.";
      }
      return ctx.volumeComplete
        ? "So what: the trading we counted is the full window — the page limit was not reached, so the count is complete."
        : "So what: the trading we counted is real but incomplete. Do not compare this volume to another token's full volume — you would be comparing a partial count to a complete one.";
    case "pool-set":
      return `So what: there may be more pools we could not reach. The ${pools.length} we found are the ones our sources list — not a guarantee that no others exist.`;
    case "identity":
      if (ctx.unresolved) {
        return "So what: the mint could not be resolved to a single token, so no conclusion about this token is possible from this report.";
      }
      return `So what: the mint address is the token. The name '${name}' matches, but a matching name is not proof — anyone can create a token with the same name.`;
    case "originality":
      return symbol
        ? `So what: we cannot tell you whether this is the original ${symbol} or a copy. If that matters to you, check the token's creation record on Solscan before going further.`
        : "So what: we cannot tell you whether this is the original token or a copy. If that matters to you, check the token's creation record on Solscan before going further.";
  }
}

/* ------------------------------------------------------------------ */
/* Section "so what" lines (plan §3.4) — one line under each         */
/* section's description, in both modes, plus the price-history      */
/* line (§A) and the unknowns-list line (§A).                         */
/* ------------------------------------------------------------------ */

export type SectionLetter = "A" | "B" | "C" | "D" | "E" | "F" | "G" | "H" | "I";

/** The "so what" line for one report section (plan §3.4). */
export function soWhatForSection(
  letter: SectionLetter,
  report: CheckReport,
): string {
  const pools = report.identity.pools ?? [];
  const pair = measuredPair(report);
  const count = measuredCount(report);
  const market = marketForMeasuredPool(report);
  switch (letter) {
    case "A":
      return "So what: these unknowns are the edges of this report. A conclusion that needs any of them is not supported — and the report does not make it.";
    case "B": {
      if (!pair) {
        return "So what: no pool was measured, so there is no liquidity figure in this report — every pool is identified only.";
      }
      const figure = formatMoney(pair.observation.boundary_liquidity_usd);
      const unmeasured = pools.length - count;
      return `So what: the ${figure} is old — it is the pool's money at T, 24 hours after the pool was created, not what the pool holds now. And ${unmeasured} of ${pools.length} pools have no figure at all.`;
    }
    case "C": {
      if (hasHolderCensus(report)) {
        const census = report.holder_census;
        const holders = (census?.holder_count ?? 0).toLocaleString(
          "en-US",
        );
        const top10NonVault = census?.top_10_non_vault_share_pct;
        if (typeof top10NonVault === "number") {
          const vaultShare = census?.pool_vault_share_pct;
          const vaultText =
            typeof vaultShare === "number" && vaultShare > 0
              ? ` Labelled pool vaults hold ${vaultShare.toFixed(2)}% and are excluded from that figure — they hold other people's liquidity, not supply under one holder's control, and they stay labelled in the census.`
              : " Labelled pool vaults are excluded from that figure.";
          return `So what: ${holders} wallets hold this token, and the top 10 non-vault holders hold ${top10NonVault.toFixed(2)}% of the supply between them.${vaultText} But one person can hold it in many wallets, so the real concentration could be higher.`;
        }
        const top10 = census?.top_10_share_pct;
        const top10Text =
          typeof top10 === "number"
            ? `${top10.toFixed(2)}%`
            : "an unknown share";
        return `So what: ${holders} wallets hold this token, and the top 10 hold ${top10Text} of the supply between them — but one person can hold it in many wallets, so the real concentration could be higher.`;
      }
      if (!hasLargestAccounts(report)) {
        return "So what: you cannot tell whether a few wallets own most of this token. That is the question beginners most want answered, and this report cannot answer it.";
      }
      const largest = report.largest_accounts;
      const n =
        largest?.accounts_returned ?? largest?.accounts?.length ?? 0;
      const total = largest?.total_share_of_supply_pct;
      const totalText =
        typeof total === "number"
          ? `${total.toFixed(2)}%`
          : "an unknown share";
      return `So what: the ${n} largest token accounts hold ${totalText} of the supply between them — but that list includes pool vaults, so it is not a count of individual holders, and the total number of holders is still unknown.`;
    }
    case "D": {
      if (!market || market.volume_usd === null || market.trade_count === null) {
        return "So what: no trading was measured in the first 24 hours, so nothing here says how much was traded.";
      }
      const trades = market.trade_count.toLocaleString("en-US");
      const volume = formatMoney(market.volume_usd);
      return market.volume_complete
        ? `So what: the first 24 hours had ${trades} trades and ${volume}. That is the earliest day only — it says nothing about trading since.`
        : `So what: the first 24 hours had at least ${trades} trades and ${volume}. That is the earliest day only — it says nothing about trading since, and the total is a floor, not the full amount.`;
    }
    case "E": {
      if (hasTransferTrace(report)) {
        const trace = report.transfer_trace;
        const count = trace?.transfer_count ?? 0;
        const wallets = trace?.wallets_traced ?? 0;
        const bounded =
          trace?.targets?.some(
            (target) => target.window_complete === false,
          ) ?? false;
        const windowText = bounded
          ? " — and one or more of those windows is bounded, not the wallet's full history"
          : "";
        return `So what: ${count} direct transfer(s) were observed across ${wallets} traced wallet(s)${windowText}. A transfer is a transfer only: it does not show that the wallets are related, under common control, or coordinating.`;
      }
      return "So what: nothing here shows whether any wallets are connected. Two wallets appearing in the same trade does not make them related.";
    }
    case "F":
      return pair
        ? "So what: this is where you check a claim yourself. Start with E4 — the one measured figure — and its stored files."
        : "So what: this is where you check a claim yourself. Each row says what it does and does not establish — start with the row behind the finding you care about.";
    case "G":
      return "So what: each fact here carries its evidence and its limit. Read the fact and its evidence — the section does not add a conclusion of its own.";
    case "H":
      return "So what: where the sources disagree, this report does not pick a winner — the claim stays unknown until a further check settles it.";
    case "I":
      return "So what: each finding was challenged with the evidence in this record. Surviving a challenge does not mean the token is safe, and a challenge that could not be run stays open — it is not quietly assumed away.";
  }
}

/** The price-history "so what" line (plan §3.4, §A). Conditional
 *  on candle availability (D1 fix, 8 Dec 2026): when candles were
 *  retrieved, the reader CAN see whether the price went up or down,
 *  so the line says so; when none were, it keeps the original
 *  wording. The second sentence is true in both states. */
export function priceHistorySoWhat(hasCandles = false): string {
  return hasCandles
    ? "So what: the hourly candles show whether the price went up or down over the first 24 hours. The trading total is not a price chart."
    : "So what: you cannot see whether the price went up or down. The trading total is not a price chart.";
}

/* ------------------------------------------------------------------ */
/* Finding-label definitions (plan §6.5, audit 6.14) — VERIFIED,     */
/* OBSERVED, INFERRED, UNKNOWN each defined in one line. The wording  */
/* matches the §F "Classifications used" list, so the two lists can   */
/* never disagree; both render from this one source.                  */
/* ------------------------------------------------------------------ */

export interface FindingLabelDefinition {
  label: "VERIFIED" | "OBSERVED" | "INFERRED" | "UNKNOWN";
  plain: string;
}

export function findingLabelDefinitions(): FindingLabelDefinition[] {
  return [
    {
      label: "VERIFIED",
      plain: "Evidence checked against its stated source and methodology. It does not mean the broader interpretation or conclusion is guaranteed true.",
    },
    {
      label: "OBSERVED",
      plain: "Seen in a retrieved record at check time.",
    },
    {
      label: "INFERRED",
      plain: "Reasoned from evidence; the reasoning and its source are stated with it.",
    },
    {
      label: "UNKNOWN",
      plain: "Not established by this investigation. Missing is not zero.",
    },
  ];
}

/* ------------------------------------------------------------------ */
/* Limitation plain line (audit 7.10) — the §B limitation sentence   */
/* is the most important sentence for trust and the hardest to read.  */
/* The plain line is derived from the observation's own walk fields,  */
/* never from parsing the limitation text, so it stays true on any    */
/* record.                                                             */
/* ------------------------------------------------------------------ */

/** The plain-language line under a §B limitation, or null when the
 *  observation carries no limitation. */
export function limitationPlainLine(
  obs: LiquidityObservation,
): string | null {
  if (!obs.limitation) return null;
  if (obs.walk_complete === false) {
    return "In plain language: the check of the pool's vault records could not be completed, so this figure carries a limitation.";
  }
  const lp = obs.lp_event_count ?? null;
  const unknown = obs.unknown_event_count ?? null;
  if (lp === 0 && unknown === 0) {
    return "In plain language: we checked every transaction that touched the pool's vaults between the last trade and the measurement moment, and nothing changed the money in between — so the figure stands as measured.";
  }
  if (lp !== null || unknown !== null) {
    return "In plain language: the check of the pool's vault records found events that changed the money, so this figure is qualified, not exact.";
  }
  return "In plain language: the vault check behind this figure has a stated limit — read the limitation above as the boundary of what this figure can support.";
}

/* ------------------------------------------------------------------ */
/* KPI plain lines — the definition beside each card's term/pill.     */
/* The Boundary Liquidity line is the glossary entry G3 (the term    */
/* itself); the other three explain the card's pill, which varies     */
/* with the report, so they are derived here. Null means the card     */
/* carries no plain line (its value is already "Unknown").            */
/* ------------------------------------------------------------------ */

export interface KpiPlainLines {
  identity: string | null;
  liquidity: string | null;
  volume: string | null;
  coverage: string | null;
}

export function kpiPlainLines(report: CheckReport): KpiPlainLines {
  const confidence = report.identity.confidence ?? null;
  const market = marketForMeasuredPool(report);

  let identity: string | null;
  if (confidence === "MEDIUM") {
    identity = plainLine("MEDIUM confidence (identity)");
  } else if (confidence === "HIGH") {
    identity =
      "We checked the token's creation record, so we are as sure as this report can be.";
  } else if (confidence) {
    identity =
      "We could not establish that this mint is the named token — the name is unproven.";
  } else {
    identity = null;
  }

  const liquidity = plainLine("Boundary liquidity");

  let volume: string | null;
  if (!market || market.volume_usd === null) {
    volume = null;
  } else if (market.volume_complete) {
    volume =
      "The count is complete — every trade in the first 24 hours was retrieved.";
  } else {
    volume = plainLine("PARTIAL (volume)");
  }

  let coverage: string | null;
  if (!market || market.trade_count === null) {
    coverage = null;
  } else if (market.volume_complete) {
    coverage =
      "The trade count is complete — every trade in the first 24 hours was retrieved.";
  } else {
    coverage = plainLine("Page-capped / page cap");
  }

  return { identity, liquidity, volume, coverage };
}

/* ------------------------------------------------------------------ */
/* Guided questions (plan §4) — the 3–4 questions a beginner taps    */
/* (never types) after reading the report. Each is derived from THIS  */
/* report (it names the actual figures and terms in it), is sent      */
/* through the existing /api/assistant path unchanged, and is         */
/* answerable from the stored report. The chip text is what the       */
/* beginner taps; `question` is the text sent to /api/assistant.      */
/* ------------------------------------------------------------------ */

export interface GuidedQuestion {
  /** What the beginner taps. */
  chip: string;
  /** The full question sent to /api/assistant. */
  question: string;
}

export function guidedQuestions(
  report: CheckReport | null,
): GuidedQuestion[] {
  if (!report) return [];
  const questions: GuidedQuestion[] = [];
  const measured = measuredPair(report);
  const market = marketForMeasuredPool(report);
  const symbol = report.identity.symbol ?? report.identity.name;

  // Q1 — boundary liquidity: what it means, or why none could be
  // measured. The chip names the term; the question is the full
  // form the backend's deterministic guided answers match on.
  if (measured) {
    questions.push({
      chip: "What does 'boundary liquidity' mean here?",
      question: "What does boundary liquidity mean in this investigation?",
    });
  } else {
    questions.push({
      chip: "Why could no liquidity be measured here?",
      question: "Why could no liquidity be measured in this investigation?",
    });
  }

  // Q2 — unknowns: always present; every report has unknowns.
  questions.push({
    chip: "What is still unknown about this token?",
    question: "What is still unknown about this token?",
  });

  // Q3 — volume: only when a market summary exists. PARTIAL when
  // the count stopped at a page limit, otherwise the complete form.
  if (market) {
    if (market.volume_complete) {
      questions.push({
        chip: "How much trading was measured in the first 24 hours?",
        question: "How much trading was measured in the first 24 hours?",
      });
    } else {
      questions.push({
        chip: "Why is the volume only PARTIAL?",
        question: "Why is the first-24h volume only PARTIAL?",
      });
    }
  }

  // Q4 — originality: always present (originality is UNKNOWN on
  // every current report; if a future engine establishes it, this
  // chip drops out — see the plan §4 derivation rules).
  questions.push({
    chip: symbol
      ? `Is this the original ${symbol} or a copy?`
      : "Is this the original token or a copy?",
    question: symbol
      ? `Is this mint the original ${symbol} token or a copycat?`
      : "Is this mint the original token or a copycat?",
  });

  return questions;
}

/** The beginner's first question (Q1's chip text) — the ASK strip
 *  example. Null when there is no report. */
export function firstQuestionChip(
  report: CheckReport | null,
): string | null {
  const questions = guidedQuestions(report);
  return questions.length > 0 ? questions[0].chip : null;
}

/* ------------------------------------------------------------------ */
/* Proactive assistant intro (plan §5) — the top 3 things about      */
/* THIS token, in plain English, derived from the actual report      */
/* data before the user asks anything. Deterministic and frontend-   */
/* only: it never calls /api/assistant or the LLM, costs zero       */
/* CoinGecko calls and zero LLM calls, and renders identically      */
/* whether Groq is live or the assistant is in deterministic        */
/* fallback. It is rendered as a labelled view, NOT stored as a     */
/* server turn — it re-derives identically on reload and never      */
/* pollutes the durable transcript. Every number is slotted from    */
/* the report; a line that cannot be sourced renders its no-data    */
/* template, never an invented figure.                               */
/* ------------------------------------------------------------------ */

export interface Intro {
  /** "Summary of this investigation — DogWifJob (JOB)" */
  heading: string;
  /** Exactly three lines, in order: what was measured; what
   *  trading was measured; what is unknown. */
  lines: [string, string, string];
}

function joinUnknownClauses(clauses: string[]): string {
  if (clauses.length === 1) return clauses[0];
  if (clauses.length === 2) return `${clauses[0]} or ${clauses[1]}`;
  return `${clauses.slice(0, -1).join(", ")}, or ${clauses[clauses.length - 1]}`;
}

/** The proactive intro for a completed investigation (plan §5).
 *  Null when there is no report — the panel then keeps its
 *  current empty state (running/failed investigations). */
export function deriveIntro(report: CheckReport | null): Intro | null {
  if (!report) return null;
  const name = tokenLabel(report);
  const symbol = report.identity.symbol ?? report.identity.name ?? null;
  const heading =
    symbol && symbol !== name
      ? `Summary of this investigation — ${name} (${symbol})`
      : `Summary of this investigation — ${name}`;

  const pools = report.identity.pools ?? [];
  const pair = measuredPair(report);
  const count = measuredCount(report);
  const market = marketForMeasuredPool(report);
  const places =
    pools.length === 1 ? "1 place" : `${pools.length} places`;

  // Line 1 — what it is and what was measured.
  let line1: string;
  if (!pair) {
    line1 =
      pools.length === 0
        ? `This is ${name}. We found no places it trades, so there is no liquidity figure in this report.`
        : `This is ${name}. We found ${places} it trades, but we could not measure any of them — there is no liquidity figure in this report.`;
  } else {
    const venue = venueDisplayName(pair.pool.program);
    const figure = formatMoney(pair.observation.boundary_liquidity_usd);
    const check =
      pair.observation.classification === "EXACT"
        ? "That figure passed every check."
        : `That figure carries the ${pair.observation.classification} label — see §B for what that means.`;
    // The plan's template names one figure; with several measured
    // pools the figure shown is one of them (the first usable
    // measurement — the same one the KPI card shows), so the
    // plural form says so rather than attributing one figure to
    // every measured pool.
    line1 =
      count === 1
        ? `This is ${name}. We found ${places} it trades, but we could only measure one pool — a ${venue} pool that held ${figure} when we measured it, 24 hours after it was created. ${check}`
        : `This is ${name}. We found ${places} it trades, but we could only measure ${count} pools — one of them, a ${venue} pool, held ${figure} when we measured it, 24 hours after it was created. ${check}`;
  }

  // Line 2 — what trading was measured.
  let line2: string;
  const prefix = pair
    ? "In that pool's first 24 hours, "
    : "In the first 24 hours, ";
  if (!market || market.volume_usd === null) {
    line2 =
      "No trading was measured for this token in its first 24 hours — that is unknown, not zero.";
  } else if (market.trade_count === null) {
    line2 = market.volume_complete
      ? `${prefix}${formatMoney(market.volume_usd)} changed hands, and the count is complete.`
      : `${prefix}at least ${formatMoney(market.volume_usd)} changed hands — but our count stopped at a page limit, so the real total is higher. We don't know by how much.`;
  } else {
    const trades = market.trade_count.toLocaleString("en-US");
    line2 = market.volume_complete
      ? `${prefix}${formatMoney(market.volume_usd)} changed hands across ${trades} trades, and the count is complete.`
      : `${prefix}at least ${formatMoney(market.volume_usd)} changed hands across ${trades} trades — but our count stopped at a page limit, so the real total is higher. We don't know by how much.`;
  }

  // Line 3 — what is unknown. Line 3 lists exactly the areas the
  // report marks UNKNOWN: holders (never populated today),
  // originality (UNKNOWN on every current report), and the pools
  // that were found but not measured. If a future engine populates
  // an area, its clause drops out.
  const unknownClauses: string[] = [];
  // A completed census establishes the holder count, so no
  // holder clause belongs in the unknowns at all.
  if (!hasHolderCensus(report)) {
    if (hasLargestAccounts(report)) {
      // Route 1 populates the largest accounts, not the holder
      // count: the unknown is now how many holders there are.
      unknownClauses.push("how many holders there are in total");
    } else {
      unknownClauses.push("who holds this token");
    }
  }
  unknownClauses.push(
    symbol
      ? `whether this is the original ${symbol} or a copy`
      : "whether this is the original token or a copy",
  );
  const unmeasured = pools.length - count;
  if (unmeasured > 0) {
    unknownClauses.push(
      `what happened in the ${unmeasured} pool${unmeasured === 1 ? "" : "s"} we couldn't measure`,
    );
  }
  const line3 = `We don't know ${joinUnknownClauses(unknownClauses)}. Nothing here says whether the token is safe or risky.`;

  return { heading, lines: [line1, line2, line3] };
}

/** Split a conclusion summary into short readable paragraphs
 *  (F1 readability sub-item, 10 Dec 2026 — founder visual check:
 *  the Assessment paragraph rendered as one ~15-line bold wall
 *  with no breaks). Layout only: the sentences are the summary's
 *  own sentences, in their original order, with nothing added,
 *  removed or reworded — the paragraphs joined with a single
 *  space reproduce the input exactly, and any input that cannot
 *  be split that way renders as one paragraph, unchanged.
 *
 *  Split rule: break after a sentence-ending period followed by
 *  whitespace and a capital letter or digit. Decimal points
 *  ("$131,859.82", "19:13:28Z") never split — no whitespace
 *  follows them — and the ellipsis in a shortened address
 *  ("HAUVBmNt…x4C8") is not a period. Sentences are then grouped
 *  into balanced paragraphs of at most `maxSentences` sentences
 *  (default 3), so a 9-sentence summary becomes three paragraphs
 *  instead of one wall. */
export function splitSummaryParagraphs(
  summary: string,
  maxSentences = 3,
): string[] {
  const text = summary.trim();
  if (text === "") return [];
  const sentences = text
    .split(/(?<=\.)\s+(?=[A-Z0-9"“])/)
    .map((s) => s.trim())
    .filter(Boolean);
  // Fewer than two sentences is already one paragraph; and if
  // rejoining does not reproduce the input exactly, do not split
  // at all — a presentation split must never lose or reorder text.
  if (sentences.length < 2 || sentences.join(" ") !== text) return [text];
  // Balanced grouping: as many paragraphs as needed at
  // maxSentences each, sentences spread evenly so the last
  // paragraph is never a lone sentence (9 → 3/3/3, 7 → 3/2/2,
  // 5 → 3/2, 4 → 2/2).
  const paraCount = Math.ceil(sentences.length / maxSentences);
  const base = Math.floor(sentences.length / paraCount);
  let extra = sentences.length % paraCount;
  const paragraphs: string[] = [];
  let at = 0;
  for (let p = 0; p < paraCount; p += 1) {
    const size = base + (extra > 0 ? 1 : 0);
    if (extra > 0) extra -= 1;
    paragraphs.push(sentences.slice(at, at + size).join(" "));
    at += size;
  }
  if (paragraphs.join(" ") !== text) return [text];
  return paragraphs;
}

/* ------------------------------------------------------------------ */
/* The gist (Michael feedback, 11 Dec 2026) — beginner-first lead.    */
/*                                                                    */
/* A beginner understood that Tailproof shows what the data proves   */
/* and where the blind spots are, with no fake safe/scam tag — but    */
/* there was too much talk, the words were not simple, and the main   */
/* gist did not stand out quickly. This derivation is presentation    */
/* only: it reads the SAME structured conclusion the professional    */
/* detail renders (assessment, severity findings, coverage,          */
/* not-established list, unresolved questions) and says it in plain   */
/* words first. It invents no figure, strengthens no claim, and       */
/* keeps the assessment (what the risk evidence supports) apart       */
/* from the verdict (whether the evidence is enough). The full        */
/* detail stays below it, unchanged.                                  */
/* ------------------------------------------------------------------ */

export type AudienceMode = "beginner" | "professional";

/** localStorage key for the audience preference (browser only; no
 *  account, no backend). Beginner is the default when unset. */
export const AUDIENCE_MODE_STORAGE_KEY = "tailproof_audience_mode";

export function parseAudienceMode(value: string | null): AudienceMode {
  return value === "professional" ? "professional" : "beginner";
}

export interface ConclusionGist {
  /** Plain headline naming the token. No safe/scam tag. */
  headline: string;
  /** Assessment and verdict, kept apart, in plain words. */
  assessmentLine: string;
  /** 2–3 short "why" lines, figures copied from the conclusion. */
  why: string[];
  /** What we still cannot see, in plain words. */
  blindSpots: string;
  /** One plain next step. */
  nextStep: string;
}

function plainFinding(finding: string): string | null {
  const f = finding.trim();
  if (/^mint authority present$/i.test(f))
    return "Someone can still create new tokens.";
  if (/^freeze authority present$/i.test(f))
    return "Someone can still freeze people's tokens.";
  const largest = f.match(
    /^largest non-vault account holds ([\d.]+)% of supply$/i,
  );
  if (largest)
    return `One account holds ${largest[1]}% of all the tokens.`;
  const top10 = f.match(/^top-10 non-vault holders hold ([\d.]+)%/i);
  if (top10)
    return `The 10 biggest holders hold ${top10[1]}% of all the tokens between them.`;
  const outflow = f.match(
    /outflow-only flow among top traders \((\d+) of (\d+) traders, (\$[\d,]+\.\d{2}) combined outflow/i,
  );
  if (outflow)
    return `${outflow[1]} of the top ${outflow[2]} traders only took money out (${outflow[3]} in total; no time window was given).`;
  const creator = f.match(/^(creator|developer) holding ([\d.]+)%/i);
  if (creator)
    return `The creator's wallet holds ${creator[2]}% of all the tokens.`;
  return null;
}

/** Generic plain line for a Material/Significant finding with no
 *  mapped wording: the finding itself, framed plainly — never
 *  silently dropped, never embellished. */
function plainFindingFallback(finding: string): string {
  const f = finding.trim().replace(/\.$/, "");
  return `One serious check found: ${f.charAt(0).toLowerCase()}${f.slice(1)}.`;
}

function plainBlindSpot(item: string, symbol: string | null): string {
  const s = item.trim().replace(/\.$/, "");
  const other = s.match(/^liquidity in the other (\d+) discovered pools$/i);
  if (other) return `the money in the other ${other[1]} trading pools`;
  if (/^liquidity in any discovered pool$/i.test(s))
    return "the money in any trading pool";
  if (/full attestation of the token's identity/i.test(s))
    return "full proof that this is the token it claims to be";
  if (/whether this is the original/i.test(s))
    return symbol
      ? `whether this is the original ${symbol} or a copy`
      : "whether this is the original token or a copy";
  if (/^who holds this token$/i.test(s)) return "who holds this token";
  if (/how many holders/i.test(s)) return "how many holders there are";
  if (/provider pool list is complete/i.test(s))
    return "whether we found every trading pool";
  if (/transfer history/i.test(s)) return "its transfer history";
  if (/liquidity lock status/i.test(s))
    return "whether the pool money is locked so it cannot be taken out";
  if (/deployer's total share/i.test(s))
    return "how much the creator holds in total";
  return s.charAt(0).toLowerCase() + s.slice(1);
}

/** The beginner gist for a report's conclusion, or null when the
 *  report carries no conclusion (absence renders nothing). */
export function deriveGist(report: CheckReport | null): ConclusionGist | null {
  const conclusion = report?.conclusion;
  if (!report || !conclusion) return null;
  const name = report.identity.symbol ?? tokenLabel(report);
  const assessment = conclusion.assessment;
  const coverage = conclusion.coverage;
  const measured = coverage?.pools_measured ?? measuredCount(report);
  const discovered =
    coverage?.pools_discovered ?? (report.identity.pools ?? []).length;

  let headline: string;
  if (assessment === "High risk")
    headline = `Avoid ${name} — the checks found serious risks.`;
  else if (assessment === "Elevated risk")
    headline = `Be very careful with ${name} — the checks found risks.`;
  else if (assessment === "Caution advised")
    headline = `Take care with ${name} — the checks found a risk.`;
  else if (
    assessment === "No major risks identified within the checks completed"
  )
    headline = `No major risks were found in the checks that ran on ${name}.`;
  else if (assessment === "Inconclusive")
    headline = `We cannot call ${name} safe or risky yet.`;
  else headline = `${name}: ${assessment}.`;

  const verdictReason = report.verdict_reason ?? "";
  const verdictPlain = !/insufficient/i.test(report.verdict)
    ? "the checks prove neither safety nor risk"
    : /retrieval failed|budget|partial/i.test(verdictReason)
      ? "not enough evidence yet — some data could not be retrieved and coverage is partial"
      : measured === 0
        ? "not enough evidence on the pool money"
        : measured < discovered || coverage?.volume_complete === false
          ? "not enough evidence yet — coverage is partial"
          : "not enough evidence yet";
  const assessmentLine = `Risk check: ${assessment}. Evidence check: ${verdictPlain}.`;

  const why: string[] = [];
  if (discovered > 0) {
    why.push(
      measured === 0
        ? `We could not measure any of the ${discovered} trading pools we found, so there is no pool-money figure to trust.`
        : measured >= discovered
          ? `We measured all ${discovered} trading pools we found.`
          : measured * 2 < discovered
            ? `We measured ${measured} of ${discovered} trading pools, so most of ${name} is still unseen.`
            : measured * 2 === discovered
              ? `We measured ${measured} of ${discovered} trading pools, so the other half is still unseen.`
              : `We measured ${measured} of ${discovered} trading pools, so part of ${name} is still unseen.`,
    );
  }
  const severity = [...(conclusion.severity ?? [])].sort((a, b) => {
    const rank = (c: string) =>
      c === "Material" ? 0 : c === "Significant" ? 1 : 2;
    return rank(a.severity_class) - rank(b.severity_class);
  });
  for (const item of severity) {
    if (why.length >= 3) break;
    if (item.severity_class === "Noting" && why.length >= 2) break;
    const plain =
      plainFinding(item.finding) ??
      (item.severity_class === "Material" ||
      item.severity_class === "Significant"
        ? plainFindingFallback(item.finding)
        : null);
    if (plain && !why.includes(plain)) why.push(plain);
  }
  if (why.length < 3) {
    const reassuring = (conclusion.reassuring ?? []).map((r) => r.text);
    const noMint = reassuring.some((t) => /mint authority is disabled/i.test(t));
    const noFreeze = reassuring.some((t) =>
      /freeze authority is disabled/i.test(t),
    );
    if (noMint && noFreeze)
      why.push("Reassuring: no one can create or freeze tokens.");
    else if (noMint)
      why.push("One check was reassuring: no one can create new tokens.");
    else if (noFreeze)
      why.push("One check was reassuring: no one can freeze people's tokens.");
  }
  if (why.length < 2) {
    why.push(
      "The detail below shows every check, what it found, and what it could not prove.",
    );
  }

  const blindItems: string[] = [];
  for (const item of conclusion.meaning?.not_established ?? []) {
    const plain = plainBlindSpot(item, report.identity.symbol ?? null);
    if (!blindItems.includes(plain)) blindItems.push(plain);
  }
  for (const item of conclusion.unresolved ?? []) {
    if (blindItems.length >= 3) break;
    if (/liquidity lock|deployer's total share/i.test(item)) {
      const plain = plainBlindSpot(item, report.identity.symbol ?? null);
      if (!blindItems.includes(plain)) blindItems.push(plain);
    }
  }
  const shownBlind = blindItems.slice(0, 3);
  const blindSpots =
    shownBlind.length === 0
      ? "Blind spots: none were recorded for this check — the detail below still shows what each check could not prove."
      : `Blind spots — we still cannot see ${joinUnknownClauses(shownBlind)}${blindItems.length > shownBlind.length ? ", and more below" : ""}.`;

  let nextStep: string;
  if (assessment === "High risk")
    nextStep =
      "Next step: avoid it unless new evidence removes those risks.";
  else if (assessment === "Elevated risk" || assessment === "Caution advised")
    nextStep =
      blindItems.length > 0
        ? "Next step: treat it as risky until the blind spots are closed."
        : "Next step: treat it as risky — read the full detail before deciding.";
  else if (discovered > measured)
    nextStep = "Next step: measure more of its trading pools, then check again.";
  else
    nextStep = "Next step: read what was not checked below before deciding.";

  return { headline, assessmentLine, why: why.slice(0, 3), blindSpots, nextStep };
}

/** Word count helper, used by the tests (plan §9.2: every plain
 *  line is ≤ 25 words). */
export function wordCount(text: string): number {
  return text.split(/\s+/).filter(Boolean).length;
}

/* ------------------------------------------------------------------ */
/* Product-wide audience mode (founder, 11 Dec 2026 ~22:27 WAT).     */
/* Beginner/Professional is a presentation mode for the WHOLE        */
/* product, not only the investigation conclusion: every surface     */
/* leads with the gist in plain words for Beginner (jargon          */
/* explained or deferred behind "full detail"), and shows the full   */
/* detail, figures, classifications and methodology for              */
/* Professional. Same evidence, same conclusion, same figures in     */
/* both modes; no score and no safe/scam tag in either. This         */
/* registry is the one place surface wording lives, so a surface     */
/* cannot drift into its own dialect.                                */
/* ------------------------------------------------------------------ */

export const AUDIENCE_MODE_EVENT = "tailproof:audience-mode";

export type AudienceSurface =
  | "home" | "investigation" | "evidence-map" | "evidence-index"
  | "unknowns" | "adversarial" | "manipulation-cost"
  | "price-verification" | "next-steps" | "monitoring" | "settings"
  | "history" | "assistant" | "compare" | "evidence-search"
  | "tasks" | "recent" | "classifications" | "detail-panel"
  | "pending" | "signin" | "judge" | "footer" | "telegram";

export interface AudienceCopy { heading: string; lead: string; }

const SURFACE_COPY: Record<AudienceSurface, Record<AudienceMode, AudienceCopy>> = {
  home: {
    beginner: { heading: "Check a token before you trust it", lead: "Paste a token address. Tailproof shows what the checks found, what they could not prove, and where the blind spots are — in plain words first. No score, and no fake safe or scam tag." },
    professional: { heading: "Evidence-backed Solana token investigations", lead: "Mint-first investigations: identity, pools, boundary liquidity, market activity, holder distribution and on-chain evidence — classifications, coverage and unknowns shown beside every conclusion. No universal safety score." },
  },
  investigation: {
    beginner: { heading: "The gist first", lead: "Plain words first: what was found, what we still cannot see, and what to do next. The full detail is below every section — same figures, nothing hidden." },
    professional: { heading: "Conclusion and full detail", lead: "Assessment, stance, confidence, severity findings, coverage and methodology in full. The same evidence and figures the Beginner gist summarises." },
  },
  "evidence-map": {
    beginner: { heading: "The picture in one view", lead: "Each box is one thing Tailproof checked. Tap a box to see the proof behind it. Boxes marked unknown are blind spots, not passes." },
    professional: { heading: "Investigation map", lead: "Evidence nodes by area with measured, identified-only and unknown states. Select a node for the underlying record." },
  },
  "evidence-index": {
    beginner: { heading: "The proof", lead: "Every record behind the findings, so you can check it yourself. If a check has no record here, it was not retrieved — that is a blind spot." },
    professional: { heading: "Evidence index", lead: "Stored evidence entries with identifiers, sources and observation times, linked to the findings they support." },
  },
  unknowns: {
    beginner: { heading: "Blind spots — what we still cannot see", lead: "These are the things this check could not prove. A blind spot is not a pass. Read these before deciding." },
    professional: { heading: "What this investigation could not establish", lead: "Every UNKNOWN the report states, deduplicated, with the reason and what was tried for each item." },
  },
  adversarial: {
    beginner: { heading: "We tried to prove ourselves wrong", lead: "Each serious finding was challenged: what proof would overturn it, and whether that proof exists here. Surviving a challenge never means safe." },
    professional: { heading: "Adversarial review", lead: "For each material finding: the evidence that would overturn it, whether it exists in this record, and why the conclusion was retained or not." },
  },
  "manipulation-cost": {
    beginner: { heading: "What it would cost to move the price", lead: "An estimate for the one measured pool only: roughly what it would cost to push its price by the stated amount. A low cost means the price is easy to push — it does not prove anyone did." },
    professional: { heading: "Manipulation cost (measured pool)", lead: "Pool-level 10% material-movement cost estimate for the measured pool only, with observations, calculations, assumptions and coverage stated. No token-wide aggregation below the 80% gate; low cost is economic vulnerability, not proof of manipulation." },
  },
  "price-verification": {
    beginner: { heading: "Do the prices agree?", lead: "Where two sources report a price, both are shown. If they disagree, Tailproof says so plainly instead of picking one quietly." },
    professional: { heading: "Price verification", lead: "Comparable price observations with gap and impact in basis points, materiality band and thresholds, timing gap, resolution status and confidence." },
  },
  "next-steps": {
    beginner: { heading: "What to do next", lead: "The next step in plain words, and what is blocking it if something is." },
    professional: { heading: "What should happen next", lead: "Recorded next steps with blockers, as derived from the investigation record." },
  },
  monitoring: {
    beginner: { heading: "Watch a token for changes", lead: "Tell Tailproof what change matters to you. It watches and tells you when that change happens — it does not trade for you." },
    professional: { heading: "Monitoring", lead: "Deterministic watch conditions over stored investigations, with alert records and delivery state. Alerts fire on conditions, never on a model judgement." },
  },
  settings: {
    beginner: { heading: "Your settings", lead: "Choose how Tailproof explains things everywhere: plain words first, or full detail first. You can change this at any time; the evidence never changes." },
    professional: { heading: "Settings", lead: "Account, presentation mode and preferences. Beginner/Professional changes presentation only — evidence, classifications and figures are identical." },
  },
  history: {
    beginner: { heading: "Checks you ran before", lead: "Your earlier token checks, newest first. Open one to see its gist and blind spots again." },
    professional: { heading: "History", lead: "Previous investigations with assessment, verdict and coverage as recorded." },
  },
  assistant: {
    beginner: { heading: "Ask in plain words", lead: "Ask about this token. Answers lead with the gist in plain words, name the blind spots, and never invent a figure." },
    professional: { heading: "Assistant", lead: "Report-grounded answers with classifications, figures, evidence references and methodology. Unknowns are stated as UNKNOWN." },
  },
  compare: {
    beginner: { heading: "Compare two tokens side by side", lead: "The same checks for both tokens, in plain words first. A gap on either side is a blind spot, not a pass." },
    professional: { heading: "Comparisons", lead: "Side-by-side stored reports with comparability, coverage and classification differences stated explicitly." },
  },
  "evidence-search": {
    beginner: { heading: "Find the proof", lead: "Search the records Tailproof stored. Each result links back to the check it came from." },
    professional: { heading: "Evidence search", lead: "Search stored evidence entries by identifier, source and investigation." },
  },
  tasks: {
    beginner: { heading: "Work Tailproof is doing for you", lead: "Each job in plain words: what it is doing, whether it finished, and what it found." },
    professional: { heading: "Agent tasks", lead: "Durable task records with state, progress, attempts and linked investigations." },
  },
  recent: {
    beginner: { heading: "Recent checks", lead: "The latest tokens checked. Open one for its gist, blind spots and next step." },
    professional: { heading: "Recent investigations", lead: "Latest completed investigations with assessment and coverage." },
  },
  classifications: {
    beginner: { heading: "What the labels mean", lead: "Labels say how strong the proof is, not whether a token is safe. Verified means checked directly; observed means seen in the data; inferred means worked out; unknown means we could not prove it." },
    professional: { heading: "Classifications", lead: "VERIFIED / OBSERVED / INFERRED / UNKNOWN, applied per finding with the evidence reference that supports each label." },
  },
  "detail-panel": {
    beginner: { heading: "The detail behind this", lead: "The record itself, in plain words first. The exact figures and identifiers are below — the same ones Professional shows." },
    professional: { heading: "Detail", lead: "Full record: figures, identifiers, sources, observation times and classification." },
  },
  pending: {
    beginner: { heading: "Your check is running", lead: "Tailproof is gathering the proof now. When it finishes you will see the gist first, then the blind spots." },
    professional: { heading: "Investigation in progress", lead: "Retrieval and analysis are running; the completed report will carry classifications, coverage and unknowns." },
  },
  signin: {
    beginner: { heading: "Sign in", lead: "Signing in keeps your checks and watches together. Your Beginner or Professional choice is remembered on this device either way." },
    professional: { heading: "Sign in", lead: "Authenticated access to your investigations, monitoring and assistant history. Presentation mode is a device preference." },
  },
  judge: {
    beginner: { heading: "How Tailproof reaches its answer", lead: "The same checks, the same proof, explained plainly: what was found, what could not be proved, and why no score is given." },
    professional: { heading: "Methodology", lead: "Assessment and verdict kept apart, severity classes, coverage gates and adversarial review — the full method behind every conclusion." },
  },
  footer: {
    beginner: { heading: "Tailproof", lead: "Understand what was found. See why it matters. Check the proof yourself. Blind spots are shown, not hidden." },
    professional: { heading: "Tailproof", lead: "Evidence-backed Solana token intelligence: mint-first investigations, narrative reports, evidence beside conclusions — and the gaps and unknowns shown, not hidden." },
  },
  telegram: {
    beginner: { heading: "The gist", lead: "Plain words first, blind spots and next step, then the full detail. Telegram cannot read your web Beginner/Professional choice, so this chat has its own: send /mode beginner or /mode professional." },
    professional: { heading: "Full detail", lead: "Assessment, stance, confidence, coverage and classifications in full. Telegram cannot read your web Beginner/Professional choice, so this chat has its own: send /mode beginner or /mode professional." },
  },
};

export function audienceCopy(surface: AudienceSurface, mode: AudienceMode): AudienceCopy {
  return SURFACE_COPY[surface][mode];
}

export const AUDIENCE_SURFACES = Object.keys(SURFACE_COPY) as AudienceSurface[];

/** Plain lead for each investigation spine section (Beginner).
 *  Professional keeps the section's own description/methodology. */
const SECTION_PLAIN: Record<string, { title: string; lead: string }> = {
  "overview-section": { title: "What this token is", lead: "The short answer: what this token is, what was found, and what is still unknown." },
  liquidity: { title: "Money in the trading pools", lead: "How much money was measured in one pool, and which pools were only found, not measured. Unmeasured pools are blind spots." },
  trading: { title: "Buying and selling", lead: "How much trading was counted in the pool's first day, and how complete that count is." },
  holders: { title: "Who holds it", lead: "Who holds the tokens and how much the biggest holders own between them. If a few wallets hold most of it, they can move the price." },
  relationships: { title: "Wallets linked by transfers", lead: "Whether wallets sent tokens to each other. A transfer alone does not prove the wallets belong to the same person." },
  evidence: { title: "The proof", lead: "Every record behind the findings above, each with a link you can check yourself." },
  "risk-facts": { title: "Facts that bear on risk", lead: "The risk facts in plain words, what each one means, and what it does not prove. Passing these checks does not prove a token is risk-free." },
  "source-disagreements": { title: "Do the sources agree?", lead: "Where two sources report the same fact, both values are shown. A disagreement stays unknown — it is never settled quietly." },
  "adversarial-review": { title: "We tried to prove ourselves wrong", lead: "Each serious finding was challenged. Surviving a challenge never means safe." },
};

export function sectionPlainCopy(id: string): { title: string; lead: string } | null {
  return SECTION_PLAIN[id] ?? null;
}

/** KPI card labels by mode — same figures, plainer names. */
export function kpiLabel(label: string, mode: AudienceMode): string {
  if (mode === "professional") return label;
  const plain: Record<string, string> = {
    Identity: "Is it the real token?",
    "Boundary Liquidity": "Money in one pool",
    "First-24h Volume": "Trading in the first day",
    "Pool Coverage": "Pools we could measure",
    Verdict: "Is the proof enough?",
    Reason: "Why",
    Conclusion: "The gist",
  };
  return plain[label] ?? label;
}

/** Classification words explained for Beginner; the label itself is
 *  never reworded in either mode. */
export function classificationPlain(label: string): string | null {
  const key = label.trim().toUpperCase();
  const map: Record<string, string> = {
    VERIFIED: "Checked directly against the source.",
    OBSERVED: "Seen in the data Tailproof retrieved.",
    INFERRED: "Worked out from other facts — not seen directly.",
    UNKNOWN: "Could not be proved. A blind spot, not a pass.",
    MATERIAL: "Serious enough to change the conclusion.",
    SIGNIFICANT: "Important, and part of the conclusion.",
    NOTING: "Worth knowing; does not drive the conclusion.",
    PARTIAL: "Only part of the picture was measured.",
    COMPLETE: "The full stated scope was measured.",
  };
  return map[key] ?? null;
}
