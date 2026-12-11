/**
 * Unit tests for price formatting (web/lib/format.ts).
 *
 * Regression guard: monitoring observations rendered sub-cent
 * token prices through formatUsd, which showed "$0.00" for a
 * real price. formatPriceUsd keeps sub-cent precision; missing
 * data stays "Unknown", never $0.
 *
 * Run: node --import ./lib/test-hooks.mjs --test lib/format.test.mjs (from web/)
 */

import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { formatPriceUsd } from "./format.ts";

describe("formatPriceUsd", () => {
  it("missing price stays Unknown", () => {
    assert.equal(formatPriceUsd(null), "Unknown");
    assert.equal(formatPriceUsd(undefined), "Unknown");
    assert.equal(formatPriceUsd(""), "Unknown");
    assert.equal(formatPriceUsd("not-a-number"), "Unknown");
  });

  it("sub-cent price keeps its precision, never $0.00", () => {
    assert.equal(formatPriceUsd("0.0031"), "$0.0031");
    assert.equal(formatPriceUsd(0.00012345), "$0.00012345");
  });

  it("tiny price uses exponential notation", () => {
    assert.equal(formatPriceUsd("0.0000123"), "$1.23e-5");
  });

  it("dollar-and-up price trims to 4 decimals", () => {
    assert.equal(formatPriceUsd("12.345678"), "$12.3457");
    assert.equal(formatPriceUsd(0), "$0");
  });
});
