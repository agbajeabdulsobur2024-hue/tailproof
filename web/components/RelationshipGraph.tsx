/**
 * Relationship graph (readability programme, Phase 2, R2).
 *
 * The Chainalysis-style investigation map: token → pools →
 * venues → wallets → activity, navigable. The graph is derived
 * by `deriveRelationshipGraph` (web/lib/relationshipGraph.ts)
 * from the report JSON only — every node and edge traces to a
 * real report field, every relationship carries one of the four
 * confidence labels (verified / inferred / unverified /
 * unresolved), and every unresolved relationship is shown as
 * unresolved with its reason instead of being dropped.
 *
 * The SVG is the visual; the lists below it are the navigable
 * interface. Every node and every edge is a button (in the
 * lists) and selectable in the SVG; selecting one opens the
 * detail panel with the confidence reason, the facts, and the
 * route to the supporting evidence (Solscan for an on-chain
 * address or transaction, the evidence section for a stored
 * evidence file). No risk tier, no safety score, no
 * recommendation (founder D0/D4); the conclusion block above
 * this map is untouched.
 *
 * Layout is deterministic — fixed columns, no force layout, no
 * chart library (the stack has none; L4 proved the same
 * approach). Columns: token | pools | venues & vaults | wallets
 * | activity. Unmeasured pools are grouped by venue (one node
 * per venue) so a 27-pool report stays readable; the group
 * detail lists every member pool address.
 *
 * Confidence is colour AND word, never colour alone: the pill
 * always names the label. Unresolved is a dashed edge in
 * neutral grey — UNKNOWN is never red in this product.
 */
"use client";

