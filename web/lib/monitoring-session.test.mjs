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
 * The re-check watcher (same-tab sign-out staleness fix) is
 * tested behaviourally below: createSignedInWatcher is extracted
 * verbatim from AppShell.tsx and SettingsView.tsx (the two
 * copies must be identical), its few type annotations stripped,
 * and the real shipped logic run against fake events, timers
 * and fetch — storage/focus/visibility triggers, the 1s
 * session-id-change interval, the out-of-order race, and stop.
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
    assert.match(shell, /fetchMe: fetchAuthMe/);
    assert.match(shell, /getSessionId: getAuthSessionId/);
    assert.match(shell, /useSignedIn\(pathname\)/);
    assert.match(shell, /Signed in/);
  });

  it("settings reflects signed-in state and monitoring availability", () => {
    const settings = read("../components/SettingsView.tsx");
    assert.match(settings, /fetchMe: fetchAuthMe/);
    assert.match(settings, /getSessionId: getAuthSessionId/);
    assert.match(settings, /const signedIn = useSignedIn\(\);/);
    assert.match(settings, /You are signed in/);
  });

  it("monitoring gate offers sign-in, no stale 'arrives with Auth0' copy", () => {
    const monitor = read("../components/MonitorView.tsx");
    assert.doesNotMatch(monitor, /sign-in arrives with the Auth0 login/);
    assert.doesNotMatch(monitor, /doesn&apos;t hold credentials/);
    assert.match(monitor, /href="\/signin"/);
  });
});

