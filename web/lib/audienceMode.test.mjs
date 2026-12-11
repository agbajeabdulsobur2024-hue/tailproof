/**
 * Product-wide Beginner/Professional mode (founder, 11 Dec 2026):
 * every surface has Beginner (plain, gist-first) and Professional
 * (full detail) wording; same figures; no score/safe-scam tag;
 * preference persisted and shared across pages.
 * Run: node --import ./lib/test-hooks.mjs --test lib/audienceMode.test.mjs
 */
import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  AUDIENCE_MODE_STORAGE_KEY,
  AUDIENCE_SURFACES,
  audienceCopy,
  classificationPlain,
  deriveGist,
  kpiLabel,
  parseAudienceMode,
  sectionPlainCopy,
} from "./plainLanguage.ts";

const read = (p) => readFileSync(new URL(p, import.meta.url), "utf8");

describe("surface registry", () => {
  it("covers every named surface in both modes, wording differs", () => {
    for (const surface of [
      "home","investigation","evidence-map","evidence-index","unknowns",
      "adversarial","manipulation-cost","price-verification","next-steps",
      "monitoring","settings","history","assistant","compare",
      "evidence-search","tasks","recent","classifications","detail-panel",
      "pending","signin","judge","footer","telegram",
    ]) {
      assert.ok(AUDIENCE_SURFACES.includes(surface), surface);
      const b = audienceCopy(surface, "beginner");
      const p = audienceCopy(surface, "professional");
      assert.ok(b.heading && b.lead && p.heading && p.lead, surface);
      assert.notEqual(b.lead, p.lead, surface);
    }
  });
  it("no score or safe/scam tag in either mode", () => {
    for (const surface of AUDIENCE_SURFACES) {
      for (const mode of ["beginner", "professional"]) {
        const { heading, lead } = audienceCopy(surface, mode);
        assert.doesNotMatch(`${heading} ${lead}`, /\b\d+\s*\/\s*100\b|score of/i);
        assert.doesNotMatch(heading, /^(safe|scam)\b/i);
      }
    }
  });
  it("beginner leads are plain: blind spots/next step where owed", () => {
    assert.match(audienceCopy("unknowns", "beginner").heading, /blind spots/i);
    assert.match(audienceCopy("next-steps", "beginner").heading, /what to do next/i);
    assert.match(audienceCopy("telegram", "beginner").lead, /cannot read your web/i);
    assert.match(audienceCopy("telegram", "professional").lead, /cannot read your web/i);
  });
  it("section plain copy covers every spine section", () => {
    for (const id of ["overview-section","liquidity","trading","holders",
      "relationships","evidence","risk-facts","source-disagreements",
      "adversarial-review"]) {
      const c = sectionPlainCopy(id);
      assert.ok(c?.title && c?.lead, id);
    }
    assert.equal(sectionPlainCopy("nope"), null);
  });
  it("kpi labels: beginner plain, professional unchanged, figures untouched", () => {
    assert.equal(kpiLabel("Boundary Liquidity", "beginner"), "Money in one pool");
    assert.equal(kpiLabel("Boundary Liquidity", "professional"), "Boundary Liquidity");
    assert.equal(kpiLabel("Verdict", "beginner"), "Is the proof enough?");
  });
  it("classifications explained, never reworded", () => {
    assert.match(classificationPlain("UNKNOWN"), /blind spot/i);
    assert.match(classificationPlain("VERIFIED"), /checked directly/i);
    assert.equal(classificationPlain("High risk"), null);
  });
});

describe("preference", () => {
  it("beginner default, professional only when stored", () => {
    assert.equal(parseAudienceMode(null), "beginner");
    assert.equal(parseAudienceMode("beginner"), "beginner");
    assert.equal(parseAudienceMode("professional"), "professional");
    assert.equal(parseAudienceMode("junk"), "beginner");
    assert.equal(AUDIENCE_MODE_STORAGE_KEY, "tailproof_audience_mode");
  });
  it("one provider in the shell, toggle bar on every route", () => {
    const shell = read("../components/AppShell.tsx");
    assert.match(shell, /AudienceModeProvider/);
    assert.match(shell, /AudienceModeBar/);
    const mode = read("../components/AudienceMode.tsx");
    assert.match(mode, /localStorage\.setItem\(AUDIENCE_MODE_STORAGE_KEY/);
    assert.match(mode, /AUDIENCE_MODE_EVENT/);
    assert.match(mode, /"storage"/);
    assert.match(mode, /data-audience/);
  });
  it("surfaces consume the shared mode (per-surface assertions)", () => {
    const files = {
      investigation: "../components/ReportView.tsx",
      unknowns: "../components/UnknownsPanel.tsx",
      adversarial: "../components/AdversarialSection.tsx",
      manipulation: "../components/ExecutabilitySection.tsx",
      price: "../components/DisagreementSection.tsx",
      evidenceIndex: "../components/EvidenceIndex.tsx",
      evidenceMap: "../components/InvestigationMap.tsx",
      detail: "../components/DetailPanel.tsx",
      monitoring: "../components/MonitorView.tsx",
      settings: "../components/SettingsView.tsx",
      assistant: "../components/AssistantPanel.tsx",
      home: "../app/page.tsx",
      compare: "../app/compare/page.tsx",
      evidenceSearch: "../app/evidence/page.tsx",
      tasks: "../app/tasks/page.tsx",
      recent: "../components/RecentInvestigations.tsx",
      signin: "../app/signin/page.tsx",
      judge: "../components/JudgePage.tsx",
      pending: "../components/PendingInvestigationPage.tsx",
    };
    for (const [name, path] of Object.entries(files)) {
      assert.match(read(path), /AudienceLead|useAudienceMode|AudienceKpiLabel/, name);
    }
    // Settings carries the toggle; assistant sends the mode.
    assert.match(read(files.settings), /AudienceModeToggle/);
    assert.match(read(files.assistant), /audience_mode: audience/);
    // Spine sections defer detail for Beginner, open for Professional.
    assert.match(read(files.investigation), /ModeDetail/);
    assert.match(read(files.investigation), /sectionPlainCopy/);
  });
  it("protected files untouched by this lane", () => {
    for (const path of ["../app/history/page.tsx", "../components/AppNav.tsx",
      "../components/HistoryList.tsx"]) {
      assert.doesNotMatch(read(path), /AudienceMode|audienceCopy/, path);
    }
  });
});

describe("figures identical", () => {
  it("gist figures come from the conclusion, both modes share it", () => {
    const report = {
      verdict: "INSUFFICIENT EVIDENCE", verdict_reason: "",
      identity: { name: "JOB", symbol: "JOB", pools: [] },
      liquidity_observations: [],
      conclusion: {
        assessment: "Inconclusive", direction: "not_established",
        summary: "S.", stance: "St.", confidence: { level: "limited", basis: "B." },
        meaning: { established: [], not_established: ["liquidity in the other 26 discovered pools"], why_caution: "W." },
        reasons: [], severity: [], reassuring: [], found_nothing: [],
        coverage: { pools_measured: 1, pools_discovered: 27, volume_complete: true, material_unknown_count: 2 },
        unresolved: [],
      },
    };
    const gist = deriveGist(report);
    assert.match(gist.why.join(" "), /1 of 27/);
    assert.match(gist.blindSpots, /26/);
  });
});