import { useMemo, useState } from "react";
import {
  deriveRelationshipGraph,
  type RelationshipConfidence,
  type RelationshipGraphData,
  type RelationshipNode,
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

function columnOf(kind: RelationshipNodeKind): number {
  switch (kind) {
    case "token":
      return 0;
    case "pool":
    case "pool-group":
      return 1;
    case "venue":
    case "vault":
      return 2;
    case "wallet":
      return 3;
    case "activity":
      return 4;
  }
}

const COL_W = 172;
const NODE_W = 156;
const NODE_H = 48;
const NODE_GAP = 10;
const PAD = 12;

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

function confidenceStroke(confidence: RelationshipConfidence): string {
  switch (confidence) {
    case "verified":
      return "var(--color-seg-measured)";
    case "inferred":
      return "var(--color-chip-partial-text)";
    case "unverified":
      return "var(--color-seg-identified)";
    case "unresolved":
      return "var(--color-seg-identified)";
  }
}

function truncate(value: string, max: number): string {
  return value.length > max ? `${value.slice(0, max - 1)}…` : value;
}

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

function nodeLabel(node: RelationshipNode): string {
  return node.label;
}

interface Layout {
  positions: Map<string, { x: number; y: number }>;
  width: number;
  height: number;
}

function layoutGraph(nodes: RelationshipNode[]): Layout {
  const columns: RelationshipNode[][] = [[], [], [], [], []];
  for (const node of nodes) {
    columns[columnOf(node.kind)].push(node);
  }
  const positions = new Map<string, { x: number; y: number }>();
  columns.forEach((column, colIndex) => {
    column.forEach((node, rowIndex) => {
      positions.set(node.id, {
        x: PAD + colIndex * COL_W,
        y: PAD + rowIndex * (NODE_H + NODE_GAP),
      });
    });
  });
  const maxRows = Math.max(1, ...columns.map((column) => column.length));
  return {
    positions,
    width: PAD * 2 + 5 * COL_W - (COL_W - NODE_W),
    height: PAD * 2 + maxRows * (NODE_H + NODE_GAP) - NODE_GAP,
  };
}

function edgePath(
  from: { x: number; y: number },
  to: { x: number; y: number },
): string {
  const x1 = from.x + NODE_W;
  const y1 = from.y + NODE_H / 2;
  const x2 = to.x;
  const y2 = to.y + NODE_H / 2;
  const midX = (x1 + x2) / 2;
  return `M ${x1} ${y1} C ${midX} ${y1}, ${midX} ${y2}, ${x2} ${y2}`;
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
  const layout = useMemo(() => layoutGraph(data.nodes), [data.nodes]);
  const nodeById = useMemo(
    () => new Map(data.nodes.map((node) => [node.id, node])),
    [data.nodes],
  );
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [selectedEdgeId, setSelectedEdgeId] = useState<string | null>(null);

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

  const tokenNode = nodeById.get("token") ?? null;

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
            Every relationship is labelled verified, inferred,
            unverified or unresolved, with the reason and the
            evidence behind it. Select any node or relationship to
            inspect it. An observed transfer is shown as a transfer
            only — it does not establish a relationship between the
            wallets involved.
          </p>
        </div>

        {/* SVG graph — the visual. The lists below are the
            keyboard-navigable interface; the SVG nodes are also
            selectable. */}
        <div className="overflow-x-auto rounded-[var(--radius-card)] border border-border bg-ground/50 p-1">
          <svg
            width={layout.width}
            height={layout.height}
            viewBox={`0 0 ${layout.width} ${layout.height}`}
            role="group"
            aria-label="Investigation relationship map: token, pools, venues, wallets and activity"
            className="block min-w-[860px]"
          >
            {data.edges.map((edge) => {
              const from = layout.positions.get(edge.from);
              const to = layout.positions.get(edge.to);
              if (!from || !to) return null;
              const selected = selectedEdgeId === edge.id;
              return (
                <path
                  key={edge.id}
                  d={edgePath(from, to)}
                  fill="none"
                  stroke={confidenceStroke(edge.confidence)}
                  strokeWidth={selected ? 2.5 : 1.5}
                  strokeDasharray={
                    edge.confidence === "unresolved" ? "5 4" : undefined
                  }
                  opacity={selected ? 1 : 0.75}
                />
              );
            })}
            {data.nodes.map((node) => {
              const pos = layout.positions.get(node.id);
              if (!pos) return null;
              const selected = selectedNodeId === node.id;
              return (
                <g
                  key={node.id}
                  role="button"
                  tabIndex={0}
                  aria-label={`${kindLabel(node.kind)}: ${node.label} — ${node.confidence}`}
                  onClick={() => selectNode(node.id)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" || event.key === " ") {
                      event.preventDefault();
                      selectNode(node.id);
                    }
                  }}
                  className="cursor-pointer"
                >
                  <rect
                    x={pos.x}
                    y={pos.y}
                    width={NODE_W}
                    height={NODE_H}
                    rx={8}
                    fill="var(--color-surface)"
                    stroke={
                      selected
                        ? "var(--color-accent)"
                        : "var(--color-border)"
                    }
                    strokeWidth={selected ? 2 : 1}
                  />
                  <text
                    x={pos.x + 8}
                    y={pos.y + 19}
                    className="fill-ink text-[11px] font-semibold"
                  >
                    {truncate(nodeLabel(node), 24)}
                  </text>
                  <text
                    x={pos.x + 8}
                    y={pos.y + 35}
                    className="fill-faint text-[10px]"
                  >
                    {kindLabel(node.kind)} · {node.confidence}
                  </text>
                </g>
              );
            })}
          </svg>
        </div>

        {/* Legend — word + line style, never colour alone. */}
        <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs leading-relaxed text-muted">
          <li>
            <span className="font-semibold text-ink">Verified</span> — solid
            blue
          </li>
          <li>
            <span className="font-semibold text-ink">Inferred</span> — solid
            amber
          </li>
          <li>
            <span className="font-semibold text-ink">Unverified</span> — solid
            grey
          </li>
          <li>
            <span className="font-semibold text-ink">Unresolved</span> —
            dashed grey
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
                setSelectedNodeId(null);
                setSelectedEdgeId(null);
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
                      <span className="font-semibold text-ink">
                        {from?.label ?? edge.from}
                      </span>
                      <span className="text-muted">→ {edge.label} →</span>
                      <span className="font-semibold text-ink">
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
