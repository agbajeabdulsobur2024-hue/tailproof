/**
 * Relationship graph derivation (readability programme, Phase 2, R2).
 *
 * The full visual relationship system, built on L4's proven
 * coverage-visual approach (`deriveInvestigationMap`): a pure
 * derivation from the report JSON already served to ReportView —
 * no new data, no new chart library, no new finding. It turns the
 * report into a navigable graph — token → pools → venues →
 * wallets → activity — plus a full event timeline and a
 * cross-investigation timeline, so a reader can follow how the
 * investigation's pieces connect instead of reading disconnected
 * tables of addresses.
 *
 * CONFIDENCE — every node and every edge carries exactly one of
 * the four labels from the visual design direction (Chainalysis /
 * Arkham translation), attached to the individual claim or
 * relationship, never to a blanket statement about the token:
 *
 * - verified: direct evidence with attestation. An on-chain
 *   creation instruction or PDA first-appearance match; a creator
 *   record with status "complete" and confirmations; a boundary
 *   measurement classified EXACT with evidence refs; a decoded
 *   transfer instruction with both token-account owners
 *   established; a vault role taken verbatim from `vault_label`;
 *   a holder share read in a complete census snapshot.
 * - inferred: follows from verified facts but adds a step. The
 *   bonding-curve → PumpSwap migration (from the creation
 *   transaction plus both pools' attested creations); identity at
 *   MEDIUM (resolver-only record, no creation signature);
 *   originality "earliest among candidates checked" (the engine's
 *   own finding on that question is UNKNOWN — see below).
 * - unverified: recorded by a provider listing with no confirming
 *   on-chain evidence. An identified-only pool; a venue named
 *   only by the pool listing.
 * - unresolved: a check was attempted but the relationship could
 *   not be established. Creator status other than "complete";
 *   a transfer counterparty whose token-account owner was not
 *   established; a pool creation "unattested" (e.g. Manifest
 *   market accounts are not program-derived addresses); an exit
 *   simulation that quoted nothing; the no-earlier-mint claim
 *   when the candidate search hit its page cap.
 *
 * An observed transfer is an edge labelled "observed transfer"
 * and nothing more: the trace's own contract is that observed
 * transfers do not establish a relationship, common control, or
 * coordination between the wallets involved, and the graph says
 * so on every transfer edge.
 *
 * UNRESOLVED, NOT ABSENT — anything the report does not
 * establish is listed in `unresolved` with its reason, never
 * silently dropped and never filled in: liquidity-provider
 * identities (no LP identity data exists in any report), the
 * no-earlier-mint claim on an incomplete candidate set, and
 * every unattested / unestablished / unmeasured item above.
 *
 * CAPS (documented, never silent): at most 5 non-vault census
 * holders by share, at most 4 transfer counterparties by
 * transfer count, at most 6 vault nodes. Anything beyond a cap
 * is counted on the activity node it belongs to ("+N more").
 * Unmeasured pools are grouped by venue (one node per venue),
 * never one node per pool — a 27-pool report stays readable.
 *
 * The derivation never invents an edge: a node with no
 * evidence-backed edge to anything is not drawn, except a
 * vault whose pool cannot be identified from the report — that
 * vault is attached to the token with an explicitly unverified
 * edge saying so, rather than being dropped.
 */
import type {
  CheckReport,
  DisagreementRecord,
  DiscoveredPool,
  ReportConclusion,
  RiskFact,
} from "./types";

export type RelationshipConfidence =
  | "verified"
  | "inferred"
  | "unverified"
  | "unresolved";

export type RelationshipNodeKind =
  | "token"
  | "pool"
  | "pool-group"
  | "venue"
  | "wallet"
  | "vault"
  | "activity";

export interface RelationshipNode {
  id: string;
  kind: RelationshipNodeKind;
  label: string;
  detail: string | null;
  /** Solana address when the node IS an address (pool, wallet,
   *  vault, token mint). Null for groups, venues, activity. */
  address: string | null;
  signature: string | null;
  confidence: RelationshipConfidence;
  confidenceReason: string;
  evidenceRefs: string[];
  facts: { label: string; value: string }[];
  /** Pool-group members: the pool addresses in the group. */
  memberAddresses?: string[];
}

export interface RelationshipEdge {
  id: string;
  from: string;
  to: string;
  label: string;
  confidence: RelationshipConfidence;
  /** Why this confidence — the evidence rule, or the reason the
   *  relationship is unverified / unresolved. Always present. */
  reason: string;
  detail: string | null;
  evidenceRefs: string[];
  /** Solscan route for the supporting on-chain record, when the
   *  edge has one: a boundary transaction, a creation
   *  transaction, a migration transaction. */
  evidenceTx: string | null;
  evidenceAccount: string | null;
}

export interface UnresolvedItem {
  kind:
    | "pool-creation"
    | "creator"
    | "counterparty"
    | "originality"
    | "liquidity-providers"
    | "exit"
    | "transfer-trace"
    | "pool"
    | "venue";
  subject: string;
  reason: string;
}

export interface RelationshipTimelineEvent {
  key: string;
  label: string;
  iso: string;
  detail: string;
  /** Investigation id for cross-run timelines; null on a
   *  single-report timeline. */
  runId: string | null;
  runLabel: string | null;
}

export interface RelationshipGraphData {
  token: {
    name: string | null;
    symbol: string | null;
    mint: string;
    confidence: string | null;
  };
  nodes: RelationshipNode[];
  edges: RelationshipEdge[];
  unresolved: UnresolvedItem[];
  timeline: RelationshipTimelineEvent[];
  /** §10 risk-relevant facts, passed through verbatim for the
   *  claim-level confidence in the detail panel. Each fact
   *  carries its own classification — the graph never regrades
   *  them. */
  riskFacts: RiskFact[];
  /** §11 source disagreements, passed through verbatim. */
  disagreements: DisagreementRecord[];
}

/** The measured rule, shared with L4 (`deriveInvestigationMap`)
 *  and ReportView's `measuredCount`: no error, a classification
 *  other than UNAVAILABLE, a boundary figure present, and a pool
 *  that is a measurable candidate. Matched by pool address —
 *  array position never attaches a measurement to another pool. */
export function measuredPoolAddresses(
  report: CheckReport,
): Map<string, DiscoveredPool> {
  const pools = report.identity.pools ?? [];
  const byAddress = new Map<string, DiscoveredPool>();
  for (const observation of report.liquidity_observations ?? []) {
    if (
      observation.error ||
      !observation.classification ||
      observation.classification === "UNAVAILABLE" ||
      observation.boundary_liquidity_usd === null ||
      observation.boundary_liquidity_usd === undefined
    ) {
      continue;
    }
    const pool = pools.find(
      (candidate) =>
        candidate.address === observation.pool &&
        candidate.measurable_candidate,
    );
    if (!pool || byAddress.has(pool.address)) continue;
    byAddress.set(pool.address, pool);
  }
  return byAddress;
}

function observationFor(
  report: CheckReport,
  poolAddress: string,
) {
  return (report.liquidity_observations ?? []).find(
    (observation) => observation.pool === poolAddress,
  );
}

function short(value: string, head = 6, tail = 6): string {
  if (value.length <= head + tail) return value;
  return `${value.slice(0, head)}…${value.slice(-tail)}`;
}

/** Identity confidence → node confidence. HIGH is the only
 *  identity state backed by a creation signature; MEDIUM is the
 *  resolver-only cap, so it is inferred, not verified; LOW is
 *  unverified; anything else (including null) is unresolved. */
function identityConfidence(
  confidence: string | null,
): { confidence: RelationshipConfidence; reason: string } {
  switch ((confidence ?? "").toUpperCase()) {
    case "HIGH":
      return {
        confidence: "verified",
        reason: "Identity established with a creation signature.",
      };
    case "MEDIUM":
      return {
        confidence: "inferred",
        reason:
          "Resolver-only record; no creation signature, so confidence is capped at MEDIUM.",
      };
    case "LOW":
      return {
        confidence: "unverified",
        reason: "Identity confidence is LOW — not established by the record.",
      };
    default:
      return {
        confidence: "unresolved",
        reason: "Identity confidence is not established in this report.",
      };
  }
}

function poolCreationFor(
  report: CheckReport,
  poolAddress: string,
) {
  return report.pool_creations?.pools?.[poolAddress] ?? null;
}

/** A pool's venue edge is verified only when the pool's
 *  creation was attested on-chain for that venue; a venue named
 *  only by the provider listing is unverified. */
function venueConfidence(
  report: CheckReport,
  pool: DiscoveredPool,
): { confidence: RelationshipConfidence; reason: string } {
  const creation = poolCreationFor(report, pool.address);
  if (
    creation !== null &&
    creation.status === "complete" &&
    creation.dex !== null &&
    pool.dex !== null &&
    creation.dex.toLowerCase() === pool.dex.toLowerCase()
  ) {
    return {
      confidence: "verified",
      reason: `Creation attested on-chain for ${creation.dex} (${creation.verification_method ?? "attested"}).`,
    };
  }
  if (creation !== null && creation.status !== "complete") {
    return {
      confidence: "unresolved",
      reason:
        creation.error ??
        "Pool creation is unattested in this report — first appearance is not creation evidence.",
    };
  }
  return {
    confidence: "unverified",
    reason:
      "Venue named by the pool listing only; no on-chain creation attestation in this report.",
  };
}

/** Caps — see the module header. Anything beyond a cap is
 *  counted, never silently dropped. */
export const TOP_HOLDER_COUNT = 5;
export const TOP_COUNTERPARTY_COUNT = 4;
export const MAX_VAULT_NODES = 6;

