/**
 * Unit tests for the UNKNOWN derivation (web/lib/unknowns.ts).
 *
 * Run: node --import ./lib/test-hooks.mjs --test lib/unknowns.test.mjs  (from web/) — the hook resolves the extensionless imports tsconfig requires; see lib/test-resolve-hooks.mjs.
 *
 * Plain .mjs on purpose: the repo has no JS test framework, and
 * Node 24 runs TypeScript directly via type stripping — the same
 * pattern as web/lib/plainLanguage.test.mjs.
 *
 * Fixtures are minimal JOB-like reports built in this file. The
 * seeded-like fixture mirrors the seeded JOB record
 * (aa440eb7…, generated 2026-12-03T11:06:37Z): old-format report,
 * 17 pools / 1 measurable, EXACT boundary liquidity, PARTIAL
 * first-24h volume (999 trades, 10 pages), no price series, no
 * census / largest accounts / owner scan / transfer trace /
 * mint facts / risk facts / classification / creator. The
 * fresh-like fixture mirrors the fresh JOB record
 * (1a25a8f1…, generated 2026-12-09T06:35:39Z): 26 pools / 1
 * measurable, COMPLETE volume (16,910 trades, 172 pages), 25
 * hourly candles, Route 2 current read, creator complete, census
 * complete, owner scan complete (1 in-scope pool), transfer trace
 * complete, UNKNOWN risk facts (liquidity lock, deployer share,
 * originality), UNKNOWN claim-02, completion unknown. Variants
 * are derived by copying and changing the relevant fields, so the
 * tests prove the derivation is report-driven, not hardcoded to
 * JOB. Expected counts are asserted exactly: seeded-like 14,
 * fresh-like 12.
 */

import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { collectUnknowns } from "./unknowns.ts";

const MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump";
const MEASURED_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8";

function pools(n) {
  return Array.from({ length: n }, (_, i) => ({
    address: i === 0 ? MEASURED_POOL : `Pool${String(i).padStart(2, "0")}xxxxxxxxxxxxxxxxxxxxxxxxxxxx`,
    measurable_candidate: i === 0,
  }));
}

function seededLike() {
  return {
    report: {
      mint: MINT,
      generated_at_utc: "2026-12-03T11:06:37Z",
      verdict: "Checks run as described below; no risk conclusion is drawn.",
      verdict_reason: "",
      verdict_rule: "",
      sections: [],
      identity: {
        mint: MINT,
        name: "DogWifJob",
        symbol: "JOB",
        decimals: 6,
        confidence: "MEDIUM",
        pools: pools(17),
        launchpad_hint: null,
        launchpad_note: null,
        token_lookup_error: null,
        pools_error: null,
        pools_complete: true,
      },
      market: [
        {
          pool: MEASURED_POOL,
          token_mint: MINT,
          from_iso: "2026-10-27T19:13:28Z",
          to_iso: "2026-10-28T19:13:28Z",
          trade_count: 999,
          volume_usd: "53796.66",
          volume_complete: false,
          volume_data_quality: null,
          pages_fetched: 10,
          current_price_usd: null,
          current_fdv_usd: null,
          current_reserve_in_usd: null,
          current_as_of: null,
          ohlcv_status:
            "OHLCV not available in this check: hourly pool OHLCV is verified to work for Raydium pools only and returns empty for PumpSwap pools.",
          ohlcv_candles: null,
          ohlcv_hours_expected: null,
          ohlcv_candles_received: null,
          ohlcv_candle_volume_usd: null,
          ohlcv_error: null,
          ohlcv_source: null,
          ohlcv_first_candle_partial: null,
          ohlcv_last_candle_overlaps_window_end: null,
          reserve_warning: null,
          error: null,
          skipped_missing_volume: null,
        },
      ],
      liquidity_observations: [
        {
          pool: MEASURED_POOL,
          token_mint: MINT,
          horizon_iso: "2026-10-28T19:13:28Z",
          boundary_tx_hash: "52uZBtUyRxXG1B6u9S6i7YhmW1qHZuNFtpLsbSscMjYsrK2Wq796m9Wa2bW2bFL3nCA9iug2RA4cBV8iuM1aLYp",
          boundary_liquidity_usd: "131859.82",
          side_gap_pct: null,
          data_quality: null,
          classification: "EXACT",
          classification_reasons: [],
          classification_version: "2026-12-03.3",
          limitation: "Boundary-trade balance: liquidity seconds before T.",
          walk_complete: true,
          deposit_detection_verified: true,
          boundary_verified_onchain_last: true,
          lp_event_count: 0,
          unknown_event_count: 0,
          error: null,
          evidence_refs: [],
          current_liquidity: null,
        },
      ],
      errors: [],
      evidence_entries: [
        {
          filename: "boundary-trade.json",
          sha256: "0".repeat(64),
          label: "boundary-trade-HAUVBmNt-52uZBtUy",
          timestamp_utc: "2026-12-03T11:06:35Z",
        },
      ],
      findings: undefined,
      risk_facts: undefined,
      creator: undefined,
      solana_mint: undefined,
      largest_accounts: undefined,
      holder_census: undefined,
      owner_scan: undefined,
      transfer_trace: undefined,
    },
    classification: undefined,
  };
}

