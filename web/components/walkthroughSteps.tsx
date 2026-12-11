import { Fragment, type ReactNode } from "react";
import type { CheckReport } from "@/lib/types";
import { findingLabelDefinitions, plainLine } from "@/lib/plainLanguage";
import {
  formatBoundaryLiquidity,
  formatInt,
  formatUsd,
  formatUtcShort,
  shortAddress,
} from "@/lib/format";
import { asUtcIso, COVERAGE_CAPTION } from "@/components/UnderstandVerify";
import { JOB_DEMO_GENERATED_AT } from "@/lib/constants";

/**
 * Walkthrough step content (doc 06 §1.5) — data-driven, never
 * hardcoded to JOB.
 *
 * STAGE LABELS — FOUNDER'S WORDING GOVERNS (4 Dec 2026 ~13:19 WAT):
 *   1 Identify the token
 *   2 Explore market and on-chain activity
 *   3 Understand the findings
 *   4 Verify the evidence
 * Alignment, recorded so the register stays unambiguous: stage 3
 * "Understand the findings" is the SAME stage doc 06 calls
 * "Interpret" (interpret the findings / understand what the findings
 * mean) — same content, founder's label governs. The stage id and
 * the `data-walkthrough` anchor stay "interpret" (stable
 * content-model id per DESIGN_INVENTORY §3); only the label changed.
 *
 * Every stage teaches four things, in order (§1.2): what the user
 * is looking at; why it matters; what the evidence establishes
 * (with classification, plus what is not known); what to
 * investigate next (one concrete action). If a stage cannot fill
 * all four honestly from the current investigation's data, it
 * states the unknown instead of inventing a filling.
 *
 * Slice 4 (beginner readability, plan §8): the tour teaches
 * meaning. "Why it matters" is an explicit "What this means for
 * you" line in every stage; stage 2 defines the terms it uses
 * from the glossary (plainLine); stage 3 lists the finding-label
 * definitions (G23) from the same shared source as the §A
 * footer (findingLabelDefinitions). Four stages, anchors,
 * once-only auto-show, dismissal persistence, and the §7.1
 * no-distant-auto-scroll rule are unchanged.
 *
 * JOB appears ONLY as the labelled worked example
 * (JOB_WORKED_EXAMPLE_DATA), reached via an explicit link — never
 * as the default content (§1.4).
 */

/** Demo JOB report timestamp (API_CONTRACT §1) — derived from the
 *  single literal in lib/constants. */
export const JOB_GENERATED_AT = JOB_DEMO_GENERATED_AT;

export type WalkthroughStageId = "identify" | "explore" | "interpret" | "verify";

export interface WalkthroughStageMeta {
  id: WalkthroughStageId;
  /** Founder's stage label — shown as the card title. */
  label: string;
  /** Short badge form, the leading verb of the founder label. */
  badge: string;
  /** data-walkthrough anchor on the real spine section. */
  anchor: WalkthroughStageId;
}

export const WALKTHROUGH_STAGES: WalkthroughStageMeta[] = [
  { id: "identify", label: "Identify the token", badge: "Identify", anchor: "identify" },
  {
    id: "explore",
    label: "Explore market and on-chain activity",
    badge: "Explore",
    anchor: "explore",
  },
  {
    id: "interpret",
    label: "Understand the findings",
    badge: "Understand",
    anchor: "interpret",
  },
  { id: "verify", label: "Verify the evidence", badge: "Verify", anchor: "verify" },
];

export interface MeasuredPoolData {
  address: string;
  venue: string | null;
  createdAt: string | null;
  liquidityUsd: string | null;
  classification: string | null;
  rulesVersion: string | null;
  boundaryTxHash: string | null;
  walkRowsExamined: number | null;
  lpEventCount: number | null;
  unknownEventCount: number | null;
}

/** The investigation facts a walkthrough stage may quote. Every
 *  field comes from the report record — nothing is invented. */
