/**
 * Tests for the L2 readability lane (Phase 1): the deterministic
 * plain-English intro (deriveIntro) rendered on the report page
 * itself, directly under the conclusion block — plus the KPI
 * "so what" prominence and inline context (pool / venue / horizon
 * on Boundary Liquidity; page-cap context on First-24h Volume).
 *
 * Run: node --test web/lib/reportViewIntro.test.mjs
 *
 * Same pattern as web/lib/plainLanguage.test.mjs: a plain .mjs
 * file on the built-in node:test runner, no new dependency. The
 * fixture is a minimal JOB-like report built in this file (figures
 * from the seeded JOB record aa440eb7: $131,859.82 EXACT,
 * 999 trades / $53,796.66 PARTIAL, 17 pools, 1 measurable
 * PumpSwap, horizon 2026-10-28T19:13:28Z). Variants change the
 * figures and assert the lines change with them, so the tests
 * prove the rendering is report-driven, not hardcoded to JOB.
 *
 * The mount-point half of the test reads web/components/ReportView.tsx
 * source: there is no DOM test framework in this repo, so the
 * wiring (deriveIntro imported and called, intro rendered between
 * the conclusion block and the KPI grid, context derived from the
 * report's own observation/market fields) is asserted on source
 * order and content. The visual check at 1440px/390px is the
 * independent verifier's job.
 */
import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { deriveIntro } from "./plainLanguage.ts";

const JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump";
const JOB_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8";
const JOB_BOUNDARY_TX =
  "52uZBtUyRxXG1B6u9S6i7YhmW1qHZuNFtpLsbSscMjYsrK2Wq796m9Wa2bW2bFL3nCA9iug2RA4cBV8iuM1aLYp";

function identifiedOnlyPool(i) {
  return {
    address: `IdentifiedOnlyPool${String(i).padStart(2, "0")}xxxxxxxxxxxxxxxxxxxx`,
    name: "JOB / SOL",
    dex: "pump-fun",
    program: "pump.fun bonding curve",
    pool_created_at: "2026-10-27T19:13:28Z",
    measurable_candidate: false,
    not_measured_reason:
      "identified, not measured — dex pump-fun is outside the D-19 Route C measurement scope",
    is_base_side: true,
    quote_is_wsol: true,
    fdv_usd: null,
    reserve_in_usd: null,
    base_token_address: JOB_MINT,
    quote_token_address: "So11111111111111111111111111111111111111112",
  };
}

/** Minimal JOB-like report (seeded record aa440eb7, abridged) —
 *  only the fields deriveIntro reads. */
