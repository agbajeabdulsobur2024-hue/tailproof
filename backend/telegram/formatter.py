"""Telegram message formatting: reports and alerts as plain text.

Rules (telegram-api-mcp-planning.md §1.2):

- 4,096 characters per message. The full report is never pasted as
  a wall of text: the first message is a summary, further messages
  are bounded follow-up splits, and the full report lives behind
  a link to the web report.
- Plain text only (no Telegram parse mode): the engine's markdown
  is stripped to plain text so no markup can break rendering or
  leak formatting into a message.
- Every evidence item links out to the web report and/or Solscan.
  Telegram carries the summary; the web report carries the depth.

No intelligence lives here: the formatter renders fields that
already exist on a stored investigation record.
"""

from __future__ import annotations

import re

MAX_TELEGRAM_MESSAGE = 4096

# Bound on follow-up splits after the summary message, so a long
# report cannot spam a chat with dozens of messages. The remainder
# is always reachable through the web-report link.
MAX_FOLLOWUP_CHUNKS = 3

_SOLSCAN_TOKEN = "https://solscan.io/token/{address}"
_SOLSCAN_ACCOUNT = "https://solscan.io/account/{address}"
_SOLSCAN_TX = "https://solscan.io/tx/{signature}"


def solscan_token_url(mint: str) -> str:
    return _SOLSCAN_TOKEN.format(address=mint)


def solscan_account_url(address: str) -> str:
    return _SOLSCAN_ACCOUNT.format(address=address)


def solscan_tx_url(signature: str) -> str:
    return _SOLSCAN_TX.format(signature=signature)


def web_report_url(frontend_origin: str, investigation_id: str) -> str:
    return f"{frontend_origin.rstrip('/')}/investigations/{investigation_id}"


def strip_markdown(text: str) -> str:
    """Best-effort markdown → plain text for Telegram messages."""
    text = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = text.replace("**", "").replace("__", "")
    text = re.sub(r"(?m)^[ \t]{0,3}#{1,6}[ \t]+", "", text)
    text = re.sub(r"(?m)^[ \t]*[-*][ \t]+", "- ", text)
    text = text.replace("`", "")
    return text.strip()


def split_text(text: str, limit: int = MAX_TELEGRAM_MESSAGE) -> list[str]:
    """Split text into chunks of at most ``limit`` characters.

    Splits prefer paragraph boundaries, then line boundaries, and
    only hard-splits a single over-long line as a last resort.
    Returns at least one chunk for non-empty input; empty input
    returns ``[]``.
    """
    text = text.strip()
    if not text:
        return []
    if len(text) <= limit:
        return [text]
    chunks: list[str] = []
    current = ""
    for paragraph in text.split("\n\n"):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        candidate = f"{current}\n\n{paragraph}" if current else paragraph
        if len(candidate) <= limit:
            current = candidate
            continue
        if current:
            chunks.append(current)
            current = ""
        if len(paragraph) <= limit:
            current = paragraph
            continue
        for line in paragraph.splitlines():
            candidate = f"{current}\n{line}" if current else line
            if len(candidate) <= limit:
                current = candidate
                continue
            if current:
                chunks.append(current)
                current = ""
            while len(line) > limit:
                chunks.append(line[:limit])
                line = line[limit:]
            current = line
    if current:
        chunks.append(current)
    return chunks


def _evidence_links(record: dict, frontend_origin: str) -> list[str]:
    """Solscan / web links for an investigation's evidence entries.

    Evidence entries are defensive-read: only fields the engine
    actually writes are used, and an entry with no usable address
    contributes no link rather than a broken one.
    """
    links: list[str] = []
    for entry in record.get("evidence_entries") or []:
        if not isinstance(entry, dict):
            continue
        url = entry.get("url")
        if isinstance(url, str) and url.startswith("http"):
            links.append(url)
            continue
        signature = entry.get("signature") or entry.get("tx_hash") or entry.get("boundary_tx_hash")
        if isinstance(signature, str) and signature:
            links.append(solscan_tx_url(signature))
            continue
        address = entry.get("pool") or entry.get("address") or entry.get("mint")
        if isinstance(address, str) and address:
            links.append(solscan_account_url(address))
    return links


