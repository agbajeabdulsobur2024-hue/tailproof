/**
 * collectUnknowns — the UNKNOWN derivation for the report.
 * (Insights programme, lane 2: insight-02-unknown.)
 *
 * Pure function of the investigation record: the same record in
 * gives the same list out, and the count is the list length —
 * there is no separate counter to drift. Rendered by
 * `web/components/UnknownsPanel.tsx`; unit-tested in
 * `web/lib/unknowns.test.mjs` (node --test, no framework).
 *
 * ONE SOURCE OF TRUTH: every item is derived from the same
 * `Investigation` record the report sections read
 * (`investigation.report` plus `investigation.classification`).
 * Nothing is hardcoded, nothing is invented, and no score or
 * verdict is computed — UNKNOWN is a finding, never a penalty
 * and never a pass/fail. Where the record carries the endpoint
 * and UTC time of an attempt, the item states them; where it
 * does not, the item says so plainly instead of filling the gap
 * with an assumption.
 *
 * WHAT COUNTS — the panel lists exactly the unknowns the report
 * itself states, deduplicated by subject:
 *   1. Derived findings with level UNKNOWN (the §A findings list —
 *      originality always; token identity when UNRESOLVED; a
 *      liquidity observation with an error; trading activity when no
 *      market summary was produced).
 *   2. The engine's own structured findings with label UNKNOWN
 *      (`report.findings[]`), except where they restate an item
 *      above (originality is stated four times: derived finding,
 *      structured finding, risk fact, classification claim — it is
 *      counted once).
 *   3. Risk facts with classification UNKNOWN (`report.risk_facts[]`),
 *      except where they restate an item above.
 *   4. Classification claims with classification UNKNOWN
 *      (`investigation.classification.claims[]`), except where they
 *      restate an item above.
 *   5. The record-level gaps the report's own "What remains unknown"
 *      blocks name: identified-only pools, the pool-set conflict
 *      (discovered count vs on-chain scan count), current liquidity,
 *      trading beyond the page cap, no price series, holder
 *      distribution, largest accounts, on-chain mint facts, wallet
 *      relationships, buy/sell split, individual trades, holder
 *      seniority, migration relationship (only while none is
 *      attested — an attested link is established, not unknown),
 *      whether the token is safe or risky, and whether the
 *      investigation ran to completion.
 * The verdict rule and "no signal is validated" are scope statements,
 * not unknowns, and are NOT counted. LaunchLab lineage is folded
 * into the originality item, whose body already states it.
 *
 * KNOWN PRE-EXISTING COPY DIVERGENCE (not fixed here): §B "What
 * remains unknown" states "Current liquidity is also unknown" even
 * when the record carries a Route 2 current-liquidity read. The
 * panel follows the record, not the prose: current liquidity is an
 * item only when no usable current read is stored.
 */
import { formatGeneratedAt, shortAddress } from "./format";
import {
  attestedMigrationLinks,
  lineageSentence,
} from "./launchpad";
import {
  hasHolderCensus,
  hasLargestAccounts,
  hasTransferTrace,
  marketForMeasuredPool,
  measuredPair,
} from "./plainLanguage";
import type { Investigation } from "./types";

/** One unknown, as the report itself states it. */
export interface UnknownItem {
  /** Stable key for React + DOM checks (never shown). */
  id: string;
  /** The question that could not be established. */
  title: string;
  /** Why it cannot be established — the record's own words. */
  reason: string;
  /** What was attempted — endpoint + UTC time where the record
   *  carries them; an explicit "not recorded" where it does not. */
  attempt: string;
  /** Where in the report this UNKNOWN is stated. */
  source: string;
  /** Anchor of the section that states it. */
  href: string;
}

const SECTION_A = { source: "§A · Overview", href: "#overview-section" };
const SECTION_B = {
  source: "§B · Liquidity and pools",
  href: "#liquidity",
};
const SECTION_C = {
  source: "§C · Holders and distribution",
  href: "#holders",
};
const SECTION_D = { source: "§D · Trading activity", href: "#trading" };
const SECTION_E = {
  source: "§E · Wallet relationships",
  href: "#relationships",
};
const SECTION_G = {
  source: "§G · Risk-relevant facts",
  href: "#risk-facts",
};