function jobReport() {
  return {
    mint: JOB_MINT,
    generated_at_utc: "2026-12-03T11:06:37Z",
    verdict: "Checks run as described below; no risk conclusion is drawn.",
    verdict_reason:
      "Every liquidity measurement in this check classified EXACT under the current rules, and the identity is resolved.",
    verdict_rule: "",
    sections: [],
    identity: {
      mint: JOB_MINT,
      name: "DogWifJob",
      symbol: "JOB",
      decimals: 6,
      confidence: "MEDIUM",
      pools: [
        {
          address: JOB_POOL,
          name: "JOB / SOL",
          dex: "pumpswap",
          program: "pumpswap",
          pool_created_at: "2026-10-27T19:13:28Z",
          measurable_candidate: true,
          not_measured_reason: null,
          is_base_side: true,
          quote_is_wsol: true,
          fdv_usd: "5295310.45256533",
          reserve_in_usd: "255611.443",
          base_token_address: JOB_MINT,
          quote_token_address: "So11111111111111111111111111111111111111112",
        },
        ...Array.from({ length: 16 }, (_, i) => identifiedOnlyPool(i + 1)),
      ],
      launchpad_hint: null,
      launchpad_note: null,
      token_lookup_error: null,
      pools_error: null,
      pools_complete: true,
    },
    market: [
      {
        pool: JOB_POOL,
        token_mint: JOB_MINT,
        from_iso: "2026-10-27T19:13",
        to_iso: "2026-10-28T19:13:28Z",
        trade_count: 999,
        volume_usd: "53796.66289089655007565247499",
        volume_complete: false,
        volume_data_quality: "ok",
        pages_fetched: 10,
        current_price_usd: "0.0054361072",
        current_fdv_usd: "5295310.45256533",
        current_reserve_in_usd: "255611.443",
        current_as_of: "CURRENT (pool state at check time, not history)",
        ohlcv_status: "OHLCV not available in this check.",
        reserve_warning: "WARNING: current reserve_in_usd is unreliable.",
        error: null,
        skipped_missing_volume: 0,
      },
    ],
    liquidity_observations: [
      {
        pool: JOB_POOL,
        token_mint: JOB_MINT,
        horizon_iso: "2026-10-28T19:13:28Z",
        boundary_tx_hash: JOB_BOUNDARY_TX,
        boundary_liquidity_usd: "131859.8152311924669298374029",
        side_gap_pct: "1.450401192055322914918573072",
        data_quality: "ok",
        classification: "EXACT",
        classification_reasons: [],
        classification_version: "2026-12-03.3",
        limitation:
          "Boundary-trade balance: liquidity seconds before T. The intervening vault walk over (boundary, T] is complete: 584 rows examined, 0 LP events, 0 unknown events.",
        walk_complete: true,
        deposit_detection_verified: true,
        boundary_verified_onchain_last: true,
        lp_event_count: 0,
        unknown_event_count: 0,
        error: null,
        evidence_refs: [
          `boundary tx ${JOB_BOUNDARY_TX}`,
          `pool ${JOB_POOL}`,
        ],
      },
    ],
    errors: [],
    evidence_entries: [],
  };
}

const REPORT_VIEW_SOURCE = readFileSync(
  new URL("../components/ReportView.tsx", import.meta.url),
  "utf-8",
);

describe("L2 intro — deriveIntro carries the real figures", () => {
  it("JOB intro lines carry the seeded record's figures", () => {
    const intro = deriveIntro(jobReport());
    assert.ok(intro);
    assert.equal(
      intro.heading,
      "Summary of this investigation — DogWifJob (JOB)",
    );
    assert.match(intro.lines[0], /\$131,859\.82/);
    assert.match(intro.lines[0], /PumpSwap pool/);
    assert.match(intro.lines[0], /17 places it trades/);
    assert.match(intro.lines[1], /at least \$53,796\.66/);
    assert.match(intro.lines[1], /across 999 trades/);
    assert.match(intro.lines[1], /page limit/);
    assert.match(intro.lines[2], /16 pools we couldn't measure/);
  });

  it("the figures are derived, not hardcoded — a variant renders its own figures", () => {
    const report = jobReport();
    report.liquidity_observations[0].boundary_liquidity_usd = "200000";
    report.market[0].volume_usd = "1000";
    report.market[0].trade_count = 42;
    const intro = deriveIntro(report);
    assert.match(intro.lines[0], /\$200,000\.00/);
    assert.doesNotMatch(intro.lines[0], /\$131,859\.82/);
    assert.match(intro.lines[1], /\$1,000\.00/);
    assert.match(intro.lines[1], /across 42 trades/);
    assert.doesNotMatch(intro.lines[1], /\$53,796\.66/);
    assert.doesNotMatch(intro.lines[1], /999 trades/);
  });
});

describe("L2 intro — mount point in ReportView", () => {
  it("the Beginner gist replaces the duplicate intro card on the report page", () => {
    // 11 Dec 2026 (Michael feedback): the gist leads the conclusion
    // card; the old intro card repeated the same summary below it,
    // so it is gone from the report page. deriveIntro still serves
    // the assistant panel (unit tests above).
    assert.match(
      REPORT_VIEW_SOURCE,
      /import\s*\{[^}]*\bderiveGist\b[^}]*\}\s*from\s*"@\/lib\/plainLanguage"/s,
    );
    assert.ok(
      REPORT_VIEW_SOURCE.includes("const gist = deriveGist(report);"),
    );
    assert.ok(!REPORT_VIEW_SOURCE.includes('id="intro"'));
  });

  it("the gist renders inside the conclusion block, above the KPI grid", () => {
    const conclusionAt = REPORT_VIEW_SOURCE.indexOf('id="conclusion"');
    const gistAt = REPORT_VIEW_SOURCE.indexOf('id="gist"');
    const overviewAt = REPORT_VIEW_SOURCE.indexOf('id="overview"');
    assert.ok(conclusionAt >= 0, "conclusion block missing");
    assert.ok(gistAt >= 0, "gist block missing");
    assert.ok(overviewAt >= 0, "KPI grid missing");
    assert.ok(conclusionAt < gistAt, "gist must render in the conclusion");
    assert.ok(gistAt < overviewAt, "gist must render before the KPI grid");
    assert.ok(REPORT_VIEW_SOURCE.includes("gist.headline"));
    assert.ok(REPORT_VIEW_SOURCE.includes("gist.blindSpots"));
    assert.ok(REPORT_VIEW_SOURCE.includes("gist.nextStep"));
  });

  it("no seeded figure is hardcoded into ReportView, and no mockup placeholder is copied", () => {
    assert.doesNotMatch(REPORT_VIEW_SOURCE, /131,859\.82/);
    assert.doesNotMatch(REPORT_VIEW_SOURCE, /53,796\.66/);
    assert.doesNotMatch(REPORT_VIEW_SOURCE, /325,720\.23/);
    assert.doesNotMatch(REPORT_VIEW_SOURCE, /0x7f3e/);
  });
});

