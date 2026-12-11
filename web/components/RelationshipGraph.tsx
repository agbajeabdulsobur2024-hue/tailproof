/**
 * Relationship graph (readability programme, Phase 2, R2).
 *
 * The Chainalysis-style investigation map, rebuilt Dec 2026 as
 * the founder's mockup hub-and-spoke (PR #22's dense five-column
 * grid was rejected as "aesthetically nonsense and not really
 * presentable"). The token sits at the centre; four grouped nodes
 * sit around it — DEX Pools, Liquidity Evidence, Market Activity,
 * Wallet Relationships — each an icon, a label, a coloured status
 * dot with its word (green Verified, amber Partial, grey
 * Unknown), and a scope line saying how much was investigated and
 * how much of it is settled. One glance. Click (or tap) a node to
 * expand it into its detail — the individual items, each
 * selectable for its evidence — without losing the picture
 * (progressive disclosure; Arkham Visualizer grammar: whole map
 * first, exact values on click, break a big node apart on
 * demand).
 *
 * The hub is a grouping of `deriveRelationshipGraph`
 * (web/lib/relationshipGraph.ts), which derives from the report
 * JSON only — the same served report object the L1 conclusion
 * block above renders from, so the map is a view of the
 * investigation, not a separate artefact. Every node and edge
 * traces to a real report field, every relationship carries one
 * of the four confidence labels (verified / inferred /
 * unverified / unresolved), and every unresolved relationship is
 * shown as unresolved with its reason instead of being dropped.
 * The centre carries the served R1 conclusion (assessment and
 * confidence level) and the identity/provenance line — creator
 * and creation-transaction signer, visible in the collapsed hub,
 * never only inside an expansion. The direction statement is NOT
 * repeated here; it lives in the conclusion block above (one
 * fact, one place).
 *
 * The fourth node is "Liquidity Evidence", never "Liquidity
 * Providers": no LP identity data exists in any report, so the
 * node shows the liquidity evidence the report supports — the
 * measured pool's boundary liquidity, its vault, the LP-events
 * walk, the §10 lock fact — and states plainly that no provider
 * identities exist. Its lock status comes from the §10 risk
 * fact, the same fact the served R1 conclusion consults, so the
 * map cannot contradict the served conclusion (R4, PR #23).
 *
 * The lists below the hub are the navigable interface and the
 * complete record: every node and every edge is a button (in
 * the lists) and selectable from an expansion; selecting one
 * opens the detail panel with the confidence reason, the facts,
 * and the route to the supporting evidence (Solscan for an
 * on-chain address or transaction, the evidence section for a
 * stored evidence file). No risk tier, no safety score, no
 * recommendation (founder D0/D4); the conclusion block above
 * this map is untouched.
 *
 * Confidence is colour AND word, never colour alone: the dot
 * always sits next to its word, and the pill in an expansion
 * always names the label. Unresolved is a dashed edge in the
 * lists and neutral grey — UNKNOWN is never red in this product.
 */
"use client";

import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  bubbleAtMinimumSize,
  bubbleClusterHint,
  bubbleDetail,
  bubbleEmphasis,
  bubbleInnerText,
  bubbleVenueSummaries,
  deriveBubbleClusters,
  deriveHubGroups,
  deriveRelationshipGraph,
  layoutBubbleCluster,
  type BubbleCluster,
  type BubbleEmphasis,
  type BubblePlacement,
  type ClusterBubble,
  type HubGroup,
  type HubGroupId,
  type HubStatus,
  type RelationshipConfidence,
  type RelationshipGraphData,
  type RelationshipNodeKind,
} from "@/lib/relationshipGraph";
import type { CheckReport } from "@/lib/types";
import {
  formatUsd,
  shortAddress,
  solscanAccountUrl,
  solscanTxUrl,
} from "@/lib/format";
import {
  ClassificationPill,
  EyebrowLabel,
  SurfaceCard,
} from "@/components/ui/telemetry";
import { cn } from "@/lib/utils";

/** Layout effect on the client (measure before paint), plain
 *  effect during SSR where there is nothing to measure. */
const useIsomorphicLayoutEffect =
  typeof window !== "undefined" ? useLayoutEffect : useEffect;

function kindLabel(kind: RelationshipNodeKind): string {
  switch (kind) {
    case "token":
      return "Token";
    case "pool":
      return "Pool";
    case "pool-group":
      return "Pools";
    case "venue":
      return "Venue";
    case "wallet":
      return "Wallet";
    case "vault":
      return "Vault";
    case "activity":
      return "Activity";
  }
}

/** Money facts are stored raw in the derivation; the component
 *  formats them, so the graph never shows an unformatted
 *  28-digit decimal. */
function formatFactValue(label: string, value: string): string {
  if (
    (label === "Volume" || label === "Boundary liquidity") &&
    value !== "not recorded" &&
    !Number.isNaN(Number(value))
  ) {
    return formatUsd(value);
  }
  return value;
}

function confidenceTone(
  confidence: RelationshipConfidence,
): "exact" | "partial" | "neutral" {
  switch (confidence) {
    case "verified":
      return "exact";
    case "inferred":
      return "partial";
    case "unverified":
    case "unresolved":
      return "neutral";
  }
}

function hubStatusWord(status: HubStatus): string {
  switch (status) {
    case "verified":
      return "Verified";
    case "partial":
      return "Partial";
    case "unknown":
      return "Unknown";
  }
}

/** Status-dot colour, from the product's own chip tokens:
 *  verified green, partial amber, unknown grey. The word
 *  always sits next to the dot — never colour alone. */
function hubStatusDot(status: HubStatus): string {
  switch (status) {
    case "verified":
      return "var(--color-chip-exact-text)";
    case "partial":
      return "var(--color-chip-partial-text)";
    case "unknown":
      return "var(--color-seg-identified)";
  }
}

function hubStatusTone(
  status: HubStatus,
): "exact" | "partial" | "neutral" {
  switch (status) {
    case "verified":
      return "exact";
    case "partial":
      return "partial";
    case "unknown":
      return "neutral";
  }
}

/** Collapsed-hub scope line with money figures formatted
 *  (the lib stores them raw). Dune's rule, applied to one
 *  line: what was measured, the value and unit, and what it
 *  does not establish — the "lock unknown" / "partial lower
 *  bound" qualifier travels with the figure, never apart. */
function groupSummary(group: HubGroup): string {
  if (group.id === "liquidity" && group.boundaryUsd !== null) {
    return `Boundary ${formatUsd(group.boundaryUsd)} measured · lock ${group.lockWord ?? "unknown"}`;
  }
  if (group.id === "market" && group.volumeUsd !== null) {
    const trades =
      group.tradeCount !== null
        ? ` · ${group.tradeCount.toLocaleString("en-US")} trades`
        : "";
    const completeness =
      group.volumeComplete === true ? "complete" : "partial lower bound";
    return `First-24h ${formatUsd(group.volumeUsd)}${trades} · ${completeness}`;
  }
  return group.summary;
}

