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
 * Layout is deterministic — barycentric column ordering, no
 * force layout, no chart library (the stack has none; L4 proved
 * the same approach). Columns: token | pools | venues & vaults |
 * wallets | activity. Unmeasured pools are grouped by venue (one
 * node per venue) so a 27-pool report stays readable; the group
 * detail lists every member pool address. Labels wrap in full —
 * nothing is truncated. Right-to-left edges (wallet → token
 * "holds") run in lanes below the grid instead of across it.
 * The SVG scales to its container (no fixed pixel width, no
 * horizontal scroll); zoom / pan / focus controls navigate it,
 * and selecting a node zooms to its one-hop neighbourhood
 * (Tracer grammar: one hop at a time, with the lists below as
 * the log). See `layoutRelationshipGraph` in
 * web/lib/relationshipGraph.ts for the geometry.
 *
 * Confidence is colour AND word, never colour alone: the pill
 * always names the label. Unresolved is a dashed edge in
 * neutral grey — UNKNOWN is never red in this product.
 */
"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import {
  deriveRelationshipGraph,
  layoutRelationshipGraph,
  mapReturnLaneY,
  type MapNodePosition,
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

interface MapView {
  x: number;
  y: number;
  w: number;
  h: number;
}

/** Forward edge: the cubic path between two nodes, from the
 *  right edge of the source to the left edge of the target. */
function forwardPath(
  from: MapNodePosition,
  to: MapNodePosition,
): string {
  const x1 = from.x + from.width;
  const y1 = from.y + from.height / 2;
  const x2 = to.x;
  const y2 = to.y + to.height / 2;
  const midX = (x1 + x2) / 2;
  return `M ${x1} ${y1} C ${midX} ${y1}, ${midX} ${y2}, ${x2} ${y2}`;
}

/** Return edge (right-to-left, e.g. wallet → token "holds"):
 *  drops from the source node's bottom into its lane below the
 *  grid, runs across, and rises into the target node's bottom.
 *  It never crosses the map. */