export function deriveRelationshipGraph(
  report: CheckReport,
): RelationshipGraphData {
  const pools = report.identity.pools ?? [];
  const poolAddresses = new Set(pools.map((pool) => pool.address));
  const measured = measuredPoolAddresses(report);
  const nodes: RelationshipNode[] = [];
  const edges: RelationshipEdge[] = [];
  const unresolved: UnresolvedItem[] = [];
  const nodeIds = new Set<string>();

  function addNode(node: RelationshipNode): RelationshipNode {
    if (!nodeIds.has(node.id)) {
      nodeIds.add(node.id);
      nodes.push(node);
    }
    return node;
  }

  function addEdge(edge: RelationshipEdge): void {
    if (!edges.some((existing) => existing.id === edge.id)) {
      edges.push(edge);
    }
  }

  // ---- Token (centre) ----
  const identity = identityConfidence(report.identity.confidence ?? null);
  const tokenLabel =
    report.identity.name ?? report.identity.symbol ?? "Unknown token";
  addNode({
    id: "token",
    kind: "token",
    label: tokenLabel,
    detail:
      report.identity.symbol !== null
        ? `Mint ${short(report.identity.mint)}`
        : `Mint ${short(report.identity.mint)}`,
    address: report.identity.mint,
    signature: null,
    confidence: identity.confidence,
    confidenceReason: identity.reason,
    evidenceRefs: [],
    facts: [
      {
        label: "Identity confidence",
        value: report.identity.confidence ?? "not recorded",
      },
      {
        label: "Pools discovered",
        value: String(pools.length),
      },
      {
        label: "Pools measured",
        value: String(measured.size),
      },
    ],
  });

  // ---- Pools: measured individually, unmeasured grouped by venue ----
  const measuredObservations = new Map(
    [...measured.keys()].map((address) => [
      address,
      observationFor(report, address),
    ]),
  );

  for (const [address, pool] of measured) {
    const observation = measuredObservations.get(address);
    const creation = poolCreationFor(report, address);
    const attested =
      creation !== null && creation.status === "complete";
    const nodeConfidence: RelationshipConfidence = attested
      ? "verified"
      : "inferred";
    addNode({
      id: `pool:${address}`,
      kind: "pool",
      label: `${pool.dex ?? "Unknown venue"} — ${pool.name ?? short(address)}`,
      detail: `Boundary liquidity measured (${observation?.classification ?? "unclassified"}).`,
      address,
      signature: null,
      confidence: nodeConfidence,
      confidenceReason: attested
        ? `Creation attested on-chain (${creation?.verification_method ?? "attested"}).`
        : "Measured, but no on-chain creation attestation in this report.",
      evidenceRefs: observation?.evidence_refs ?? [],
      facts: [
        {
          label: "Boundary liquidity",
          value: observation?.boundary_liquidity_usd ?? "not recorded",
        },
        {
          label: "Horizon T",
          value: observation?.horizon_iso ?? "not recorded",
        },
        {
          label: "Classification",
          value: observation?.classification ?? "not recorded",
        },
      ],
    });
    const measurementConfidence: RelationshipConfidence =
      observation?.classification === "EXACT"
        ? "verified"
        : observation?.classification === "APPROXIMATE"
          ? "inferred"
          : "unresolved";
    addEdge({
      id: `edge:measured:${address}`,
      from: "token",
      to: `pool:${address}`,
      label: "boundary liquidity measured",
      confidence: measurementConfidence,
      reason:
        observation?.classification === "EXACT"
          ? "Boundary measurement classified EXACT from on-chain evidence."
          : observation?.classification === "APPROXIMATE"
            ? "Boundary measurement classified APPROXIMATE — an estimate, not an exact read."
            : "Measurement recorded but not classified EXACT or APPROXIMATE.",
      detail:
        observation?.horizon_iso !== null &&
        observation?.horizon_iso !== undefined
          ? `Horizon T ${observation.horizon_iso}`
          : null,
      evidenceRefs: observation?.evidence_refs ?? [],
      evidenceTx: observation?.boundary_tx_hash ?? null,
      evidenceAccount: address,
    });
  }

  const unmeasuredByDex = new Map<string, DiscoveredPool[]>();
  for (const pool of pools) {
    if (measured.has(pool.address)) continue;
    const dex = pool.dex ?? "unknown venue";
    const group = unmeasuredByDex.get(dex) ?? [];
    group.push(pool);
    unmeasuredByDex.set(dex, group);
  }
  for (const [dex, groupPools] of [...unmeasuredByDex.entries()].sort(
    ([a], [b]) => a.localeCompare(b),
  )) {
    const reasons = [...new Set(
      groupPools.map(
        (pool) =>
          pool.not_measured_reason ??
          "No reason recorded in this report.",
      ),
    )];
    addNode({
      id: `pool-group:${dex}`,
      kind: "pool-group",
      label: `${groupPools.length} identified-only pool${groupPools.length === 1 ? "" : "s"} — ${dex}`,
      detail: "Found but never measured — no figure exists for these pools.",
      address: null,
      signature: null,
      confidence: "unverified",
      confidenceReason:
        "Identified by the provider listing only; no measurement and no on-chain attestation in this report.",
      evidenceRefs: [],
      facts: reasons.map((reason, index) => ({
        label: `Reason ${reasons.length === 1 ? "" : index + 1}`.trim() || "Reason",
        value: reason,
      })),
      memberAddresses: groupPools.map((pool) => pool.address),
    });
    addEdge({
      id: `edge:unmeasured:${dex}`,
      from: "token",
      to: `pool-group:${dex}`,
      label: "identified only — never measured",
      confidence: "unverified",
      reason: reasons.join(" "),
      detail: `${groupPools.length} pool${groupPools.length === 1 ? "" : "s"}`,
      evidenceRefs: [],
      evidenceTx: null,
      evidenceAccount: null,
    });
    unresolved.push({
      kind: "pool",
      subject: `${groupPools.length} ${dex} pool${groupPools.length === 1 ? "" : "s"} identified only`,
      reason: reasons.join(" "),
    });
  }

  // ---- Venues: one node per distinct venue ----
  const dexes = [...new Set(
    pools.map((pool) => pool.dex ?? "unknown venue"),
  )].sort((a, b) => a.localeCompare(b));
  for (const dex of dexes) {
    addNode({
      id: `venue:${dex}`,
      kind: "venue",
      label: dex,
      detail: "Venue named by the pool listing.",
      address: null,
      signature: null,
      confidence: "unverified",
      confidenceReason:
        "A venue is a listing attribute; it is verified per pool only where that pool's creation was attested for this venue.",
      evidenceRefs: [],
      facts: [
        {
          label: "Pools on this venue",
          value: String(
            pools.filter((pool) => (pool.dex ?? "unknown venue") === dex)
              .length,
          ),
        },
      ],
    });
  }
  // One edge per (source node, venue): nine pools in one
  // unmeasured group share one group node, so per-pool edges
  // would draw nine identical lines on top of each other. A
  // group's edge is verified only when every pool in the group
  // is attested for that venue; otherwise it carries the weakest
  // confidence among its pools (unresolved beats unverified),
  // with the reason naming it.
  const venueGroups = new Map<string, DiscoveredPool[]>();
  for (const pool of pools) {
    const dex = pool.dex ?? "unknown venue";
    const from = measured.has(pool.address)
      ? `pool:${pool.address}`
      : `pool-group:${dex}`;
    const key = `${from}→venue:${dex}`;
    const group = venueGroups.get(key) ?? [];
    group.push(pool);
    venueGroups.set(key, group);
  }
  const confidenceRank: Record<RelationshipConfidence, number> = {
    verified: 3,
    inferred: 2,
    unverified: 1,
    unresolved: 0,
  };
  for (const [key, groupPools] of venueGroups) {
    const [from, dex] = key.split("→venue:");
    const confidences = groupPools.map(
      (pool) => venueConfidence(report, pool),
    );
    const weakest = confidences.reduce((a, b) =>
      confidenceRank[a.confidence] <= confidenceRank[b.confidence] ? a : b,
    );
    const allVerified = confidences.every(
      (entry) => entry.confidence === "verified",
    );
    addEdge({
      id: `edge:venue:${from}:${dex}`,
      from,
      to: `venue:${dex}`,
      label: "listed on",
      confidence: weakest.confidence,
      reason: allVerified
        ? `Creation attested on-chain for ${groupPools.length === 1 ? "this pool" : `all ${groupPools.length} pools in this group`} (${dex}).`
        : weakest.reason,
      detail:
        groupPools[0]?.program != null
          ? `Program: ${groupPools[0].program}`
          : null,
      evidenceRefs: [],
      evidenceTx: null,
      evidenceAccount: groupPools[0]?.address ?? null,
    });
  }

  // ---- Pool creations: attestation flags + migration edges ----
  const creations = report.pool_creations?.pools ?? {};
  for (const [address, creation] of Object.entries(creations)) {
    if (creation.status !== "complete" && creation.error) {
      unresolved.push({
        kind: "pool-creation",
        subject: `Pool creation for ${short(address)} (${creation.dex ?? "unknown venue"})`,
        reason: creation.error,
      });
    }
    if (
      creation.migration !== null &&
      creation.migration.source_pool !== null &&
      creation.migration.destination_pool !== null
    ) {
      const source = creation.migration.source_pool;
      const destination = creation.migration.destination_pool;
      const sourceId = measured.has(source)
        ? `pool:${source}`
        : poolAddresses.has(source)
          ? `pool-group:${pools.find((p) => p.address === source)?.dex ?? "unknown venue"}`
          : null;
      const destId = measured.has(destination)
        ? `pool:${destination}`
        : poolAddresses.has(destination)
          ? `pool-group:${pools.find((p) => p.address === destination)?.dex ?? "unknown venue"}`
          : null;
      if (sourceId !== null && destId !== null && sourceId !== destId) {
        addEdge({
          id: `edge:migration:${source}:${destination}`,
          from: sourceId,
          to: destId,
          label: "migrated to",
          confidence: "verified",
          reason:
            "Migration recorded in the pool-creation attestation, with the migration transaction.",
          detail: `Migration slot ${creation.migration.slot ?? "not recorded"}.`,
          evidenceRefs:
            creation.migration.evidence_ref !== null
              ? [creation.migration.evidence_ref]
              : [],
          evidenceTx: creation.migration.signature,
          evidenceAccount: destination,
        });
      }
    }
  }

  // ---- Creator ----
  const creator = report.creator ?? null;
  const creatorAddress =
    creator !== null && creator.status === "complete"
      ? (creator.creator ?? null)
      : null;
  if (creatorAddress !== null) {
    addNode({
      id: `wallet:${creatorAddress}`,
      kind: "wallet",
      label: `Creator — ${short(creatorAddress)}`,
      detail: "Token creator, established by the creator record.",
      address: creatorAddress,
      signature: creator?.creation_signature ?? null,
      confidence: "verified",
      confidenceReason: `Creator record complete (${(creator?.confirmations ?? []).join(", ") || "confirmed"}).`,
      evidenceRefs: [],
      facts: [
        {
          label: "Creation slot",
          value:
            creator?.creation_slot !== null &&
            creator?.creation_slot !== undefined
              ? String(creator.creation_slot)
              : "not recorded",
        },
        {
          label: "Creation time",
          value: creator?.creation_block_time ?? "not recorded",
        },
      ],
    });
    addEdge({
      id: `edge:creator:${creatorAddress}`,
      from: "token",
      to: `wallet:${creatorAddress}`,
      label: "created by",
      confidence: "verified",
      reason: `Creator record complete — confirmations: ${(creator?.confirmations ?? []).join(", ") || "none recorded"}.`,
      detail:
        creator?.creation_block_time !== null &&
        creator?.creation_block_time !== undefined
          ? `Created ${creator.creation_block_time}`
          : null,
      evidenceRefs: [],
      evidenceTx: creator?.creation_signature ?? null,
      evidenceAccount: creatorAddress,
    });
  } else if (creator !== null) {
    unresolved.push({
      kind: "creator",
      subject: "Token creator",
      reason: `Creator record status: ${creator.status}${creator.error ? ` — ${creator.error}` : ""}. The creator is not established in this report.`,
    });
  } else {
    unresolved.push({
      kind: "creator",
      subject: "Token creator",
      reason: "No creator record in this report — the creator was not established.",
    });
  }

  // ---- Vaults: pool vaults from the largest accounts + current liquidity ----
  const largestAccounts = report.largest_accounts?.accounts ?? [];
  const vaultAccounts = largestAccounts.filter(
    (account) => account.is_pool_vault,
  );
  const vaultsShown = vaultAccounts.slice(0, MAX_VAULT_NODES);
  const currentVaults = new Map<string, string>(); // vault address -> pool address
  for (const observation of report.liquidity_observations ?? []) {
    if (observation.sol_vault) {
      currentVaults.set(observation.sol_vault, observation.pool);
    }
    if (observation.token_vault) {
      currentVaults.set(observation.token_vault, observation.pool);
    }
  }
  function poolForVault(vaultAddress: string, vaultLabel: string | null): string | null {
    if (currentVaults.has(vaultAddress)) {
      return currentVaults.get(vaultAddress) ?? null;
    }
    if (vaultLabel !== null) {
      const match = vaultLabel.match(/`([1-9A-HJ-NP-Za-km-z]{32,44})`/);
      if (match !== null && poolAddresses.has(match[1])) return match[1];
    }
    return null;
  }
  for (const vault of vaultsShown) {
    const poolAddress = poolForVault(vault.address, vault.vault_label);
    addNode({
      id: `vault:${vault.address}`,
      kind: "vault",
      label: vault.vault_label ?? `Pool vault — ${short(vault.address)}`,
      detail: `Holds ${vault.share_of_supply_pct ?? "an unrecorded share"}% of supply.`,
      address: vault.address,
      signature: null,
      confidence: "verified",
      confidenceReason:
        "Vault role taken verbatim from the largest-accounts read (`vault_label`).",
      evidenceRefs: [],
      facts: [
        {
          label: "Share of supply",
          value:
            vault.share_of_supply_pct !== null &&
            vault.share_of_supply_pct !== undefined
              ? `${vault.share_of_supply_pct}%`
              : "not recorded",
        },
      ],
    });
    if (poolAddress !== null && measured.has(poolAddress)) {
      addEdge({
        id: `edge:vault:${vault.address}`,
        from: `pool:${poolAddress}`,
        to: `vault:${vault.address}`,
        label: "vault holds reserves",
        confidence: "verified",
        reason: "Vault role from the largest-accounts read; the vault belongs to this pool's current-liquidity read.",
        detail: null,
        evidenceRefs: [],
        evidenceTx: null,
        evidenceAccount: vault.address,
      });
    } else if (poolAddress !== null) {
      addEdge({
        id: `edge:vault:${vault.address}`,
        from: `pool-group:${pools.find((p) => p.address === poolAddress)?.dex ?? "unknown venue"}`,
        to: `vault:${vault.address}`,
        label: "vault holds reserves",
        confidence: "verified",
        reason: "Vault role from the largest-accounts read; the vault belongs to this pool.",
        detail: null,
        evidenceRefs: [],
        evidenceTx: null,
        evidenceAccount: vault.address,
      });
    } else {
      addEdge({
        id: `edge:vault:${vault.address}`,
        from: "token",
        to: `vault:${vault.address}`,
        label: "pool vault — pool not identified",
        confidence: "unverified",
        reason:
          "The vault role is recorded, but this report does not identify which pool it belongs to, so no pool edge is drawn.",
        detail: vault.vault_label,
        evidenceRefs: [],
        evidenceTx: null,
        evidenceAccount: vault.address,
      });
    }
  }
  if (vaultAccounts.length > vaultsShown.length) {
    unresolved.push({
      kind: "pool",
      subject: `${vaultAccounts.length - vaultsShown.length} more pool vault${vaultAccounts.length - vaultsShown.length === 1 ? "" : "s"} not drawn`,
      reason: `The map shows the first ${MAX_VAULT_NODES} vaults; the rest are in the largest-accounts section of the report.`,
    });
  }

  // ---- Creator holding (from the largest accounts) ----
  if (creatorAddress !== null && creator?.holding?.token_account) {
    const holdingAccount = largestAccounts.find(
      (account) => account.address === creator.holding?.token_account,
    );
    const share = holdingAccount?.share_of_supply_pct ?? null;
    addEdge({
      id: `edge:creator-holding:${creatorAddress}`,
      from: `wallet:${creatorAddress}`,
      to: "token",
      label: "holds",
      confidence: "verified",
      reason:
        "Creator holding read from the largest-accounts snapshot at the observation time.",
      detail:
        share !== null && share !== undefined
          ? `${share}% of supply`
          : `Token account ${short(creator.holding.token_account)}`,
      evidenceRefs: [],
      evidenceTx: null,
      evidenceAccount: creator.holding.token_account,
    });
  }

  // ---- Transfer trace: observed transfers only ----
  // The trace's own contract: observed transfers do not establish
  // a relationship, common control, or coordination. Every edge
  // below is labelled "observed transfer" and carries that
  // caveat in its reason. Counterparties whose token-account
  // owner was NOT established get no edge — they go to
  // `unresolved` with the count.
  const trace = report.transfer_trace ?? null;
  const tracedWallets = new Set<string>();
  if (trace !== null && Array.isArray(trace.targets)) {
    for (const target of trace.targets) {
      if (target.wallet) tracedWallets.add(target.wallet);
    }
  }
  // Traced wallets that are not the creator get their own node.
  if (trace !== null && Array.isArray(trace.targets)) {
    for (const target of trace.targets) {
      if (!target.wallet || target.wallet === creatorAddress) continue;
      const roleLabel =
        target.role === "creation_transaction_signer"
          ? "Creation-transaction signer"
          : `Traced wallet (${target.role})`;
      addNode({
        id: `wallet:${target.wallet}`,
        kind: "wallet",
        label: `${roleLabel} — ${short(target.wallet)}`,
        detail: `Direct token transfers walked (status: ${target.status}).`,
        address: target.wallet,
        signature: null,
        confidence: "verified",
        confidenceReason:
          "Wallet established as a creation-transaction signer by the trace derivation.",
        evidenceRefs: [],
        facts: [
          {
            label: "Transfers found",
            value:
              target.transfers_found !== null &&
              target.transfers_found !== undefined
                ? String(target.transfers_found)
                : "not recorded",
          },
          {
            label: "Window complete",
            value:
              target.window_complete === true
                ? "yes"
                : target.window_complete === false
                  ? "no — bounded window, not the wallet's full history"
                  : "not recorded",
          },
        ],
      });
      addEdge({
        id: `edge:traced:${target.wallet}`,
        from: "token",
        to: `wallet:${target.wallet}`,
        label: "signed the creation transaction",
        confidence: "verified",
        reason:
          "The trace derivation names this wallet as a signer of the token's creation transaction.",
        detail: null,
        evidenceRefs: [],
        evidenceTx: trace.creation_signature ?? null,
        evidenceAccount: target.wallet,
      });
    }
  }
  if (trace !== null && trace.status === "failed") {
    unresolved.push({
      kind: "transfer-trace",
      subject: "Transfer trace",
      reason: `Transfer trace failed${trace.error ? ` — ${trace.error}` : ""}. No transfers are shown.`,
    });
  } else if (trace !== null && trace.status === "not_attempted") {
    unresolved.push({
      kind: "transfer-trace",
      subject: "Transfer trace",
      reason: "No transfer trace ran for this investigation.",
    });
  }

  let transferActivityTransfers = 0;
  let transferActivityCounterparties = 0;
  if (
    trace !== null &&
    (trace.status === "complete" || trace.status === "incomplete") &&
    Array.isArray(trace.transfers)
  ) {
    const pairCounts = new Map<string, { from: string; to: string; count: number; signatures: string[] }>();
    let unestablishedCount = 0;
    for (const transfer of trace.transfers) {
      transferActivityTransfers += 1;
      if (!transfer.source_owner_established || !transfer.destination_owner_established) {
        unestablishedCount += 1;
        continue;
      }
      const source = transfer.source_owner ?? transfer.source_token_account;
      const destination =
        transfer.destination_owner ?? transfer.destination_token_account;
      if (!source || !destination) {
        unestablishedCount += 1;
        continue;
      }
      const key = `${source}→${destination}`;
      const pair = pairCounts.get(key) ?? {
        from: source,
        to: destination,
        count: 0,
        signatures: [],
      };
      pair.count += 1;
      if (pair.signatures.length < 1) pair.signatures.push(transfer.signature);
      pairCounts.set(key, pair);
    }
    const pairs = [...pairCounts.values()].sort((a, b) => b.count - a.count);
    transferActivityCounterparties = pairs.length;
    const shownPairs = pairs.slice(0, TOP_COUNTERPARTY_COUNT);
    for (const pair of shownPairs) {
      const fromId = resolveTransferEndpoint(pair.from, pools, measured, tracedWallets, creatorAddress, addNode);
      const toId = resolveTransferEndpoint(pair.to, pools, measured, tracedWallets, creatorAddress, addNode);
      if (fromId === null || toId === null || fromId === toId) continue;
      addEdge({
        id: `edge:transfer:${pair.from}:${pair.to}`,
        from: fromId,
        to: toId,
        label: "observed transfer",
        confidence: "verified",
        reason:
          "Direct token transfer observed in a decoded on-chain instruction. An observed transfer does not establish a relationship, common control, or coordination between the wallets involved.",
        detail: `${pair.count} transfer${pair.count === 1 ? "" : "s"} observed`,
        evidenceRefs: [],
        evidenceTx: pair.signatures[0] ?? null,
        evidenceAccount: null,
      });
    }
    if (unestablishedCount > 0) {
      unresolved.push({
        kind: "counterparty",
        subject: `${unestablishedCount} observed transfer${unestablishedCount === 1 ? "" : "s"} with an unestablished counterparty`,
        reason:
          "The token-account owner was not established for one side of these transfers, so no counterparty edge is drawn — the token-account address is reported in the transfer trace, never presented as a wallet.",
      });
    }
    if (pairs.length > shownPairs.length) {
      unresolved.push({
        kind: "counterparty",
        subject: `${pairs.length - shownPairs.length} more transfer counterparties not drawn`,
        reason: `The map shows the ${TOP_COUNTERPARTY_COUNT} counterparties with the most transfers; the rest are in the transfer trace section of the report.`,
      });
    }
  }

  // ---- Holder census: top non-vault holders ----
  const census = report.holder_census ?? null;
  if (census !== null && census.status === "complete" && Array.isArray(census.distribution)) {
    const sorted = [...census.distribution].sort(
      (a, b) => (b.share_of_supply_pct ?? 0) - (a.share_of_supply_pct ?? 0),
    );
    // Pool accounts first (a pool's token vault holding supply is
    // a pool edge, not a wallet), vault accounts never (they are
    // vault nodes), then the top non-vault holders.
    const poolOwners = sorted.filter((owner) =>
      pools.some((pool) => pool.address === owner.owner),
    );
    for (const owner of poolOwners) {
      const ownerPool = pools.find((pool) => pool.address === owner.owner);
      const from = measured.has(owner.owner)
        ? `pool:${owner.owner}`
        : `pool-group:${ownerPool?.dex ?? "unknown venue"}`;
      addEdge({
        id: `edge:pool-holds:${owner.owner}`,
        from,
        to: "token",
        label: "holds in its token vault",
        confidence: "verified",
        reason: "Holder census snapshot: the pool account owns token accounts holding this share of supply.",
        detail:
          owner.share_of_supply_pct !== null &&
          owner.share_of_supply_pct !== undefined
            ? `${owner.share_of_supply_pct}% of supply at ${census.observed_at_utc ?? "the census time"}`
            : null,
        evidenceRefs: [],
        evidenceTx: null,
        evidenceAccount: owner.owner,
      });
    }
    const holderCandidates = sorted.filter(
      (owner) =>
        !owner.is_pool_vault &&
        !pools.some((pool) => pool.address === owner.owner),
    );
    const topHolders = holderCandidates.slice(0, TOP_HOLDER_COUNT);
    for (const owner of topHolders) {
      if (owner.owner === creatorAddress) continue; // creator holding edge already drawn
      addNode({
        id: `wallet:${owner.owner}`,
        kind: "wallet",
        label: `Holder — ${short(owner.owner)}`,
        detail: "Top holder by share of supply (census snapshot).",
        address: owner.owner,
        signature: null,
        confidence: "verified",
        confidenceReason:
          "Holder share read in the complete holder census — a snapshot, not an identity claim.",
        evidenceRefs: [],
        facts: [
          {
            label: "Share of supply",
            value:
              owner.share_of_supply_pct !== null &&
              owner.share_of_supply_pct !== undefined
                ? `${owner.share_of_supply_pct}%`
                : "not recorded",
          },
          {
            label: "Observed at",
            value: census.observed_at_utc ?? "not recorded",
          },
        ],
      });
      addEdge({
        id: `edge:holds:${owner.owner}`,
        from: `wallet:${owner.owner}`,
        to: "token",
        label: "holds",
        confidence: "verified",
        reason:
          "Holder share read in the complete holder census. Holding tokens does not establish any relationship with the creator or other holders.",
        detail:
          owner.share_of_supply_pct !== null &&
          owner.share_of_supply_pct !== undefined
            ? `${owner.share_of_supply_pct}% of supply`
            : null,
        evidenceRefs: [],
        evidenceTx: null,
        evidenceAccount: owner.owner,
      });
    }
    if (holderCandidates.length > topHolders.length) {
      unresolved.push({
        kind: "pool",
        subject: `${holderCandidates.length - topHolders.length} more top holders not drawn`,
        reason: `The map shows the top ${TOP_HOLDER_COUNT} non-vault holders; the full distribution is in the holder census section of the report.`,
      });
    }
  }

  // ---- Activity nodes ----
  const marketRow =
    measured.size > 0
      ? (report.market ?? []).find((row) =>
          [...measured.keys()].includes(row.pool),
        ) ?? null
      : null;
  if (marketRow !== null) {
    const volumeComplete = marketRow.volume_complete === true;
    addNode({
      id: "activity:market",
      kind: "activity",
      label: "First-24h trading",
      detail: volumeComplete
        ? "Complete first-24-hours window on the measured pool."
        : "Partial first-24-hours window — lower bound (page cap reached).",
      address: null,
      signature: null,
      confidence: volumeComplete ? "verified" : "inferred",
      confidenceReason: volumeComplete
        ? "Volume window complete: every trade page in the window was read."
        : "Volume is a lower bound — the page cap was reached, so later trades in the window were not read.",
      evidenceRefs: [],
      facts: [
        {
          label: "Volume",
          value: marketRow.volume_usd ?? "not recorded",
        },
        {
          label: "Trades",
          value:
            marketRow.trade_count !== null &&
            marketRow.trade_count !== undefined
              ? String(marketRow.trade_count)
              : "not recorded",
        },
        {
          label: "Window",
          value: `${marketRow.from_iso} → ${marketRow.to_iso}`,
        },
      ],
    });
    const measuredPoolId = `pool:${marketRow.pool}`;
    if (nodeIds.has(measuredPoolId)) {
      addEdge({
        id: "edge:market",
        from: measuredPoolId,
        to: "activity:market",
        label: "traded in its first 24 hours",
        confidence: volumeComplete ? "verified" : "inferred",
        reason: volumeComplete
          ? "First-24h volume read complete for this pool."
          : "First-24h volume is a partial read — a lower bound, not the full window.",
        detail:
          marketRow.trade_count !== null &&
          marketRow.trade_count !== undefined
            ? `${marketRow.trade_count.toLocaleString("en-US")} trades`
            : null,
        evidenceRefs: [],
        evidenceTx: null,
        evidenceAccount: marketRow.pool,
      });
    }
  }

  if (
    trace !== null &&
    (trace.status === "complete" || trace.status === "incomplete") &&
    transferActivityTransfers > 0
  ) {
    addNode({
      id: "activity:transfers",
      kind: "activity",
      label: `Observed transfers (${transferActivityTransfers})`,
      detail:
        "Direct token transfers observed for the traced wallets. Observed transfers only — they do not establish relationships.",
      address: null,
      signature: null,
      confidence: "verified",
      confidenceReason:
        "Transfers decoded from on-chain instructions in the walked signature window.",
      evidenceRefs: [],
      facts: [
        {
          label: "Transfers observed",
          value: String(transferActivityTransfers),
        },
        {
          label: "Wallets traced",
          value: String(trace.wallets_traced ?? tracedWallets.size),
        },
        {
          label: "Counterparties",
          value: String(transferActivityCounterparties),
        },
      ],
    });
    for (const wallet of tracedWallets) {
      const walletId = `wallet:${wallet}`;
      if (nodeIds.has(walletId)) {
        addEdge({
          id: `edge:trace-activity:${wallet}`,
          from: walletId,
          to: "activity:transfers",
          label: "transfers observed in trace",
          confidence: "verified",
          reason: "The wallet's direct token transfers were walked in the trace window.",
          detail: null,
          evidenceRefs: [],
          evidenceTx: null,
          evidenceAccount: wallet,
        });
      }
    }
  }

  const executability = report.executability ?? null;
  if (executability !== null && executability.status !== "unknown") {
    const routePool = executability.pool;
    addNode({
      id: "activity:exit",
      kind: "activity",
      label: "Exit quotes",
      detail: `${executability.tiers.length} exit tier${executability.tiers.length === 1 ? "" : "s"} quoted (Jupiter quote only — no swap executed).`,
      address: null,
      signature: null,
      confidence: "verified",
      confidenceReason: "Exit tiers quoted live at the recorded time; the quote is observed, not a realised sale.",
      evidenceRefs: executability.evidence_refs ?? [],
      facts: [
        {
          label: "Status",
          value: executability.status,
        },
        {
          label: "Quoted tiers",
          value: String(executability.tiers.length),
        },
      ],
    });
    if (routePool !== null && nodeIds.has(`pool:${routePool}`)) {
      addEdge({
        id: "edge:exit",
        from: `pool:${routePool}`,
        to: "activity:exit",
        label: "exit quoted through",
        confidence: "verified",
        reason: "The quoted exit route runs through this pool.",
        detail: null,
        evidenceRefs: executability.evidence_refs ?? [],
        evidenceTx: null,
        evidenceAccount: routePool,
      });
    }
  } else if (executability !== null) {
    unresolved.push({
      kind: "exit",
      subject: "Exit simulation",
      reason: `No exit tier quoted${executability.reason ? ` — ${executability.reason}` : ""}.`,
    });
  }

  // ---- Originality: earliest among candidates checked ----
  const originality = report.originality ?? null;
  const candidateDiscovery = report.candidate_discovery ?? null;
  if (originality !== null) {
    const candidateCount =
      originality.candidate_count ?? candidateDiscovery?.candidate_count ?? null;
    const searchIncomplete =
      candidateDiscovery !== null &&
      candidateDiscovery.error !== null &&
      candidateDiscovery.error !== undefined;
    const engineFindingUnknown = (report.findings ?? []).some(
      (finding) =>
        finding.label === "UNKNOWN" &&
        finding.subject !== null &&
        finding.subject.includes("original"),
    );
    addNode({
      id: "activity:originality",
      kind: "activity",
      label: "Originality check",
      detail:
        candidateCount !== null
          ? `${candidateCount} same-name / same-symbol candidates checked.`
          : "Same-name / same-symbol candidates checked.",
      address: null,
      signature: null,
      confidence: "inferred",
      confidenceReason:
        "Earliest among the candidates checked — an inference over the checked set, not a proof that no earlier mint exists.",
      evidenceRefs: [],
      facts: [
        {
          label: "Earliest mint",
          value: originality.earliest_mint ?? "not recorded",
        },
        {
          label: "Candidates checked",
          value: candidateCount !== null ? String(candidateCount) : "not recorded",
        },
      ],
    });
    addEdge({
      id: "edge:originality",
      from: "token",
      to: "activity:originality",
      label:
        originality.is_earliest === true
          ? "earliest mint among candidates checked"
          : "originality checked",
      confidence: "inferred",
      reason:
        "The engine reports this mint as the earliest among the candidates it checked." +
        (searchIncomplete
          ? " The candidate search hit its page cap, so the set is incomplete and no earlier-mint claim can be made from it."
          : "") +
        (engineFindingUnknown
          ? " The engine's own finding on whether this mint is the original or a copycat is UNKNOWN."
          : ""),
      detail:
        candidateCount !== null ? `${candidateCount} candidates checked` : null,
      evidenceRefs: [],
      evidenceTx: null,
      evidenceAccount: null,
    });
    if (searchIncomplete) {
      unresolved.push({
        kind: "originality",
        subject: "Whether an earlier mint exists",
        reason: candidateDiscovery?.error ?? "Candidate search incomplete.",
      });
    }
  }

  // ---- Always-unresolved: liquidity-provider identities ----
  unresolved.push({
    kind: "liquidity-providers",
    subject: "Liquidity-provider identities",
    reason:
      "This report contains no liquidity-provider identity data, so no provider is named or implied anywhere on the map.",
  });

  return {
    token: {
      name: report.identity.name,
      symbol: report.identity.symbol,
      mint: report.identity.mint,
      confidence: report.identity.confidence ?? null,
    },
    nodes,
    edges,
    unresolved,
    timeline: deriveReportTimeline(report),
    riskFacts: report.risk_facts ?? [],
    disagreements: report.disagreements ?? [],
  };
}

