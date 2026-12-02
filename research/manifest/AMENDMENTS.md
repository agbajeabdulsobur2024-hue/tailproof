# Manifest amendments

A frozen manifest is never edited in place. Any change to it requires
either a new version (registered in
`src/tailproof/config/manifests.py`) or an amendment document, as
described here.

## Why

The frozen manifest v1 is the pre-registration: signal definition,
threshold, cohorts, outcomes, exclusions and metrics were fixed
BEFORE any test evaluation. Editing it in place after the fact would
destroy the audit trail — a threshold that moves after seeing results
is no longer a pre-registered threshold. Amendments keep the base
frozen and make every change explicit, dated, approved, and
reversible in the record.

## Amendment documents

Location: `evidence/manifests/amendments/` — one JSON file per
amendment, matching `evidence/manifests/schemas/amendment.json`.
A template is `evidence/manifests/amendments/TEMPLATE_amendment.json`.

Required fields:

- `amendment_id` — unique, sortable, e.g. `AMD-2026-12-03-01`.
- `manifest_version` — the frozen version being amended (`1.0.0`).
- `manifest_sha256` — sha256 of the frozen manifest file; the loader
  refuses an amendment that targets a different base hash.
- `changes` — at least one entry, each with `field` (dot path into
  the manifest JSON, e.g. `signal.threshold`), `old_value` (must
  equal the manifest's current value or the amendment is refused),
  `new_value`, and `rationale`.
- `rationale` — why the change is needed, what evidence supports it,
  and what it invalidates.
- `approved_by`, `approved_date` — the approver is the founder
  (Abdulsobur Oladipupo Agbaje) for methodology changes; the loader
  records the name but does not authenticate it — approval is a
  human process, and the document is the record of it.

## How the loader applies them

`tailproof.experiments.manifests.load_manifest_with_amendments(path,
amendments_dir)`:

1. Loads the base manifest and verifies its hash against the registry
   (a tampered base file is refused outright, amendment or not).
2. Reads `*.json` in the amendments directory (files starting with
   `TEMPLATE` are skipped), in `amendment_id` order.
3. For each amendment: checks the target version and base sha256,
   then applies each change, verifying `old_value` matches the
   current value first.
4. Re-validates the effective manifest against the schema. If the
   result is invalid (e.g. an amendment set a non-positive threshold
   or broke cohort ordering), the load fails.
5. Returns the manifest with `amendments_applied` set and an
   `effective_sha256` — the hash of the effective manifest content —
   which run records store alongside the base hash.

## Rules

- Amendments apply on top of the frozen base; they never rewrite the
  base file.
- An amendment that changes a frozen parameter
  (`signal.threshold`, `signal.denominator`,
  `signal.observation_offset_hours`, `signal.volume_window_hours`)
  must name it explicitly in its `changes` list — there is no silent
  path.
- Amendments are applied in `amendment_id` order; later amendments
  see the earlier amendments' `new_value` as their `old_value`.
- The test cohort must not influence amendments: a change justified
  by test-cohort results is a leak, not an amendment. If a change is
  made after test data has been read, that must be stated in the
  rationale and the affected evaluation re-run from scratch.
- The frozen manifest v1 itself (`research/manifest/
  EXPERIMENT_MANIFEST_V1.json` and the markdown it transcribes) is
  never edited. A new version means a new file, a new registry entry,
  and a new `version`.