function freshLike() {
  const inv = seededLike();
  const report = inv.report;
  report.generated_at_utc = "2026-12-09T06:35:39Z";
  report.identity.pools = pools(26);
  report.market[0].trade_count = 16910;
  report.market[0].volume_usd = "903181.48";
  report.market[0].volume_complete = true;
  report.market[0].pages_fetched = 172;
  report.market[0].ohlcv_status =
    "OHLCV available: 25 hourly candles from GeckoTerminal.";
  report.market[0].ohlcv_candles_received = 25;
  report.liquidity_observations[0].current_liquidity = {
    pool: MEASURED_POOL,
    classification: "OBSERVED",
    sol_vault: "DdMN1AS238XbjwWwX32AymdVtPwMRR9ELCtkRbj5N39D",
    token_vault: "58wMRxQsqXFpvDNw7sFru43U8StJD4P5jHh8d18AR7Ww",
    sol_amount: 1722485862742,
    sol_decimals: 9,
    sol_ui_amount: "1722.48",
    token_amount: 29302656807740,
    token_decimals: 6,
    token_ui_amount: "29302656.8",
    token_symbol: "JOB",
    sol_price_usd: "59.59",
    token_price_usd: "0.0035",
    sol_usd: "102626.31",
    token_usd: "103956.43",
    liquidity_usd: "206582.74",
    unpriced_reason: null,
    sol_slot: 479297262,
    token_slot: 479297263,
    observed_at_utc: "2026-12-09T06:35:00Z",
  };
  report.findings = [
    {
      label: "VERIFIED",
      subject: "token identity (mint)",
      text: "the mint address is the token's identity.",
      evidence_refs: [],
      limitation: "name/symbol matching is not identity proof.",
    },
    {
      label: "UNKNOWN",
      subject: "whether this mint is the original token or a copycat",
      text: "confidence MEDIUM; originality cannot be verified from the available evidence.",
      evidence_refs: [],
      limitation: null,
    },
  ];
  report.risk_facts = [
    {
      id: "liquidity_lock",
      subject: "Liquidity lock status",
      classification: "UNKNOWN",
      value: "UNKNOWN",
      address: null,
      evidence: "None — no liquidity-lock check runs in this check.",
      observed_at_utc: "2026-12-09T06:35:39Z",
      means:
        "Nothing is established about whether the measured pool's LP tokens are burned or locked.",
      does_not_establish: "Whether the liquidity is locked.",
    },
    {
      id: "deployer_share",
      subject: "Deployer share",
      classification: "UNKNOWN",
      value: "UNKNOWN",
      address: null,
      evidence:
        "Creator wallet identified; no multi-wallet attribution source is wired into this check.",
      observed_at_utc: "2026-12-09T06:35:39Z",
      means:
        "Nothing is established about the deployer's total share of supply.",
      does_not_establish: "The deployer's total share.",
    },
    {
      id: "originality",
      subject: "Originality (original token or copycat)",
      classification: "UNKNOWN",
      value: "UNKNOWN",
      address: null,
      evidence: "Identity finding in §6 (confidence capped at MEDIUM).",
      observed_at_utc: "2026-12-09T06:35:39Z",
      means:
        "The facts in this section do not establish whether this mint is the original token or a copycat.",
      does_not_establish: "Originality.",
    },
  ];
  report.creator = {
    status: "complete",
    mint: MINT,
    creator: "BjRpXg6AFH2MKF6GH8iT7aTSC21UNuaJhEtCc96FeHuo",
    creation_signature: "5xK9aBcDeFgHiJkLmNoPqRsTuVwXyZ1234567890abcdef",
    creation_slot: 462590452,
    creation_block_time: "2026-10-27T19:13:28Z",
    pages_walked: 1059,
    observed_at_utc: "2026-12-09T06:34:33Z",
  };
  report.solana_mint = {
    supply: 974087362501499,
    decimals: 6,
    is_initialized: true,
    mint_authority: null,
    freeze_authority: null,
    account_owner: "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb",
  };
  report.largest_accounts = {
    accounts: Array.from({ length: 20 }, (_, i) => ({
      address: `Largest${i}xxxxxxxxxxxxxxxxxxxxxxxxxxxx`,
      amount_raw: 1000 + i,
    })),
  };
  report.holder_census = {
    status: "complete",
    holder_count: 2823,
  };
  report.owner_scan = {
    status: "complete",
    pools: [{ address: MEASURED_POOL, in_provider_lists: true }],
    pool_count: 1,
    on_chain_only_count: 0,
    provider_lists_complete: true,
    owners_scanned: 10082,
    observed_at_utc: "2026-12-08T11:28:53Z",
    coverage:
      "Owner-scan coverage: this scan identifies pools owned by Raydium AMM V4 and PumpSwap only.",
  };
  report.transfer_trace = {
    status: "complete",
    transfer_count: 26,
    wallets_traced: 2,
    signatures_walked: 1059,
    observed_at_utc: "2026-12-09T06:35:00Z",
  };
  inv.classification = {
    mint: MINT,
    generated_at_utc: "2026-12-09T06:35:39Z",
    verdict: null,
    completion: {
      status: "unknown",
      reason:
        "This report does not say whether every check finished, so Tailproof does not claim it did.",
    },
    claims: [
      {
        id: "claim-02-whether-this-mint-is-the-original-token-or-a-copycat",
        subject: "whether this mint is the original token or a copycat",
        classification: "UNKNOWN",
        text: "confidence MEDIUM; originality cannot be verified.",
        evidence_refs: [],
        evidence_status: null,
        inference_basis: null,
        observed_at: "2026-12-09T06:35:39Z",
        limitation: null,
      },
    ],
    coverage: [],
    conflicts: [],
    unknowns: [],
    action_trace: [],
    attribution: {},
    violations: [],
  };
  return inv;
}