/* ------------------------------------------------------------------ */
/* Hub-and-spoke grouping (map redesign, Dec 2026).                  */
/*                                                                     */
/* The founder rejected the five-column dense grid (PR #22) as      */
/* "aesthetically nonsense": the map must read as the mockup's       */
/* hub-and-spoke — the token at the centre, four grouped nodes      */
/* around it, one glance. This is a grouping of the derivation      */
/* above, not a second derivation: every group, item, figure and    */
/* status below is built from `RelationshipGraphData` (the same     */
/* served report JSON the L1 conclusion block renders from) plus    */
/* the served R1 conclusion object. No node, edge, label, figure,  */
/* confidence or reason changes; nothing is invented.               */
/*                                                                     */
/* The four groups cover the seven 6B items between them:           */
/*  (1) the token — the centre, with the served conclusion and      */
/*      the identity/provenance line; (2) discovered pools — the    */
/*      DEX Pools group, venues inside it as each pool's venue;    */
/*      (3) liquidity relationships — the Liquidity Evidence       */
/*      group: measured-pool vaults, boundary liquidity, the §10    */
/*      lock fact, LP events, and the explicit statement that no    */
/*      LP identities exist (the mockup's "Liquidity Providers"    */
/*      label is never used — no LP identity data exists);         */
/*      (4) market activity — first-24h trading, observed          */
/*      transfers, exit quotes; (5) identity and provenance — the  */
/*      creator and the creation-transaction signer, visible on    */
/*      the centre (provenance line) and as the Wallet              */
/*      Relationships group's first items, never only inside an    */
/*      expansion; (6/7) verified vs unresolved per part — each    */
/*      group's status dot + word + scope summary in the collapsed */
/*      hub, so the scope (how much was investigated, how much is  */
/*      settled) reads without expanding anything.                 */
/*                                                                     */
/* Statuses are the mockup's three — verified (green), partial     */
/* (amber), unknown (grey) — each always paired with its word,    */
/* never colour alone. The rules are deterministic and written     */
/* on the evidence, not on a feeling:                               */
/*  - pools: verified only when every discovered pool was          */
/*    measured; partial when at least one was measured and some    */
/*    were not; unknown when nothing was measured.                 */
/*  - liquidity: verified only when a boundary was measured AND    */
/*    the §10 lock fact classifies the lock as determined          */
/*    (unreachable today — no lock check runs — so the rule stays  */
/*    honest rather than reachable); partial when a boundary was   */
/*    measured but the lock is not determined; unknown when        */
/*    nothing was measured.                                        */
/*  - market: the first-24h market node's own confidence —         */
/*    verified when the window is complete, partial when it is a   */
/*    lower bound; unknown when there is no market activity.       */
/*  - wallets: verified only when the creator is established AND   */
/*    the census read top holders AND no transfer counterparty     */
/*    went unestablished; partial when at least one wallet is      */
/*    established but not all of that holds; unknown when no       */
/*    wallet relationship was established at all.                  */
/*                                                                     */
/* The lock status comes from the §10 risk fact, the same fact     */
/* the R1 conclusion's lean consults — so the map cannot           */
/* contradict the served conclusion: on 7d9b7560 the lock record   */
/* determines no pool (`liquidity_lock: null`), the §10 fact is    */
/* UNKNOWN and the served conclusion still lists the lock as      */
/* unresolved; the R4 serve-time correction (PR #23) re-derives   */
/* only conclusions whose stored lock record determines a pool,   */
/* and on those records the §10 fact is the determined one, so    */
/* the map follows it. The centre carries the served conclusion's  */
/* assessment and confidence level — the direction statement      */
/* itself is NOT repeated here; it lives in the L1 conclusion     */
/* block above the map (one fact, one place).                      */
/*                                                                     */
/* Originality (activity:originality) is an identity question,    */
/* not market activity: it lives on the token centre, as the       */
/* token panel's item. Venues live inside the DEX Pools expansion */
/* as each pool's venue, never as a separate column.               */
/* ------------------------------------------------------------------ */

export type HubStatus = "verified" | "partial" | "unknown";
export type HubGroupId = "pools" | "liquidity" | "market" | "wallets";

/** One row of a hub group's expansion. `nodeId` selects the
 *  graph node (detail panel, evidence links) — null for fact
 *  rows (lock status, LP events, LP identities), which are not
 *  graph nodes and carry no address to inspect. */
export interface HubItem {
  nodeId: string | null;
  label: string;
  detail: string | null;
  confidence: RelationshipConfidence;
  /** Venue for pool items (the pool's venue, inside the DEX
   *  Pools expansion). Null for non-pool items. */
  venue: string | null;
  facts: { label: string; value: string }[];
  memberAddresses?: string[];
  address: string | null;
}

export interface HubGroup {
  id: HubGroupId;
  label: string;
  status: HubStatus;
  /** Why this status — the evidence rule, in plain words. */
  statusReason: string;
  /** Collapsed-hub scope line: how much was investigated and
   *  how much of it is settled, without expanding. Money figures
   *  are NOT in this string — they travel raw in the fields
   *  below and the component formats them (lib stores raw, the
   *  component formats; the existing convention). */
  summary: string;
  /** Raw money figures for the component to format into the
   *  scope line; null when the group has none. */
  boundaryUsd: string | null;
  lockWord: string | null;
  volumeUsd: string | null;
  tradeCount: number | null;
  volumeComplete: boolean | null;
  items: HubItem[];
  /** One line on what is still open in this group (null when
   *  nothing is). Reasons live in the Unresolved list below
   *  the map — this is a pointer, not a second copy. */
  openNote: string | null;
}

export interface HubToken {
  name: string | null;
  symbol: string | null;
  mint: string;
  /** Served identity confidence label (MEDIUM, HIGH, …) or
   *  "not recorded". */
  identityConfidence: string;
  /** The token node's own confidence (inferred for MEDIUM —
   *  resolver-only, never verified). */
  identityStatus: RelationshipConfidence;
  identityReason: string;
  /** Served R1 conclusion, when the served report carries
   *  one; null renders as "not served", never as a conclusion
   *  of the map's own. */
  assessment: string | null;
  confidenceLevel: string | null;
  confidenceBasis: string | null;
  poolsDiscovered: number;
  poolsMeasured: number;
  creatorAddress: string | null;
  signerAddress: string | null;
  /** Identity and provenance, visible on the centre in the
   *  collapsed hub: "Created by … · Creation signer …", or
   *  "Creator not established in this report." */
  provenanceLine: string;
  /** Originality check — an identity question, so it lives
   *  on the token, not in Market Activity. Null when the
   *  report carries no originality node. */
  originality: {
    nodeId: string;
    label: string;
    detail: string | null;
  } | null;
}

export interface HubData {
  token: HubToken;
  groups: HubGroup[];
}

/** §10 risk-fact classification → hub confidence. OBSERVED is
 *  observed, not verified — it maps to inferred, never to
 *  verified. */
function riskClassificationConfidence(
  classification: string,
): RelationshipConfidence {
  switch (classification) {
    case "VERIFIED":
      return "verified";
    case "INFERRED":
    case "OBSERVED":
      return "inferred";
    default:
      return "unresolved";
  }
}

function hubStatusFromConfidence(
  confidence: RelationshipConfidence,
): HubStatus {
  switch (confidence) {
    case "verified":
      return "verified";
    case "inferred":
      return "partial";
    case "unverified":
    case "unresolved":
      return "unknown";
  }
}

/** The recorded lock state phrase ("Locked", "Unlocked") from the
 *  lock fact's value, or null when no lock state is recorded —
 *  the fact is absent or UNKNOWN — or when the value's leading
 *  phrase is too long to be a state rather than a sentence. One
 *  signal for the hub summary, the expansion intro, the bubble
 *  and the text row, so none of them can call a recorded lock
 *  "not determined" (or an unrecorded one determined). A lock
 *  fact is OBSERVED when the check determined a pool, so
 *  "recorded" here does not mean VERIFIED. */
function lockStatePhrase(lockFact: RiskFact | null): string | null {
  if (lockFact === null || lockFact.classification === "UNKNOWN") {
    return null;
  }
  const phrase = lockFact.value
    .split(/\s+[—–-]\s+|:\s+/)[0]
    .trim();
  return phrase.length > 0 && phrase.length <= 24 ? phrase : null;
}

