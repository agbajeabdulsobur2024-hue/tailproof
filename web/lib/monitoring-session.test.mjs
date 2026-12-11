/**
 * Signed-in web monitoring (11 Dec 2026 defect): the browser held
 * an authenticated Auth0 session (header "Signed in") yet
 * /monitoring rendered the gated panel, because the public-API
 * client only ever sent a bearer key the web UI does not hold and
 * never sent the stored session id as X-Session-Id — the header
 * backend/main.py `_session_principal` resolves to the tenant.
 *
 * These tests stub window/localStorage + fetch and assert the
 * credential each monitoring call carries: signed-in calls send
 * X-Session-Id (list, events, create, pause, resume, cancel,
 * observations), unauthenticated calls send no credential (the
 * backend 401s and the honest gate renders), and an explicit API
 * key still sends Authorization. Source assertions pin the
 * header/footer/settings consistency fixes.
 *
 * Run: node --import ./lib/test-hooks.mjs --test lib/monitoring-session.test.mjs (from web/)
 */
import { describe, it, beforeEach, afterEach } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  cancelSubscription,
  createSubscription,
  fetchSubscriptionObservations,
  listMonitorEvents,
  listSubscriptions,
  pauseSubscription,
  resumeSubscription,
} from "./api.ts";
import { AUTH_SESSION_KEY } from "./persistence.ts";

const realFetch = globalThis.fetch;
let calls = [];
let store = new Map();

function stubBrowser(sessionId) {
  store = new Map();
  if (sessionId) store.set(AUTH_SESSION_KEY, sessionId);
  globalThis.window = {
    localStorage: {
      getItem: (k) => (store.has(k) ? store.get(k) : null),
      setItem: (k, v) => store.set(k, v),
      removeItem: (k) => store.delete(k),
    },
  };
}

function stubFetch() {
  calls = [];
  globalThis.fetch = async (url, init = {}) => {
    calls.push({ url, init });
    return new Response(
      JSON.stringify({ data: [], meta: {} }),
      { status: 200, headers: { "Content-Type": "application/json" } },
    );
  };
}

beforeEach(stubFetch);
afterEach(() => {
  globalThis.fetch = realFetch;
  delete globalThis.window;
});

describe("signed-in monitoring credential", () => {
  it("sends X-Session-Id on every monitoring call when signed in", async () => {
    stubBrowser("session-signed-in-1");
    await listSubscriptions();
    await listMonitorEvents();
    await createSubscription({
      mint: "Mint1111111111111111111111111111111111111",
      conditions: [{ type: "new_pool" }],
    });
    await pauseSubscription("sub-1");
    await resumeSubscription("sub-1");
    await cancelSubscription("sub-1");
    await fetchSubscriptionObservations("sub-1");
    assert.equal(calls.length, 7);
    for (const call of calls) {
      assert.equal(
        call.init.headers["X-Session-Id"],
        "session-signed-in-1",
        `${call.url} must carry the signed-in session`,
      );
      assert.equal(call.init.headers.Authorization, undefined);
    }
  });

  it("sends no credential when signed out (honest gate stays)", async () => {
    stubBrowser(null);
    await listSubscriptions();
    await listMonitorEvents();
    for (const call of calls) {
      assert.equal(call.init.headers["X-Session-Id"], undefined);
      assert.equal(call.init.headers.Authorization, undefined);
    }
  });

  it("explicit API key still sends Authorization bearer", async () => {
    stubBrowser(null);
    await listSubscriptions("key-abc");
    assert.equal(calls[0].init.headers.Authorization, "Bearer key-abc");
  });
});

describe("sign-in state consistency (source)", () => {
  const read = (p) => readFileSync(new URL(p, import.meta.url), "utf8");

  it("footer reflects signed-in state instead of always Sign in", () => {
    const shell = read("../components/AppShell.tsx");
    assert.match(shell, /fetchAuthMe\(getAuthSessionId\(\)\)/);
    assert.match(shell, /Signed in/);
  });

  it("settings reflects signed-in state and monitoring availability", () => {
    const settings = read("../components/SettingsView.tsx");
    assert.match(settings, /fetchAuthMe\(getAuthSessionId\(\)\)/);
    assert.match(settings, /You are signed in/);
  });

  it("monitoring gate offers sign-in, no stale 'arrives with Auth0' copy", () => {
    const monitor = read("../components/MonitorView.tsx");
    assert.doesNotMatch(monitor, /sign-in arrives with the Auth0 login/);
    assert.doesNotMatch(monitor, /doesn&apos;t hold credentials/);
    assert.match(monitor, /href="\/signin"/);
  });
});
