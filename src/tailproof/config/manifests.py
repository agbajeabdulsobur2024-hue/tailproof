"""Registry of known (frozen) experiment manifests.

The registry is the tamper anchor: the loader refuses to run a
manifest whose file hash does not match the registered hash for its
version. Register a new version here only when a new frozen manifest
is approved; never change a registered hash to match an edited file
(that would defeat the check — edits go through amendments).

Hashes (VERIFIED 2026-12-02):
- ``signal-a/v1`` JSON transcription:
  ``research/manifest/EXPERIMENT_MANIFEST_V1.json``.
- Its source markdown:
  ``tailproof-experiment/manifest/EXPERIMENT_MANIFEST_v1_2026-12-02.md``.
- The reference implementation it pins:
  ``tailproof-experiment/code/signal_a.py`` — hash also recorded in
  the markdown manifest §8 and in the JSON transcription itself.
"""

from __future__ import annotations

__all__ = ["KNOWN_MANIFESTS", "KNOWN_VERSIONS"]

KNOWN_MANIFESTS: dict[str, dict] = {
    "1.0.0": {
        "name": "signal-a/v1",
        "sha256": (
            "c00492af3edaa59bea877b4b58d1b6c05221bc54bdeaa7e769cdd2ab66edf0cc"
        ),
        "transcription_of": {
            "path": "tailproof-experiment/manifest/"
                    "EXPERIMENT_MANIFEST_v1_2026-12-02.md",
            "sha256": (
                "dd603be3e7b4458ceeccc42331434137689aa8450e6f0ab3f9b231e859d20da5"
            ),
        },
        "code_sha256": (
            "769bebc5b466c77e5a9eb78c27996695b91d0f9fd462c537e22536d579d1f709"
        ),
        "frozen_date": "2026-12-02",
        "status": "FROZEN",
    },
}

KNOWN_VERSIONS = tuple(KNOWN_MANIFESTS)
