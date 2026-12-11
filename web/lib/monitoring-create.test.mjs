/**
 * Monitoring create false-error (11 Dec 2026 live defect): creating
 * a JOB subscription showed "Creating…" for ~1–2 min, then "That
 * subscription couldn't be created. Try again." — yet after reload
 * the subscription was present ACTIVE with the exact objective.
 *
 * Root cause: the backend collects the baseline inline before it
 * persists or responds (backend/monitor_service.py
 * create_subscription -> collector.collect, max_wait_s=300), while
 * the Next.js /api/* rewrite proxy destroys the upstream socket at
 * 120 s (web/next.config.ts proxyTimeout). A baseline slower than
 * the proxy therefore fails in the browser while the backend keeps
 * going and persists the subscription — and the old catch mapped
 * every failure to "couldn't be created. Try again.", inviting a
 * duplicate.
 *
 * createSubscriptionReconciled must therefore: report success when
 * a slow create actually persisted (found by polling the list for
 * a NEW subscription matching the exact request), keep an honest
 * immediate error for a definite rejection (4xx — nothing was
 * created), and never resolve an ambiguous outcome as a plain
 * retryable failure. Exactly one POST in every case: no duplicate
 * on retry after an ambiguous outcome.
 *
 * Run: node --import ./lib/test-hooks.mjs --test lib/monitoring-create.test.mjs (from web/)
 */
import { describe, it, beforeEach, afterEach } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  createSubscriptionReconciled,
  isUnresolvedCreateError,
} from "./api.ts";

const realFetch = globalThis.fetch;
let calls = [];

const BODY = {
  mint: "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump",
  pool: null,
  objective: "watch boundary liquidity",
  conditions: [{ type: "liquidity_change_pct", threshold_pct: 50 }],
  cadence_seconds: 3600,
  cooldown_seconds: 3600,
};

function sub(overrides = {}) {
  return {
    subscription_id: "sub-new-1",
    owner: "tenant-1",
    mint: BODY.mint,
    pool: null,
    objective: BODY.objective,
    conditions: BODY.conditions,
    cadence_seconds: 3600,
    cooldown_seconds: 3600,
    state: "active",
    baseline_status: "complete",
    created_at: "2026-12-11T17:09:00Z",
    updated_at: "2026-12-11T17:10:00Z",
    ...overrides,
  };
}