describe("signed-in re-check watcher (behavioural)", () => {
  const read = (p) => readFileSync(new URL(p, import.meta.url), "utf8");

  // Extract createSignedInWatcher verbatim from a component file
  // (brace-matched) and strip its type annotations — the exact
  // four listed here; any new annotation fails the eval loudly
  // instead of silently testing a stale copy.
  function extractWatcher(source) {
    const start = source.indexOf("function createSignedInWatcher");
    assert.notEqual(start, -1, "createSignedInWatcher must exist");
    let depth = 0;
    let end = -1;
    for (let i = source.indexOf("{", start); i < source.length; i++) {
      if (source[i] === "{") depth += 1;
      if (source[i] === "}") {
        depth -= 1;
        if (depth === 0) {
          end = i + 1;
          break;
        }
      }
    }
    assert.notEqual(end, -1, "createSignedInWatcher body must close");
    return source.slice(start, end);
  }

  function loadWatcher(source) {
    const js = extractWatcher(source)
      .replace("(deps: SignedInWatcherDeps)", "(deps)")
      .replace(": string | null | undefined;", ";")
      .replace(": Array<() => void>", "")
      .replace(": number[]", "");
    return new Function(`${js}; return createSignedInWatcher;`)();
  }

  const shellSource = read("../components/AppShell.tsx");
  const settingsSource = read("../components/SettingsView.tsx");

  it("footer and settings watcher copies are identical", () => {
    assert.equal(
      extractWatcher(shellSource),
      extractWatcher(settingsSource),
    );
  });

  // Fake browser deps recording every interaction.
  function harness(factory, { sessionId = "session-1", fetchMe } = {}) {
    const state = {
      sessionId,
      published: [],
      fetches: [],
      handlers: new Map(),
      unsubscribed: [],
      intervalFn: null,
      intervalMs: null,
      clearedTimers: [],
      visible: true,
    };
    const watcher = factory({
      getSessionId: () => state.sessionId,
      fetchMe:
        fetchMe ??
        (async (id) => {
          state.fetches.push(id);
          return { authenticated: id != null };
        }),
      sessionKey: AUTH_SESSION_KEY,
      onChange: (v) => state.published.push(v),
      isVisible: () => state.visible,
      on: (type, handler) => {
        if (!state.handlers.has(type)) state.handlers.set(type, []);
        state.handlers.get(type).push(handler);
        return () => state.unsubscribed.push(type);
      },
      setIntervalFn: (fn, ms) => {
        state.intervalFn = fn;
        state.intervalMs = ms;
        return 42;
      },
      clearIntervalFn: (id) => state.clearedTimers.push(id),
    });
    const fire = (type, event) => {
      for (const h of state.handlers.get(type) ?? []) h(event);
    };
    const flush = async () => {
      await Promise.resolve();
      await Promise.resolve();
    };
    return { state, watcher, fire, flush };
  }

  for (const [label, source] of [
    ["AppShell footer", shellSource],
    ["SettingsView", settingsSource],
  ]) {
    it(`${label}: same-tab sign-out is caught by the interval, no event needed`, async () => {
      const { state, watcher, flush } = harness(loadWatcher(source));
      watcher.start();
      await watcher.check();
      assert.deepEqual(state.published, [true]);
      assert.equal(state.intervalMs, 1000);

      // Header sign-out clears storage in this tab: no storage
      // event fires here. The next interval tick must notice.
      state.sessionId = null;
      state.intervalFn();
      await flush();
      assert.deepEqual(state.fetches, ["session-1", null]);
      assert.deepEqual(state.published, [true, false]);

      // Unchanged id: ticks read localStorage only, no network.
      state.intervalFn();
      state.intervalFn();
      await flush();
      assert.equal(state.fetches.length, 2);

      // Same-tab sign-in (new id) is picked up the same way.
      state.sessionId = "session-2";
      state.intervalFn();
      await flush();
      assert.deepEqual(state.published, [true, false, true]);
      watcher.stop();
    });
  }

  it("storage (other tab), focus and visibility re-check; unrelated keys do not", async () => {
    const { state, watcher, fire, flush } = harness(
      loadWatcher(shellSource),
    );
    watcher.start();
    await watcher.check();
    assert.equal(state.fetches.length, 1);

    fire("storage", { key: "some.other.key" });
    await flush();
    assert.equal(state.fetches.length, 1, "unrelated key: no re-check");

    state.sessionId = null; // signed out in another tab
    fire("storage", { key: AUTH_SESSION_KEY });
    await flush();
    assert.deepEqual(state.published, [true, false]);

    state.sessionId = "session-3";
    fire("storage", { key: null }); // storage.clear() elsewhere
    await flush();
    assert.deepEqual(state.published, [true, false, true]);

    fire("focus");
    await flush();
    assert.equal(state.fetches.length, 4, "focus re-checks");

    state.visible = false;
    fire("visibilitychange");
    await flush();
    assert.equal(state.fetches.length, 4, "hidden: no re-check");
    state.visible = true;
    fire("visibilitychange");
    await flush();
    assert.equal(state.fetches.length, 5, "visible again: re-check");
    watcher.stop();
  });

  it("slow pre-sign-out check cannot overwrite the signed-out result", async () => {
    const deferreds = [];
    const fetchMe = (id) =>
      new Promise((resolve) => deferreds.push({ id, resolve }));
    const { state, watcher, flush } = harness(loadWatcher(shellSource), {
      fetchMe,
    });
    watcher.start();
    const first = watcher.check(); // signed-in check, slow
    state.sessionId = null; // sign out while it is in flight
    state.intervalFn(); // interval starts the newer check
    assert.deepEqual(
      deferreds.map((d) => d.id),
      ["session-1", null],
    );
    deferreds[1].resolve({ authenticated: false }); // newer lands first
    await flush();
    assert.deepEqual(state.published, [false]);
    deferreds[0].resolve({ authenticated: true }); // stale lands late
    await first;
    await flush();
    assert.deepEqual(
      state.published,
      [false],
      "stale authenticated=true must be dropped by the sequence token",
    );
    watcher.stop();
  });

  it("fetch failure publishes signed-out; stop unsubscribes and drops in-flight", async () => {
    const failing = harness(loadWatcher(settingsSource), {
      fetchMe: async () => {
        throw new Error("down");
      },
    });
    failing.watcher.start();
    await failing.watcher.check();
    assert.deepEqual(failing.state.published, [false]);
    failing.watcher.stop();
    assert.deepEqual(failing.state.unsubscribed.sort(), [
      "focus",
      "storage",
      "visibilitychange",
    ]);
    assert.deepEqual(failing.state.clearedTimers, [42]);

    const deferreds = [];
    const pending = harness(loadWatcher(settingsSource), {
      fetchMe: (id) =>
        new Promise((resolve) => deferreds.push({ id, resolve })),
    });
    pending.watcher.start();
    const inFlight = pending.watcher.check();
    pending.watcher.stop();
    deferreds[0].resolve({ authenticated: true });
    await inFlight;
    assert.deepEqual(pending.state.published, [], "no publish after stop");
  });
});
