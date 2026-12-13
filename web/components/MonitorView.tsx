"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import {
  cancelSubscription,
  createSubscriptionReconciled,
  createWatchRule,
  fetchCheckLog,
  previewWatchRule,
  fetchInvestigation,
  fetchSubscriptionObservations,
  isAuthDeniedError,
  isStoreUnavailableError,
  isUnresolvedCreateError,
  listMonitorEvents,
  listSubscriptions,
  pauseSubscription,
  resumeSubscription,
} from "@/lib/api";
import type {
  MonitorEvent,
  MonitorObservation,
  MonitorSubscription,
  WatchCheckLogEntry,
  WatchRulePreview,
} from "@/lib/types";
import {
  formatInt,
  formatPriceUsd,
  formatUsd,
  formatUtcShort,
  shortAddress,
  solscanAccountUrl,
  validateMint,
} from "@/lib/format";
import { cn } from "@/lib/utils";
import { AudienceLead, ModeDetail, useAudienceMode } from "@/components/AudienceMode";

/**
 * Monitoring (spec §3.1): subscriptions, observations and events on
 * the real WS5 backend — the same store Telegram's /monitor uses.
 *
 * The routes are decision-6 gated: the public surface must be
 * enabled on the deployment AND the caller must authenticate —
 * a signed-in browser sends its Auth0 session id as X-Session-Id
 * (lib/api.ts `publicHeaders`), so its own subscriptions, events
 * and lifecycle controls load here. A signed-out browser gets an
 * honest gated panel with a sign-in link — never a failure, never
 * fake data. The create form
 * enforces the backend's own validation rules
 * (backend/monitoring.py): 6 supported condition types, thresholds
 * 0.0001–10000%, cadence 15 min–1 week, cooldown 5 min–24 h.
 *
 * Live-liquidity honesty: volume and trade count describe the
 * token's first 24 hours in every observation, so a change between
 * two observations is a revision of that window's data, not new
 * activity — the observations section says so where it matters.
 */

const CONDITION_TYPES = [
  {
    value: "liquidity_change_pct",
    label: "Boundary liquidity changes by at least",
    needsThreshold: true,
  },
  {
    value: "price_change_pct",
    label: "Price changes by at least",
    needsThreshold: true,
  },
  {
    value: "volume_change_pct",
    label: "First-24h volume changes by at least (same window)",
    needsThreshold: true,
  },
  {
    value: "trade_count_change_pct",
    label: "Trade count changes by at least (same window)",
    needsThreshold: true,
  },
  { value: "new_pool", label: "A new pool appears", needsThreshold: false },
  {
    value: "pool_lifecycle_change",
    label: "A pool vanishes or changes classification",
    needsThreshold: false,
  },
] as const;

const CADENCE_OPTIONS = [
  { value: 900, label: "Every 15 minutes" },
  { value: 1800, label: "Every 30 minutes" },
  { value: 3600, label: "Every hour" },
  { value: 21600, label: "Every 6 hours" },
  { value: 86400, label: "Every day" },
  { value: 604800, label: "Every week" },
];

const COOLDOWN_OPTIONS = [
  { value: 300, label: "5 minutes" },
  { value: 900, label: "15 minutes" },
  { value: 3600, label: "1 hour" },
  { value: 21600, label: "6 hours" },
  { value: 86400, label: "24 hours" },
];

const SELECT_CLASS =
  "flex min-h-11 w-full min-w-0 border border-line-strong bg-surface px-3 py-2 text-sm text-fg focus-visible:border-accent focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-accent";

function conditionLabel(type: string): string {
  return (
    CONDITION_TYPES.find((c) => c.value === type)?.label ?? type
  );
}

function cadenceLabel(seconds: number): string {
  return (
    CADENCE_OPTIONS.find((o) => o.value === seconds)?.label ??
    `Every ${seconds} seconds`
  );
}

function stateBadge(state: string, baselineStatus?: string | null) {
  if (baselineStatus === "collecting")
    return (
      <Badge className="border-accent/40 text-accent">
        Collecting baseline
      </Badge>
    );
  if (state === "active")
    return <Badge className="border-ok/40 text-ok">Active</Badge>;
  if (state === "paused")
    return <Badge className="border-accent/40 text-accent">Paused</Badge>;
  return <Badge className="border-line-strong text-fg-muted">{state}</Badge>;
}

/**
 * R5 (M2/M6) — a follow-up investigation's conclusion, inline.
 *
 * Fetched through the existing investigation endpoint (the API
 * derives the conclusion at serve time for older records) and
 * cached per investigation id for the page's lifetime, so a list
 * of events sharing one follow-up fetches it once. Assessment +
 * stance only — the full conclusion stays on the linked report.
 * A failed fetch renders nothing, never a fallback conclusion.
 */
const followUpConclusionCache = new Map<
  string,
  { assessment: string; stance: string } | null
>();

