/**
 * Unit tests for the plain-language module (web/lib/plainLanguage.ts).
 *
 * Run: node --test web/lib/plainLanguage.test.mjs
 *
 * This is a plain .mjs file on purpose: the repo has no JS test
 * framework (no vitest/jest in web/package.json), and Node 24
 * runs TypeScript directly via type stripping, so the built-in
 * node:test runner needs no new dependency — the same pattern as
 * web/lib/auth.test.mjs.
 *
 * The fixture is a minimal JOB-like report built in this file
 * (figures from the seeded JOB record: $131,859.82 EXACT,
 * 999 trades / $53,796.66 PARTIAL, 17 pools, 1 measurable
 * PumpSwap). Variants (no measurement, complete volume) are
 * derived from it by copying and changing the relevant fields,
 * so the tests prove the derivation is report-driven, not
 * hardcoded to JOB.
 */
import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  GLOSSARY,
  deriveIntro,
  findingLabelDefinitions,
  firstQuestionChip,
  guidedQuestions,
  hasHolderCensus,
  hasLargestAccounts,
  hasOwnerScan,
  hasTransferTrace,
  kpiPlainLines,
  limitationPlainLine,
  measuredCount,
  measuredPair,
  plainLine,
  priceHistorySoWhat,
  soWhatForFinding,
  soWhatForKpi,
  soWhatForSection,
  soWhatForVerdict,
  venueDisplayName,
  wordCount,
} from "./plainLanguage.ts";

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

/** Minimal JOB-like report (seeded record aa440eb7…, abridged). */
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

describe("glossary", () => {
  it("has 55 entries, each within its word limit (25, Liquidity lock 35)", () => {
    // 40 from the plan §2 audit + 8 audit-named terms the §2 list
    // missed (slice 3: venue, migration relationship, seniority
    // breakdown, exclusions, snapshot time, SOL-quote, insider
    // labels, write-once) + 4 Route 1 terms (largest token
    // accounts, mint authority, freeze authority, share of supply)
    // + 2 Route 4 terms (liquidity lock, deployer share)
    // + 1 holder-census term (long tail).
    assert.equal(GLOSSARY.length, 55);
    const terms = new Set();
    for (const entry of GLOSSARY) {
      assert.ok(entry.term.length > 0, "term must not be empty");
      assert.ok(!terms.has(entry.term), `duplicate term: ${entry.term}`);
      terms.add(entry.term);
      assert.ok(entry.plain.length > 0, `${entry.term}: plain must not be empty`);
      // R4 (43a9294) corrected the Liquidity lock definition: the
      // check now runs and reports locked / unresolved per pool,
      // so the entry must explain both outcomes — locked means
      // every LP token has been burned; unresolved means the check
      // could not determine it — which needs 35 words. The
      // 25-word cap still holds for every other entry.
      const limit = entry.term === "Liquidity lock" ? 35 : 25;
      assert.ok(
        wordCount(entry.plain) <= limit,
        `${entry.term}: plain is ${wordCount(entry.plain)} words, over the ${limit}-word limit: ${entry.plain}`,
      );
      assert.ok(entry.source.length > 0, `${entry.term}: source must be named`);
    }
  });

  it("plainLine returns the line for a known term and null otherwise", () => {
    assert.equal(
      plainLine("Boundary liquidity"),
      "The money in ONE pool at ONE moment — 24 hours after that pool was created. Not the token's total, not live, not a price.",
    );
    assert.equal(plainLine("No such term"), null);
  });

  it("plainLine resolves every term wired to a render site (glossary render coverage)", () => {
    // A typo in a term string makes plainLine return null and the
    // line silently renders nothing. These 11 are the material
    // terms the final verifier found visible on the page with no
    // plain line beside them; each now has a render site.
    for (const term of [
      "Mint",
      "Pool",
      "Vaults",
      "LP event",
      "EXACT",
      "Lower bound",
      "Reserve",
      "On-chain evidence",
      "Side gap",
      "Snapshot time",
      "SOL-quote",
    ]) {
      const line = plainLine(term);
      assert.ok(
        typeof line === "string" && line.length > 0,
        `${term}: plainLine must resolve to a plain line`,
      );
    }
  });
});

