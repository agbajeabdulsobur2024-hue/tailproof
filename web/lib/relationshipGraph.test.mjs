/**
 * Unit tests for the relationship graph derivation
 * (web/lib/relationshipGraph.ts — readability programme, Phase 2, R2)
 * and a render smoke test for the two R2 components.
 *
 * Run: node --test web/lib/relationshipGraph.test.mjs
 *
 * The derivation itself is plain TypeScript, imported directly
 * (Node 24 type stripping). The components are `.tsx`, so the
 * render tests transpile them with the repo's own TypeScript
 * (already a devDependency), rewriting `@/` imports to paths
 * Node can resolve — the same pattern as
 * web/lib/investigationMap.test.mjs. Transpiled files and stubs
 * are deleted afterwards; they are never committed.
 *
 * The fixture is the seeded JOB record
 * (evidence/judge/job-fixture-aa440eb7-2026-12-03.json — the retired
 * seeded fixture, kept in the judge evidence store):
 * $131,859.82 EXACT in PumpSwap HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8,
 * horizon 2026-10-28T19:13:28Z; first-24h volume $53,796.66 PARTIAL
 * lower bound (999 trades, 10 pages); 17 pools, 1 measured; identity
 * MEDIUM resolver-only; mint
 * 9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump.
 *
 * The "fresh-like" variant grafts fields copied VERBATIM from the
 * real fresh JOB record aedc562242ae468c94a22eb3a7025667 (generated
 * 2026-12-10T14:00:13Z, read live from the public API — a stored
 * record, zero CoinGecko spend): creator, transfer trace,
 * largest accounts, holder census, owner scan, exit simulation,
 * risk facts, disagreements, findings, pool creations, candidate
 * discovery, originality, and the complete market row. The pools
 * stay the seeded 17 (the variant tests the wallet / activity /
 * originality branches, not the 27-pool count — the full fresh
 * record's 27 pools, 26 transfers and 100-owner census were
 * exercised in a probe against the live stored record). Two
 * branch fixtures are synthetic and marked as such (an
 * unestablished transfer counterparty; a failed exit
 * simulation) — they prove the unresolved paths, not a finding.
 */
import { describe, it, after } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, writeFileSync, rmSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import ts from "typescript";
import {
  BUBBLE_MAX_DIAMETER_PX,
  BUBBLE_MIN_DIAMETER_PX,
  BUBBLE_NEUTRAL_DIAMETER_PX,
  bubbleAtMinimumSize,
  bubbleClusterHint,
  bubbleDetail,
  bubbleInnerText,
  bubbleVenueChipLabel,
  bubbleVenueSummaries,
  bubbleDiameterPx,
  bubbleEmphasis,
  deriveBubbleClusters,
  deriveHubGroups,
  deriveRelationshipGraph,
  deriveReportTimeline,
  deriveCrossInvestigationTimeline,
  layoutBubbleCluster,
  layoutRelationshipGraph,
  wrapNodeLabel,
  relationshipColumn,
} from "./relationshipGraph.ts";

const here = dirname(fileURLToPath(import.meta.url));
const GRAPH_COMPONENT = join(here, "..", "components", "RelationshipGraph.tsx");
const TIMELINE_COMPONENT = join(
  here,
  "..",
  "components",
  "CrossInvestigationTimeline.tsx",
);
const TRANSPILED_GRAPH = join(here, ".relationship-graph.transpiled.mjs");
const TRANSPILED_TIMELINE = join(here, ".cross-timeline.transpiled.mjs");
const STUB = join(here, ".relationship-graph-telemetry-stub.mjs");
const LINK_STUB = join(here, ".relationship-graph-link-stub.mjs");

after(() => {
  rmSync(TRANSPILED_GRAPH, { force: true });
  rmSync(TRANSPILED_TIMELINE, { force: true });
  rmSync(STUB, { force: true });
  rmSync(LINK_STUB, { force: true });
});

function jobReport() {
  // The seeded JOB record lives in the retired fixture
  // (evidence/judge/job-fixture-aa440eb7-2026-12-03.json).
  // web/lib/job-fixture.json is the CURRENT demo record
  // (7d9b7560, R3 pointer swap) and must NOT be used here:
  // these tests pin the seeded record's graph.
  const fixture = JSON.parse(
    readFileSync(
      join(here, "..", "..", "evidence", "judge", "job-fixture-aa440eb7-2026-12-03.json"),
      "utf8",
    ),
  );
  return structuredClone(fixture.report);
}

const CREATOR = "BjRpXg6AFH2MKF6GH8iT7aTSC21UNuaJhEtCc96FeHuo";
const SIGNER = "2q8oHP1aLA7ss9wS9VJLkc4s2D8soReb7gG8KvLMXEBz";
const MEASURED_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8";
const BONDING_CURVE = "GxTmE6dZZt79NF1G67ra7dNVbHi8QhaxCftWa3kvccYJ";
const CREATION_SIG =
  "eijpZFAXyeMJvgVoJGBv8x3jcb9h2gRAeZRmPb4CcLiFgN5nsfFNaEeNqedLkXAKmFwAJrHXf9snN8NBFmqCQY7";
const MIGRATION_SIG =
  "4M31S4Bbe2z3WavmY1RTiYyPXRmAxN4UJZYH4UYj5MHeSELWVtHLkfRzTCeNaqxBY6kgEGTmLnrALGgfrSwFGMLw";
const BOUNDARY_TX =
  "52uZBtUyRxXG1B6u9S6i7YhmW1qHZuNFtpLsbSscMjYsrK2Wq796m9Wa2bW2bFL3nCA9iug2RA4cBV8iuM1aLYp";

/** Fresh-like variant: seeded pools + the real fresh record's
 *  relationship fields (see the header). */