function FollowUpConclusion({ investigationId }: { investigationId: string }) {
  const [conclusion, setConclusion] = useState<
    { assessment: string; stance: string } | null | "loading"
  >("loading");
  useEffect(() => {
    let cancelled = false;
    async function run() {
      // Yield once so no state update runs synchronously inside
      // the effect body (react-hooks/set-state-in-effect): the
      // fetch below is the effect's external-system sync, and its
      // state updates land in the async callback.
      await Promise.resolve();
      const cached = followUpConclusionCache.get(investigationId);
      if (cached !== undefined) {
        if (!cancelled) setConclusion(cached);
        return;
      }
      try {
        const inv = await fetchInvestigation(investigationId);
        const c = inv.report?.conclusion ?? null;
        const value =
          c && typeof c.assessment === "string" && c.assessment
            ? {
                assessment: c.assessment,
                stance: typeof c.stance === "string" ? c.stance : "",
              }
            : null;
        followUpConclusionCache.set(investigationId, value);
        if (!cancelled) setConclusion(value);
      } catch {
        followUpConclusionCache.set(investigationId, null);
        if (!cancelled) setConclusion(null);
      }
    }
    void run();
    return () => {
      cancelled = true;
    };
  }, [investigationId]);
  if (conclusion === "loading" || conclusion === null) return null;
  return (
    <p className="mt-1 text-sm text-fg-muted">
      What Tailproof found next: {conclusion.assessment}
      {conclusion.stance ? ` — ${conclusion.stance}` : ""}
    </p>
  );
}

/** Event values rounded for reading, by unit. Stored values and
 *  firing maths are untouched; this is display only. */
function formatEventValue(
  value: string,
  units: string | null | undefined,
): string {
  if (units === "USD per token") return `${formatPriceUsd(value)} per token`;
  if (units === "USD") return formatUsd(value);
  if (units === "trades") return `${formatInt(Number(value))} trades`;
  const n = Number(value);
  return Number.isFinite(n)
    ? n.toLocaleString("en-US", { maximumSignificantDigits: 4 })
    : value;
}

interface ConditionRow {
  id: number;
  type: string;
  threshold: string;
}

type LoadState = "loading" | "gated" | "ready" | "error";

