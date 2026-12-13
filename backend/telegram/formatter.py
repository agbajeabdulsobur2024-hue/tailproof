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

# Product-wide Beginner/Professional (founder, 11 Dec 2026).
# Telegram cannot read the web preference (localStorage), so each
# chat carries its own mode on its session (/mode command); the
# formatter only renders the mode it is given and says so plainly.
# Beginner is the default. Same evidence and figures both modes.
TELEGRAM_MODE_NOTE = (
    "Telegram cannot read your web Beginner/Professional choice, "
    "so this chat has its own: send /mode beginner or "
    "/mode professional."
)


def parse_audience_mode(value) -> str:
    return "professional" if value == "professional" else "beginner"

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


def _plain_finding(finding: str) -> str | None:
    """One severity finding in plain words, or None (detail below
    still carries the original finding verbatim)."""
    f = finding.strip()
    if re.fullmatch(r"mint authority present", f, re.I):
        return "Someone can still create new tokens."
    if re.fullmatch(r"freeze authority present", f, re.I):
        return "Someone can still freeze people's tokens."
    m = re.match(r"largest non-vault account holds ([\d.]+)% of supply", f, re.I)
    if m:
        return f"One account holds {m.group(1)}% of all the tokens."
    m = re.match(r"top-10 non-vault holders hold ([\d.]+)%", f, re.I)
    if m:
        return f"The 10 biggest holders hold {m.group(1)}% of all the tokens between them."
    m = re.search(
        r"outflow-only flow among top traders \((\d+) of (\d+) traders, "
        r"(\$[\d,]+\.\d{2}) combined outflow",
        f,
        re.I,
    )
    if m:
        return (
            f"{m.group(1)} of the top {m.group(2)} traders only took money "
            f"out ({m.group(3)} in total; no time window was given)."
        )
    m = re.match(r"(creator|developer) holding ([\d.]+)%", f, re.I)
    if m:
        return f"The creator's wallet holds {m.group(2)}% of all the tokens."
    return None


def _plain_blind_spot(item: str, symbol: str | None) -> str:
    s = item.strip().rstrip(".")
    m = re.match(r"liquidity in the other (\d+) discovered pools", s, re.I)
    if m:
        return f"the money in the other {m.group(1)} trading pools"
    if re.fullmatch(r"liquidity in any discovered pool", s, re.I):
        return "the money in any trading pool"
    if "full attestation of the token's identity" in s.lower():
        return "full proof that this is the token it claims to be"
    if "whether this is the original" in s.lower():
        return (
            f"whether this is the original {symbol} or a copy"
            if symbol
            else "whether this is the original token or a copy"
        )
    if re.fullmatch(r"who holds this token", s, re.I):
        return "who holds this token"
    if "how many holders" in s.lower():
        return "how many holders there are"
    if "provider pool list is complete" in s.lower():
        return "whether we found every trading pool"
    if "transfer history" in s.lower():
        return "its transfer history"
    if "liquidity lock status" in s.lower():
        return "whether the pool money is locked so it cannot be taken out"
    if "deployer's total share" in s.lower():
        return "how much the creator holds in total"
    return s[:1].lower() + s[1:]