function freshLikeReport() {
  const report = jobReport();
  report.generated_at_utc = "2026-12-10T14:00:13Z";
  report.liquidity_observations = [
    {
      pool: MEASURED_POOL,
      token_mint: report.mint,
      horizon_iso: "2026-10-28T19:13:28Z",
      boundary_tx_hash: BOUNDARY_TX,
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
        `boundary tx ${BOUNDARY_TX}`,
        `pool ${MEASURED_POOL}`,
      ],
      boundary_slot: 462590452,
      boundary_block_time: 1793214808,
      sol_vault: "DdMN1AS238XbjwWwX32AymdVtPwMRR9ELCtkRbj5N39D",
      token_vault: "58wMRxQsqXFpvDNw7sFru43U8StJD4P5jHh8d18AR7Ww",
      current_liquidity: {
        pool: MEASURED_POOL,
        classification: "OBSERVED",
        sol_vault: "DdMN1AS238XbjwWwX32AymdVtPwMRR9ELCtkRbj5N39D",
        token_vault: "58wMRxQsqXFpvDNw7sFru43U8StJD4P5jHh8d18AR7Ww",
        liquidity_usd: "207821.6543978188190770813574",
        observed_at_utc: "2026-12-10T14:00:11Z",
      },
    },
  ];
  report.market = [
    {
      pool: MEASURED_POOL,
      token_mint: report.mint,
      from_iso: "2026-10-27T19:13",
      to_iso: "2026-10-28T19:13:28Z",
      trade_count: 16910,
      volume_usd: "903181.4792070998999720388575",
      volume_complete: true,
      volume_data_quality: "ok",
      pages_fetched: 172,
      current_price_usd: "0.0033060001826952890891673825114347793975971740783314220894374656",
      current_fdv_usd: "3194119.16480644",
      current_reserve_in_usd: "207021.8195",
      current_as_of: "CURRENT (pool state at check time, not history)",
      ohlcv_status: "OHLCV available: 25 hourly candles from GeckoTerminal",
      reserve_warning: null,
      error: null,
      skipped_missing_volume: 0,
    },
  ];
  report.creator = {
    status: "complete",
    mint: report.mint,
    creator: CREATOR,
    creation_signature: CREATION_SIG,
    creation_slot: 462184814,
    creation_block_time: "2026-10-27T19:13:28Z",
    token_name: "DogWifJob",
    token_symbol: "JOB",
    confirmations: ["fee_payer_and_signer", "creator_argument", "first_purchase"],
    walk_complete: true,
    observed_at_utc: "2026-12-10T13:58:57Z",
    error: null,
    holding: {
      source: "largest_accounts",
      balance_raw: 10159706835745,
      token_account: "3wsX8xVfii8jSduCpGsvjcEb6WZ1PShKneSycV2VcUt2",
      observed_at_utc: "2026-12-10T13:58:57Z",
    },
  };
  report.transfer_trace = {
    status: "complete",
    mint: report.mint,
    observed_at_utc: "2026-12-10T13:59:17Z",
    targets: [
      {
        wallet: CREATOR,
        role: "creator",
        status: "complete",
        transfers_found: 2,
        window_complete: true,
      },
      {
        wallet: SIGNER,
        role: "creation_transaction_signer",
        status: "complete",
        transfers_found: 24,
        window_complete: true,
      },
    ],
    transfers: [
      // Verbatim from the fresh record aedc5622 (transfer 1 of 26).
      {
        signature:
          "3bhtv98GfMPJqdCiFuwHZ68LBLfqBseqR9QxxUn6X4zgxm3Ce1aUgsebu8xUQBCn7L1qTpN43LFzUuzBMBsy9ZzZ",
        instruction_index: "6.1",
        instruction_type: "transferChecked",
        amount_raw: 60648069933,
        source_token_account: "58wMRxQsqXFpvDNw7sFru43U8StJD4P5jHh8d18AR7Ww",
        source_owner: MEASURED_POOL,
        source_owner_established: true,
        destination_token_account: "3wsX8xVfii8jSduCpGsvjcEb6WZ1PShKneSycV2VcUt2",
        destination_owner: CREATOR,
        destination_owner_established: true,
        traced: { [CREATOR]: "in" },
      },
      // Verbatim from the fresh record aedc5622 (transfer 2 of 26).
      {
        signature:
          "AyfXAsNNfmgoTABaZi2t7wDu7roymFdVSWQoSuJuA3iyFzmuKYMnoi831YFrZRWnDfCTcfWbi83ECEtd18bjEYX",
        instruction_index: "5.0",
        instruction_type: "transferChecked",
        amount_raw: 3638762574600,
        source_token_account: "2Ndgr9sNMQkWCLqhxaXGz534PzKNxMHfAXgL9dNeJsgx",
        source_owner: SIGNER,
        source_owner_established: true,
        destination_token_account: "58wMRxQsqXFpvDNw7sFru43U8StJD4P5jHh8d18AR7Ww",
        destination_owner: MEASURED_POOL,
        destination_owner_established: true,
        traced: { [SIGNER]: "out" },
      },
      // Synthetic branch fixture (marked): one transfer whose
      // counterparty owner was NOT established — proves the
      // unresolved path, not a finding.
      {
        signature: "SyntheticUnestablished11111111111111111111111111",
        instruction_index: "0",
        instruction_type: "transfer",
        amount_raw: 1,
        source_token_account: "SignerTokenAccount11111111111111111111",
        source_owner: SIGNER,
        source_owner_established: true,
        destination_token_account: "UnknownTokenAccount1111111111111111111",
        destination_owner: null,
        destination_owner_established: false,
        traced: { [SIGNER]: "out" },
      },
    ],
    transfer_count: 26,
    wallets_traced: 2,
    creation_signature: CREATION_SIG,
    derivation:
      "trace targets derived from the creation transaction: the creator wallet plus 1 other signer(s) of the creation transaction",
    error: null,
  };
  report.largest_accounts = {
    observed_at_utc: "2026-12-10T13:58:57Z",
    source: "Solana RPC `getTokenLargestAccounts`",
    accounts_returned: 20,
    total_share_of_supply_pct: 15.0143,
    supply_known: true,
    accounts: [
      {
        address: "58wMRxQsqXFpvDNw7sFru43U8StJD4P5jHh8d18AR7Ww",
        amount_raw: 31363999496220,
        share_of_supply_pct: 3.2212,
        is_pool_vault: true,
        vault_label: `pool vault of the measured pool \`${MEASURED_POOL}\``,
      },
      {
        address: "3wsX8xVfii8jSduCpGsvjcEb6WZ1PShKneSycV2VcUt2",
        amount_raw: 10159706835745,
        share_of_supply_pct: 1.043,
        is_pool_vault: false,
        vault_label: null,
      },
    ],
  };
  report.holder_census = {
    status: "complete",
    mint: report.mint,
    observed_at_utc: "2026-12-10T13:59:17Z",
    source: "Helius DAS `getTokenAccounts`",
    holder_count: 2858,
    account_count: 10441,
    top_10_share_pct: 10.2467,
    distribution: [
      {
        owner: MEASURED_POOL,
        amount_raw: 31363999496220,
        share_of_supply_pct: 3.2193,
        is_pool_vault: true,
        vault_label: `pool vault of the measured pool \`${MEASURED_POOL}\``,
      },
      {
        owner: CREATOR,
        amount_raw: 10159706835745,
        share_of_supply_pct: 1.043,
        is_pool_vault: false,
        vault_label: null,
      },
      {
        owner: "52xusPktoLA1HpgDYqoGfX2i8GG37",
        amount_raw: 1,
        share_of_supply_pct: 1.0123,
        is_pool_vault: false,
        vault_label: null,
      },
      {
        owner: "481TtQGmm2JuAXhNG3N7HC8Hd5pkJ",
        amount_raw: 1,
        share_of_supply_pct: 1.0095,
        is_pool_vault: false,
        vault_label: null,
      },
      {
        owner: "7hsrgfQ3ZjK17PraRJdpEyMqKdFpJ",
        amount_raw: 1,
        share_of_supply_pct: 0.8357,
        is_pool_vault: false,
        vault_label: null,
      },
      {
        owner: "GZz672TJTMDdX6VYwJb9i6TfxdEg2",
        amount_raw: 1,
        share_of_supply_pct: 0.7978,
        is_pool_vault: false,
        vault_label: null,
      },
    ],
    error: null,
  };
  report.owner_scan = {
    status: "complete",
    mint: report.mint,
    observed_at_utc: "2026-12-10T13:58:57Z",
    source: "Solana RPC",
    pools: [
      {
        address: MEASURED_POOL,
        dex: "pumpswap",
        lp_mint: "5dgT8286qy4nRPqKid6DFZuoD8zWbbwJUdnhxWWNend5",
        in_provider_lists: true,
        vault_balances_verified: true,
      },
    ],
    pool_count: 1,
    on_chain_only_count: 0,
    owners_scanned: 10431,
    error: null,
  };
  report.executability = {
    mint: report.mint,
    pool: MEASURED_POOL,
    status: "ok",
    classification: "OBSERVED",
    spot_price_usd: "0.0033060001826952890891673825114347793975971740783314220894374656",
    spot_source: "Jupiter",
    sol_price_usd: "60.320863698534614439812379643695291388965949888",
    decimals: 6,
    tiers: [
      {
        sell_usd: "500",
        token_amount_raw: "1",
        token_amount_ui: "1",
        out_amount_sol: "1",
        realised_usd: "500",
        slippage_pct: "0",
        jupiter_price_usd: "0.003306",
        gap_bps: "0",
        price_impact_pct: null,
        price_impact_raw: null,
        route_pool_addresses: [MEASURED_POOL],
        route_uses_measurable_pool: true,
        jupiter_swap_usd_value: "500",
        quoted_at_utc: "2026-12-10T14:00:13Z",
        endpoint: "Jupiter Swap API v1 quote",
      },
    ],
    failed_tiers: [],
    reason: null,
    evidence_refs: [],
  };
  report.risk_facts = [
    {
      id: "mint_authority",
      subject: "Mint authority",
      classification: "VERIFIED",
      value: "disabled (none)",
      evidence: "Solana RPC `getAccountInfo` (mint account)",
      observed_at_utc: "2026-12-10T14:00:13Z",
      means: "No one can mint new tokens.",
      does_not_establish: "It does not establish anything about the token's market.",
    },
    {
      id: "creator_holding",
      subject: "Creator current holding",
      classification: "OBSERVED",
      value: "10159706.835745 JOB in the creator's token account, 1.04% of supply, #2 largest account",
      address: CREATOR,
      evidence: "Solana RPC `getTokenLargestAccounts` for this mint",
      observed_at_utc: "2026-12-10T14:00:13Z",
      means: "The creator holds 1.04% of the supply in this wallet.",
      does_not_establish: "This is not the creator's total holding.",
    },
    {
      id: "liquidity_lock",
      subject: "Liquidity lock status",
      classification: "UNKNOWN",
      value: "UNKNOWN",
      evidence: "None — no liquidity-lock check runs in this check.",
      observed_at_utc: "2026-12-10T14:00:13Z",
      means: "Nothing is established about whether the measured pool's LP tokens are burned or locked.",
      does_not_establish: "Absence of a lock fact is not evidence of a lock, and not evidence that no lock exists.",
    },
  ];
  report.disagreements = [
    {
      pair_id: "token_decimals",
      subject: "Token decimals",
      outcome: "agree",
      classification: "VERIFIED",
      sources: [
        {
          source: "CoinGecko `get_token` (on-chain token endpoint)",
          measured: true,
          value: "6",
          value_text: "6",
          observed_at_utc: "2026-12-10T14:00:13Z",
        },
        {
          source: "Solana RPC `getAccountInfo` (mint account)",
          measured: true,
          value: "6",
          value_text: "6",
          observed_at_utc: "2026-12-10T14:00:13Z",
        },
      ],
      note: "",
    },
    {
      pair_id: "pool_coverage",
      subject: "Pool coverage",
      outcome: "one_side_unmeasured",
      classification: null,
      sources: [
        {
          source: "Market overview (identified pools)",
          measured: true,
          value: ["a", "b"],
          value_text: "17 pool(s)",
          observed_at_utc: "2026-12-10T14:00:13Z",
        },
        {
          source: "Liquidity observations (Route C measurements)",
          measured: true,
          value: [MEASURED_POOL],
          value_text: "1 pool(s)",
          observed_at_utc: "2026-12-10T14:00:13Z",
        },
      ],
      note: "1 of 17 identified pool(s) have a liquidity observation.",
    },
  ];
  report.findings = [
    {
      label: "VERIFIED",
      subject: `boundary liquidity for ${MEASURED_POOL}`,
      text: "Boundary liquidity $131,859.82 (EXACT).",
      evidence_refs: [`boundary tx ${BOUNDARY_TX}`],
      limitation: null,
    },
    {
      label: "UNKNOWN",
      subject: "whether this mint is the original token or a copycat",
      text: "Originality cannot be established from the checked candidates.",
      evidence_refs: [],
      limitation: "Candidate search incomplete.",
    },
  ];
  report.pool_creations = {
    status: "partial",
    pool_count: 9,
    attested_count: 6,
    observed_at_utc: "2026-12-10T13:58:57Z",
    pools: {
      [BONDING_CURVE]: {
        pool: BONDING_CURVE,
        dex: "pump-fun",
        status: "complete",
        creation_block_time: "2026-10-27T19:13:28Z",
        creation_slot: 462184814,
        creation_signature: CREATION_SIG,
        verification_method: "creator_record_bonding_curve",
        evidence:
          "the bonding-curve pool was created by the mint creation transaction itself",
        error: null,
        migration: {
          slot: 462184814,
          signature: MIGRATION_SIG,
          source_pool: BONDING_CURVE,
          destination_pool: MEASURED_POOL,
          evidence_ref: `creation transaction ${MIGRATION_SIG}`,
        },
        walk_complete: true,
      },
      [MEASURED_POOL]: {
        pool: MEASURED_POOL,
        dex: "pumpswap",
        status: "complete",
        creation_block_time: "2026-10-27T19:13:28Z",
        creation_slot: 462184814,
        creation_signature: MIGRATION_SIG,
        verification_method: "instruction_create_pool",
        evidence: "oldest transaction contains a PumpSwap create_pool instruction for this pool",
        error: null,
        migration: null,
        walk_complete: true,
      },
      "2G7kr5bUGm2o3s32HuXHW1W1rnTZFw4EgXDfMLii7wSM": {
        pool: "2G7kr5bUGm2o3s32HuXHW1W1rnTZFw4EgXDfMLii7wSM",
        dex: "manifest",
        status: "unattested",
        creation_block_time: null,
        creation_slot: null,
        creation_signature: null,
        verification_method: null,
        evidence: null,
        error:
          "Manifest market accounts are not program-derived addresses: all three JOB Manifest pools are on the ed25519 curve, so first appearance is not creation evidence.",
        migration: null,
        walk_complete: false,
      },
    },
  };
  report.candidate_discovery = {
    error:
      "candidate discovery incomplete: CoinGecko search incomplete: 30 page(s) fetched; the search hit the 30-page cap with a full last page; the candidate set is incomplete and no earlier-mint claim can be made from it; Jupiter name/symbol search returned 20 results — the 20-result default cap, so further matches may exist that Jupiter did not return",
    candidate_count: 65,
  };
  report.originality = {
    status: "complete",
    is_earliest: true,
    earliest_mint: report.mint,
    earlier_mint: null,
    candidate_count: 65,
    complete: true,
    error: null,
  };
  report.conclusion = {
    assessment: "Inconclusive",
    summary: "The evidence is insufficient.",
    stance: "insufficient information to make a reliable assessment",
    confidence: { level: "limited", basis: "coverage" },
    meaning: {
      established: [],
      not_established: [],
      why_caution: "Coverage is limited.",
    },
    reasons: [],
  };
  return report;
}

describe("deriveRelationshipGraph — seeded JOB record", () => {
  it("maps the token with MEDIUM identity as inferred, never verified", () => {
    const data = deriveRelationshipGraph(jobReport());
    const token = data.nodes.find((node) => node.id === "token");
    assert.ok(token);
    assert.equal(token.label, "DogWifJob");
    assert.equal(token.address, "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump");
    // MEDIUM is the resolver-only cap: inferred, not verified.
    assert.equal(token.confidence, "inferred");
    assert.match(token.confidenceReason, /Resolver-only/);
    assert.equal(data.token.confidence, "MEDIUM");
  });

  it("maps 1 measured pool, 5 unmeasured groups, 6 venues, 1 activity node", () => {
    const data = deriveRelationshipGraph(jobReport());
    assert.equal(data.nodes.length, 14);
    const pools = data.nodes.filter((node) => node.kind === "pool");
    assert.equal(pools.length, 1);
    assert.equal(pools[0].address, MEASURED_POOL);
    // Seeded record predates pool-creation attestation: the
    // measured pool is inferred, not verified.
    assert.equal(pools[0].confidence, "inferred");
    const groups = data.nodes.filter((node) => node.kind === "pool-group");
    assert.equal(groups.length, 5);
    assert.equal(
      groups.flatMap((group) => group.memberAddresses ?? []).length,
      16,
    );
    const pumpFun = groups.find((group) => group.id === "pool-group:pump-fun");
    assert.equal(pumpFun.memberAddresses.length, 9);
    assert.equal(
      data.nodes.filter((node) => node.kind === "venue").length,
      6,
    );
    assert.equal(
      data.nodes.filter((node) => node.kind === "activity").length,
      1,
    );
  });

  it("labels the measured edge verified with the boundary transaction as evidence", () => {
    const data = deriveRelationshipGraph(jobReport());
    const edge = data.edges.find(
      (item) => item.id === `edge:measured:${MEASURED_POOL}`,
    );
    assert.ok(edge);
    assert.equal(edge.label, "boundary liquidity measured");
    assert.equal(edge.confidence, "verified");
    assert.equal(edge.evidenceTx, BOUNDARY_TX);
    assert.equal(edge.evidenceAccount, MEASURED_POOL);
    assert.match(edge.reason, /EXACT/);
    assert.match(edge.detail, /2026-10-28T19:13:28Z/);
  });

  it("has one venue edge per (source, venue) — no duplicated lines", () => {
    const data = deriveRelationshipGraph(jobReport());
    // 13 edges: 1 measured + 5 unmeasured-group + 6 venue + 1 market.
    assert.equal(data.edges.length, 13);
    const venueEdges = data.edges.filter((edge) => edge.label === "listed on");
    assert.equal(venueEdges.length, 6);
    const keys = new Set(venueEdges.map((edge) => `${edge.from}→${edge.to}`));
    assert.equal(keys.size, venueEdges.length);
  });

  it("every edge endpoint is a real node and every edge carries a reason", () => {
    const data = deriveRelationshipGraph(jobReport());
    const ids = new Set(data.nodes.map((node) => node.id));
    for (const edge of data.edges) {
      assert.ok(ids.has(edge.from), `edge ${edge.id} from is a node`);
      assert.ok(ids.has(edge.to), `edge ${edge.id} to is a node`);
      assert.ok(edge.reason.length > 0, `edge ${edge.id} has a reason`);
      assert.ok(
        ["verified", "inferred", "unverified", "unresolved"].includes(
          edge.confidence,
        ),
      );
    }
  });

  it("shows the partial market window as inferred, never complete", () => {
    const data = deriveRelationshipGraph(jobReport());
    const market = data.nodes.find((node) => node.id === "activity:market");
    assert.ok(market);
    assert.equal(market.confidence, "inferred");
    assert.match(market.confidenceReason, /lower bound/);
    const edge = data.edges.find((item) => item.id === "edge:market");
    assert.equal(edge.confidence, "inferred");
    assert.equal(edge.detail, "999 trades");
  });

  it("lists unresolved items with reasons — creator and LP identities included", () => {
    const data = deriveRelationshipGraph(jobReport());
    assert.equal(data.unresolved.length, 7);
    const kinds = data.unresolved.map((item) => item.kind);
    assert.ok(kinds.includes("creator"));
    assert.ok(kinds.includes("liquidity-providers"));
    const creator = data.unresolved.find((item) => item.kind === "creator");
    assert.match(creator.reason, /No creator record/);
    const lp = data.unresolved.find(
      (item) => item.kind === "liquidity-providers",
    );
    assert.match(lp.reason, /no liquidity-provider identity data/);
  });

  it("carries no mockup placeholder figure, address or label", () => {
    const data = deriveRelationshipGraph(jobReport());
    const rendered = JSON.stringify(data);
    assert.ok(!rendered.includes("325,720.23"), "no invented volume");
    assert.ok(!rendered.includes("0x7f3e"), "no Ethereum-style address");
    assert.ok(!rendered.includes("Liquidity Providers"));
    assert.ok(!rendered.includes("Verified"));
    assert.ok(!rendered.includes("HIGH RISK"));
    assert.ok(!rendered.includes("safe"));
  });

  it("builds the single-report timeline from dated events only", () => {
    const timeline = deriveReportTimeline(jobReport());
    // 17 first-listed pools + horizon + market-window + generated.
    assert.equal(timeline.length, 20);
    const keys = timeline.map((event) => event.key);
    assert.ok(keys.includes("horizon"));
    assert.ok(keys.includes("market-window"));
    assert.ok(keys.includes("generated"));
    assert.ok(!keys.includes("token-created"));
    // No attestation on the seeded record: pools are "listed",
    // never "created".
    assert.ok(keys.every((key) => !key.startsWith("pool-created:")));
    assert.equal(timeline[0].iso, "2026-10-27T19:13:28Z");
    assert.equal(
      timeline[timeline.length - 1].iso,
      "2026-12-03T11:06:37Z",
    );
  });

  it("no measurement: no measured pool, no market node, no horizon event", () => {
    const report = jobReport();
    report.liquidity_observations = [];
    report.market = [];
    const data = deriveRelationshipGraph(report);
    assert.equal(
      data.nodes.filter((node) => node.kind === "pool").length,
      0,
    );
    assert.equal(
      data.nodes.filter((node) => node.kind === "activity").length,
      0,
    );
    assert.ok(
      !deriveReportTimeline(report).some(
        (event) => event.key === "horizon",
      ),
    );
  });
});