function jsonResponse(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

/**
 * Stub fetch with a script: `post` is the create outcome (a
 * Response or an Error to throw), `lists` is the sequence of
 * subscription arrays successive GETs return (last repeats).
 */
function stubFetch({ post, lists = [[]] }) {
  calls = [];
  let listIndex = 0;
  globalThis.fetch = async (url, init = {}) => {
    calls.push({ url: String(url), method: init.method ?? "GET" });
    if ((init.method ?? "GET") === "POST") {
      if (post instanceof Error) throw post;
      return post;
    }
    const rows = lists[Math.min(listIndex, lists.length - 1)];
    listIndex += 1;
    return jsonResponse({ data: rows, meta: {} });
  };
}

const posts = () => calls.filter((c) => c.method === "POST").length;
const gets = () => calls.filter((c) => c.method === "GET").length;
// Fast polling for tests; production defaults cover the collector.
const FAST = { pollIntervalMs: 1, maxPollMs: 50 };

beforeEach(() => {
  calls = [];
});
afterEach(() => {
  globalThis.fetch = realFetch;
});

describe("monitoring create reconcile", () => {
  it("slow create that persisted reports success, one POST only", async () => {
    // Proxy killed the create at 120 s (500); the backend kept
    // collecting, so the subscription appears on a later poll.
    stubFetch({
      post: jsonResponse({ detail: "socket hang up" }, 500),
      lists: [[], [], [sub()]],
    });
    const result = await createSubscriptionReconciled(BODY, null, {
      existingIds: ["sub-old-cancelled"],
      ...FAST,
    });
    assert.equal(result.subscription.subscription_id, "sub-new-1");
    assert.equal(result.reconciled, true);
    assert.equal(posts(), 1, "reconcile must never re-POST (no duplicate)");
    assert.ok(gets() >= 3);
  });

  it("network failure (no status) also reconciles to success", async () => {
    stubFetch({
      post: new TypeError("fetch failed"),
      lists: [[sub()]],
    });
    const result = await createSubscriptionReconciled(BODY, null, FAST);
    assert.equal(result.subscription.subscription_id, "sub-new-1");
    assert.equal(result.reconciled, true);
    assert.equal(posts(), 1);
  });

  it("normal fast create reports success without polling", async () => {
    stubFetch({
      post: jsonResponse({ data: sub(), meta: {} }, 201),
    });
    const result = await createSubscriptionReconciled(BODY, null, FAST);
    assert.equal(result.subscription.subscription_id, "sub-new-1");
    assert.equal(result.reconciled, false);
    assert.equal(posts(), 1);
    assert.equal(gets(), 0);
  });

  it("genuine rejection (422) is an honest immediate error, no poll", async () => {
    stubFetch({
      post: jsonResponse({ detail: "duplicate condition type" }, 422),
      lists: [[sub()]],
    });
    await assert.rejects(
      createSubscriptionReconciled(BODY, null, FAST),
      (err) => {
        assert.equal(err.status, 422);
        assert.equal(isUnresolvedCreateError(err), false);
        return true;
      },
    );
    assert.equal(posts(), 1);
    assert.equal(gets(), 0, "a definite rejection created nothing");
  });

  it("ambiguous outcome that never appears is unresolved, not retryable", async () => {
    stubFetch({
      post: jsonResponse({ detail: "gateway timeout" }, 504),
      lists: [[]],
    });
    await assert.rejects(
      createSubscriptionReconciled(BODY, null, FAST),
      (err) => {
        assert.equal(
          isUnresolvedCreateError(err),
          true,
          "UI must say 'could not confirm', never 'try again'",
        );
        return true;
      },
    );
    assert.equal(posts(), 1, "no duplicate POST while unresolved");
    assert.ok(gets() >= 2, "it polled before giving up");
  });

  it("a pre-existing identical subscription is not claimed as the new one", async () => {
    stubFetch({
      post: jsonResponse({ detail: "socket hang up" }, 500),
      lists: [[sub({ subscription_id: "sub-old-identical" })]],
    });
    await assert.rejects(
      createSubscriptionReconciled(BODY, null, {
        existingIds: ["sub-old-identical"],
        ...FAST,
      }),
      (err) => isUnresolvedCreateError(err),
    );
    assert.equal(posts(), 1);
  });

  it("a new but non-matching subscription is not claimed", async () => {
    stubFetch({
      post: new TypeError("fetch failed"),
      lists: [
        [
          sub({
            subscription_id: "sub-other",
            conditions: [{ type: "price_change_pct", threshold_pct: 10 }],
          }),
        ],
      ],
    });
    await assert.rejects(
      createSubscriptionReconciled(BODY, null, FAST),
      (err) => isUnresolvedCreateError(err),
    );
  });
});

describe("MonitorView create wiring (source)", () => {
  const read = (p) => readFileSync(new URL(p, import.meta.url), "utf8");
  const view = read("../components/MonitorView.tsx");

  it("uses the reconciling create with the pre-submit id snapshot", () => {
    assert.match(view, /createSubscriptionReconciled/);
    assert.match(view, /existingIds: subscriptions\.map/);
  });

  it("unresolved outcome never tells the user to try again", () => {
    assert.match(view, /isUnresolvedCreateError/);
    assert.match(view, /couldn't confirm/);
  });

  it("surfaces the subscription id in the list", () => {
    assert.match(view, /Subscription \{sub\.subscription_id\}/);
  });
});
