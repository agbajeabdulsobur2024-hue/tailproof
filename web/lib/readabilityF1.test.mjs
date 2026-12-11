/**
 * Tests for the F1 readability lane (Phase 2, visual-check flags +
 * conclusion-block layout pass), 10 Dec 2026.
 *
 * Run: node --test web/lib/readabilityF1.test.mjs
 *
 * Same pattern as web/lib/reportViewIntro.test.mjs: a plain .mjs
 * file on the built-in node:test runner, no new dependency. There
 * is no DOM test framework in this repo, so the wiring is asserted
 * on source order and content; the visual before/after check at
 * 1440px/390px is the independent verifier's job.
 *
 * Scope guard: these tests assert LAYOUT, SPACING, WRAPPING and
 * ORDERING only. No test here asserts a change to the conclusion's
 * content, figures, wording or order of meaning (D0/D4 stand) —
 * the conclusion-order test below asserts the parts are still in
 * their original order.
 */
import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import { splitSummaryParagraphs } from "./plainLanguage.ts";

const HERE = dirname(fileURLToPath(import.meta.url));
const COMPONENTS = join(HERE, "..", "components");
const APP = join(HERE, "..", "app");

function read(rel) {
  return readFileSync(join(COMPONENTS, rel), "utf8");
}

const reportView = read("ReportView.tsx");
const investigationPage = read("InvestigationPage.tsx");
const workspace = read("InvestigationWorkspace.tsx");
const assistantPanel = read("AssistantPanel.tsx");
const spineRail = read("SpineRail.tsx");
const walkthrough = read("Walkthrough.tsx");
const assistantPage = readFileSync(
  join(APP, "assistant", "page.tsx"),
  "utf8",
);

function indexOf(haystack, needle, label) {
  const i = haystack.indexOf(needle);
  assert.ok(i !== -1, `expected to find ${label}: ${needle}`);
  return i;
}

describe("(a) KPI grid follows the column width, not the viewport", () => {
  it("ReportHeader root is a container for the grid's query", () => {
    assert.ok(
      reportView.includes(
        '<div className="@container flex flex-col gap-4 sm:gap-6">',
      ),
      "ReportHeader root carries @container (flex column for phone gist order)",
    );
  });

  it("four columns only when the column itself reaches 960px", () => {
    const gridAt = indexOf(reportView, 'id="overview"', "KPI grid");
    const gridChunk = reportView.slice(gridAt, gridAt + 400);
    assert.ok(
      gridChunk.includes("@[960px]:grid-cols-4"),
      "grid goes four-across at a 960px column",
    );
    assert.ok(
      !gridChunk.includes("lg:grid-cols-4"),
      "no viewport-based lg:grid-cols-4 remains on the grid",
    );
  });

  it("cards hug their own content instead of stretching", () => {
    const gridAt = indexOf(reportView, 'id="overview"', "KPI grid");
    const gridChunk = reportView.slice(gridAt, gridAt + 400);
    assert.ok(gridChunk.includes("items-start"), "grid uses items-start");
  });
});

describe("(b) assistant chip row wraps instead of clipping", () => {
  it("the rail chip row is a wrapping flex row, not a horizontal scroller", () => {
    const extrasAt = indexOf(
      investigationPage,
      "function AssistantRailExtras",
      "AssistantRailExtras",
    );
    const chunk = investigationPage.slice(extrasAt, extrasAt + 2200);
    assert.ok(
      chunk.includes('className="flex flex-wrap gap-1.5"'),
      "chip row wraps",
    );
    assert.ok(!chunk.includes("overflow-x-auto"), "no horizontal scroller");
    assert.ok(!chunk.includes("whitespace-nowrap"), "chips may wrap");
    assert.ok(!chunk.includes("shrink-0"), "chips are not shrink-0");
  });
});