export function deriveHubGroups(
  data: RelationshipGraphData,
  conclusion: ReportConclusion | null | undefined,
): HubData {
  const nodeById = new Map(data.nodes.map((node) => [node.id, node]));
  // Venue per pool/group node, from the "listed on" edges —
  // the derivation's own venue attribution, not a re-read of
  // the report.
  const venueByNode = new Map<string, string>();
  for (const edge of data.edges) {
    if (edge.label !== "listed on") continue;
    const venueId = edge.to;
    if (venueId.startsWith("venue:")) {
      venueByNode.set(edge.from, venueId.slice("venue:".length));
    }
  }
  const pools = data.nodes.filter(
    (node) => node.kind === "pool" || node.kind === "pool-group",
  );
  const measuredPools = data.nodes.filter((node) => node.kind === "pool");
  const unmeasuredCount = pools
    .filter((node) => node.kind === "pool-group")
    .reduce(
      (sum, node) => sum + (node.memberAddresses?.length ?? 0),
      0,
    );
  const poolsDiscovered = measuredPools.length + unmeasuredCount;
  const poolsMeasured = measuredPools.length;

  const tokenNode = nodeById.get("token") ?? null;
  const creatorNode =
    data.nodes.find(
      (node) =>
        node.kind === "wallet" && node.label.startsWith("Creator —"),
    ) ?? null;
  const signerNode =
    data.nodes.find(
      (node) =>
        node.kind === "wallet" &&
        node.label.startsWith("Creation-transaction signer"),
    ) ?? null;
  const holderNodes = data.nodes.filter(
    (node) =>
      node.kind === "wallet" && node.label.startsWith("Holder —"),
  );
  const walletNodes = data.nodes.filter((node) => node.kind === "wallet");
  const originalityNode =
    data.nodes.find((node) => node.id === "activity:originality") ?? null;
  const marketNode =
    data.nodes.find((node) => node.id === "activity:market") ?? null;
  const vaultNodes = data.nodes.filter((node) => node.kind === "vault");
  const lockFact =
    (data.riskFacts ?? []).find(
      (fact) => fact.subject === "Liquidity lock status",
    ) ?? null;
  const lpEventsFact =
    (data.riskFacts ?? []).find(
      (fact) => fact.subject === "LP events in (boundary, T]",
    ) ?? null;
  const lpIdentitiesUnresolved =
    data.unresolved.find(
      (item) => item.kind === "liquidity-providers",
    ) ?? null;
  const unattestedCreations = data.unresolved.filter(
    (item) => item.kind === "pool-creation",
  ).length;
  const unestablishedCounterparties = data.unresolved.some(
    (item) => item.kind === "counterparty",
  );
  const moreHolders = data.unresolved.find((item) =>
    item.subject.includes("more top holders not drawn"),
  );

  // ---- DEX Pools ----
  const poolsStatus: HubStatus =
    poolsDiscovered > 0 && unmeasuredCount === 0
      ? "verified"
      : poolsMeasured > 0
        ? "partial"
        : "unknown";
  const poolsGroup: HubGroup = {
    id: "pools",
    label: "DEX Pools",
    status: poolsStatus,
    statusReason:
      poolsStatus === "verified"
        ? "Every discovered pool was measured."
        : poolsStatus === "partial"
          ? "Some pools were measured; the rest were identified only and never measured."
          : "No pool was measured in this report.",
    summary:
      poolsDiscovered > 0
        ? `${poolsDiscovered} pool${poolsDiscovered === 1 ? "" : "s"} · ${poolsMeasured} measured · ${unmeasuredCount} unmeasured`
        : "No pools discovered",
    boundaryUsd: null,
    lockWord: null,
    volumeUsd: null,
    tradeCount: null,
    volumeComplete: null,
    items: pools.map((node) => ({
      nodeId: node.id,
      label: node.label,
      detail: node.detail,
      confidence: node.confidence,
      venue: venueByNode.get(node.id) ?? null,
      facts: node.facts,
      memberAddresses: node.memberAddresses,
      address: node.address,
    })),
    openNote:
      unmeasuredCount > 0
        ? `${unmeasuredCount} of ${poolsDiscovered} pools unmeasured${unattestedCreations > 0 ? ` · ${unattestedCreations} pool creation${unattestedCreations === 1 ? "" : "s"} unattested` : ""} — see Unresolved below.`
        : null,
  };

  // ---- Liquidity Evidence (never "Liquidity Providers": no LP
  // identity data exists in any report) ----
  const boundaryByPool = new Map<string, string>();
  for (const pool of measuredPools) {
    const fact = pool.facts.find(
      (entry) => entry.label === "Boundary liquidity",
    );
    if (fact) boundaryByPool.set(pool.id, fact.value);
  }
  const firstBoundary =
    measuredPools.length > 0
      ? (boundaryByPool.get(measuredPools[0].id) ?? null)
      : null;
  const lockWord =
    lockFact === null
      ? "not recorded"
      : lockFact.classification === "UNKNOWN"
        ? "unknown"
        : lockFact.classification === "VERIFIED"
          ? "determined"
          : "recorded";
  const liquidityStatus: HubStatus =
    poolsMeasured > 0 && lockFact?.classification === "VERIFIED"
      ? "verified"
      : poolsMeasured > 0
        ? "partial"
        : "unknown";
  const liquidityItems: HubItem[] = [];
  for (const pool of measuredPools) {
    const boundary = boundaryByPool.get(pool.id) ?? null;
    liquidityItems.push({
      nodeId: pool.id,
      label: `Boundary liquidity — ${venueByNode.get(pool.id) ?? "unknown venue"} pool`,
      detail:
        boundary !== null
          ? `Measured ${pool.facts.find((entry) => entry.label === "Classification")?.value ?? "unclassified"} at the measurement horizon — see the boundary figure below.`
          : pool.detail,
      confidence: pool.confidence,
      venue: venueByNode.get(pool.id) ?? null,
      facts: pool.facts,
      address: pool.address,
    });
  }
  for (const vault of vaultNodes) {
    liquidityItems.push({
      nodeId: vault.id,
      label: vault.label,
      detail: vault.detail,
      confidence: vault.confidence,
      venue: null,
      facts: vault.facts,
      address: vault.address,
    });
  }
  if (lpEventsFact !== null) {
    liquidityItems.push({
      nodeId: null,
      label: lpEventsFact.subject,
      detail: `${lpEventsFact.value} — ${lpEventsFact.means}`,
      confidence: riskClassificationConfidence(lpEventsFact.classification),
      venue: null,
      facts: [],
      address: null,
    });
  }
  liquidityItems.push({
    nodeId: null,
    label: "Liquidity lock status",
    detail:
      lockFact !== null
        ? `${lockFact.value} — ${lockFact.means}`
        : "Not recorded in this report — no lock check ran and no lock fact was stored.",
    confidence:
      lockFact !== null
        ? riskClassificationConfidence(lockFact.classification)
        : "unresolved",
    venue: null,
    facts: [],
    address: null,
  });
  liquidityItems.push({
    nodeId: null,
    label: "Liquidity-provider identities",
    detail:
      lpIdentitiesUnresolved !== null
        ? lpIdentitiesUnresolved.reason
        : "No liquidity-provider identity data in this report — no provider is named or implied.",
    confidence: "unresolved",
    venue: null,
    facts: [],
    address: null,
  });
  // The intro follows the record's actual lock state, on the
  // same signal as the hub summary ("lock recorded"), the bubble
  // ("Locked") and the lock row: a recorded lock fact is
  // determined wording even though only a VERIFIED classification
  // earns the group's verified status, and "not determined" is
  // said only when the fact is absent or UNKNOWN. The state
  // phrase itself is named only for a single-pool value — a
  // multi-pool value ("Locked — pool …; Unresolved — pool …")
  // must not be summarised by its first pool's state.
  const lockRecorded =
    lockFact !== null && lockFact.classification !== "UNKNOWN";
  const lockState =
    lockFact !== null &&
    lockFact.classification !== "UNKNOWN" &&
    !lockFact.value.includes("; ")
      ? lockStatePhrase(lockFact)
      : null;
  const liquidityGroup: HubGroup = {
    id: "liquidity",
    label: "Liquidity Evidence",
    status: liquidityStatus,
    statusReason:
      liquidityStatus === "verified"
        ? "Boundary liquidity was measured and the lock status is determined."
        : liquidityStatus === "partial"
          ? lockRecorded
            ? `Boundary liquidity was measured and the lock status is recorded${lockState !== null ? ` as ${lockState}` : ""}, but no provider identities exist.`
            : "Boundary liquidity was measured, but the lock status is not determined and no provider identities exist."
          : "No pool was measured, so no liquidity evidence exists.",
    summary:
      poolsMeasured > 0
        ? `${poolsMeasured} pool${poolsMeasured === 1 ? "" : "s"} measured · lock ${lockWord}`
        : "No pool measured",
    boundaryUsd: firstBoundary,
    lockWord,
    volumeUsd: null,
    tradeCount: null,
    volumeComplete: null,
    items: liquidityItems,
    openNote: null,
  };

  // ---- Market Activity ----
  const activityNodes = data.nodes.filter(
    (node) =>
      node.kind === "activity" && node.id !== "activity:originality",
  );
  const confidenceRank: Record<RelationshipConfidence, number> = {
    verified: 3,
    inferred: 2,
    unverified: 1,
    unresolved: 0,
  };
  const marketStatus: HubStatus =
    marketNode !== null
      ? hubStatusFromConfidence(marketNode.confidence)
      : activityNodes.length > 0
        ? hubStatusFromConfidence(
            activityNodes.reduce((weakest, node) =>
              confidenceRank[node.confidence] <=
              confidenceRank[weakest.confidence]
                ? node
                : weakest,
            ).confidence,
          )
        : "unknown";
  let marketSummary = "No market activity recorded";
  let marketVolumeUsd: string | null = null;
  let marketTradeCount: number | null = null;
  let marketVolumeComplete: boolean | null = null;
  if (marketNode !== null) {
    const volume = marketNode.facts.find(
      (entry) => entry.label === "Volume",
    )?.value;
    const trades = marketNode.facts.find(
      (entry) => entry.label === "Trades",
    )?.value;
    marketVolumeUsd = volume ?? null;
    marketTradeCount =
      trades !== undefined && !Number.isNaN(Number(trades))
        ? Number(trades)
        : null;
    marketVolumeComplete = marketNode.confidence === "verified";
    marketSummary =
      marketNode.confidence === "verified"
        ? "First-24h trading · complete"
        : "First-24h trading · partial lower bound";
  }
  const marketGroup: HubGroup = {
    id: "market",
    label: "Market Activity",
    status: marketStatus,
    statusReason:
      marketNode === null && activityNodes.length > 0
        ? "No first-24h trading row was recorded in this report; the activity below is what was recorded."
        : marketStatus === "verified"
          ? "First-24h trading was read complete."
          : marketStatus === "partial"
            ? "First-24h trading was read only in part — a lower bound, not the full window."
            : "No market activity was recorded in this report.",
    summary: marketSummary,
    boundaryUsd: null,
    lockWord: null,
    volumeUsd: marketVolumeUsd,
    tradeCount: marketTradeCount,
    volumeComplete: marketVolumeComplete,
    items: activityNodes.map((node) => ({
      nodeId: node.id,
      label: node.label,
      detail: node.detail,
      confidence: node.confidence,
      venue: null,
      facts: node.facts,
      address: node.address,
    })),
    openNote:
      marketNode !== null && marketNode.confidence !== "verified"
        ? (marketNode.detail ?? "First-24h volume is a partial read.")
        : null,
  };

  // ---- Wallet Relationships ----
  const walletsStatus: HubStatus =
    walletNodes.length === 0
      ? "unknown"
      : creatorNode !== null &&
          holderNodes.length > 0 &&
          !unestablishedCounterparties
        ? "verified"
        : "partial";
  const walletSummaryParts: string[] = [];
  if (creatorNode !== null && signerNode !== null) {
    walletSummaryParts.push("Creator + signer established");
  } else if (creatorNode !== null) {
    walletSummaryParts.push("Creator established");
  } else if (signerNode !== null) {
    walletSummaryParts.push("Creation signer established");
  }
  if (holderNodes.length > 0) {
    walletSummaryParts.push(
      `${holderNodes.length} top holder${holderNodes.length === 1 ? "" : "s"}`,
    );
  }
  const walletsOpenSubjects: string[] = [];
  const creatorUnresolved = data.unresolved.find(
    (item) => item.kind === "creator",
  );
  if (creatorUnresolved) walletsOpenSubjects.push(creatorUnresolved.subject);
  if (moreHolders) walletsOpenSubjects.push(moreHolders.subject);
  const walletsGroup: HubGroup = {
    id: "wallets",
    label: "Wallet Relationships",
    status: walletsStatus,
    statusReason:
      walletsStatus === "verified"
        ? signerNode !== null
          ? "Creator and creation signer are established, and the holder census read top holders with every transfer counterparty established."
          : "Creator is established, and the holder census read top holders with every transfer counterparty established."
        : walletsStatus === "partial"
          ? "Some wallet relationships are established, but not all of them — see what is still open."
          : "No wallet relationship was established in this report.",
    summary:
      walletSummaryParts.length > 0
        ? walletSummaryParts.join(" · ")
        : "No wallets established",
    boundaryUsd: null,
    lockWord: null,
    volumeUsd: null,
    tradeCount: null,
    volumeComplete: null,
    items: walletNodes.map((node) => ({
      nodeId: node.id,
      label: node.label,
      detail: node.detail,
      confidence: node.confidence,
      venue: null,
      facts: node.facts,
      address: node.address,
    })),
    openNote:
      walletsOpenSubjects.length > 0
        ? `${walletsOpenSubjects.join(" · ")} — see Unresolved below.`
        : null,
  };

  // ---- Token (centre) ----
  const provenanceLine =
    creatorNode !== null && signerNode !== null
      ? `Created by ${short(creatorNode.address ?? "")} · Creation signer ${short(signerNode.address ?? "")}`
      : creatorNode !== null
        ? `Created by ${short(creatorNode.address ?? "")}`
        : signerNode !== null
          ? `Creation signer ${short(signerNode.address ?? "")}`
          : "Creator not established in this report";
  return {
    token: {
      name: data.token.name,
      symbol: data.token.symbol,
      mint: data.token.mint,
      identityConfidence: data.token.confidence ?? "not recorded",
      identityStatus: tokenNode?.confidence ?? "unresolved",
      identityReason:
        tokenNode?.confidenceReason ?? "Identity not established.",
      assessment: conclusion?.assessment ?? null,
      confidenceLevel: conclusion?.confidence?.level ?? null,
      confidenceBasis: conclusion?.confidence?.basis ?? null,
      poolsDiscovered,
      poolsMeasured,
      creatorAddress: creatorNode?.address ?? null,
      signerAddress: signerNode?.address ?? null,
      provenanceLine,
      originality:
        originalityNode !== null
          ? {
              nodeId: originalityNode.id,
              label: originalityNode.label,
              detail: originalityNode.detail,
            }
          : null,
    },
    groups: [poolsGroup, liquidityGroup, marketGroup, walletsGroup],
  };
}

/* ------------------------------------------------------------------ */
/* Bubble clusters (founder, 11 Dec 2026).                            */
/*                                                                     */
/* Inside each hub group's expansion, above the text rows, a       */
/* Bubblemaps-grammar cluster visual: circles clustered together,  */
/* sized by a real measured quantity where one exists, coloured    */
/* by evidence status (the hub's verified / partial / unknown),    */
/* labelled, and tappable for detail. The grammar is adapted, not  */
/* copied: no interface, score or branding is reproduced, and      */
/* there is no decentralisation score. A cluster raises a          */
/* question; it does not answer one.                               */
/*                                                                     */
/* This is a presentation of the derivation above, not a second    */
/* derivation: every bubble, figure, status and link below is      */
/* built from `RelationshipGraphData` — the same served report     */
/* JSON the hub renders from. The binding rules:                   */
/*  - Sizes come only from real measurements. An unmeasured or     */
/*    unknown bubble carries `sizeValue: null` and renders at a    */
/*    uniform size; it is never sized as if known. Bubbles are     */
/*    only scaled against bubbles of the same `sizeUnit` — a       */
/*    boundary-liquidity dollar figure is never scaled against a   */
/*    vault's share of supply.                                     */
/*  - Colour is evidence status, never same-entity grouping. No    */
/*    transfer-graph data between holders exists in any report,    */
/*    so no holder-to-holder link is drawn and no two holders      */
/*    share a colour that would imply common control. Grey means   */
/*    unmeasured, unidentified or unresolved, and the caption      */
/*    says which.                                                  */
/*  - Links exist only where a real transaction relationship is    */
/*    in evidence: creator → token creation and creation signer →  */
/*    creation transaction. Nothing else is linked.                */
/*  - No liquidity-provider bubble exists: no LP identity data     */
/*    exists in any report, so no provider is named or implied.    */
/*  - Market activity is one aggregate in the report (first-24h    */
/*    volume and trades for the measured pool). There is no        */
/*    per-pool or per-wallet breakdown to bubble, so none is       */
/*    invented; the caption states the limit.                      */
/* ------------------------------------------------------------------ */

export interface ClusterBubble {
  id: string;
  /** Short label inside / above the bubble (venue, role, fact). */
  label: string;
  /** The figure or state shown in the bubble. Money travels raw
   *  with `valueKind: "usd"` and the component formats it (the
   *  lib-stores-raw convention); null when there is no figure. */
  valueLabel: string | null;
  valueKind: "usd" | "text" | null;
  /** Full context for the tap detail: what, where, when, how. */
  detail: string;
  status: HubStatus;
  /** The real measured quantity the bubble is sized by, or null
   *  when nothing was measured — null renders uniform, never
   *  sized as if known. */
  sizeValue: number | null;
  /** Bubbles are scaled only against the same unit. */
  sizeUnit: "usd" | "share-pct" | null;
  /** Graph node this bubble selects on tap, or null for fact
   *  bubbles (lock, LP events) that are not graph nodes. */
  nodeId: string | null;
  /** Sub-cluster heading (the venue, for pool bubbles). */
  subCluster: string | null;
  /** Dashed outline: explicitly unresolved (lock, creator). */
  dashed: boolean;
  /** Rank among the same-unit sized bubbles SHOWN in this
   *  cluster (1 = largest measured figure; ties share a rank),
   *  assigned by `deriveBubbleClusters`. Null when the bubble
   *  is unsized, has no same-unit peer, or is ranked separately
   *  (the creator, whose share comes from a different snapshot
   *  than the holder census — see `rankNote`). A rank of
   *  "1 of 1" is not shown. */
  rank?: number | null;
  /** Same-unit sized peer count behind `rank` — bubbles shown
   *  only, never the full census behind them. */
  rankPeers?: number;
  /** Why there is no rank, or what the ranking does not cover
   *  (different snapshot, holders not drawn). Null when the
   *  rank label alone is complete. */
  rankNote?: string | null;
  /** True when another shown peer has the identical measured
   *  figure and shares this rank. */
  rankTied?: boolean;
  /** Claim-level confidence for the bubble's own figure/role
   *  (verified / inferred / unverified / unresolved), assigned
   *  by `deriveBubbleClusters` from the node, measurement edge
   *  or risk fact the bubble presents. Distinct from `status`:
   *  a holder's share is verified while its identity — and so
   *  its hub status — is unknown. */
  confidence?: RelationshipConfidence | null;
  /** What the confidence is ABOUT, in plain words ("Share
   *  verified in the holder census; identity unknown") — a
   *  bare confidence word next to a status pill does not say
   *  which claim it covers. Assigned by
   *  `deriveBubbleClusters`. */
  confidenceNote?: string | null;
}