export interface WalkthroughData {
  tokenName: string;
  tokenSymbol: string | null;
  mint: string;
  identityConfidence: string | null;
  poolsDiscovered: number;
  poolsSelectedForMeasurement: number;
  poolsMeasured: number;
  poolsIdentifiedOnly: number;
  poolsComplete: boolean;
  measuredPool: MeasuredPoolData | null;
  tradeCount: number | null;
  volumeUsd: string | null;
  volumeComplete: boolean;
  pagesFetched: number | null;
  windowFrom: string | null;
  windowTo: string | null;
  verdict: string;
  generatedAt: string;
}

/** Derive walkthrough data from the engine report. Null when there
 *  is no report (running / failed investigation) — the walkthrough
 *  does not run over an investigation with no findings. */
export function deriveWalkthroughData(
  report: CheckReport | null,
): WalkthroughData | null {
  if (!report) return null;
  const identity = report.identity;
  const pools = identity.pools ?? [];
  const measuredPair = report.liquidity_observations
    .map((observation) => ({
      observation,
      pool: pools.find(
        (pool) =>
          pool.address === observation.pool && pool.measurable_candidate,
      ) ?? null,
    }))
    .find(
      ({ observation, pool }) =>
        pool !== null &&
        !observation.error &&
        Boolean(observation.classification) &&
        observation.classification !== "UNAVAILABLE" &&
        observation.boundary_liquidity_usd !== null,
    );
  const measuredPoolRecord = measuredPair?.pool ?? null;
  const obs = measuredPair?.observation ?? null;
  const selectedCandidate = measuredPoolRecord ?? pools.find((pool) => pool.measurable_candidate) ?? null;
  const market = report.market.find((item) =>
    selectedCandidate ? item.pool === selectedCandidate.address : false,
  ) ?? null;
  const selectedCount = selectedCandidate ? 1 : 0;
  const measuredCount = measuredPair ? 1 : 0;

  return {
    tokenName: identity.name ?? "Unknown token",
    tokenSymbol: identity.symbol,
    mint: report.mint,
    identityConfidence: identity.confidence,
    poolsDiscovered: pools.length,
    poolsSelectedForMeasurement: selectedCount,
    poolsMeasured: measuredCount,
    poolsIdentifiedOnly: pools.length - selectedCount,
    poolsComplete: identity.pools_complete,
    measuredPool:
      measuredPoolRecord &&
      obs &&
      !obs.error &&
      Boolean(obs.classification) &&
      obs.classification !== "UNAVAILABLE" &&
      obs.boundary_liquidity_usd !== null
        ? {
            address: measuredPoolRecord.address,
            venue: measuredPoolRecord.program,
            createdAt: measuredPoolRecord.pool_created_at,
            liquidityUsd: obs.boundary_liquidity_usd,
            classification: obs.classification,
            rulesVersion: obs.classification_version,
            boundaryTxHash: obs.boundary_tx_hash,
            // The walk examined 584 rows for JOB; the count is not
            // a field on the observation, so it is carried only via
            // the limitation text. Unknown here — never invented.
            walkRowsExamined: null,
            lpEventCount: obs.lp_event_count,
            unknownEventCount: obs.unknown_event_count,
          }
        : null,
    tradeCount: market?.trade_count ?? null,
    volumeUsd: market?.volume_usd ?? null,
    volumeComplete: market?.volume_complete ?? false,
    pagesFetched: market?.pages_fetched ?? null,
    windowFrom: market?.from_iso ?? null,
    windowTo: market?.to_iso ?? null,
    verdict: report.verdict,
    generatedAt: report.generated_at_utc,
  };
}

/**
 * The ONLY worked example permitted (doc 06 §1.6). Fixed JOB facts
 * from the demo record (API_CONTRACT §1 / DESIGN_INVENTORY §7;
 * investigation 7d9b7560…, generated 2026-12-10T18:28:00Z, the
 * bundled judge fixture) — never altered to fit a design. Shown
 * only behind an explicit "See a worked example" link, labelled
 * as a demonstration.
 */