def format_investigation_summary(
    record: dict, frontend_origin: str
) -> list[str]:
    """Render a completed investigation as Telegram messages.

    Message 1 is the summary: verdict, verdict reason, mint,
    evidence links (web report + Solscan). Further messages are
    bounded splits of the report body. Every message is
    ≤4096 characters. A failed or running record is rendered
    honestly as such, never as a report.
    """
    mint = record.get("mint") or "unknown mint"
    investigation_id = record.get("investigation_id") or ""
    status = record.get("status")
    if status not in ("completed", "could_not_run"):
        if status == "failed":
            reason = record.get("error") or "no report was produced."
            text = (
                "Investigation failed.\n\n"
                f"Mint: {mint}\n"
                f"{reason}\n\n"
                "You can try again with /investigate <mint>."
            )
        else:
            text = (
                "Investigation still running.\n\n"
                f"Mint: {mint}\n\n"
                "I will send the summary when it completes."
            )
        return split_text(text)

    verdict = record.get("verdict") or "INSUFFICIENT EVIDENCE"
    verdict_reason = record.get("verdict_reason") or (
        "No verdict reason was recorded."
    )
    lines = [
        "Tailproof investigation",
        "",
        f"Mint: {mint}",
        f"Verdict: {verdict}",
        "",
        strip_markdown(str(verdict_reason)),
        "",
    ]
    if status == "could_not_run":
        # A run that could not run still carries a report (the
        # engine writes one even when it could not run — e.g. a
        # degraded run whose on-chain mint facts could not be
        # established, WS7 gap 46). The record is terminal, so it
        # must never render as "still running"; the note names
        # the state and the summary below is what was established.
        lines.insert(
            1,
            "This investigation could not run — the summary below "
            "is what could be established.",
        )
    # WS6: the WS3 classification rides on the stored record —
    # coverage and completion are part of the delivered summary,
    # so a Telegram reader sees the same evidence picture as the
    # web report. Nothing is shown when the record predates the
    # classification (older records simply omit these lines).
    classification = record.get("classification") or {}
    completion = classification.get("completion") or {}
    if completion.get("status"):
        lines.append(
            f"Completion: {completion['status']}"
            + (
                f" — {completion.get('reason')}"
                if completion.get("reason") else ""
            )
        )
    coverage = classification.get("coverage") or []
    if coverage:
        covered = "; ".join(
            f"{area.get('area')}: {area.get('status')}"
            for area in coverage
            if isinstance(area, dict)
        )
        if covered:
            lines.append(f"Coverage: {covered}")
    if completion.get("status") or coverage:
        lines.append("")
    lines.extend([
        f"Full report: {web_report_url(frontend_origin, investigation_id)}",
        f"Solscan: {solscan_token_url(mint)}",
    ])
    evidence_links = _evidence_links(record, frontend_origin)
    if evidence_links:
        lines.append("")
        lines.append("Evidence:")
        for link in evidence_links[:5]:
            lines.append(f"- {link}")
    messages = split_text("\n".join(lines))

    markdown = strip_markdown(str(record.get("report_markdown") or ""))
    if markdown:
        # The summary already carried the verdict; the body splits
        # carry the report detail, bounded so a long report cannot
        # spam the chat. The web link above always has the rest.
        body_chunks = split_text(markdown)[:MAX_FOLLOWUP_CHUNKS]
        messages.extend(body_chunks)
    return messages


def request_attribution(sender: dict, source_label: str) -> str:
    """One-line attribution for a published investigation.

    ``sender`` is the Telegram ``from`` object of the requesting
    message (``username`` / ``first_name``); ``source_label`` is
    the requesting chat's title (group) or the channel's title
    (channel post). A request with no identifiable sender is
    attributed to the place, not a person — attribution is never
    invented: when there is no sender, no name appears.
    """
    username = sender.get("username")
    first_name = sender.get("first_name")
    if isinstance(username, str) and username:
        who = f"@{username}"
    elif isinstance(first_name, str) and first_name:
        who = first_name
    else:
        who = ""
    if who:
        return f"Requested by {who} in {source_label}"
    return f"Requested in {source_label}"


def format_channel_publication(
    record: dict, frontend_origin: str, *, attribution: str
) -> list[str]:
    """Render a completed investigation for publication in a channel.

    Same evidence-led summary as :func:`format_investigation_summary`
    (same verdict, same links, same honesty about failed / running
    records), plus the attribution footer naming who requested it
    and where. The channel is an audience, not a conversation:
    the publication carries the result, not a prompt for replies.
    """
    messages = format_investigation_summary(record, frontend_origin)
    if not messages:
        return messages
    first = messages[0].rstrip()
    if attribution and attribution not in first:
        first = f"{first}\n\n{attribution}"
    published = split_text(first) + messages[1:]
    return published


