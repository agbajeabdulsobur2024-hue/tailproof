import { Badge } from "@/components/ui/badge";
import { AudienceLead } from "@/components/AudienceMode";
import { formatGeneratedAt } from "@/lib/format";

/**
 * DisagreementSection — Insight 03: source disagreement display.
 *
 * Self-contained presentational component (not yet mounted — the
 * merge coordinator wires it into ReportView; see the lane's
 * IMPLEMENT_REPORT.md §5). It renders one detector record per
 * pair (`src/tailproof/disagreement.py`): both values, both
 * sources, both UTC observation times, the outcome, and the
 * pair-level classification. A genuine disagreement is shown as
 * UNKNOWN with both values — neither source is treated as the
 * correct one, no value is resolved silently, and there is no
 * score, verdict, or safe/scam language anywhere.
 *
 * The record shape mirrors the Python detector output exactly,
 * so the backend JSON can be passed through unchanged. `mode`
 * matches ReportView: "understand" shortens long addresses,
 * "verify" shows them in full.
 *
 * Visual system: Precision Paper & Ink Telemetry — white ground,
 * stone recessed surface, hairline borders, 12px card radius,
 * 9999px pill chips, Inter + JetBrains Mono with tabular-nums.
 * Static evidence: no animation (nothing here is interactive).
 */

export type DisagreementOutcome =
  | "agree"
  | "disagree"
  | "one_side_unmeasured"
  | "both_unmeasured";

export interface DisagreementSource {
  source: string;
  measured: boolean;
  value: string | number | string[] | null;
  value_text: string;
  observed_at_utc: string | null;
  complete?: boolean;
}

export interface PriceVerification {
  comparable: boolean;
  difference: {
    gap_bps: string | null;
    impact_bps: string | null;
    residual_bps: string | null;
  } | null;
  observed_at_utc: {
    gap_seconds: number | null;
    comparison_window_seconds: number;
  };
  materiality: {
    threshold_bps: string;
    large_threshold_bps: string;
    band: string;
  };
  resolution_status: string;
  resolution_reason: string;
  confidence: string;
}

export interface DisagreementRecord {
  pair_id: string;
  subject: string;
  outcome: DisagreementOutcome;
  classification: "VERIFIED" | "OBSERVED" | "INFERRED" | "UNKNOWN" | null;
  sources: DisagreementSource[];
  note: string;
  price_verification?: PriceVerification;
}

const OUTCOME_LABEL: Record<DisagreementOutcome, string> = {
  agree: "Agree",
  disagree: "Disagree",
  one_side_unmeasured: "One side unmeasured",
  both_unmeasured: "Both sides unmeasured",
};

const OUTCOME_BADGE_VARIANT: Record<
  DisagreementOutcome,
  "verified" | "warn" | "muted"
> = {
  agree: "verified",
  disagree: "warn",
  one_side_unmeasured: "muted",
  both_unmeasured: "muted",
};

function shortAddress(address: string): string {
  return address.length > 12
    ? `${address.slice(0, 4)}…${address.slice(-4)}`
    : address;
}

function renderValue(
  source: DisagreementSource,
  mode: "understand" | "verify",
): React.ReactNode {
  const { value } = source;
  if (Array.isArray(value)) {
    if (value.length === 0) {
      return <span className="text-fg-muted">No pools listed.</span>;
    }
    return (
      <span>
        <span className="text-fg-muted">
          {value.length} pool{value.length === 1 ? "" : "s"}:{" "}
        </span>
        <span className="font-mono text-xs break-all tabular-nums">
          {value.map((address) => (
            <span key={address} className="block">
              {mode === "verify" ? address : shortAddress(address)}
            </span>
          ))}
        </span>
      </span>
    );
  }
  if (typeof value === "number") {
    return (
      <span className="font-mono text-sm tabular-nums">{value}</span>
    );
  }
  if (typeof value === "string") {
    return (
      <span className="font-mono text-xs break-all">
        {mode === "verify" ? value : shortAddress(value)}
      </span>
    );
  }
  // Null value: the authority is disabled, or the side was not
  // measured — the value_text already says which.
  return <span className="text-fg-muted">{source.value_text}</span>;
}

