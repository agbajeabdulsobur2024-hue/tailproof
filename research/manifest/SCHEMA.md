# Tailproof manifest schemas

Schema documentation for the reproducible experiment infrastructure
(track E). The JSON Schemas are the normative documents; the Python
loader enforces them with the standard library only (no `jsonschema`
dependency).

## Files

| File | What it is |
|---|---|
| `EXPERIMENT_MANIFEST_V1.json` | Machine-readable transcription of frozen manifest v1. The markdown source is authoritative; this JSON must never be edited in place. |
| `../evidence/manifests/schemas/experiment_manifest.json` | Schema for an experiment manifest. |
| `../evidence/manifests/schemas/dataset_manifest.json` | Schema for a dataset manifest. |
| `../evidence/manifests/schemas/population_manifest.json` | Schema for a population manifest. |
| `../evidence/manifests/schemas/amendment.json` | Schema for an amendment document. |
| `../evidence/manifests/schemas/run_record.json` | Schema for a run record. |
| `../evidence/manifests/templates/` | Blank templates for each manifest kind. |
| `AMENDMENTS.md` | How amendments work (this folder). |

## Provenance (VERIFIED 2026-12-02)

- Source markdown:
  `~/workspace/tailproof-experiment/manifest/EXPERIMENT_MANIFEST_v1_2026-12-02.md`,
  sha256
  `dd603be3e7b4458ceeccc42331434137689aa8450e6f0ab3f9b231e859d20da5`.
- This transcription: `EXPERIMENT_MANIFEST_V1.json`, sha256
  `c00492af3edaa59bea877b4b58d1b6c05221bc54bdeaa7e769cdd2ab66edf0cc`
  (registered in `src/tailproof/config/manifests.py`).
- Reference implementation pinned by the manifest:
  `~/workspace/tailproof-experiment/code/signal_a.py`, sha256
  `769bebc5b466c77e5a9eb78c27996695b91d0f9fd462c537e22536d579d1f709`
  — matches the hash recorded in the markdown manifest §8 (VERIFIED).

## Experiment manifest

Fields (see `experiment_manifest.json` for the full schema):

- `version` — semantic version; must be registered in
  `tailproof.config.manifests.KNOWN_MANIFESTS` or the loader refuses
  to run (unknown version).
- `manifest_kind` — always `signal-a-experiment`.
- `status` — `FROZEN` / `DRAFT` / `SUPERSEDED`.
- `signal` — name, definition, `threshold` (positive number),
  `denominator` (always `liquidity` — never FDV/market cap),
  `observation_offset_hours` (24), `volume_window_hours` (24),
  `secondary_signal` (wash flag), `secondary_thresholds`,
  `frozen_parameters` (the paths that may change only via amendment).
- `cohorts` — train / validation / test, chronological,
  non-overlapping, ISO 8601 UTC boundaries.
- `outcomes` — exactly one primary (`O-A`); secondaries `O-B`/`O-C`/`O-D`.
- `metrics` — `cluster_bootstrap_seed` (integer; v1: 20261202),
  `ci_method` (Wilson 95%), `cluster_unit` (`token`).
- `population` — unit of analysis (`pool`), clustering unit (`token`),
  frame definition, minimum viable size.
- `code` — path + sha256 of the reference implementation; the runner
  refuses to run on code whose hash does not match.
- `source_document` — path + sha256 of the markdown this JSON
  transcribes.
- `exclusions`, `never_exclude`, `missing_data_rule`,
  `migration_handling`, `reconciliation_rule`, `stratification`,
  `data_hashes` — recorded verbatim from the frozen manifest.

Validation (in `tailproof.experiments.manifests.validate_manifest_dict`):
required fields and types; threshold positive; denominator `liquidity`;
observation/volume windows 24h; cohorts present, ordered,
non-overlapping; exactly one primary outcome including `O-A`;
bootstrap seed an integer; code hash a 64-char lowercase hex digest.

## Dataset manifest

One collected dataset file (see `dataset_manifest.json`):

- `dataset_id`, `source_provider`, `source_dataset`,
  `source_location` (URL or evidence-store path).
- `coverage_start` / `coverage_end` — ISO 8601 UTC; end after start.
- `row_count` — non-negative integer.
- `sha256` — of the dataset file itself.
- `known_omissions` — list of `{description, reason,
  estimated_impact}`; the field must be present (an empty list means
  "no known omissions", which is itself a claim).
- `columns`, `created_at`, `created_by` — optional.

Pattern source: `tailproof-experiment/data/DATA_COVERAGE_v1_2026-12-02.md`
— every raw response file's hash recorded at collection time,
write-once, with timestamps.

## Population manifest

A creation-event population frame (see `population_manifest.json`):

- `population_id`, `experiment_manifest_version`, `frame_definition`,
  `launchpads`, `frame_start` / `frame_end`, `cohorts`,
  `inclusion_rules`.
- `pools` — one entry per pool: `pool_address`, `mint`, `launchpad`,
  `creation_ts` (inside the frame window), `entered_frame_via_source`
  and `entered_frame_via_evidence` (how this pool entered the frame —
  required for every pool; a pool with no entry lineage is an error),
  `migration_destination_pool` (null when none).
- `exclusions` — `{pool_address, reason}` entries, counted and
  reported, never silently dropped.

Validation rejects duplicate pool addresses, pools outside the frame
window, cohorts outside the frame window, and any pool missing a
lineage field.

Pattern source:
`tailproof-experiment/population/POPULATION_MANIFEST_v1_2026-12-02.md`.

## Run record

Produced by `tailproof.experiments.runner.create_run_record` (see
`run_record.json`): `run_id`, UTC start/finish, code version (git
SHA), code path + sha256, manifest version + file hash + effective
hash, amendments applied, seed, inputs (path + sha256 each), outputs
(path + sha256 each), command, notes. `verify_run` re-executes from
the record and compares output hashes.

## Claim labels

Every claim in Tailproof output is labelled VERIFIED (ran it / read
the primary source), INFERRED (follows from verified facts; what
would confirm it is stated), or UNKNOWN (cannot be established).
Synthetic fixtures prove code runs; they are never historical
validation.