describe("L2 KPI — inline context is derived from the report", () => {
  it("the liquidity 'so what' line carries pool, venue and horizon from the measured observation", () => {
    assert.ok(
      REPORT_VIEW_SOURCE.includes("programLabel(selectedPool.program)"),
      "venue must come from the measured pool's program",
    );
    assert.ok(
      REPORT_VIEW_SOURCE.includes("shortAddress(selectedPool.address, 8, 8)"),
      "pool must come from the measured pool's address",
    );
    assert.ok(
      REPORT_VIEW_SOURCE.includes("formatUtcShort(liquidity.horizon_iso)"),
      "horizon must come from the observation's horizon_iso",
    );
    const liquidityParagraph = REPORT_VIEW_SOURCE.slice(
      REPORT_VIEW_SOURCE.indexOf("{kpiSoWhat.liquidity}"),
      REPORT_VIEW_SOURCE.indexOf("{kpiSoWhat.liquidity}") + 200,
    );
    assert.ok(
      liquidityParagraph.includes("{liquidityContext}"),
      "the context renders inline in the liquidity 'so what' paragraph",
    );
  });

  it("the volume context line carries trades, pages and the page cap from the market summary", () => {
    assert.ok(
      REPORT_VIEW_SOURCE.includes("market.trade_count"),
      "trade count must come from the market summary",
    );
    assert.ok(
      REPORT_VIEW_SOURCE.includes("market.pages_fetched"),
      "pages fetched must come from the market summary",
    );
    assert.ok(
      REPORT_VIEW_SOURCE.includes("!volumeComplete"),
      "the context line is for a partial read only",
    );
    assert.ok(REPORT_VIEW_SOURCE.includes("{volumeContext}"));
    assert.ok(
      REPORT_VIEW_SOURCE.includes("the page cap was reached"),
    );
  });

  it("the KPI 'so what' lines wear the primary explanation style, not the subordinate 12px muted style", () => {
    assert.doesNotMatch(
      REPORT_VIEW_SOURCE,
      /text-xs leading-relaxed text-fg-muted mt-1">\s*\{kpiSoWhat\./,
    );
    const gridStart = REPORT_VIEW_SOURCE.indexOf('id="overview"');
    const gridEnd = REPORT_VIEW_SOURCE.indexOf(
      "VerdictEvidenceTabs",
      gridStart,
    );
    const grid = REPORT_VIEW_SOURCE.slice(gridStart, gridEnd);
    const primaryCount = (
      grid.match(/text-sm leading-relaxed text-muted mt-1/g) ?? []
    ).length;
    assert.equal(
      primaryCount,
      5,
      "four KPI 'so what' lines plus the volume context line",
    );
  });
});