describe("(c) plain-English summary appears once", () => {
  it("the panel gates its intro on showIntro, defaulting to shown", () => {
    assert.ok(
      assistantPanel.includes("showIntro = true,"),
      "showIntro defaults to true",
    );
    assert.ok(
      assistantPanel.includes("const showIntroBlock = showIntro && intro !== null;"),
      "intro block is gated on showIntro",
    );
    assert.ok(
      assistantPanel.includes("{showIntroBlock && intro && ("),
      "intro renders only when the gate passes",
    );
  });

  it("the guided questions render with or without the intro", () => {
    assert.ok(
      assistantPanel.includes("const guidedList ="),
      "guided list is a standalone element",
    );
    assert.ok(
      assistantPanel.includes("{!showIntroBlock && guidedList !== null && ("),
      "guided list renders on its own when the intro is hidden",
    );
  });

  it("both investigation-page panels hide the duplicated summary", () => {
    const matches = investigationPage.match(/showIntro=\{false\}/g) ?? [];
    assert.equal(
      matches.length,
      2,
      "rail panel and Dialog panel both pass showIntro={false}",
    );
  });

  it("the standalone assistant page keeps the intro (no report beside it)", () => {
    assert.ok(
      !assistantPage.includes("showIntro"),
      "standalone page does not hide the intro",
    );
    assert.ok(
      assistantPage.includes("<AssistantPanel"),
      "standalone page still renders the panel",
    );
  });

  it("the report page leads with the Beginner gist, not a duplicate intro card", () => {
    assert.ok(
      reportView.includes('id="gist"'),
      "report-page gist block exists",
    );
    assert.ok(
      !reportView.includes('id="intro"'),
      "duplicate intro card removed (11 Dec 2026 gist trim)",
    );
  });
});

describe("(d) agent strip moves up the reading order", () => {
  it("the workspace renders the strip after the header, before the spine", () => {
    const headerAt = indexOf(workspace, "<ReportHeader", "ReportHeader");
    const stripAt = indexOf(workspace, "<AgentStrip", "AgentStrip");
    const spineAt = indexOf(
      workspace,
      "xl:grid xl:grid-cols-[176px_minmax(0,1fr)]",
      "spine grid",
    );
    assert.ok(headerAt < stripAt, "strip comes after the header");
    assert.ok(stripAt < spineAt, "strip comes before the spine sections");
  });

  it("the investigation page gates the strip but no longer renders it at the bottom", () => {
    assert.ok(
      investigationPage.includes("showAgentStrip={inv.status === \"completed\" && !turnId}"),
      "page passes the unchanged gate to the workspace",
    );
    assert.ok(
      !investigationPage.includes("<AgentStrip"),
      "page no longer renders the strip itself",
    );
  });
});

describe("(e) 'A · Overview' lands on §A, not the KPI grid", () => {
  it("the rail's Overview target is the section anchor", () => {
    assert.ok(
      spineRail.includes('{ id: "overview-section", label: "A · Overview" }'),
      "SPINE_SECTIONS targets overview-section",
    );
    assert.ok(
      spineRail.includes(
        '{ id: "overview-section", letter: "A", title: "Overview", state: "populated" }',
      ),
      "SPINE_SECTIONS_META targets overview-section",
    );
    assert.ok(
      !spineRail.includes('{ id: "overview", label: "A · Overview" }'),
      "no rail entry still targets the KPI grid",
    );
  });

  it("the KPI grid keeps its own id for the evidence jump and L2 tests", () => {
    assert.ok(reportView.includes('id="overview"'), "KPI grid id unchanged");
  });
});

describe("(f) next-steps addresses wrap at 390px", () => {
  it("next-steps list items break over-long words", () => {
    const stepsAt = indexOf(reportView, 'id="next-steps"', "next-steps block");
    const chunk = reportView.slice(stepsAt, stepsAt + 1200);
    assert.ok(chunk.includes("break-words"), "step li carries break-words");
  });
});