export interface ClusterLink {
  from: string;
  to: string;
  label: string;
}

export interface BubbleCluster {
  groupId: HubGroupId;
  bubbles: ClusterBubble[];
  links: ClusterLink[];
  /** What the cluster shows, what sizes and colours mean, and
   *  what the data does not support — in plain words, under the
   *  visual. */
  caption: string;
}

function parseSharePct(value: string | null | undefined): number | null {
  if (!value) return null;
  const match = value.match(/([\d.]+)%/);
  if (!match) return null;
  const parsed = Number(match[1]);
  return Number.isNaN(parsed) ? null : parsed;
}

export function deriveBubbleClusters(
  data: RelationshipGraphData,
): Record<HubGroupId, BubbleCluster> {
  // The sizing rule, stated in every caption so the visual
  // never implies more than it encodes: area-proportional
  // within one unit, a marked minimum size, a neutral size
  // when there is no same-unit peer, and square bubbles for
  // anything not sized at all.
  const sizingRule =
    `Circles are sized by area in proportion to the measured figure, compared only within the same unit; ` +
    `a circle marked "min" is at the minimum visual size, so its size does not show its magnitude, and ` +
    `a lone measured circle with no same-unit peer is drawn at a neutral size that carries no comparison. ` +
    `Square bubbles are not sized — no measured figure is recorded for them.`;
  const nodeById = new Map(data.nodes.map((node) => [node.id, node]));
  const venueByNode = new Map<string, string>();
  for (const edge of data.edges) {
    if (edge.label !== "listed on") continue;
    if (edge.to.startsWith("venue:")) {
      venueByNode.set(edge.from, edge.to.slice("venue:".length));
    }
  }
  const measuredPools = data.nodes.filter((node) => node.kind === "pool");
  const poolGroups = data.nodes.filter(
    (node) => node.kind === "pool-group",
  );
  const vaultNodes = data.nodes.filter((node) => node.kind === "vault");
  const lockFact =
    (data.riskFacts ?? []).find(
      (fact) => fact.subject === "Liquidity lock status",
    ) ?? null;
  const lpEventsFact =
    (data.riskFacts ?? []).find(
      (fact) => fact.subject === "LP events in (boundary, T]",
    ) ?? null;

  // ---- DEX Pools: one bubble per discovered pool ----
  const poolBubbles: ClusterBubble[] = [];
  for (const pool of measuredPools) {
    const venue = venueByNode.get(pool.id) ?? "unknown venue";
    const boundary = pool.facts.find(
      (fact) => fact.label === "Boundary liquidity",
    )?.value;
    const classification = pool.facts.find(
      (fact) => fact.label === "Classification",
    )?.value;
    const horizon = pool.facts.find(
      (fact) => fact.label === "Horizon T",
    )?.value;
    const measurementEdge = data.edges.find(
      (edge) => edge.id === `edge:measured:${pool.address}`,
    );
    poolBubbles.push({
      id: `bubble:${pool.id}`,
      label: venue,
      valueLabel: boundary ?? null,
      valueKind: boundary ? "usd" : null,
      detail:
        `Measured pool (infrastructure, not a wallet) on ${venue}` +
        (pool.address ? ` — ${short(pool.address)}` : "") +
        `. Boundary liquidity measured${classification ? `, classified ${classification}` : ""}` +
        `${horizon && horizon !== "not recorded" ? ` at horizon T ${horizon}` : ""}. ` +
        (measurementEdge?.reason ?? pool.confidenceReason),
      status: hubStatusFromConfidence(
        measurementEdge?.confidence ?? pool.confidence,
      ),
      sizeValue:
        boundary !== undefined && !Number.isNaN(Number(boundary))
          ? Number(boundary)
          : null,
      sizeUnit: "usd",
      nodeId: pool.id,
      subCluster: venue,
      dashed: false,
    });
  }
  let unmeasuredCount = 0;
  for (const group of poolGroups) {
    const venue = venueByNode.get(group.id) ?? "unknown venue";
    const reason =
      group.facts.map((fact) => fact.value).join(" ") ||
      "No reason recorded in this report.";
    for (const address of group.memberAddresses ?? []) {
      unmeasuredCount += 1;
      poolBubbles.push({
        id: `bubble:pool:${address}`,
        label: venue,
        valueLabel: "unmeasured",
        valueKind: "text",
        detail:
          `Identified-only pool (infrastructure, not a wallet) on ${venue} — ${short(address)}. ` +
          `Found but never measured, so no liquidity figure exists for it and its bubble is a small dashed grey square, not sized. ${reason}`,
        status: "unknown",
        sizeValue: null,
        sizeUnit: null,
        nodeId: group.id,
        subCluster: venue,
        dashed: true,
      });
    }
  }
  const poolsCluster: BubbleCluster = {
    groupId: "pools",
    bubbles: poolBubbles,
    links: [],
    caption:
      poolBubbles.length === 0
        ? "No pools were discovered in this report, so there is nothing to cluster."
        : `One bubble per discovered pool, grouped by venue. ` +
          (measuredPools.length > 0 && unmeasuredCount === 0
            ? `Every discovered pool was measured and is sized by boundary liquidity; no pool is unmeasured. `
            : measuredPools.length > 0
              ? `Only the ${measuredPools.length} measured pool${measuredPools.length === 1 ? " is" : "s are"} sized, by boundary liquidity; the ${unmeasuredCount} unmeasured pool${unmeasuredCount === 1 ? " is a" : "s are"} small uniform grey dashed square${unmeasuredCount === 1 ? "" : "s"} — no figure exists for ${unmeasuredCount === 1 ? "it" : "them"}, so ${unmeasuredCount === 1 ? "it is" : "they are"} not sized as if known. `
              : `No pool was measured, so every bubble is a small uniform grey dashed square — no figure exists for any of them. `) +
          `Pools are infrastructure, not wallets. Tap a bubble for its evidence. ${sizingRule}`,
  };

  // ---- Liquidity Evidence: established facts, no providers ----
  const liquidityBubbles: ClusterBubble[] = [];
  for (const pool of measuredPools) {
    const venue = venueByNode.get(pool.id) ?? "unknown venue";
    const boundary = pool.facts.find(
      (fact) => fact.label === "Boundary liquidity",
    )?.value;
    const classification = pool.facts.find(
      (fact) => fact.label === "Classification",
    )?.value;
    const horizon = pool.facts.find(
      (fact) => fact.label === "Horizon T",
    )?.value;
    const measurementEdge = data.edges.find(
      (edge) => edge.id === `edge:measured:${pool.address}`,
    );
    liquidityBubbles.push({
      id: `bubble:boundary:${pool.address}`,
      label: "Boundary liquidity",
      valueLabel: boundary ?? null,
      valueKind: boundary ? "usd" : null,
      detail:
        `Boundary liquidity of the measured ${venue} pool` +
        `${classification ? `, classified ${classification}` : ""}` +
        `${horizon && horizon !== "not recorded" ? `, at horizon T ${horizon} (24 hours after creation)` : ""}. ` +
        (measurementEdge?.reason ?? pool.confidenceReason),
      status: hubStatusFromConfidence(
        measurementEdge?.confidence ?? pool.confidence,
      ),
      sizeValue:
        boundary !== undefined && !Number.isNaN(Number(boundary))
          ? Number(boundary)
          : null,
      sizeUnit: "usd",
      nodeId: pool.id,
      subCluster: null,
      dashed: false,
    });
  }
  for (const vault of vaultNodes) {
    const share = vault.facts.find(
      (fact) => fact.label === "Share of supply",
    )?.value;
    liquidityBubbles.push({
      id: `bubble:${vault.id}`,
      label: "Pool vault",
      valueLabel:
        share && share !== "not recorded" ? `${share} of supply` : null,
      valueKind: "text",
      detail:
        `${vault.label}. ${vault.detail ?? ""} ` +
        `The vault is pool infrastructure holding reserves — it is not a liquidity provider, and no provider identity is recorded.`,
      status: hubStatusFromConfidence(vault.confidence),
      sizeValue: parseSharePct(share),
      sizeUnit: "share-pct",
      nodeId: vault.id,
      subCluster: null,
      dashed: false,
    });
  }
  if (lpEventsFact !== null) {
    const count = lpEventsFact.value.match(/LP events:\s*(\d+)/)?.[1];
    liquidityBubbles.push({
      id: "bubble:lp-events",
      label: "LP-events walk",
      valueLabel: count !== undefined ? `${count} LP events` : lpEventsFact.value,
      valueKind: "text",
      detail: `${lpEventsFact.value} — ${lpEventsFact.means} The walk covers (boundary, T], the window the boundary measurement rests on.`,
      status: hubStatusFromConfidence(
        riskClassificationConfidence(lpEventsFact.classification),
      ),
      sizeValue: null,
      sizeUnit: null,
      nodeId: null,
      subCluster: null,
      dashed: false,
    });
  }
  const lockDetermined = lockFact?.classification === "VERIFIED";
  // A recorded lock state ("Locked — all LP tokens burned") is
  // surfaced in the bubble itself, not only on tap — the same
  // lock-state signal the hub intro and summary use.
  const lockState = lockStatePhrase(lockFact);
  liquidityBubbles.push({
    id: "bubble:lock",
    label: "Liquidity lock",
    valueLabel:
      lockFact === null
        ? "not recorded"
        : lockFact.classification === "UNKNOWN"
          ? "unknown"
          : lockState !== null
            ? lockState
            : lockDetermined
              ? "determined"
              : "recorded",
    valueKind: "text",
    detail:
      lockFact !== null
        ? `${lockFact.value} — ${lockFact.means} ${lockFact.does_not_establish}`
        : "Not recorded in this report — no lock check ran and no lock fact was stored, so whether the measured pool's LP tokens are burned or locked is unresolved.",
    status:
      lockFact !== null
        ? hubStatusFromConfidence(
            riskClassificationConfidence(lockFact.classification),
          )
        : "unknown",
    sizeValue: null,
    sizeUnit: null,
    nodeId: null,
    subCluster: null,
    dashed: lockFact === null || lockFact.classification === "UNKNOWN",
  });
  const liquidityCluster: BubbleCluster = {
    groupId: "liquidity",
    bubbles: liquidityBubbles,
    links: [],
    caption:
      `Established liquidity facts only; each figure is in its bubble, and sizes are not compared across unlike measures. ` +
      (liquidityBubbles.some((bubble) => bubble.dashed)
        ? `The dashed grey square is unresolved. `
        : ``) +
      `No bubble is a liquidity provider: this report contains no provider identity data, so no provider is named or implied. ${sizingRule}`,
  };

  // ---- Market Activity: aggregates only, no invented breakdown ----
  const activityNodes = data.nodes.filter(
    (node) =>
      node.kind === "activity" && node.id !== "activity:originality",
  );
  const marketBubbles: ClusterBubble[] = activityNodes.map((node) => {
    if (node.id === "activity:market") {
      const volume = node.facts.find(
        (fact) => fact.label === "Volume",
      )?.value;
      const trades = node.facts.find(
        (fact) => fact.label === "Trades",
      )?.value;
      const window = node.facts.find(
        (fact) => fact.label === "Window",
      )?.value;
      return {
        id: `bubble:${node.id}`,
        label: "First-24h volume",
        valueLabel: volume ?? null,
        valueKind: volume ? ("usd" as const) : null,
        detail:
          `${node.detail ?? ""} ` +
          (trades && trades !== "not recorded"
            ? `${Number(trades).toLocaleString("en-US")} trades`
            : "Trade count not recorded") +
          `${window ? `, window ${window}` : ""}, on the measured pool. ${node.confidenceReason}`,
        status: hubStatusFromConfidence(node.confidence),
        sizeValue:
          volume !== undefined && !Number.isNaN(Number(volume))
            ? Number(volume)
            : null,
        sizeUnit: "usd" as const,
        nodeId: node.id,
        subCluster: null,
        dashed: false,
      };
    }
    if (node.id === "activity:transfers") {
      const transfers = node.facts.find(
        (fact) => fact.label === "Transfers observed",
      )?.value;
      return {
        id: `bubble:${node.id}`,
        label: "Observed transfers",
        valueLabel:
          transfers && transfers !== "not recorded"
            ? `${transfers} transfers`
            : null,
        valueKind: "text" as const,
        detail: `${node.detail ?? ""} ${node.confidenceReason}`,
        status: hubStatusFromConfidence(node.confidence),
        sizeValue: null,
        sizeUnit: null,
        nodeId: node.id,
        subCluster: null,
        dashed: false,
      };
    }
    const tiers = node.facts.find(
      (fact) => fact.label === "Quoted tiers",
    )?.value;
    return {
      id: `bubble:${node.id}`,
      label: node.label,
      valueLabel:
        tiers && tiers !== "not recorded"
          ? `${tiers} tier${tiers === "1" ? "" : "s"} quoted`
          : null,
      valueKind: "text" as const,
      detail: `${node.detail ?? ""} ${node.confidenceReason}`,
      status: hubStatusFromConfidence(node.confidence),
      sizeValue: null,
      sizeUnit: null,
      nodeId: node.id,
      subCluster: null,
      dashed: false,
    };
  });
  const hasMarketNode = activityNodes.some(
    (node) => node.id === "activity:market",
  );
  const marketCluster: BubbleCluster = {
    groupId: "market",
    bubbles: marketBubbles,
    links: [],
    caption:
      marketBubbles.length === 0
        ? "No market activity was recorded in this report, so there is nothing to cluster."
        : (hasMarketNode
            ? `First-24h trading is held in this report as one aggregate for the measured pool — total volume and trade count for the window. There is no per-pool or per-wallet breakdown in the report, so no breakdown bubbles are drawn; inventing one would present a guess as a measurement. `
            : ``) +
          `Each bubble is one recorded aggregate labelled with its figure; completeness and trade count are in the tap detail and the hub summary above. Sizes are not compared across unlike measures. ${sizingRule}`,
  };

  // ---- Wallet Relationships: verified links only ----
  const tokenNode = nodeById.get("token") ?? null;
  const creatorNode =
    data.nodes.find(
      (node) =>
        node.kind === "wallet" && node.label.startsWith("Creator —"),
    ) ?? null;
  const signerNode =
    data.nodes.find(
      (node) =>
        node.kind === "wallet" &&
        node.label.startsWith("Creation-transaction signer"),
    ) ?? null;
  const holderNodes = data.nodes.filter(
    (node) =>
      node.kind === "wallet" && node.label.startsWith("Holder —"),
  );
  const otherWalletNodes = data.nodes.filter(
    (node) =>
      node.kind === "wallet" &&
      node !== creatorNode &&
      node !== signerNode &&
      !holderNodes.includes(node),
  );
  const walletBubbles: ClusterBubble[] = [];
  const walletLinks: ClusterLink[] = [];
  walletBubbles.push({
    id: "bubble:token",
    label: "Token",
    valueLabel: data.token.symbol ?? data.token.name ?? "token",
    valueKind: "text",
    detail:
      `${data.token.name ?? "This token"} — mint ${short(data.token.mint)}. ` +
      (tokenNode?.confidenceReason ?? "Identity not established."),
    status: hubStatusFromConfidence(tokenNode?.confidence ?? "unresolved"),
    sizeValue: null,
    sizeUnit: null,
    nodeId: "token",
    subCluster: null,
    dashed: false,
  });
  if (creatorNode !== null) {
    const holdingEdge = data.edges.find(
      (edge) => edge.id === `edge:creator-holding:${creatorNode.address}`,
    );
    const share = parseSharePct(holdingEdge?.detail);
    walletBubbles.push({
      id: `bubble:${creatorNode.id}`,
      label: "Creator",
      valueLabel:
        share !== null
          ? `${share}%`
          : creatorNode.address
            ? short(creatorNode.address)
            : null,
      valueKind: "text",
      detail:
        `Creator wallet ${creatorNode.address ? short(creatorNode.address) : ""}, established by the creator record. ${creatorNode.confidenceReason}` +
        (share !== null
          ? ` Holds ${share}% of supply in the largest-accounts snapshot — drawn at a neutral size, not scaled against the holder census (different snapshot).`
          : ` No holding share is recorded for this wallet, so its bubble is not sized.`),
      status: "verified",
      sizeValue: share,
      sizeUnit: share !== null ? "share-pct" : null,
      nodeId: creatorNode.id,
      subCluster: null,
      dashed: false,
    });
    if (
      data.edges.some(
        (edge) => edge.id === `edge:creator:${creatorNode.address}`,
      )
    ) {
      walletLinks.push({
        from: `bubble:${creatorNode.id}`,
        to: "bubble:token",
        label: "created",
      });
    }
  } else {
    const creatorUnresolved = data.unresolved.find(
      (item) => item.kind === "creator",
    );
    walletBubbles.push({
      id: "bubble:creator-unresolved",
      label: "Creator",
      valueLabel: "unknown",
      valueKind: "text",
      detail:
        creatorUnresolved?.reason ??
        "The creator is not established in this report, so no creator wallet is shown.",
      status: "unknown",
      sizeValue: null,
      sizeUnit: null,
      nodeId: null,
      subCluster: null,
      dashed: true,
    });
  }
  if (signerNode !== null) {
    walletBubbles.push({
      id: `bubble:${signerNode.id}`,
      label: "Creation signer",
      valueLabel: null,
      valueKind: "text",
      detail:
        `Creation-transaction signer ${signerNode.address ? short(signerNode.address) : ""}. ${signerNode.confidenceReason} ` +
        `No holding share is recorded for this wallet, so its bubble is a square, not sized.`,
      status: "verified",
      sizeValue: null,
      sizeUnit: null,
      nodeId: signerNode.id,
      subCluster: null,
      dashed: false,
    });
    if (
      data.edges.some(
        (edge) => edge.id === `edge:traced:${signerNode.address}`,
      )
    ) {
      walletLinks.push({
        from: `bubble:${signerNode.id}`,
        to: "bubble:token",
        label: "signed creation",
      });
    }
  }
  for (const holder of holderNodes) {
    const shareFact = holder.facts.find(
      (fact) => fact.label === "Share of supply",
    )?.value;
    const observed = holder.facts.find(
      (fact) => fact.label === "Observed at",
    )?.value;
    const share = parseSharePct(shareFact);
    walletBubbles.push({
      id: `bubble:${holder.id}`,
      label: "Holder",
      valueLabel:
        shareFact && shareFact !== "not recorded"
          ? shareFact
          : "share not recorded",
      valueKind: "text",
      detail:
        `Top holder ${holder.address ? short(holder.address) : ""} by share of supply in the holder census` +
        `${observed && observed !== "not recorded" ? ` at ${observed}` : ""}. ` +
        `The share is measured; the identity behind the wallet is not established, so the bubble is grey. Holding tokens does not establish any relationship with the creator or other holders.`,
      status: "unknown",
      sizeValue: share,
      sizeUnit: share !== null ? "share-pct" : null,
      nodeId: holder.id,
      subCluster: null,
      dashed: false,
    });
  }
  for (const wallet of otherWalletNodes) {
    walletBubbles.push({
      id: `bubble:${wallet.id}`,
      label: wallet.label.split(" — ")[0],
      valueLabel: wallet.address ? short(wallet.address) : null,
      valueKind: "text",
      detail:
        `${wallet.detail ?? ""} ${wallet.confidenceReason} ` +
        `No holding share is recorded for this wallet, so its bubble is a grey square — the owner was established, the identity behind it was not.`,
      status: "unknown",
      sizeValue: null,
      sizeUnit: null,
      nodeId: wallet.id,
      subCluster: null,
      dashed: false,
    });
  }
  const moreHolders = data.unresolved.find((item) =>
    item.subject.includes("more top holders not drawn"),
  );
  const walletsCluster: BubbleCluster = {
    groupId: "wallets",
    bubbles: walletBubbles,
    links: walletLinks,
    caption:
      (walletLinks.length > 0
        ? `Links show only relationships Tailproof verified — the creator created the token, and the creation signer signed its creation transaction. `
        : `No verified wallet relationship exists in this report, so no link is drawn. `) +
      (holderNodes.length > 0
        ? `Holder-to-holder transfers were not investigated, so no holder is linked to another and no colour groups holders together: grey holders are unidentified, sized only by their measured share of supply` +
          `${moreHolders ? `, and only the top holders are drawn (${moreHolders.subject.toLowerCase()})` : ``}. ` +
          `Ranks cover only the holder bubbles shown. ` +
          (creatorNode !== null &&
          walletBubbles.some(
            (bubble) => bubble.label === "Creator" && bubble.sizeValue !== null,
          )
            ? `The creator's share is from the largest-accounts snapshot and the holders' shares are from the holder census — different snapshots — so the creator is not ranked against the holders and its bubble is drawn at a neutral size, not scaled against them. `
            : ``)
        : `Holder-to-holder transfers were not investigated, and no holder bubbles are drawn in this report. `) +
      `A cluster raises a question; it does not establish common control. ${sizingRule}`,
  };

  // Interactive metadata (rank + claim-level confidence),
  // derived here so the component never recomputes a figure:
  // rank only among same-unit sized peers; confidence from the
  // node / measurement edge / risk fact each bubble presents.
  function withBubbleMeta(cluster: BubbleCluster): BubbleCluster {
    // The creator's share is read from the largest-accounts
    // snapshot; holder shares are read from the holder census.
    // Ranking them together would compare across snapshots, so
    // the creator is excluded from the holder ranking and the
    // exclusion is disclosed on the bubble itself.
    const isCreator = (bubble: ClusterBubble) =>
      cluster.groupId === "wallets" && bubble.label === "Creator";
    const sizedByUnit = new Map<string, ClusterBubble[]>();
    for (const bubble of cluster.bubbles) {
      if (bubble.sizeValue === null || bubble.sizeUnit === null) continue;
      if (isCreator(bubble)) continue;
      const peers = sizedByUnit.get(bubble.sizeUnit) ?? [];
      peers.push(bubble);
      sizedByUnit.set(bubble.sizeUnit, peers);
    }
    const rankById = new Map<
      string,
      { rank: number; peers: number; tied: boolean }
    >();
    for (const peers of sizedByUnit.values()) {
      if (peers.length < 2) continue;
      // Competition ranking: equal measured figures share a
      // rank (1, 2, 2, 4) — never an arbitrary order.
      for (const bubble of peers) {
        const value = bubble.sizeValue ?? 0;
        const rank =
          1 + peers.filter((peer) => (peer.sizeValue ?? 0) > value).length;
        const tied = peers.some(
          (peer) => peer.id !== bubble.id && peer.sizeValue === value,
        );
        rankById.set(bubble.id, { rank, peers: peers.length, tied });
      }
    }
    function rankNoteFor(bubble: ClusterBubble): string | null {
      if (isCreator(bubble) && bubble.sizeValue !== null) {
        const holdersShown = cluster.bubbles.some(
          (peer) => peer.label === "Holder" && peer.sizeValue !== null,
        );
        return holdersShown
          ? "Not ranked against the holder bubbles: this share is from the largest-accounts snapshot, theirs from the holder census — different snapshots."
          : "Not ranked: no holder bubble with a measured share is shown to rank against.";
      }
      if (bubble.label === "Holder" && rankById.has(bubble.id)) {
        return (
          "Ranking covers only the holder bubbles shown, from the holder census snapshot" +
          (moreHolders
            ? ` — ${moreHolders.subject.toLowerCase()}, and they are not in this ranking.`
            : ".")
        );
      }
      if (rankById.has(bubble.id)) {
        return "Ranking covers only the bubbles shown in this cluster.";
      }
      return null;
    }
    function confidenceFor(
      bubble: ClusterBubble,
    ): RelationshipConfidence | null {
      if (bubble.id === "bubble:lock") {
        return lockFact !== null
          ? riskClassificationConfidence(lockFact.classification)
          : "unresolved";
      }
      if (bubble.id === "bubble:lp-events") {
        return lpEventsFact !== null
          ? riskClassificationConfidence(lpEventsFact.classification)
          : null;
      }
      if (bubble.id === "bubble:creator-unresolved") return "unresolved";
      // A measured pool / boundary bubble presents the
      // measurement, so it carries the measurement edge's
      // confidence, not the pool node's attestation confidence.
      if (bubble.nodeId !== null && bubble.nodeId.startsWith("pool:")) {
        const address = bubble.nodeId.slice("pool:".length);
        const edge = data.edges.find(
          (candidate) => candidate.id === `edge:measured:${address}`,
        );
        if (edge) return edge.confidence;
      }
      if (bubble.id.startsWith("bubble:pool:")) return "unverified";
      if (bubble.nodeId !== null) {
        return nodeById.get(bubble.nodeId)?.confidence ?? null;
      }
      return null;
    }
    // What the confidence word is about. A holder bubble reads
    // "Unknown" (identity) beside a verified share; without
    // the subject the two words contradict each other.
    function confidenceNoteFor(bubble: ClusterBubble): string | null {
      const confidence = confidenceFor(bubble);
      if (confidence === null) return null;
      if (bubble.label === "Holder") {
        return "Share verified in the holder census; identity unknown.";
      }
      if (bubble.id === "bubble:token") {
        return `Token identity: ${confidence}.`;
      }
      if (bubble.id === "bubble:lock") {
        return lockFact !== null
          ? `Lock state: ${confidence}.`
          : "Lock state unresolved — no lock check is recorded in this report.";
      }
      if (bubble.id === "bubble:creator-unresolved") {
        return "Creator identity unresolved.";
      }
      if (isCreator(bubble)) {
        return bubble.sizeValue !== null
          ? "Creator identity verified; holding share verified in the largest-accounts snapshot."
          : "Creator identity verified; no holding share is recorded.";
      }
      if (bubble.label === "Creation signer") {
        return "Signer identity verified; no holding share is recorded.";
      }
      if (bubble.label === "Boundary liquidity") {
        return `Boundary liquidity measurement: ${confidence}.`;
      }
      if (bubble.label === "Pool vault") {
        return `Vault role and share of supply: ${confidence} (largest-accounts read).`;
      }
      if (bubble.id === "bubble:lp-events") {
        return `LP-events walk: ${confidence}.`;
      }
      // Measured pools share the "bubble:pool:" id prefix
      // with identified-only pools, so the measured check
      // must come first and the unmeasured note is gated on
      // having no measured figure at all.
      if (cluster.groupId === "pools" && bubble.sizeValue !== null) {
        return `Boundary liquidity measurement: ${confidence}.`;
      }
      if (bubble.id.startsWith("bubble:pool:") && bubble.sizeValue === null) {
        return "Pool identified only; its liquidity is unmeasured, so no figure is verified.";
      }
      if (cluster.groupId === "pools") {
        return `Boundary liquidity measurement: ${confidence}.`;
      }
      if (bubble.label === "First-24h volume") {
        return `First-24h volume aggregate: ${confidence} (completeness is in the detail above).`;
      }
      return `${bubble.label}: ${confidence}.`;
    }
    return {
      ...cluster,
      bubbles: cluster.bubbles.map((bubble) => ({
        ...bubble,
        rank: rankById.get(bubble.id)?.rank ?? null,
        rankPeers: rankById.get(bubble.id)?.peers ?? 0,
        rankTied: rankById.get(bubble.id)?.tied ?? false,
        rankNote: rankNoteFor(bubble),
        confidence: confidenceFor(bubble),
        confidenceNote: confidenceNoteFor(bubble),
      })),
    };
  }
  return {
    pools: withBubbleMeta(poolsCluster),
    liquidity: withBubbleMeta(liquidityCluster),
    market: withBubbleMeta(marketCluster),
    wallets: withBubbleMeta(walletsCluster),
  };
}

