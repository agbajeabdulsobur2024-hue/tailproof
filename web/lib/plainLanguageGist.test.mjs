/**
 * Tests for the Beginner gist + Beginner/Professional toggle
 * (Michael feedback, 11 Dec 2026).
 *
 * Run: node --import ./lib/test-hooks.mjs --test lib/plainLanguageGist.test.mjs
 * (from web/)
 *
 * Fixtures mirror the three live records audited for this lane
 * (JOB demo 7d9b7560…, CASH dc5def94…, mSOL 67854da0…): same
 * assessments, coverage and severity findings. The gist must lead
 * in plain words, keep assessment apart from verdict, copy its
 * figures from the conclusion (never invent one), and the toggle
 * must default to Beginner and remember the choice locally.
 */
import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  AUDIENCE_MODE_STORAGE_KEY,
  deriveGist,
  parseAudienceMode,
} from "./plainLanguage.ts";

function report({ symbol, assessment, verdict, measured, discovered, severity, reassuring, notEstablished, unresolved }) {
  return {
    verdict,
    verdict_reason: "",
    identity: { name: symbol, symbol, pools: [] },
    liquidity_observations: [],
    conclusion: {
      assessment,
      direction: "not_established",
      summary: "Full detail summary.",
      stance: "Stance.",
      confidence: { level: "limited", basis: "Basis." },
      meaning: {
        established: [],
        not_established: notEstablished,
        why_caution: "Why.",
      },
      reasons: [],
      severity,
      reassuring: reassuring.map((text) => ({ text, evidence_refs: [] })),
      found_nothing: [],
      coverage: {
        pools_measured: measured,
        pools_discovered: discovered,
        volume_complete: true,
        material_unknown_count: 2,
      },
      unresolved,
    },
  };
}

const JOB = () =>
  report({
    symbol: "JOB",
    assessment: "Inconclusive",
    verdict: "Checks run as described below; no risk conclusion is drawn.",
    measured: 1,
    discovered: 27,
    severity: [
      {
        finding:
          "Outflow-only flow among top traders (2 of 10 traders, $24,050.10 combined outflow; the source states no time window for these totals)",
        severity_class: "Significant",
        evidence_refs: [],
      },
    ],
    reassuring: [
      "The mint authority is disabled (none), so no new tokens can be created through a mint authority.",
      "The freeze authority is disabled (none), so token accounts cannot be frozen through a freeze authority.",
    ],
    notEstablished: [
      "liquidity in the other 26 discovered pools",
      "full attestation of the token's identity",
      "whether this is the original JOB or a copy",
    ],
    unresolved: ["Liquidity lock status — unknown."],
  });

const CASH = () =>
  report({
    symbol: "CASH",
    assessment: "High risk",
    verdict: "INSUFFICIENT EVIDENCE",
    measured: 0,
    discovered: 72,
    severity: [
      { finding: "Mint authority present", severity_class: "Material", evidence_refs: [] },
      { finding: "Freeze authority present", severity_class: "Material", evidence_refs: [] },
    ],
    reassuring: [],
    notEstablished: [
      "liquidity in any discovered pool",
      "full attestation of the token's identity",
      "whether this is the original CASH or a copy",
      "who holds this token",
    ],
    unresolved: [],
  });

const MSOL = () =>
  report({
    symbol: "mSOL",
    assessment: "Elevated risk",
    verdict: "INSUFFICIENT EVIDENCE",
    measured: 0,
    discovered: 289,
    severity: [
      { finding: "Mint authority present", severity_class: "Material", evidence_refs: [] },
      {
        finding: "Largest non-vault account holds 11.77% of supply",
        severity_class: "Significant",
        evidence_refs: [],
      },
    ],
    reassuring: [],
    notEstablished: [
      "liquidity in any discovered pool",
      "whether this is the original mSOL or a copy",
    ],
    unresolved: [],
  });

const FORBIDDEN_JARGON =
  /\b(attested|attestation|boundary|MEDIUM|EXACT|mechanism|deployer|material|severity|stance|liquidity|vault|mint authority|freeze authority|non-vault|outflow|Token-2022|creation signature|identity confidence)\b/i;

function gistText(gist) {
  return [gist.headline, gist.assessmentLine, ...gist.why, gist.blindSpots, gist.nextStep].join(" ");
}