describe("(g) mobile Ask button is a bottom bar, not a floating cover", () => {
  it("the trigger is full-width at the bottom on phones, floating on tablet", () => {
    // Assert on the trigger's own class list (the first "Ask assistant"
    // hit in the file is the explanatory comment above it).
    assert.ok(
      investigationPage.includes(
        'className="fixed inset-x-0 bottom-0 z-40 w-full justify-center ' +
          "max-sm:h-auto max-sm:rounded-none max-sm:py-4 " +
          "max-sm:[padding-bottom:calc(1rem+env(safe-area-inset-bottom))] " +
          'sm:inset-x-auto sm:right-4 sm:bottom-4 sm:w-auto xl:hidden"',
      ),
      "trigger is a bottom bar on phones, bottom-right dock on tablet",
    );
    assert.ok(
      !investigationPage.includes("max-sm:top-16"),
      "no top-docked phone trigger",
    );
  });

  it("the page reserves bottom clearance for the bar", () => {
    assert.ok(
      investigationPage.includes("max-sm:pb-20"),
      "outer container reserves 80px on phones",
    );
  });

  it("the old top-clearance spacing on the report is gone", () => {
    // The string still appears in the explanatory comment that says
    // it was removed — assert on the class it used to live in.
    assert.ok(
      !investigationPage.includes('scroll-mt-24 max-sm:pt-8'),
      "no max-sm:pt-8 on the report container",
    );
    assert.ok(
      investigationPage.includes('className="min-w-0 scroll-mt-24"'),
      "report container keeps only scroll-mt-24",
    );
  });
});

describe("(h) walkthrough never auto-opens over the conclusion", () => {
  it("no auto-show effect remains", () => {
    assert.ok(!walkthrough.includes("autoShownRef"), "no auto-show ref");
    assert.ok(!walkthrough.includes("dismissedRef"), "no dismiss ref");
    assert.ok(
      !walkthrough.includes("Once-only auto-show"),
      "no auto-show effect comment",
    );
    // The only setStage(0) calls left are deliberate opens.
    const opens = (walkthrough.match(/setStage\(0\)/g) ?? []).length;
    assert.equal(opens, 2, "setStage(0) only in reopen + openDemonstration");
  });

  it("the provider no longer takes a readiness prop for the auto-show", () => {
    assert.ok(
      !walkthrough.includes("ready: boolean;"),
      "no ready prop on the provider",
    );
    assert.ok(
      !investigationPage.includes("ready={walkthroughReady}"),
      "page no longer passes ready to the provider",
    );
  });

  it("the 'How to investigate' link is the on-demand entry", () => {
    const linkAt = indexOf(
      walkthrough,
      "export function WalkthroughReentryLink",
      "re-entry link",
    );
    const chunk = walkthrough.slice(linkAt, linkAt + 700);
    assert.ok(
      chunk.includes("const { reopen, liveData, stage } = useWalkthrough();"),
      "link gates on live data, not on seen",
    );
    assert.ok(
      chunk.includes("if (!liveData || stage !== null) return null;"),
      "link renders whenever the tour can run",
    );
  });

  it("the card no longer claims to show once", () => {
    assert.ok(
      !walkthrough.includes("this walkthrough shows once"),
      "stale 'shows once' copy removed",
    );
  });
});

