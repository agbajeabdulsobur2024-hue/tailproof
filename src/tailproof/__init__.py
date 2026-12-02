"""Tailproof — reproducible experiment infrastructure (track E).

Pure standard library, Python 3.12. This package implements the
reproducibility layer for the frozen Signal A experiment:

- versioned experiment manifests with amendment records
  (``tailproof.experiments.manifests``),
- a write-once evidence store (``tailproof.experiments.evidence``),
- dataset and population manifests (``tailproof.data.datasets``),
- UTC / ISO 8601 timestamp normalisation
  (``tailproof.experiments.timestamps``),
- token-to-pool lineage and identity confidence
  (``tailproof.identity.lineage``),
- deterministic computation helpers and run records
  (``tailproof.experiments.compute`` / ``runner``),
- structured run logs and request accounting
  (``tailproof.experiments.accounting``),
- an explicit missing-data taxonomy
  (``tailproof.experiments.missing``).

Nothing in this package touches Scout, makes network calls, or spends
money. Synthetic fixtures only in tests — never presented as
historical validation.
"""

__version__ = "0.1.0"
