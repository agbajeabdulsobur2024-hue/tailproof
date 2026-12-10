/**
 * Unit tests for the InvestigationMap data mapping
 * (web/components/InvestigationMap.tsx — readability programme, L4).
 *
 * Run: node --test web/lib/investigationMap.test.mjs
 *
 * Node 24 runs TypeScript directly via type stripping, but it cannot
 * import `.tsx` (JSX) — so this test transpiles the component file
 * with the repo's own TypeScript (already a devDependency, no new
 * dependency), rewrites its two `@/` imports to paths Node can
 * resolve (`@/lib/format` is real; `@/components/ui/telemetry` is
 * stubbed — the mapping under test never calls those components),
 * imports the result, and asserts the mapping against the seeded JOB
 * fixture. The transpiled file and the stub are deleted afterwards;
 * they are never committed. One test also renders the component to
 * static markup with react-dom/server to prove the header carries
 * the derived identity confidence — for that render the stubbed
 * SurfaceCard passes its children through (EyebrowLabel stays null:
 * it contributes no header text).
 *
 * The fixture is the demo JOB record (web/lib/job-fixture.json):
 * $131,859.82 EXACT in PumpSwap HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8,
 * horizon 2026-10-28T19:13:28Z; first-24h volume $903,181.48 complete
 * (16,910 trades, 172 pages); 27 pools, 1 measured; identity
 * MEDIUM resolver-only; mint
 * 9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump. Variants derived from
 * it prove the derivation is report-driven, not hardcoded to JOB.
 * (Regenerated demo record, 10 Dec 2026, R3 pointer swap — the
 * retired 3 Dec record carried $53,796.66 PARTIAL, 999 trades,
 * 10 pages, 17 pools, and no creator, transfer trace or largest
 * accounts.)
 */
import { describe, it, after } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, writeFileSync, rmSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import ts from "typescript";

const here = dirname(fileURLToPath(import.meta.url));
const COMPONENT = join(here, "..", "components", "InvestigationMap.tsx");
const TRANSPILED = join(here, ".investigation-map.transpiled.mjs");
const STUB = join(here, ".investigation-map-telemetry-stub.mjs");

after(() => {
  rmSync(TRANSPILED, { force: true });
  rmSync(STUB, { force: true });
});

async function loadMapping() {
  const source = readFileSync(COMPONENT, "utf8");
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.ESNext,
      target: ts.ScriptTarget.ES2022,
      jsx: ts.JsxEmit.ReactJSX,
    },
  });
  // The mapping's only real import is the format helpers; the
  // telemetry components are render-only and stubbed out.
  const rewritten = outputText
    .replaceAll(`from "@/lib/format"`, `from "./format.ts"`)
    .replaceAll(
      `from "@/components/ui/telemetry"`,
      `from "./.investigation-map-telemetry-stub.mjs"`,
    );
  writeFileSync(
    STUB,
    "export function EyebrowLabel() { return null; }\nexport function SurfaceCard({ children }) { return children; }\n",
  );
  writeFileSync(TRANSPILED, rewritten);
  return import(TRANSPILED);
}

function jobReport() {
  const fixture = JSON.parse(
    readFileSync(join(here, "job-fixture.json"), "utf8"),
  );
  return structuredClone(fixture.report);
}