def _gist_lines(report: dict, conclusion: dict) -> list[str]:
    """The beginner gist (Michael feedback, 11 Dec 2026), mirroring
    web/lib/plainLanguage.ts deriveGist: plain headline, 2–3 why
    lines, blind spots, next step, assessment apart from verdict.
    Telegram is a single plain card — there is no Beginner /
    Professional toggle here; the full detail follows below and
    the web report carries the toggle. Presentation only: same
    structured conclusion, no new figure, no stronger claim."""
    identity = report.get("identity") if isinstance(report.get("identity"), dict) else {}
    symbol = identity.get("symbol") or identity.get("name") or "this token"
    assessment = str(conclusion.get("assessment") or "").strip()
    coverage = conclusion.get("coverage") if isinstance(conclusion.get("coverage"), dict) else {}
    measured = coverage.get("pools_measured")
    discovered = coverage.get("pools_discovered")
    headlines = {
        "High risk": f"Avoid {symbol} — the checks found serious risks.",
        "Elevated risk": f"Be very careful with {symbol} — the checks found risks.",
        "Caution advised": f"Take care with {symbol} — the checks found a risk.",
        "Inconclusive": f"We cannot call {symbol} safe or risky yet.",
        "No major risks identified within the checks completed": (
            f"No major risks were found in the checks that ran on {symbol}."
        ),
    }
    lines = ["The gist:", headlines.get(assessment, f"{symbol}: {assessment}.")]
    why: list[str] = []
    if isinstance(measured, int) and isinstance(discovered, int) and discovered > 0:
        if measured == 0:
            why.append(
                f"We could not measure any of the {discovered} trading pools "
                "we found, so there is no pool-money figure to trust."
            )
        elif measured >= discovered:
            why.append(f"We measured all {discovered} trading pools we found.")
        elif measured * 2 < discovered:
            why.append(
                f"We measured {measured} of {discovered} trading pools, "
                f"so most of {symbol} is still unseen."
            )
        elif measured * 2 == discovered:
            why.append(
                f"We measured {measured} of {discovered} trading pools, "
                "so the other half is still unseen."
            )
        else:
            why.append(
                f"We measured {measured} of {discovered} trading pools, "
                f"so part of {symbol} is still unseen."
            )
    rank = {"Material": 0, "Significant": 1}
    severity = [
        x for x in (conclusion.get("severity") or []) if isinstance(x, dict)
    ]
    severity.sort(key=lambda x: rank.get(str(x.get("severity_class")), 2))
    for item in severity:
        if len(why) >= 3:
            break
        if item.get("severity_class") == "Noting" and len(why) >= 2:
            break
        plain = _plain_finding(str(item.get("finding") or ""))
        if plain is None and item.get("severity_class") in (
            "Material",
            "Significant",
        ):
            # Unmapped serious finding: frame it plainly, never drop
            # it silently, never embellish it.
            finding = str(item.get("finding") or "").strip().rstrip(".")
            if finding:
                plain = (
                    "One serious check found: "
                    f"{finding[:1].lower()}{finding[1:]}."
                )
        if plain and plain not in why:
            why.append(plain)
    if len(why) < 3:
        reassuring = " ".join(
            str(x.get("text") or "")
            for x in (conclusion.get("reassuring") or [])
            if isinstance(x, dict)
        ).lower()
        if "mint authority is disabled" in reassuring and "freeze authority is disabled" in reassuring:
            why.append("Reassuring: no one can create or freeze tokens.")
        elif "mint authority is disabled" in reassuring:
            why.append("One check was reassuring: no one can create new tokens.")
        elif "freeze authority is disabled" in reassuring:
            why.append("One check was reassuring: no one can freeze people's tokens.")
    if len(why) < 2:
        why.append("The detail below shows every check, what it found, and what it could not prove.")
    lines.extend(f"- {line}" for line in why[:3])
    meaning = conclusion.get("meaning") if isinstance(conclusion.get("meaning"), dict) else {}
    blind: list[str] = []
    for item in meaning.get("not_established") or []:
        if isinstance(item, str) and item.strip():
            plain = _plain_blind_spot(item, identity.get("symbol"))
            if plain not in blind:
                blind.append(plain)
    for item in conclusion.get("unresolved") or []:
        if len(blind) >= 3:
            break
        if isinstance(item, str) and re.search(
            r"liquidity lock|deployer's total share", item, re.I
        ):
            plain = _plain_blind_spot(item, identity.get("symbol"))
            if plain not in blind:
                blind.append(plain)
    if blind:
        shown = blind[:3]
        if len(shown) == 1:
            joined = shown[0]
        elif len(shown) == 2:
            joined = f"{shown[0]} or {shown[1]}"
        else:
            joined = ", ".join(shown[:-1]) + f", or {shown[-1]}"
        extra = ", and more below" if len(blind) > len(shown) else ""
        lines.append(f"Blind spots — we still cannot see {joined}{extra}.")
    if assessment == "High risk":
        lines.append("Next step: avoid it unless new evidence removes those risks.")
    elif assessment in ("Elevated risk", "Caution advised"):
        if blind:
            lines.append("Next step: treat it as risky until the blind spots are closed.")
        else:
            lines.append(
                "Next step: treat it as risky — read the full detail "
                "before deciding."
            )
    elif isinstance(measured, int) and isinstance(discovered, int) and discovered > measured:
        lines.append("Next step: measure more of its trading pools, then check again.")
    else:
        lines.append("Next step: read what was not checked below before deciding.")
    verdict = str(report.get("verdict") or "")
    verdict_reason = str(report.get("verdict_reason") or "")
    if "insufficient" not in verdict.lower():
        verdict_plain = "the checks prove neither safety nor risk"
    elif re.search(r"retrieval failed|budget|partial", verdict_reason, re.I):
        verdict_plain = (
            "not enough evidence yet — some data could not be "
            "retrieved and coverage is partial"
        )
    elif measured == 0:
        verdict_plain = "not enough evidence on the pool money"
    elif (
        isinstance(measured, int)
        and isinstance(discovered, int)
        and measured < discovered
    ) or coverage.get("volume_complete") is False:
        verdict_plain = "not enough evidence yet — coverage is partial"
    else:
        verdict_plain = "not enough evidence yet"
    lines.append(f"Risk check: {assessment}. Evidence check: {verdict_plain}.")
    lines.append(
        "Full detail below. On the web report, Beginner shows this gist "
        "first and Professional opens the full evidence."
    )
    return lines


