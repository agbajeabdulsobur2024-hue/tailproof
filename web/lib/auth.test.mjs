/**
 * Unit tests for checkLoginAvailable() (web/lib/auth.ts).
 *
 * Run: node --test web/lib/auth.test.mjs
 *
 * This is a plain .mjs file on purpose: the repo has no JS test
 * framework (no vitest/jest in web/package.json), and Node 24
 * runs TypeScript directly via type stripping, so the built-in
 * node:test runner needs no new dependency. A .ts test file
 * would need a tsconfig change to import "./auth.ts"; the .mjs
 * file imports it as-is and stays out of `tsc --noEmit`.
 *
 * globalThis.fetch is stubbed per test and restored afterwards.
 */
import { describe, it, afterEach } from "node:test";
import assert from "node:assert/strict";
import { checkLoginAvailable } from "./auth.ts";

const realFetch = globalThis.fetch;
let lastUrl = null;

afterEach(() => {
  globalThis.fetch = realFetch;
  lastUrl = null;
});

/** Stub fetch to answer with the given status/type/body. */
function stubFetch({ status, type = "basic", body = null, throws = null }) {
  globalThis.fetch = async (url) => {
    lastUrl = url;
    if (throws) throw throws;
    return {
      status,
      type,
      json: async () => {
        if (body instanceof Error) throw body;
        return body;
      },
    };
  };
}

describe("checkLoginAvailable", () => {
  it("200 + available:true -> { available:true, checked:true }", async () => {
    stubFetch({
      status: 200,
      body: {
        data: { available: true, session_id: null },
        meta: { coverage: "Login availability only." },
      },
    });
    assert.deepEqual(await checkLoginAvailable(), {
      available: true,
      checked: true,
    });
    assert.equal(lastUrl, "/api/auth/login");
  });

  it("200 + available:false -> { available:false, checked:true }", async () => {
    stubFetch({ status: 200, body: { data: { available: false } } });
    assert.deepEqual(await checkLoginAvailable(), {
      available: false,
      checked: true,
    });
  });

  it("200 + available missing -> { available:false, checked:true }", async () => {
    stubFetch({ status: 200, body: { data: {} } });
    assert.deepEqual(await checkLoginAvailable(), {
      available: false,
      checked: true,
    });
  });

  it("200 + unparseable body -> { available:false, checked:false }", async () => {
    stubFetch({ status: 200, body: new Error("bad json") });
    assert.deepEqual(await checkLoginAvailable(), {
      available: false,
      checked: false,
    });
  });

  it("302 -> available", async () => {
    stubFetch({ status: 302, body: null });
    assert.deepEqual(await checkLoginAvailable("sess-1"), {
      available: true,
      checked: true,
    });
    assert.equal(lastUrl, "/api/auth/login?session_id=sess-1");
  });

  it("opaqueredirect -> available", async () => {
    stubFetch({ status: 0, type: "opaqueredirect", body: null });
    assert.deepEqual(await checkLoginAvailable(), {
      available: true,
      checked: true,
    });
  });

  it("503 -> { available:false, checked:true }", async () => {
    stubFetch({ status: 503, body: null });
    assert.deepEqual(await checkLoginAvailable(), {
      available: false,
      checked: true,
    });
  });

  it("network error -> { available:false, checked:false }", async () => {
    stubFetch({ status: 0, throws: new Error("fetch failed") });
    assert.deepEqual(await checkLoginAvailable(), {
      available: false,
      checked: false,
    });
  });
});