/* ------------------------------------------------------------------ */
/* Interactive bubble map (founder, 11 Dec 2026 — upgrade).          */
/*                                                                     */
/* Pure presentation logic for the clickable cluster stage:        */
/* diameter scaling, organic packing, selection emphasis and the   */
/* detail-panel derivation. No new data: every figure, rank,       */
/* status and connection below comes from the cluster derivation   */
/* above, which comes from the served report. Selection never      */
/* creates a relationship — `connected` means a link already in    */
/* `cluster.links` (verified creator/signer → token only); venue   */
/* peers are `highlighted`, never `connected`, because sharing a   */
/* venue is a listing attribute, not a relationship.               */
/* ------------------------------------------------------------------ */

/** Sizing constants (unscaled px; the layout scales them to
 *  the stage). The rule, stated in every caption: a sized
 *  circle's AREA is proportional to its measured figure,
 *  compared only against same-unit peers in the same cluster
 *  (diameter = MAX x sqrt(value / max)). Two disclosed
 *  exceptions keep the visual honest instead of merely
 *  pretty:
 *   - Minimum visual size: a figure so small its true area
 *     would vanish (or a measured zero) renders at
 *     BUBBLE_MIN_DIAMETER_PX and is marked "min" in the
 *     bubble and in its detail — its size does not show its
 *     magnitude.
 *   - Lone peer: a measured bubble with no same-unit peer in
 *     its cluster (the boundary dollar figure beside a vault
 *     share; first-24h volume beside transfer counts) renders
 *     at the neutral BUBBLE_NEUTRAL_DIAMETER_PX — never the
 *     maximum — and its size carries no comparison.
 *  Unsized bubbles are SQUARES, a distinct form that cannot
 *  be read as a magnitude: small dashed squares for
 *  unmeasured pools, larger squares for fact/identity
 *  bubbles whose label must stay readable. An unmeasured
 *  bubble is never sized as if known. */
export const BUBBLE_MAX_DIAMETER_PX = 132;
export const BUBBLE_MIN_DIAMETER_PX = 48;
export const BUBBLE_NEUTRAL_DIAMETER_PX = 96;
export const BUBBLE_UNSIZED_FACT_PX = 88;
export const BUBBLE_UNSIZED_POOL_PX = 34;

/** The creator's share comes from the largest-accounts
 *  snapshot, holder shares from the holder census. Ranking
 *  already excludes the creator; sizing must too — scaling
 *  diameters across the snapshot boundary would draw the
 *  comparison the rank note disclaims. The creator renders
 *  at the neutral diameter (lone peer), holders scale only
 *  against holders. */
function isCreatorBubble(
  bubble: ClusterBubble,
  cluster: BubbleCluster,
): boolean {
  return cluster.groupId === "wallets" && bubble.label === "Creator";
}

function sameUnitPeers(
  bubble: ClusterBubble,
  cluster: BubbleCluster,
): ClusterBubble[] {
  if (isCreatorBubble(bubble, cluster)) return [bubble];
  return cluster.bubbles.filter(
    (peer) =>
      peer.sizeUnit === bubble.sizeUnit &&
      peer.sizeValue !== null &&
      !isCreatorBubble(peer, cluster),
  );
}

/** True when the bubble's true area-proportional diameter
 *  falls below the disclosed minimum visual size (including
 *  a measured zero among positive peers). Such bubbles are
 *  marked "min"; their size does not show magnitude. */
export function bubbleAtMinimumSize(
  bubble: ClusterBubble,
  cluster: BubbleCluster,
): boolean {
  if (bubble.sizeValue === null || bubble.sizeUnit === null) return false;
  const peers = sameUnitPeers(bubble, cluster);
  if (peers.length < 2) return false;
  const max = Math.max(...peers.map((peer) => peer.sizeValue ?? 0));
  if (max <= 0) return true;
  return (
    BUBBLE_MAX_DIAMETER_PX * Math.sqrt(Math.max(bubble.sizeValue, 0) / max) <
    BUBBLE_MIN_DIAMETER_PX
  );
}

/** Diameter in px for one bubble, per the sizing rule above. */
export function bubbleDiameterPx(
  bubble: ClusterBubble,
  cluster: BubbleCluster,
): number {
  if (bubble.sizeValue === null || bubble.sizeUnit === null) {
    return cluster.groupId === "pools"
      ? BUBBLE_UNSIZED_POOL_PX
      : BUBBLE_UNSIZED_FACT_PX;
  }
  const peers = sameUnitPeers(bubble, cluster);
  if (peers.length < 2) return BUBBLE_NEUTRAL_DIAMETER_PX;
  const max = Math.max(...peers.map((peer) => peer.sizeValue ?? 0));
  if (max <= 0) return BUBBLE_MIN_DIAMETER_PX;
  const proportional =
    BUBBLE_MAX_DIAMETER_PX *
    Math.sqrt(Math.max(bubble.sizeValue, 0) / max);
  return Math.round(Math.max(BUBBLE_MIN_DIAMETER_PX, proportional));
}

/** Short in-bubble text. Full label and figure live in the
 *  detail panel and the accessible name; inside the bubble
 *  only short words that fit without breaking mid-word.
 *  `displayValue` is the formatted figure (the component
 *  formats money). A minimum-size bubble shows "min" instead
 *  of a figure that would not fit — the marking the caption
 *  promises. */
export function bubbleInnerText(
  bubble: ClusterBubble,
  cluster: BubbleCluster,
  diameter: number,
  displayValue: string | null,
): { primary: string | null; secondary: string | null } {
  if (bubbleAtMinimumSize(bubble, cluster)) {
    return { primary: "min", secondary: null };
  }
  if (diameter < 40) {
    // Unmeasured pool squares: a visible "?" (the accessible
    // name and detail say "unmeasured" in full).
    return bubble.sizeValue === null && cluster.groupId === "pools"
      ? { primary: "?", secondary: null }
      : { primary: null, secondary: null };
  }
  const value = displayValue;
  switch (bubble.label) {
    case "Boundary liquidity":
      return { primary: value, secondary: diameter >= 64 ? "Boundary" : null };
    case "Pool vault":
      return {
        primary: value?.replace(/ of supply$/, "") ?? "Vault",
        secondary: diameter >= 64 ? "Pool vault" : null,
      };
    case "Liquidity lock":
      return {
        primary: "Lock",
        secondary:
          value === "not recorded" ? "no record" : (value ?? "unknown"),
      };
    case "LP-events walk": {
      const count = value?.match(/^(\d+) LP events$/)?.[1];
      return count !== undefined
        ? { primary: count, secondary: "LP events" }
        : { primary: "LP walk", secondary: null };
    }
    case "Creator":
      return value === "unknown"
        ? { primary: "Creator", secondary: "unknown" }
        : { primary: value ?? "Creator", secondary: value ? "Creator" : null };
    case "Creation signer":
      return { primary: "Signer", secondary: "creation" };
    case "Holder":
      return {
        primary: value ?? "Holder",
        secondary: value && diameter >= 64 ? "Holder" : null,
      };
    case "Token":
      return { primary: value ?? "Token", secondary: "Token" };
    case "First-24h volume":
      return { primary: value, secondary: diameter >= 64 ? "24h volume" : null };
    case "Observed transfers": {
      const count = value?.match(/^(\d+) transfers$/)?.[1];
      return count !== undefined
        ? { primary: count, secondary: "transfers" }
        : { primary: "Transfers", secondary: null };
    }
    default: {
      const tiers = value?.match(/^(\d+) tiers? quoted$/)?.[1];
      if (tiers !== undefined) {
        return { primary: `${tiers} tier${tiers === "1" ? "" : "s"}`, secondary: "quoted" };
      }
      if (cluster.groupId === "pools" && bubble.sizeValue !== null) {
        // Measured pool: the figure; the venue is on its chip
        // above the stage (venue names break mid-word inside
        // a circle) and in the detail.
        return { primary: value, secondary: diameter >= 72 ? "measured" : null };
      }
      const shortLabel = bubble.label.split(" — ")[0];
      return {
        primary: value ?? shortLabel,
        secondary: value && diameter >= 72 ? shortLabel : null,
      };
    }
  }
}

