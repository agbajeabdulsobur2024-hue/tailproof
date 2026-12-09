/**
 * Unit tests for per-claim freshness (web/lib/freshness.ts).
 *
 * Run: node --test web/lib/freshness.test.mjs
 *
 * Plain .mjs on purpose, like web/lib/auth.test.mjs: the repo
 * has no JS test framework, and Node 24 runs TypeScript directly
 * via type stripping, so the built-in node:test runner needs no
 * new dependency.
 *
 * The seeded-JOB fixture below is REAL data, not invented: the
 * five evidence entries of the live seeded JOB investigation
 * aa440eb7c9ec487884b20011717af3f9 (mint
 * 9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump), fetched from the
 * live API on 2026-12-09, with the ref strings in the exact
 * format the engine writes into liquidity-observation
 * evidence_refs ("evidence <filename> sha256 <hash>"). The
 * "fresh" case uses a synthetic recent timestamp only to pin
 * the Fresh branch — it is labelled synthetic here and is never
 * presented as a record.
 */

import { describe, it } from "node:test";
import assert from "node:assert/strict";
import {
  FRESHNESS_HOURS,
  FRESHNESS_THRESHOLD_MS,
  classifyFreshness,
  observationAgeMs,
  resolveEvidenceAsOf,
} from "./freshness.ts";

/** The seeded JOB run was generated 2026-12-03T11:06:37Z; every
 *  observation from it is stale by the morning of 2026-12-09. */
const NOW_DEC9 = new Date("2026-12-09T08:17:26Z");

/** Real evidence ledger of aa440eb7… (live API, 2026-12-09). */
const SEEDED_JOB_ENTRIES = [
  {
    filename:
      "20261203T110635Z_boundary-trade-HAUVBmNt-52uZBtUy.json",
    sha256:
      "848f027f843699f0f6ee7176cb6f775d5c2a110edf331d9add34d204a7db5e9d",
    timestamp_utc: "2026-12-03T11:06:35Z",
  },
  {
    filename: "20261203T110636Z_walk-page-HAUVBmNt-DdMN1AS2-p1.json",
    sha256:
      "37009abfb1cd86e9a2e4a7533b07adffeaf65999ad763935eb166e5861015bde",
    timestamp_utc: "2026-12-03T11:06:36Z",
  },
  {
    filename: "20261203T110636Z_walk-page-HAUVBmNt-DdMN1AS2-p2.json",
    sha256:
      "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945",
    timestamp_utc: "2026-12-03T11:06:36Z",
  },
  {
    filename: "20261203T110637Z_walk-page-HAUVBmNt-58wMRxQs-p1.json",
    sha256:
      "36220760f1d7d862bb246aaddd1efddf629ae28b72e28d350117a64d8943453f",
    timestamp_utc: "2026-12-03T11:06:37Z",
  },
  {
    filename: "20261203T110637Z_walk-page-HAUVBmNt-58wMRxQs-p2.json",
    sha256:
      "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945",
    timestamp_utc: "2026-12-03T11:06:37Z",
  },
];

/** Real engine-format refs for the seeded JOB boundary
 *  observation (report.liquidity_observations[0].evidence_refs,
 *  live API, 2026-12-09). */
const SEEDED_JOB_BOUNDARY_REFS = [
  "boundary tx 52uZBtUyRxXG1B6u9S6i7YhmW1qHZuNFtpLsbSscMjYsrK2Wq796m9Wa2bW2bFL3nCA9iug2RA4cBV8iuM1aLYp",
  "pool HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8",
  "evidence 20261203T110635Z_boundary-trade-HAUVBmNt-52uZBtUy.json sha256 848f027f843699f0f6ee7176cb6f775d5c2a110edf331d9add34d204a7db5e9d",
  "evidence 20261203T110636Z_walk-page-HAUVBmNt-DdMN1AS2-p1.json sha256 37009abfb1cd86e9a2e4a7533b07adffeaf65999ad763935eb166e5861015bde",
  "evidence 20261203T110636Z_walk-page-HAUVBmNt-DdMN1AS2-p2.json sha256 4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945",
  "evidence 20261203T110637Z_walk-page-HAUVBmNt-58wMRxQs-p1.json sha256 36220760f1d7d862bb246aaddd1efddf629ae28b72e28d350117a64d8943453f",
  "evidence 20261203T110637Z_walk-page-HAUVBmNt-58wMRxQs-p2.json sha256 4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945",
];

describe("freshness horizon", () => {
  it("is 24 hours, the backend report-freshness horizon", () => {
    assert.equal(FRESHNESS_HOURS, 24);
    assert.equal(FRESHNESS_THRESHOLD_MS, 24 * 60 * 60 * 1000);
  });
});

