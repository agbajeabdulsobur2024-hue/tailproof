/**
 * Unit tests for the objective form (web/lib/api.ts
 * `startAgentInvestigation` + web/components/MintForm.tsx).
 *
 * Run: node --import ./lib/test-hooks.mjs --test lib/objective-form.test.mjs  (from web/)
 *
 * Plain .mjs on purpose: the repo has no JS test framework, and
 * Node 24 runs TypeScript directly via type stripping — the same
 * pattern as web/lib/plainLanguage.test.mjs.
 *
 * The objective form (missing integration #1 from the
 * autonomous-runtime acceptance check, final direction §2): the
 * mint form accepts an optional plain-language investigation
 * objective, and `startAgentInvestigation` sends it verbatim as
 * the `message` to POST /api/assistant, so the runtime
 * interprets it as the investigation objective instead of the
 * canned `Investigate <mint>`. With no objective typed, the
 * canned message is sent, exactly as before.
 *
 * These tests stub global fetch and assert the request body —
 * they prove what the form submits. That the runtime interprets
 * such a message as an objective was already proven live by the
 * autonomous-runtime acceptance lane, which posted a verbatim
 * objective through the same endpoint and payload shape.
 */
import { describe, it, beforeEach, afterEach } from "node:test";
import assert from "node:assert/strict";
import { startAgentInvestigation } from "./api.ts";

const MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump";

const TURN = {
  turn_id: "turn-test-1",
  session_id: "session-test-1",
  message: "Investigate " + MINT,
  state: "running",
};

let captured = null;
let realFetch = null;

function stubFetch() {
  realFetch = globalThis.fetch;
  captured = null;
  globalThis.fetch = async (url, init) => {
    captured = { url, init, body: JSON.parse(init.body) };
    return new Response(JSON.stringify(TURN), {
      status: 202,
      headers: { "Content-Type": "application/json" },
    });
  };
}

describe("startAgentInvestigation objective", () => {
  beforeEach(stubFetch);
  afterEach(() => {
    globalThis.fetch = realFetch;
  });

  it("sends a typed objective verbatim as the message", async () => {
    const objective =
      "Investigate this token. I want to understand whether it is legitimate, where its liquidity comes from, what is happening in its market, and anything unusual about its on-chain activity.";
    await startAgentInvestigation(MINT, { objective });
    assert.equal(captured.url, "/api/assistant");
    assert.equal(captured.init.method, "POST");
    assert.equal(captured.body.message, objective);
    assert.equal(captured.body.mint, MINT);
    assert.equal(captured.body.async_turn, true);
  });

  it("trims a surrounding-whitespace objective", async () => {
    await startAgentInvestigation(MINT, {
      objective: "  What is happening with its liquidity?  ",
    });
    assert.equal(
      captured.body.message,
      "What is happening with its liquidity?",
    );
  });

  it("sends the canned Investigate <mint> with no objective", async () => {
    await startAgentInvestigation(MINT, {});
    assert.equal(captured.body.message, `Investigate ${MINT}`);
    assert.equal(captured.body.mint, MINT);
    assert.equal(captured.body.async_turn, true);
  });

  it("sends the canned message for a whitespace-only objective", async () => {
    await startAgentInvestigation(MINT, { objective: "   " });
    assert.equal(captured.body.message, `Investigate ${MINT}`);
  });

  it("passes the idempotency key through as a header", async () => {
    await startAgentInvestigation(MINT, {
      idempotencyKey: "key-1",
      objective: "What is this token?",
    });
    assert.equal(captured.init.headers["Idempotency-Key"], "key-1");
    assert.equal(captured.body.message, "What is this token?");
  });
});