describe("F1 sub-item: Assessment paragraph broken into short paragraphs", () => {
  /* The seeded JOB summary, verbatim (live API response, report
     aa440eb7) — 9 sentences, one bold wall before the split. */
  const JOB_SUMMARY =
    "Assessment: Inconclusive. DogWifJob (JOB) was identified at MEDIUM confidence. " +
    "17 pools were discovered where this token trades; 1 was measured. " +
    "One PumpSwap pool (HAUVBmNt…x4C8) held $131,859.82 in liquidity 24 hours after creation (2026-10-28T19:13:28Z), measured EXACT. " +
    "In the first 24 hours, at least $53,796.66 changed hands across 999 trades — a partial count, so the true total is higher. " +
    "Only 1 of the 17 pools discovered for this token was measured, so the liquidity figure covers one pool, not the token's total liquidity. " +
    "The first-24h volume of $53,796.66 covers 999 trades over 10 pages and stopped at a page limit, so the true total is unknown and higher. " +
    "Identity confidence is capped at MEDIUM because the pools have no creation signature of their own, so the token's identity is not fully attested. " +
    "With those questions open, the available evidence cannot support a reliable overall assessment.";

  it("the JOB summary becomes three balanced paragraphs", () => {
    const paras = splitSummaryParagraphs(JOB_SUMMARY);
    assert.equal(paras.length, 3, "9 sentences → 3 paragraphs");
    assert.ok(
      paras[0].startsWith("Assessment: Inconclusive."),
      "first paragraph opens with the assessment",
    );
    assert.ok(paras[0].endsWith("1 was measured."), "first paragraph ends at sentence 3");
    assert.ok(
      paras[1].startsWith("One PumpSwap pool"),
      "second paragraph opens with the measured figure",
    );
    assert.ok(
      paras[2].startsWith("The first-24h volume"),
      "third paragraph opens with the volume limit",
    );
  });

  it("joining the paragraphs reproduces the summary exactly", () => {
    const paras = splitSummaryParagraphs(JOB_SUMMARY);
    assert.equal(paras.join(" "), JOB_SUMMARY, "no word added, lost or reordered");
  });

  it("decimal points and shortened addresses never split", () => {
    const four =
      "One pool held $131,859.82 in liquidity 24 hours after creation. " +
      "At least $53,796.66 changed hands across 999 trades. " +
      "Only 1 of 17 pools was measured. " +
      "Identity confidence is capped at MEDIUM.";
    const paras = splitSummaryParagraphs(four);
    assert.equal(paras.length, 2, "4 sentences → 2 paragraphs");
    assert.equal(paras.join(" "), four);
    assert.ok(
      paras[0].includes("$131,859.82") && paras[0].includes("$53,796.66"),
      "figures intact in paragraph 1",
    );
    assert.ok(paras[1].includes("MEDIUM"), "paragraph 2 intact");
  });

  it("short inputs render unchanged", () => {
    assert.deepEqual(splitSummaryParagraphs("Assessment: Inconclusive."), [
      "Assessment: Inconclusive.",
    ]);
    assert.deepEqual(splitSummaryParagraphs(""), []);
    assert.deepEqual(splitSummaryParagraphs("   "), []);
  });

  it("grouping stays balanced, never a lone last sentence", () => {
    const s = (n) => `Sentence ${n}.`;
    const seven = Array.from({ length: 7 }, (_, i) => s(i + 1)).join(" ");
    assert.equal(splitSummaryParagraphs(seven).length, 3, "7 → 3 paragraphs");
    assert.deepEqual(
      splitSummaryParagraphs(seven).map((p) => p.split(". ").length),
      [3, 2, 2],
      "7 sentences group 3/2/2",
    );
    const four = Array.from({ length: 4 }, (_, i) => s(i + 1)).join(" ");
    assert.deepEqual(
      splitSummaryParagraphs(four).map((p) => p.split(". ").length),
      [2, 2],
      "4 sentences group 2/2",
    );
  });

  it("the report renders the summary through the splitter", () => {
    assert.ok(
      reportView.includes(
        "{splitSummaryParagraphs(report.conclusion.summary).map(",
      ),
      "summary renders as split paragraphs",
    );
    assert.ok(
      reportView.includes('className="space-y-3"'),
      "paragraphs have breathing room between them",
    );
  });

  it("Stance and Confidence are their own spaced sections now", () => {
    const summaryAt = indexOf(
      reportView,
      "report.conclusion.summary",
      "conclusion summary",
    );
    // R1 (7335e0a, founder D1): D4's lean is subsumed into the one
    // unified conclusion — the served conclusion carries no separate
    // `lean` key, and the direction renders from `direction`. The
    // section after Stance + Confidence is now the R1 direction
    // block, so the chunk ends at its comment, not at a lean render.
    const directionAt = indexOf(
      reportView,
      "R1 unified conclusion (founder D1",
      "R1 direction block",
    );
    const chunk = reportView.slice(summaryAt, directionAt);
    assert.ok(
      !chunk.includes('<div className="space-y-2">'),
      "no shared tight wrapper around Stance + Confidence",
    );
    assert.ok(
      chunk.includes('<span className="font-semibold text-ink">Stance: </span>'),
      "Stance wording unchanged",
    );
    assert.ok(
      chunk.includes("report.conclusion.confidence.level"),
      "Confidence still rendered",
    );
    const stanceAt = chunk.indexOf("Stance: ");
    const confidenceAt = chunk.indexOf("Confidence:");
    assert.ok(stanceAt !== -1 && confidenceAt > stanceAt, "Stance before Confidence");
  });
});