describe("deriveInvestigationMap — demo JOB record", () => {
  it("maps token, counts and the measured pool from the JSON", async () => {
    const { deriveInvestigationMap } = await loadMapping();
    const { formatUsd } = await import("./format.ts");
    const data = deriveInvestigationMap(jobReport());

    assert.equal(data.token.name, "DogWifJob");
    assert.equal(data.token.symbol, "JOB");
    assert.equal(
      data.token.mint,
      "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump",
    );
    assert.equal(data.token.confidence, "MEDIUM");

    assert.equal(data.totalPools, 27);
    assert.equal(data.measuredPools.length, 1);
    const [measured] = data.measuredPools;
    assert.equal(
      measured.address,
      "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8",
    );
    assert.equal(measured.dex, "pumpswap");
    assert.equal(measured.classification, "EXACT");
    assert.equal(
      measured.boundaryLiquidityUsd,
      "131859.8152311924669298374029",
    );
    assert.equal(formatUsd(measured.boundaryLiquidityUsd), "$131,859.82");
    assert.equal(measured.horizonIso, "2026-10-28T19:13:28Z");
    assert.equal(measured.lpEventCount, 0);
    assert.equal(measured.unknownEventCount, 0);
    assert.equal(measured.walkComplete, true);
  });

  it("groups the 26 identified-only pools by their verbatim reason", async () => {
    const { deriveInvestigationMap } = await loadMapping();
    const report = jobReport();
    const data = deriveInvestigationMap(report);

    const unmeasured = data.unmeasuredGroups.flatMap((g) => g.pools);
    assert.equal(unmeasured.length, 26);
    assert.equal(data.totalPools - data.measuredPools.length, 26);
    // Six distinct reasons in the fixture: five per-dex
    // outside-scope reasons plus the quote-asset reason.
    assert.equal(data.unmeasuredGroups.length, 6);
    const reasons = new Set(
      report.identity.pools
        .map((p) => p.not_measured_reason)
        .filter(Boolean),
    );
    for (const group of data.unmeasuredGroups) {
      assert.ok(
        reasons.has(group.reason),
        `reason is verbatim from the report: ${group.reason}`,
      );
    }
    const quoteAsset = data.unmeasuredGroups.find((g) =>
      g.reason.includes("quote asset"),
    );
    assert.equal(quoteAsset.pools.length, 18);
    // No measured pool appears among the unmeasured groups.
    assert.ok(
      !unmeasured.some(
        (p) => p.address === "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8",
      ),
    );
  });

  it("maps the first-24h market window for the measured pool only", async () => {
    const { deriveInvestigationMap } = await loadMapping();
    const { formatUsd } = await import("./format.ts");
    const data = deriveInvestigationMap(jobReport());

    assert.ok(data.market);
    assert.equal(
      data.market.pool,
      "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8",
    );
    assert.equal(formatUsd(data.market.volumeUsd), "$903,181.48");
    assert.equal(data.market.volumeComplete, true);
    assert.equal(data.market.tradeCount, 16910);
    assert.equal(data.market.pagesFetched, 172);
    assert.equal(data.market.fromIso, "2026-10-27T19:13");
    assert.equal(data.market.toIso, "2026-10-28T19:13:28Z");
  });

  it("reports wallet relationships as recorded on the demo record", async () => {
    const { deriveInvestigationMap } = await loadMapping();
    const data = deriveInvestigationMap(jobReport());

    assert.equal(data.wallets.creatorPresent, true);
    assert.equal(data.wallets.creatorStatus, "complete");
    assert.equal(
      data.wallets.creatorAddress,
      "BjRpXg6AFH2MKF6GH8iT7aTSC21UNuaJhEtCc96FeHuo",
    );
    assert.equal(data.wallets.transferTracePresent, true);
    assert.equal(data.wallets.transferTraceStatus, "complete");
    assert.equal(data.wallets.transferCount, 26);
    assert.equal(data.wallets.walletsTraced, 2);
    assert.equal(data.wallets.largestAccountsPresent, true);
    assert.equal(data.wallets.largestAccountCount, 20);
    assert.equal(data.wallets.vaultCount, 1);
  });

  it("builds the pool-created → T → generated timeline from the JSON", async () => {
    const { deriveInvestigationMap } = await loadMapping();
    const data = deriveInvestigationMap(jobReport());

    assert.deepEqual(
      data.timeline.map((event) => event.key),
      ["pool-created", "horizon", "generated"],
    );
    assert.deepEqual(
      data.timeline.map((event) => event.iso),
      [
        "2026-10-27T19:13:28Z",
        "2026-10-28T19:13:28Z",
        "2026-12-10T18:28:00Z",
      ],
    );
    assert.match(data.timeline[0].detail, /pumpswap/);
    assert.match(data.timeline[1].detail, /EXACT/);
  });

  it("carries no mockup placeholder figure, address or label", async () => {
    const { deriveInvestigationMap } = await loadMapping();
    const data = deriveInvestigationMap(jobReport());
    const rendered = JSON.stringify(data);

    assert.ok(!rendered.includes("325,720.23"), "no invented volume");
    assert.ok(!rendered.includes("0x7f3e"), "no Ethereum-style address");
    assert.ok(!rendered.includes("Liquidity Providers"));
    assert.ok(!rendered.includes("Verified"));
  });

  it("renders the derived identity confidence in the token header", async () => {
    const { InvestigationMap } = await loadMapping();
    const React = (await import("react")).default;
    const { renderToStaticMarkup } = await import("react-dom/server");
    const html = renderToStaticMarkup(
      React.createElement(InvestigationMap, { report: jobReport() }),
    );

    // The derived value, not a hardcoded string: the header carries
    // whatever confidence the report records.
    assert.ok(
      html.includes(
        "DogWifJob (JOB) — MEDIUM confidence — 27 pools found, 1 measured, 26 identified only.",
      ),
      `header carries the derived confidence: ${html.slice(0, 400)}`,
    );
  });

  it("renders no confidence phrase when the report records none", async () => {
    const { InvestigationMap } = await loadMapping();
    const React = (await import("react")).default;
    const { renderToStaticMarkup } = await import("react-dom/server");
    const report = jobReport();
    report.identity.confidence = null;
    const html = renderToStaticMarkup(
      React.createElement(InvestigationMap, { report }),
    );

    assert.ok(!html.includes("confidence"));
    assert.ok(
      html.includes(
        "DogWifJob (JOB) — 27 pools found, 1 measured, 26 identified only.",
      ),
    );
  });
});