export function MonitorView({
  initialMint,
}: {
  initialMint?: string | null;
} = {}) {
  const { mode: audience } = useAudienceMode();
  const [loadState, setLoadState] = useState<LoadState>("loading");
  const [errorDetail, setErrorDetail] = useState<string | null>(null);
  const [subscriptions, setSubscriptions] = useState<MonitorSubscription[]>(
    [],
  );
  const [events, setEvents] = useState<MonitorEvent[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [observations, setObservations] = useState<MonitorObservation[]>([]);
  const [observationsLoading, setObservationsLoading] = useState(false);
  const [actionBusy, setActionBusy] = useState<string | null>(null);

  // Prefilled only from a validated ?mint= link (investigation
  // page watch entry); an invalid value prefills nothing.
  const [mint, setMint] = useState(
    initialMint && !validateMint(initialMint) ? initialMint : "",
  );
  const [pool, setPool] = useState("");
  const [objective, setObjective] = useState("");
  const [conditions, setConditions] = useState<ConditionRow[]>([
    { id: 1, type: "liquidity_change_pct", threshold: "50" },
  ]);
  const [cadence, setCadence] = useState(3600);
  const [cooldown, setCooldown] = useState(3600);
  const [formError, setFormError] = useState<string | null>(null);
  const [formNotice, setFormNotice] = useState<string | null>(null);
  const [formBusy, setFormBusy] = useState(false);
  const [ruleText, setRuleText] = useState(
    "Alert me if the price moves 10% from the baseline, check every hour for 7 days",
  );
  const [rulePreview, setRulePreview] = useState<WatchRulePreview | null>(null);
  // One stable key per confirm attempt: a refresh-retry of the
  // same confirmation returns the same rule, never a duplicate.
  const confirmKeyRef = useRef<string | null>(null);
  const [ruleBusy, setRuleBusy] = useState(false);
  const [checkLog, setCheckLog] = useState<WatchCheckLogEntry[]>([]);
  const nextConditionId = useRef(2);

  const load = useCallback(async () => {
    setLoadState("loading");
    setErrorDetail(null);
    try {
      const [subs, evts] = await Promise.all([
        listSubscriptions(),
        listMonitorEvents(),
      ]);
      setSubscriptions(subs);
      setEvents(evts);
      setLoadState("ready");
    } catch (err) {
      if (isAuthDeniedError(err)) {
        setLoadState("gated");
      } else if (isStoreUnavailableError(err)) {
        setErrorDetail(err.message);
        setLoadState("error");
      } else {
        setLoadState("error");
      }
    }
  }, []);

  useEffect(() => {
    // Yield once so no state update runs synchronously inside the
    // effect body (react-hooks/set-state-in-effect): the fetch below
    // is the effect's external-system sync, and its state updates
    // land in the async callback (CompareView uses the same shape).
    async function run() {
      await Promise.resolve();
      await load();
    }
    void run();
  }, [load]);

  const loadObservations = useCallback(async (subscriptionId: string) => {
    setSelectedId(subscriptionId);
    setObservationsLoading(true);
    try {
      const [obs, log] = await Promise.all([
        fetchSubscriptionObservations(subscriptionId, null, {
          limit: 10,
        }),
        fetchCheckLog(subscriptionId).catch(() => []),
      ]);
      setObservations(obs);
      setCheckLog(log);
    } catch {
      setObservations([]);
      setCheckLog([]);
    } finally {
      setObservationsLoading(false);
    }
  }, []);

  async function runControl(
    key: string,
    fn: () => Promise<MonitorSubscription>,
  ) {
    setActionBusy(key);
    try {
      const updated = await fn();
      setSubscriptions((subs) =>
        subs.map((s) =>
          s.subscription_id === updated.subscription_id ? updated : s,
        ),
      );
    } catch {
      // The control failed; the list still shows the last known
      // state — no invented state change.
    } finally {
      setActionBusy(null);
    }
  }

  async function previewRule() {
    setFormError(null);
    setFormNotice(null);
    setRuleBusy(true);
    try {
      confirmKeyRef.current = null;
      setRulePreview(await previewWatchRule(ruleText.trim()));
    } catch (err) {
      setRulePreview(null);
      setFormError(
        err instanceof Error
          ? err.message
          : "That rule could not be previewed. Try again.",
      );
    } finally {
      setRuleBusy(false);
    }
  }

  async function confirmRule() {
    const mintProblem = validateMint(mint);
    if (mintProblem) {
      setFormError(mintProblem);
      return;
    }
    setFormError(null);
    setFormNotice(null);
    setRuleBusy(true);
    try {
      if (!confirmKeyRef.current) {
        confirmKeyRef.current =
          globalThis.crypto?.randomUUID?.() ??
          `watch-${Date.now()}-${Math.random()}`;
      }
      const created = await createWatchRule(
        mint.trim(),
        ruleText.trim(),
        null,
        {
          idempotencyKey: confirmKeyRef.current,
          previewExpiresAt: rulePreview?.expires_at,
        },
      );
      confirmKeyRef.current = null;
      setSubscriptions((subs) => [
        created,
        ...subs.filter(
          (s) => s.subscription_id !== created.subscription_id,
        ),
      ]);
      setFormNotice(
        created.baseline_status === "collecting"
          ? `Baseline collecting for ${shortAddress(created.mint, 8, 8)} — the watch activates on its own when it lands, then every check is logged fired, skipped or gap.`
          : `Watching on its own: ${shortAddress(created.mint, 8, 8)} — every check will be logged fired, skipped or gap. Pause or cancel any time below.`,
      );
      setRulePreview(null);
    } catch (err) {
      setFormError(
        isStoreUnavailableError(err)
          ? err.message
          : err instanceof Error && err.message.includes("guess")
            ? err.message
            : "That watch rule couldn't be started. Check the subscriptions below before trying again — it may already exist.",
      );
      try {
        setSubscriptions(await listSubscriptions());
      } catch {
        // Keep the last known list; the message still stands.
      }
    } finally {
      setRuleBusy(false);
    }
  }

  function validateForm(): string | null {
    const mintProblem = validateMint(mint);
    if (mintProblem) return mintProblem;
    if (pool.trim()) {
      const poolProblem = validateMint(pool.trim());
      if (poolProblem) return `Pool: ${poolProblem}`;
    }
    if (conditions.length === 0)
      return "Add at least one condition to watch.";
    // M-11: the backend rejects duplicate condition types
    // (backend/monitoring.py `validate_conditions` — "duplicate
    // condition type" → 422). Each type may be used only once, so
    // a duplicate is a form error here, not a failed create.
    const seenTypes = new Set<string>();
    for (const row of conditions) {
      if (seenTypes.has(row.type))
        return "Each condition type can be used only once — remove the duplicate type.";
      seenTypes.add(row.type);
    }
    for (const row of conditions) {
      const def = CONDITION_TYPES.find((c) => c.value === row.type);
      if (!def) return "Unknown condition type.";
      if (def.needsThreshold) {
        const value = Number(row.threshold);
        if (!Number.isFinite(value) || value < 0.0001 || value > 10000)
          return "Each threshold must be a percent between 0.0001 and 10000.";
      }
    }
    return null;
  }

  async function submitCreate(e: React.FormEvent) {
    e.preventDefault();
    const problem = validateForm();
    if (problem) {
      setFormError(problem);
      return;
    }
    setFormError(null);
    setFormNotice(null);
    setFormBusy(true);
    try {
      // Reconciling create (11 Dec 2026 false-error defect): the
      // baseline is collected inline server-side and can outlast
      // the proxy, so a lost response is checked against the list
      // before any failure is reported — a creation that succeeded
      // is reported as success, never as "try again" (which would
      // duplicate it). The id snapshot makes the match a NEW
      // subscription, not a pre-existing identical one.
      const { subscription: created } =
        await createSubscriptionReconciled(
          {
            mint: mint.trim(),
            pool: pool.trim() || null,
            objective: objective.trim() || undefined,
            conditions: conditions.map((row) => {
              const def = CONDITION_TYPES.find((c) => c.value === row.type);
              return def?.needsThreshold
                ? { type: row.type, threshold_pct: Number(row.threshold) }
                : { type: row.type };
            }),
            cadence_seconds: cadence,
            cooldown_seconds: cooldown,
          },
          null,
          {
            existingIds: subscriptions.map((s) => s.subscription_id),
          },
        );
      setSubscriptions((subs) => [
        created,
        ...subs.filter(
          (s) => s.subscription_id !== created.subscription_id,
        ),
      ]);
      setFormNotice(
        `Watching ${shortAddress(created.mint, 8, 8)}.`,
      );
      setMint("");
      setPool("");
      setObjective("");
      setConditions([{ id: nextConditionId.current++, type: "liquidity_change_pct", threshold: "50" }]);
      setCadence(3600);
      setCooldown(3600);
    } catch (err) {
      if (isUnresolvedCreateError(err)) {
        // The outcome could not be confirmed even after polling:
        // refresh the list and say so plainly. Never "try again" —
        // the subscription may exist, and retrying would duplicate.
        try {
          setSubscriptions(await listSubscriptions());
        } catch {
          // Keep the last known list; the message still stands.
        }
        setFormError(
          "We couldn't confirm whether that subscription was created. " +
            "Check the subscriptions below before creating it again — " +
            "creating it twice would watch the same token twice.",
        );
      } else {
        setFormError(
          isStoreUnavailableError(err)
            ? err.message
            : "That subscription couldn't be created. Try again.",
        );
      }
    } finally {
      setFormBusy(false);
    }
  }

  if (loadState === "loading") {
    return (
      <p className="border-y border-line py-4 text-sm text-fg-muted">
        Loading monitoring…
      </p>
    );
  }

  if (loadState === "gated") {
    return (
      <div className="glass space-y-3 p-6">
        <AudienceLead surface="monitoring" />
        <h2 className="text-base font-semibold text-fg">
          Monitoring needs sign-in
        </h2>
        <p className="text-sm leading-relaxed text-fg-muted">
          <Link href="/signin" className="text-accent underline-offset-4 hover:underline">
            Sign in
          </Link>{" "}
          to create and manage your own plain-words watch rules here.
          No account yet?{" "}
          <Link href="/judge" className="text-accent underline-offset-4 hover:underline">
            See the recorded watching specimen
          </Link>
          . Manual watches also work in Telegram: open{" "}
          <a
            href="https://t.me/tailproof_bot"
            target="_blank"
            rel="noreferrer"
            className="text-accent underline-offset-4 hover:underline"
          >
            @tailproof_bot
          </a>{" "}
          and send <span className="font-mono text-xs">/monitor</span>.
          Subscriptions live in the same store on both sides, so
          anything set up in Telegram under your account shows here
          once you are signed in.
        </p>
        {mint && (
          <p className="text-sm leading-relaxed text-fg-muted">
            You arrived to watch{" "}
            <span className="font-mono text-xs break-all">{mint}</span>.
            Nothing has been created. After signing in, paste that
            mint into the watch-rule form and confirm the strict
            preview before anything runs.
          </p>
        )}
        <p className="text-sm leading-relaxed text-fg-muted">
          What watching does: you write the rule in plain words and
          confirm the strict preview of exactly what will be checked,
          how often, when it stops, and what Tailproof will never do.
          It then checks on its own, logs every check fired, skipped
          or gap, re-investigates before alerting you in the app and
          on Telegram if linked, and never trades for you.
        </p>
        <p>
          <Link href="/settings" className="text-sm text-accent underline-offset-4 hover:underline">
            See access and connected interfaces in Settings →
          </Link>
        </p>
      </div>
    );
  }

  if (loadState === "error") {
    return (
      <div className="space-y-3">
        <p className="border-y border-line py-4 text-sm text-fg-muted">
          {errorDetail ??
            "Monitoring couldn't be loaded. Try again."}
        </p>
        <Button variant="outline" onClick={() => void load()}>
          Try again
        </Button>
      </div>
    );
  }

  const selected = subscriptions.find((s) => s.subscription_id === selectedId) ?? null;

  return (
    <div className="space-y-10">
      <AudienceLead surface="monitoring" />
      <section aria-label="Create a subscription" className="glass p-6">
        <h2 className="font-mono text-label uppercase tracking-widest text-fg-muted">
          Watch a token
        </h2>
          {formError && (
            <p role="alert" className="mt-3 text-sm text-danger">
              {formError}
            </p>
          )}
          {formNotice && (
            <p role="status" className="mt-3 text-sm text-ok">
              {formNotice}
            </p>
          )}
        <div className="mt-4 space-y-3 border border-line-strong p-4">
          <h3 className="text-base font-semibold text-fg">
            You leave, the token changes — set a watch rule in plain words
          </h3>
          <p className="text-sm leading-relaxed text-fg-muted">
            An investigation goes stale the moment you close it.
            Write the rule, preview exactly what Tailproof will
            check, then confirm. It checks on its own, logs every
            check as fired, skipped or gap, and alerts you in the
            app and on Telegram if your account is linked. It
            never buys,
            sells, swaps, blocks, or gives a safety score.
          </p>
          <div>
            <label
              htmlFor="watch-rule-mint"
              className="mb-1.5 block text-sm font-medium text-fg"
            >
              Token mint
            </label>
            <Input
              id="watch-rule-mint"
              value={mint}
              onChange={(e) => setMint(e.target.value)}
              placeholder="Solana token mint address"
              autoComplete="off"
              spellCheck={false}
            />
          </div>
          <div>
            <label
              htmlFor="watch-rule-text"
              className="mb-1.5 block text-sm font-medium text-fg"
            >
              Your rule
            </label>
            <textarea
              id="watch-rule-text"
              value={ruleText}
              onChange={(e) => {
                setRuleText(e.target.value);
                setRulePreview(null);
              }}
              rows={2}
              className="w-full border border-line-strong bg-surface px-3 py-2 text-sm text-fg focus-visible:border-accent focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-accent"
            />
            <p className="mt-1 text-xs leading-relaxed text-fg-faint">
              Supported: price, liquidity, volume or trades moving
              by a percent; a new pool; a pool disappearing. Check
              every 15 minutes to weekly, for up to 30 days.
              Anything else is refused, never guessed.
            </p>
          </div>
          {rulePreview && (
            <div className="border border-line p-3" aria-live="polite">
              <p className="text-xs font-semibold tracking-wide uppercase">
                Strict preview — nothing runs until you confirm
              </p>
              <ul className="mt-2 list-disc space-y-1 pl-5 text-sm leading-relaxed text-fg-muted">
                {rulePreview.preview_lines.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            </div>
          )}
          <div className="flex flex-wrap gap-3">
            <Button
              type="button"
              variant="outline"
              disabled={ruleBusy || !ruleText.trim()}
              onClick={() => void previewRule()}
            >
              {ruleBusy ? "Working…" : "Preview the strict rule"}
            </Button>
            <Button
              type="button"
              disabled={ruleBusy || !rulePreview}
              onClick={() => void confirmRule()}
            >
              Confirm — start watching on its own
            </Button>
          </div>
        </div>
        <ModeDetail beginnerSummary="Advanced: set the conditions yourself instead">
        <p className="mt-6 text-sm font-medium text-fg">
          Or set the conditions yourself — the token mint above is reused:
        </p>
        <form onSubmit={submitCreate} className="mt-4 space-y-4">
          <div>
            <label
              htmlFor="monitor-mint"
              className="mb-1.5 block text-sm font-medium text-fg"
            >
              Token mint
            </label>
            <Input
              id="monitor-mint"
              value={mint}
              onChange={(e) => setMint(e.target.value)}
              placeholder="Solana token mint address"
              autoComplete="off"
              spellCheck={false}
            />
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label
                htmlFor="monitor-pool"
                className="mb-1.5 block text-sm font-medium text-fg"
              >
                Pool (optional — one pool, or all pools)
              </label>
              <Input
                id="monitor-pool"
                value={pool}
                onChange={(e) => setPool(e.target.value)}
                placeholder="Pool address, or leave blank"
                autoComplete="off"
                spellCheck={false}
              />
            </div>
            <div>
              <label
                htmlFor="monitor-objective"
                className="mb-1.5 block text-sm font-medium text-fg"
              >
                Objective (optional — what you are watching for)
              </label>
              <Input
                id="monitor-objective"
                value={objective}
                onChange={(e) => setObjective(e.target.value)}
                placeholder="e.g. liquidity drain after launch"
                autoComplete="off"
              />
            </div>
          </div>
          <div>
            <span className="mb-1.5 block text-sm font-medium text-fg">
              Conditions
            </span>
            <div className="space-y-2">
              {conditions.map((row) => {
                const def = CONDITION_TYPES.find(
                  (c) => c.value === row.type,
                );
                // M-11: a type already used by another row cannot be
                // picked again — the select disables it, so a
                // duplicate cannot be built in the first place.
                const usedByOthers = new Set(
                  conditions
                    .filter((r) => r.id !== row.id)
                    .map((r) => r.type),
                );
                return (
                  <div key={row.id} className="flex flex-wrap items-center gap-2">
                    <select
                      aria-label="Condition type"
                      className={cn(SELECT_CLASS, "min-w-0 flex-1")}
                      value={row.type}
                      onChange={(e) =>
                        setConditions((rows) =>
                          rows.map((r) =>
                            r.id === row.id
                              ? { ...r, type: e.target.value }
                              : r,
                          ),
                        )
                      }
                    >
                      {CONDITION_TYPES.map((c) => (
                        <option
                          key={c.value}
                          value={c.value}
                          disabled={usedByOthers.has(c.value)}
                        >
                          {c.label}
                        </option>
                      ))}
                    </select>
                    {def?.needsThreshold && (
                      <span className="flex items-center gap-2">
                        <Input
                          aria-label="Threshold percent"
                          className="w-28"
                          inputMode="decimal"
                          value={row.threshold}
                          onChange={(e) =>
                            setConditions((rows) =>
                              rows.map((r) =>
                                r.id === row.id
                                  ? { ...r, threshold: e.target.value }
                                  : r,
                              ),
                            )
                          }
                        />
                        <span className="text-sm text-fg-muted">%</span>
                      </span>
                    )}
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      disabled={conditions.length <= 1}
                      onClick={() =>
                        setConditions((rows) =>
                          rows.filter((r) => r.id !== row.id),
                        )
                      }
                    >
                      Remove
                    </Button>
                  </div>
                );
              })}
            </div>
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="mt-2"
              // M-11: a new row defaults to the first unused type;
              // when all six types are already used there is
              // nothing left to add, so the button disables.
              disabled={conditions.length >= CONDITION_TYPES.length}
              onClick={() =>
                setConditions((rows) => {
                  const used = new Set(rows.map((r) => r.type));
                  const firstUnused =
                    CONDITION_TYPES.find((c) => !used.has(c.value)) ??
                    CONDITION_TYPES[0];
                  const def = CONDITION_TYPES.find(
                    (c) => c.value === firstUnused.value,
                  );
                  return [
                    ...rows,
                    {
                      id: nextConditionId.current++,
                      type: firstUnused.value,
                      threshold: def?.needsThreshold ? "50" : "",
                    },
                  ];
                })
              }
            >
              Add another condition
            </Button>
            <p className="mt-2 text-xs leading-relaxed text-fg-faint">
              Thresholds are percent changes, 0.0001–10000%. A condition
              fires only against its own baseline — volume and trade
              count are compared within the same first-24h window.
            </p>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label
                htmlFor="monitor-cadence"
                className="mb-1.5 block text-sm font-medium text-fg"
              >
                How often to check
              </label>
              <select
                id="monitor-cadence"
                className={SELECT_CLASS}
                value={cadence}
                onChange={(e) => setCadence(Number(e.target.value))}
              >
                {CADENCE_OPTIONS.map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label
                htmlFor="monitor-cooldown"
                className="mb-1.5 block text-sm font-medium text-fg"
              >
                Quiet period after an alert
              </label>
              <select
                id="monitor-cooldown"
                className={SELECT_CLASS}
                value={cooldown}
                onChange={(e) => setCooldown(Number(e.target.value))}
              >
                {COOLDOWN_OPTIONS.map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <Button type="submit" disabled={formBusy}>
            {formBusy ? "Creating…" : "Start watching"}
          </Button>
        </form>
        </ModeDetail>
      </section>

      <section aria-label="Subscriptions">
        <h2 className="font-mono text-label uppercase tracking-widest text-fg-muted">
          {audience === "beginner" ? "Tokens you are watching" : "Subscriptions"}
        </h2>
        {subscriptions.length === 0 ? (
          <p className="mt-3 border-y border-line py-4 text-sm text-fg-muted">
            No subscriptions yet. Start watching a token above, or set
            one up in Telegram with{" "}
            <span className="font-mono text-xs">/monitor</span>.
          </p>
        ) : (
          <ul className="mt-3 divide-y divide-line border-y border-line">
            {subscriptions.map((sub) => (
              <li key={sub.subscription_id} className="py-4">
                <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                  <a
                    href={solscanAccountUrl(sub.mint)}
                    target="_blank"
                    rel="noreferrer"
                    className="font-mono text-sm text-accent underline-offset-4 hover:underline"
                  >
                    {shortAddress(sub.mint, 8, 8)}
                  </a>
                  {stateBadge(sub.state, sub.baseline_status)}
                  <span className="text-xs text-fg-faint">
                    {cadenceLabel(sub.cadence_seconds)}
                    {sub.baseline_status === "partial"
                      ? " · starting point recorded from the pools that could be measured; the rest stays unknown"
                      : sub.baseline_status === "collecting"
                        ? " · collecting the starting point"
                        : sub.baseline_status === "missing"
                          ? " · starting point could not be collected"
                          : sub.baseline_status
                            ? ` · starting point ${sub.baseline_status}`
                            : ""}
                    {sub.created_at
                      ? ` · since ${formatUtcShort(sub.created_at)}`
                      : ""}
                  </span>
                </div>
                {sub.objective && (
                  <p className="mt-1 text-sm text-fg-muted">{sub.objective}</p>
                )}
                {audience === "professional" && (
                  <p className="mt-1 font-mono text-xs text-fg-faint">
                    Watch ID {sub.subscription_id}
                  </p>
                )}
                <ul className="mt-1.5 space-y-0.5 text-sm text-fg-muted">
                  {sub.conditions.map((c, i) => (
                    <li key={i}>
                      {conditionLabel(c.type)}
                      {typeof c.threshold_pct === "number"
                        ? ` ${c.threshold_pct}%`
                        : ""}
                    </li>
                  ))}
                </ul>
                <div className="mt-2.5 flex flex-wrap gap-2">
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={actionBusy !== null}
                    onClick={() => void loadObservations(sub.subscription_id)}
                  >
                    Observations
                  </Button>
                  {sub.state === "active" && (
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={actionBusy !== null}
                      onClick={() =>
                        void runControl(`pause:${sub.subscription_id}`, () =>
                          pauseSubscription(sub.subscription_id),
                        )
                      }
                    >
                      Pause
                    </Button>
                  )}
                  {sub.state === "paused" && (
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={actionBusy !== null}
                      onClick={() =>
                        void runControl(`resume:${sub.subscription_id}`, () =>
                          resumeSubscription(sub.subscription_id),
                        )
                      }
                    >
                      Resume
                    </Button>
                  )}
                  {(sub.state === "active" || sub.state === "paused") && (
                    <Button
                      variant="destructive"
                      size="sm"
                      disabled={actionBusy !== null}
                      onClick={() =>
                        void runControl(`cancel:${sub.subscription_id}`, () =>
                          cancelSubscription(sub.subscription_id),
                        )
                      }
                    >
                      Cancel
                    </Button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      {selected && (
        <section aria-label="Observations">
          <h2 className="font-mono text-label uppercase tracking-widest text-fg-muted">
            {audience === "beginner" ? "What each check saw" : "Observations"} — {shortAddress(selected.mint, 8, 8)}
          </h2>
          <p className="mt-2 text-xs leading-relaxed text-fg-faint">
            Volume and trade count describe the token&apos;s first 24
            hours in every observation — a change between two
            observations is a revision of that window&apos;s data, not
            new activity. Current reserve is shown for context only:
            it is verified unreliable on long-tail pools and is never
            a detection input. Each observation is one check at one
            time — a change is an event, listed below.
          </p>
          {checkLog.length > 0 && (
            <div className="mt-3">
              <h3 className="text-sm font-semibold text-fg">
                Check log — fired, skipped, or gap
              </h3>
              <ol className="mt-2 divide-y divide-line border-y border-line">
                {checkLog.map((entry, index) => (
                  <li
                    key={`${entry.observation_id ?? index}`}
                    className="py-3"
                  >
                    <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
                      <Badge
                        className={
                          entry.status === "fired"
                            ? "border-ok/40 text-ok"
                            : entry.status === "gap"
                              ? "border-accent/40 text-accent"
                              : "border-line-strong text-fg-muted"
                        }
                      >
                        {entry.status}
                      </Badge>
                      <span>{formatUtcShort(entry.checked_at)}</span>
                    </p>
                    <p className="mt-1 text-sm leading-relaxed text-fg-muted">
                      {entry.reason}
                    </p>
                    {Object.values(entry.solana_evidence ?? {}).map(
                      (sol, i) =>
                        sol.solana_slot || sol.measured_liquidity_usd ? (
                          <p
                            key={i}
                            className="mt-1 text-xs leading-relaxed text-fg-faint"
                          >
                            Solana-verified
                            {sol.solana_slot
                              ? ` · slot ${sol.solana_slot}`
                              : ""}
                            {sol.measured_liquidity_usd
                              ? ` · measured pool liquidity ${formatUsd(sol.measured_liquidity_usd)}${sol.measured_liquidity_classification ? ` (${sol.measured_liquidity_classification})` : ""}`
                              : ""}
                          </p>
                        ) : null,
                    )}
                  </li>
                ))}
              </ol>
            </div>
          )}
          {observationsLoading ? (
            <p className="mt-3 border-y border-line py-4 text-sm text-fg-muted">
              Loading observations…
            </p>
          ) : observations.length === 0 ? (
            <p className="mt-3 border-y border-line py-4 text-sm text-fg-muted">
              No observations recorded for this subscription yet.
            </p>
          ) : (
            <ul className="mt-3 divide-y divide-line border-y border-line">
              {observations.map((obs) => (
                <li key={obs.observation_id} className="py-4">
                  <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                    <span className="text-sm font-medium text-fg">
                      {formatUtcShort(obs.observed_at)}
                    </span>
                    {obs.status === "collected" ? (
                      <Badge className="border-ok/40 text-ok">Collected</Badge>
                    ) : (
                      <Badge className="border-danger/40 text-danger">Failed</Badge>
                    )}
                    {obs.investigation_id && (
                      <Link
                        href={`/investigations/${obs.investigation_id}`}
                        className="text-xs text-accent underline-offset-4 hover:underline"
                      >
                        Investigation →
                      </Link>
                    )}
                  </div>
                  {obs.status === "failed" ? (
                    <p className="mt-1 text-sm text-fg-muted">
                      {obs.error ?? "Collection failed — no values recorded."}
                    </p>
                  ) : (
                    <>
                      {obs.coverage && (
                        <p className="mt-1 text-sm text-fg-muted">
                          {obs.coverage.pools_discovered.length} pools
                          discovered · {obs.coverage.market_pools} with
                          market data · {obs.coverage.liquidity_pools}{" "}
                          with liquidity observations
                        </p>
                      )}
                      {obs.gaps.length > 0 && (
                        <p className="mt-1 text-sm text-fg-muted">
                          Gaps: {obs.gaps.join("; ")}
                        </p>
                      )}
                      <ul className="mt-2 space-y-1 text-sm text-fg-muted">
                        {Object.entries(obs.market).map(([pool, row]) => {
                          const liq = obs.liquidity[pool];
                          return (
                            <li key={pool}>
                              <span className="font-mono text-xs text-fg">
                                {shortAddress(pool, 8, 8)}
                              </span>
                              {row.current_price_usd != null
                                ? ` · price ${formatPriceUsd(row.current_price_usd)}`
                                : ""}
                              {row.volume_usd != null
                                ? ` · first-24h volume ${formatUsd(row.volume_usd)}${row.volume_complete ? "" : " (partial)"}`
                                : ""}
                              {row.trade_count != null
                                ? ` · ${formatInt(row.trade_count)} trades`
                                : ""}
                              {liq?.boundary_liquidity_usd != null
                                ? ` · boundary liquidity ${formatUsd(liq.boundary_liquidity_usd)}${liq.classification ? ` (${liq.classification})` : ""}`
                                : ""}
                            </li>
                          );
                        })}
                      </ul>
                      {obs.investigation_id && (
                        <FollowUpConclusion
                          investigationId={obs.investigation_id}
                        />
                      )}
                    </>
                  )}
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      <section aria-label="Recent events">
        <h2 className="font-mono text-label uppercase tracking-widest text-fg-muted">
          {audience === "beginner" ? "Changes we spotted" : "Recent events"}
        </h2>
        {events.length === 0 ? (
          <p className="mt-3 border-y border-line py-4 text-sm text-fg-muted">
            No events yet. An event appears here when a watched change
            crosses the threshold you set — with its baseline, its
            current value, and the follow-up it triggered.
          </p>
        ) : (
          <ul className="mt-3 divide-y divide-line border-y border-line">
            {events.map((evt) => (
              <li key={evt.event_id} className="py-4">
                <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                  <span className="text-sm font-medium text-fg">
                    {evt.event_type.replaceAll("_", " ")}
                  </span>
                  <a
                    href={solscanAccountUrl(evt.mint)}
                    target="_blank"
                    rel="noreferrer"
                    className="font-mono text-xs text-accent underline-offset-4 hover:underline"
                  >
                    {shortAddress(evt.mint, 8, 8)}
                  </a>
                  <span className="text-xs text-fg-faint">
                    {formatUtcShort(evt.detected_at)} · {evt.status}
                  </span>
                </div>
                {evt.description ? (
                  <p className="mt-1 text-sm font-medium text-fg">
                    {evt.description}
                  </p>
                ) : null}
                <p className="mt-1 text-sm leading-relaxed text-muted">
                  {evt.baseline_value != null
                    ? `Baseline ${formatEventValue(evt.baseline_value, evt.units)}`
                    : ""}
                  {evt.current_value != null
                    ? ` → current ${formatEventValue(evt.current_value, evt.units)}`
                    : ""}
                  {evt.delta_pct != null
                    ? ` (${evt.delta_pct >= 0 ? "+" : ""}${evt.delta_pct.toFixed(2)}%)`
                    : ""}
                </p>
                {evt.investigation_id && (
                  <FollowUpConclusion
                    investigationId={evt.investigation_id}
                  />
                )}
                <div className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1 text-xs">
                  {evt.follow_up_task_id && (
                    <Link
                      href={`/tasks/${evt.follow_up_task_id}`}
                      className="text-accent underline-offset-4 hover:underline"
                    >
                      Follow-up task →
                    </Link>
                  )}
                  {evt.investigation_id && (
                    <Link
                      href={`/investigations/${evt.investigation_id}`}
                      className="text-accent underline-offset-4 hover:underline"
                    >
                      Investigation →
                    </Link>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
