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

import { useMemo, useState, type ReactNode } from "react";
import {
  deriveBubbleClusters,
  deriveHubGroups,
  deriveRelationshipGraph,
  type BubbleCluster,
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

/** Diameter in px. Bubbles are scaled (by area, sqrt of the
 *  quantity) only against bubbles of the same unit in the same
 *  cluster; a lone sized bubble and every unsized bubble render
 *  at the cluster's uniform size — an unmeasured bubble is never
 *  sized as if known, and unlike measures are never compared. */
function bubbleDiameter(
  bubble: ClusterBubble,
  cluster: BubbleCluster,
  uniform: number,
): number {
  if (bubble.sizeValue === null || bubble.sizeUnit === null) return uniform;
  const peers = cluster.bubbles.filter(
    (peer) => peer.sizeUnit === bubble.sizeUnit && peer.sizeValue !== null,
  );
  if (peers.length < 2) return uniform;
  const max = Math.max(...peers.map((peer) => peer.sizeValue ?? 0));
  if (max <= 0) return uniform;
  const ratio = Math.sqrt(bubble.sizeValue / max);
  return Math.round(44 + 16 * ratio);
}

function ClusterBubbleButton({
  bubble,
  diameter,
  selected,
  onTap,
  compact,
  labelBelow,
}: {
  bubble: ClusterBubble;
  diameter: number;
  selected: boolean;
  onTap: (bubble: ClusterBubble) => void;
  compact?: boolean;
  labelBelow?: boolean;
}) {
  const tone = bubbleTone(bubble.status);
  const value = bubbleValue(bubble);
  const label = `${bubble.label}${value ? ` — ${value}` : ""}. ${hubStatusWord(bubble.status)}. ${bubble.detail}`;
  if (compact) {
    // Unmeasured pool: a small uniform grey circle inside a
    // 44px tap target. The venue heading above the sub-cluster
    // is its label; the full detail is on tap.
    return (
      <button
        type="button"
        onClick={() => onTap(bubble)}
        aria-pressed={selected}
        aria-label={label}
        title={label}
        className="flex h-11 w-11 shrink-0 cursor-pointer items-center justify-center rounded-full transition-[background-color] hover:bg-surface-hover"
      >
        <span
          aria-hidden="true"
          className="block rounded-full border"
          style={{
            width: 30,
            height: 30,
            backgroundColor: tone.background,
            borderColor: selected
              ? "var(--color-accent)"
              : "var(--color-seg-identified)",
            borderWidth: selected ? 2 : 1,
          }}
        />
      </button>
    );
  }
  const circle = (
    <button
      type="button"
      onClick={() => onTap(bubble)}
      aria-pressed={selected}
      aria-label={label}
      title={label}
      className="flex shrink-0 cursor-pointer flex-col items-center justify-center rounded-full border px-1 text-center transition-[background-color,transform] duration-150 ease-out hover:brightness-[0.98] active:scale-[0.97] motion-reduce:transition-none motion-reduce:active:scale-100"
      style={{
        width: diameter,
        height: diameter,
        backgroundColor: tone.background,
        borderColor: selected ? "var(--color-accent)" : tone.border,
        borderWidth: selected ? 2 : 1,
        borderStyle: bubble.dashed ? "dashed" : "solid",
        color: tone.text,
      }}
    >
      {labelBelow ? (
        <span className="block max-w-full text-[11px] font-semibold leading-tight">
          {value ??
            (bubble.label === "Creation signer" ? "✓" : bubble.label)}
        </span>
      ) : (
        <>
          <span className="block max-w-full text-[11px] font-semibold leading-tight break-words">
            {bubble.label}
          </span>
          {value !== null && (
            <span className="mt-0.5 block max-w-full text-[11px] leading-tight break-words">
              {value}
            </span>
          )}
        </>
      )}
    </button>
  );
  if (!labelBelow) return circle;
  return (
    <span
      className="flex shrink-0 flex-col items-center gap-1"
      style={{ width: diameter }}
    >
      {circle}
      <span className="text-center text-[11px] font-medium leading-tight text-muted">
        {bubble.label}
      </span>
    </span>
  );
}

/** Arrow between two linked wallet bubbles, direction shown.
 *  Only verified relationships get one (creator → token,
 *  signer → token); holders are never linked. */
function ClusterArrow({ label, flip }: { label: string; flip?: boolean }) {
  return (
    <span
      aria-hidden="true"
      className="mt-6 flex min-w-0 flex-col items-center gap-0.5 text-faint"
    >
      <svg
        viewBox="0 0 40 10"
        className="h-2.5 w-6 shrink-0 sm:w-10"
        style={flip ? { transform: "scaleX(-1)" } : undefined}
      >
        <line
          x1="1"
          y1="5"
          x2="33"
          y2="5"
          stroke="currentColor"
          strokeWidth="1.5"
        />
        <path
          d="M32 1 L39 5 L32 9 Z"
          fill="currentColor"
        />
      </svg>
      <span className="max-w-8 text-center text-[9px] leading-tight sm:max-w-20 sm:text-[10px]">
        {label}
      </span>
    </span>
  );
}

/**
 * The bubble cluster inside one hub group's expansion, above
 * the text rows. Presentation of `deriveBubbleClusters` — see
 * the evidence rules there. Text rows stay below; the bubbles
 * supplement them, never replace them.
 */
function BubbleClusterView({
  cluster,
  onSelectNode,
}: {
  cluster: BubbleCluster;
  onSelectNode: (nodeId: string) => void;
}) {
  const [selectedBubbleId, setSelectedBubbleId] = useState<string | null>(
    null,
  );
  const selectedBubble =
    cluster.bubbles.find((bubble) => bubble.id === selectedBubbleId) ??
    null;

  function tap(bubble: ClusterBubble) {
    setSelectedBubbleId((current) =>
      current === bubble.id ? null : bubble.id,
    );
    if (bubble.nodeId !== null) onSelectNode(bubble.nodeId);
  }

  const bubbleButton = (
    bubble: ClusterBubble,
    diameter: number,
    compact = false,
    labelBelow = false,
  ) => (
    <ClusterBubbleButton
      key={bubble.id}
      bubble={bubble}
      diameter={diameter}
      selected={selectedBubbleId === bubble.id}
      onTap={tap}
      compact={compact}
      labelBelow={labelBelow}
    />
  );

  let visual: ReactNode = null;
  if (cluster.groupId === "pools") {
    // Venue sub-clusters, in derivation order (measured venue
    // first, then unmeasured venues alphabetically).
    const venues: { venue: string; bubbles: ClusterBubble[] }[] = [];
    for (const bubble of cluster.bubbles) {
      const venue = bubble.subCluster ?? bubble.label;
      const existing = venues.find((entry) => entry.venue === venue);
      if (existing) existing.bubbles.push(bubble);
      else venues.push({ venue, bubbles: [bubble] });
    }
    visual = (
      <div className="space-y-3">
        {venues.map(({ venue, bubbles }) => (
          <div key={venue}>
            <p className="text-xs font-semibold text-ink break-words">
              {venue}
              <span className="ml-1.5 font-normal text-faint">
                {bubbles.length} pool{bubbles.length === 1 ? "" : "s"}
                {bubbles.some((bubble) => bubble.sizeValue !== null)
                  ? " · measured"
                  : " · unmeasured"}
              </span>
            </p>
            <div className="mt-1 flex flex-wrap items-center gap-1">
              {bubbles.map((bubble) =>
                bubble.sizeValue !== null
                  ? bubbleButton(
                      bubble,
                      bubbleDiameter(bubble, cluster, 96),
                    )
                  : bubbleButton(bubble, 30, true),
              )}
            </div>
          </div>
        ))}
      </div>
    );
  } else if (cluster.groupId === "wallets") {
    const token = cluster.bubbles.find(
      (bubble) => bubble.id === "bubble:token",
    );
    const creator = cluster.bubbles.find((bubble) =>
      bubble.label.startsWith("Creator"),
    );
    const signer = cluster.bubbles.find(
      (bubble) => bubble.label === "Creation signer",
    );
    const rest = cluster.bubbles.filter(
      (bubble) =>
        bubble !== token && bubble !== creator && bubble !== signer,
    );
    const creatorLink = cluster.links.find(
      (link) => link.from === creator?.id,
    );
    const signerLink = cluster.links.find(
      (link) => link.from === signer?.id,
    );
    visual = (
      <div className="space-y-3">
        <div className="flex flex-wrap items-start justify-center gap-y-2">
          {creator &&
            bubbleButton(creator, bubbleDiameter(creator, cluster, 60), false, true)}
          {creator && token && creatorLink && (
            <ClusterArrow label={creatorLink.label} />
          )}
          {token && bubbleButton(token, 52, false, true)}
          {signer && token && signerLink && (
            <ClusterArrow label={signerLink.label} flip />
          )}
          {signer && bubbleButton(signer, 56, false, true)}
        </div>
        {rest.length > 0 && (
          <div className="flex flex-wrap items-center justify-center gap-2">
            {rest.map((bubble) =>
              bubbleButton(bubble, bubbleDiameter(bubble, cluster, 60), false, true),
            )}
          </div>
        )}
      </div>
    );
  } else {
    visual = (
      <div className="flex flex-wrap items-center justify-center gap-2.5">
        {cluster.bubbles.map((bubble) =>
          bubbleButton(bubble, bubbleDiameter(bubble, cluster, 96)),
        )}
      </div>
    );
  }

  return (
    <div className="mt-3 rounded-[var(--radius-card)] border border-border bg-ground/50 p-3">
      {visual}
      {selectedBubble !== null && (
        <p className="mt-3 text-sm leading-relaxed text-muted">
          <span className="font-semibold text-ink">
            {selectedBubble.label}
            {bubbleValue(selectedBubble)
              ? ` — ${bubbleValue(selectedBubble)}`
              : ""}
          </span>{" "}
          <ClassificationPill
            label={hubStatusWord(selectedBubble.status)}
            tone={hubStatusTone(selectedBubble.status)}
          />{" "}
          {selectedBubble.detail}
        </p>
      )}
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

  function selectNode(id: string) {
    setSelectedNodeId(id);
    setSelectedEdgeId(null);
  }

  function selectEdge(id: string) {
    setSelectedEdgeId(id);
    setSelectedNodeId(null);
  }

  function clearSelection() {
    setSelectedNodeId(null);
    setSelectedEdgeId(null);
  }

  function toggleGroup(id: HubGroupId | "token") {
    setOpenGroup((current) => (current === id ? null : id));
  }

  function openToken() {
    setOpenGroup((current) => (current === "token" ? null : "token"));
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
                      onSelectNode={selectNode}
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
                onClick={() => setOpenGroup(null)}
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
              onClick={clearSelection}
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