describe("deriveInvestigationMap — report-driven variants", () => {
  it("no measurement: 0 of 27 measured, no market window, no horizon event", async () => {
    const { deriveInvestigationMap } = await loadMapping();
    const report = jobReport();
    report.liquidity_observations = [];
    report.market = [];
    const data = deriveInvestigationMap(report);

    assert.equal(data.measuredPools.length, 0);
    assert.equal(data.unmeasuredGroups.flatMap((g) => g.pools).length, 27);
    assert.equal(data.market, null);
    assert.deepEqual(
      data.timeline.map((event) => event.key),
      ["pool-created", "generated"],
    );
  });

  it("complete volume: the window reports complete", async () => {
    const { deriveInvestigationMap } = await loadMapping();
    const report = jobReport();
    report.market[0].volume_complete = true;
    const data = deriveInvestigationMap(report);

    assert.equal(data.market.volumeComplete, true);
  });

  it("recorded wallets: creator, trace and largest accounts surface", async () => {
    const { deriveInvestigationMap } = await loadMapping();
    const report = jobReport();
    report.creator = {
      status: "complete",
      mint: report.mint,
      creator: "CreatorWallet11111111111111111111111111111111",
    };
    report.transfer_trace = {
      status: "complete",
      transfer_count: 3,
      wallets_traced: 2,
    };
    report.largest_accounts = {
      accounts: [
        {
          address: "Vault11111111111111111111111111111111111111",
          amount_raw: 1,
          share_of_supply_pct: 1,
          is_pool_vault: true,
          vault_label: "PumpSwap SOL vault",
        },
        {
          address: "Holder111111111111111111111111111111111111",
          amount_raw: 1,
          share_of_supply_pct: 1,
          is_pool_vault: false,
          vault_label: null,
        },
      ],
    };
    const data = deriveInvestigationMap(report);

    assert.equal(data.wallets.creatorPresent, true);
    assert.equal(
      data.wallets.creatorAddress,
      "CreatorWallet11111111111111111111111111111111",
    );
    assert.equal(data.wallets.transferTracePresent, true);
    assert.equal(data.wallets.transferCount, 3);
    assert.equal(data.wallets.walletsTraced, 2);
    assert.equal(data.wallets.largestAccountCount, 2);
    assert.equal(data.wallets.vaultCount, 1);
    assert.deepEqual(data.wallets.vaultLabels, ["PumpSwap SOL vault"]);
  });

  it("incomplete creator: address is never presented as established", async () => {
    const { deriveInvestigationMap } = await loadMapping();
    const report = jobReport();
    report.creator = {
      status: "incomplete",
      mint: report.mint,
      creator: "CreatorWallet11111111111111111111111111111111",
    };
    const data = deriveInvestigationMap(report);

    assert.equal(data.wallets.creatorPresent, true);
    assert.equal(data.wallets.creatorStatus, "incomplete");
    assert.equal(data.wallets.creatorAddress, null);
  });
});