def _conclusion_block(report: dict, audience_mode: str = "beginner") -> list[str]:
    """Plain-English conclusion lines from a report's L1 conclusion.

    The summary message leads with the plain gist, then the
    conclusion Phase 1 built, rendered verbatim from
    ``report["conclusion"]`` — assessment, stance, summary,
    confidence, what was established / could not be established.
    No conclusion is ever composed here: a record whose report
    carries no conclusion yields no lines and the caller falls
    back to the pre-R5 verdict-led format.
    """
    conclusion = report.get("conclusion")
    if not isinstance(conclusion, dict):
        return []
    assessment = conclusion.get("assessment")
    summary = conclusion.get("summary")
    if not isinstance(assessment, str) or not assessment.strip():
        return []
    if not isinstance(summary, str) or not summary.strip():
        return []
    mode = parse_audience_mode(audience_mode)
    gist = _gist_lines(report, conclusion)
    lines = gist if mode == "beginner" else []
    lines.extend(["", "Full detail:", f"Conclusion: {assessment.strip()}"])
    stance = conclusion.get("stance")
    if isinstance(stance, str) and stance.strip():
        lines[-1] += f" — {stance.strip()}"
    lines.append("")
    lines.append(summary.strip())
    confidence = conclusion.get("confidence")
    if isinstance(confidence, dict):
        level = confidence.get("level")
        basis = confidence.get("basis")
        if isinstance(level, str) and level.strip():
            conf_line = f"Confidence: {level.strip()}"
            if isinstance(basis, str) and basis.strip():
                conf_line += f" — {basis.strip()}"
            lines.extend(["", conf_line])
    meaning = conclusion.get("meaning")
    if isinstance(meaning, dict):
        established = [
            s for s in (meaning.get("established") or [])
            if isinstance(s, str) and s.strip()
        ]
        if established:
            lines.append("")
            lines.append("What was established:")
            lines.extend(f"- {s.strip()}" for s in established[:4])
        not_established = [
            s for s in (meaning.get("not_established") or [])
            if isinstance(s, str) and s.strip()
        ]
        if not_established:
            lines.append("")
            lines.append("What could not be established:")
            lines.extend(f"- {s.strip()}" for s in not_established[:4])
    if mode == "professional":
        lines.extend(["", *gist])
    lines.extend(["", TELEGRAM_MODE_NOTE])
    return lines


