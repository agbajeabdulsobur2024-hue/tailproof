/**
 * Unit tests for the raw-payload citation helpers
 * (web/lib/citations.ts, insight 05).
 *
 * Run: node --test web/lib/citations.test.mjs
 *
 * Plain .mjs on purpose: the repo has no JS test framework, and
 * Node 24 runs TypeScript directly via type stripping — the same
 * pattern as web/lib/plainLanguage.test.mjs. Only the pure
 * helpers are tested here (ref parsing, URL building); the fetch
 * is exercised by the backend router tests and the live UI.
 */
import { describe, it } from "node:test";
import assert from "node:assert/strict";
import {
  citationAnchorId,
  parseEvidenceRef,
  rawPayloadApiUrl,
  rawPayloadPageUrl,
} from "./citations.ts";

describe("parseEvidenceRef", () => {
  it("parses a stored-payload ref", () => {
    const parsed = parseEvidenceRef(
      `evidence 20261203T075142Z_coingecko-token-pools-9Pq7aLAb.json sha256 ${"a".repeat(64)}`,
    );
    assert.deepEqual(parsed, {
      filename: "20261203T075142Z_coingecko-token-pools-9Pq7aLAb.json",
      sha256: "a".repeat(64),
    });
  });

  it("returns null for non-payload refs", () => {
    assert.equal(parseEvidenceRef(`boundary tx ${"5".repeat(88)}`), null);
    assert.equal(
      parseEvidenceRef(
        "pool HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8",
      ),
      null,
    );
    assert.equal(parseEvidenceRef(""), null);
  });

  it("requires a full 64-hex sha256", () => {
    assert.equal(
      parseEvidenceRef("evidence some-file.json sha256 abc123"),
      null,
    );
  });
});

describe("raw payload URLs", () => {
  it("builds the same-origin API URL for raw bytes", () => {
    assert.equal(
      rawPayloadApiUrl(
        "aa440eb7c9ec487884b20011717af3f9",
        "20261203T075142Z_coingecko-token-pools-9Pq7aLAb.json",
      ),
      "/api/investigations/aa440eb7c9ec487884b20011717af3f9/evidence/20261203T075142Z_coingecko-token-pools-9Pq7aLAb.json",
    );
  });

  it("builds the in-app viewer URL", () => {
    assert.equal(
      rawPayloadPageUrl(
        "aa440eb7c9ec487884b20011717af3f9",
        "20261203T075142Z_walk-page-HAUVBmNt-DdMN1AS2-p1.json",
      ),
      "/investigations/aa440eb7c9ec487884b20011717af3f9/evidence/20261203T075142Z_walk-page-HAUVBmNt-DdMN1AS2-p1.json",
    );
  });

  it("anchors a citation row by filename", () => {
    assert.equal(
      citationAnchorId("20261203T075142Z_x.json"),
      "evidence-20261203T075142Z_x.json",
    );
  });
});
