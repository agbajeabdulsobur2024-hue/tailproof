/**
 * First-open onboarding (founder, 11 Dec 2026): first visit only,
 * skip counts, optional local name, Beginner default/recommended,
 * mode set through the existing product-wide provider, 4–6 tour
 * steps over real UI including the explicit toggle location.
 * Run: node --import ./lib/test-hooks.mjs --test lib/onboarding.test.mjs
 */
import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  DISPLAY_NAME_KEY,
  MODE_CHOICES,
  ONBOARDING_DONE_KEY,
  ONBOARDING_INTRO_LINES,
  ONBOARDING_PHASES,
  ONBOARDING_TOUR_STEPS,
  RECOMMENDED_MODE,
  greetingFor,
  markOnboardingDone,
  nextTourStep,
  previousTourStep,
  readDisplayName,
  sanitiseDisplayName,
  saveDisplayName,
  shouldShowOnboarding,
} from "./onboarding.ts";

const read = (p) => readFileSync(new URL(p, import.meta.url), "utf8");
const fakeStorage = () => {
  const map = new Map();
  return {
    getItem: (k) => map.get(k) ?? null,
    setItem: (k, v) => map.set(k, String(v)),
    removeItem: (k) => map.delete(k),
  };
};

describe("first visit only / skip persistence", () => {
  it("shows on first visit, never again after finish or skip", () => {
    for (const value of ["seen", "skipped"]) {
      const storage = fakeStorage();
      assert.equal(shouldShowOnboarding(storage), true);
      markOnboardingDone(value, storage);
      assert.equal(storage.getItem(ONBOARDING_DONE_KEY), value);
      assert.equal(shouldShowOnboarding(storage), false);
    }
  });
  it("no storage (SSR/blocked) never auto-shows", () => {
    assert.equal(shouldShowOnboarding(null), false);
  });
  it("flow order is intro → name → mode → tour", () => {
    assert.deepEqual([...ONBOARDING_PHASES], ["intro", "name", "mode", "tour"]);
  });
});

describe("optional name, stored locally", () => {
  it("sanitises, caps, saves, reads back, clears on empty", () => {
    const storage = fakeStorage();
    assert.equal(sanitiseDisplayName("  Ada   Lovelace "), "Ada Lovelace");
    assert.equal(sanitiseDisplayName("x".repeat(60)).length, 40);
    assert.equal(saveDisplayName(" Ada ", storage), "Ada");
    assert.equal(storage.getItem(DISPLAY_NAME_KEY), "Ada");
    assert.equal(readDisplayName(storage), "Ada");
    assert.equal(greetingFor("Ada"), "Welcome back, Ada.");
    assert.equal(saveDisplayName("  ", storage), "");
    assert.equal(readDisplayName(storage), "");
    assert.equal(greetingFor(""), null);
  });
});

describe("mode choice", () => {
  it("Beginner is the default and the recommended choice", () => {
    assert.equal(RECOMMENDED_MODE, "beginner");
    assert.deepEqual(MODE_CHOICES.map((c) => c.id), ["beginner", "professional"]);
    assert.equal(MODE_CHOICES.filter((c) => c.recommended).length, 1);
    assert.equal(MODE_CHOICES.find((c) => c.recommended).id, "beginner");
    for (const c of MODE_CHOICES) assert.ok(c.hint.length > 20);
  });
  it("component sets the existing provider, not a parallel store", () => {
    const src = read("../components/Onboarding.tsx");
    assert.match(src, /useAudienceMode/);
    assert.match(src, /setMode\(selectedMode\)/);
    assert.doesNotMatch(src, /tailproof_audience_mode/);
  });
});

describe("intro copy", () => {
  it("plain words: investigates Solana, evidence + blind spots, no fake tag", () => {
    const text = ONBOARDING_INTRO_LINES.join(" ");
    assert.match(text, /investigate Solana tokens/i);
    assert.match(text, /evidence/i);
    assert.match(text, /blind spots/i);
    assert.match(text, /never stamp a token/i);
    assert.doesNotMatch(text, /\b\d+\s*\/\s*100\b|score of/i);
  });
});

describe("guided tour steps", () => {
  it("4–6 steps covering input, gist, blind spots, evidence, monitoring, toggle", () => {
    assert.ok(ONBOARDING_TOUR_STEPS.length >= 4 && ONBOARDING_TOUR_STEPS.length <= 6);
    assert.deepEqual(ONBOARDING_TOUR_STEPS.map((s) => s.id), [
      "investigate", "conclusion", "blind-spots", "evidence", "monitoring", "mode-toggle",
    ]);
    for (const step of ONBOARDING_TOUR_STEPS) {
      assert.ok(step.title && step.body && step.anchors.length > 0, step.id);
    }
  });
  it("toggle step names its explicit location and persistence", () => {
    const toggle = ONBOARDING_TOUR_STEPS.at(-1);
    assert.match(toggle.body, /bar above the content on every page/i);
    assert.match(toggle.body, /Settings/);
    assert.match(toggle.body, /remembered/i);
    assert.match(toggle.anchors[0], /data-audience-toggle/);
  });
  it("anchors exist in the real home/shell UI", () => {
    const page = read("../app/page.tsx");
    for (const id of ["tour-mint", "tour-verdict", "tour-blind-spots", "tour-evidence", "tour-monitoring"]) {
      assert.ok(page.includes(`id="${id}"`), id);
    }
    assert.match(read("../components/AudienceMode.tsx"), /data-audience-toggle/);
    assert.match(read("../components/AudienceMode.tsx"), /data-audience-bar/);
  });
  it("next/back bounds: back floors at 0, next past last finishes", () => {
    assert.equal(previousTourStep(0), 0);
    assert.equal(previousTourStep(3), 2);
    assert.equal(nextTourStep(0, 6), 1);
    assert.equal(nextTourStep(5, 6), -1);
  });
});

describe("wiring", () => {
  it("mounted in shell inside provider; old home tour gated; replay in settings+help", () => {
    const shell = read("../components/AppShell.tsx");
    assert.match(shell, /<OnboardingMount \/>/);
    assert.ok(shell.indexOf("<AudienceModeProvider>") < shell.indexOf("<OnboardingMount />"));
    assert.match(read("../components/TourMount.tsx"), /shouldShowOnboarding/);
    assert.match(read("../components/SettingsView.tsx"), /ReplayOnboardingButton/);
    assert.match(read("../app/page.tsx"), /ReplayOnboardingButton/);
    assert.match(read("../app/page.tsx"), /OnboardingGreeting/);
  });
  it("keyboard + reduced motion + skip affordances present", () => {
    const src = read("../components/Onboarding.tsx");
    assert.match(src, /prefers-reduced-motion/);
    assert.match(src, /Escape/);
    assert.match(src, /trapTab/);
    assert.match(src, /Skip — take me straight in/);
    assert.match(src, /Skip tour/);
    assert.match(src, /aria-modal/);
  });
  it("protected files untouched by onboarding imports", () => {
    for (const f of ["../app/history/page.tsx", "../components/AppNav.tsx", "../components/HistoryList.tsx"]) {
      assert.doesNotMatch(read(f), /[Oo]nboarding/, f);
    }
  });
});