def _next_steps_lines(report: dict) -> list[str]:
    """The §9 next steps from a report's ``next_steps`` JSON list.

    R5: the list ``build_report`` serialises (``"- <step>[ Blocker:
    <blocker>]"``) is rendered first, at most three steps. A record
    completed before L3 carries no ``next_steps`` key — that renders
    as one honest line, never a fabricated step.
    """
    raw = report.get("next_steps")
    steps: list[tuple[str, str | None]] = []
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, str):
                continue
            text = item[2:] if item.startswith("- ") else item
            text = text.strip()
            if not text:
                continue
            at = text.find(" Blocker: ")
            if at >= 0:
                steps.append(
                    (text[:at].strip(), text[at + len(" Blocker: "):].strip())
                )
            else:
                steps.append((text, None))
    if not steps:
        return [
            "",
            "No next steps were recorded for this check — "
            "open the full report.",
        ]
    lines = ["", "What to do next:"]
    for step, blocker in steps[:3]:
        lines.append(
            f"- {step}" + (f" (Blocker: {blocker})" if blocker else "")
        )
    return lines


def format_investigation_summary(
    record: dict, frontend_origin: str,
    audience_mode: str = "beginner",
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
    # R5: the summary leads with the L1 conclusion when the record
    # carries one (the API derives it at serve time for pre-L1
    # records, so Telegram readers get the same conclusion as the
    # web report). The verdict reason is then redundant — the
    # conclusion summary already carries it for an INSUFFICIENT
    # EVIDENCE verdict — so it is rendered only on the fallback
    # path, when no conclusion exists.
    report = record.get("report")
    report = report if isinstance(report, dict) else {}
    conclusion_lines = _conclusion_block(report, audience_mode)
    lines = ["Tailproof investigation", ""]
    if conclusion_lines:
        lines.extend(conclusion_lines)
        lines.append("")
        lines.append(f"Mint: {mint}")
        lines.append(f"Verdict: {verdict}")
    else:
        lines.extend([
            f"Mint: {mint}",
            f"Verdict: {verdict}",
            "",
            strip_markdown(str(verdict_reason)),
        ])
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
    # R5: the §9 next steps, from the report JSON when present —
    # one honest line when this record predates them.
    lines.extend(_next_steps_lines(report))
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
    record: dict, frontend_origin: str, *, attribution: str,
    audience_mode: str = "beginner",
) -> list[str]:
    """Render a completed investigation for publication in a channel.

    Same evidence-led summary as :func:`format_investigation_summary`
    (same verdict, same links, same honesty about failed / running
    records), plus the attribution footer naming who requested it
    and where. The channel is an audience, not a conversation:
    the publication carries the result, not a prompt for replies.
    """
    messages = format_investigation_summary(
        record, frontend_origin, audience_mode=audience_mode
    )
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
    conclusion: dict | None = None,
) -> str:
    """Short confirmation for a discussion group whose request was
    published to its linked channel.

    Names the destination (the linked channel) and the headline
    (mint + verdict) and links the canonical web report. It does
    not repeat the full summary — the channel post carries that.
    R5: when the investigation's L1 conclusion is passed in, the
    headline carries the assessment and stance instead of the bare
    verdict string, since the notice is often the only thing group
    members read.
    """
    headline = f"{mint} — {verdict}"
    if isinstance(conclusion, dict):
        assessment = conclusion.get("assessment")
        stance = conclusion.get("stance")
        if isinstance(assessment, str) and assessment.strip():
            headline = f"{mint} — {assessment.strip()}"
            if isinstance(stance, str) and stance.strip():
                headline += f": {stance.strip()}"
    lines = [
        "Published to the linked channel.",
        "",
        headline,
        "",
        f"Full report: {web_report_url(frontend_origin, investigation_id)}",
    ]
    return "\n".join(lines)