function EvidenceRefs({ refs }: { refs: string[] }) {
  if (refs.length === 0) return null;
  return (
    <div>
      <p className="text-xs font-medium text-muted">Supporting evidence</p>
      <ul className="mt-1 space-y-1">
        {refs.map((ref) => (
          <li
            key={ref}
            className="font-mono text-xs leading-relaxed text-faint break-all"
          >
            {ref}
          </li>
        ))}
      </ul>
      <p className="mt-1.5 text-xs leading-relaxed text-faint">
        <a
          href="#evidence"
          className="text-accent underline-offset-4 hover:underline"
        >
          See the evidence section
        </a>{" "}
        for the stored files behind these references.
      </p>
    </div>
  );
}

/** Inline icons (stroke, currentColor): simple geometry, no
 *  emoji, no image dependency. */
function PoolsIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className="h-5 w-5 shrink-0"
    >
      <path d="M12 3.5s6 6.3 6 10.2a6 6 0 0 1-12 0C6 9.8 12 3.5 12 3.5Z" />
    </svg>
  );
}

function LiquidityIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className="h-5 w-5 shrink-0"
    >
      <rect x="5" y="10.5" width="14" height="9.5" rx="2" />
      <path d="M8 10.5V8a4 4 0 0 1 8 0v2.5" />
    </svg>
  );
}

function MarketIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      aria-hidden="true"
      className="h-5 w-5 shrink-0"
    >
      <path d="M5 20v-6" />
      <path d="M10.5 20V9" />
      <path d="M16 20v-9" />
      <path d="M21 20v-13" />
    </svg>
  );
}

function WalletIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className="h-5 w-5 shrink-0"
    >
      <rect x="3" y="6" width="18" height="14" rx="2" />
      <path d="M3 10h18" />
      <circle cx="17" cy="15" r="1" fill="currentColor" stroke="none" />
    </svg>
  );
}

function groupIcon(id: HubGroupId) {
  switch (id) {
    case "pools":
      return <PoolsIcon />;
    case "liquidity":
      return <LiquidityIcon />;
    case "market":
      return <MarketIcon />;
    case "wallets":
      return <WalletIcon />;
  }
}

/** Bubble fill / border / text by evidence status — the hub's
 *  own chip tokens, so a bubble's colour means exactly what the
 *  status dot above it means. Grey is unmeasured, unidentified
 *  or unresolved; the caption says which. */
function bubbleTone(status: HubStatus): {
  background: string;
  border: string;
  text: string;
} {
  switch (status) {
    case "verified":
      return {
        background: "var(--color-chip-exact-bg)",
        border: "var(--color-chip-exact-border)",
        text: "var(--color-chip-exact-text)",
      };
    case "partial":
      return {
        background: "var(--color-chip-partial-bg)",
        border: "var(--color-chip-partial-border)",
        text: "var(--color-chip-partial-text)",
      };
    case "unknown":
      return {
        background: "var(--color-chip-neutral-bg)",
        border: "var(--color-chip-neutral-border)",
        text: "var(--color-chip-neutral-text)",
      };
  }
}

function bubbleValue(bubble: ClusterBubble): string | null {
  if (bubble.valueLabel === null) return null;
  if (bubble.valueKind === "usd") return formatUsd(bubble.valueLabel);
  return bubble.valueLabel;
}

function ClusterBubbleButton({
  bubble,
  cluster,
  placement,
  emphasis,
  index,
  onTap,
  onHover,
  buttonRef,
}: {
  bubble: ClusterBubble;
  cluster: BubbleCluster;
  placement: BubblePlacement;
  emphasis: BubbleEmphasis;
  index: number;
  onTap: (bubble: ClusterBubble) => void;
  onHover: (id: string | null) => void;
  buttonRef: (element: HTMLButtonElement | null) => void;
}) {
  const tone = bubbleTone(bubble.status);
  const value = bubbleValue(bubble);
  const selected = emphasis === "selected";
  const dimmed = emphasis === "dimmed";
  const sized = bubble.sizeValue !== null && bubble.sizeUnit !== null;
  const detail = bubbleDetail(cluster, bubble.id);
  const label =
    `${bubble.label}${value ? ` — ${value}` : ""}. ${hubStatusWord(bubble.status)}` +
    `${bubble.confidenceNote ? `. ${bubble.confidenceNote}` : ""}` +
    `${detail?.rankLabel ? ` ${detail.rankLabel}.` : ""}` +
    `${bubble.rankNote ? ` ${bubble.rankNote}` : ""}` +
    `${bubbleAtMinimumSize(bubble, cluster) ? " Drawn at the minimum visual size; its size does not show its magnitude." : ""}` +
    `${!sized ? " Not sized." : ""} ${bubble.detail}`;
  const text = bubbleInnerText(bubble, cluster, placement.diameter, value);
  const primaryLength = text.primary?.length ?? 0;
  const primaryFontSize =
    placement.diameter >= 100
      ? 14
      : placement.diameter >= 80
        ? primaryLength > 9
          ? 11
          : 12.5
        : placement.diameter >= 64
          ? primaryLength > 9
            ? 10
            : 11.5
          : placement.diameter >= 44
            ? 10
            : 11;
  return (
    <button
      ref={buttonRef}
      type="button"
      onClick={(event) => {
        event.stopPropagation();
        onTap(bubble);
      }}
      onMouseEnter={() => onHover(bubble.id)}
      onMouseLeave={() => onHover(null)}
      onFocus={() => onHover(bubble.id)}
      onBlur={() => onHover(null)}
      aria-pressed={selected}
      aria-label={label}
      title={label}
      className="group absolute flex shrink-0 cursor-pointer items-center justify-center rounded-full outline-none transition-[opacity] duration-200 [transition-timing-function:var(--ease-out-strong)] focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2"
      style={{
        left: placement.x,
        top: placement.y,
        width: placement.hitDiameter,
        height: placement.hitDiameter,
        transform: "translate(-50%, -50%)",
        opacity: dimmed ? 0.32 : 1,
        zIndex: selected ? 3 : emphasis === "connected" || emphasis === "highlighted" ? 2 : 1,
      }}
    >
      <span
        aria-hidden="true"
        className={cn(
          "bubble-pop flex flex-col items-center justify-center border px-1.5 text-center transition-[transform,box-shadow,background-color] duration-200 [transition-timing-function:var(--ease-out-strong)] group-active:scale-[0.96] motion-reduce:transition-none motion-reduce:active:scale-100 motion-reduce:group-hover:scale-100 [@media(hover:hover)]:group-hover:scale-[1.06]",
          // Sized bubbles are circles (area encodes the
          // figure); unsized bubbles are squares, a distinct
          // form that cannot be read as a magnitude.
          sized ? "rounded-full" : "rounded-[26%]",
          selected && "scale-[1.05] motion-reduce:scale-100",
        )}
        style={{
          width: placement.diameter,
          height: placement.diameter,
          backgroundColor: tone.background,
          borderColor:
            selected || emphasis === "connected" || emphasis === "highlighted"
              ? "var(--color-accent)"
              : bubble.status === "unknown"
                ? "var(--color-seg-identified)"
                : tone.border,
          borderWidth: selected ? 2.5 : emphasis === "connected" || emphasis === "highlighted" ? 2 : 1.25,
          borderStyle: bubble.dashed ? "dashed" : "solid",
          color: tone.text,
          boxShadow: selected
            ? "0 0 0 4px var(--color-accent-tint), 0 10px 24px rgba(17,24,39,0.14)"
            : "0 2px 8px rgba(17,24,39,0.07)",
          animationDelay: `${Math.min(index, 18) * 22}ms`,
        }}
      >
        {text.primary !== null && (
          <span
            className="block max-w-full font-semibold leading-tight [overflow-wrap:normal] [word-break:normal]"
            style={{ fontSize: primaryFontSize }}
          >
            {text.primary}
          </span>
        )}
        {text.secondary !== null && (
          <span className="mt-0.5 block max-w-full text-[9px] font-medium uppercase leading-tight opacity-80 [overflow-wrap:normal] [word-break:normal]">
            {text.secondary}
          </span>
        )}
      </span>
    </button>
  );
}