describe("deriveRelationshipGraph — fresh-like variant (real fresh-record fields)", () => {
  it("maps the creator as verified with confirmations and a holding edge", () => {
    const data = deriveRelationshipGraph(freshLikeReport());
    const creator = data.nodes.find(
      (node) => node.id === `wallet:${CREATOR}`,
    );
    assert.ok(creator);
    assert.equal(creator.confidence, "verified");
    assert.match(creator.confidenceReason, /fee_payer_and_signer/);
    const createdBy = data.edges.find(
      (edge) => edge.id === `edge:creator:${CREATOR}`,
    );
    assert.equal(createdBy.confidence, "verified");
    assert.equal(createdBy.evidenceTx, CREATION_SIG);
    assert.match(createdBy.detail, /2026-10-27T19:13:28Z/);
    const holding = data.edges.find(
      (edge) => edge.id === `edge:creator-holding:${CREATOR}`,
    );
    assert.ok(holding);
    assert.equal(holding.label, "holds");
    assert.equal(holding.detail, "1.043% of supply");
  });

  it("maps the bonding-curve migration as a verified edge with the migration transaction", () => {
    const data = deriveRelationshipGraph(freshLikeReport());
    const migration = data.edges.find(
      (edge) => edge.id === `edge:migration:${BONDING_CURVE}:${MEASURED_POOL}`,
    );
    assert.ok(migration);
    assert.equal(migration.label, "migrated to");
    assert.equal(migration.confidence, "verified");
    assert.equal(migration.evidenceTx, MIGRATION_SIG);
    // The measured pool is verified here: its creation is attested.
    const pool = data.nodes.find(
      (node) => node.id === `pool:${MEASURED_POOL}`,
    );
    assert.equal(pool.confidence, "verified");
    // And its venue edge is verified too.
    const venue = data.edges.find(
      (edge) => edge.id === `edge:venue:pool:${MEASURED_POOL}:pumpswap`,
    );
    assert.equal(venue.confidence, "verified");
  });

  it("maps the vault from the largest accounts onto the measured pool", () => {
    const data = deriveRelationshipGraph(freshLikeReport());
    const vault = data.nodes.find(
      (node) => node.id === "vault:58wMRxQsqXFpvDNw7sFru43U8StJD4P5jHh8d18AR7Ww",
    );
    assert.ok(vault);
    assert.equal(vault.confidence, "verified");
    assert.match(vault.label, /pool vault of the measured pool/);
    const edge = data.edges.find(
      (item) =>
        item.id ===
        "edge:vault:58wMRxQsqXFpvDNw7sFru43U8StJD4P5jHh8d18AR7Ww",
    );
    assert.equal(edge.from, `pool:${MEASURED_POOL}`);
    assert.equal(edge.label, "vault holds reserves");
  });

  it("maps observed transfers as transfers only, never as relationships", () => {
    const data = deriveRelationshipGraph(freshLikeReport());
    const transfers = data.edges.filter(
      (edge) => edge.label === "observed transfer",
    );
    // Pool → creator (1) and signer → pool (1). The synthetic
    // unestablished transfer draws no edge.
    assert.equal(transfers.length, 2);
    for (const edge of transfers) {
      assert.equal(edge.confidence, "verified");
      assert.match(
        edge.reason,
        /does not establish a relationship, common control, or coordination/,
      );
    }
    const signerToPool = transfers.find(
      (edge) => edge.from === `wallet:${SIGNER}`,
    );
    assert.equal(signerToPool.to, `pool:${MEASURED_POOL}`);
    const poolToCreator = transfers.find(
      (edge) => edge.to === `wallet:${CREATOR}`,
    );
    assert.equal(poolToCreator.from, `pool:${MEASURED_POOL}`);
    // The signer node itself is a verified traced wallet.
    const signer = data.nodes.find(
      (node) => node.id === `wallet:${SIGNER}`,
    );
    assert.equal(signer.confidence, "verified");
    assert.match(signer.label, /Creation-transaction signer/);
  });

  it("shows the unestablished counterparty as unresolved, with no edge", () => {
    const data = deriveRelationshipGraph(freshLikeReport());
    const item = data.unresolved.find(
      (entry) => entry.kind === "counterparty",
    );
    assert.ok(item);
    assert.match(item.reason, /owner was not established/);
    assert.ok(
      !JSON.stringify(data.edges).includes("UnknownTokenAccount"),
      "no edge to an unestablished counterparty",
    );
  });

  it("maps the pool's own census share as a pool edge, not a wallet", () => {
    const data = deriveRelationshipGraph(freshLikeReport());
    const edge = data.edges.find(
      (item) => item.id === `edge:pool-holds:${MEASURED_POOL}`,
    );
    assert.ok(edge);
    assert.equal(edge.from, `pool:${MEASURED_POOL}`);
    assert.equal(edge.detail, "3.2193% of supply at 2026-12-10T13:59:17Z");
    // Top holders are wallet nodes (creator excluded — it has
    // its own holding edge).
    const holders = data.nodes.filter((node) =>
      node.label.startsWith("Holder —"),
    );
    assert.equal(holders.length, 4);
    assert.ok(
      !holders.some((node) => node.address === CREATOR),
      "creator is not duplicated as a holder node",
    );
  });

  it("maps the complete market window and exit quotes as verified", () => {
    const data = deriveRelationshipGraph(freshLikeReport());
    const market = data.nodes.find((node) => node.id === "activity:market");
    assert.equal(market.confidence, "verified");
    const marketEdge = data.edges.find((item) => item.id === "edge:market");
    assert.equal(marketEdge.detail, "16,910 trades");
    const exit = data.nodes.find((node) => node.id === "activity:exit");
    assert.ok(exit);
    assert.match(exit.detail, /1 exit tier/);
    const exitEdge = data.edges.find((item) => item.id === "edge:exit");
    assert.equal(exitEdge.from, `pool:${MEASURED_POOL}`);
  });

  it("labels originality inferred with the incomplete-search caveat, and unresolved", () => {
    const data = deriveRelationshipGraph(freshLikeReport());
    const edge = data.edges.find(
      (item) => item.id === "edge:originality",
    );
    assert.ok(edge);
    assert.equal(edge.label, "earliest mint among candidates checked");
    assert.equal(edge.confidence, "inferred");
    assert.match(edge.reason, /page cap/);
    assert.match(edge.reason, /UNKNOWN/);
    const item = data.unresolved.find(
      (entry) => entry.kind === "originality",
    );
    assert.ok(item);
    assert.equal(item.subject, "Whether an earlier mint exists");
  });

  it("shows unattested Manifest pool creation as unresolved with the verbatim error", () => {
    const data = deriveRelationshipGraph(freshLikeReport());
    const item = data.unresolved.find(
      (entry) => entry.kind === "pool-creation",
    );
    assert.ok(item);
    assert.match(item.subject, /2G7kr5/);
    assert.match(item.reason, /not program-derived addresses/);
    // The manifest venue edge is unresolved for the same reason.
    const venue = data.edges.find(
      (edge) => edge.id === "edge:venue:pool-group:manifest:manifest",
    );
    assert.equal(venue.confidence, "unresolved");
  });

  it("passes risk facts and disagreements through with their own classifications", () => {
    const data = deriveRelationshipGraph(freshLikeReport());
    assert.equal(data.riskFacts.length, 3);
    assert.deepEqual(
      data.riskFacts.map((fact) => fact.classification),
      ["VERIFIED", "OBSERVED", "UNKNOWN"],
    );
    assert.equal(data.disagreements.length, 2);
    assert.deepEqual(
      data.disagreements.map((record) => record.outcome),
      ["agree", "one_side_unmeasured"],
    );
  });

  it("builds the timeline with attested creations, census and generation", () => {
    const timeline = deriveReportTimeline(freshLikeReport());
    const created = timeline.find((event) => event.key === "token-created");
    assert.equal(created.iso, "2026-10-27T19:13:28Z");
    const poolCreated = timeline.filter((event) =>
      event.key.startsWith("pool-created:"),
    );
    assert.equal(poolCreated.length, 2);
    const census = timeline.find((event) => event.key === "census");
    assert.match(census.detail, /2,858 holders/);
    assert.equal(timeline[timeline.length - 1].key, "generated");
  });

  it("incomplete creator: no 'created by' edge, unresolved with the status", () => {
    const report = freshLikeReport();
    report.creator = { status: "incomplete", mint: report.mint };
    const data = deriveRelationshipGraph(report);
    // No creator node: the wallet may still appear as a census
    // holder (its holding is observed), but never as the creator.
    assert.equal(
      data.nodes.filter((node) => node.label.startsWith("Creator —")).length,
      0,
    );
    assert.equal(
      data.edges.filter((edge) => edge.label === "created by").length,
      0,
    );
    const item = data.unresolved.find((entry) => entry.kind === "creator");
    assert.match(item.reason, /incomplete/);
  });

  it("failed exit simulation: no exit node, unresolved with the reason", () => {
    const report = freshLikeReport();
    report.executability = {
      mint: report.mint,
      pool: MEASURED_POOL,
      status: "unknown",
      classification: "UNKNOWN",
      tiers: [],
      failed_tiers: [{ sell_usd: "500", reason: "Synthetic branch fixture: quote failed" }],
      reason: "Synthetic branch fixture: quote failed",
      evidence_refs: [],
    };
    const data = deriveRelationshipGraph(report);
    assert.equal(
      data.nodes.filter((node) => node.id === "activity:exit").length,
      0,
    );
    const item = data.unresolved.find((entry) => entry.kind === "exit");
    assert.match(item.reason, /quote failed/);
  });
});

/* ------------------------------------------------------------------ */
/* Hub-and-spoke grouping — map redesign (Dec 2026).                 */
/*                                                                     */
/* The four groups are a grouping of the derivation, not a second    */
/* derivation: every item is an existing graph node (or a §10 risk   */
/* fact, or the always-present LP-identities statement), every       */
/* figure is the derivation's own figure, and the statuses follow    */
/* the documented evidence rules in deriveHubGroups. These tests    */
/* pin the grouping on both fixtures: four groups in mockup order,  */
/* venues inside the pools expansion, the liquidity node resolved    */
/* as evidence (never "Liquidity Providers"), identity and           */
/* provenance on the token centre, and the served conclusion         */
/* carried on the centre.                                            */
/* ------------------------------------------------------------------ */