export const JOB_WORKED_EXAMPLE_DATA: WalkthroughData = {
  tokenName: "JOB",
  tokenSymbol: "JOB",
  mint: "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump",
  identityConfidence: "MEDIUM",
  poolsDiscovered: 27,
  poolsSelectedForMeasurement: 1,
  poolsMeasured: 1,
  poolsIdentifiedOnly: 26,
  poolsComplete: true,
  measuredPool: {
    address: "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8",
    venue: "pumpswap",
    createdAt: "2026-10-27T19:13:28Z",
    liquidityUsd: "131859.8152311924669298374029",
    classification: "EXACT",
    rulesVersion: "2026-12-03.3",
    boundaryTxHash:
      "52uZBtUyRxXG1B6u9S6i7YhmW1qHZuNFtpLsbSscMjYsrK2Wq796m9Wa2bW2bFL3nCA9iug2RA4cBV8iuM1aLYp",
    walkRowsExamined: 584,
    lpEventCount: 0,
    unknownEventCount: 0,
  },
  tradeCount: 16910,
  volumeUsd: "903181.4792070998999720388575",
  volumeComplete: true,
  pagesFetched: 172,
  windowFrom: "2026-10-27T19:13",
  windowTo: "2026-10-28T19:13:28Z",
  verdict: "Checks run as described below; no risk conclusion is drawn.",
  generatedAt: JOB_GENERATED_AT,
};

/** Label carried by the worked-example / demonstration rendering.
 *  The date is derived from the demo record's generated-at, so it
 *  cannot go stale independently of the record it names. */
export const WORKED_EXAMPLE_LABEL = `Worked example — JOB, investigated ${JOB_GENERATED_AT.slice(0, 10)}.`;

export const DEMONSTRATION_LABEL = `Demonstration — worked example · JOB, investigated ${JOB_GENERATED_AT.slice(0, 10)} · demo record, a genuine stored investigation, not a live investigation.`;

export interface WalkthroughStep {
  meta: WalkthroughStageMeta;
  /** What is this? — one plain sentence. */
  whatIs: ReactNode;
  /** What does it do for me? — one plain sentence. */
  whatDoes: ReactNode;
  /** One concrete thing it tells me — a real figure from the
   *  current investigation, with its classification. */
  concrete: ReactNode;
  /** What to look at next — one concrete action. */
  next: ReactNode;
  /** Short concrete fact for the four-stage demo overview strip
   *  (founder decision 4 Dec 2026 ~13:19 WAT): the stage's real-data
   *  headline, in one line. */
  demoFact: ReactNode;
}

function Mono({ children }: { children: ReactNode }) {
  return (
    <span className="font-mono text-xs text-fg break-all">{children}</span>
  );
}

function Tag({
  tone,
  children,
}: {
  tone: "exact" | "partial" | "approximate" | "unknown" | "neutral";
  children: ReactNode;
}) {
  return (
    <span
      className={
        tone === "exact"
          ? "font-mono text-xs font-semibold text-accent"
          : tone === "partial"
            ? "font-mono text-xs font-semibold text-warn"
            : tone === "approximate" || tone === "neutral"
              ? "font-mono text-xs font-semibold text-fg-muted"
              : "font-mono text-xs font-semibold text-fg-faint"
      }
    >
      {children}
    </span>
  );
}

/**
 * Slice 4 (beginner readability, plan §8): the tour teaches
 * meaning, not just movement. One glossary definition, rendered
 * from the shared source in plainLanguage.ts so the tour and the
 * report can never disagree. Renders nothing when the term has
 * no entry — never invented. `label` is the display form when
 * it differs from the glossary term string.
 */
function GlossaryDef({ term, label }: { term: string; label?: string }) {
  const line = plainLine(term);
  if (!line) return null;
  return (
    <>
      <strong className="font-semibold text-fg">{label ?? term}</strong> —{" "}
      {line}
    </>
  );
}

/**
 * The four finding-label definitions (G23), rendered from the
 * shared source in plainLanguage.ts — the same source as the §A
 * findings footer (slice 3), so the tour and the report can
 * never disagree.
 */