const SEEDED_IDS = [
  "originality",
  "identified-only-pools",
  "current-liquidity",
  "trading-beyond-cap",
  "price-series",
  "holder-distribution",
  "mint-facts",
  "wallet-relationships",
  "buy-sell-split",
  "individual-trades",
  "holder-seniority",
  "migration-relationship",
  "safe-or-risky",
  "completion",
];

const FRESH_IDS = [
  "originality",
  "risk-fact-liquidity_lock",
  "risk-fact-deployer_share",
  "identified-only-pools",
  "pool-set-conflict",
  "wallet-relationships",
  "buy-sell-split",
  "individual-trades",
  "holder-seniority",
  "migration-relationship",
  "safe-or-risky",
  "completion",
];

const KNOWN_ANCHORS = new Set([
  "#overview-section",
  "#liquidity",
  "#holders",
  "#trading",
  "#relationships",
  "#evidence",
  "#risk-facts",
]);

function assertWellFormed(items) {
  for (const item of items) {
    assert.equal(typeof item.id, "string");
    assert.ok(item.id.length > 0, "id present");
    assert.ok(item.title.length > 0, `${item.id}: title`);
    assert.ok(item.reason.length > 0, `${item.id}: reason`);
    assert.ok(item.attempt.length > 0, `${item.id}: attempt`);
    assert.ok(item.source.length > 0, `${item.id}: source`);
    assert.ok(
      KNOWN_ANCHORS.has(item.href),
      `${item.id}: href ${item.href} is a real report anchor`,
    );
    assert.ok(
      !/safe to buy|scam|recommend/i.test(item.reason),
      `${item.id}: no verdict language in reason (the honest "no numeric score" sentence is allowed)`,
    );
  }
  const ids = items.map((i) => i.id);
  assert.equal(new Set(ids).size, ids.length, "no duplicate ids");
}