describe("deriveHubGroups — hub-and-spoke redesign", () => {
  function hubOf(report) {
    const data = deriveRelationshipGraph(report);
    return deriveHubGroups(data, report.conclusion ?? null);
  }

  it("returns the four groups in mockup order on both records", () => {
    for (const report of [jobReport(), freshLikeReport()]) {
      const hub = hubOf(report);
      assert.deepEqual(
        hub.groups.map((group) => group.id),
        ["pools", "liquidity", "market", "wallets"],
      );
      assert.deepEqual(
        hub.groups.map((group) => group.label),
        [
          "DEX Pools",
          "Liquidity Evidence",
          "Market Activity",
          "Wallet Relationships",
        ],
      );
    }
  });

  it("never names liquidity providers — the fourth node is evidence only", () => {
    for (const report of [jobReport(), freshLikeReport()]) {
      const hub = hubOf(report);
      assert.ok(
        !JSON.stringify(hub).includes("Liquidity Providers"),
        "no LP identities implied anywhere in the hub",
      );
      const liquidity = hub.groups.find((group) => group.id === "liquidity");
      const identities = liquidity.items.find(
        (item) => item.label === "Liquidity-provider identities",
      );
      assert.ok(identities, "LP-identities row always present");
      assert.equal(identities.nodeId, null, "not a graph node");
      assert.equal(identities.confidence, "unresolved");
      assert.match(
        identities.detail,
        /no liquidity-provider identity data/i,
      );
    }
  });

  it("groups the seeded pools with venues inside, status partial", () => {
    const hub = hubOf(jobReport());
    const pools = hub.groups.find((group) => group.id === "pools");
    assert.equal(pools.status, "partial");
    assert.equal(pools.summary, "17 pools · 1 measured · 16 unmeasured");
    // 1 measured pool + 5 unmeasured venue groups.
    assert.equal(pools.items.length, 6);
    const measured = pools.items.find(
      (item) => item.nodeId === `pool:${MEASURED_POOL}`,
    );
    assert.ok(measured);
    assert.equal(measured.venue, "pumpswap");
    assert.equal(measured.confidence, "inferred");
    const pumpFun = pools.items.find(
      (item) => item.nodeId === "pool-group:pump-fun",
    );
    assert.ok(pumpFun);
    assert.equal(pumpFun.venue, "pump-fun");
    assert.equal(pumpFun.memberAddresses.length, 9);
    assert.equal(
      pools.openNote,
      "16 of 17 pools unmeasured — see Unresolved below.",
    );
  });

  it("groups the seeded liquidity evidence: boundary measured, lock not recorded", () => {
    const hub = hubOf(jobReport());
    const liquidity = hub.groups.find((group) => group.id === "liquidity");
    assert.equal(liquidity.status, "partial");
    assert.equal(liquidity.summary, "1 pool measured · lock not recorded");
    assert.equal(
      liquidity.boundaryUsd,
      "131859.8152311924669298374029",
    );
    assert.equal(liquidity.lockWord, "not recorded");
    // Boundary + lock + LP identities; no vault, no LP-events
    // fact on the seeded record.
    assert.equal(liquidity.items.length, 3);
    const boundary = liquidity.items.find((item) =>
      item.label.startsWith("Boundary liquidity"),
    );
    assert.ok(boundary);
    assert.equal(boundary.nodeId, `pool:${MEASURED_POOL}`);
    assert.equal(
      boundary.facts.find((fact) => fact.label === "Classification").value,
      "EXACT",
    );
    const lock = liquidity.items.find(
      (item) => item.label === "Liquidity lock status",
    );
    assert.ok(lock);
    assert.equal(lock.confidence, "unresolved");
    assert.match(lock.detail, /Not recorded in this report/);
  });

  it("groups the seeded market as partial and the wallets as unknown", () => {
    const hub = hubOf(jobReport());
    const market = hub.groups.find((group) => group.id === "market");
    assert.equal(market.status, "partial");
    assert.equal(market.summary, "First-24h trading · partial lower bound");
    assert.equal(market.volumeUsd, "53796.66289089655007565247499");
    assert.equal(market.tradeCount, 999);
    assert.equal(market.volumeComplete, false);
    assert.equal(market.items.length, 1);
    assert.equal(market.items[0].nodeId, "activity:market");
    assert.equal(
      market.openNote,
      "Partial first-24-hours window — lower bound (page cap reached).",
    );
    const wallets = hub.groups.find((group) => group.id === "wallets");
    assert.equal(wallets.status, "unknown");
    assert.equal(wallets.summary, "No wallets established");
    assert.deepEqual(wallets.items, []);
    assert.equal(
      wallets.openNote,
      "Token creator — see Unresolved below.",
    );
  });

  it("carries the seeded token centre without a served conclusion or provenance", () => {
    const hub = hubOf(jobReport());
    assert.equal(hub.token.name, "DogWifJob");
    assert.equal(hub.token.symbol, "JOB");
    assert.equal(hub.token.identityConfidence, "MEDIUM");
    assert.equal(hub.token.identityStatus, "inferred");
    // The seeded fixture predates the conclusion object.
    assert.equal(hub.token.assessment, null);
    assert.equal(hub.token.confidenceLevel, null);
    assert.equal(hub.token.creatorAddress, null);
    assert.equal(hub.token.signerAddress, null);
    assert.equal(
      hub.token.provenanceLine,
      "Creator not established in this report",
    );
    assert.equal(hub.token.originality, null);
    assert.equal(hub.token.poolsDiscovered, 17);
    assert.equal(hub.token.poolsMeasured, 1);
  });

  it("groups the dense record: verified market, partial pools, liquidity and wallets", () => {
    const hub = hubOf(freshLikeReport());
    const pools = hub.groups.find((group) => group.id === "pools");
    assert.equal(pools.status, "partial");
    assert.equal(pools.summary, "17 pools · 1 measured · 16 unmeasured");
    assert.equal(
      pools.openNote,
      "16 of 17 pools unmeasured · 1 pool creation unattested — see Unresolved below.",
    );
    const liquidity = hub.groups.find((group) => group.id === "liquidity");
    assert.equal(liquidity.status, "partial");
    assert.equal(liquidity.summary, "1 pool measured · lock unknown");
    assert.equal(liquidity.lockWord, "unknown");
    // Boundary + vault + lock + LP identities (the fixture
    // carries no LP-events risk fact).
    assert.equal(liquidity.items.length, 4);
    const vault = liquidity.items.find((item) =>
      item.label.startsWith("pool vault of the measured pool"),
    );
    assert.ok(vault);
    assert.ok(vault.label.includes(MEASURED_POOL));
    const lock = liquidity.items.find(
      (item) => item.label === "Liquidity lock status",
    );
    assert.equal(lock.confidence, "unresolved");
    assert.match(lock.detail, /Nothing is established about whether/);
    const market = hub.groups.find((group) => group.id === "market");
    assert.equal(market.status, "verified");
    assert.equal(market.summary, "First-24h trading · complete");
    assert.equal(market.volumeUsd, "903181.4792070998999720388575");
    assert.equal(market.tradeCount, 16910);
    assert.equal(market.volumeComplete, true);
    assert.equal(market.items.length, 3);
    assert.equal(market.openNote, null);
    const wallets = hub.groups.find((group) => group.id === "wallets");
    // Partial, not verified, on the fixture: it deliberately
    // carries the synthetic unestablished-counterparty transfer
    // (marked in the file header), so one transfer counterparty
    // is unresolved. The real fresh record has none, and its
    // wallets group reads verified (checked against the stored
    // record before landing — see the lane notes).
    assert.equal(wallets.status, "partial");
    assert.equal(wallets.summary, "Creator + signer established · 4 top holders");
    assert.equal(wallets.items.length, 6);
    // No cap note on the fixture: its census holds 5
    // non-vault candidates and the map shows all 5 (creator
    // plus 4 holders). The real fresh record's 100-owner census
    // leaves 94 undrawn — covered by the cap test below.
    assert.equal(wallets.openNote, null);
  });

  it("notes the holder cap in the wallets group when the census overflows it", () => {
    const report = freshLikeReport();
    report.holder_census.distribution.push(
      {
        owner: "ExtraHolder11111111111111111111111111111111",
        amount_raw: 1,
        share_of_supply_pct: 0.1,
        is_pool_vault: false,
        vault_label: null,
      },
      {
        owner: "ExtraHolder22222222222222222222222222222222",
        amount_raw: 1,
        share_of_supply_pct: 0.09,
        is_pool_vault: false,
        vault_label: null,
      },
    );
    const hub = hubOf(report);
    const wallets = hub.groups.find((group) => group.id === "wallets");
    assert.equal(
      wallets.openNote,
      "2 more top holders not drawn — see Unresolved below.",
    );
  });

  it("carries the dense token centre: served conclusion, provenance, originality", () => {
    const hub = hubOf(freshLikeReport());
    assert.equal(hub.token.assessment, "Inconclusive");
    assert.equal(hub.token.confidenceLevel, "limited");
    assert.equal(hub.token.creatorAddress, CREATOR);
    assert.equal(hub.token.signerAddress, SIGNER);
    assert.match(hub.token.provenanceLine, /Created by BjRpXg…6FeHuo/);
    assert.match(hub.token.provenanceLine, /Creation signer 2q8oHP…LMXEBz/);
    assert.ok(hub.token.originality);
    assert.equal(hub.token.originality.nodeId, "activity:originality");
  });

  it("shows the LP-events fact as a liquidity row when the report carries one", () => {
    const report = freshLikeReport();
    report.risk_facts.push({
      id: "lp_events",
      subject: "LP events in (boundary, T]",
      classification: "VERIFIED",
      value: "Walk over (boundary, T]: complete; LP events: 0; unknown events: 0",
      evidence: "Boundary transaction",
      observed_at_utc: "2026-12-10T14:00:13Z",
      means: "Nothing was found that would change the boundary balance before T.",
      does_not_establish: "This covers only the window (boundary, T].",
    });
    const hub = hubOf(report);
    const liquidity = hub.groups.find((group) => group.id === "liquidity");
    const events = liquidity.items.find(
      (item) => item.label === "LP events in (boundary, T]",
    );
    assert.ok(events, "LP-events row present");
    assert.equal(events.nodeId, null, "fact row, not a graph node");
    assert.equal(events.confidence, "verified");
    assert.equal(liquidity.items.length, 5);
  });

  // Stale-copy fix (11 Dec 2026): the Liquidity Evidence intro
  // must follow the record's actual lock state — the same signal
  // as the hub summary ("lock recorded"), the bubble ("Locked")
  // and the lock row. A recorded lock fact is OBSERVED, not
  // VERIFIED, so the group stays partial; the intro must not
  // call that "not determined". "Not determined" is said only
  // when the fact is absent (seeded record) or UNKNOWN.
  it("liquidity intro follows a recorded lock state", () => {
    const report = freshLikeReport();
    const lock = report.risk_facts.find(
      (fact) => fact.subject === "Liquidity lock status",
    );
    lock.classification = "OBSERVED";
    lock.value =
      `Locked — pool \`${MEASURED_POOL}\` (pumpswap): all LP tokens burned: ` +
      "the LP mint supply is 0 and no LP token account holds a balance";
    lock.means =
      "Where locked, no holder can remove the liquidity: every LP token has been burned.";
    const liquidity = hubOf(report).groups.find(
      (group) => group.id === "liquidity",
    );
    assert.equal(liquidity.status, "partial");
    assert.equal(liquidity.summary, "1 pool measured · lock recorded");
    assert.equal(liquidity.lockWord, "recorded");
    assert.equal(
      liquidity.statusReason,
      "Boundary liquidity was measured and the lock status is recorded as Locked, but no provider identities exist.",
    );
  });

  it("liquidity intro stays not-determined when no lock is recorded", () => {
    // Seeded record: no lock fact at all.
    const seeded = hubOf(jobReport()).groups.find(
      (group) => group.id === "liquidity",
    );
    assert.equal(seeded.lockWord, "not recorded");
    assert.equal(
      seeded.statusReason,
      "Boundary liquidity was measured, but the lock status is not determined and no provider identities exist.",
    );
    // Fresh-like fixture: lock fact present but UNKNOWN.
    const unknown = hubOf(freshLikeReport()).groups.find(
      (group) => group.id === "liquidity",
    );
    assert.equal(unknown.lockWord, "unknown");
    assert.equal(
      unknown.statusReason,
      "Boundary liquidity was measured, but the lock status is not determined and no provider identities exist.",
    );
  });

  it("liquidity intro does not summarise a multi-pool lock by its first pool", () => {
    const report = freshLikeReport();
    const lock = report.risk_facts.find(
      (fact) => fact.subject === "Liquidity lock status",
    );
    lock.classification = "OBSERVED";
    lock.value =
      `Locked — pool \`${MEASURED_POOL}\` (pumpswap): all LP tokens burned; ` +
      "Unresolved — pool `OtherPool111111111111111111111111111111111` (raydium): no reason recorded";
    const liquidity = hubOf(report).groups.find(
      (group) => group.id === "liquidity",
    );
    assert.equal(
      liquidity.statusReason,
      "Boundary liquidity was measured and the lock status is recorded, but no provider identities exist.",
    );
  });

  // Sibling intros, same stale-premise class: copy must not
  // claim a premise its status condition never required.
  function hubDataOf(nodes) {
    return deriveHubGroups(
      {
        token: { name: "T", symbol: "T", mint: "Mint111", confidence: null },
        nodes,
        edges: [],
        unresolved: [],
        timeline: [],
        riskFacts: [],
        disagreements: [],
      },
      null,
    );
  }
  function walletNode(id, label) {
    return {
      id,
      kind: "wallet",
      label,
      detail: null,
      address: "Wallet1111111111111111111111111111111111111",
      confidence: "verified",
      confidenceReason: "test",
      facts: [],
      memberAddresses: null,
    };
  }

  it("wallets intro does not claim a creation signer that is not established", () => {
    const hub = hubDataOf([
      walletNode("wallet:creator", "Creator — Wallet111…111111"),
      walletNode("wallet:holder", "Holder — Wallet111…111111"),
    ]);
    const wallets = hub.groups.find((group) => group.id === "wallets");
    assert.equal(wallets.status, "verified");
    assert.equal(
      wallets.statusReason,
      "Creator is established, and the holder census read top holders with every transfer counterparty established.",
    );
  });

  it("market intro does not claim a first-24h read when no trading row exists", () => {
    const hub = hubDataOf([
      {
        id: "activity:transfers",
        kind: "activity",
        label: "Observed transfers",
        detail: null,
        address: null,
        confidence: "inferred",
        confidenceReason: "test",
        facts: [],
        memberAddresses: null,
      },
    ]);
    const market = hub.groups.find((group) => group.id === "market");
    assert.equal(market.status, "partial");
    assert.equal(market.summary, "No market activity recorded");
    assert.equal(
      market.statusReason,
      "No first-24h trading row was recorded in this report; the activity below is what was recorded.",
    );
  });
});

/* ------------------------------------------------------------------ */
/* Map layout — dense-record readability fix (Dec 2026).              */
/*                                                                     */
/* The pre-fix layout stacked each column in derivation order at a   */
/* fixed 868px width inside a horizontal-scroll container and        */
/* truncated labels to 24 characters. On the dense fresh-like        */
/* record (24 nodes, 31 edges) that cut the map off at every width   */
/* and hid the venue name that distinguishes pool-group nodes.       */
/* These tests pin the fix: full labels, aligned neighbours,         */
/* return lanes below the grid, and measurably fewer edge            */
/* crossings. The crossing oracle below re-implements the pre-fix    */
/* fixed stacking (derivation order, 48px rows) so the improvement   */
/* is measured against the old geometry, not asserted from a         */
/* hardcoded count.                                                  */
/* ------------------------------------------------------------------ */