/** Empty-selection hint under the stage, derived from what
 *  the cluster actually holds — an all-unmeasured pools
 *  cluster must not describe a large measured bubble that
 *  does not exist. */
export function bubbleClusterHint(cluster: BubbleCluster): string {
  if (cluster.groupId === "pools") {
    const measured = cluster.bubbles.filter(
      (bubble) => bubble.sizeValue !== null,
    ).length;
    const unmeasured = cluster.bubbles.length - measured;
    if (measured === 0) {
      return "No pool was measured: every bubble is a small dashed grey square — an identified-only pool with no measured figure.";
    }
    if (unmeasured === 0) {
      return measured === 1
        ? "The circle is the one measured pool, drawn at a neutral size; every discovered pool was measured, so there are no unmeasured squares."
        : `The ${measured} circles are measured pools, sized by boundary liquidity; every discovered pool was measured, so there are no unmeasured squares.`;
    }
    if (measured === 1) {
      return `The circle is the one measured pool, drawn at a neutral size; the ${unmeasured} small dashed grey square${unmeasured === 1 ? " is an" : "s are"} identified-only pool${unmeasured === 1 ? "" : "s"} with no measured figure.`;
    }
    return `The ${measured} circles are measured pools, sized by boundary liquidity; the ${unmeasured} small dashed grey square${unmeasured === 1 ? " is an" : "s are"} identified-only pool${unmeasured === 1 ? "" : "s"} with no measured figure.`;
  }
  if (
    cluster.groupId === "wallets" &&
    cluster.bubbles.some((bubble) => bubble.label === "Holder")
  ) {
    return "Holders are sized by measured share and grey because their identities are not established; only the creator and creation signer are linked to the token.";
  }
  return "Select a bubble to see its figure, status and what the evidence does and does not establish.";
}

/** Venue chips for the pools cluster: pool count and the
 *  exact measured count, so a mixed venue never reads as
 *  simply "measured". */
export function bubbleVenueSummaries(
  cluster: BubbleCluster,
): { venue: string; count: number; measuredCount: number }[] {
  if (cluster.groupId !== "pools") return [];
  const byVenue = new Map<string, ClusterBubble[]>();
  for (const bubble of cluster.bubbles) {
    const venue = bubble.subCluster ?? bubble.label;
    const group = byVenue.get(venue) ?? [];
    group.push(bubble);
    byVenue.set(venue, group);
  }
  return [...byVenue.entries()].map(([venue, bubbles]) => ({
    venue,
    count: bubbles.length,
    measuredCount: bubbles.filter((bubble) => bubble.sizeValue !== null)
      .length,
  }));
}

/** Visible venue-chip text. The measured count is always
 *  shown in words — including zero ("none measured") — so a
 *  venue with no measured pool never reads as merely a grey
 *  dot beside a count; the precise wording is not aria-only. */
export function bubbleVenueChipLabel(summary: {
  venue: string;
  count: number;
  measuredCount: number;
}): string {
  return summary.measuredCount === 0
    ? `${summary.venue} · ${summary.count} · none measured`
    : `${summary.venue} · ${summary.count} · ${summary.measuredCount} measured`;
}

export interface BubblePlacement {
  id: string;
  /** Centre, px from the stage's top-left. */
  x: number;
  y: number;
  diameter: number;
  /** Tap-target diameter: at least 44px even when the visual
   *  bubble is smaller (unmeasured pools). Hit circles never
   *  overlap in the packing, so every target is reachable. */
  hitDiameter: number;
}

/** Deterministic organic packing: largest bubble (the token, in
 *  the wallets cluster) at the centre, each next bubble placed
 *  on the tightest spiral position that overlaps no hit circle
 *  and stays inside the stage width. No randomness, no force
 *  simulation — the same record always packs the same way, and
 *  the layout is unit-testable. Placement order keeps venue
 *  peers adjacent in the pools cluster (derivation order) so a
 *  venue highlight reads as a neighbourhood, not a scatter. */
export function layoutBubbleCluster(
  cluster: BubbleCluster,
  width: number,
): { placements: BubblePlacement[]; height: number } {
  if (cluster.bubbles.length === 0) {
    return { placements: [], height: 0 };
  }
  const stageWidth = Math.max(200, Math.floor(width));
  // The stage is ~246px wide inside the nested cards on a
  // 390px phone and ~560px on desktop; scale diameters with
  // the stage so the cluster fills either without clipping.
  // Hit targets stay >= 44px regardless (see below).
  const scale = Math.min(1, Math.max(0.78, stageWidth / 310));
  const sized = cluster.bubbles.map((bubble, index) => ({
    bubble,
    index,
    diameter: Math.round(bubbleDiameterPx(bubble, cluster) * scale),
  }));
  const order = [...sized].sort((a, b) => {
    const aToken = a.bubble.id === "bubble:token" ? 0 : 1;
    const bToken = b.bubble.id === "bubble:token" ? 0 : 1;
    if (aToken !== bToken) return aToken - bToken;
    if (cluster.groupId === "pools") {
      // Measured pool first (largest), then venue groups in
      // derivation order.
      if (b.diameter !== a.diameter) return b.diameter - a.diameter;
      return a.index - b.index;
    }
    if (b.diameter !== a.diameter) return b.diameter - a.diameter;
    return a.index - b.index;
  });

  // Squares (unsized bubbles) reach past their hit circle at
  // the corners, so packing keeps extra clearance around
  // them; otherwise a square corner can sit on a neighbour
  // circle even though the hit circles never overlap.
  const placed: (BubblePlacement & { square: boolean })[] = [];
  const gap = 3;
  const squareGap = 10;
  for (const { bubble, diameter } of order) {
    const hitDiameter = Math.max(diameter, 44);
    const hitRadius = hitDiameter / 2;
    const square = bubble.sizeValue === null || bubble.sizeUnit === null;
    if (placed.length === 0) {
      placed.push({
        id: bubble.id,
        x: stageWidth / 2,
        y: 0,
        diameter,
        hitDiameter,
        square,
      });
      continue;
    }
    let best: { x: number; y: number } | null = null;
    // Spiral search outward from the centre. At each radius
    // the non-overlapping candidate closest to the centre
    // wins, so bubbles nest into gaps instead of lining up
    // on spokes; the angular step shrinks with radius so
    // candidates stay roughly evenly spaced along each ring.
    for (let radius = 0; radius <= stageWidth && best === null; radius += 4) {
      const steps =
        radius === 0 ? 1 : Math.max(16, Math.floor((2 * Math.PI * radius) / 10));
      let bestScore = Number.POSITIVE_INFINITY;
      for (let step = 0; step < steps; step += 1) {
        const angle = (step / steps) * Math.PI * 2 + radius * 0.11;
        const x = stageWidth / 2 + radius * Math.cos(angle);
        const y = radius * Math.sin(angle) * 0.82;
        const edgeRadius = hitRadius + (square ? squareGap / 2 : 0);
        if (x - edgeRadius < 2 || x + edgeRadius > stageWidth - 2) continue;
        const overlaps = placed.some((other) => {
          const minDistance =
            (hitDiameter + other.hitDiameter) / 2 +
            gap +
            (square || other.square ? squareGap : 0);
          return Math.hypot(x - other.x, y - other.y) < minDistance;
        });
        if (overlaps) continue;
        const score = Math.hypot(x - stageWidth / 2, y);
        if (score < bestScore) {
          bestScore = score;
          best = { x, y };
        }
      }
    }
    if (best === null) {
      // Stage too narrow for the spiral (should not happen at
      // real widths): stack below everything placed so far
      // rather than overlapping a tap target.
      const lowest = Math.max(
        ...placed.map((other) => other.y + other.hitDiameter / 2),
      );
      best = { x: stageWidth / 2, y: lowest + hitRadius + gap };
    }
    placed.push({
      id: bubble.id,
      x: best.x,
      y: best.y,
      diameter,
      hitDiameter,
      square,
    });
  }

  const top = Math.min(
    ...placed.map((placement) => placement.y - placement.hitDiameter / 2),
  );
  const bottom = Math.max(
    ...placed.map((placement) => placement.y + placement.hitDiameter / 2),
  );
  const pad = 6;
  return {
    placements: placed.map((placement) => ({
      id: placement.id,
      x: placement.x,
      y: placement.y - top + pad,
      diameter: placement.diameter,
      hitDiameter: placement.hitDiameter,
    })),
    height: Math.ceil(bottom - top + pad * 2),
  };
}

export type BubbleEmphasis =
  | "selected"
  | "connected"
  | "highlighted"
  | "dimmed"
  | "normal";

/** How each bubble renders for the current selection / venue
 *  highlight. With a selection, only the bubble and its real
 *  link neighbours stay full-strength; everything else dims.
 *  A venue highlight (pools, no selection) highlights venue
 *  peers without implying they are connected. */
export function bubbleEmphasis(
  cluster: BubbleCluster,
  selectedId: string | null,
  highlightedSubCluster: string | null = null,
): Record<string, BubbleEmphasis> {
  const emphasis: Record<string, BubbleEmphasis> = {};
  if (selectedId !== null) {
    const connected = new Set<string>();
    for (const link of cluster.links) {
      if (link.from === selectedId) connected.add(link.to);
      if (link.to === selectedId) connected.add(link.from);
    }
    for (const bubble of cluster.bubbles) {
      emphasis[bubble.id] =
        bubble.id === selectedId
          ? "selected"
          : connected.has(bubble.id)
            ? "connected"
            : "dimmed";
    }
    return emphasis;
  }
  if (highlightedSubCluster !== null) {
    for (const bubble of cluster.bubbles) {
      emphasis[bubble.id] =
        bubble.subCluster === highlightedSubCluster
          ? "highlighted"
          : "dimmed";
    }
    return emphasis;
  }
  for (const bubble of cluster.bubbles) emphasis[bubble.id] = "normal";
  return emphasis;
}

export interface BubbleDetail {
  bubble: ClusterBubble;
  /** True when the bubble is sized by a real measurement. */
  measured: boolean;
  /** Header tag for an unsized bubble: "Unmeasured" only
   *  where a figure was sought and none exists (identified-
   *  only pools); "Not sized" for established facts that
   *  simply carry no magnitude (token centre, verified
   *  signer, determined lock, LP-events count). Null when
   *  the bubble is sized. */
  sizeTag: "Unmeasured" | "Not sized" | null;
  /** Plain-words sizing note: what the size means (area-
   *  proportional, minimum, or neutral), or why the bubble
   *  is a square and explicitly unmeasured/unsized. */
  sizeNote: string;
  /** True when drawn at the disclosed minimum visual size. */
  atMinimumSize: boolean;
  rank: number | null;
  rankPeers: number;
  /** "Rank 2 of 4 among the 4 holder bubbles shown" — the
   *  scope is part of the label, never implied to be the
   *  full census. Null when unranked. */
  rankLabel: string | null;
  /** Snapshot / coverage disclosure behind the rank (or its
   *  absence for the creator). */
  rankNote: string | null;
  /** What the confidence word is about. */
  confidenceNote: string | null;
  /** Real links only — never a holder-to-holder or venue-peer
   *  "connection". */
  connections: { bubbleId: string; label: string; direction: string }[];
  /** What the absence of connections means, when there are
   *  none. Null when connections exist. */
  noConnectionNote: string | null;
}

/** Detail-panel derivation for the selected bubble. Figures are
 *  the bubble's own (derived from the same record data as the
 *  text rows) — nothing is recomputed or duplicated here. */
export function bubbleDetail(
  cluster: BubbleCluster,
  selectedId: string | null,
): BubbleDetail | null {
  if (selectedId === null) return null;
  const bubble = cluster.bubbles.find(
    (candidate) => candidate.id === selectedId,
  );
  if (!bubble) return null;
  const measured = bubble.sizeValue !== null && bubble.sizeUnit !== null;
  const atMinimumSize = bubbleAtMinimumSize(bubble, cluster);
  const lonePeer = measured && sameUnitPeers(bubble, cluster).length < 2;
  let sizeNote: string;
  if (measured && atMinimumSize) {
    sizeNote =
      "At the minimum visual size (marked \u201cmin\u201d): the measured figure is so small beside the largest shown that its true area would vanish, so this size does not show its magnitude.";
  } else if (measured && lonePeer && isCreatorBubble(bubble, cluster)) {
    sizeNote =
      "Drawn at a neutral size: this share is from the largest-accounts snapshot and the holder shares are from the holder census — different snapshots — so its size carries no comparison against the holders.";
  } else if (measured && lonePeer) {
    sizeNote =
      bubble.sizeUnit === "share-pct"
        ? "Drawn at a neutral size: no other bubble in this cluster is measured in share of supply, so its size carries no comparison."
        : "Drawn at a neutral size: no other bubble in this cluster is measured in dollars, so its size carries no comparison.";
  } else if (measured) {
    sizeNote =
      bubble.sizeUnit === "share-pct"
        ? "Sized by area in proportion to its measured share of supply, compared only with the same-unit bubbles shown."
        : "Sized by area in proportion to its measured dollar figure, compared only with the same-unit bubbles shown.";
  } else if (bubble.id === "bubble:token") {
    sizeNote =
      "Not sized (square): the token is the centre of this cluster, not a holding.";
  } else if (cluster.groupId === "pools") {
    sizeNote =
      "Unmeasured: no liquidity figure exists for this pool, so it is a small dashed grey square, not sized as if known.";
  } else if (bubble.status === "unknown") {
    sizeNote =
      "Unresolved: no measured figure is recorded for this bubble, so it is drawn as a square, not sized as if known.";
  } else {
    sizeNote =
      "Not sized (square): no holding share or measured figure is recorded for this bubble.";
  }
  const rank = bubble.rank ?? null;
  const rankPeers = bubble.rankPeers ?? 0;
  const peerNoun =
    bubble.label === "Holder"
      ? "holder"
      : bubble.sizeUnit === "share-pct"
        ? "share-of-supply"
        : "dollar-figure";
  const rankLabel =
    rank !== null && rankPeers >= 2
      ? `${bubble.rankTied ? "Tied rank" : "Rank"} ${rank} of ${rankPeers} among the ${rankPeers} ${peerNoun} bubbles shown`
      : null;
  const byId = new Map(cluster.bubbles.map((entry) => [entry.id, entry]));
  const connections: BubbleDetail["connections"] = [];
  for (const link of cluster.links) {
    if (link.from === bubble.id) {
      connections.push({
        bubbleId: link.to,
        label: byId.get(link.to)?.label ?? link.to,
        direction: link.label,
      });
    } else if (link.to === bubble.id) {
      connections.push({
        bubbleId: link.from,
        label: byId.get(link.from)?.label ?? link.from,
        direction: link.label,
      });
    }
  }
  let noConnectionNote: string | null = null;
  if (connections.length === 0) {
    noConnectionNote =
      bubble.label === "Holder"
        ? "No link is drawn to any other holder: holder-to-holder transfers were not investigated, so no relationship with the creator or other holders is established."
        : cluster.groupId === "pools"
          ? "No connection to another pool is established in this report. Pools sharing a venue share a listing attribute, not a relationship; pools are infrastructure, not wallets."
          : "No connection to another bubble is established in this report.";
  }
  return {
    bubble,
    measured,
    sizeTag: measured
      ? null
      : cluster.groupId === "pools"
        ? "Unmeasured"
        : "Not sized",
    sizeNote,
    atMinimumSize,
    rank,
    rankPeers,
    rankLabel,
    rankNote: bubble.rankNote ?? null,
    confidenceNote: bubble.confidenceNote ?? null,
    connections,
    noConnectionNote,
  };
}

/** Column of a node kind in the map's five-column flow
 *  (token | pools | venues & vaults | wallets | activity).
 *  Shared by the layout below and the component. */