describe("collectUnknowns", () => {
  it("seeded-like JOB record: 14 unknowns, exact ids in order", () => {
    const items = collectUnknowns(seededLike());
    assert.deepEqual(
      items.map((i) => i.id),
      SEEDED_IDS,
    );
    assertWellFormed(items);
  });

  it("fresh-like JOB record: 12 unknowns, exact ids in order", () => {
    const items = collectUnknowns(freshLike());
    assert.deepEqual(
      items.map((i) => i.id),
      FRESH_IDS,
    );
    assertWellFormed(items);
  });

  it("originality is counted once despite four sources stating it", () => {
    const items = collectUnknowns(freshLike());
    const originality = items.filter((i) => i.id === "originality");
    assert.equal(originality.length, 1);
    assert.ok(
      originality[0].reason.includes("LaunchLab lineage is UNKNOWN"),
      "lineage folds into the originality item, not a separate count",
    );
  });

  it("identified-only count follows the record, not a constant", () => {
    const seeded = collectUnknowns(seededLike());
    const fresh = collectUnknowns(freshLike());
    const byId = (items, id) => items.find((i) => i.id === id);
    assert.ok(
      byId(seeded, "identified-only-pools").reason.includes("16 pools"),
      "seeded: 16 of 17 identified-only",
    );
    assert.ok(
      byId(fresh, "identified-only-pools").reason.includes("25 pools"),
      "fresh: 25 of 26 identified-only",
    );
  });

  it("pool-set conflict appears only when the scan disagrees", () => {
    const fresh = collectUnknowns(freshLike());
    assert.ok(
      fresh.some((i) => i.id === "pool-set-conflict"),
      "fresh: 26 discovered vs 1 on-chain",
    );
    const seeded = collectUnknowns(seededLike());
    assert.ok(
      !seeded.some((i) => i.id === "pool-set-conflict"),
      "seeded: no owner scan, no conflict to state",
    );
    const reconciled = freshLike();
    reconciled.report.owner_scan.pool_count = 26;
    assert.ok(
      !collectUnknowns(reconciled).some(
        (i) => i.id === "pool-set-conflict",
      ),
      "counts agree: no conflict item",
    );
  });

  it("current liquidity follows the Route 2 read, not the §B prose", () => {
    assert.ok(
      collectUnknowns(seededLike()).some(
        (i) => i.id === "current-liquidity",
      ),
      "seeded: no current read",
    );
    assert.ok(
      !collectUnknowns(freshLike()).some(
        (i) => i.id === "current-liquidity",
      ),
      "fresh: Route 2 read stored",
    );
  });

  it("capped volume adds the beyond-cap item; complete volume does not", () => {
    assert.ok(
      collectUnknowns(seededLike()).some(
        (i) => i.id === "trading-beyond-cap",
      ),
    );
    assert.ok(
      !collectUnknowns(freshLike()).some(
        (i) => i.id === "trading-beyond-cap",
      ),
    );
  });

  it("UNRESOLVED identity adds the token-identity item", () => {
    const inv = seededLike();
    inv.report.identity.confidence = "UNRESOLVED";
    const items = collectUnknowns(inv);
    assert.ok(items.some((i) => i.id === "token-identity"));
    assert.equal(items.length, SEEDED_IDS.length + 1);
  });

  it("an errored liquidity observation adds one item per pool", () => {
    const inv = seededLike();
    inv.report.liquidity_observations.push({
      pool: "Pool02xxxxxxxxxxxxxxxxxxxxxxxxxxxx",
      error: "RPC timeout",
      classification: null,
      boundary_liquidity_usd: null,
      current_liquidity: null,
    });
    const items = collectUnknowns(inv);
    const err = items.find((i) => i.id.startsWith("liquidity-error-"));
    assert.ok(err, "errored observation listed");
    assert.ok(err.reason.includes("RPC timeout"), "error text carried");
  });

  it("no market summary adds the trading-activity item", () => {
    const inv = seededLike();
    inv.report.market = [];
    const items = collectUnknowns(inv);
    assert.ok(items.some((i) => i.id === "trading-activity"));
    assert.ok(
      !items.some((i) => i.id === "buy-sell-split"),
      "no market: no buy/sell or individual-trade items either",
    );
  });

  it("established completion is not an unknown", () => {
    const inv = freshLike();
    inv.classification.completion = { status: "complete", reason: "" };
    const items = collectUnknowns(inv);
    assert.ok(!items.some((i) => i.id === "completion"));
    assert.equal(items.length, FRESH_IDS.length - 1);
  });

  it("attested migration link removes the migration-relationship item", () => {
    const inv = freshLike();
    inv.report.identity.launchpad_note =
      "LaunchLab: Not applicable — launched on Pump.fun.";
    inv.report.identity.migration_links = [
      {
        source_pool: "GxTmE6dZZt79NF1G67ra7dNVbHi8QhaxCftWa3kvccYJ",
        destination_pool: MEASURED_POOL,
        slot: 462184814,
        signature: "4M31S4Bbe2z3WavmY1RTiYyPXRmAxN4UJZYH4UYj5MHeSELWVtHLkfRzTCeNaqxBY6kgEGTmLnrALGgfrSwFGMLw",
        evidence_ref: "creation transaction",
      },
    ];
    const items = collectUnknowns(inv);
    assert.ok(!items.some((i) => i.id === "migration-relationship"));
    assert.equal(items.length, FRESH_IDS.length - 1);
    const originality = items.find((i) => i.id === "originality");
    assert.ok(
      originality.reason.includes(
        "LaunchLab lineage is not applicable — launched on Pump.fun.",
      ),
    );
  });

  it("frozen-record shape: pump.fun pool makes the lineage not applicable", () => {
    const inv = seededLike();
    // Seeded JSON keeps the legacy UNKNOWN note and no link; the
    // pools list itself shows the pump.fun bonding curve.
    inv.report.identity.pools[1] = {
      ...inv.report.identity.pools[1],
      dex: "pump-fun",
      is_base_side: true,
    };
    const items = collectUnknowns(inv);
    const originality = items.find((i) => i.id === "originality");
    assert.ok(
      originality.reason.includes(
        "LaunchLab lineage is not applicable — launched on Pump.fun.",
      ),
      "lineage follows the pools evidence, not the stale note",
    );
    assert.ok(
      items.some((i) => i.id === "migration-relationship"),
      "no attested link: the migration relationship stays unknown",
    );
  });

  it("no report: empty list", () => {
    assert.deepEqual(collectUnknowns({ report: null }), []);
  });
});