const MAP_COL_W = 172;
const MAP_NODE_W = 156;
const MAP_NODE_H = 48;
const MAP_NODE_GAP = 10;
const MAP_PAD = 12;

function preFixPositions(nodes) {
  const columns = [[], [], [], [], []];
  for (const node of nodes) columns[relationshipColumn(node.kind)].push(node);
  const positions = new Map();
  columns.forEach((column, colIndex) => {
    column.forEach((node, rowIndex) => {
      positions.set(node.id, {
        x: MAP_PAD + colIndex * MAP_COL_W,
        y: MAP_PAD + rowIndex * (MAP_NODE_H + MAP_NODE_GAP),
        width: MAP_NODE_W,
        height: MAP_NODE_H,
      });
    });
  });
  return positions;
}

function cubicPoint(p0, p1, p2, p3, t) {
  const u = 1 - t;
  return [
    u * u * u * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t * t * t * p3[0],
    u * u * u * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t * t * t * p3[1],
  ];
}

function forwardEdgePoints(from, to) {
  const x1 = from.x + from.width;
  const y1 = from.y + from.height / 2;
  const x2 = to.x;
  const y2 = to.y + to.height / 2;
  const midX = (x1 + x2) / 2;
  const points = [];
  for (let i = 0; i <= 16; i++) {
    points.push(
      cubicPoint([x1, y1], [midX, y1], [midX, y2], [x2, y2], i / 16),
    );
  }
  return points;
}

function segmentIntersection(p1, p2, p3, p4) {
  const d =
    (p2[0] - p1[0]) * (p4[1] - p3[1]) - (p2[1] - p1[1]) * (p4[0] - p3[0]);
  if (Math.abs(d) < 1e-9) return false;
  const t =
    ((p3[0] - p1[0]) * (p4[1] - p3[1]) - (p3[1] - p1[1]) * (p4[0] - p3[0])) / d;
  const u =
    ((p3[0] - p1[0]) * (p2[1] - p1[1]) - (p3[1] - p1[1]) * (p2[0] - p1[0])) / d;
  return t > 0.001 && t < 0.999 && u > 0.001 && u < 0.999;
}

/** Edge crossings between edges that share no endpoint node —
 *  the "tangled hairball" count. Return-lane edges are polylines
 *  below the grid (their real lane Y, from the layout); forward
 *  edges are the cubic paths. */
function countEdgeCrossings(nodes, edges, positions, layout) {
  const routes = layout?.edges ?? null;
  const pointsById = new Map();
  for (const edge of edges) {
    const from = positions.get(edge.from);
    const to = positions.get(edge.to);
    if (!from || !to) continue;
    const route = routes?.get(edge.id);
    if (route?.kind === "return") {
      // Real lane geometry: drop from the source bottom, run
      // below the grid, rise into the target bottom. Lanes are
      // parallel horizontals below every node, so they cross
      // nothing in the grid.
      const laneY =
        layout.contentHeight + MAP_PAD / 2 + route.lane * 16 + 16 / 2;
      const x1 = from.x + from.width / 2;
      const y1 = from.y + from.height;
      const x2 = to.x + to.width / 2;
      const y2 = to.y + to.height;
      pointsById.set(edge.id, [
        [x1, y1],
        [x1, laneY],
        [x2, laneY],
        [x2, y2],
      ]);
    } else {
      pointsById.set(edge.id, forwardEdgePoints(from, to));
    }
  }
  let crossings = 0;
  for (let i = 0; i < edges.length; i++) {
    for (let j = i + 1; j < edges.length; j++) {
      const a = edges[i];
      const b = edges[j];
      if (
        a.from === b.from ||
        a.from === b.to ||
        a.to === b.from ||
        a.to === b.to
      ) {
        continue;
      }
      const pa = pointsById.get(a.id);
      const pb = pointsById.get(b.id);
      if (!pa || !pb) continue;
      let hit = false;
      for (let x = 0; x < pa.length - 1 && !hit; x++) {
        for (let y = 0; y < pb.length - 1 && !hit; y++) {
          if (segmentIntersection(pa[x], pa[x + 1], pb[y], pb[y + 1])) {
            hit = true;
          }
        }
      }
      if (hit) crossings++;
    }
  }
  return crossings;
}

describe("layoutRelationshipGraph — dense-record readability fix", () => {
  it("wraps every label without dropping text — venue names survive", () => {
    for (const report of [jobReport(), freshLikeReport()]) {
      const data = deriveRelationshipGraph(report);
      const layout = layoutRelationshipGraph(data.nodes, data.edges);
      for (const node of data.nodes) {
        const position = layout.positions.get(node.id);
        assert.ok(position, `node ${node.id} has a position`);
        // Every non-space character of the label survives, in
        // order — wrapping never truncates.
        assert.equal(
          position.lines.join(" ").replaceAll(" ", ""),
          node.label.replaceAll(" ", ""),
          `label kept whole: ${node.label}`,
        );
        assert.ok(
          position.lines.every((line) => line.length <= 22),
          `line within width: ${node.label}`,
        );
      }
      // The distinguishing word — the venue — is on the map, not
      // cut off by truncation ("3 identified-only pools…" hid it).
      const groups = data.nodes.filter((node) => node.kind === "pool-group");
      for (const group of groups) {
        const venue = group.id.replace("pool-group:", "");
        const text = layout.positions
          .get(group.id)
          .lines.join(" ");
        assert.ok(
          text.includes(venue),
          `group label names its venue: ${group.label}`,
        );
      }
    }
    // The longest label in the product — the vault label with its
    // full 44-character address — wraps whole, address intact.
    const freshData = deriveRelationshipGraph(freshLikeReport());
    const vault = freshData.nodes.find((node) => node.kind === "vault");
    assert.ok(vault);
    assert.ok(vault.label.includes(MEASURED_POOL));
    const vaultLines = layoutRelationshipGraph(
      freshData.nodes,
      freshData.edges,
    )
      .positions.get(vault.id)
      .lines.join("");
    assert.ok(vaultLines.includes(MEASURED_POOL));
    assert.equal(wrapNodeLabel("pumpswap — JOB / SOL").length, 1);
    assert.deepEqual(wrapNodeLabel("17 identified-only pools — pump-fun"), [
      "17 identified-only",
      "pools — pump-fun",
    ]);
  });

  it("places every node inside the viewBox with no overlap in a column", () => {
    for (const report of [jobReport(), freshLikeReport()]) {
      const data = deriveRelationshipGraph(report);
      const layout = layoutRelationshipGraph(data.nodes, data.edges);
      assert.ok(layout.width > 0 && layout.height > 0);
      const byColumn = new Map();
      for (const node of data.nodes) {
        const position = layout.positions.get(node.id);
        assert.ok(
          position.x >= 0 && position.y >= 0,
          `node ${node.id} inside bounds`,
        );
        assert.ok(
          position.x + position.width <= layout.width,
          `node ${node.id} inside width`,
        );
        assert.ok(
          position.y + position.height <= layout.height,
          `node ${node.id} inside height`,
        );
        const column = relationshipColumn(node.kind);
        const seen = byColumn.get(column) ?? [];
        for (const other of seen) {
          assert.ok(
            position.y >= other.y + other.height + MAP_NODE_GAP ||
              other.y >= position.y + position.height + MAP_NODE_GAP,
            `nodes ${node.id} and ${other.id} do not overlap`,
          );
        }
        seen.push({ ...position, id: node.id });
        byColumn.set(column, seen);
      }
    }
  });

  it("aligns each pool-group beside its venue", () => {
    const seeded = deriveRelationshipGraph(jobReport());
    const seededLayout = layoutRelationshipGraph(seeded.nodes, seeded.edges);
    for (const edge of seeded.edges.filter(
      (item) => item.label === "listed on",
    )) {
      assert.equal(
        seededLayout.positions.get(edge.from).row,
        seededLayout.positions.get(edge.to).row,
        `seeded venue edge ${edge.id} is level`,
      );
    }
    // On the dense record the vault's height shifts venues by at
    // most one row — the pre-fix gap was five rows (measured pool
    // row 0 to its pumpswap venue row 5).
    const freshData = deriveRelationshipGraph(freshLikeReport());
    const freshLayout = layoutRelationshipGraph(
      freshData.nodes,
      freshData.edges,
    );
    for (const edge of freshData.edges.filter(
      (item) => item.label === "listed on",
    )) {
      assert.ok(
        Math.abs(
          freshLayout.positions.get(edge.from).row -
            freshLayout.positions.get(edge.to).row,
        ) <= 1,
        `dense venue edge ${edge.id} within one row`,
      );
    }
  });

  it("routes right-to-left edges below the grid on their own lane", () => {
    for (const report of [jobReport(), freshLikeReport()]) {
      const data = deriveRelationshipGraph(report);
      const layout = layoutRelationshipGraph(data.nodes, data.edges);
      const lanes = new Set();
      for (const edge of data.edges) {
        const route = layout.edges.get(edge.id);
        assert.ok(route, `edge ${edge.id} has a route`);
        const fromCol = relationshipColumn(
          data.nodes.find((node) => node.id === edge.from).kind,
        );
        const toCol = relationshipColumn(
          data.nodes.find((node) => node.id === edge.to).kind,
        );
        if (toCol < fromCol) {
          assert.equal(route.kind, "return", `edge ${edge.id} is a return`);
          assert.ok(route.lane >= 0, `edge ${edge.id} has a lane`);
          assert.ok(!lanes.has(route.lane), `lane ${route.lane} is unique`);
          lanes.add(route.lane);
        } else {
          assert.equal(route.kind, "forward", `edge ${edge.id} is forward`);
        }
      }
    }
    // The dense record's "holds" back-edges all leave the field.
    const freshData = deriveRelationshipGraph(freshLikeReport());
    const freshLayout = layoutRelationshipGraph(
      freshData.nodes,
      freshData.edges,
    );
    const holds = freshData.edges.filter((edge) => edge.label === "holds");
    assert.ok(holds.length >= 4, "dense record has holder back-edges");
    for (const edge of holds) {
      assert.equal(freshLayout.edges.get(edge.id).kind, "return");
    }
  });

  it("cuts edge crossings on the dense record and removes them on the seeded record", () => {
    for (const report of [jobReport(), freshLikeReport()]) {
      const data = deriveRelationshipGraph(report);
      const before = countEdgeCrossings(
        data.nodes,
        data.edges,
        preFixPositions(data.nodes),
        null,
      );
      const layout = layoutRelationshipGraph(data.nodes, data.edges);
      const after = countEdgeCrossings(
        data.nodes,
        data.edges,
        layout.positions,
        layout,
      );
      assert.ok(
        after < before,
        `crossings fall: ${before} -> ${after}`,
      );
    }
    const seeded = deriveRelationshipGraph(jobReport());
    const seededLayout = layoutRelationshipGraph(seeded.nodes, seeded.edges);
    assert.equal(
      countEdgeCrossings(
        seeded.nodes,
        seeded.edges,
        seededLayout.positions,
        seededLayout,
      ),
      0,
      "seeded record: no edge crossings",
    );
  });
});

describe("deriveCrossInvestigationTimeline — seeded + fresh-like", () => {
  it("orders runs oldest first with per-run summaries that never carry figures forward", () => {
    const cross = deriveCrossInvestigationTimeline([
      {
        investigationId: "aedc562242ae468c94a22eb3a7025667",
        report: freshLikeReport(),
      },
      {
        investigationId: "aa440eb7c9ec487884b20011717af3f9",
        report: jobReport(),
      },
    ]);
    assert.equal(cross.runs.length, 2);
    assert.equal(
      cross.runs[0].investigationId,
      "aa440eb7c9ec487884b20011717af3f9",
    );
    assert.equal(cross.runs[0].poolsDiscovered, 17);
    assert.equal(cross.runs[0].poolsMeasured, 1);
    // Seeded run never measured holders — null, not zero.
    assert.equal(cross.runs[0].holders, null);
    assert.equal(cross.runs[0].volumeComplete, false);
    assert.equal(cross.runs[0].tradeCount, 999);
    assert.equal(cross.runs[1].holders, 2858);
    assert.equal(cross.runs[1].volumeComplete, true);
    assert.equal(cross.runs[1].tradeCount, 16910);
    assert.equal(cross.runs[1].assessment, "Inconclusive");
    // Seeded record predates the conclusion object.
    assert.equal(cross.runs[0].assessment, null);
  });

  it("merges events with run labels, in time order", () => {
    const cross = deriveCrossInvestigationTimeline([
      {
        investigationId: "aa440eb7c9ec487884b20011717af3f9",
        report: jobReport(),
      },
      {
        investigationId: "aedc562242ae468c94a22eb3a7025667",
        report: freshLikeReport(),
      },
    ]);
    assert.equal(
      cross.events.length,
      deriveReportTimeline(jobReport()).length +
        deriveReportTimeline(freshLikeReport()).length,
    );
    const labels = new Set(cross.events.map((event) => event.runLabel));
    assert.deepEqual([...labels].sort(), ["First run", "Latest run"]);
    const isos = cross.events.map((event) => event.iso);
    assert.deepEqual(isos, [...isos].sort());
    assert.equal(cross.events[0].runId, "aa440eb7c9ec487884b20011717af3f9");
  });

  it("a single run labels itself 'This run'", () => {
    const cross = deriveCrossInvestigationTimeline([
      {
        investigationId: "aa440eb7c9ec487884b20011717af3f9",
        report: jobReport(),
      },
    ]);
    assert.equal(cross.runs.length, 1);
    assert.ok(cross.events.every((event) => event.runLabel === "This run"));
  });
});