describe("Beginner gist — plain lead, same conclusion", () => {
  it("JOB: cannot call it safe or risky yet, 1 of 27, blind spots, next step", () => {
    const gist = deriveGist(JOB());
    assert.equal(gist.headline, "We cannot call JOB safe or risky yet.");
    assert.match(gist.why[0], /measured 1 of 27 trading pools/);
    assert.match(gist.why[1], /2 of the top 10 traders only took money out \(\$24,050\.10/);
    assert.match(gist.blindSpots, /^Blind spots — we still cannot see/);
    assert.match(gist.blindSpots, /other 26 trading pools/);
    assert.match(gist.nextStep, /^Next step:/);
    assert.ok(gist.why.length >= 2 && gist.why.length <= 3);
  });

  it("CASH: High risk beside insufficient evidence — assessment and verdict kept apart", () => {
    const gist = deriveGist(CASH());
    assert.equal(gist.headline, "Avoid CASH — the checks found serious risks.");
    assert.match(gist.assessmentLine, /Risk check: High risk\./);
    assert.match(gist.assessmentLine, /Evidence check: not enough evidence/);
    assert.match(gist.why[1], /create new tokens/);
    assert.match(gist.why[2], /freeze people's tokens/);
  });

  it("mSOL: Elevated risk, figure copied exactly (11.77%)", () => {
    const gist = deriveGist(MSOL());
    assert.match(gist.headline, /Be very careful with mSOL/);
    assert.match(gist.why[2], /One account holds 11\.77% of all the tokens\./);
    assert.match(gist.assessmentLine, /Risk check: Elevated risk\./);
  });

  it("no forbidden jargon and no safe/scam tag in the lead", () => {
    for (const make of [JOB, CASH, MSOL]) {
      const text = gistText(deriveGist(make()));
      assert.doesNotMatch(text, FORBIDDEN_JARGON);
      assert.doesNotMatch(text, /\b(safe|scam)\b(?![^.]*\byet\b)/i);
    }
  });

  it("every figure in the gist comes from the conclusion (figures identical)", () => {
    for (const make of [JOB, CASH, MSOL]) {
      const r = make();
      const gist = deriveGist(r);
      const source = JSON.stringify(r.conclusion);
      const figures = gistText(gist).match(/\$?[\d,]+(?:\.\d+)?%?/g) ?? [];
      for (const figure of figures) {
        const bare = figure.replace(/[$,%]/g, "");
        assert.ok(
          source.includes(bare) || source.includes(figure),
          `figure ${figure} must exist in the conclusion`,
        );
      }
    }
  });

  it("no conclusion renders no gist", () => {
    assert.equal(deriveGist(null), null);
    assert.equal(deriveGist({ identity: {}, liquidity_observations: [] }), null);
  });
});

describe("Beginner/Professional toggle — default and persistence", () => {
  const source = readFileSync(
    new URL("../components/ReportView.tsx", import.meta.url),
    "utf-8",
  );
  // Product-wide mode (11 Dec 2026): the toggle/preference moved to
  // the shared AudienceMode component used by every surface.
  const modeSource = readFileSync(
    new URL("../components/AudienceMode.tsx", import.meta.url),
    "utf-8",
  );

  it("Beginner is the default; only an explicit Professional choice persists", () => {
    assert.equal(parseAudienceMode(null), "beginner");
    assert.equal(parseAudienceMode("beginner"), "beginner");
    assert.equal(parseAudienceMode("professional"), "professional");
    assert.equal(parseAudienceMode("anything-else"), "beginner");
    assert.equal(AUDIENCE_MODE_STORAGE_KEY, "tailproof_audience_mode");
    assert.ok(modeSource.includes('() => "beginner" as AudienceMode'));
  });

  it("preference is localStorage only — no account or backend call", () => {
    assert.ok(modeSource.includes("window.localStorage.getItem(AUDIENCE_MODE_STORAGE_KEY)"));
    assert.ok(modeSource.includes("window.localStorage.setItem(AUDIENCE_MODE_STORAGE_KEY, next)"));
  });

  it("toggle is labelled Beginner/Professional and gist precedes full detail", () => {
    assert.ok(modeSource.includes('aria-label="Beginner or Professional"'));
    assert.ok(modeSource.includes('label: "Beginner"'));
    assert.ok(modeSource.includes('label: "Professional"'));
    assert.ok(source.includes("<AudienceModeToggle"));
    const gistAt = source.indexOf('id="gist"');
    const detailAt = source.indexOf("Full detail — same evidence");
    const summaryAt = source.indexOf("splitSummaryParagraphs(report.conclusion.summary)");
    assert.ok(gistAt >= 0 && detailAt > gistAt && summaryAt > detailAt);
    // Professional opens the same detail Beginner folds away.
    assert.ok(source.includes('open={audience === "professional"}'));
    // Assessment pill and verdict card exist in both modes.
    assert.ok(source.includes("label={report.conclusion.assessment}"));
    assert.ok(source.includes("{report.verdict}"));
  });
});

describe("Beginner gist — guards (verification fixes)", () => {
  it("measured more than half does not say most is unseen", () => {
    const r = JOB();
    r.conclusion.coverage.pools_measured = 20;
    const gist = deriveGist(r);
    assert.match(gist.why[0], /measured 20 of 27 trading pools, so part of JOB is still unseen/);
    assert.doesNotMatch(gist.why[0], /most of JOB/);
    r.conclusion.coverage.pools_measured = 27;
    assert.match(deriveGist(r).why[0], /measured all 27 trading pools/);
  });

  it("unmapped Material finding is not silently dropped", () => {
    const r = CASH();
    r.conclusion.severity = [
      { finding: "Permanent delegate present", severity_class: "Material", evidence_refs: [] },
    ];
    const gist = deriveGist(r);
    assert.ok(
      gist.why.some((line) => /One serious check found: permanent delegate present\./.test(line)),
      gist.why.join(" | "),
    );
  });

  it("Caution with full coverage and no blind spots does not cite blind spots", () => {
    const r = report({
      symbol: "XYZ",
      assessment: "Caution advised",
      verdict: "Checks run as described below; no risk conclusion is drawn.",
      measured: 5,
      discovered: 5,
      severity: [
        { finding: "Mint authority present", severity_class: "Material", evidence_refs: [] },
      ],
      reassuring: [],
      notEstablished: [],
      unresolved: [],
    });
    const gist = deriveGist(r);
    assert.match(gist.blindSpots, /none were recorded/);
    assert.doesNotMatch(gist.nextStep, /blind spots are closed/);
    assert.match(gist.nextStep, /treat it as risky — read the full detail/);
  });

  it("insufficient evidence with partial retrieval says so, not pool money only", () => {
    const r = MSOL();
    r.verdict_reason =
      "Required data retrieval failed during this check: pool creations budget reduced from 400 to 275 by the investigation time budget; coverage for this stage is partial and resumes in a later investigation";
    const gist = deriveGist(r);
    assert.match(
      gist.assessmentLine,
      /Evidence check: not enough evidence yet — some data could not be retrieved and coverage is partial\./,
    );
  });
});