function returnPath(
  from: MapNodePosition,
  to: MapNodePosition,
  laneY: number,
): string {
  const x1 = from.x + from.width / 2;
  const y1 = from.y + from.height;
  const x2 = to.x + to.width / 2;
  const y2 = to.y + to.height;
  return `M ${x1} ${y1} V ${laneY} H ${x2} V ${y2}`;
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

/** Most zoomed-in view: the viewBox never gets narrower than
 *  one fifth of the full map — a neighbourhood stays legible
 *  without losing its surroundings entirely. */
const MAX_ZOOM = 5;

/** Keep a view inside the full map, within the zoom limits:
 *  never zoomed out past the whole map, never zoomed in past
 *  one fifth of it. Pure, so the wheel listener can use it
 *  without a stale closure. */
function clampViewBox(view: MapView, full: MapView): MapView {
  const w = Math.min(Math.max(view.w, full.w / MAX_ZOOM), full.w);
  const h = Math.min(Math.max(view.h, full.h / MAX_ZOOM), full.h);
  return {
    x: Math.max(0, Math.min(view.x, full.w - w)),
    y: Math.max(0, Math.min(view.y, full.h - h)),
    w,
    h,
  };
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
  const layout = useMemo(
    () => layoutRelationshipGraph(data.nodes, data.edges),
    [data.nodes, data.edges],
  );
  const nodeById = useMemo(
    () => new Map(data.nodes.map((node) => [node.id, node])),
    [data.nodes],
  );
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [selectedEdgeId, setSelectedEdgeId] = useState<string | null>(null);

  // The visible window onto the map, as an SVG viewBox. It
  // starts on the whole map and always fits the container — the
  // map never overflows it, at any width. Zoom, pan and focus
  // only move this window; the layout underneath never changes.
  const fullView: MapView = useMemo(
    () => ({ x: 0, y: 0, w: layout.width, h: layout.height }),
    [layout],
  );
  const [viewBox, setViewBox] = useState<MapView>(fullView);
  const viewBoxRef = useRef(viewBox);
  const fullViewRef = useRef(fullView);
  // The refs mirror the latest render for the native wheel
  // listener (attached once) — written in an effect, never
  // during render.
  useEffect(() => {
    viewBoxRef.current = viewBox;
    fullViewRef.current = fullView;
  });

  // A new report resets the view to the whole map. Adjusted
  // during render (the documented derived-state pattern), not
  // in an effect, so there is no cascading render.
  const [viewForLayout, setViewForLayout] = useState(layout);
  if (viewForLayout !== layout) {
    setViewForLayout(layout);
    setViewBox(fullView);
  }
  const svgRef = useRef<SVGSVGElement | null>(null);
  const panRef = useRef<{
    startX: number;
    startY: number;
    view: MapView;
  } | null>(null);
  const [isPanning, setIsPanning] = useState(false);

  /** Zoom around a point in SVG coordinates (the viewBox centre
   *  when none is given). factor < 1 zooms in. */
  function zoomBy(factor: number, anchor?: { x: number; y: number }): void {
    setViewBox((current) => {
      const anchorX = anchor?.x ?? current.x + current.w / 2;
      const anchorY = anchor?.y ?? current.y + current.h / 2;
      const w = current.w * factor;
      const h = current.h * factor;
      const ratioX = w / current.w;
      const ratioY = h / current.h;
      return clampViewBox(
        {
          x: anchorX - (anchorX - current.x) * ratioX,
          y: anchorY - (anchorY - current.y) * ratioY,
          w,
          h,
        },
        fullViewRef.current,
      );
    });
  }

  /** Zoom the window onto a set of nodes (a selection and its
   *  one-hop neighbourhood), padded, never zooming out past the
   *  whole map or in past the zoom limit. Return-lane edges in
   *  the neighbourhood count too: their lane below the grid is
   *  part of the connection, so the window extends to include
   *  it — otherwise a focused "holds" edge would run out of
   *  view while its endpoints stay visible. */
  function focusOn(
    ids: Set<string>,
    edges: { id: string }[] = [],
  ): void {
    let minX = Infinity;
    let minY = Infinity;
    let maxX = -Infinity;
    let maxY = -Infinity;
    for (const id of ids) {
      const position = layout.positions.get(id);
      if (!position) continue;
      minX = Math.min(minX, position.x);
      minY = Math.min(minY, position.y);
      maxX = Math.max(maxX, position.x + position.width);
      maxY = Math.max(maxY, position.y + position.height);
    }
    if (!Number.isFinite(minX)) return;
    for (const edge of edges) {
      const route = layout.edges.get(edge.id);
      if (route?.kind === "return") {
        maxY = Math.max(maxY, mapReturnLaneY(layout, route.lane));
      }
    }
    const pad = 24;
    setViewBox(
      clampViewBox(
        {
          x: minX - pad,
          y: minY - pad,
          w: maxX - minX + pad * 2,
          h: maxY - minY + pad * 2,
        },
        fullViewRef.current,
      ),
    );
  }

  // Wheel zoom (mouse): zoom around the cursor. Attached natively
  // so preventDefault can stop the page scrolling under the map.
  // The handler reads only refs and setViewBox (both stable), so
  // it is attached once and never goes stale.
  useEffect(() => {
    const svg = svgRef.current;
    if (!svg) return;
    function onWheel(event: WheelEvent): void {
      event.preventDefault();
      const target = svgRef.current;
      if (!target) return;
      const rect = target.getBoundingClientRect();
      const current = viewBoxRef.current;
      const factor = event.deltaY > 0 ? 1.2 : 1 / 1.2;
      const anchorX =
        current.x + ((event.clientX - rect.left) / rect.width) * current.w;
      const anchorY =
        current.y + ((event.clientY - rect.top) / rect.height) * current.h;
      const w = current.w * factor;
      const h = current.h * factor;
      setViewBox(
        clampViewBox(
          {
            x: anchorX - (anchorX - current.x) * (w / current.w),
            y: anchorY - (anchorY - current.y) * (h / current.h),
            w,
            h,
          },
          fullViewRef.current,
        ),
      );
    }
    svg.addEventListener("wheel", onWheel, { passive: false });
    return () => {
      svg.removeEventListener("wheel", onWheel);
    };
  }, []);

  // Drag to pan (mouse only — touch keeps the page scroll; touch
  // users zoom with the buttons or by selecting a node). A drag
  // that starts on a node is a node click, not a pan.
  function onPointerDown(event: React.PointerEvent<SVGSVGElement>): void {
    if (event.pointerType !== "mouse" || event.button !== 0) return;
    if ((event.target as Element).closest("[data-node]")) return;
    const svg = svgRef.current;
    if (!svg) return;
    svg.setPointerCapture(event.pointerId);
    panRef.current = {
      startX: event.clientX,
      startY: event.clientY,
      view: viewBoxRef.current,
    };
    setIsPanning(true);
  }

  function onPointerMove(event: React.PointerEvent<SVGSVGElement>): void {
    const pan = panRef.current;
    const svg = svgRef.current;
    if (!pan || !svg) return;
    const rect = svg.getBoundingClientRect();
    const scaleX = pan.view.w / rect.width;
    const scaleY = pan.view.h / rect.height;
    setViewBox(
      clampViewBox(
        {
          x: pan.view.x - (event.clientX - pan.startX) * scaleX,
          y: pan.view.y - (event.clientY - pan.startY) * scaleY,
          w: pan.view.w,
          h: pan.view.h,
        },
        fullViewRef.current,
      ),
    );
  }

  function endPan(): void {
    panRef.current = null;
    setIsPanning(false);
  }

  const selectedNode =
    selectedNodeId !== null ? (nodeById.get(selectedNodeId) ?? null) : null;
  const selectedEdge =
    selectedEdgeId !== null
      ? (data.edges.find((edge) => edge.id === selectedEdgeId) ?? null)
      : null;

  // The selected node's one-hop neighbourhood (itself plus every
  // node it connects to), or the selected edge's two endpoints.
  // While a selection exists, everything outside it dims so the
  // selected connections can be traced — one hop at a time.
  const neighbourhood = useMemo(() => {
    if (selectedNodeId !== null) {
      const ids = new Set<string>([selectedNodeId]);
      for (const edge of data.edges) {
        if (edge.from === selectedNodeId) ids.add(edge.to);
        if (edge.to === selectedNodeId) ids.add(edge.from);
      }
      return ids;
    }
    if (selectedEdge !== null) {
      return new Set<string>([selectedEdge.from, selectedEdge.to]);
    }
    return null;
  }, [selectedNodeId, selectedEdge, data.edges]);

  function selectNode(id: string) {
    setSelectedNodeId(id);
    setSelectedEdgeId(null);
    const ids = new Set<string>([id]);
    const incident = [];
    for (const edge of data.edges) {
      if (edge.from === id || edge.to === id) {
        ids.add(edge.from);
        ids.add(edge.to);
        incident.push(edge);
      }
    }
    focusOn(ids, incident);
  }

  function selectEdge(id: string) {
    const edge = data.edges.find((item) => item.id === id);
    setSelectedEdgeId(id);
    setSelectedNodeId(null);
    if (edge) focusOn(new Set([edge.from, edge.to]), [edge]);
  }

  function clearSelection() {
    setSelectedNodeId(null);
    setSelectedEdgeId(null);
    setViewBox(fullView);
  }

  const tokenNode = nodeById.get("token") ?? null;
  const zoomedOut = viewBox.w >= fullView.w - 0.5;
  const zoomedIn = viewBox.w <= fullView.w / MAX_ZOOM + 0.5;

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
            selectable. The map always fits its container: the SVG
            scales to the container width and the viewBox window
            pans/zooms inside it — there is no fixed pixel width
            and no horizontal scroll, at any screen width. */}
        <div className="rounded-[var(--radius-card)] border border-border bg-ground/50 p-1">
          <div className="flex flex-wrap items-center gap-2 px-2 pt-1 pb-2">
            <p className="text-xs leading-relaxed text-muted">
              Whole map shown. Tap a node to zoom to its connections.
              Drag to pan; + and − zoom; Fit shows the whole map.
            </p>
            <div
              className="ml-auto flex items-center gap-1.5"
              role="group"
              aria-label="Map view controls"
            >
              <button
                type="button"
                onClick={() => zoomBy(1.3)}
                disabled={zoomedOut}
                aria-label="Zoom out"
                className="inline-flex min-h-9 min-w-9 touch-manipulation items-center justify-center rounded-[var(--radius-control)] border border-border bg-surface px-2 text-sm font-semibold text-ink transition-[background-color,transform] duration-[160ms] ease-out-strong [@media(hover:hover)]:hover:bg-surface-hover active:scale-[0.97] motion-reduce:transition-none motion-reduce:active:scale-100 disabled:opacity-50"
              >
                −
              </button>
              <button
                type="button"
                onClick={() => zoomBy(1 / 1.3)}
                disabled={zoomedIn}
                aria-label="Zoom in"
                className="inline-flex min-h-9 min-w-9 touch-manipulation items-center justify-center rounded-[var(--radius-control)] border border-border bg-surface px-2 text-sm font-semibold text-ink transition-[background-color,transform] duration-[160ms] ease-out-strong [@media(hover:hover)]:hover:bg-surface-hover active:scale-[0.97] motion-reduce:transition-none motion-reduce:active:scale-100 disabled:opacity-50"
              >
                +
              </button>
              <button
                type="button"
                onClick={() => setViewBox(fullView)}
                disabled={zoomedOut}
                aria-label="Reset map view"
                className="inline-flex min-h-9 touch-manipulation items-center justify-center rounded-[var(--radius-control)] border border-border bg-surface px-2 text-sm font-semibold text-ink transition-[background-color,transform] duration-[160ms] ease-out-strong [@media(hover:hover)]:hover:bg-surface-hover active:scale-[0.97] motion-reduce:transition-none motion-reduce:active:scale-100 disabled:opacity-50"
              >
                Fit
              </button>
            </div>
          </div>
          <svg
            ref={svgRef}
            viewBox={`${viewBox.x} ${viewBox.y} ${viewBox.w} ${viewBox.h}`}
            role="group"
            aria-label="Investigation relationship map: token, pools, venues, wallets and activity. Use the zoom controls or select a node to zoom to its connections."
            className="block h-auto w-full touch-manipulation"
            style={{ cursor: isPanning ? "grabbing" : "grab" }}
            onPointerDown={onPointerDown}
            onPointerMove={onPointerMove}
            onPointerUp={endPan}
            onPointerCancel={endPan}
          >
            {data.edges.map((edge) => {
              const from = layout.positions.get(edge.from);
              const to = layout.positions.get(edge.to);
              if (!from || !to) return null;
              const route = layout.edges.get(edge.id);
              const selected = selectedEdgeId === edge.id;
              const dimmed =
                neighbourhood !== null &&
                !(
                  neighbourhood.has(edge.from) &&
                  neighbourhood.has(edge.to)
                );
              return (
                <path
                  key={edge.id}
                  d={
                    route?.kind === "return"
                      ? returnPath(
                          from,
                          to,
                          mapReturnLaneY(layout, route.lane),
                        )
                      : forwardPath(from, to)
                  }
                  fill="none"
                  stroke={confidenceStroke(edge.confidence)}
                  strokeWidth={selected ? 2.5 : 1.5}
                  strokeDasharray={
                    edge.confidence === "unresolved" ? "5 4" : undefined
                  }
                  opacity={selected ? 1 : dimmed ? 0.1 : 0.75}
                  className="transition-[opacity] duration-[160ms] ease-out-strong motion-reduce:transition-none"
                />
              );
            })}
            {data.nodes.map((node) => {
              const pos = layout.positions.get(node.id);
              if (!pos) return null;
              const selected = selectedNodeId === node.id;
              const dimmed =
                neighbourhood !== null && !neighbourhood.has(node.id);
              const subY =
                pos.y + 19 + (pos.lines.length - 1) * 14 + 16;
              return (
                <g
                  key={node.id}
                  data-node={node.id}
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
                  className="cursor-pointer transition-[opacity] duration-[160ms] ease-out-strong motion-reduce:transition-none"
                  opacity={dimmed ? 0.25 : 1}
                >
                  <rect
                    x={pos.x}
                    y={pos.y}
                    width={pos.width}
                    height={pos.height}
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
                    {pos.lines.map((line, index) => (
                      <tspan
                        key={`${node.id}-line-${index}`}
                        x={pos.x + 8}
                        dy={index === 0 ? 0 : 14}
                      >
                        {line}
                      </tspan>
                    ))}
                  </text>
                  <text
                    x={pos.x + 8}
                    y={subY}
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