describe("classifyFreshness", () => {
  it("is Fresh within 24 hours (synthetic recent timestamp)", () => {
    assert.equal(
      classifyFreshness("2026-12-09T07:17:26Z", NOW_DEC9),
      "fresh",
    );
  });

  it("accepts a numeric `now` as epoch milliseconds (Date.now())", () => {
    // D1: a numeric now was stringified, so new Date("1765268246000")
    // was Invalid Date and every claim read "unknown". A number is
    // epoch ms, the same form Date.now() returns.
    assert.equal(
      classifyFreshness("2026-12-09T07:17:26Z", NOW_DEC9.getTime()),
      "fresh",
    );
    assert.equal(
      observationAgeMs("2026-12-09T07:17:26Z", NOW_DEC9.getTime()),
      60 * 60 * 1000,
    );
  });

  it("is Fresh at exactly 24 hours: only older than the horizon is stale", () => {
    assert.equal(
      classifyFreshness("2026-12-08T08:17:26Z", NOW_DEC9),
      "fresh",
    );
  });

  it("is Stale one second past 24 hours", () => {
    assert.equal(
      classifyFreshness("2026-12-08T08:17:25Z", NOW_DEC9),
      "stale",
    );
  });

  it("is Stale for the seeded JOB run on 9 Dec (6 days old)", () => {
    assert.equal(
      classifyFreshness("2026-12-03T11:06:37Z", NOW_DEC9),
      "stale",
    );
  });

  it("is unknown when no time was recorded — never guessed", () => {
    for (const missing of [null, undefined, ""]) {
      assert.equal(classifyFreshness(missing, NOW_DEC9), "unknown");
    }
  });

  it("is unknown for an unparseable timestamp — never stale on bad input", () => {
    assert.equal(
      classifyFreshness("not-a-timestamp", NOW_DEC9),
      "unknown",
    );
  });

  it("clamps a future timestamp to Fresh (clock skew is not negative age)", () => {
    assert.equal(
      classifyFreshness("2026-12-09T09:00:00Z", NOW_DEC9),
      "fresh",
    );
    assert.equal(observationAgeMs("2026-12-09T09:00:00Z", NOW_DEC9), 0);
  });
});

describe("resolveEvidenceAsOf", () => {
  it("resolves the seeded JOB boundary refs to the earliest retrieval time", () => {
    assert.equal(
      resolveEvidenceAsOf(SEEDED_JOB_BOUNDARY_REFS, SEEDED_JOB_ENTRIES),
      "2026-12-03T11:06:35Z",
    );
  });

  it("the seeded JOB boundary as-of classifies Stale on 9 Dec", () => {
    const asOf = resolveEvidenceAsOf(
      SEEDED_JOB_BOUNDARY_REFS,
      SEEDED_JOB_ENTRIES,
    );
    assert.equal(classifyFreshness(asOf, NOW_DEC9), "stale");
  });

  it("matches by sha256 when the ref names no filename", () => {
    assert.equal(
      resolveEvidenceAsOf(
        [
          "evidence sha256 37009abfb1cd86e9a2e4a7533b07adffeaf65999ad763935eb166e5861015bde",
        ],
        SEEDED_JOB_ENTRIES,
      ),
      "2026-12-03T11:06:36Z",
    );
  });

  it("returns null for refs that name no stored file (pool address, tx hash, prose)", () => {
    assert.equal(
      resolveEvidenceAsOf(
        [
          "pool HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8",
          "boundary tx 52uZBtUyRxXG1B6u9S6i7YhmW1qHZuNFtpLsbSscMjYsrK2Wq796m9Wa2bW2bFL3nCA9iug2RA4cBV8iuM1aLYp",
          "token→pools response for this mint",
          "pool addresses listed in §2",
        ],
        SEEDED_JOB_ENTRIES,
      ),
      null,
    );
  });

  it("returns null with no refs, no ledger, or no match — never invents a time", () => {
    assert.equal(resolveEvidenceAsOf([], SEEDED_JOB_ENTRIES), null);
    assert.equal(resolveEvidenceAsOf(null, SEEDED_JOB_ENTRIES), null);
    assert.equal(
      resolveEvidenceAsOf(SEEDED_JOB_BOUNDARY_REFS, []),
      null,
    );
    assert.equal(
      resolveEvidenceAsOf(SEEDED_JOB_BOUNDARY_REFS, null),
      null,
    );
    assert.equal(
      resolveEvidenceAsOf(
        ["evidence 20261203T110635Z_boundary-trade-HAUVBmNt-52uZBtUy.json sha256 848f027f843699f0f6ee7176cb6f775d5c2a110edf331d9add34d204a7db5e9d"],
        [
          {
            filename: "other.json",
            sha256:
              "0000000000000000000000000000000000000000000000000000000000000000",
            timestamp_utc: "2026-12-03T11:06:35Z",
          },
        ],
      ),
      null,
    );
  });

  it("skips ledger entries with no recorded timestamp instead of imputing one", () => {
    assert.equal(
      resolveEvidenceAsOf(
        [
          "evidence 20261203T110635Z_boundary-trade-HAUVBmNt-52uZBtUy.json sha256 848f027f843699f0f6ee7176cb6f775d5c2a110edf331d9add34d204a7db5e9d",
        ],
        [
          {
            filename:
              "20261203T110635Z_boundary-trade-HAUVBmNt-52uZBtUy.json",
            sha256:
              "848f027f843699f0f6ee7176cb6f775d5c2a110edf331d9add34d204a7db5e9d",
          },
        ],
      ),
      null,
    );
  });

  it("takes the earliest of several matched retrievals (oldest supporting evidence binds)", () => {
    assert.equal(
      resolveEvidenceAsOf(
        [
          "evidence a.json sha256 aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
          "evidence b.json sha256 bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
        ],
        [
          {
            filename: "a.json",
            sha256:
              "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            timestamp_utc: "2026-12-09T07:00:00Z",
          },
          {
            filename: "b.json",
            sha256:
              "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
            timestamp_utc: "2026-12-09T06:00:00Z",
          },
        ],
      ),
      "2026-12-09T06:00:00Z",
    );
  });
});