function LabelDefinitions() {
  const defs = findingLabelDefinitions();
  return (
    <>
      {defs.map((d, i) => (
        <Fragment key={d.label}>
          {i > 0 ? <br /> : null}
          <strong className="font-semibold text-fg">{d.label}</strong> —{" "}
          {d.plain}
        </Fragment>
      ))}
    </>
  );
}

function venueLabel(venue: string | null): string {
  switch ((venue ?? "").toLowerCase()) {
    case "pumpswap":
      return "PumpSwap";
    case "pump.fun bonding curve":
      return "Pump.fun bonding curve";
    case "manifest":
      return "Manifest";
    case "meteora-damm-v2":
      return "Meteora DAMM v2";
    case "orca":
      return "Orca";
    case "meteora":
      return "Meteora";
    default:
      return venue ?? "unknown venue";
  }
}

/**
 * Build the four stages from the investigation's own data. `data`
 * is the investigation being viewed; pass JOB_WORKED_EXAMPLE_DATA
 * only for the labelled worked example / demonstration.
 */
export function buildWalkthroughSteps(data: WalkthroughData): WalkthroughStep[] {
  const tokenLabel = data.tokenSymbol
    ? `${data.tokenName} / ${data.tokenSymbol}`
    : data.tokenName;
  const measured = data.measuredPool;
  const liquidityFigure =
    measured && measured.liquidityUsd
      ? formatBoundaryLiquidity(measured.liquidityUsd, measured.classification)
      : null;
  const liquidityTone =
    measured?.classification === "EXACT"
      ? "exact"
      : measured?.classification === "PARTIAL"
        ? "partial"
        : measured?.classification === "APPROXIMATE"
          ? "approximate"
          : "unknown";

  const scopeParts: string[] = ["where the token trades"];
  if (data.tradeCount !== null) scopeParts.push("how much trading was measured");
  if (measured) scopeParts.push("the selected pool’s boundary-liquidity measurement");
  const scope =
    scopeParts.length > 1
      ? `${scopeParts.slice(0, -1).join(", ")} and ${scopeParts[scopeParts.length - 1]}`
      : scopeParts[0];

  return [
    {
      meta: WALKTHROUGH_STAGES[0],
      whatIs: (
        <>
          This is the token being investigated — its name and its
          address (called a &ldquo;mint&rdquo;), the long string of
          letters and numbers that identifies this one token and no
          other.
        </>
      ),
      whatDoes: (
        <>
          What this means for you: the whole report stands or falls
          on this mint — every pool, trade, and figure that follows
          is about this one token and nothing else.
        </>
      ),
      concrete: (
        <>
          {tokenLabel} was investigated from its mint address{" "}
          <Mono>{shortAddress(data.mint, 8, 8)}</Mono>. Tailproof was
          asked to check {scope}. Identity classification:{" "}
          <strong className="font-semibold text-fg">
            {data.identityConfidence ?? "Unknown"}
          </strong>
          .
        </>
      ),
      next: (
        <>
          Move to the market activity — the places this token trades
          and what was measured there.
        </>
      ),
      demoFact: (
        <>
          {tokenLabel} · mint <Mono>{shortAddress(data.mint, 8, 8)}</Mono>{" "}
          · identity {data.identityConfidence ?? "Unknown"}
        </>
      ),
    },
    {
      meta: WALKTHROUGH_STAGES[1],
      whatIs: (
        <>
          This section lists the places the token trades (called
          &ldquo;pools&rdquo; — shared pots of tokens that buyers and
          sellers trade against) and the trading that was actually
          measured in each one.
          <br />
          <strong className="font-semibold text-fg">
            Terms used here:
          </strong>
          <br />
          <GlossaryDef term="Boundary liquidity" />
          <br />
          <GlossaryDef
            term="Measurable candidate / measurable"
            label="Measurable"
          />
          <br />
          <GlossaryDef term="Identified-only" />
        </>
      ),
      whatDoes: (
        <>
          What this means for you: you see what was actually
          measured before any interpretation — so a big number here
          is still only a lower bound when its label says PARTIAL,
          and a missing number is unknown, not zero. Two kinds of
          evidence appear here, and they are not the same: the
          trading figures are market observations from CoinGecko —
          what the provider returned at check time, cached, not
          live — while boundary liquidity is measured on-chain from
          the pool&apos;s own vaults and verified transaction by
          transaction. A market observation is never stated as if it
          were an on-chain measurement.
        </>
      ),
      concrete: (
        <>
          {formatInt(data.poolsDiscovered)} trading places were identified.
          {" "}{formatInt(data.poolsSelectedForMeasurement)} pool
          {data.poolsSelectedForMeasurement === 1 ? " was" : "s were"}
          selected for a measurement attempt. A usable boundary-liquidity
          measurement was completed for {formatInt(data.poolsMeasured)}
          of them
          {measured && liquidityFigure ? (
            <>
              : the {venueLabel(measured.venue)} pool
              {measured.createdAt
                ? ` created ${formatUtcShort(asUtcIso(measured.createdAt))}`
                : ""}{" "}
              at <Mono>{liquidityFigure}</Mono>{" "}
              <Tag tone={liquidityTone}>{measured.classification ?? "Unknown"}</Tag>
            </>
          ) : data.poolsSelectedForMeasurement > 0 ? (
            ": the selected candidate did not produce a usable classified figure — liquidity is unknown, not zero"
          ) : (
            ": no pool was selected for measurement — liquidity is unknown, not zero"
          )}
          . {data.poolsIdentifiedOnly > 0 ? (
            <>
              The other {formatInt(data.poolsIdentifiedOnly)} pools were
              identified only; no liquidity figures were retrieved for them.
            </>
          ) : null}
          {data.tradeCount !== null && data.volumeUsd !== null ? (
            <>
              {" "}
              On the {measured ? "measured pool" : "selected pool candidate"},
              {formatInt(data.tradeCount)} trades worth{" "}
              <Mono>{formatUsd(data.volumeUsd)}</Mono> were recorded in its
              first 24 hours, marked{" "}
              {data.volumeComplete ? (
                <>
                  <Tag tone="neutral">COMPLETE</Tag>: the whole window
                  was retrieved, so it is a complete total, not a lower
                  bound.
                </>
              ) : (
                <>
                  <Tag tone="partial">PARTIAL</Tag>: the record stopped
                  at a page limit, so it is a lower bound, not a
                  complete total.
                </>
              )}{" "}
              Those trading figures are a CoinGecko market
              observation, checked {formatUtcShort(asUtcIso(data.generatedAt))}
              — a cached record, not live market data.
            </>
          ) : null}
        </>
      ),
      next: (
        <>
          Move to what the findings mean — which claims the evidence
          supports, and which it does not.
        </>
      ),
      demoFact: (
        <>
          {formatInt(data.poolsDiscovered)} pools identified ·{" "}
          {formatInt(data.poolsSelectedForMeasurement)} selected ·{" "}
          {formatInt(data.poolsMeasured)} measured ·{" "}
          {data.tradeCount !== null && data.volumeUsd !== null ? (
            <>
              {formatInt(data.tradeCount)} trades /{" "}
              <Mono>{formatUsd(data.volumeUsd)}</Mono>{" "}
              {data.volumeComplete ? (
                <Tag tone="neutral">COMPLETE</Tag>
              ) : (
                <Tag tone="partial">PARTIAL</Tag>
              )}{" "}
              (CoinGecko)
            </>
          ) : (
            "no trading measured"
          )}
        </>
      ),
    },
    {
      meta: WALKTHROUGH_STAGES[2],
      whatIs: (
        <>
          This is Tailproof&apos;s plain-language reading of the
          investigation. Every claim carries a label showing how solid
          it is: EXACT means the figure passed the stated checks; PARTIAL
          means the result is incomplete; APPROXIMATE means it is an
          estimate; UNKNOWN means it was not established at all.
          <br />
          <strong className="font-semibold text-fg">
            The findings themselves carry a second set of labels:
          </strong>
          <br />
          <LabelDefinitions />
        </>
      ),
      whatDoes: (
        <>
          What this means for you: the labels tell you how far to
          trust each claim. A big number with a PARTIAL label is
          still a lower bound. A missing number is unknown, not
          zero. And nothing here says whether the token is safe or
          risky — no label changes that.
        </>
      ),
      concrete: (
        <>
          {measured && liquidityFigure ? (
            <>
              Boundary liquidity is <Mono>{liquidityFigure}</Mono>,
              marked <Tag tone={liquidityTone}>{measured.classification ?? "Unknown"}</Tag>{" "}
              (under rules {measured.rulesVersion ?? "unknown"}).{" "}
            </>
          ) : (
            <>
              No headline liquidity figure was measured in this
              investigation — that absence is itself a finding.{" "}
            </>
          )}
          But the verdict is: &ldquo;{data.verdict}&rdquo; Tailproof
          does not say whether the token is safe or risky — that
          conclusion is not drawn from this evidence.{" "}
          <strong className="font-semibold text-fg">
            {COVERAGE_CAPTION}
          </strong>{" "}
          What was not measured is not the same as nothing being
          there. The labels also tell you where a figure came from:
          the EXACT label sits on the on-chain measurement, the
          PARTIAL label sits on the CoinGecko market observation.
          Evidence is where the detail behind these claims lives — the
          pool address, the measurement record, the methodology note.
        </>
      ),
      next: (
        <>
          Check the evidence yourself — open the records behind a
          finding and confirm it independently.
        </>
      ),
      demoFact: (
        <>
          {measured && liquidityFigure ? (
            <>
              <Mono>{liquidityFigure}</Mono>{" "}
              <Tag tone={liquidityTone}>{measured.classification ?? "Unknown"}</Tag>{" "}
              (on-chain) · verdict: no risk conclusion drawn
            </>
          ) : (
            "No headline figure measured · verdict: no risk conclusion drawn"
          )}
        </>
      ),
    },
    {
      meta: WALKTHROUGH_STAGES[3],
      whatIs: (
        <>
          Every finding links to the record it came from — the
          pool&apos;s address, the transactions that were counted, the
          time each was recorded — so you can open the underlying
          evidence and check it.
        </>
      ),
      whatDoes: (
        <>
          What this means for you: you never have to take
          Tailproof&apos;s word for a claim — the evidence stays
          attached to the finding it supports, and the links take
          you to the public record, not to another Tailproof page.
          Evidence also shows the source and the time for every
          finding: CoinGecko market observations carry their check
          time and are cached, not live; on-chain evidence carries
          its transaction and its measurement time.
        </>
      ),
      concrete: (
        <>
          {measured ? (
            <>
              The {venueLabel(measured.venue)} pool address{" "}
              <Mono>{shortAddress(measured.address, 8, 8)}</Mono> and
              its creation date{" "}
              {measured.createdAt ? (
                <Mono>{measured.createdAt}</Mono>
              ) : (
                "unknown"
              )}{" "}
              are shown with the finding, so you can look the pool up
              and confirm it exists.
            </>
          ) : (
            <>
              No pool was measured in this investigation, so there is
              no pool address to look up — that absence is stated
              here instead of borrowing a record from another
              investigation.
            </>
          )}
        </>
      ),
      next: (
        <>
          You are on your own now. Switch between Verdict and
          Evidence whenever you want more or less detail — the findings
          do not change. Start your next investigation from the mint
          input.
        </>
      ),
      demoFact: (
        <>
          {measured ? (
            <>
              Pool <Mono>{shortAddress(measured.address, 8, 8)}</Mono> ·{" "}
              created{" "}
              {measured.createdAt ? (
                <Mono>{measured.createdAt}</Mono>
              ) : (
                "unknown"
              )}
            </>
          ) : (
            "No measured pool to look up"
          )}
        </>
      ),
    },
  ];
}
