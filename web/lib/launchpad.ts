/**
 * launchpad.ts — the LaunchLab lineage derivation (F3 follow-through).
 *
 * One source of truth for the lineage wording, shared by ReportView
 * (Overview row + originality finding) and the unknowns derivation,
 * so the page can never state the lineage two different ways again.
 *
 * The rule follows the founder's originality-programme decision 2(b):
 * a token launched on Pump.fun is not a LaunchLab token. The launch
 * is established from the report JSON itself — either the backend's
 * `launchpad_note` already carries the decided "not applicable"
 * wording (fresh records), or the JSON's own pools list shows the
 * pump.fun bonding-curve pool (frozen records, whose note predates
 * the backend fix). Anything else keeps the honest UNKNOWN.
 *
 * Pure functions of the identity section: no fetching, no invented
 * data — a migration link is shown only when the JSON carries one.
 */

import type { IdentitySection, MigrationLink } from "./types";

/** The decided wording, exactly as the founder approved it. */
export const LAUNCHLAB_NOT_APPLICABLE =
  "Not applicable — launched on Pump.fun";

/** Whether this report's own evidence establishes a Pump.fun launch. */
export function launchedOnPumpFun(
  identity: IdentitySection | null | undefined,
): boolean {
  if (!identity) return false;
  if (
    typeof identity.launchpad_note === "string" &&
    identity.launchpad_note.includes("Not applicable")
  ) {
    return true;
  }
  return (identity.pools ?? []).some(
    (pool) => pool.dex === "pump-fun" && pool.is_base_side,
  );
}

/** The lineage sentence for the originality finding body. */
export function lineageSentence(
  identity: IdentitySection | null | undefined,
): string {
  return launchedOnPumpFun(identity)
    ? "LaunchLab lineage is not applicable — launched on Pump.fun."
    : "LaunchLab lineage is UNKNOWN.";
}

/** Attested migration links carried by this report, if any. */
export function attestedMigrationLinks(
  identity: IdentitySection | null | undefined,
): MigrationLink[] {
  if (!identity) return [];
  const links = identity.migration_links;
  return Array.isArray(links) ? links : [];
}