/** "Checked 9 Dec 2026, 06:35 UTC" — the report's own time. */
function checkedAt(report: Investigation["report"]): string {
  return `checked ${formatGeneratedAt(report?.generated_at_utc ?? null)}`;
}

/** True when the text is the originality question restated. */
function isOriginality(text: string | null | undefined): boolean {
  return (text ?? "").toLowerCase().includes("original token or a copycat");
}

/**
 * Derive the panel list from the investigation record. Pure: the
 * same record in gives the same list out, and the count is the
 * list length — there is no separate counter to drift.
 */
export function collectUnknowns(investigation: Investigation): UnknownItem[] {
  const report = investigation.report;
  if (!report) return [];

  const items: UnknownItem[] = [];
  const symbol = report.identity.symbol ?? "this token";
  const pools = report.identity.pools ?? [];
  const pair = measuredPair(report);
  const measuredPool = pair?.pool ?? null;
  const measuredObs = pair?.observation ?? null;
  const selectedCandidate =
    measuredPool ?? pools.find((pool) => pool.measurable_candidate) ?? null;
  const identifiedOnlyCount = pools.filter(
    (pool) => pool.address !== selectedCandidate?.address,
  ).length;
  const market = marketForMeasuredPool(report);
  const hasMarketSummary =
    market !== null &&
    market.trade_count !== null &&
    market.volume_usd !== null;
  const hasPriceSeries = (market?.ohlcv_candles_received ?? 0) > 0;
  const hasCensus = hasHolderCensus(report);
  const hasLargest = hasLargestAccounts(report);
  const hasTrace = hasTransferTrace(report);
  const creatorComplete =
    report.creator?.status === "complete" ? report.creator : null;
  const generated = checkedAt(report);

  const push = (
    id: string,
    title: string,
    reason: string,
    attempt: string,
    section: { source: string; href: string },
  ) => {
    items.push({ id, title, reason, attempt, source: section.source, href: section.href });
  };

  /* --- 1. Derived UNKNOWN findings (§A findings list) --- */

  // Originality: UNKNOWN on every record. The body is the §A
  // finding's own wording (ReportView), so the panel never
  // paraphrases it; LaunchLab lineage rides inside it — derived
  // from the report's own evidence (F3), never hardcoded.
  const creatorWallet = creatorComplete
    ? shortAddress(creatorComplete.creator ?? "", 8, 8)
    : null;
  const creatorSignature = creatorComplete
    ? shortAddress(creatorComplete.creation_signature ?? "", 8, 8)
    : null;
  const lineage = lineageSentence(report.identity);
  push(
    "originality",
    "Whether this mint is the original token or a copycat",
    creatorComplete
      ? `Whether this mint is the original token or a copycat is UNKNOWN. The token's creator is identified: ${creatorWallet} (creation transaction ${creatorSignature}, slot ${creatorComplete.creation_slot ?? "UNKNOWN"}, block time ${creatorComplete.creation_block_time ?? "UNKNOWN"}); see §10. ${lineage} No originality claim is made. Confidence is capped because the pools have no creation signature of their own, so originality cannot be verified from the available evidence.`
      : `Whether this mint is the original token or a copycat is UNKNOWN. Deployer and creator are not established by this investigation — both are UNKNOWN — and ${lineage} No originality claim is made. Confidence is capped because the pools have no creation signature of their own, so originality cannot be verified from the available evidence.`,
    creatorComplete
      ? `Creator record: creation transaction ${creatorSignature} walked (${creatorComplete.pages_walked ?? "an unrecorded number of"} pages); observed ${formatGeneratedAt(creatorComplete.observed_at_utc ?? report.generated_at_utc)}.`
      : `No creator record is stored in this report — deployer and creator were not established; report generated ${formatGeneratedAt(report.generated_at_utc)}.`,
    SECTION_A,
  );

  if (report.identity.confidence === "UNRESOLVED") {
    push(
      "token-identity",
      "Token identity",
      "The mint could not be resolved to a single token with attested pools. No downstream conclusion is possible.",
      `Identity resolution ran at check time; ${generated}.`,
      SECTION_A,
    );
  }

  for (const obs of report.liquidity_observations) {
    if (!obs.error) continue;
    push(
      `liquidity-error-${obs.pool}`,
      `Liquidity — ${shortAddress(obs.pool, 8, 6)}`,
      obs.error
        ? `We couldn't measure liquidity for this pool, so no figure is reported for it. Observation error recorded: ${obs.error}`
        : "We couldn't measure liquidity for this pool, so no figure is reported for it.",
      `Boundary-liquidity measurement attempted for this pool; ${generated}. No error detail beyond the recorded error is stored.`,
      SECTION_B,
    );
  }

  if (!hasMarketSummary) {
    push(
      "trading-activity",
      "Trading activity — first 24 hours",
      "No market summary was produced for this check, so trading activity is UNKNOWN — missing data is never zero.",
      `No market retrieval is recorded in this report; ${generated}.`,
      SECTION_D,
    );
  }

  for (const error of report.errors) {
    push(
      `check-error-${error}`,
      `Failed check — ${error}`,
      error === "Pool discovery failed"
        ? "Pool discovery failed for this check: the pool list may be incomplete, and no pool was measured from it."
        : "This check returned an error, so nothing was established from it.",
      "Recorded in this report's error list; no further detail is recorded.",
      SECTION_A,
    );
  }

  /* --- 2. Engine structured findings labelled UNKNOWN --- */
  for (const f of report.findings ?? []) {
    if (f.label !== "UNKNOWN") continue;
    if (isOriginality(f.subject) || isOriginality(f.text)) continue;
    push(
      `engine-finding-${f.subject ?? "unknown"}`,
      f.subject ?? "Engine finding",
      f.limitation ? `${f.text} Limitation: ${f.limitation}` : f.text,
      f.evidence_refs.length > 0
        ? `Evidence refs: ${f.evidence_refs.join(", ")}.`
        : "No evidence refs are recorded for this finding.",
      SECTION_A,
    );
  }

  /* --- 3. Risk facts classified UNKNOWN (§G) --- */
  for (const fact of report.risk_facts ?? []) {
    if (fact.classification !== "UNKNOWN") continue;
    if (fact.id === "originality" || isOriginality(fact.subject)) continue;
    push(
      `risk-fact-${fact.id}`,
      fact.subject,
      fact.does_not_establish
        ? `${fact.means} Does not establish: ${fact.does_not_establish}`
        : fact.means,
      `Evidence: ${fact.evidence} — observed ${formatGeneratedAt(fact.observed_at_utc)}.`,
      SECTION_G,
    );
  }

  /* --- 4. Classification claims classified UNKNOWN --- */
  for (const claim of investigation.classification?.claims ?? []) {
    if (claim.classification !== "UNKNOWN") continue;
    if (isOriginality(claim.subject) || isOriginality(claim.text)) continue;
    push(
      `claim-${claim.id}`,
      claim.subject ?? "Classification claim",
      claim.limitation
        ? `${claim.text} Limitation: ${claim.limitation}`
        : claim.text,
      claim.observed_at
        ? `Observed ${formatGeneratedAt(claim.observed_at)}${claim.evidence_refs.length > 0 ? `; evidence refs: ${claim.evidence_refs.join(", ")}.` : "."}`
        : "No observation time is recorded for this claim.",
      SECTION_A,
    );
  }

  /* --- 5. Record-level gaps from the "What remains unknown" blocks --- */

  if (identifiedOnlyCount > 0) {
    const discoveryEntry = report.evidence_entries.find((e) =>
      (e.label ?? "").startsWith("coingecko-token-pools"),
    );
    push(
      "identified-only-pools",
      `Liquidity in the ${identifiedOnlyCount} identified-only pool${identifiedOnlyCount === 1 ? "" : "s"}`,
      `${identifiedOnlyCount} pool${identifiedOnlyCount === 1 ? " was" : "s were"} identified but not measured. No liquidity figures are shown for them, because none were retrieved — their venue and creation time were retrieved and are shown in §B.`,
      discoveryEntry?.timestamp_utc
        ? `Pool discovery: CoinGecko token→pools; discovery record stored ${formatGeneratedAt(discoveryEntry.timestamp_utc)}.`
        : `Pool discovery: CoinGecko token→pools; ${generated}.`,
      SECTION_B,
    );
  }

  // Two methods, two pool counts: discovery vs the on-chain owner
  // scan. The scan's own coverage states its scope (Raydium AMM V4
  // and PumpSwap only; closed-vault pools invisible), which is a
  // partial explanation — the report still never reconciles the two
  // counts, so the pool set stays UNKNOWN on this point.
  const ownerScan = report.owner_scan ?? null;
  if (
    ownerScan &&
    ownerScan.status === "complete" &&
    typeof ownerScan.pool_count === "number" &&
    ownerScan.pool_count !== pools.length
  ) {
    push(
      "pool-set-conflict",
      "Pool set — two methods, two counts",
      `${pools.length} pools discovered (CoinGecko) but the on-chain owner scan found ${ownerScan.pool_count} in-scope pool${ownerScan.pool_count === 1 ? "" : "s"}. The report does not state why the counts differ.`,
      `Owner scan: Solana RPC getMultipleAccounts over ${(ownerScan.owners_scanned ?? 0).toLocaleString("en-US")} census owners (observed ${formatGeneratedAt(ownerScan.observed_at_utc ?? null)}); scan covers Raydium AMM V4 and PumpSwap programs only. Pool discovery: CoinGecko token→pools; ${generated}.`,
      SECTION_B,
    );
  }

  // A usable current read is a Route 2 vault-balance read without
  // an error. Absent that, current liquidity is UNKNOWN — the
  // boundary figure is history at T, not liquidity now.
  const current = measuredObs?.current_liquidity ?? null;
  const hasCurrentRead =
    current !== null &&
    typeof current === "object" &&
    !("error" in current && current.error);
  if (!hasCurrentRead) {
    push(
      "current-liquidity",
      "Current liquidity",
      "Current liquidity is unknown: the boundary figure is a historical measurement at T, not liquidity now. No current-liquidity read ran for this check.",
      `No Route 2 current vault-balance read is stored in this report; boundary measurement ${generated}.`,
      SECTION_B,
    );
  }

  if (market && !market.volume_complete) {
    push(
      "trading-beyond-cap",
      "Trading beyond the page cap",
      "Trading beyond the page cap is unknown — the trade page was capped, so the figures are a lower bound.",
      `CoinGecko trades/range: ${market.pages_fetched ?? 200} pages × 100 trades fetched; ${generated}.`,
      SECTION_D,
    );
  }

  if (!hasPriceSeries) {
    push(
      "price-series",
      "Price series",
      market?.ohlcv_status ??
        "No price series was retrieved for this investigation.",
      `Price-history retrieval at check time; ${generated}.`,
      SECTION_D,
    );
  }

  if (!hasCensus && !hasLargest) {
    push(
      "holder-distribution",
      "Holder distribution",
      `Everything in this section is unknown: who holds ${symbol}, in what amounts, and for how long. No holder is labelled — an address is never called an insider, team wallet, fund, or whale, and no attribution is inferred.`,
      report.holder_census?.error ??
        "No holder retrieval ran for this investigation.",
      SECTION_C,
    );
  }

  if (hasCensus && !hasLargest) {
    push(
      "largest-accounts",
      "Largest token accounts",
      "The largest token accounts were not retrieved in this check. How long each account has held is also unknown.",
      report.largest_accounts?.error ??
        "No largest-accounts retrieval is recorded in this report.",
      SECTION_C,
    );
  } else if (report.largest_accounts?.error && !hasLargest) {
    push(
      "largest-accounts",
      "Largest token accounts",
      "Largest token accounts UNKNOWN — the lookup failed. No account list is reported for this investigation.",
      `Lookup error recorded: ${report.largest_accounts.error}`,
      SECTION_C,
    );
  }

  if (!report.solana_mint || report.solana_mint.error) {
    push(
      "mint-facts",
      "Mint authority, freeze authority and supply",
      "No on-chain mint facts were retrieved for this investigation, so supply, mint authority and freeze authority cannot be stated.",
      report.solana_mint?.error ??
        "No mint-facts retrieval is recorded in this report's evidence entries.",
      SECTION_C,
    );
  }

  // Relationships are never established — not even by a complete
  // trace, which observes transfers, not relationships.
  if (hasTrace && report.transfer_trace) {
    const trace = report.transfer_trace;
    push(
      "wallet-relationships",
      "How wallets relate",
      "Whether any of these wallets are related, under common control, or coordinating — observed transfers do not establish that, and no relationship is inferred from them.",
      `Transfer trace: ${trace.transfer_count ?? 0} transfer${(trace.transfer_count ?? 0) === 1 ? "" : "s"} observed across ${trace.wallets_traced ?? 0} traced wallet${(trace.wallets_traced ?? 0) === 1 ? "" : "s"}, ${trace.signatures_walked ?? 0} signatures walked; observed ${formatGeneratedAt(trace.observed_at_utc ?? null)}.`,
      SECTION_E,
    );
  } else {
    push(
      "wallet-relationships",
      "How wallets relate",
      "No wallet relationships are established by this investigation. No funding graph exists, no clustering rule is specified, and no provider supplies one.",
      report.transfer_trace?.error ??
        "No transfer trace ran for this investigation.",
      SECTION_E,
    );
  }

  if (market) {
    push(
      "buy-sell-split",
      "Buy/sell split",
      "No buy/sell split is surfaced in this report, although the raw trade data carries it.",
      `CoinGecko trades/range: ${market.pages_fetched ?? 200} pages fetched; ${generated}.`,
      SECTION_D,
    );
    push(
      "individual-trades",
      "Individual trades",
      market.volume_complete
        ? "No individual trade is listed — the count is an aggregate, not a list of records."
        : "No individual trade is listed — the count is an aggregate from the capped trade page, not a list of records.",
      `CoinGecko trades/range: ${market.pages_fetched ?? 200} pages fetched; ${generated}.`,
      SECTION_D,
    );
  }

  push(
    "holder-seniority",
    "How long each account has held",
    "How long each account has held is unknown. No holder is labelled — an address is never called an insider, team wallet, fund, or whale, and no attribution is inferred.",
    "No holding-duration data is recorded in this report.",
    SECTION_C,
  );

  // F3: a migration relationship is unknown only while none is
  // attested. When the report carries an attested link, the
  // relationship is established (shown in the Overview) and is not
  // an unknown.
  if (attestedMigrationLinks(report.identity).length === 0) {
    push(
      "migration-relationship",
      "Migration relationship",
      `No migration relationship is asserted for ${symbol} — none has been verified.`,
      "No migration check is recorded in this report.",
      SECTION_B,
    );
  }

  push(
    "safe-or-risky",
    `Whether ${symbol} is safe or risky`,
    `Whether ${symbol} is safe or risky — that conclusion is not drawn. This report contains no numeric score, no outcome from Signal A (the unproven volume-to-liquidity research experiment), and no risk tier.`,
    `Verdict for this check: “${report.verdict}” — a summary of the checks run, not a safety claim.`,
    SECTION_A,
  );

  // Completion counts only when it was NOT established: a
  // "complete" / "partial" / "failed" status is an established
  // answer, not an unknown.
  const completion = investigation.classification?.completion;
  if (completion && completion.status === "unknown") {
    push(
      "completion",
      "Whether this investigation ran to completion",
      `Whether this investigation ran to completion was not established.${completion.reason ? ` ${completion.reason}` : ""}`,
      "No evaluator record was supplied with this report.",
      SECTION_A,
    );
  } else if (!completion) {
    push(
      "completion",
      "Whether this investigation ran to completion",
      "Whether this investigation ran to completion was not established — no classification record is attached to this report.",
      `No classification record exists in this report; ${generated}.`,
      SECTION_A,
    );
  }

  return items;
}