def format_group_publish_notice(
    *,
    mint: str,
    verdict: str,
    frontend_origin: str,
    investigation_id: str,
) -> str:
    """Short confirmation for a discussion group whose request was
    published to its linked channel.

    Names the destination (the linked channel) and the headline
    (mint + verdict) and links the canonical web report. It does
    not repeat the full summary — the channel post carries that.
    """
    lines = [
        "Published to the linked channel.",
        "",
        f"{mint} — {verdict}",
        "",
        f"Full report: {web_report_url(frontend_origin, investigation_id)}",
    ]
    return "\n".join(lines)


def format_assistant_reply(reply: str) -> list[str]:
    """Split an assistant reply into ≤4096-char Telegram messages."""
    return split_text(strip_markdown(reply))


def format_evidence_links(record: dict, frontend_origin: str) -> list[str]:
    """Evidence message(s) for the chat's current investigation."""
    mint = record.get("mint") or "unknown mint"
    investigation_id = record.get("investigation_id") or ""
    lines = [
        "Evidence",
        "",
        f"Mint: {mint}",
        f"Full report: {web_report_url(frontend_origin, investigation_id)}",
        f"Solscan: {solscan_token_url(mint)}",
    ]
    links = _evidence_links(record, frontend_origin)
    if links:
        lines.append("")
        for link in links[:10]:
            lines.append(f"- {link}")
    else:
        lines.append("")
        lines.append("No per-item evidence links were recorded for this report.")
    return split_text("\n".join(lines))


# -- alerts (delivery seam; detection is a separate workstream) -----------

# Monitoring trigger catalogue (monitoring-alerts-design.md §2.1).
# M4 (Signal A) is FORBIDDEN as a trigger: Signal A is
# INCONCLUSIVE and unvalidated. The formatter refuses to render an
# M4 alert so a forbidden trigger can never reach a user through
# this seam, even if a future detection worker mislabels one.
FORBIDDEN_ALERT_TRIGGERS = frozenset({"M4", "signal_a", "SIGNAL_A"})


def format_alert(alert_record: dict, frontend_origin: str) -> str:
    """Render one deterministic alert as a single Telegram message.

    ``alert_record`` shape (set by the future detection worker):
    ``trigger`` (e.g. ``"M1"``), ``title``, ``detail``,
    ``mint``, ``investigation_id`` (optional),
    ``evidence`` (list of ``{"label", "url"}``),
    ``occurred_at`` (ISO timestamp). The AI explains an alert; it
    never triggers one — this function only renders a record a
    deterministic condition already produced.

    Raises ``ValueError`` for a forbidden trigger (M4 / Signal A).
    """
    trigger = str(alert_record.get("trigger") or "")
    if trigger in FORBIDDEN_ALERT_TRIGGERS:
        raise ValueError(
            "refusing to render forbidden alert trigger "
            f"{trigger!r}: Signal A alerts are forbidden until "
            "Gate 1 (Signal A validation)"
        )
    title = alert_record.get("title") or "Tailproof alert"
    detail = alert_record.get("detail") or ""
    mint = alert_record.get("mint") or ""
    occurred_at = alert_record.get("occurred_at") or ""
    lines = ["Tailproof alert", "", str(title)]
    if detail:
        lines.extend(["", strip_markdown(str(detail))])
    if mint:
        lines.extend(["", f"Mint: {mint}", f"Solscan: {solscan_token_url(mint)}"])
    investigation_id = alert_record.get("investigation_id")
    if investigation_id:
        lines.append(
            "Report: "
            + web_report_url(frontend_origin, str(investigation_id))
        )
    evidence = alert_record.get("evidence") or []
    if isinstance(evidence, list) and evidence:
        lines.append("")
        lines.append("Evidence:")
        for item in evidence[:5]:
            if isinstance(item, dict):
                label = item.get("label") or "evidence"
                url = item.get("url") or ""
                lines.append(f"- {label}: {url}" if url else f"- {label}")
            elif isinstance(item, str):
                lines.append(f"- {item}")
    if occurred_at:
        lines.extend(["", f"Observed: {occurred_at}"])
    lines.extend(
        [
            "",
            "This alert fired on a deterministic condition. "
            "Ask me to explain it, or run /investigate <mint> "
            "for a fresh report.",
        ]
    )
    text = "\n".join(lines)
    if len(text) > MAX_TELEGRAM_MESSAGE:
        text = text[: MAX_TELEGRAM_MESSAGE - 3] + "..."
    return text
