/**
 * Unit tests for the /compare share link (web/lib/compareLink.ts).
 *
 * Regression guard for React hydration error #418 on
 * /compare?a=&b=: the server render has no origin and must yield
 * no link (so the first client render matches it exactly); the
 * link appears only once the browser origin is known, after
 * hydration (CompareView reads it via useSyncExternalStore with
 * an empty server snapshot).
 *
 * Run: node --import ./lib/test-hooks.mjs --test lib/compareLink.test.mjs (from web/)
 */

import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { buildCompareUrl } from "./compareLink.ts";

const A = "7d9b7560e66d43beaeb0bc0062ca3cdb";
const B = "aa440eb7c9ec487884b20011717af3f9";

describe("buildCompareUrl", () => {
  it("server / pre-hydration (no origin) yields no link", () => {
    assert.equal(buildCompareUrl("", A, B), "");
  });

  it("missing slot yields no link", () => {
    assert.equal(buildCompareUrl("https://example.test", null, B), "");
    assert.equal(buildCompareUrl("https://example.test", A, null), "");
  });

  it("browser origin yields the shareable deep link", () => {
    assert.equal(
      buildCompareUrl("https://example.test", A, B),
      `https://example.test/compare?a=${A}&b=${B}`,
    );
  });

  it("ids are URL-encoded", () => {
    assert.equal(
      buildCompareUrl("https://example.test", "a b", "c&d"),
      "https://example.test/compare?a=a%20b&b=c%26d",
    );
  });
});