describe("conclusion-block layout pass: arrangement only, order preserved", () => {
  it("the card has breathing room between its parts", () => {
    // Assert on the card's own class list (the first id="conclusion"
    // hit is a comment; the class follows the F1 comment block).
    assert.ok(
      reportView.includes(
        'className="border-l-4 border-l-accent space-y-4 sm:space-y-6 p-4 sm:p-6"',
      ),
      "card uses responsive breathing room (compact phone, space-y-6 desktop)",
    );
  });

  it("a hairline rule separates the headline assessment from the detail", () => {
    const summaryAt = indexOf(
      reportView,
      "report.conclusion.summary",
      "conclusion summary",
    );
    // R1 (7335e0a): the lean render is gone; the direction now
    // renders via directionStatement(report.conclusion.direction).
    const leanAt = indexOf(
      reportView,
      "directionStatement(report.conclusion.direction)",
      "conclusion direction",
    );
    const chunk = reportView.slice(summaryAt, leanAt);
    assert.ok(
      chunk.includes('<hr className="border-border" />'),
      "hr follows the summary paragraphs",
    );
  });

  it("the summary reads with relaxed leading, not a dense wall", () => {
    assert.ok(
      reportView.includes(
        'className="text-base sm:text-lg font-semibold text-ink leading-relaxed"',
      ),
      "summary paragraphs use leading-relaxed",
    );
  });

  it("the parts keep their original order of meaning", () => {
    const order = [
      "report.conclusion.summary",
      "report.conclusion.stance",
      "report.conclusion.confidence.level",
      // R1 (7335e0a): lean subsumed into the unified conclusion;
      // the direction statement renders from `direction` now.
      "directionStatement(report.conclusion.direction)",
      "report.conclusion.meaning.established",
      "report.conclusion.meaning.not_established",
      "report.conclusion.meaning.why_caution",
      "report.conclusion.reasons",
      "riskStates.evidenceOfRisk",
    ];
    let prev = -1;
    for (const needle of order) {
      const at = indexOf(reportView, needle, needle);
      assert.ok(at > prev, `${needle} follows the previous part`);
      prev = at;
    }
  });

  it("no conclusion content, figure or wording was touched", () => {
    for (const needle of [
      "report.conclusion.summary",
      "{report.conclusion.stance}",
      "{report.conclusion.confidence.basis}",
      // R1 (7335e0a): the lean statement render is gone; the same
      // three direction sentences D4's lean carried now render from
      // `direction` via directionStatement.
      "{directionStatement(report.conclusion.direction)}",
      "{report.conclusion.meaning.why_caution}",
      "Evidence: {reason.evidence_refs.join(",
    ]) {
      assert.ok(reportView.includes(needle), `still renders ${needle}`);
    }
  });
});
