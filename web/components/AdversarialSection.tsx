import { Badge } from "@/components/ui/badge";
import { AudienceLead } from "@/components/AudienceMode";
import type {
  AdversarialChallenge,
  AdversarialReview,
} from "@/lib/types";

/**
 * AdversarialSection — Ko-Rema adversarial investigation,
 * bounded first slice (report §12).
 *
 * Renders the deterministic review from
 * `src/tailproof/adversarial.py` unchanged: for each material
 * finding, the challenge (what evidence would overturn it), the
 * evidence in the record, the outcome, and the effect on the
 * conclusion. Surviving a challenge never means safe, a
 * challenge that was not run establishes nothing, and a failed
 * challenge is recorded — the conclusion is never edited here;
 * revision goes through R6 on new evidence.
 *
 * Static evidence: no animation, no hover state (DESIGN.md
 * rule 3), an ordered list with hairline rules (rule 2).
 */

const OUTCOME_LABEL: Record<AdversarialChallenge["outcome"], string> = {
  survived: "Survived challenge (as scoped)",
  did_not_survive: "Did not survive challenge",
  not_run: "Challenge not run",
};

const OUTCOME_BADGE_VARIANT: Record<
  AdversarialChallenge["outcome"],
  "warn" | "muted"
> = {
  survived: "muted",
  did_not_survive: "warn",
  not_run: "muted",
};

const DISPOSITION_LABEL: Record<string, string> = {
  retained: "Conclusion retained",
  retained_with_open_challenges:
    "Conclusion retained, with open challenges",
  not_retained_as_stated: "Conclusion not retained as stated",
};

export default function AdversarialSection({
  review,
}: {
  review: AdversarialReview | null | undefined;
}) {
  if (!review) {
    return (
      <p className="text-sm leading-relaxed text-fg-muted">
        The adversarial review was not recorded for this
        investigation — it predates the review, and the record
        served did not carry one.
      </p>
    );
  }
  return (
    <div>
      <AudienceLead surface="adversarial" className="mb-3" />
      <p className="text-sm leading-relaxed text-fg-muted">
        {review.does_not_establish}
      </p>
      <ol className="mt-4">
        {review.challenges.map((challenge, index) => (
          <li
            key={challenge.id}
            className="border-t border-line py-4 first:border-t-0 first:pt-0"
          >
            <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm leading-relaxed">
              <span className="font-mono text-xs tabular-nums text-fg-muted">
                {String(index + 1).padStart(2, "0")}
              </span>
              <Badge
                variant={OUTCOME_BADGE_VARIANT[challenge.outcome]}
              >
                {OUTCOME_LABEL[challenge.outcome]}
              </Badge>
              <span className="font-medium text-fg">
                {challenge.subject}
              </span>
            </p>
            <dl className="mt-2 space-y-2 text-sm leading-relaxed">
              <div>
                <dt className="text-xs text-fg-muted">Finding</dt>
                <dd>{challenge.finding}</dd>
              </div>
              <div>
                <dt className="text-xs text-fg-muted">Challenge</dt>
                <dd>{challenge.challenge}</dd>
              </div>
              <div>
                <dt className="text-xs text-fg-muted">
                  Evidence in this record
                </dt>
                <dd>{challenge.evidence_in_record}</dd>
              </div>
              <div>
                <dt className="text-xs text-fg-muted">Outcome</dt>
                <dd>{challenge.outcome_reason}</dd>
              </div>
              <div>
                <dt className="text-xs text-fg-muted">
                  Effect on the conclusion
                </dt>
                <dd>{challenge.effect_on_conclusion}</dd>
              </div>
              {challenge.open_items &&
              challenge.open_items.length > 0 ? (
                <div>
                  <dt className="text-xs text-fg-muted">Open</dt>
                  <dd>
                    <ul className="list-disc space-y-1 pl-5">
                      {challenge.open_items.map((item) => (
                        <li key={item}>{item}</li>
                      ))}
                    </ul>
                  </dd>
                </div>
              ) : null}
            </dl>
          </li>
        ))}
      </ol>
      {review.excluded.length > 0 ? (
        <ul className="mt-2 space-y-1 text-sm leading-relaxed text-fg-muted">
          {review.excluded.map((item) => (
            <li key={item}>Excluded: {item}</li>
          ))}
        </ul>
      ) : null}
      <p className="mt-4 border-t border-line pt-4 text-sm leading-relaxed">
        <span className="font-medium text-fg">
          {DISPOSITION_LABEL[review.conclusion_disposition] ??
            review.conclusion_disposition}
          .
        </span>{" "}
        {review.conclusion_disposition_reason}
      </p>
      <p className="mt-2 text-sm leading-relaxed text-fg-muted">
        {review.revision_route}
      </p>
    </div>
  );
}