def format_assistant_reply(
    reply: str, audience_mode: str = "beginner"
) -> list[str]:
    """Split an assistant reply into ≤4096-char Telegram messages.

    The reply text itself is the assistant's, already worded for
    the mode (the worker passes the chat's mode to the assistant);
    the formatter adds only the honest mode note."""
    mode = parse_audience_mode(audience_mode)
    lead = (
        "The gist, in plain words:" if mode == "beginner"
        else "Full detail:"
    )
    return split_text(
        f"{lead}\n\n{strip_markdown(reply)}\n\n{TELEGRAM_MODE_NOTE}"
    )


def format_evidence_links(
    record: dict, frontend_origin: str,
    audience_mode: str = "beginner",
) -> list[str]:
    """Evidence message(s) for the chat's current investigation."""
    mint = record.get("mint") or "unknown mint"
    investigation_id = record.get("investigation_id") or ""
    mode = parse_audience_mode(audience_mode)
    lines = [
        "The proof (Evidence)" if mode == "beginner" else "Evidence",
        "",
        (
            "Every record behind the findings, so you can check "
            "it yourself."
            if mode == "beginner"
            else "Stored evidence entries for this investigation."
        ),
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


# Plain-English labels for the six monitoring condition types
# (backend/monitoring.py `validate_conditions`). R5: Telegram's
# /watch list renders these instead of the raw backend type names
# a beginner cannot read. Fixed map, no inference; an unknown type
# falls back to the raw type string, never a guessed label.
MONITOR_CONDITION_LABELS = {
    "liquidity_change_pct": "Boundary liquidity changes by at least",
    "price_change_pct": "Price changes by at least",
    "volume_change_pct": "First-24h volume changes by at least",
    "trade_count_change_pct": "Trade count changes by at least",
    "new_pool": "A new pool appears",
    "pool_lifecycle_change": "A pool vanishes or changes classification",
}


def describe_condition(condition: dict) -> str:
    """One plain-English line for a stored monitoring condition."""
    if not isinstance(condition, dict):
        return "unknown condition"
    label = MONITOR_CONDITION_LABELS.get(
        str(condition.get("type") or ""), str(condition.get("type") or "")
    )
    threshold = condition.get("threshold_pct")
    if isinstance(threshold, (int, float)):
        return f"{label} {threshold:g}%"
    return label


def format_alert(
    alert_record: dict, frontend_origin: str,
    audience_mode: str = "beginner",
) -> str:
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
    mode = parse_audience_mode(audience_mode)
    lines = [
        "Tailproof alert — what changed" if mode == "beginner"
        else "Tailproof alert",
        "",
        str(title),
    ]
    # R5: when the alert carries its follow-up investigation's
    # conclusion (set by compose_notification from the stored
    # follow-up record), it leads the alert — assessment + stance,
    # one line. Without a completed follow-up there is nothing to
    # lead with and the existing body stands alone.
    follow_up = alert_record.get("follow_up_conclusion")
    if isinstance(follow_up, dict):
        assessment = follow_up.get("assessment")
        stance = follow_up.get("stance")
        if isinstance(assessment, str) and assessment.strip():
            follow_line = f"What Tailproof found next: {assessment.strip()}"
            if isinstance(stance, str) and stance.strip():
                follow_line += f" — {stance.strip()}"
            lines.extend(["", follow_line])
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
    if isinstance(evidence, list):
        # IDs already named in the detail body are not repeated.
        evidence = [
            item for item in evidence
            if not (
                isinstance(item, dict)
                and item.get("url")
                and str(item["url"]) in str(detail)
            )
        ]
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
            "Tailproof alerts you. It never trades for you. "
            "Ask me to explain it, or run /investigate <mint> "
            "for a fresh report.",
        ]
    )
    text = "\n".join(lines)
    if len(text) > MAX_TELEGRAM_MESSAGE:
        text = text[: MAX_TELEGRAM_MESSAGE - 3] + "..."
    return text