export default function DisagreementSection({
  disagreements,
  mode = "understand",
}: {
  disagreements: DisagreementRecord[] | null | undefined;
  mode?: "understand" | "verify";
}) {
  if (!disagreements) {
    return (
      <p className="text-sm leading-relaxed text-fg-muted">
        Source disagreements were not recorded for this investigation
        — it predates the disagreement display.
      </p>
    );
  }
  if (disagreements.length === 0) {
    return (
      <p className="text-sm leading-relaxed text-fg-muted">
        No source pairs were compared in this investigation.
      </p>
    );
  }
  return (
    <div>
      <AudienceLead surface="price-verification" className="mb-3" />
    <ol className="space-y-5">
      {disagreements.map((record) => (
        <li
          key={record.pair_id}
          className="rounded-[12px] border border-line bg-surface px-4 py-3"
        >
          <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm leading-relaxed">
            <Badge variant={OUTCOME_BADGE_VARIANT[record.outcome]}>
              {OUTCOME_LABEL[record.outcome]}
            </Badge>
            {record.classification ? (
              <Badge
                variant={
                  record.classification === "VERIFIED"
                    ? "verified"
                    : "muted"
                }
              >
                {record.classification}
              </Badge>
            ) : null}
            <span className="font-medium text-fg">{record.subject}</span>
          </p>
          <ul className="mt-2 space-y-2">
            {record.sources.map((source) => (
              <li key={source.source}>
                <p className="text-xs leading-relaxed text-fg-muted">
                  {source.source}
                  {!source.complete ? (
                    <span>
                      {" "}
                      — list incomplete, not used for comparison
                    </span>
                  ) : null}
                </p>
                <p className="mt-0.5 text-sm leading-relaxed">
                  {renderValue(source, mode)}
                </p>
                <p className="mt-0.5 text-xs leading-relaxed text-fg-muted">
                  Observed{" "}
                  {source.observed_at_utc
                    ? formatGeneratedAt(source.observed_at_utc)
                    : "time not recorded"}
                  .
                </p>
              </li>
            ))}
          </ul>
          {record.price_verification ? (
            <p className="mt-2 text-xs leading-relaxed text-fg-muted">
              Price verification: comparable{" "}
              {record.price_verification.comparable ? "yes" : "no"};
              gap{" "}
              {record.price_verification.comparable
                ? `${
                    record.price_verification.difference?.gap_bps ??
                    "UNKNOWN"
                  } bps`
                : "not assessed (non-comparable)"}
              ; price impact{" "}
              {record.price_verification.difference?.impact_bps ??
                "UNKNOWN"}{" "}
              bps; impact-adjusted residual{" "}
              {/* A non-comparable pair has no assessed residual
                  and no material-movement finding, whatever raw
                  arithmetic a stored record carries. */}
              {record.price_verification.comparable
                ? `${
                    record.price_verification.difference
                      ?.residual_bps ?? "UNKNOWN"
                  } bps`
                : "not assessed (non-comparable)"}
              ; band {record.price_verification.materiality.band}{" "}
              (material above{" "}
              {record.price_verification.materiality.threshold_bps} bps,
              large above{" "}
              {record.price_verification.materiality.large_threshold_bps}{" "}
              bps); observations{" "}
              {record.price_verification.observed_at_utc.gap_seconds ??
                "UNKNOWN"}{" "}
              seconds apart (window{" "}
              {
                record.price_verification.observed_at_utc
                  .comparison_window_seconds
              }{" "}
              seconds); resolution{" "}
              {record.price_verification.resolution_status}; confidence{" "}
              {record.price_verification.confidence}.{" "}
              {record.price_verification.resolution_reason}
            </p>
          ) : null}
          <p className="mt-2 text-sm leading-relaxed text-fg-muted">
            What this means: {record.note}
          </p>
        </li>
      ))}
    </ol>
    </div>
  );
}