describe("deriveBubbleClusters — bubble-cluster visual (11 Dec 2026)", () => {
  function clustersOf(report) {
    return deriveBubbleClusters(deriveRelationshipGraph(report));
  }

  it("pools: one bubble per discovered pool, only the measured pool sized", () => {
    const pools = clustersOf(freshLikeReport()).pools;
    assert.equal(pools.bubbles.length, 17);
    const sized = pools.bubbles.filter((bubble) => bubble.sizeValue !== null);
    assert.equal(sized.length, 1);
    assert.equal(sized[0].label, "pumpswap");
    assert.equal(sized[0].subCluster, "pumpswap");
    assert.ok(Math.abs(sized[0].sizeValue - 131859.82) < 0.01);
    assert.equal(sized[0].sizeUnit, "usd");
    assert.equal(sized[0].status, "verified"); // EXACT measurement
    const unmeasured = pools.bubbles.filter(
      (bubble) => bubble.sizeValue === null,
    );
    assert.equal(unmeasured.length, 16);
    for (const bubble of unmeasured) {
      assert.equal(bubble.status, "unknown");
      assert.equal(bubble.valueLabel, "unmeasured");
      assert.ok(bubble.subCluster, "every pool bubble names its venue");
      assert.match(bubble.detail, /never measured/);
      assert.match(bubble.detail, /not a wallet/);
    }
    assert.deepEqual(pools.links, []);
    assert.match(pools.caption, /One bubble per discovered pool/);
    assert.match(pools.caption, /uniform grey/);
  });

  it("liquidity: established facts only, lock unresolved dashed, no provider bubble", () => {
    const liquidity = clustersOf(freshLikeReport()).liquidity;
    const labels = liquidity.bubbles.map((bubble) => bubble.label);
    assert.ok(labels.includes("Boundary liquidity"));
    assert.ok(labels.includes("Pool vault"));
    assert.ok(labels.includes("Liquidity lock"));
    // No LP identity bubble is ever drawn.
    assert.ok(
      !labels.some((label) => /provider/i.test(label)),
      "no liquidity-provider bubble",
    );
    const boundary = liquidity.bubbles.find(
      (bubble) => bubble.label === "Boundary liquidity",
    );
    assert.ok(Math.abs(boundary.sizeValue - 131859.82) < 0.01);
    assert.equal(boundary.status, "verified");
    const vault = liquidity.bubbles.find(
      (bubble) => bubble.label === "Pool vault",
    );
    // Largest-accounts share, verbatim from the fixture.
    assert.equal(vault.sizeValue, 3.2212);
    assert.equal(vault.sizeUnit, "share-pct");
    assert.match(vault.detail, /not a liquidity provider/);
    const lock = liquidity.bubbles.find(
      (bubble) => bubble.label === "Liquidity lock",
    );
    assert.equal(lock.valueLabel, "unknown");
    assert.equal(lock.status, "unknown");
    assert.equal(lock.dashed, true);
    assert.equal(lock.sizeValue, null);
    assert.match(liquidity.caption, /no provider is named or implied/);
    assert.match(liquidity.caption, /not compared across unlike measures/);
  });

  it("market: aggregate bubbles only, no invented breakdown", () => {
    const market = clustersOf(freshLikeReport()).market;
    const volume = market.bubbles.find(
      (bubble) => bubble.label === "First-24h volume",
    );
    assert.ok(volume);
    assert.ok(Math.abs(volume.sizeValue - 903181.48) < 0.01);
    assert.equal(volume.status, "verified"); // complete window
    assert.match(volume.detail, /16,910 trades/);
    // One aggregate bubble for trading — never per-pool or
    // per-wallet bubbles the report does not hold.
    assert.equal(
      market.bubbles.filter((bubble) =>
        bubble.label.includes("First-24h"),
      ).length,
      1,
    );
    assert.match(market.caption, /one aggregate for the measured pool/);
    assert.match(market.caption, /no per-pool or per-wallet breakdown/);
    assert.deepEqual(market.links, []);
  });

  it("wallets: only verified links, holders grey and unlinked, sized by share", () => {
    const wallets = clustersOf(freshLikeReport()).wallets;
    assert.equal(wallets.links.length, 2);
    assert.deepEqual(
      wallets.links.map((link) => link.label).sort(),
      ["created", "signed creation"],
    );
    for (const link of wallets.links) {
      assert.equal(link.to, "bubble:token");
    }
    const creator = wallets.bubbles.find(
      (bubble) => bubble.label === "Creator",
    );
    assert.equal(creator.status, "verified");
    assert.equal(creator.sizeValue, 1.043);
    const signer = wallets.bubbles.find(
      (bubble) => bubble.label === "Creation signer",
    );
    assert.equal(signer.status, "verified");
    // No share recorded — uniform, never sized as if known.
    assert.equal(signer.sizeValue, null);
    const holders = wallets.bubbles.filter(
      (bubble) => bubble.label === "Holder",
    );
    assert.equal(holders.length, 4);
    for (const holder of holders) {
      // Share measured, identity not established: grey, sized
      // by share, linked to nothing.
      assert.equal(holder.status, "unknown");
      assert.ok(holder.sizeValue > 0);
      assert.equal(holder.sizeUnit, "share-pct");
      assert.ok(
        !wallets.links.some(
          (link) => link.from === holder.id || link.to === holder.id,
        ),
        "no holder-to-holder (or holder-to-anyone) link",
      );
      assert.match(holder.detail, /identity behind the wallet is not established/);
    }
    assert.match(
      wallets.caption,
      /Holder-to-holder transfers were not investigated/,
    );
    assert.match(wallets.caption, /does not establish common control/);
  });

  it("seeded record: lock not recorded, creator not established, partial market", () => {
    const clusters = clustersOf(jobReport());
    assert.equal(clusters.pools.bubbles.length, 17);
    const lock = clusters.liquidity.bubbles.find(
      (bubble) => bubble.label === "Liquidity lock",
    );
    assert.equal(lock.valueLabel, "not recorded");
    assert.equal(lock.dashed, true);
    // Seeded record has no LP-events fact — no bubble invented.
    assert.ok(
      !clusters.liquidity.bubbles.some(
        (bubble) => bubble.label === "LP-events walk",
      ),
    );
    const creator = clusters.wallets.bubbles.find(
      (bubble) => bubble.label === "Creator",
    );
    assert.equal(creator.valueLabel, "unknown");
    assert.equal(creator.status, "unknown");
    assert.equal(creator.dashed, true);
    assert.deepEqual(clusters.wallets.links, []);
    const volume = clusters.market.bubbles.find(
      (bubble) => bubble.label === "First-24h volume",
    );
    assert.equal(volume.status, "partial"); // partial lower bound
    assert.match(volume.detail, /999 trades/);
  });

  it("recorded lock: state in the bubble, no dashed-bubble caption claim", () => {
    // c703e259 shape: the lock check ran and recorded OBSERVED
    // "Locked — all LP tokens burned".
    const report = freshLikeReport();
    const lockFact = report.risk_facts.find(
      (fact) => fact.subject === "Liquidity lock status",
    );
    lockFact.classification = "OBSERVED";
    lockFact.value = "Locked — all LP tokens burned (LP supply 0)";
    const liquidity = clustersOf(report).liquidity;
    const lock = liquidity.bubbles.find(
      (bubble) => bubble.label === "Liquidity lock",
    );
    // The state reads at a glance, not only on tap; OBSERVED is
    // partial, never verified.
    assert.equal(lock.valueLabel, "Locked");
    assert.equal(lock.status, "partial");
    assert.equal(lock.dashed, false);
    assert.match(lock.detail, /all LP tokens burned/);
    // No dashed bubble exists, so the caption must not claim one.
    assert.ok(!liquidity.bubbles.some((bubble) => bubble.dashed));
    assert.ok(!liquidity.caption.includes("dashed grey bubble"));
    // Caption accuracy on the other two flagged overstatements:
    // market completeness is not in the bubble, and the seeded
    // wallets caption must not describe holders that are not drawn.
    const market = clustersOf(freshLikeReport()).market;
    assert.match(market.caption, /completeness and trade count are in the tap detail/);
    assert.ok(!market.caption.includes("labelled with its figure and completeness"));
    const seededWallets = clustersOf(jobReport()).wallets;
    assert.ok(!seededWallets.caption.includes("grey holders"));
    assert.match(seededWallets.caption, /no holder bubbles are drawn/);
  });

  it("never sizes an unknown bubble and never links holders, on either record", () => {
    for (const report of [jobReport(), freshLikeReport()]) {
      const clusters = clustersOf(report);
      for (const cluster of Object.values(clusters)) {
        for (const bubble of cluster.bubbles) {
          if (bubble.status === "unknown" && cluster.groupId !== "wallets") {
            assert.equal(
              bubble.sizeValue,
              null,
              `${cluster.groupId}/${bubble.label} unknown but sized`,
            );
          }
          assert.ok(
            !/Liquidity Providers/.test(bubble.label),
            "no LP identity label",
          );
        }
      }
    }
  });
});


