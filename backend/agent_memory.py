"""WS3 — memory service (agent spec §8, §16 WS3).

Deterministic, bounded memory in the WS3 scope only:

- **Token profile** (§8.1 layer 2): canonical mint, chain,
  resolved identity, known pools, stable metadata, last
  investigation refs, timestamps. One row per (owner, mint);
  each field carries the investigation it was observed in, so
  the profile is a pointer to evidence, never a bare assertion.
- **Investigation history** (§8.1 layer 3): prior task IDs,
  reports, findings, evidence refs, timestamps. Append-only:
  a newer investigation links to the one it supersedes
  (``supersedes``) — the superseded row is never edited or
  deleted outside bounded retention, so old observations stay
  inspectable.

NOT in scope (other workstreams own them): monitoring memory
(WS5), user preferences (WS6), conversation transcripts (D7
already owns them — this module never rebuilds them), task
working memory (WS1 checkpoints own it).

Memory correctness (§8.3):

- Provenance + timestamps on every remembered observation
  (``observed_at`` + ``investigation_id`` / ``task_id``).
- Old observations are never presented as current live values:
  every read carries ``observed_at`` and ``age_seconds`` and
  the label ``"observed at <time> — not a live value"``.
  Freshness judgements need a caller-supplied ``max_age_s``;
  without one, no fresh/stale claim is made.
- Superseded observations are preserved (append, never
  overwrite) — see ``supersedes`` above.
- Bounded retention: at most ``MAX_HISTORY_PER_MINT_OWNER``
  history rows per (owner, mint); older rows are dropped on
  append, oldest first, and the drop is counted on the result.
- No model-generated memory as factual truth: records hold
  only persisted observations (verdict, finding labels,
  evidence refs) — never model prose as fact.
- Owner-scoped reads: every read filters on the WS1 minimal
  opaque ``owner`` string. Tenant isolation is WS6 / founder
  decision 6 — this module does not invent it, but it never
  returns another owner's rows.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

__all__ = [
    "AgentMemory",
    "MAX_HISTORY_PER_MINT_OWNER",
    "MAX_PROFILE_POOLS",
    "FOLLOW_UP_KEYWORDS",
    "load_task_memory",
    "resolve_follow_up",
]

# Bounded retention (§8.3): history per (owner, mint). 50 rows is
# generous for an investigation history (a mint re-investigated
# daily keeps ~7 weeks) and small enough to stay cheap in the
# JSONB store. Documented, not tuned to any live workload.
MAX_HISTORY_PER_MINT_OWNER = 50

# A profile's known-pools list is capped for the same reason; the
# full pool set stays in the stored report / evidence artifact.
MAX_PROFILE_POOLS = 200

# Deterministic follow-up detection (§8.2): these phrases mean
# "the token/task we were just discussing". Anything else is not
# a follow-up — the resolver returns no_context instead of
# guessing.
FOLLOW_UP_KEYWORDS = (
    "continue",
    "what changed",
    "follow up",
    "follow-up",
    "since the last",
    "last check",
    "any update",
    "anything new",
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None


def _age_seconds(observed_at: str | None, now: str | None = None) -> int | None:
    observed = _parse_iso(observed_at) if observed_at else None
    if observed is None:
        return None
    moment = _parse_iso(now) if now else datetime.now(timezone.utc)
    if moment is None:
        return None
    return max(0, int((moment - observed).total_seconds()))


def _freshness_label(observed_at: str | None, age_seconds: int | None,
                     max_age_s: int | None) -> str:
    if observed_at is None:
        return "observation time not recorded"
    base = f"observed at {observed_at} — not a live value"
    if age_seconds is not None:
        base += f" (age {age_seconds}s)"
    if max_age_s is None:
        return base
    if age_seconds is not None and age_seconds <= max_age_s:
        return base + f"; fresh within {max_age_s}s"
    return base + f"; stale beyond {max_age_s}s"


def _profile_id(owner: str, mint: str) -> str:
    # Unambiguous: a mint is base58 and can never contain ":".
    return f"{owner}:{mint}"


class AgentMemory:
    """Token profiles + investigation history over a store.

    ``store`` is any :class:`backend.store.Store` (MemoryStore
    or PostgresStore). All methods validate their inputs and
    raise ``ValueError`` on a missing owner/mint — a memory
    read or write without an owner is a caller bug, not a
    global lookup.
    """

    def __init__(self, store) -> None:
        self.store = store

    # -- token profile ---------------------------------------------------

    def get_token_profile(self, owner: str, mint: str) -> dict | None:
        """The stored profile for (owner, mint), or None."""
        if not owner or not mint:
            raise ValueError("owner and mint are required")
        return self.store.get_token_profile(_profile_id(owner, mint))

    def save_token_profile(self, owner: str, mint: str, *,
                           name: str | None = None,
                           symbol: str | None = None,
                           decimals: int | None = None,
                           confidence: str | None = None,
                           pools: list[str] | None = None,
                           investigation_id: str | None = None,
                           task_id: str | None = None,
                           observed_at: str | None = None) -> dict:
        """Upsert the profile for (owner, mint).

        Only the fields supplied are updated; each stored field
        keeps the ``investigation_id`` / ``task_id`` /
        ``observed_at`` it was observed in (provenance). The
        pools list is capped at ``MAX_PROFILE_POOLS``.
        """
        if not owner or not mint:
            raise ValueError("owner and mint are required")
        now = observed_at or _now_iso()
        existing = self.store.get_token_profile(_profile_id(owner, mint))
        record = dict(existing) if existing else {
            "profile_id": _profile_id(owner, mint),
            "owner": owner,
            "mint": mint,
            "chain": "solana",
            "created_at": now,
        }
        if name is not None:
            record["name"] = name
        if symbol is not None:
            record["symbol"] = symbol
        if decimals is not None:
            record["decimals"] = decimals
        if confidence is not None:
            record["confidence"] = confidence
        if pools is not None:
            record["pools"] = list(dict.fromkeys(pools))[:MAX_PROFILE_POOLS]
            record["pools_truncated"] = len(pools) > MAX_PROFILE_POOLS
        record["last_investigation_id"] = investigation_id
        record["last_task_id"] = task_id
        record["last_observed_at"] = now
        record["updated_at"] = now
        return self.store.save_token_profile(record)

    # -- investigation history --------------------------------------------

    def list_investigations(self, owner: str, mint: str,
                            limit: int = 10) -> list[dict]:
        """Prior investigations for (owner, mint), newest first.

        Each row carries provenance (``observed_at``,
        ``investigation_id``, ``task_id``) and a freshness label:
        remembered observations are never presented as current
        live values.
        """
        if not owner or not mint:
            raise ValueError("owner and mint are required")
        rows = self.store.list_investigation_history(
            owner, mint, limit=limit
        )
        labelled = []
        for row in rows:
            labelled.append(self._label_history_row(row))
        return labelled

    @staticmethod
    def _label_history_row(row: dict,
                           max_age_s: int | None = None) -> dict:
        labelled = dict(row)
        age = _age_seconds(row.get("observed_at"))
        labelled["age_seconds"] = age
        labelled["freshness"] = _freshness_label(
            row.get("observed_at"), age, max_age_s
        )
        return labelled

    def record_investigation(self, *, owner: str, mint: str,
                             task_id: str | None = None,
                             investigation_id: str | None = None,
                             verdict: str | None = None,
                             status: str | None = None,
                             finding_labels: list[str] | None = None,
                             evidence_refs: list[str] | None = None,
                             name: str | None = None,
                             symbol: str | None = None,
                             decimals: int | None = None,
                             confidence: str | None = None,
                             pools: list[str] | None = None,
                             observed_at: str | None = None) -> dict:
        """Append one investigation to history + upsert the profile.

        Returns ``{"profile": ..., "history": ..., "pruned": n}``.
        The history row is append-only: it links to the prior
        row via ``supersedes`` (the prior row is never edited).
        Retention: rows beyond ``MAX_HISTORY_PER_MINT_OWNER``
        for this (owner, mint) are dropped, oldest first;
        ``pruned`` counts them. Only persisted observations are
        recorded — verdict, finding labels, evidence refs — never
        model prose as fact.
        """
        if not owner or not mint:
            raise ValueError("owner and mint are required")
        now = observed_at or _now_iso()
        prior = self.store.list_investigation_history(
            owner, mint, limit=1
        )
        history = {
            "history_id": uuid.uuid4().hex,
            "owner": owner,
            "mint": mint,
            "task_id": task_id,
            "investigation_id": investigation_id,
            "verdict": verdict,
            "status": status,
            "finding_labels": list(finding_labels or []),
            "evidence_refs": list(evidence_refs or []),
            "observed_at": now,
            "supersedes": prior[0]["history_id"] if prior else None,
            "created_at": now,
        }
        saved = self.store.save_investigation_history(history)
        profile = self.save_token_profile(
            owner, mint, name=name, symbol=symbol, decimals=decimals,
            confidence=confidence, pools=pools,
            investigation_id=investigation_id, task_id=task_id,
            observed_at=now,
        )
        pruned = self.store.prune_investigation_history(
            owner, mint, MAX_HISTORY_PER_MINT_OWNER
        )
        return {"profile": profile, "history": saved, "pruned": pruned}

    # -- task-start load ----------------------------------------------------

    def load_task_memory(self, owner: str, mint: str,
                         *, history_limit: int = 5) -> dict:
        """What the runtime loads at task start (§8.2): the token
        profile + prior investigations for the same mint/owner.

        The result is a read view for planning/evaluation: it
        informs, never overrides, engine findings. Every
        observation carries its observation time and a freshness
        label — nothing here is a live value.
        """
        if not owner or not mint:
            raise ValueError("owner and mint are required")
        profile = self.get_token_profile(owner, mint)
        history = self.list_investigations(
            owner, mint, limit=history_limit
        )
        prior_pools: list[str] = []
        if profile:
            prior_pools = list(profile.get("pools") or [])
        return {
            "owner": owner,
            "mint": mint,
            "profile": profile,
            "prior_investigations": history,
            "prior_pools": prior_pools,
            "has_prior_context": bool(profile or history),
            "notes": (
                [
                    (
                        "Prior investigation "
                        f"{history[0].get('investigation_id')} "
                        f"observed at {history[0].get('observed_at')}: "
                        "superseded observations are preserved in "
                        "memory; they are not current live values."
                    )
                ] if history else []
            ),
        }


def load_task_memory(store, owner: str, mint: str,
                     *, history_limit: int = 5) -> dict:
    """Module-level convenience for the runtime seam."""
    return AgentMemory(store).load_task_memory(
        owner, mint, history_limit=history_limit
    )


def resolve_follow_up(store, owner: str, *, mint: str | None = None,
                      task_id: str | None = None,
                      text: str = "") -> dict:
    """Resolve prior task/token context for a follow-up (§8.2).

    Returns one of:

    - ``{"status": "resolved", "mint", "task_id",
      "investigation_id", "memory"}`` — unambiguous context.
    - ``{"status": "needs_user_input", "question",
      "candidates"}`` — multiple tokens/tasks are plausible;
      a focused clarification, never a guess.
    - ``{"status": "no_context", "reason"}`` — nothing in
      memory matches; the caller must ask for the mint or
      start a fresh investigation.

    Precedence: an explicit ``task_id`` wins; then an explicit
    ``mint``; then a follow-up phrase with exactly one prior
    token in memory. A ``task_id`` and a ``mint`` that disagree
    are ambiguous (clarification). An owner mismatch on a
    task lookup is treated as no such task for this owner.
    """
    if not owner:
        raise ValueError("owner is required")
    memory = AgentMemory(store)
    if task_id:
        task = store.get_task(task_id)
        if task is None or task.get("owner") != owner:
            return {
                "status": "needs_user_input",
                "question": (
                    f"No task {task_id} is known for this user."
                ),
                "candidates": [],
            }
        subject = task.get("subject") or {}
        task_mint = subject.get("mint")
        if mint and task_mint and mint != task_mint:
            return {
                "status": "needs_user_input",
                "question": (
                    "The task and the mint point at different "
                    "tokens; which one should this follow-up be about?"
                ),
                "candidates": [
                    {"mint": task_mint, "task_id": task_id},
                    {"mint": mint, "task_id": None},
                ],
            }
        resolved_mint = task_mint or mint
        if not resolved_mint:
            return {
                "status": "needs_user_input",
                "question": (
                    "That task has no token mint attached; which "
                    "token is this follow-up about?"
                ),
                "candidates": [],
            }
        context = memory.load_task_memory(owner, resolved_mint)
        history = context["prior_investigations"]
        return {
            "status": "resolved",
            "mint": resolved_mint,
            "task_id": task_id,
            "investigation_id": (
                history[0].get("investigation_id") if history else None
            ),
            "memory": context,
        }
    if mint:
        context = memory.load_task_memory(owner, mint)
        history = context["prior_investigations"]
        if not context["has_prior_context"]:
            return {
                "status": "no_context",
                "reason": (
                    f"No prior investigation is remembered for mint "
                    f"{mint}."
                ),
            }
        return {
            "status": "resolved",
            "mint": mint,
            "task_id": (
                history[0].get("task_id") if history else None
            ),
            "investigation_id": (
                history[0].get("investigation_id") if history else None
            ),
            "memory": context,
        }
    lowered = (text or "").lower()
    if any(keyword in lowered for keyword in FOLLOW_UP_KEYWORDS):
        profiles = store.list_token_profiles(owner)
        if not profiles:
            return {
                "status": "no_context",
                "reason": "No prior token context is remembered.",
            }
        if len(profiles) == 1:
            only = profiles[0]
            context = memory.load_task_memory(owner, only["mint"])
            history = context["prior_investigations"]
            return {
                "status": "resolved",
                "mint": only["mint"],
                "task_id": (
                    history[0].get("task_id") if history else None
                ),
                "investigation_id": (
                    history[0].get("investigation_id")
                    if history else None
                ),
                "memory": context,
            }
        return {
            "status": "needs_user_input",
            "question": (
                "Several tokens have prior investigations; which "
                "one is this follow-up about?"
            ),
            "candidates": [
                {
                    "mint": p["mint"],
                    "name": p.get("name"),
                    "last_observed_at": p.get("last_observed_at"),
                }
                for p in profiles
            ],
        }
    return {
        "status": "no_context",
        "reason": (
            "No token or task was named and the message is not a "
            "follow-up to prior context."
        ),
    }