export function relationshipColumn(kind: RelationshipNodeKind): number {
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

/* ------------------------------------------------------------------ */
/* Map layout (readability fix, Dec 2026) — the dense-record fix.    */
/*                                                                     */
/* The original R2 layout stacked each column in derivation order    */
/* at fixed 868px width inside a horizontal-scroll container, and    */
/* truncated every label to 24 characters. On the fresh record       */
/* (26 nodes, 33 edges) that meant: the map overflowed its          */
/* container at every width (868px SVG in a 644px desktop column,   */
/* 314px on mobile), pool-group labels lost the one word that        */
/* distinguishes them (the venue name — "3 identified-only           */
/* pools…" for manifest and meteora-damm-v2 alike), and edges        */
/* crossed freely: the measured pool sits in row 0 while its venue  */
/* sits in row 5, and "holds" back-edges span the whole width from  */
/* wallets back to the token.                                        */
/*                                                                     */
/* This layout fixes the geometry, presentation only — the           */
/* derivation above is untouched, so no node, edge, label, figure    */
/* or confidence changes:                                             */
/*                                                                     */
/* - Barycentric ordering: nodes in each column are ordered by the   */
/*   mean row of their neighbours, so linked nodes sit near each     */
/*   other (a pool-group sits beside its venue; a wallet beside      */
/*   the pool it transacted with). Two deterministic sweeps,         */
/*   left-to-right then right-to-left, ties broken by derivation    */
/*   order. No force layout, no randomness, no new dependency.       */
/* - Return lanes: edges that run right-to-left (wallet → token     */
/*   "holds", pool → token "holds in its token vault") leave the     */
/*   main field entirely — they drop from the source node's bottom   */
/*   into a dedicated lane beneath the grid and rise into the        */
/*   target node's bottom, one lane per edge, so no long edge       */
/*   crosses the map. Forward edges keep the cubic path.             */
/* - Full labels: labels wrap onto as many lines as they need       */
/*   (word wrap; a single over-long word is hard-split), nodes      */
/*   grow taller to fit. Nothing is truncated — the venue name in   */
/*   a pool-group label and the tail of a wallet address are         */
/*   visible, not replaced by "…".                                  */
/*                                                                     */
/* The component renders this layout responsively (viewBox scaled    */
/* to the container, never a fixed pixel width) with zoom / pan /    */
/* focus controls; that part lives in RelationshipGraph.tsx.         */
/* ------------------------------------------------------------------ */

/** Characters per label line at the map's 11px title size in a
 *  156px node. */
export const MAP_LABEL_MAX_CHARS = 22;

/** Word-wrap a node label into lines of at most `maxChars`
 *  characters. Words longer than the limit are hard-split so no
 *  text is ever dropped — the joined lines preserve every
 *  non-space character of the label, in order. */
export function wrapNodeLabel(
  label: string,
  maxChars: number = MAP_LABEL_MAX_CHARS,
): string[] {
  const lines: string[] = [];
  let current = "";
  function push(word: string): void {
    if (word.length <= maxChars) {
      if (current === "") {
        current = word;
      } else if (current.length + 1 + word.length <= maxChars) {
        current += ` ${word}`;
      } else {
        lines.push(current);
        current = word;
      }
      return;
    }
    // Over-long word: hard-split it across lines. A leading
    // partial current line is flushed first so the split starts
    // clean.
    if (current !== "") {
      lines.push(current);
      current = "";
    }
    for (let i = 0; i < word.length; i += maxChars) {
      lines.push(word.slice(i, i + maxChars));
    }
  }
  for (const word of label.split(" ")) {
    if (word === "") continue;
    push(word);
  }
  if (current !== "") lines.push(current);
  return lines.length === 0 ? [""] : lines;
}

/** Node height for a wrapped title of `lineCount` lines: the
 *  original 48px single-line node, +14px per extra line. */
export function mapNodeHeight(lineCount: number): number {
  return 34 + 14 * Math.max(1, lineCount);
}

export interface MapNodePosition {
  x: number;
  y: number;
  width: number;
  height: number;
  /** Wrapped label lines, in order — rendered verbatim. */
  lines: string[];
  /** Row index inside its column (0 = top). */
  row: number;
}

export interface MapEdgeRoute {
  /** "forward": cubic path between adjacent-or-forward columns.
   *  "return": right-to-left edge, routed through a lane below
   *  the grid — never drawn across the map. */
  kind: "forward" | "return";
  /** Return-lane index (0 = nearest the grid), for return edges. */
  lane: number;
}

export interface RelationshipGraphLayout {
  positions: Map<string, MapNodePosition>;
  /** Full map bounds: the viewBox that shows the whole map. */
  width: number;
  height: number;
  /** Height of the node grid alone (lanes sit below it). */
  contentHeight: number;
  edges: Map<string, MapEdgeRoute>;
}

export const MAP_COLUMN_WIDTH = 172;
export const MAP_NODE_WIDTH = 156;
export const MAP_NODE_GAP = 10;
export const MAP_PAD = 12;
export const MAP_LANE_HEIGHT = 16;

export function layoutRelationshipGraph(
  nodes: RelationshipNode[],
  edges: RelationshipEdge[],
): RelationshipGraphLayout {
  const columns: RelationshipNode[][] = [[], [], [], [], []];
  for (const node of nodes) {
    columns[relationshipColumn(node.kind)].push(node);
  }
  const byId = new Map(nodes.map((node) => [node.id, node]));

  // Neighbours of each node (either direction), for ordering.
  const neighbours = new Map<string, Set<string>>();
  for (const node of nodes) neighbours.set(node.id, new Set());
  for (const edge of edges) {
    neighbours.get(edge.from)?.add(edge.to);
    neighbours.get(edge.to)?.add(edge.from);
  }
  // Row fraction of a node inside its column's current order.
  function rowFraction(
    column: RelationshipNode[],
    id: string,
  ): number | null {
    const at = column.findIndex((node) => node.id === id);
    if (at === -1) return null;
    return column.length <= 1 ? 0 : at / (column.length - 1);
  }
  // One barycentric pass over a column: order by the mean row
  // fraction of neighbours in the given neighbour columns.
  function orderColumn(
    colIndex: number,
    neighbourColumns: number[],
  ): void {
    const column = columns[colIndex];
    const scored = column.map((node, currentIndex) => {
      const fractions: number[] = [];
      for (const other of neighbours.get(node.id) ?? []) {
        const otherNode = byId.get(other);
        if (!otherNode) continue;
        const otherCol = relationshipColumn(otherNode.kind);
        if (!neighbourColumns.includes(otherCol)) continue;
        const fraction = rowFraction(columns[otherCol], other);
        if (fraction !== null) fractions.push(fraction);
      }
      // No scored neighbours in this direction: keep the node's
      // current place (its own row fraction) instead of falling
      // to the bottom — otherwise each sweep would undo the
      // other sweep's ordering for nodes with neighbours on one
      // side only (venues, holders, the token).
      return {
        node,
        score:
          fractions.length === 0
            ? column.length <= 1
              ? 0
              : currentIndex / (column.length - 1)
            : fractions.reduce((a, b) => a + b, 0) / fractions.length,
        current: currentIndex,
      };
    });
    scored.sort((a, b) => {
      if (a.score !== b.score) return a.score - b.score;
      return a.current - b.current;
    });
    columns[colIndex] = scored.map((entry) => entry.node);
  }
  // Two deterministic sweeps: left-to-right (neighbours to the
  // left pull a node into place), then right-to-left.
  for (let sweep = 0; sweep < 2; sweep++) {
    for (let col = 1; col < 5; col++) orderColumn(col, [col - 1]);
    for (let col = 3; col >= 0; col--) orderColumn(col, [col + 1]);
  }

  const positions = new Map<string, MapNodePosition>();
  let contentHeight = 0;
  columns.forEach((column, colIndex) => {
    let y = MAP_PAD;
    column.forEach((node, rowIndex) => {
      const lines = wrapNodeLabel(node.label);
      const height = mapNodeHeight(lines.length);
      positions.set(node.id, {
        x: MAP_PAD + colIndex * MAP_COLUMN_WIDTH,
        y,
        width: MAP_NODE_WIDTH,
        height,
        lines,
        row: rowIndex,
      });
      y += height + MAP_NODE_GAP;
    });
    contentHeight = Math.max(contentHeight, y - MAP_NODE_GAP);
  });
  contentHeight += MAP_PAD;

  // Return lanes: one per right-to-left edge, in deterministic
  // order (source row, then target row, then edge id).
  const returnEdges = edges
    .filter(
      (edge) =>
        relationshipColumn(byId.get(edge.from)?.kind ?? "token") >
        relationshipColumn(byId.get(edge.to)?.kind ?? "token"),
    )
    .sort((a, b) => {
      const aFrom = positions.get(a.from);
      const bFrom = positions.get(b.from);
      const aTo = positions.get(a.to);
      const bTo = positions.get(b.to);
      if ((aFrom?.y ?? 0) !== (bFrom?.y ?? 0))
        return (aFrom?.y ?? 0) - (bFrom?.y ?? 0);
      if ((aTo?.y ?? 0) !== (bTo?.y ?? 0))
        return (aTo?.y ?? 0) - (bTo?.y ?? 0);
      return a.id < b.id ? -1 : a.id > b.id ? 1 : 0;
    });
  const edgeRoutes = new Map<string, MapEdgeRoute>();
  for (const edge of edges) {
    edgeRoutes.set(edge.id, { kind: "forward", lane: -1 });
  }
  returnEdges.forEach((edge, lane) => {
    edgeRoutes.set(edge.id, { kind: "return", lane });
  });

  const laneSpace =
    returnEdges.length > 0
      ? MAP_PAD + returnEdges.length * MAP_LANE_HEIGHT
      : 0;
  return {
    positions,
    width: MAP_PAD * 2 + 5 * MAP_COLUMN_WIDTH - (MAP_COLUMN_WIDTH - MAP_NODE_WIDTH),
    height: contentHeight + laneSpace,
    contentHeight,
    edges: edgeRoutes,
  };
}

/** Y of a return lane's horizontal run, inside a layout of the
 *  given height. Lane 0 is nearest the grid. */
export function mapReturnLaneY(
  layout: RelationshipGraphLayout,
  lane: number,
): number {
  return (
    layout.contentHeight + MAP_PAD / 2 + lane * MAP_LANE_HEIGHT + MAP_LANE_HEIGHT / 2
  );
}

/** Resolve one end of an observed transfer to a graph node id,
 *  creating a wallet node for an established counterparty that
 *  is neither a pool nor an already-traced wallet. A measured
 *  pool resolves to its pool node; an unmeasured pool resolves
 *  to its venue group node (unmeasured pools have no individual
 *  node). Returns null only when the address is missing (the
 *  caller counts that as unestablished). */
function resolveTransferEndpoint(
  address: string | null | undefined,
  pools: DiscoveredPool[],
  measured: Map<string, DiscoveredPool>,
  tracedWallets: Set<string>,
  creatorAddress: string | null,
  addNode: (node: RelationshipNode) => RelationshipNode,
): string | null {
  if (!address) return null;
  if (measured.has(address)) return `pool:${address}`;
  const pool = pools.find((candidate) => candidate.address === address);
  if (pool !== undefined) {
    return `pool-group:${pool.dex ?? "unknown venue"}`;
  }
  if (tracedWallets.has(address) || address === creatorAddress) {
    return `wallet:${address}`;
  }
  // An established counterparty that is neither a pool nor a
  // traced wallet: a wallet node labelled by address only. No
  // role is claimed for it — the address is the whole claim.
  addNode({
    id: `wallet:${address}`,
    kind: "wallet",
    label: `Wallet — ${short(address)}`,
    detail: "Transfer counterparty; owner established by the trace.",
    address,
    signature: null,
    confidence: "verified",
    confidenceReason:
      "Token-account owner established by the trace. No role beyond counterparty is claimed.",
    evidenceRefs: [],
    facts: [],
  });
  return `wallet:${address}`;
}

/** The single-report event timeline: every dated event the
 *  report carries, in time order. A date is shown only when the
 *  report carries it; a missing date omits that event, it is
 *  never filled in. Pool creations use the attested creation
 *  time where the attestation exists — the provider's
 *  `pool_created_at` is a first observation, not a creation,
 *  so it is never labelled "created". */
export function deriveReportTimeline(
  report: CheckReport,
): RelationshipTimelineEvent[] {
  const events: RelationshipTimelineEvent[] = [];
  const push = (
    key: string,
    label: string,
    iso: string | null | undefined,
    detail: string,
  ) => {
    if (!iso) return;
    if (
      events.some((event) => event.key === key && event.iso === iso)
    ) {
      return;
    }
    events.push({ key, label, iso, detail, runId: null, runLabel: null });
  };

  const creator = report.creator ?? null;
  if (creator !== null && creator.status === "complete") {
    push(
      "token-created",
      "Token created",
      creator.creation_block_time,
      creator.creation_signature
        ? `Creation transaction ${short(creator.creation_signature, 8, 8)}.`
        : "Creation time from the creator record.",
    );
  }

  const creations = report.pool_creations?.pools ?? {};
  for (const creation of Object.values(creations)) {
    if (creation.status !== "complete") continue;
    push(
      `pool-created:${creation.pool}`,
      `Pool created — ${creation.dex ?? "unknown venue"}`,
      creation.creation_block_time,
      creation.verification_method
        ? `Attested by ${creation.verification_method}.`
        : "Attested on-chain.",
    );
  }
  // Pools with no attestation: the provider's first-observation
  // time is shown as first listed, never as created.
  const attestedPools = new Set(Object.keys(creations));
  for (const pool of report.identity.pools ?? []) {
    if (attestedPools.has(pool.address)) continue;
    if (!pool.pool_created_at) continue;
    push(
      `pool-listed:${pool.address}`,
      `Pool first listed — ${pool.dex ?? "unknown venue"}`,
      pool.pool_created_at,
      "First observation in the pool listing — not a creation attestation.",
    );
  }

  const measured = measuredPoolAddresses(report);
  const firstMeasuredAddress = [...measured.keys()][0] ?? null;
  if (firstMeasuredAddress !== null) {
    const observation = observationFor(report, firstMeasuredAddress);
    push(
      "horizon",
      "T — measurement horizon",
      observation?.horizon_iso,
      observation?.classification
        ? `Boundary liquidity measured, classified ${observation.classification}.`
        : "Boundary liquidity measured.",
    );
  }

  const marketRow =
    firstMeasuredAddress !== null
      ? (report.market ?? []).find((row) => row.pool === firstMeasuredAddress) ??
        null
      : null;
  if (marketRow !== null) {
    push(
      "market-window",
      "First-24h window ends",
      marketRow.to_iso,
      marketRow.volume_complete
        ? "First-24h volume window complete."
        : "First-24h volume window ends — partial read (page cap).",
    );
  }

  const census = report.holder_census ?? null;
  if (census !== null && census.status === "complete") {
    push(
      "census",
      "Holder census snapshot",
      census.observed_at_utc,
      census.holder_count !== null && census.holder_count !== undefined
        ? `${census.holder_count.toLocaleString("en-US")} holders (distinct owners, non-zero balance).`
        : "Holder census snapshot.",
    );
  }

  push(
    "generated",
    "Report generated",
    report.generated_at_utc,
    "Investigation report generated from the stored record — not live market data.",
  );

  return events.sort((a, b) => (a.iso < b.iso ? -1 : a.iso > b.iso ? 1 : 0));
}


/** One run in a cross-investigation timeline: the stored report
 *  of one completed investigation of the same mint. */
export interface CrossInvestigationRun {
  investigationId: string;
  report: CheckReport;
}

export interface CrossRunSummary {
  investigationId: string;
  generatedAt: string | null;
  poolsDiscovered: number | null;
  poolsMeasured: number | null;
  holders: number | null;
  volumeUsd: string | null;
  volumeComplete: boolean | null;
  tradeCount: number | null;
  assessment: string | null;
}

export interface CrossInvestigationTimelineData {
  runs: CrossRunSummary[];
  /** Merged events from every run, in time order, each tagged
   *  with the run it came from. The same on-chain event (a pool
   *  creation, T) appears once per run that records it — the
   *  run tag is what makes the repetition honest: it shows the
   *  event was re-recorded, not that it happened twice. */
  events: RelationshipTimelineEvent[];
}

/** Timelines across investigations: the first and latest (or
 *  any) completed runs for one mint, merged into one ordered
 *  timeline with a per-run summary. A figure a run did not
 *  measure is null — "not measured in this run", never zero and
 *  never carried forward from the other run. */
export function deriveCrossInvestigationTimeline(
  runs: CrossInvestigationRun[],
): CrossInvestigationTimelineData {
  const ordered = [...runs].sort((a, b) => {
    const aTime = a.report.generated_at_utc ?? "";
    const bTime = b.report.generated_at_utc ?? "";
    return aTime < bTime ? -1 : aTime > bTime ? 1 : 0;
  });
  const summaries: CrossRunSummary[] = ordered.map((run) => {
    const report = run.report;
    const measured = measuredPoolAddresses(report);
    const firstMeasuredAddress = [...measured.keys()][0] ?? null;
    const marketRow =
      firstMeasuredAddress !== null
        ? (report.market ?? []).find(
            (row) => row.pool === firstMeasuredAddress,
          ) ?? null
        : null;
    const census = report.holder_census ?? null;
    return {
      investigationId: run.investigationId,
      generatedAt: report.generated_at_utc ?? null,
      poolsDiscovered: (report.identity.pools ?? []).length,
      poolsMeasured: measured.size,
      holders:
        census !== null && census.status === "complete"
          ? (census.holder_count ?? null)
          : null,
      volumeUsd: marketRow?.volume_usd ?? null,
      volumeComplete:
        marketRow !== null ? marketRow.volume_complete : null,
      tradeCount: marketRow?.trade_count ?? null,
      assessment: report.conclusion?.assessment ?? null,
    };
  });

  const events: RelationshipTimelineEvent[] = [];
  ordered.forEach((run, index) => {
    const runLabel =
      ordered.length === 1
        ? "This run"
        : index === 0
          ? "First run"
          : index === ordered.length - 1
            ? "Latest run"
            : `Run ${index + 1}`;
    for (const event of deriveReportTimeline(run.report)) {
      events.push({
        ...event,
        runId: run.investigationId,
        runLabel,
      });
    }
  });
  events.sort((a, b) => (a.iso < b.iso ? -1 : a.iso > b.iso ? 1 : 0));

  return { runs: summaries, events };
}