describe("interactive bubble map — selection, detail, layout (11 Dec 2026)", () => {
  function clustersOf(report) {
    return deriveBubbleClusters(deriveRelationshipGraph(report));
  }

  it("detail: holder carries rank, verified share, no connections", () => {
    const wallets = clustersOf(freshLikeReport()).wallets;
    const holders = wallets.bubbles.filter((b) => b.label === "Holder");
    const top = [...holders].sort((a, b) => b.sizeValue - a.sizeValue)[0];
    const detail = bubbleDetail(wallets, top.id);
    assert.equal(detail.measured, true);
    // Ranked among the holder bubbles shown only — the creator
    // is excluded (different snapshot), and the census behind
    // the shown holders is never implied.
    assert.ok(detail.rank >= 1 && detail.rank <= detail.rankPeers);
    assert.equal(detail.rankPeers, 4);
    assert.match(
      detail.rankLabel,
      /Rank \d+ of 4 among the 4 holder bubbles shown/,
    );
    assert.match(detail.rankNote, /only the holder bubbles shown/);
    assert.match(detail.rankNote, /holder census snapshot/);
    assert.equal(
      detail.confidenceNote,
      "Share verified in the holder census; identity unknown.",
    );
    assert.equal(detail.bubble.confidence, "verified"); // share read
    assert.equal(detail.bubble.status, "unknown"); // identity not established
    assert.deepEqual(detail.connections, []);
    assert.match(detail.noConnectionNote, /holder-to-holder/);
    assert.match(detail.sizeNote, /measured share/);
  });

  it("detail: creator connects to token; token lists both real links", () => {
    const wallets = clustersOf(freshLikeReport()).wallets;
    const creator = wallets.bubbles.find((b) => b.label === "Creator");
    const creatorDetail = bubbleDetail(wallets, creator.id);
    // Creator is not ranked against holders: largest-accounts
    // snapshot vs holder census.
    assert.equal(creatorDetail.rank, null);
    assert.equal(creatorDetail.rankLabel, null);
    assert.match(creatorDetail.rankNote, /Not ranked against the holder/);
    assert.match(creatorDetail.rankNote, /different snapshots/);
    assert.match(creatorDetail.confidenceNote, /Creator identity verified/);
    assert.equal(creatorDetail.connections.length, 1);
    assert.equal(creatorDetail.connections[0].label, "Token");
    assert.equal(creatorDetail.connections[0].direction, "created");
    const tokenDetail = bubbleDetail(wallets, "bubble:token");
    assert.equal(tokenDetail.connections.length, 2);
    assert.equal(tokenDetail.measured, false);
    assert.match(tokenDetail.sizeNote, /centre/);
    assert.equal(bubbleDetail(wallets, null), null);
    assert.equal(bubbleDetail(wallets, "bubble:nope"), null);
  });

  it("detail: unmeasured pool is explicitly unmeasured, unranked, unverified", () => {
    const pools = clustersOf(freshLikeReport()).pools;
    const unmeasured = pools.bubbles.find((b) => b.sizeValue === null);
    const detail = bubbleDetail(pools, unmeasured.id);
    assert.equal(detail.measured, false);
    assert.equal(detail.rank, null);
    assert.equal(detail.bubble.confidence, "unverified");
    assert.match(detail.sizeNote, /Unmeasured/);
    assert.match(detail.noConnectionNote, /not a relationship/);
    const measured = pools.bubbles.find((b) => b.sizeValue !== null);
    const measuredDetail = bubbleDetail(pools, measured.id);
    assert.equal(measuredDetail.measured, true);
    assert.equal(measuredDetail.bubble.confidence, "verified");
    // Lone sized bubble: no "rank 1 of 1".
    assert.equal(measuredDetail.rank, null);
  });

  it("emphasis: selection dims all but real connections; venue highlight is not a connection", () => {
    const wallets = clustersOf(freshLikeReport()).wallets;
    const creator = wallets.bubbles.find((b) => b.label === "Creator");
    const emphasis = bubbleEmphasis(wallets, creator.id);
    assert.equal(emphasis[creator.id], "selected");
    assert.equal(emphasis["bubble:token"], "connected");
    for (const holder of wallets.bubbles.filter((b) => b.label === "Holder")) {
      assert.equal(emphasis[holder.id], "dimmed");
    }
    const pools = clustersOf(freshLikeReport()).pools;
    const venue = pools.bubbles.find((b) => b.sizeValue === null).subCluster;
    const highlighted = bubbleEmphasis(pools, null, venue);
    for (const bubble of pools.bubbles) {
      assert.equal(
        highlighted[bubble.id],
        bubble.subCluster === venue ? "highlighted" : "dimmed",
      );
    }
    const none = bubbleEmphasis(pools, null);
    assert.ok(Object.values(none).every((value) => value === "normal"));
  });

  it("diameter: area-proportional, unsized distinct, lone neutral", () => {
    const wallets = clustersOf(freshLikeReport()).wallets;
    // Holders scale only against holders: the creator (1.043%,
    // largest-accounts snapshot) is excluded from the holder
    // census scaling, exactly as it is excluded from ranking.
    const sized = wallets.bubbles.filter(
      (b) => b.sizeValue !== null && b.label === "Holder",
    );
    const biggest = [...sized].sort((a, b) => b.sizeValue - a.sizeValue)[0];
    const smallest = [...sized].sort((a, b) => a.sizeValue - b.sizeValue)[0];
    const creator = wallets.bubbles.find((b) => b.label === "Creator");
    assert.equal(creator.sizeValue, 1.043);
    assert.equal(
      bubbleDiameterPx(creator, wallets),
      BUBBLE_NEUTRAL_DIAMETER_PX,
      "creator neutral, never scaled against the holder census",
    );
    assert.equal(bubbleAtMinimumSize(creator, wallets), false);
    assert.match(
      bubbleDetail(wallets, creator.id).sizeNote,
      /neutral size.*different snapshots.*no comparison against the holders/,
    );
    assert.match(wallets.caption, /neutral size, not scaled against them/);
    assert.match(creator.detail, /not scaled against the holder census/);
    assert.ok(
      bubbleDiameterPx(biggest, wallets) > bubbleDiameterPx(smallest, wallets),
    );
    assert.equal(bubbleDiameterPx(biggest, wallets), BUBBLE_MAX_DIAMETER_PX);
    // Area ratio equals value ratio (within rounding).
    const areaRatio =
      (bubbleDiameterPx(smallest, wallets) /
        bubbleDiameterPx(biggest, wallets)) **
      2;
    assert.ok(
      Math.abs(areaRatio - smallest.sizeValue / biggest.sizeValue) < 0.02,
      `area ratio ${areaRatio} vs value ratio ${smallest.sizeValue / biggest.sizeValue}`,
    );
    const pools = clustersOf(freshLikeReport()).pools;
    const unmeasured = pools.bubbles.filter((b) => b.sizeValue === null);
    assert.ok(
      unmeasured.every((b) => bubbleDiameterPx(b, pools) === 34),
      "unmeasured pools uniform small squares",
    );
    assert.ok(unmeasured.every((b) => b.dashed), "unmeasured pools dashed");
    // Lone sized bubble: neutral size, never the maximum.
    const measured = pools.bubbles.find((b) => b.sizeValue !== null);
    assert.equal(
      bubbleDiameterPx(measured, pools),
      BUBBLE_NEUTRAL_DIAMETER_PX,
    );
    assert.ok(BUBBLE_NEUTRAL_DIAMETER_PX < BUBBLE_MAX_DIAMETER_PX);
    const measuredDetail = bubbleDetail(pools, measured.id);
    assert.match(measuredDetail.sizeNote, /neutral size/);
    assert.match(measuredDetail.sizeNote, /no comparison/);
  });

  it("synthetic: extreme disparity is area-proportional with a marked minimum", () => {
    const cluster = {
      groupId: "wallets",
      links: [],
      caption: "",
      bubbles: [
        { id: "big", label: "Holder", valueLabel: "40%", valueKind: "text", detail: "", status: "unknown", sizeValue: 40, sizeUnit: "share-pct", nodeId: null, subCluster: null, dashed: false },
        { id: "mid", label: "Holder", valueLabel: "10%", valueKind: "text", detail: "", status: "unknown", sizeValue: 10, sizeUnit: "share-pct", nodeId: null, subCluster: null, dashed: false },
        { id: "tiny", label: "Holder", valueLabel: "0.01%", valueKind: "text", detail: "", status: "unknown", sizeValue: 0.01, sizeUnit: "share-pct", nodeId: null, subCluster: null, dashed: false },
        { id: "zero", label: "Holder", valueLabel: "0%", valueKind: "text", detail: "", status: "unknown", sizeValue: 0, sizeUnit: "share-pct", nodeId: null, subCluster: null, dashed: false },
      ],
    };
    const [big, mid, tiny, zero] = cluster.bubbles;
    // 10 is a quarter of 40, so its area is a quarter and its
    // diameter a half — exactly, not approximately-by-eye.
    assert.equal(bubbleDiameterPx(big, cluster), BUBBLE_MAX_DIAMETER_PX);
    assert.equal(
      bubbleDiameterPx(mid, cluster),
      Math.round(BUBBLE_MAX_DIAMETER_PX / 2),
    );
    // 0.01% and a measured 0% fall below the floor: minimum
    // size, marked "min", disclosed in the detail.
    for (const bubble of [tiny, zero]) {
      assert.equal(bubbleDiameterPx(bubble, cluster), BUBBLE_MIN_DIAMETER_PX);
      assert.equal(bubbleAtMinimumSize(bubble, cluster), true);
      assert.deepEqual(
        bubbleInnerText(bubble, cluster, BUBBLE_MIN_DIAMETER_PX, bubble.valueLabel),
        { primary: "min", secondary: null },
      );
      const detail = bubbleDetail(cluster, bubble.id);
      assert.equal(detail.atMinimumSize, true);
      assert.match(detail.sizeNote, /minimum visual size/);
      assert.match(detail.sizeNote, /does not show its magnitude/);
    }
    assert.equal(bubbleAtMinimumSize(big, cluster), false);
    assert.equal(bubbleAtMinimumSize(mid, cluster), false);
  });

  it("synthetic: lone cross-unit bubbles share the neutral size, never the maximum", () => {
    const liquidity = clustersOf(freshLikeReport()).liquidity;
    const boundary = liquidity.bubbles.find(
      (b) => b.label === "Boundary liquidity",
    );
    const vault = liquidity.bubbles.find((b) => b.label === "Pool vault");
    // $131,859.82 and 3.493% are unlike units with no same-unit
    // peer: both neutral, neither at the maximum, and the
    // caption states the rule.
    assert.equal(
      bubbleDiameterPx(boundary, liquidity),
      BUBBLE_NEUTRAL_DIAMETER_PX,
    );
    assert.equal(bubbleDiameterPx(vault, liquidity), BUBBLE_NEUTRAL_DIAMETER_PX);
    assert.match(liquidity.caption, /neutral size/);
    assert.match(liquidity.caption, /Square bubbles are not sized/);
    assert.match(
      bubbleDetail(liquidity, vault.id).confidenceNote,
      /Vault role and share of supply: verified/,
    );
    // Market volume is likewise lone in dollars beside counts.
    const market = clustersOf(freshLikeReport()).market;
    const volume = market.bubbles.find((b) => b.label === "First-24h volume");
    assert.equal(bubbleDiameterPx(volume, market), BUBBLE_NEUTRAL_DIAMETER_PX);
  });

  it("synthetic: empty cluster lays out empty; all-unmeasured pools copy is honest", () => {
    const empty = { groupId: "pools", bubbles: [], links: [], caption: "none" };
    assert.deepEqual(layoutBubbleCluster(empty, 330), {
      placements: [],
      height: 0,
    });
    const allUnmeasured = {
      groupId: "pools",
      links: [],
      caption: "",
      bubbles: [0, 1, 2].map((i) => ({
        id: `p${i}`,
        label: "venue",
        valueLabel: "unmeasured",
        valueKind: "text",
        detail: "",
        status: "unknown",
        sizeValue: null,
        sizeUnit: null,
        nodeId: null,
        subCluster: "venue",
        dashed: true,
      })),
    };
    const hint = bubbleClusterHint(allUnmeasured);
    assert.match(hint, /No pool was measured/);
    assert.ok(!/large bubble is the measured/.test(hint));
    // Many-measured wording counts the circles.
    const manyMeasured = {
      ...allUnmeasured,
      bubbles: [
        ...allUnmeasured.bubbles,
        ...[0, 1].map((i) => ({
          id: `m${i}`,
          label: "venue",
          valueLabel: "100",
          valueKind: "usd",
          detail: "",
          status: "verified",
          sizeValue: 100,
          sizeUnit: "usd",
          nodeId: null,
          subCluster: "venue",
          dashed: false,
        })),
      ],
    };
    assert.match(bubbleClusterHint(manyMeasured), /The 2 circles are measured/);
    // Venue summaries count measured precisely (mixed venue).
    assert.deepEqual(bubbleVenueSummaries(manyMeasured), [
      { venue: "venue", count: 5, measuredCount: 2 },
    ]);
  });

  it("synthetic: rank ties share a rank and the label says \u201camong shown\u201d", () => {
    const report = freshLikeReport();
    // Force a tie between two holder census shares.
    report.holder_census.distribution[3].share_of_supply_pct =
      report.holder_census.distribution[2].share_of_supply_pct;
    const wallets = clustersOf(report).wallets;
    const holders = wallets.bubbles.filter((b) => b.label === "Holder");
    const tied = holders.filter((b) => b.rankTied);
    assert.equal(tied.length, 2);
    assert.equal(tied[0].rank, tied[1].rank);
    const detail = bubbleDetail(wallets, tied[0].id);
    assert.match(detail.rankLabel, /Tied rank \d+ of 4 among the 4 holder bubbles shown/);
    // Competition ranking skips after a tie (1, 1, 3, 4 shape).
    const ranks = holders.map((b) => b.rank).sort((a, b) => a - b);
    assert.deepEqual(ranks, [1, 1, 3, 4]);
  });

  it("in-bubble text: short forms, no long single words", () => {
    const clusters = clustersOf(freshLikeReport());
    const seeded = clustersOf(jobReport());
    for (const cluster of [...Object.values(clusters), ...Object.values(seeded)]) {
      for (const bubble of cluster.bubbles) {
        const diameter = bubbleDiameterPx(bubble, cluster);
        const text = bubbleInnerText(
          bubble,
          cluster,
          Math.round(diameter * 0.78),
          bubble.valueKind === "usd" ? "$131,859.82" : bubble.valueLabel,
        );
        for (const part of [text.primary, text.secondary]) {
          if (part === null) continue;
          for (const word of part.split(" ")) {
            assert.ok(
              word.length <= 11,
              `${cluster.groupId}/${bubble.label}: "${word}" would break mid-word`,
            );
          }
        }
      }
    }
    const lock = seeded.liquidity.bubbles.find(
      (b) => b.label === "Liquidity lock",
    );
    assert.deepEqual(
      bubbleInnerText(lock, seeded.liquidity, 69, "not recorded"),
      { primary: "Lock", secondary: "no record" },
    );
    assert.match(
      bubbleDetail(seeded.liquidity, lock.id).confidenceNote,
      /Lock state unresolved/,
    );
    const creator = seeded.wallets.bubbles.find((b) => b.label === "Creator");
    assert.deepEqual(
      bubbleInnerText(creator, seeded.wallets, 69, "unknown"),
      { primary: "Creator", secondary: "unknown" },
    );
  });

  it("measured pool confidence note states verified boundary liquidity, never unmeasured", () => {
    const pools = clustersOf(freshLikeReport()).pools;
    const measured = pools.bubbles.find((b) => b.sizeValue !== null);
    // Regression: measured and identified-only pools share the
    // "bubble:pool:" id prefix; the unmeasured note must not
    // fire for the measured pumpswap pool ($131,859.82).
    assert.ok(measured.id.startsWith("bubble:pool:"));
    assert.equal(
      measured.confidenceNote,
      "Boundary liquidity measurement: verified.",
    );
    assert.ok(!/unmeasured/.test(measured.confidenceNote));
    assert.equal(
      bubbleDetail(pools, measured.id).confidenceNote,
      "Boundary liquidity measurement: verified.",
    );
    const unmeasured = pools.bubbles.find((b) => b.sizeValue === null);
    assert.equal(
      unmeasured.confidenceNote,
      "Pool identified only; its liquidity is unmeasured, so no figure is verified.",
    );
  });

  it("pools copy: zero unmeasured pools never mentions 0 squares (hint + caption)", () => {
    const mk = (id, sizeValue) => ({
      id, label: "venue", valueLabel: sizeValue === null ? "unmeasured" : "100",
      valueKind: sizeValue === null ? "text" : "usd", detail: "",
      status: sizeValue === null ? "unknown" : "verified",
      sizeValue, sizeUnit: sizeValue === null ? null : "usd",
      nodeId: null, subCluster: "venue", dashed: sizeValue === null,
    });
    const oneMeasured = { groupId: "pools", links: [], caption: "", bubbles: [mk("m0", 100)] };
    assert.match(bubbleClusterHint(oneMeasured), /every discovered pool was measured/);
    assert.ok(!/\b0 small/.test(bubbleClusterHint(oneMeasured)));
    const twoMeasured = { ...oneMeasured, bubbles: [mk("m0", 100), mk("m1", 50)] };
    assert.match(bubbleClusterHint(twoMeasured), /The 2 circles are measured pools/);
    assert.match(bubbleClusterHint(twoMeasured), /no unmeasured squares/);
    assert.ok(!/\b0 small/.test(bubbleClusterHint(twoMeasured)));
    // Caption: same edge through the real derivation with the
    // unmeasured pool-groups removed from the graph data.
    const data = deriveRelationshipGraph(freshLikeReport());
    const allMeasured = deriveBubbleClusters({
      ...data,
      nodes: data.nodes.filter((node) => node.kind !== "pool-group"),
    }).pools;
    assert.equal(allMeasured.bubbles.length, 1);
    assert.match(allMeasured.caption, /Every discovered pool was measured/);
    assert.match(allMeasured.caption, /no pool is unmeasured/);
    assert.ok(!/\b0 unmeasured/.test(allMeasured.caption));
  });

  it("detail size tag: Unmeasured only for unmeasured pools, Not sized for established facts", () => {
    const clusters = clustersOf(freshLikeReport());
    const unmeasuredPool = clusters.pools.bubbles.find(
      (b) => b.sizeValue === null,
    );
    assert.equal(
      bubbleDetail(clusters.pools, unmeasuredPool.id).sizeTag,
      "Unmeasured",
    );
    const measuredPool = clusters.pools.bubbles.find(
      (b) => b.sizeValue !== null,
    );
    assert.equal(bubbleDetail(clusters.pools, measuredPool.id).sizeTag, null);
    // Established facts with no magnitude: token centre,
    // verified signer, LP-events count.
    assert.equal(
      bubbleDetail(clusters.wallets, "bubble:token").sizeTag,
      "Not sized",
    );
    const signer = clusters.wallets.bubbles.find(
      (b) => b.label === "Creation signer",
    );
    assert.equal(bubbleDetail(clusters.wallets, signer.id).sizeTag, "Not sized");
    // LP-events count: graft the verified walk fact (same
    // shape as the hub-row test above).
    const lpReport = freshLikeReport();
    lpReport.risk_facts.push({
      id: "lp_events",
      subject: "LP events in (boundary, T]",
      classification: "VERIFIED",
      value: "Walk over (boundary, T]: complete; LP events: 0; unknown events: 0",
      evidence: "Boundary transaction",
      observed_at_utc: "2026-12-10T14:00:13Z",
      means: "Nothing was found that would change the boundary balance before T.",
      does_not_establish: "This covers only the window (boundary, T].",
    });
    const lpLiquidity = clustersOf(lpReport).liquidity;
    const lpEvents = lpLiquidity.bubbles.find(
      (b) => b.label === "LP-events walk",
    );
    assert.ok(lpEvents, "LP-events bubble present");
    assert.equal(bubbleDetail(lpLiquidity, lpEvents.id).sizeTag, "Not sized");
    // Determined lock: VERIFIED lock fact.
    const report = freshLikeReport();
    const lockFact = report.risk_facts.find(
      (fact) => fact.subject === "Liquidity lock status",
    );
    lockFact.classification = "VERIFIED";
    lockFact.value = "Locked — all LP tokens burned (LP supply 0)";
    const liquidity = clustersOf(report).liquidity;
    const lock = liquidity.bubbles.find((b) => b.label === "Liquidity lock");
    assert.equal(bubbleDetail(liquidity, lock.id).sizeTag, "Not sized");
  });

  it("venue chip label shows the measured count in words, including zero", () => {
    assert.equal(
      bubbleVenueChipLabel({ venue: "manifest", count: 3, measuredCount: 0 }),
      "manifest · 3 · none measured",
    );
    assert.equal(
      bubbleVenueChipLabel({ venue: "pumpswap", count: 1, measuredCount: 1 }),
      "pumpswap · 1 · 1 measured",
    );
    assert.equal(
      bubbleVenueChipLabel({ venue: "raydium", count: 5, measuredCount: 2 }),
      "raydium · 5 · 2 measured",
    );
    // And on the real record every zero-measured venue chip
    // says so visibly.
    const pools = clustersOf(freshLikeReport()).pools;
    for (const summary of bubbleVenueSummaries(pools)) {
      const label = bubbleVenueChipLabel(summary);
      if (summary.measuredCount === 0) assert.match(label, /none measured$/);
      else assert.match(label, new RegExp(`${summary.measuredCount} measured$`));
    }
  });

  it("layout: deterministic, inside stage, hit targets never overlap", () => {
    const clusters = clustersOf(freshLikeReport());
    for (const width of [330, 640]) {
      for (const cluster of Object.values(clusters)) {
        const first = layoutBubbleCluster(cluster, width);
        const second = layoutBubbleCluster(cluster, width);
        assert.deepEqual(first, second, `${cluster.groupId} deterministic`);
        assert.equal(first.placements.length, cluster.bubbles.length);
        assert.ok(first.height > 0);
        for (const placement of first.placements) {
          assert.ok(placement.hitDiameter >= 44, "min tap target");
          assert.ok(placement.x - placement.hitDiameter / 2 >= 0);
          assert.ok(placement.x + placement.hitDiameter / 2 <= width);
          assert.ok(placement.y - placement.hitDiameter / 2 >= 0);
          assert.ok(placement.y + placement.hitDiameter / 2 <= first.height);
        }
        for (let i = 0; i < first.placements.length; i += 1) {
          for (let j = i + 1; j < first.placements.length; j += 1) {
            const a = first.placements[i];
            const b = first.placements[j];
            const distance = Math.hypot(a.x - b.x, a.y - b.y);
            assert.ok(
              distance >= (a.hitDiameter + b.hitDiameter) / 2,
              `${cluster.groupId} @${width}: ${a.id} overlaps ${b.id}`,
            );
          }
        }
      }
    }
    // Token anchors the wallets cluster centre.
    const walletsLayout = layoutBubbleCluster(clusters.wallets, 640);
    const token = walletsLayout.placements.find(
      (placement) => placement.id === "bubble:token",
    );
    assert.equal(token.x, 320);
  });
});

