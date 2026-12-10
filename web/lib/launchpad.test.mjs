/**
 * Unit tests for the LaunchLab lineage derivation (web/lib/launchpad.ts).
 *
 * Run: node --import ./lib/test-hooks.mjs --test lib/launchpad.test.mjs (from web/)
 */

import { describe, it } from "node:test";
import assert from "node:assert/strict";
import {
  LAUNCHLAB_NOT_APPLICABLE,
  attestedMigrationLinks,
  launchedOnPumpFun,
  lineageSentence,
} from "./launchpad.ts";

const BONDING = "GxTmE6dZZt79NF1G67ra7dNVbHi8QhaxCftWa3kvccYJ";
const HAUV = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8";
const UNKNOWN_NOTE =
  "LaunchLab lineage is UNKNOWN: no verified linkage from a LaunchLab curve pool to a destination pool exists in the evidence available to this check. A destination is neither asserted nor ruled out.";
const NA_NOTE = "LaunchLab: Not applicable — launched on Pump.fun.";

function identity(overrides = {}) {
  return {
    mint: "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump",
    name: "DogWifJob",
    symbol: "JOB",
    decimals: 6,
    confidence: "MEDIUM",
    pools: [],
    launchpad_hint: null,
    launchpad_note: UNKNOWN_NOTE,
    token_lookup_error: null,
    pools_error: null,
    pools_complete: true,
    ...overrides,
  };
}

function pumpFunPool() {
  return {
    address: BONDING,
    name: "JOB / SOL",
    dex: "pump-fun",
    program: "pump.fun bonding curve",
    base_token_address: "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump",
    quote_token_address: "So11111111111111111111111111111111111111112",
    pool_created_at: "2026-10-27T19:13:28Z",
    fdv_usd: "3067.55",
    reserve_in_usd: "0.0",
    is_base_side: true,
    quote_is_wsol: true,
    measurable_candidate: false,
    not_measured_reason: "identified, not measured",
  };
}

describe("launchedOnPumpFun", () => {
  it("fresh record: the decided note establishes the launch", () => {
    assert.equal(
      launchedOnPumpFun(identity({ launchpad_note: NA_NOTE })),
      true,
    );
  });

  it("frozen record: the pools list establishes the launch", () => {
    assert.equal(
      launchedOnPumpFun(
        identity({ launchpad_note: UNKNOWN_NOTE, pools: [pumpFunPool()] }),
      ),
      true,
    );
  });

  it("unknown origin: UNKNOWN note and no pump.fun pool", () => {
    assert.equal(launchedOnPumpFun(identity()), false);
    assert.equal(launchedOnPumpFun(identity({ launchpad_note: null })), false);
    assert.equal(launchedOnPumpFun(null), false);
    assert.equal(launchedOnPumpFun(undefined), false);
  });

  it("quote-side pump.fun pool does not establish the launch", () => {
    const quoteOnly = { ...pumpFunPool(), is_base_side: false };
    assert.equal(
      launchedOnPumpFun(identity({ pools: [quoteOnly] })),
      false,
    );
  });
});

describe("lineageSentence", () => {
  it("pump.fun launch reads not applicable", () => {
    assert.equal(
      lineageSentence(identity({ launchpad_note: NA_NOTE })),
      "LaunchLab lineage is not applicable — launched on Pump.fun.",
    );
  });

  it("unknown origin reads UNKNOWN", () => {
    assert.equal(
      lineageSentence(identity()),
      "LaunchLab lineage is UNKNOWN.",
    );
  });
});

describe("LAUNCHLAB_NOT_APPLICABLE", () => {
  it("is the founder's decided wording", () => {
    assert.equal(
      LAUNCHLAB_NOT_APPLICABLE,
      "Not applicable — launched on Pump.fun",
    );
  });
});

describe("attestedMigrationLinks", () => {
  it("returns the links the JSON carries, empty otherwise", () => {
    const link = {
      source_pool: BONDING,
      destination_pool: HAUV,
      slot: 462184814,
      signature: "migSig",
      evidence_ref: "creation transaction migSig",
    };
    assert.deepEqual(
      attestedMigrationLinks(identity({ migration_links: [link] })),
      [link],
    );
    assert.deepEqual(attestedMigrationLinks(identity()), []);
    assert.deepEqual(attestedMigrationLinks(identity({ migration_links: null })), []);
    assert.deepEqual(attestedMigrationLinks(null), []);
  });
});