/**
 * The interactive bubble cluster inside one hub group's
 * expansion, above the text rows. Presentation of
 * `deriveBubbleClusters` + the pure interactive derivations
 * (`layoutBubbleCluster`, `bubbleEmphasis`, `bubbleDetail`) —
 * see the evidence rules there. Text rows stay below; the
 * bubbles supplement them, never replace them.
 *
 * Interaction: tap/click (or Enter/Space on a focused bubble)
 * selects it — the bubble and its real connections stay
 * full-strength, everything else dims, and the detail panel
 * below the stage shows label, figure, rank, confidence and
 * connections. Tap empty stage, the close control, the bubble
 * again, or Escape to deselect. The detail panel's space is
 * reserved (min-height, always rendered) so selecting never
 * shifts the text rows below — the panel is part of the
 * cluster card, not an overlay, so nothing is hidden behind
 * it on a phone.
 */
function BubbleClusterView({
  cluster,
  selectedBubbleId,
  onSelectedBubbleChange,
  onSelectNode,
  onClearNode,
}: {
  cluster: BubbleCluster;
  /** Selection is owned by the parent so a text-row or edge
   *  selection clears the bubble selection and vice versa —
   *  one selection at a time, never a stale panel. */
  selectedBubbleId: string | null;
  onSelectedBubbleChange: (id: string | null) => void;
  onSelectNode: (nodeId: string) => void;
  onClearNode: () => void;
}) {
  const [hoveredBubbleId, setHoveredBubbleId] = useState<string | null>(null);
  const [highlightedVenue, setHighlightedVenue] = useState<string | null>(
    null,
  );
  const stageRef = useRef<HTMLDivElement | null>(null);
  const bubbleButtonRefs = useRef(new Map<string, HTMLButtonElement>());
  const detailRef = useRef<HTMLDivElement | null>(null);
  const [stageWidth, setStageWidth] = useState(0);

  // Measure before first paint so the stage does not jump
  // from a placeholder height when the group expands.
  useIsomorphicLayoutEffect(() => {
    const element = stageRef.current;
    if (element === null) return;
    const measure = () =>
      setStageWidth(Math.floor(element.getBoundingClientRect().width));
    measure();
    const observer = new ResizeObserver((entries) => {
      const width = entries[0]?.contentRect.width;
      if (width) setStageWidth(Math.floor(width));
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const layout = useMemo(
    () =>
      stageWidth > 0
        ? layoutBubbleCluster(cluster, stageWidth)
        : { placements: [] as BubblePlacement[], height: 240 },
    [cluster, stageWidth],
  );
  const placementById = useMemo(
    () => new Map(layout.placements.map((placement) => [placement.id, placement])),
    [layout],
  );
  const emphasis = bubbleEmphasis(
    cluster,
    selectedBubbleId,
    highlightedVenue,
  );
  const detail = bubbleDetail(cluster, selectedBubbleId);
  const hoveredBubble =
    hoveredBubbleId !== null && hoveredBubbleId !== selectedBubbleId
      ? (cluster.bubbles.find((bubble) => bubble.id === hoveredBubbleId) ??
        null)
      : null;
  const venues = useMemo(() => bubbleVenueSummaries(cluster), [cluster]);

  function deselect(returnFocus = false) {
    const previouslySelected = selectedBubbleId;
    onSelectedBubbleChange(null);
    onClearNode();
    if (returnFocus && previouslySelected !== null) {
      // Focus returns to the bubble that was selected, never
      // to <body> when the close control unmounts.
      bubbleButtonRefs.current.get(previouslySelected)?.focus();
    }
  }

  // Escape clears the selection and any venue highlight from
  // anywhere while this cluster is open (text rows below the
  // stage included), not only inside the stage card.
  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.key !== "Escape") return;
      if (selectedBubbleId === null && highlightedVenue === null) return;
      const target = event.target as HTMLElement | null;
      if (target?.closest('[role="dialog"]')) return;
      event.stopPropagation();
      const focusInDetail =
        detailRef.current !== null &&
        document.activeElement !== null &&
        detailRef.current.contains(document.activeElement);
      setHighlightedVenue(null);
      deselect(focusInDetail || document.activeElement === document.body);
    }
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
    // deselect reads the current selection; re-subscribe when
    // it (or the venue highlight) changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedBubbleId, highlightedVenue]);

  function tap(bubble: ClusterBubble) {
    setHoveredBubbleId(null);
    if (selectedBubbleId === bubble.id) {
      deselect();
      return;
    }
    onSelectedBubbleChange(bubble.id);
    setHighlightedVenue(null);
    // One selection at a time: a fact bubble with no graph
    // node clears any node panel left from a previous tap.
    if (bubble.nodeId !== null) onSelectNode(bubble.nodeId);
    else onClearNode();
  }

  // Link label positions: above the bubbles on a halo pill,
  // placed in the clearest spot near the line (max clearance
  // from every bubble centre, penalised for crowding another
  // label) so the one real connection reads at 390px without
  // covering the bubbles it joins.
  const placedLinkLabels: { x: number; y: number }[] = [];
  const linkLabels = cluster.links.flatMap((link) => {
    const from = placementById.get(link.from);
    const to = placementById.get(link.to);
    if (!from || !to) return [];
    const dx = to.x - from.x;
    const dy = to.y - from.y;
    const length = Math.hypot(dx, dy) || 1;
    // Short pill text; the full link wording is in the
    // detail panel and accessible names.
    const pillLabel =
      link.label === "signed creation" ? "signed" : link.label;
    const halfWidth = 16 + pillLabel.length * 3.4;
    let best: { x: number; y: number; score: number } | null = null;
    for (const fraction of [0.5, 0.38, 0.62, 0.3, 0.7]) {
      for (const offset of [26, -26, 40, -40, 56, -56, 72, -72, 0]) {
        const x = Math.min(
          Math.max(from.x + dx * fraction + (-dy / length) * offset, halfWidth),
          Math.max(stageWidth - halfWidth, halfWidth),
        );
        const y = Math.min(
          Math.max(from.y + dy * fraction + (dx / length) * offset, 12),
          Math.max(layout.height - 12, 12),
        );
        let score = Number.POSITIVE_INFINITY;
        for (const placement of layout.placements) {
          score = Math.min(
            score,
            Math.hypot(x - placement.x, y - placement.y) -
              placement.diameter / 2 -
              halfWidth * 0.55,
          );
        }
        for (const placed of placedLinkLabels) {
          score -= Math.max(0, 64 - Math.hypot(x - placed.x, y - placed.y)) * 1.5;
        }
        // Prefer spots near the line midpoint when clearance
        // is comparable.
        score -= Math.abs(offset) * 0.15 + Math.abs(fraction - 0.5) * 20;
        if (best === null || score > best.score) best = { x, y, score };
      }
    }
    if (best === null) return [];
    placedLinkLabels.push({ x: best.x, y: best.y });
    const active =
      selectedBubbleId === link.from || selectedBubbleId === link.to;
    return [
      {
        key: `label-${link.from}-${link.to}`,
        label: pillLabel,
        x: best.x,
        y: best.y,
        dimmed: selectedBubbleId !== null && !active,
      },
    ];
  });

  // Nothing to cluster: caption only — no stage, detail
  // panel or legend describing bubbles that do not exist.
  if (cluster.bubbles.length === 0) {
    return (
      <div className="mt-3 rounded-[var(--radius-card)] border border-border bg-ground/50 p-3">
        <p className="text-xs leading-relaxed text-faint">{cluster.caption}</p>
      </div>
    );
  }

  return (
    <div className="mt-3 rounded-[var(--radius-card)] border border-border bg-ground/50 p-3">
      <p className="text-xs font-medium text-muted">
        Tap a bubble for its evidence
        {cluster.groupId === "pools"
          ? " · tap a venue to highlight its pools"
          : ""}
      </p>
      {/* Hover label row: height always reserved so hovering
          never shifts the stage. */}
      <div aria-hidden="true" className="mt-0.5 h-5">
        {hoveredBubble !== null && (
          <p className="truncate text-xs font-semibold text-ink">
            {hoveredBubble.label}
            {bubbleValue(hoveredBubble)
              ? ` — ${bubbleValue(hoveredBubble)}`
              : ""}
            <span className="ml-1.5 font-normal text-faint">
              {hubStatusWord(hoveredBubble.status)}
            </span>
          </p>
        )}
      </div>

      {venues.length > 0 && (
        <ul className="mt-1 flex flex-wrap gap-1.5" aria-label="Venues">
          {venues.map(({ venue, count, measuredCount }) => {
            const active = highlightedVenue === venue;
            const measuredLabel =
              measuredCount === 0
                ? "none measured"
                : measuredCount === count
                  ? count === 1
                    ? "1 measured"
                    : `all ${count} measured`
                  : `${measuredCount} of ${count} measured`;
            return (
              <li key={venue}>
                <button
                  type="button"
                  aria-pressed={active}
                  aria-label={`${venue}: ${count} pool${count === 1 ? "" : "s"}, ${measuredLabel}. ${active ? "Clear highlight" : "Highlight these pools"}`}
                  onClick={() => {
                    setHighlightedVenue(active ? null : venue);
                    if (!active) deselect();
                  }}
                  className={cn(
                    "flex min-h-10 cursor-pointer items-center rounded-full border px-3 py-1 text-xs font-medium transition-[background-color,border-color] duration-150 hover:bg-surface-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                    active
                      ? "border-accent bg-accent-tint text-ink"
                      : "border-border bg-surface text-muted",
                  )}
                >
                  <span
                    aria-hidden="true"
                    className="mr-1.5 inline-block h-2 w-2 rounded-full"
                    style={{
                      backgroundColor:
                        measuredCount === 0
                          ? "var(--color-seg-identified)"
                          : measuredCount === count
                            ? "var(--color-chip-exact-text)"
                            : "var(--color-chip-partial-text)",
                    }}
                  />
                  {venue} · {count}
                  {measuredCount > 0 ? ` · ${measuredCount} measured` : ""}
                </button>
              </li>
            );
          })}
        </ul>
      )}

      {/* Stage: organically packed bubbles over the real link
          lines. Clicking empty stage deselects. */}
      <div
        ref={stageRef}
        role="group"
        aria-label={`${cluster.bubbles.length} bubbles. Select a bubble to inspect its evidence; press Escape or tap empty space to clear.`}
        onClick={() => {
          if (selectedBubbleId !== null) deselect();
          else setHighlightedVenue(null);
        }}
        className="relative mt-1 w-full touch-manipulation overflow-hidden rounded-[var(--radius-control)]"
        style={{ height: layout.height }}
      >
        <svg
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 h-full w-full"
          viewBox={`0 0 ${Math.max(stageWidth, 1)} ${layout.height}`}
          preserveAspectRatio="none"
        >
          {cluster.links.map((link) => {
            const from = placementById.get(link.from);
            const to = placementById.get(link.to);
            if (!from || !to) return null;
            const active =
              selectedBubbleId === link.from || selectedBubbleId === link.to;
            const dimmed = selectedBubbleId !== null && !active;
            return (
              <line
                key={`${link.from}-${link.to}`}
                x1={from.x}
                y1={from.y}
                x2={to.x}
                y2={to.y}
                stroke={active ? "var(--color-accent)" : "var(--color-dim)"}
                strokeWidth={active ? 2 : 1.25}
                opacity={dimmed ? 0.25 : 0.85}
              />
            );
          })}
        </svg>
        {cluster.bubbles.map((bubble, index) => {
          const placement = placementById.get(bubble.id);
          if (!placement) return null;
          return (
            <ClusterBubbleButton
              key={bubble.id}
              bubble={bubble}
              cluster={cluster}
              placement={placement}
              emphasis={emphasis[bubble.id] ?? "normal"}
              index={index}
              onTap={tap}
              onHover={setHoveredBubbleId}
              buttonRef={(element) => {
                if (element !== null) {
                  bubbleButtonRefs.current.set(bubble.id, element);
                } else {
                  bubbleButtonRefs.current.delete(bubble.id);
                }
              }}
            />
          );
        })}
        {linkLabels.map((linkLabel) => (
          <span
            key={linkLabel.key}
            aria-hidden="true"
            className="pointer-events-none absolute z-10 -translate-x-1/2 -translate-y-1/2 whitespace-nowrap rounded-full border border-border bg-surface px-2 py-0.5 text-[10px] font-semibold text-ink shadow-sm"
            style={{
              left: linkLabel.x,
              top: linkLabel.y,
              opacity: linkLabel.dimmed ? 0.35 : 1,
            }}
          >
            {linkLabel.label}
          </span>
        ))}
      </div>

      {/* Detail panel — fixed height with internal scroll, so
          selecting (or clearing) never shifts the caption and
          text rows below at any width. */}
      <div
        ref={detailRef}
        aria-live="polite"
        className="mt-2 h-48 overflow-y-auto rounded-[var(--radius-control)] border border-border bg-surface p-3 sm:h-44"
      >
        {detail === null ? (
          <p className="text-sm leading-relaxed text-muted">
            No bubble selected. {bubbleClusterHint(cluster)}
          </p>
        ) : (
          <div className="relative pr-12">
            <button
              type="button"
              onClick={() => deselect(true)}
              aria-label={`Clear selection of ${detail.bubble.label}`}
              className="absolute right-0 top-0 flex h-10 w-10 cursor-pointer items-center justify-center rounded-full text-muted transition-[background-color] duration-150 hover:bg-surface-hover hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            >
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                aria-hidden="true"
                className="h-4 w-4"
              >
                <path d="M6 6l12 12M18 6L6 18" />
              </svg>
            </button>
            <p className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <span className="text-sm font-semibold text-ink">
                {detail.bubble.label}
                {bubbleValue(detail.bubble)
                  ? ` — ${bubbleValue(detail.bubble)}`
                  : ""}
              </span>
              <ClassificationPill
                label={hubStatusWord(detail.bubble.status)}
                tone={hubStatusTone(detail.bubble.status)}
              />
              {detail.rankLabel !== null && (
                <span className="text-xs font-medium text-muted">
                  {detail.rankLabel}
                </span>
              )}
              {!detail.measured && (
                <span className="text-xs font-medium text-muted">
                  Unmeasured / not sized
                </span>
              )}
              {detail.atMinimumSize && (
                <span className="text-xs font-medium text-muted">
                  Minimum visual size
                </span>
              )}
            </p>
            {detail.confidenceNote !== null && (
              <p className="mt-1 text-xs font-medium leading-relaxed text-muted">
                {detail.confidenceNote}
              </p>
            )}
            <p className="mt-1 text-sm leading-relaxed text-muted">
              {detail.bubble.detail}
            </p>
            <p className="mt-1 text-xs leading-relaxed text-faint">
              {detail.sizeNote}
              {detail.rankNote !== null ? ` ${detail.rankNote}` : ""}{" "}
              {detail.connections.length > 0
                ? `Connected: ${detail.connections
                    .map(
                      (connection) =>
                        `${connection.label} (${connection.direction})`,
                    )
                    .join(", ")}.`
                : detail.noConnectionNote}
            </p>
          </div>
        )}
      </div>

      <p className="mt-3 text-xs leading-relaxed text-faint">
        {cluster.caption}
      </p>
      <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs leading-relaxed text-muted">
        <li>
          <span
            aria-hidden="true"
            className="mr-1.5 inline-block h-2.5 w-2.5 rounded-full align-middle"
            style={{ backgroundColor: "var(--color-chip-exact-text)" }}
          />
          Verified
        </li>
        <li>
          <span
            aria-hidden="true"
            className="mr-1.5 inline-block h-2.5 w-2.5 rounded-full align-middle"
            style={{ backgroundColor: "var(--color-chip-partial-text)" }}
          />
          Partial
        </li>
        <li>
          <span
            aria-hidden="true"
            className="mr-1.5 inline-block h-2.5 w-2.5 rounded-full align-middle"
            style={{ backgroundColor: "var(--color-seg-identified)" }}
          />
          Unknown / unmeasured / unidentified
        </li>
        <li>
          <span
            aria-hidden="true"
            className="mr-1.5 inline-block h-2.5 w-2.5 rounded-full border border-current align-middle"
          />
          Circle = sized by area (or neutral / minimum, as captioned)
        </li>
        <li>
          <span
            aria-hidden="true"
            className="mr-1.5 inline-block h-2.5 w-2.5 rounded-[2px] border border-current align-middle"
          />
          Square = not sized
        </li>
      </ul>
    </div>
  );
}

export function RelationshipGraph({
  report,
  className,
}: {
  report: CheckReport;
  className?: string;
}) {
  const data: RelationshipGraphData = useMemo(
    () => deriveRelationshipGraph(report),
    [report],
  );
  const hub = useMemo(
    () => deriveHubGroups(data, report.conclusion ?? null),
    [data, report.conclusion],
  );
  const clusters = useMemo(() => deriveBubbleClusters(data), [data]);
  const nodeById = useMemo(
    () => new Map(data.nodes.map((node) => [node.id, node])),
    [data.nodes],
  );
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [selectedEdgeId, setSelectedEdgeId] = useState<string | null>(null);
  // The selected bubble in the open cluster. Owned here so
  // bubble, node and edge selections replace each other —
  // one selection at a time, never a stale panel.
  const [selectedBubbleId, setSelectedBubbleId] = useState<string | null>(
    null,
  );
  // The open hub node (or the token centre), or null when the
  // hub is collapsed. One open at a time — the expansion reveals
  // detail without losing the picture.
  const [openGroup, setOpenGroup] = useState<HubGroupId | "token" | null>(
    null,
  );

  const selectedNode =
    selectedNodeId !== null ? (nodeById.get(selectedNodeId) ?? null) : null;
  const selectedEdge =
    selectedEdgeId !== null
      ? (data.edges.find((edge) => edge.id === selectedEdgeId) ?? null)
      : null;

  function selectNode(id: string, keepBubbleSelection = false) {
    setSelectedNodeId(id);
    setSelectedEdgeId(null);
    if (!keepBubbleSelection) setSelectedBubbleId(null);
  }

  function selectEdge(id: string) {
    setSelectedEdgeId(id);
    setSelectedNodeId(null);
    setSelectedBubbleId(null);
  }

  function clearSelection() {
    setSelectedNodeId(null);
    setSelectedEdgeId(null);
  }

  function toggleGroup(id: HubGroupId | "token") {
    // Switching (or closing) a group clears the previous
    // group's bubble and node selection — no stale panel
    // from a group that is no longer open.
    setSelectedBubbleId(null);
    clearSelection();
    setOpenGroup((current) => (current === id ? null : id));
  }

  function openToken() {
    if (openGroup === "token") {
      setOpenGroup(null);
      setSelectedBubbleId(null);
      clearSelection();
      return;
    }
    setOpenGroup("token");
    selectNode("token");
  }

  const tokenNode = nodeById.get("token") ?? null;
  const openHubGroup: HubGroup | null =
    openGroup !== null && openGroup !== "token"
      ? (hub.groups.find((group) => group.id === openGroup) ?? null)
      : null;

  const hubButtonClass = (open: boolean) =>
    cn(
      "w-full rounded-[var(--radius-card)] border px-3 py-3 text-left transition-[background-color,border-color] hover:bg-surface-hover cursor-pointer",
      open
        ? "border-accent bg-accent-tint"
        : "border-border bg-surface",
    );

  return (
    <section aria-labelledby="relationship-graph-heading" className={className}>
      <SurfaceCard className="space-y-5">
        <div>
          <EyebrowLabel>Relationship map</EyebrowLabel>
          <h2
            id="relationship-graph-heading"
            className="mt-1 text-base sm:text-lg font-semibold text-ink leading-snug"
          >
            How the investigation connects
          </h2>
          <p className="mt-1 text-sm leading-relaxed text-muted">
            {data.token.name ?? data.token.symbol ?? "This token"} —{" "}
            {data.nodes.length} nodes, {data.edges.length} relationships.
            Four groups at a glance — pools, liquidity, market
            activity and wallets — each marked Verified, Partial or
            Unknown, with how much was investigated and how much is
            settled. Select a group to see what it contains; select
            any item to inspect its evidence. An observed transfer
            is shown as a transfer only — it does not establish a
            relationship between the wallets involved.
          </p>
        </div>

        {/* Hub-and-spoke — the visual. On desktop the token sits
            in the centre of a 3×2 grid with a spoke line to each
            group (decorative lines behind the cards, hidden on
            mobile where the token sits above a 2×2 grid). The
            lists below are the keyboard-navigable interface; the
            hub buttons are also selectable. The map always fits
            its container at every width — there is no fixed pixel
            width and no horizontal scroll. */}
        <div
          id="hub-map"
          className="rounded-[var(--radius-card)] border border-border bg-ground/50 p-2 sm:p-3"
        >
          <div className="relative">
            <svg
              viewBox="0 0 100 100"
              preserveAspectRatio="none"
              aria-hidden="true"
              className="pointer-events-none absolute inset-0 hidden h-full w-full lg:block"
            >
              <line
                x1="50"
                y1="50"
                x2="16.7"
                y2="25"
                stroke="var(--color-border)"
                strokeWidth="0.5"
              />
              <line
                x1="50"
                y1="50"
                x2="16.7"
                y2="75"
                stroke="var(--color-border)"
                strokeWidth="0.5"
              />
              <line
                x1="50"
                y1="50"
                x2="83.3"
                y2="25"
                stroke="var(--color-border)"
                strokeWidth="0.5"
              />
              <line
                x1="50"
                y1="50"
                x2="83.3"
                y2="75"
                stroke="var(--color-border)"
                strokeWidth="0.5"
              />
            </svg>
            <div className="relative grid grid-cols-2 gap-2 sm:gap-3 lg:grid-cols-3 lg:grid-rows-2">
              {/* Token — the centre. The served conclusion and
                  the identity/provenance line are visible here
                  in the collapsed hub, not only in an
                  expansion. */}
              <button
                type="button"
                onClick={openToken}
                aria-expanded={openGroup === "token"}
                aria-controls="hub-panel"
                aria-label={`${hub.token.name ?? hub.token.symbol ?? "Token"} — centre of the investigation map. Assessment ${hub.token.assessment ?? "not served"}. ${hub.token.provenanceLine}`}
                className={cn(
                  hubButtonClass(openGroup === "token"),
                  "col-span-2 flex items-center gap-3 lg:col-span-1 lg:col-start-2 lg:row-span-2 lg:row-start-1 lg:flex-col lg:justify-center lg:text-center",
                )}
              >
                <span
                  aria-hidden="true"
                  className="flex h-14 w-14 shrink-0 items-center justify-center rounded-full border border-border bg-ground text-sm font-bold text-ink lg:h-16 lg:w-16"
                >
                  {hub.token.symbol ?? "?"}
                </span>
                <span className="min-w-0 text-left lg:text-center">
                  <span className="block truncate text-base font-semibold text-ink">
                    {hub.token.name ?? hub.token.symbol ?? "Unknown token"}
                  </span>
                  <span className="mt-0.5 block font-mono text-xs leading-relaxed text-faint break-all">
                    Mint {shortAddress(hub.token.mint, 6, 6)}
                  </span>
                  <span className="mt-1 block text-xs leading-relaxed text-muted">
                    Assessment:{" "}
                    <span className="font-semibold text-ink">
                      {hub.token.assessment ?? "not served"}
                    </span>
                    {hub.token.confidenceLevel !== null && (
                      <> · Confidence {hub.token.confidenceLevel}</>
                    )}
                  </span>
                  <span className="mt-0.5 block text-xs leading-relaxed text-muted">
                    Identity {hub.token.identityConfidence} ·{" "}
                    {hub.token.identityStatus}
                  </span>
                  {/* Provenance, structured so each short address
                      stays on one line: the "…" in a shortened
                      address is a Unicode line-break opportunity,
                      so a plain string wraps mid-address on the
                      narrow centre card. */}
                  {hub.token.creatorAddress !== null ||
                  hub.token.signerAddress !== null ? (
                    <span className="mt-1 block text-xs leading-relaxed text-muted">
                      {hub.token.creatorAddress !== null && (
                        <>
                          Created by{" "}
                          <span className="whitespace-nowrap">
                            {shortAddress(hub.token.creatorAddress, 6, 6)}
                          </span>
                        </>
                      )}
                      {hub.token.creatorAddress !== null &&
                        hub.token.signerAddress !== null &&
                        " · "}
                      {hub.token.signerAddress !== null && (
                        <>
                          Creation signer{" "}
                          <span className="whitespace-nowrap">
                            {shortAddress(hub.token.signerAddress, 6, 6)}
                          </span>
                        </>
                      )}
                    </span>
                  ) : (
                    <span className="mt-1 block text-xs leading-relaxed text-muted">
                      {hub.token.provenanceLine}
                    </span>
                  )}
                </span>
              </button>

              {hub.groups.map((group) => (
                <button
                  key={group.id}
                  type="button"
                  onClick={() => toggleGroup(group.id)}
                  aria-expanded={openGroup === group.id}
                  aria-controls="hub-panel"
                  aria-label={`${group.label} — ${hubStatusWord(group.status)}. ${groupSummary(group)}. ${group.statusReason}`}
                  className={cn(
                    hubButtonClass(openGroup === group.id),
                    group.id === "pools" && "lg:col-start-1 lg:row-start-1",
                    group.id === "liquidity" &&
                      "lg:col-start-1 lg:row-start-2",
                    group.id === "market" && "lg:col-start-3 lg:row-start-1",
                    group.id === "wallets" &&
                      "lg:col-start-3 lg:row-start-2",
                  )}
                >
                  <span className="flex flex-wrap items-center gap-x-2 gap-y-1 text-ink">
                    {groupIcon(group.id)}
                    <span className="min-w-0 text-sm font-semibold">
                      {group.label}
                    </span>
                    <span className="ml-auto flex shrink-0 items-center gap-1.5 text-xs font-medium text-muted">
                      <span
                        aria-hidden="true"
                        className="inline-block h-2.5 w-2.5 rounded-full"
                        style={{ backgroundColor: hubStatusDot(group.status) }}
                      />
                      {hubStatusWord(group.status)}
                    </span>
                  </span>
                  <span className="mt-1.5 block text-xs leading-relaxed text-muted break-words">
                    {groupSummary(group)}
                  </span>
                </button>
              ))}
            </div>
          </div>

          {/* Expansion — the detail behind one hub node. Item
              rows that map to a graph node select it (detail
              panel below); fact rows are plain text. */}
          {openGroup !== null && (
            <div
              id="hub-panel"
              className="mt-2 rounded-[var(--radius-card)] border border-border bg-surface p-3 sm:mt-3"
            >
              {openGroup === "token" ? (
                <>
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="text-sm font-semibold text-ink">
                      {hub.token.name ?? hub.token.symbol ?? "This token"}
                    </p>
                    {hub.token.assessment !== null && (
                      <ClassificationPill
                        label={hub.token.assessment}
                        tone="partial"
                      />
                    )}
                  </div>
                  <p className="mt-1 text-sm leading-relaxed text-muted">
                    Identity {hub.token.identityConfidence} —{" "}
                    {hub.token.identityReason}
                  </p>
                  <p className="mt-1 text-sm leading-relaxed text-muted">
                    {hub.token.poolsDiscovered} pools discovered ·{" "}
                    {hub.token.poolsMeasured} measured.
                    {hub.token.confidenceBasis !== null && (
                      <> {hub.token.confidenceBasis}</>
                    )}
                  </p>
                  <p className="mt-1 text-sm leading-relaxed text-muted">
                    {hub.token.provenanceLine}
                  </p>
                  {hub.token.originality !== null && (
                    <button
                      type="button"
                      onClick={() => selectNode(hub.token.originality!.nodeId)}
                      className="mt-2 w-full rounded-[var(--radius-control)] border border-border bg-surface px-3 py-2 text-left transition-[background-color,border-color] hover:bg-surface-hover cursor-pointer"
                    >
                      <span className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm leading-relaxed">
                        <span className="font-semibold text-ink">
                          {hub.token.originality.label}
                        </span>
                        <ClassificationPill
                          label={
                            nodeById.get(hub.token.originality.nodeId)
                              ?.confidence ?? "unresolved"
                          }
                          tone={confidenceTone(
                            nodeById.get(hub.token.originality.nodeId)
                              ?.confidence ?? "unresolved",
                          )}
                        />
                      </span>
                      {hub.token.originality.detail && (
                        <span className="mt-0.5 block text-xs leading-relaxed text-faint">
                          {hub.token.originality.detail}
                        </span>
                      )}
                    </button>
                  )}
                </>
              ) : (
                openHubGroup !== null && (
                  <>
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="text-sm font-semibold text-ink">
                        {openHubGroup.label}
                      </p>
                      <ClassificationPill
                        label={hubStatusWord(openHubGroup.status)}
                        tone={hubStatusTone(openHubGroup.status)}
                      />
                    </div>
                    <p className="mt-1 text-sm leading-relaxed text-muted">
                      {openHubGroup.statusReason}
                    </p>
                    {/* Bubble cluster — above the text rows,
                        supplementing them, never replacing
                        them. */}
                    <BubbleClusterView
                      key={openHubGroup.id}
                      cluster={clusters[openHubGroup.id]}
                      selectedBubbleId={selectedBubbleId}
                      onSelectedBubbleChange={setSelectedBubbleId}
                      onSelectNode={(nodeId) => selectNode(nodeId, true)}
                      onClearNode={clearSelection}
                    />
                    {openHubGroup.items.length === 0 ? (
                      <p className="mt-2 text-sm leading-relaxed text-muted">
                        Nothing established here in this report.
                      </p>
                    ) : (
                      <ul className="mt-2 space-y-1.5">
                        {openHubGroup.items.map((item, index) => {
                          const key = `${item.nodeId ?? item.label}:${index}`;
                          const inner = (
                            <>
                              <span className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm leading-relaxed">
                                <span className="min-w-0 break-all font-semibold text-ink">
                                  {item.label}
                                </span>
                                <ClassificationPill
                                  label={item.confidence}
                                  tone={confidenceTone(item.confidence)}
                                />
                              </span>
                              {item.venue !== null && (
                                <span className="mt-0.5 block text-xs leading-relaxed text-faint">
                                  Venue: {item.venue}
                                </span>
                              )}
                              {item.detail && (
                                <span className="mt-0.5 block text-xs leading-relaxed text-faint break-words">
                                  {item.detail}
                                </span>
                              )}
                              {item.facts.length > 0 && (
                                <span className="mt-0.5 block text-xs leading-relaxed text-faint">
                                  {item.facts.map((fact) => (
                                    <span
                                      key={fact.label}
                                      className="mr-3 inline-block"
                                    >
                                      {fact.label}:{" "}
                                      {formatFactValue(
                                        fact.label,
                                        fact.value,
                                      )}
                                    </span>
                                  ))}
                                </span>
                              )}
                              {item.memberAddresses &&
                                item.memberAddresses.length > 0 && (
                                  <span className="mt-0.5 block font-mono text-xs leading-relaxed text-faint break-all">
                                    {item.memberAddresses
                                      .map((address) =>
                                        shortAddress(address, 6, 6),
                                      )
                                      .join(" · ")}
                                  </span>
                                )}
                            </>
                          );
                          return (
                            <li key={key}>
                              {item.nodeId !== null ? (
                                <button
                                  type="button"
                                  onClick={() => selectNode(item.nodeId!)}
                                  aria-pressed={selectedNodeId === item.nodeId}
                                  className="w-full rounded-[var(--radius-control)] border border-border bg-surface px-3 py-2 text-left transition-[background-color,border-color] hover:bg-surface-hover cursor-pointer"
                                >
                                  {inner}
                                </button>
                              ) : (
                                <div className="rounded-[var(--radius-control)] border border-border bg-surface px-3 py-2">
                                  {inner}
                                </div>
                              )}
                            </li>
                          );
                        })}
                      </ul>
                    )}
                    {openHubGroup.openNote !== null && (
                      <p className="mt-2 text-sm leading-relaxed text-muted">
                        <span className="font-semibold text-ink">
                          Still open:
                        </span>{" "}
                        {openHubGroup.openNote}
                      </p>
                    )}
                  </>
                )
              )}
              <button
                type="button"
                onClick={() => {
                  setOpenGroup(null);
                  setSelectedBubbleId(null);
                  clearSelection();
                }}
                className="mt-2 text-xs font-medium text-accent underline-offset-4 hover:underline cursor-pointer"
              >
                Close
              </button>
            </div>
          )}
        </div>

        {/* Legend — word + dot, never colour alone. The hub uses
            the mockup's three statuses; the lists below carry
            each relationship's own four-label confidence. */}
        <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs leading-relaxed text-muted">
          <li>
            <span className="font-semibold text-ink">Verified</span> — green
            dot
          </li>
          <li>
            <span className="font-semibold text-ink">Partial</span> — amber
            dot
          </li>
          <li>
            <span className="font-semibold text-ink">Unknown</span> — grey
            dot
          </li>
          <li>
            In the lists below, each relationship carries its own
            verified, inferred, unverified or unresolved label.
          </li>
        </ul>

        {/* Detail panel for the current selection. */}
        {(selectedNode ?? selectedEdge) && (
          <div className="rounded-[var(--radius-card)] border border-border bg-ground/50 p-3 space-y-3">
            {selectedNode && (
              <>
                <div className="flex flex-wrap items-center gap-2">
                  <p className="text-sm font-semibold text-ink">
                    {selectedNode.label}
                  </p>
                  <ClassificationPill
                    label={selectedNode.confidence}
                    tone={confidenceTone(selectedNode.confidence)}
                  />
                </div>
                <p className="text-sm leading-relaxed text-muted">
                  {kindLabel(selectedNode.kind)} ·{" "}
                  {selectedNode.confidenceReason}
                </p>
                {selectedNode.detail && (
                  <p className="text-sm leading-relaxed text-muted">
                    {selectedNode.detail}
                  </p>
                )}
                {selectedNode.facts.length > 0 && (
                  <dl className="space-y-1">
                    {selectedNode.facts.map((fact) => (
                      <div
                        key={`${fact.label}:${fact.value}`}
                        className="flex flex-wrap gap-x-2 text-sm leading-relaxed"
                      >
                        <dt className="text-muted">{fact.label}:</dt>
                        <dd className="text-ink break-words">
                          {formatFactValue(fact.label, fact.value)}
                        </dd>
                      </div>
                    ))}
                  </dl>
                )}
                {selectedNode.memberAddresses &&
                  selectedNode.memberAddresses.length > 0 && (
                    <p className="font-mono text-xs leading-relaxed text-faint break-all">
                      {selectedNode.memberAddresses
                        .map((address) => shortAddress(address, 6, 6))
                        .join(" · ")}
                    </p>
                  )}
                {selectedNode.address && (
                  <p className="text-sm leading-relaxed">
                    <a
                      href={solscanAccountUrl(selectedNode.address)}
                      target="_blank"
                      rel="noreferrer"
                      className="text-accent underline-offset-4 hover:underline break-all"
                    >
                      View {shortAddress(selectedNode.address, 8, 8)} on
                      Solscan
                    </a>
                  </p>
                )}
                {selectedNode.signature && (
                  <p className="text-sm leading-relaxed">
                    <a
                      href={solscanTxUrl(selectedNode.signature)}
                      target="_blank"
                      rel="noreferrer"
                      className="text-accent underline-offset-4 hover:underline break-all"
                    >
                      View creation transaction on Solscan
                    </a>
                  </p>
                )}
                <EvidenceRefs refs={selectedNode.evidenceRefs} />
                {selectedNode.id === "token" &&
                  data.riskFacts.length > 0 && (
                    <div>
                      <p className="text-xs font-medium text-muted">
                        Risk-relevant facts about this token — each with its
                        own classification
                      </p>
                      <ul className="mt-2 space-y-2">
                        {data.riskFacts.map((fact) => (
                          <li
                            key={fact.id}
                            className="text-sm leading-relaxed"
                          >
                            <span className="flex flex-wrap items-center gap-2">
                              <span className="font-semibold text-ink">
                                {fact.subject}
                              </span>
                              <ClassificationPill
                                label={fact.classification}
                                tone={
                                  fact.classification === "VERIFIED"
                                    ? "exact"
                                    : fact.classification === "INFERRED"
                                      ? "partial"
                                      : "neutral"
                                }
                              />
                            </span>
                            <span className="mt-0.5 block text-muted">
                              {fact.value}
                            </span>
                            <span className="mt-0.5 block text-xs text-faint">
                              {fact.means} {fact.does_not_establish}
                            </span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
              </>
            )}
            {selectedEdge && (
              <>
                <div className="flex flex-wrap items-center gap-2">
                  <p className="text-sm font-semibold text-ink">
                    {nodeById.get(selectedEdge.from)?.label ?? selectedEdge.from}{" "}
                    → {selectedEdge.label} →{" "}
                    {nodeById.get(selectedEdge.to)?.label ?? selectedEdge.to}
                  </p>
                  <ClassificationPill
                    label={selectedEdge.confidence}
                    tone={confidenceTone(selectedEdge.confidence)}
                  />
                </div>
                <p className="text-sm leading-relaxed text-muted">
                  {selectedEdge.reason}
                </p>
                {selectedEdge.detail && (
                  <p className="text-sm leading-relaxed text-muted">
                    {selectedEdge.detail}
                  </p>
                )}
                {selectedEdge.evidenceTx && (
                  <p className="text-sm leading-relaxed">
                    <a
                      href={solscanTxUrl(selectedEdge.evidenceTx)}
                      target="_blank"
                      rel="noreferrer"
                      className="text-accent underline-offset-4 hover:underline break-all"
                    >
                      View supporting transaction on Solscan
                    </a>
                  </p>
                )}
                {selectedEdge.evidenceAccount && (
                  <p className="text-sm leading-relaxed">
                    <a
                      href={solscanAccountUrl(selectedEdge.evidenceAccount)}
                      target="_blank"
                      rel="noreferrer"
                      className="text-accent underline-offset-4 hover:underline break-all"
                    >
                      View {shortAddress(selectedEdge.evidenceAccount, 8, 8)}{" "}
                      on Solscan
                    </a>
                  </p>
                )}
                <EvidenceRefs refs={selectedEdge.evidenceRefs} />
              </>
            )}
            <button
              type="button"
              onClick={() => {
                clearSelection();
                setSelectedBubbleId(null);
              }}
              className="text-xs font-medium text-accent underline-offset-4 hover:underline cursor-pointer"
            >
              Clear selection
            </button>
          </div>
        )}

        {/* All relationships — the navigable list. */}
        <div>
          <EyebrowLabel>
            All relationships — {data.edges.length}
          </EyebrowLabel>
          <ul className="mt-2 space-y-1">
            {data.edges.map((edge) => {
              const from = nodeById.get(edge.from);
              const to = nodeById.get(edge.to);
              const selected = selectedEdgeId === edge.id;
              return (
                <li key={edge.id}>
                  <button
                    type="button"
                    onClick={() => selectEdge(edge.id)}
                    aria-pressed={selected}
                    className={cn(
                      "w-full rounded-[var(--radius-control)] border px-3 py-2 text-left transition-[background-color,border-color] hover:bg-surface-hover cursor-pointer",
                      selected
                        ? "border-accent bg-accent-tint"
                        : "border-border bg-surface",
                    )}
                  >
                    <span className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm leading-relaxed">
                      <span className="min-w-0 break-all font-semibold text-ink">
                        {from?.label ?? edge.from}
                      </span>
                      <span className="text-muted">→ {edge.label} →</span>
                      <span className="min-w-0 break-all font-semibold text-ink">
                        {to?.label ?? edge.to}
                      </span>
                      <ClassificationPill
                        label={edge.confidence}
                        tone={confidenceTone(edge.confidence)}
                      />
                    </span>
                    <span className="mt-0.5 block text-xs leading-relaxed text-faint">
                      {edge.reason}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        </div>

        {/* Unresolved — shown, with reasons, never dropped. */}
        {data.unresolved.length > 0 && (
          <div>
            <EyebrowLabel>
              Unresolved — {data.unresolved.length}
            </EyebrowLabel>
            <ul className="mt-2 list-disc space-y-1 pl-5 text-sm leading-relaxed text-muted">
              {data.unresolved.map((item) => (
                <li key={`${item.kind}:${item.subject}`}>
                  <span className="font-semibold text-ink">
                    {item.subject}:
                  </span>{" "}
                  {item.reason}
                </li>
              ))}
            </ul>
          </div>
        )}

        {/* Source disagreements on this map. */}
        {data.disagreements.length > 0 && (
          <div>
            <EyebrowLabel>
              Source disagreements — {data.disagreements.length}
            </EyebrowLabel>
            <ul className="mt-2 space-y-2">
              {data.disagreements.map((disagreement) => (
                <li
                  key={disagreement.pair_id}
                  className="text-sm leading-relaxed text-muted"
                >
                  <span className="font-semibold text-ink">
                    {disagreement.subject}
                  </span>{" "}
                  — {disagreement.outcome}
                  {disagreement.note ? `: ${disagreement.note}` : ""}
                </li>
              ))}
            </ul>
          </div>
        )}

        <p className="text-xs leading-relaxed text-faint">
          Token identity confidence:{" "}
          {tokenNode
            ? `${tokenNode.confidence} — ${tokenNode.confidenceReason}`
            : "not recorded."}{" "}
          Confidence attaches to each claim and relationship above,
          not to a blanket statement about the token.
        </p>
      </SurfaceCard>
    </section>
  );
}