async function loadComponents() {
  const source = readFileSync(GRAPH_COMPONENT, "utf8");
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.ESNext,
      target: ts.ScriptTarget.ES2022,
      jsx: ts.JsxEmit.ReactJSX,
    },
  });
  const rewritten = outputText
    .replaceAll(`from "@/lib/relationshipGraph"`, `from "./relationshipGraph.ts"`)
    .replaceAll(`from "@/lib/format"`, `from "./format.ts"`)
    .replaceAll(`from "@/lib/utils"`, `from "./utils.ts"`)
    .replaceAll(
      `from "@/components/ui/telemetry"`,
      `from "./.relationship-graph-telemetry-stub.mjs"`,
    );
  writeFileSync(
    STUB,
    "export function EyebrowLabel({ children }) { return children; }\nexport function SurfaceCard({ children }) { return children; }\nexport function ClassificationPill({ label }) { return label; }\n",
  );
  writeFileSync(TRANSPILED_GRAPH, rewritten);
  const graphModule = await import(TRANSPILED_GRAPH);

  const timelineSource = readFileSync(TIMELINE_COMPONENT, "utf8");
  const timelineTranspiled = ts.transpileModule(timelineSource, {
    compilerOptions: {
      module: ts.ModuleKind.ESNext,
      target: ts.ScriptTarget.ES2022,
      jsx: ts.JsxEmit.ReactJSX,
    },
  });
  const timelineRewritten = timelineTranspiled.outputText
    .replaceAll(`from "@/lib/relationshipGraph"`, `from "./relationshipGraph.ts"`)
    .replaceAll(`from "@/lib/format"`, `from "./format.ts"`)
    .replaceAll(
      `from "@/components/ui/telemetry"`,
      `from "./.relationship-graph-telemetry-stub.mjs"`,
    )
    .replaceAll(
      `from "next/link"`,
      `from "./.relationship-graph-link-stub.mjs"`,
    );
  writeFileSync(
    LINK_STUB,
    "import React from 'react';\nexport default function Link({ href, children, ...props }) { return React.createElement('a', { href, ...props }, children); }\n",
  );
  writeFileSync(TRANSPILED_TIMELINE, timelineRewritten);
  const timelineModule = await import(TRANSPILED_TIMELINE);
  return { ...graphModule, ...timelineModule };
}

describe("rendering — RelationshipGraph and CrossInvestigationTimeline", () => {
  it("renders the graph header, relationship labels and the unresolved list", async () => {
    const { RelationshipGraph } = await loadComponents();
    const React = (await import("react")).default;
    const { renderToStaticMarkup } = await import("react-dom/server");
    const html = renderToStaticMarkup(
      React.createElement(RelationshipGraph, { report: jobReport() }),
    );
    assert.ok(html.includes("How the investigation connects"));
    assert.ok(html.includes("boundary liquidity measured"));
    assert.ok(html.includes("identified only — never measured"));
    assert.ok(html.includes("Unresolved — 7"));
    assert.ok(html.includes("Liquidity-provider identities"));
    assert.ok(html.includes("All relationships — 13"));
    // No risk tier, no safety score, no recommendation copy.
    assert.ok(!html.includes("HIGH RISK"));
    assert.ok(!html.includes("safety score"));
  });

  it("renders the hub-and-spoke: token centre, four groups, untruncated labels", async () => {
    const { RelationshipGraph } = await loadComponents();
    const React = (await import("react")).default;
    const { renderToStaticMarkup } = await import("react-dom/server");
    const html = renderToStaticMarkup(
      React.createElement(RelationshipGraph, { report: freshLikeReport() }),
    );
    // Hub-and-spoke, not the dense SVG grid: the token centre
    // and the four grouped nodes, each with its status word.
    assert.ok(html.includes("DogWifJob"));
    assert.ok(html.includes("DEX Pools"));
    assert.ok(html.includes("Liquidity Evidence"));
    assert.ok(html.includes("Market Activity"));
    assert.ok(html.includes("Wallet Relationships"));
    assert.ok(!html.includes("Liquidity Providers"));
    // No zoomable SVG map remains: no zoom controls, no
    // data-node SVG hooks, no fixed-width overflow container.
    assert.ok(!html.includes("Zoom in"));
    assert.ok(!html.includes("Zoom out"));
    assert.ok(!html.includes("Reset map view"));
    assert.ok(!html.includes("data-node="));
    assert.ok(!html.includes("min-w-[860px]"));
    assert.ok(!html.includes("overflow-x-auto"));
    // Collapsed hub carries the scope: pools, liquidity figure
    // with its lock qualifier, market figure with its
    // completeness, wallets with provenance.
    assert.ok(html.includes("17 pools · 1 measured · 16 unmeasured"));
    assert.ok(html.includes("Boundary $131,859.82 measured · lock unknown"));
    assert.ok(
      html.includes("First-24h $903,181.48 · 16,910 trades · complete"),
    );
    assert.ok(html.includes("Creator + signer established · 4 top holders"));
    // Identity and provenance on the centre, and the served
    // conclusion — visible without expanding anything.
    assert.ok(html.includes("Inconclusive"));
    assert.ok(html.includes("Created by BjRpXg…6FeHuo"));
    assert.ok(html.includes("Creation signer 2q8oHP…LMXEBz"));
    // Full labels, venue names intact, in the navigable list
    // below the hub — the pre-fix render cut every pool-group
    // label to "… pools…" and the vault label to
    // "pool vault of the measu…".
    assert.ok(html.includes("9 identified-only pools — pump-fun"));
    assert.ok(html.includes("3 identified-only pools — manifest"));
    assert.ok(html.includes("2 identified-only pools — meteora-damm-v2"));
    assert.ok(html.includes(MEASURED_POOL));
    assert.ok(html.includes("Creation-transaction signer"));
    const freshData = deriveRelationshipGraph(freshLikeReport());
    assert.ok(
      html.includes(`All relationships — ${freshData.edges.length}`),
    );
  });

  it("renders the seeded hub collapsed: partial pools, unknown wallets, no provenance", async () => {
    const { RelationshipGraph } = await loadComponents();
    const React = (await import("react")).default;
    const { renderToStaticMarkup } = await import("react-dom/server");
    const html = renderToStaticMarkup(
      React.createElement(RelationshipGraph, { report: jobReport() }),
    );
    assert.ok(html.includes("DEX Pools"));
    assert.ok(html.includes("Liquidity Evidence"));
    assert.ok(html.includes("17 pools · 1 measured · 16 unmeasured"));
    assert.ok(
      html.includes("Boundary $131,859.82 measured · lock not recorded"),
    );
    assert.ok(
      html.includes(
        "First-24h $53,796.66 · 999 trades · partial lower bound",
      ),
    );
    assert.ok(html.includes("No wallets established"));
    assert.ok(html.includes("Creator not established in this report"));
    assert.ok(html.includes("not served"));
  });

  it("renders the cross-investigation timeline with run comparison and no carried-forward figures", async () => {
    const { CrossInvestigationTimeline } = await loadComponents();
    const React = (await import("react")).default;
    const { renderToStaticMarkup } = await import("react-dom/server");
    const html = renderToStaticMarkup(
      React.createElement(CrossInvestigationTimeline, {
        runs: [
          {
            investigationId: "aa440eb7c9ec487884b20011717af3f9",
            report: jobReport(),
          },
          {
            investigationId: "aedc562242ae468c94a22eb3a7025667",
            report: freshLikeReport(),
          },
        ],
      }),
    );
    assert.ok(html.includes("What changed between runs"));
    assert.ok(html.includes("First run"));
    assert.ok(html.includes("Latest run"));
    assert.ok(html.includes("2,858 holders"));
    assert.ok(html.includes("holders not measured in this run"));
    assert.ok(html.includes("$903,181.48"));
    assert.ok(html.includes("$53,796.66"));
    assert.ok(html.includes("Timeline across runs"));
  });
});