describe("report derivation", () => {
  it("measuredPair finds the PumpSwap EXACT observation on JOB", () => {
    const pair = measuredPair(jobReport());
    assert.ok(pair);
    assert.equal(pair.pool.address, JOB_POOL);
    assert.equal(pair.observation.classification, "EXACT");
    assert.equal(measuredCount(jobReport()), 1);
  });

  it("measuredPair is null when no pool was measured", () => {
    const report = jobReport();
    report.liquidity_observations = [];
    report.identity.pools = report.identity.pools.map((p) => ({
      ...p,
      measurable_candidate: false,
    }));
    assert.equal(measuredPair(report), null);
    assert.equal(measuredCount(report), 0);
  });

  it("venueDisplayName maps known programs and passes unknown ones through", () => {
    assert.equal(venueDisplayName("pumpswap"), "PumpSwap");
    assert.equal(venueDisplayName("pump.fun bonding curve"), "Pump.fun");
    assert.equal(venueDisplayName("meteora-damm-v2"), "Meteora");
    assert.equal(venueDisplayName("some-new-dex"), "some-new-dex");
    assert.equal(venueDisplayName(null), "Unknown venue");
  });
});

describe("KPI so-what lines", () => {
  it("JOB renders the plan's worked examples", () => {
    const so = soWhatForKpi(jobReport());
    assert.equal(
      so.identity,
      "So what: we are fairly sure this mint is DogWifJob, but we could not check the token's creation record, so this is as sure as we can be from the evidence we have.",
    );
    assert.equal(
      so.liquidity,
      "So what: one pool held $131,859.82 at the moment we measured it (24 hours after it was created). That is the only pool we could measure — it is not the token's total liquidity, and it is not what the pool holds now.",
    );
    assert.equal(
      so.volume,
      "So what: at least $53,796.66 changed hands in the first 24 hours. The real total is higher — our count stopped at a page limit, so this is a floor, not the full amount.",
    );
    assert.equal(
      so.coverage,
      "So what: we found 17 places this token trades, but we could measure only 1. Most of this token's trading is not visible in this report — treat every conclusion as partial.",
    );
  });

  it("no usable measurement renders the no-figure template", () => {
    const report = jobReport();
    report.liquidity_observations = [];
    const so = soWhatForKpi(report);
    assert.match(so.liquidity, /no liquidity figure could be measured/);
    assert.match(so.coverage, /we could measure only 0/);
  });

  it("complete volume renders the complete template, not the PARTIAL one", () => {
    const report = jobReport();
    report.market[0].volume_complete = true;
    const so = soWhatForKpi(report);
    assert.match(so.volume, /count is complete/);
    assert.doesNotMatch(so.volume, /floor, not the full amount/);
  });

  it("creator-complete MEDIUM identity says the creation record was checked", () => {
    const report = jobReport();
    report.creator = {
      status: "complete",
      creator: "BjRpXg6AFH2MKF6GH8iT7aTSC21UNuaJhEtCc96FeHuo",
      creation_signature:
        "eijpZFAXyeMJvgVoJGBv8x3jcb9h2gRAeZRmPb4CcLiFgN5nsfFNaEeNqedLkXAKmFwAJrHXf9snN8NBFmqCQY7",
      creation_slot: 462184814,
      creation_block_time: "2026-10-27T19:13:28Z",
    };
    const so = soWhatForKpi(report);
    assert.match(so.identity, /We checked the token's creation record/);
    assert.match(so.identity, /creator is identified in §10/);
    assert.match(
      so.identity,
      /pools have no creation signature of their own/,
    );
    assert.doesNotMatch(
      so.identity,
      /could not check the token's creation record/,
    );
  });

  it("HIGH confidence and no-market variants are honest", () => {
    const report = jobReport();
    report.identity.confidence = "HIGH";
    report.market = [];
    const so = soWhatForKpi(report);
    assert.match(so.identity, /checked the token's creation record/);
    assert.match(so.volume, /no trading was measured/);
    assert.match(so.volume, /unknown, not zero/);
  });
});

describe("KPI plain lines", () => {
  it("JOB explains each card's term or pill", () => {
    const plain = kpiPlainLines(jobReport());
    assert.match(plain.identity, /pools have no creation signature of their own/);
    assert.match(plain.liquidity, /The money in ONE pool at ONE moment/);
    assert.match(plain.volume, /lower bound/);
    assert.match(plain.coverage, /100 at a time/);
  });

  it("creator-complete MEDIUM identity never says the creation record was unchecked", () => {
    const report = jobReport();
    report.creator = { status: "complete" };
    const plain = kpiPlainLines(report);
    assert.match(
      plain.identity,
      /pools have no creation signature of their own/,
    );
    assert.doesNotMatch(plain.identity, /could not check its creation record/);
  });

  it("no market means no volume or coverage plain line", () => {
    const report = jobReport();
    report.market = [];
    const plain = kpiPlainLines(report);
    assert.equal(plain.volume, null);
    assert.equal(plain.coverage, null);
    assert.ok(plain.identity);
    assert.ok(plain.liquidity);
  });

  it("complete volume swaps the PARTIAL lines for the complete line", () => {
    const report = jobReport();
    report.market[0].volume_complete = true;
    const plain = kpiPlainLines(report);
    assert.match(plain.volume, /count is complete/);
    assert.match(plain.coverage, /count is complete/);
  });
});

describe("verdict so-what line", () => {
  it("standard verdict names no safety claim and no trade signal", () => {
    const line = soWhatForVerdict(jobReport());
    assert.match(line, /not saying whether this token is safe or risky/);
    assert.match(line, /not as a buy or sell signal/);
  });

  it("INSUFFICIENT EVIDENCE verdict renders the alternate template", () => {
    const report = jobReport();
    report.verdict = "INSUFFICIENT EVIDENCE";
    const line = soWhatForVerdict(report);
    assert.match(line, /not enough evidence/);
    assert.match(line, /the gaps listed below are the finding/);
  });
});

describe("guided questions", () => {
  it("JOB renders four report-specific questions", () => {
    const qs = guidedQuestions(jobReport());
    assert.equal(qs.length, 4);
    assert.equal(qs[0].chip, "What does 'boundary liquidity' mean here?");
    assert.equal(
      qs[0].question,
      "What does boundary liquidity mean in this investigation?",
    );
    assert.equal(qs[1].chip, "What is still unknown about this token?");
    assert.equal(
      qs[1].question,
      "What is still unknown about this token?",
    );
    assert.equal(qs[2].chip, "Why is the volume only PARTIAL?");
    assert.equal(
      qs[2].question,
      "Why is the first-24h volume only PARTIAL?",
    );
    assert.equal(qs[3].chip, "Is this the original JOB or a copy?");
    assert.equal(
      qs[3].question,
      "Is this mint the original JOB token or a copycat?",
    );
    // Every chip/question names the report's own figures or terms.
    assert.match(qs[0].question, /boundary liquidity/);
    assert.match(qs[3].chip, /JOB/);
  });

  it("no measurement swaps Q1 to the why-none variant", () => {
    const report = jobReport();
    report.liquidity_observations = [];
    const qs = guidedQuestions(report);
    assert.equal(qs[0].chip, "Why could no liquidity be measured here?");
    assert.equal(
      qs[0].question,
      "Why could no liquidity be measured in this investigation?",
    );
  });

  it("complete volume swaps Q3 to the how-much variant", () => {
    const report = jobReport();
    report.market[0].volume_complete = true;
    const qs = guidedQuestions(report);
    assert.equal(
      qs[2].chip,
      "How much trading was measured in the first 24 hours?",
    );
  });

  it("no report yields no questions; firstQuestionChip follows Q1", () => {
    assert.deepEqual(guidedQuestions(null), []);
    assert.equal(firstQuestionChip(null), null);
    assert.equal(
      firstQuestionChip(jobReport()),
      "What does 'boundary liquidity' mean here?",
    );
  });
});

describe("assistant intro", () => {
  it("JOB renders the plan's exact intro (plan §5)", () => {
    const intro = deriveIntro(jobReport());
    assert.ok(intro);
    assert.equal(
      intro.heading,
      "Summary of this investigation — DogWifJob (JOB)",
    );
    assert.equal(
      intro.lines[0],
      "This is DogWifJob. We found 17 places it trades, but we could only measure one pool — a PumpSwap pool that held $131,859.82 when we measured it, 24 hours after it was created. That figure passed every check.",
    );
    assert.equal(
      intro.lines[1],
      "In that pool's first 24 hours, at least $53,796.66 changed hands across 999 trades — but our count stopped at a page limit, so the real total is higher. We don't know by how much.",
    );
    assert.equal(
      intro.lines[2],
      "We don't know who holds this token, whether this is the original JOB or a copy, or what happened in the 16 pools we couldn't measure. Nothing here says whether the token is safe or risky.",
    );
  });

  it("null report yields no intro", () => {
    assert.equal(deriveIntro(null), null);
  });

  it("no measurement renders the no-figure templates and invents no figure", () => {
    const report = jobReport();
    report.liquidity_observations = [];
    report.identity.pools = report.identity.pools.map((p) => ({
      ...p,
      measurable_candidate: false,
    }));
    const intro = deriveIntro(report);
    assert.match(intro.lines[0], /could not measure any of them/);
    assert.match(intro.lines[0], /no liquidity figure in this report/);
    assert.match(intro.lines[1], /No trading was measured/);
    assert.match(intro.lines[1], /unknown, not zero/);
    assert.doesNotMatch(intro.lines[0], /\$/);
    assert.doesNotMatch(intro.lines[1], /\$/);
    // Line 3 still names the unknowns, now all 17 unmeasured.
    assert.match(intro.lines[2], /17 pools we couldn't measure/);
  });

  it("complete volume renders the complete template, not the PARTIAL one", () => {
    const report = jobReport();
    report.market[0].volume_complete = true;
    const intro = deriveIntro(report);
    assert.match(intro.lines[1], /and the count is complete/);
    assert.doesNotMatch(intro.lines[1], /at least/);
    assert.doesNotMatch(intro.lines[1], /page limit/);
  });

  it("a non-EXACT measurement names its label and points at §B", () => {
    const report = jobReport();
    report.liquidity_observations[0].classification = "APPROXIMATE";
    const intro = deriveIntro(report);
    assert.match(
      intro.lines[0],
      /That figure carries the APPROXIMATE label — see §B/,
    );
    assert.doesNotMatch(intro.lines[0], /passed every check/);
  });

  it("all pools measured drops the unmeasured-pools clause from line 3", () => {
    const report = jobReport();
    report.identity.pools = [report.identity.pools[0]];
    const intro = deriveIntro(report);
    assert.match(intro.lines[0], /We found 1 place it trades/);
    assert.match(
      intro.lines[2],
      /We don't know who holds this token or whether this is the original JOB or a copy\. Nothing here says/,
    );
    assert.doesNotMatch(intro.lines[2], /couldn't measure/);
  });

  it("re-derivation is byte-identical (deterministic, no LLM)", () => {
    const report = jobReport();
    assert.deepEqual(deriveIntro(report), deriveIntro(report));
  });
});

describe("finding so-what lines", () => {
  it("JOB renders the plan's worked examples (plan §3.3)", () => {
    const report = jobReport();
    const obs = report.liquidity_observations[0];
    assert.equal(
      soWhatForFinding("liquidity", report, {
        figure: obs.boundary_liquidity_usd,
        classification: "EXACT",
      }),
      "So what: the $131,859.82 figure passed every check we could run — the vaults were identified, the last trade before T was confirmed, and nothing changed the vaults in between. It is the most solid number in this report.",
    );
    assert.equal(
      soWhatForFinding("trading", report, { volumeComplete: false }),
      "So what: the trading we counted is real but incomplete. Do not compare this volume to another token's full volume — you would be comparing a partial count to a complete one.",
    );
    assert.equal(
      soWhatForFinding("pool-set", report),
      "So what: there may be more pools we could not reach. The 17 we found are the ones our sources list — not a guarantee that no others exist.",
    );
    assert.equal(
      soWhatForFinding("identity", report),
      "So what: the mint address is the token. The name 'DogWifJob' matches, but a matching name is not proof — anyone can create a token with the same name.",
    );
    assert.equal(
      soWhatForFinding("originality", report),
      "So what: we cannot tell you whether this is the original JOB or a copy. If that matters to you, check the token's creation record on Solscan before going further.",
    );
  });

  it("an unmeasured pool and an UNAVAILABLE figure render the no-figure template", () => {
    const report = jobReport();
    const line = soWhatForFinding("liquidity-unmeasured", report);
    assert.match(line, /no liquidity figure could be measured/);
    assert.match(line, /the absence is itself the finding/);
    // UNAVAILABLE carries no usable figure, even when the engine
    // computed a number — the same template applies.
    assert.equal(
      soWhatForFinding("liquidity", report, {
        figure: "131859.81",
        classification: "UNAVAILABLE",
      }),
      line,
    );
    // A liquidity finding with no figure at all falls back the same way.
    assert.equal(
      soWhatForFinding("liquidity", report, { figure: null }),
      line,
    );
  });

  it("a non-EXACT figure names its label; complete trading and unresolved identity have their own lines", () => {
    const report = jobReport();
    assert.match(
      soWhatForFinding("liquidity", report, {
        figure: "131859.81",
        classification: "APPROXIMATE",
      }),
      /carries the APPROXIMATE label/,
    );
    assert.match(
      soWhatForFinding("trading", report, { volumeComplete: true }),
      /the count is complete/,
    );
    assert.match(
      soWhatForFinding("identity", report, { unresolved: true }),
      /could not be resolved to a single token/,
    );
    assert.match(
      soWhatForFinding("trading", report, { noMarket: true }),
      /no trading was measured.*unknown, not zero/,
    );
  });
});

describe("section so-what lines", () => {
  it("JOB renders the plan's worked examples (plan §3.4)", () => {
    const report = jobReport();
    assert.equal(
      soWhatForSection("A", report),
      "So what: these unknowns are the edges of this report. A conclusion that needs any of them is not supported — and the report does not make it.",
    );
    assert.equal(
      soWhatForSection("B", report),
      "So what: the $131,859.82 is old — it is the pool's money at T, 24 hours after the pool was created, not what the pool holds now. And 16 of 17 pools have no figure at all.",
    );
    assert.equal(
      soWhatForSection("C", report),
      "So what: you cannot tell whether a few wallets own most of this token. That is the question beginners most want answered, and this report cannot answer it.",
    );
    assert.equal(
      soWhatForSection("D", report),
      "So what: the first 24 hours had at least 999 trades and $53,796.66. That is the earliest day only — it says nothing about trading since, and the total is a floor, not the full amount.",
    );
    assert.equal(
      soWhatForSection("E", report),
      "So what: nothing here shows whether any wallets are connected. Two wallets appearing in the same trade does not make them related.",
    );
    assert.equal(
      soWhatForSection("F", report),
      "So what: this is where you check a claim yourself. Start with E4 — the one measured figure — and its stored files.",
    );
    assert.equal(
      soWhatForSection("G", report),
      "So what: each fact here carries its evidence and its limit. Read the fact and its evidence — the section does not add a conclusion of its own.",
    );
    assert.equal(
      priceHistorySoWhat(),
      "So what: you cannot see whether the price went up or down. The trading total is not a price chart.",
    );
  });

  it("price-history so-what is conditional on candles, and the OHLCV glossary line drops the availability claim (D1)", () => {
    // No candles: the original wording stands.
    assert.equal(
      priceHistorySoWhat(false),
      "So what: you cannot see whether the price went up or down. The trading total is not a price chart.",
    );
    // Candles present: the line must not claim the price movement is invisible.
    assert.equal(
      priceHistorySoWhat(true),
      "So what: the hourly candles show whether the price went up or down over the first 24 hours. The trading total is not a price chart.",
    );
    assert.doesNotMatch(priceHistorySoWhat(true), /you cannot see/);
    // Glossary plain line: no availability claim, so it cannot
    // contradict the chart's available state.
    assert.equal(
      plainLine("OHLCV / price history"),
      "The price over time (open, high, low, close, volume per hour).",
    );
    assert.doesNotMatch(
      plainLine("OHLCV / price history"),
      /Not available/,
    );
    // Glossary source names both providers.
    const entry = GLOSSARY.find(
      (g) => g.term === "OHLCV / price history",
    );
    assert.match(entry.source, /CoinGecko for Raydium pools/);
    assert.match(entry.source, /GeckoTerminal for PumpSwap pools/);
    assert.doesNotMatch(entry.source, /Raydium pools only/);
  });

  it("no measurement, no market, and complete volume render their own templates", () => {
    const report = jobReport();
    report.liquidity_observations = [];
    assert.match(soWhatForSection("B", report), /no pool was measured/);
    assert.match(soWhatForSection("F", report), /Each row says what it does and does not establish/);
    report.market = [];
    assert.match(soWhatForSection("D", report), /no trading was measured/);
    const complete = jobReport();
    complete.market[0].volume_complete = true;
    assert.match(soWhatForSection("D", complete), /the first 24 hours had 999 trades and \$53,796\.66/);
    assert.doesNotMatch(soWhatForSection("D", complete), /at least/);
    assert.doesNotMatch(soWhatForSection("D", complete), /floor/);
  });
});

describe("finding label definitions", () => {
  it("defines all four labels in one line each (plan §6.5, audit 6.14)", () => {
    const defs = findingLabelDefinitions();
    assert.deepEqual(
      defs.map((d) => d.label),
      ["VERIFIED", "OBSERVED", "INFERRED", "UNKNOWN"],
    );
    assert.match(defs[0].plain, /checked against its stated source/);
    assert.match(defs[1].plain, /Seen in a retrieved record/);
    assert.match(defs[2].plain, /Reasoned from evidence/);
    assert.match(defs[3].plain, /Not established by this investigation/);
  });
});

describe("limitation plain line", () => {
  it("JOB's clean walk renders the stands-as-measured line", () => {
    const obs = jobReport().liquidity_observations[0];
    assert.equal(
      limitationPlainLine(obs),
      "In plain language: we checked every transaction that touched the pool's vaults between the last trade and the measurement moment, and nothing changed the money in between — so the figure stands as measured.",
    );
  });

  it("an incomplete walk and a walk with events render their own lines; no limitation renders null", () => {
    const incomplete = jobReport().liquidity_observations[0];
    incomplete.walk_complete = false;
    assert.match(limitationPlainLine(incomplete), /could not be completed/);
    const withEvents = jobReport().liquidity_observations[0];
    withEvents.lp_event_count = 2;
    assert.match(limitationPlainLine(withEvents), /qualified, not exact/);
    const none = jobReport().liquidity_observations[0];
    none.limitation = null;
    assert.equal(limitationPlainLine(none), null);
  });
});

describe("walkthrough tour sources (slice 4)", () => {
  it("every term stage 2 defines resolves in the glossary, byte-exact", () => {
    assert.equal(
      plainLine("Boundary liquidity"),
      "The money in ONE pool at ONE moment — 24 hours after that pool was created. Not the token's total, not live, not a price.",
    );
    assert.equal(
      plainLine("Measurable candidate / measurable"),
      "A pool our measurement method can measure. Only certain pool types qualify.",
    );
    assert.equal(
      plainLine("Identified-only"),
      "A pool we found and named, but did not measure. No liquidity figure was retrieved for it.",
    );
    assert.equal(
      plainLine("Pool"),
      "A shared pot of two tokens that buyers and sellers trade against.",
    );
  });

  it("an unknown term resolves to null, so the tour renders nothing rather than inventing a definition", () => {
    assert.equal(plainLine("No such term"), null);
  });

  it("the finding-label definitions the tour renders are the same shared source as the §A footer", () => {
    const defs = findingLabelDefinitions();
    assert.deepEqual(
      defs.map((d) => d.label),
      ["VERIFIED", "OBSERVED", "INFERRED", "UNKNOWN"],
    );
    for (const d of defs) {
      assert.equal(typeof d.plain, "string");
      assert.ok(d.plain.length > 0, `${d.label} has a definition`);
    }
  });
});

describe("Route 1 — largest token accounts", () => {
  /** JOB-like report with the Route 1 read attached. */
  function jobReportWithLargestAccounts() {
    const report = jobReport();
    report.largest_accounts = {
      observed_at_utc: "2026-12-03T11:06:37Z",
      source: "Solana RPC getTokenLargestAccounts",
      accounts: [
        {
          address: "TokVault11111111111111111111111111111111111",
          amount_raw: 264092760000,
          share_of_supply_pct: 26.4093,
          is_pool_vault: true,
          vault_label: "pool vault of the measured pool `HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8`",
        },
        {
          address: "HolderAddr2222222222222222222222222222222",
          amount_raw: 100000000000,
          share_of_supply_pct: 10.0,
          is_pool_vault: false,
          vault_label: null,
        },
      ],
      accounts_returned: 2,
      total_share_of_supply_pct: 36.4093,
      supply_known: true,
    };
    report.solana_mint = {
      supply: 1000000000000,
      decimals: 6,
      is_initialized: true,
      mint_authority: null,
      freeze_authority: null,
      account_owner: "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
    };
    return report;
  }

  it("the new glossary terms resolve to plain lines", () => {
    assert.equal(
      plainLine("Largest token accounts"),
      "The 20 accounts holding the most of this token right now. They include pool vaults, not only individual holders.",
    );
    assert.equal(
      plainLine("Mint authority"),
      "The wallet allowed to create more of this token. When none is listed, no new tokens can be minted.",
    );
    assert.equal(
      plainLine("Freeze authority"),
      "The wallet allowed to freeze token accounts so they cannot move their tokens. When none is listed, no account can be frozen.",
    );
    assert.equal(
      plainLine("Share of supply"),
      "One account's holding as a part of all tokens that exist, shown as a percentage.",
    );
  });

  it("hasLargestAccounts is true only with accounts and no error", () => {
    assert.equal(hasLargestAccounts(jobReportWithLargestAccounts()), true);
    assert.equal(hasLargestAccounts(jobReport()), false);
    const failed = jobReportWithLargestAccounts();
    failed.largest_accounts = { error: "Largest token accounts lookup failed" };
    assert.equal(hasLargestAccounts(failed), false);
    const empty = jobReportWithLargestAccounts();
    empty.largest_accounts = { accounts: [], accounts_returned: 0 };
    assert.equal(hasLargestAccounts(empty), false);
  });

  it("section C so-what names the total share and the vault caveat when populated", () => {
    const line = soWhatForSection("C", jobReportWithLargestAccounts());
    assert.match(line, /2 largest token accounts hold 36\.41% of the supply/);
    assert.match(line, /includes pool vaults/);
    assert.match(line, /total number of holders is still unknown/);
    assert.equal(
      soWhatForSection("C", jobReport()),
      "So what: you cannot tell whether a few wallets own most of this token. That is the question beginners most want answered, and this report cannot answer it.",
    );
  });

  it("the intro line 3 swaps 'who holds' for the holder-count unknown when populated", () => {
    const intro = deriveIntro(jobReportWithLargestAccounts());
    assert.ok(intro);
    assert.match(intro.lines[2], /how many holders there are in total/);
    assert.doesNotMatch(intro.lines[2], /who holds this token/);
    const plain = deriveIntro(jobReport());
    assert.match(plain.lines[2], /who holds this token/);
  });
});

describe("Holder census", () => {
  /** JOB-like report with a completed census attached. */
  function jobReportWithCensus() {
    const report = jobReport();
    report.holder_census = {
      status: "complete",
      mint: JOB_MINT,
      observed_at_utc: "2026-12-08T08:00:00Z",
      source: "Helius DAS getTokenAccounts",
      holder_count: 2819,
      account_count: 10081,
      zero_balance_account_count: 7257,
      distinct_owners_all: 10070,
      total_share_of_supply_pct: 100.0,
      top_10_share_pct: 9.9044,
      top_25_share_pct: 15.5,
      top_50_share_pct: 20.25,
      top_100_share_pct: 25.75,
      long_tail_share_pct: 74.25,
      supply_match: true,
      supply_known: true,
      non_zero_supply_sum_raw: 974087433448798,
      distribution: [],
      pages_walked: 11,
      retrieved_from: "live_walk",
      error: null,
    };
    return report;
  }

  it("the new glossary term resolves to a plain line", () => {
    assert.equal(
      plainLine("Long tail"),
      "All the smaller holders together — everyone outside the largest 100.",
    );
  });

  it("hasHolderCensus is true only for a completed census with a count", () => {
    assert.equal(hasHolderCensus(jobReportWithCensus()), true);
    assert.equal(hasHolderCensus(jobReport()), false);
    const failed = jobReportWithCensus();
    failed.holder_census = {
      status: "failed",
      mint: JOB_MINT,
      holder_count: null,
      observed_at_utc: "2026-12-08T08:00:00Z",
      error: "holder-census walk failed",
    };
    assert.equal(hasHolderCensus(failed), false);
    const incomplete = jobReportWithCensus();
    incomplete.holder_census = {
      status: "incomplete",
      mint: JOB_MINT,
      holder_count: null,
      observed_at_utc: "2026-12-08T08:00:00Z",
      error: "holder-census walk incomplete",
    };
    assert.equal(hasHolderCensus(incomplete), false);
  });

  it("hasOwnerScan is true only for a completed scan with a pool list", () => {
    const withScan = jobReportWithCensus();
    withScan.owner_scan = {
      status: "complete",
      mint: JOB_MINT,
      pools: [
        {
          address: "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8",
          dex: "pumpswap",
          in_provider_lists: true,
        },
      ],
      pool_count: 1,
      on_chain_only_count: 0,
      in_provider_lists_count: 1,
      provider_lists_complete: true,
      owners_scanned: 10070,
      batches: 101,
      census_observed_at_utc: "2026-12-08T10:00:00Z",
      observed_at_utc: "2026-12-08T10:05:00Z",
      error: null,
    };
    assert.equal(hasOwnerScan(withScan), true);
    assert.equal(hasOwnerScan(jobReport()), false);
    const failed = jobReportWithCensus();
    failed.owner_scan = {
      status: "failed",
      mint: JOB_MINT,
      pools: [],
      pool_count: 0,
      owners_scanned: 0,
      batches: 0,
      observed_at_utc: "2026-12-08T10:05:00Z",
      error: "owner scan failed",
    };
    assert.equal(hasOwnerScan(failed), false);
    const incomplete = jobReportWithCensus();
    incomplete.owner_scan = {
      status: "incomplete",
      mint: JOB_MINT,
      pools: [],
      pool_count: 0,
      owners_scanned: 0,
      batches: 0,
      observed_at_utc: "2026-12-08T10:05:00Z",
      error: "owner scan is not complete",
    };
    assert.equal(hasOwnerScan(incomplete), false);
  });

  it("hasTransferTrace is true for a complete or incomplete walked trace", () => {
    const withTrace = jobReportWithCensus();
    withTrace.transfer_trace = {
      status: "complete",
      mint: JOB_MINT,
      targets: [
        {
          wallet: "BjRpXg6AFH2MKF6GH8iT7aTSC21UNuaJhEtCc96FeHuo",
          role: "creator",
          status: "complete",
          token_accounts: [],
          transfers_found: 2,
          window_complete: true,
        },
      ],
      transfers: [],
      transfer_count: 2,
      wallets_traced: 2,
      observed_at_utc: "2026-12-08T10:05:00Z",
      error: null,
    };
    assert.equal(hasTransferTrace(withTrace), true);
    assert.equal(hasTransferTrace(jobReport()), false);
    // A walked window with 0 transfers is still populated.
    const empty = jobReportWithCensus();
    empty.transfer_trace = {
      status: "incomplete",
      mint: JOB_MINT,
      targets: [],
      transfers: [],
      transfer_count: 0,
      wallets_traced: 2,
      observed_at_utc: "2026-12-08T10:05:00Z",
      error: "transfer-trace walk incomplete",
    };
    assert.equal(hasTransferTrace(empty), true);
    const failed = jobReportWithCensus();
    failed.transfer_trace = {
      status: "failed",
      mint: JOB_MINT,
      targets: [],
      transfers: [],
      transfer_count: 0,
      wallets_traced: 0,
      observed_at_utc: "2026-12-08T10:05:00Z",
      error: "transfer-trace walk failed",
    };
    assert.equal(hasTransferTrace(failed), false);
    const notAttempted = jobReportWithCensus();
    notAttempted.transfer_trace = {
      status: "not_attempted",
      mint: JOB_MINT,
      targets: [],
      transfers: [],
      transfer_count: 0,
      wallets_traced: 0,
      observed_at_utc: "2026-12-08T10:05:00Z",
      error: "no creator was identified",
    };
    assert.equal(hasTransferTrace(notAttempted), false);
  });

  it("section E so-what names the observed transfers and keeps the relationship limit", () => {
    const withTrace = jobReportWithCensus();
    withTrace.transfer_trace = {
      status: "complete",
      mint: JOB_MINT,
      targets: [],
      transfers: [],
      transfer_count: 2,
      wallets_traced: 2,
      observed_at_utc: "2026-12-08T10:05:00Z",
      error: null,
    };
    const line = soWhatForSection("E", withTrace);
    assert.match(line, /2 direct transfer\(s\) were observed/);
    assert.match(line, /does not show that the wallets are related/);
    assert.equal(
      soWhatForSection("E", jobReport()),
      "So what: nothing here shows whether any wallets are connected. Two wallets appearing in the same trade does not make them related.",
    );
  });

  it("section C so-what names the holder count and top-10 share when populated", () => {
    const line = soWhatForSection("C", jobReportWithCensus());
    assert.match(line, /2,819 wallets hold this token/);
    assert.match(line, /top 10 hold 9\.90% of the supply/);
    assert.match(line, /one person can hold it in many wallets/);
    assert.doesNotMatch(line, /total number of holders is still unknown/);
  });

  it("the intro line 3 drops the holder clause when the census is complete", () => {
    const intro = deriveIntro(jobReportWithCensus());
    assert.ok(intro);
    assert.doesNotMatch(intro.lines[2], /how many holders there are in total/);
    assert.doesNotMatch(intro.lines[2], /who holds this token/);
  });
});

describe("Route 4 — risk-relevant facts", () => {
  it("the new glossary terms resolve to plain lines", () => {
    // R4 (43a9294): the Liquidity lock definition was corrected —
    // the check now runs, so it no longer claims the check does
    // not establish it; it defines both outcomes instead.
    assert.equal(
      plainLine("Liquidity lock"),
      "Whether a pool's LP tokens are burned or locked, so the liquidity cannot be removed. Locked means every LP token has been burned; unresolved means the check could not determine it from the available evidence.",
    );
    assert.equal(
      plainLine("Deployer share"),
      "The part of the supply held by the wallet that created the token. One wallet's holding is not the total share.",
    );
  });

  it("section G so-what states facts with evidence and no added conclusion", () => {
    assert.equal(
      soWhatForSection("G", jobReport()),
      "So what: each fact here carries its evidence and its limit. Read the fact and its evidence — the section does not add a conclusion of its own.",
    );
    assert.doesNotMatch(soWhatForSection("G", jobReport()), /safe|scam|score|tier/);
  });

  it("the stale 'no holder method exists' copy is reworded in both unpopulated spots", () => {
    // Route 1 follow-up: the method exists now; the honest
    // statement for a record with no read is that no retrieval
    // ran for this investigation. Asserted on file text because
    // the copy lives in TSX, not in the plain-language module.
    for (const file of [
      "../components/PoolCharts.tsx",
      "../components/ReportView.tsx",
    ]) {
      const text = readFileSync(new URL(file, import.meta.url), "utf8");
      assert.doesNotMatch(
        text,
        /no holder method exists in the data source/,
        `${file}: stale holder-method copy must be gone`,
      );
      assert.doesNotMatch(
        text,
        /no holder retrieval runs in the current engine/,
        `${file}: stale no-retrieval-runs copy must be gone`,
      );
      assert.match(
        text,
        /no holder retrieval ran for this investigation/i,
        `${file}: reworded copy must be present`,
      );
    }
  });
});
