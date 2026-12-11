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
