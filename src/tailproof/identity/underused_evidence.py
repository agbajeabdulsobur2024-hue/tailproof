"""Underused-evidence facts (insight-08): §10 facts + disclaimers.

Builds the four insight-08 reads' facts in exactly the
:func:`tailproof.report._risk_fact` shape — ``id`` / ``subject`` /
``classification`` / ``value`` / ``address`` / ``evidence`` /
``observed_at_utc`` / ``means`` / ``does_not_establish`` — so the
merge coordinator can append them to the report's ``risk_facts``
list and render them with the existing §10 loop, with no change
to the loop itself.

Wiring points for the coordinator (no file is edited by this
lane — see the implement report):

- ``src/tailproof/report.py`` ``build_report``: four new optional
  keyword arguments (``token_extensions``, ``top_trader_flow``,
  ``dev_holding``, ``wash_tape``), each the record its
  ``tailproof.identity`` resolver returns (or None when the read
  did not run). After the ``_build_risk_facts(...)`` call, append
  ``build_underused_evidence_facts(..., generated_at=generated_at)``
  to ``risk_facts``; add the ``UNDERUSED_EVIDENCE_DISCLAIMER``
  line to the §10 intro; store the four records verbatim in the
  report JSON ``data`` under ``underused_evidence``. The existing
  forbidden-verdict assertion then covers these facts too.
- ``src/tailproof/service.py``: four new ``_collect_*`` helpers
  following the ``_collect_transfer_trace`` pattern (never raise;
  a failed lookup is a record with the status and reason stated),
  called in the investigation flow and passed to ``build_report``.
  The CoinGecko reads go through ``CoinGeckoClient._request``
  (rate limiting, retries, per-request accounting) — a public
  ``get_onchain_json(path)`` passthrough on the client may
  replace the private access at merge time.
- ``web/components/ReportView.tsx``: no change needed — it
  already renders ``report.risk_facts`` generically.

Language rule (enforced by tests): no fact string contains any
of the §10 forbidden phrases — no score / tier / severity / safe
/ scam / buy / sell / avoid / recommend wording, and no
``FORBIDDEN_VERDICTS`` entry. Trader directions are therefore
phrased as inflow / outflow, never buy / sell. The disclaimer
states the limit in the negative — passing the checks does not
prove a token risk-free — and introduces no verdict language of
its own. No fact here changes any verdict: there is no verdict
in this section.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

__all__ = [
    "UNDERUSED_EVIDENCE_DISCLAIMER",
    "UNDERUSED_EVIDENCE_FACT_IDS",
    "build_underused_evidence_facts",
    "render_underused_evidence_markdown",
]

# Written disclaimer for the report, consistent with the existing
# line "no risk conclusion is drawn": it states the limit in the
# negative and introduces no verdict language.
UNDERUSED_EVIDENCE_DISCLAIMER = (
    "Passing these checks does not prove a token is risk-free: "
    "they state what was measured, and draw no risk conclusion."
)

UNDERUSED_EVIDENCE_FACT_IDS = (
    "token_extensions",
    "top_trader_flow",
    "dev_holding",
    "wash_tape",
)

_AUDITED_ORDER = (
    "permanent_delegate",
    "transfer_hook",
    "transfer_fee_config",
    "default_account_state",
)

_AUDITED_LABELS = {
    "permanent_delegate": "permanent delegate",
    "transfer_hook": "transfer hook",
    "transfer_fee_config": "transfer fee",
    "default_account_state": "default account state",
}


def _fmt_usd(value) -> str | None:
    """A USD figure for reading: $13,858.43 (2 decimals)."""
    if value is None:
        return None
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return str(value)
    return f"${amount:,.2f}"


def _fact(
    *, fact_id, subject, classification, value, evidence, observed_at,
    means, does_not_establish, address=None,
) -> dict:
    return {
        "id": fact_id,
        "subject": subject,
        "classification": classification,
        "value": value,
        "address": address,
        "evidence": evidence,
        "observed_at_utc": observed_at,
        "means": means,
        "does_not_establish": does_not_establish,
    }


def _observed_at(record, generated_at: str) -> str:
    if isinstance(record, dict):
        observed = record.get("observed_at_utc")
        if isinstance(observed, str) and observed:
            return observed
    return generated_at


def _unknown_fact(
    *, fact_id, subject, value, evidence, generated_at, means,
    does_not_establish, record=None,
) -> dict:
    return _fact(
        fact_id=fact_id,
        subject=subject,
        classification="UNKNOWN",
        value=value,
        evidence=evidence,
        observed_at=_observed_at(record, generated_at),
        means=means,
        does_not_establish=does_not_establish,
    )


# -- (a) Token-2022 extensions ----------------------------------------


def _extension_state_text(name: str, entry: dict) -> str:
    """One audited extension's value fragment: present / absent."""
    label = _AUDITED_LABELS[name]
    if not entry.get("present"):
        if entry.get("state") == "unmeasurable":
            return f"{label}: unmeasurable ({entry.get('reason')})"
        return f"{label}: absent"
    details = entry.get("details") or {}
    if name == "transfer_fee_config":
        newer = details.get("newer_transfer_fee") or {}
        bps = newer.get("transfer_fee_basis_points")
        if bps is None:
            return f"{label}: present (fee details not parsed)"
        return f"{label}: present ({bps} basis points, {bps / 100:.2f}%)"
    if name == "permanent_delegate":
        delegate = details.get("delegate")
        if delegate:
            return f"{label}: present (`{delegate}`)"
        return f"{label}: present (no delegate address set)"
    if name == "transfer_hook":
        program = details.get("program_id")
        if program:
            return f"{label}: present (program `{program}`)"
        return f"{label}: present (no hook program set)"
    if name == "default_account_state":
        return f"{label}: present ({details.get('state')})"
    return f"{label}: present"


def _extension_means_text(name: str, entry: dict) -> str:
    """What one audited extension's state means, in plain words."""
    if not entry.get("present"):
        return {
            "permanent_delegate": (
                "No address can move or burn tokens from any holder "
                "through a permanent delegate."
            ),
            "transfer_hook": "No program is called on transfer.",
            "transfer_fee_config": "No fee is taken on transfer.",
            "default_account_state": (
                "New token accounts do not start frozen."
            ),
        }[name]
    details = entry.get("details") or {}
    if name == "permanent_delegate":
        delegate = details.get("delegate")
        if delegate:
            return (
                f"The permanent delegate `{delegate}` can move or "
                "burn tokens from any holder."
            )
        return (
            "A permanent delegate is configured, but no delegate "
            "address is set."
        )
    if name == "transfer_hook":
        program = details.get("program_id")
        if program:
            return f"Every transfer calls the program `{program}`."
        return (
            "A transfer hook is configured, but no hook program "
            "is set."
        )
    if name == "transfer_fee_config":
        newer = details.get("newer_transfer_fee") or {}
        bps = newer.get("transfer_fee_basis_points")
        if bps is None:
            return (
                "A transfer fee is configured, but the fee details "
                "were not parsed."
            )
        return (
            f"Transfers carry a fee of {bps} basis points "
            f"({bps / 100:.2f}%) under the newer fee schedule."
        )
    if name == "default_account_state":
        state = details.get("state")
        if state == "frozen":
            return "New token accounts start frozen."
        if state == "initialized":
            return "New token accounts start initialized (not frozen)."
        if state == "uninitialized":
            return "New token accounts start uninitialized."
        return "A default account state is configured."
    return ""


def _token_extensions_fact(record, generated_at: str) -> dict:
    evidence = "Solana RPC `getAccountInfo`"
    if isinstance(record, dict) and record.get("mint"):
        evidence = (
            "Solana RPC `getAccountInfo` for "
            f"`{record['mint']}`"
        )
    if record is None:
        return _unknown_fact(
            fact_id="token_extensions",
            subject="Token-2022 extensions",
            value=(
                "UNKNOWN — no Token-2022 extensions lookup ran in "
                "this check."
            ),
            evidence=evidence,
            generated_at=generated_at,
            means=(
                "Nothing is established about the mint's "
                "Token-2022 extensions."
            ),
            does_not_establish=(
                "An unrun lookup is not evidence that any "
                "extension is present or absent."
            ),
        )
    status = record.get("status")
    if status in ("failed", "not_attempted"):
        return _unknown_fact(
            fact_id="token_extensions",
            subject="Token-2022 extensions",
            value=(
                "UNKNOWN — the extensions lookup "
                f"{'failed' if status == 'failed' else 'did not run'}"
                f" ({record.get('error')})."
            ),
            evidence=evidence,
            generated_at=generated_at,
            means=(
                "Nothing is established about the mint's "
                "Token-2022 extensions."
            ),
            does_not_establish=(
                "A failed or unrun lookup is not evidence that any "
                "extension is present or absent."
            ),
            record=record,
        )
    if record.get("program") == "spl-token":
        return _fact(
            fact_id="token_extensions",
            subject="Token-2022 extensions",
            classification="VERIFIED",
            value=(
                "Not applicable — the mint uses the SPL Token "
                "program, which defines no extensions."
            ),
            evidence=evidence,
            observed_at=_observed_at(record, generated_at),
            means=(
                "This mint is a standard SPL Token mint: the "
                "Token-2022 extension mechanism does not apply "
                "to it."
            ),
            does_not_establish=(
                "This does not establish anything about the mint "
                "or freeze authorities — those are the separate "
                "authority facts."
            ),
        )
    audited = record.get("audited") or {}
    states = " ".join(
        _extension_state_text(name, audited.get(name) or {})
        + ";"
        for name in _AUDITED_ORDER
    )
    others = [
        (entry.get("name") or "").replace("_", " ")
        for entry in record.get("extensions") or []
        if entry.get("type") not in (1, 6, 9, 13)
    ]
    others_text = (
        "other extensions present: " + ", ".join(others)
        if others
        else "other extensions present: none"
    )
    if status == "incomplete":
        return _unknown_fact(
            fact_id="token_extensions",
            subject="Token-2022 extensions",
            value=(
                f"{states} {others_text}. The audit did not "
                f"complete ({record.get('error')})."
            ),
            evidence=evidence,
            generated_at=generated_at,
            means=(
                "The extensions read before the truncation point "
                "are established; nothing is established about "
                "the extensions past it."
            ),
            does_not_establish=(
                "A truncated read is not evidence that any "
                "extension is present or absent."
            ),
            record=record,
        )
    means = " ".join(
        _extension_means_text(name, audited.get(name) or {})
        for name in _AUDITED_ORDER
    )
    return _fact(
        fact_id="token_extensions",
        subject="Token-2022 extensions",
        classification="VERIFIED",
        value=f"{states} {others_text}",
        evidence=evidence,
        observed_at=_observed_at(record, generated_at),
        means=means,
        does_not_establish=(
            "This audit covers only the four extensions named "
            "above; other extensions on the mint are listed, not "
            "assessed. An absent extension states only that the "
            "mint account carries no such extension — it does not "
            "establish how the mint's other authorities are held, "
            "or that transfers cannot be restricted by other means."
        ),
    )


# -- (b) Top-trader flow ----------------------------------------------


def _top_trader_flow_fact(record, generated_at: str) -> dict:
    evidence = "CoinGecko top_traders endpoint"
    if isinstance(record, dict) and record.get("mint"):
        evidence = (
            "CoinGecko GET /onchain/networks/solana/tokens/"
            f"{record['mint']}/top_traders"
        )
    if record is None:
        return _unknown_fact(
            fact_id="top_trader_flow",
            subject="Top-trader flow",
            value="UNKNOWN — no top-trader lookup ran in this check.",
            evidence=evidence,
            generated_at=generated_at,
            means="Nothing is established about top-trader flow.",
            does_not_establish=(
                "An unrun lookup is not evidence about any "
                "trader's flow."
            ),
        )
    status = record.get("status")
    if status == "blocked":
        return _unknown_fact(
            fact_id="top_trader_flow",
            subject="Top-trader flow",
            value=(
                "UNKNOWN — the top-traders endpoint is not "
                "available on the current CoinGecko plan "
                f"(HTTP {record.get('http_status')}); no trader "
                "flow is reported."
            ),
            evidence=evidence,
            generated_at=generated_at,
            means="Nothing is established about top-trader flow.",
            does_not_establish=(
                "An unavailable endpoint is not evidence about any "
                "trader's flow."
            ),
            record=record,
        )
    if status in ("failed", "not_attempted"):
        return _unknown_fact(
            fact_id="top_trader_flow",
            subject="Top-trader flow",
            value=(
                "UNKNOWN — the top-trader lookup "
                f"{'failed' if status == 'failed' else 'did not run'}"
                f" ({record.get('error')})."
            ),
            evidence=evidence,
            generated_at=generated_at,
            means="Nothing is established about top-trader flow.",
            does_not_establish=(
                "A failed or unrun lookup is not evidence about any "
                "trader's flow."
            ),
            record=record,
        )
    count = record.get("trader_count") or 0
    outflow = record.get("outflow_only") or []
    both = record.get("both_direction_count") or 0
    if count == 0:
        value = (
            "0 traders returned — the source returned an empty "
            "trader list."
        )
        means = (
            "The source returned no traders for this mint, so no "
            "trader flow is reported."
        )
    else:
        if outflow:
            parts = []
            for trader in outflow:
                balance = trader.get("token_balance")
                balance_text = (
                    f"balance {balance} tokens"
                    if balance is not None
                    else "no balance reported"
                )
                usd = _fmt_usd(trader.get("sell_usd"))
                parts.append(
                    f"`{trader['address']}` "
                    f"({trader['sell_count']} outflow trades"
                    + (f", {usd}" if usd else "")
                    + f", {balance_text})"
                )
            value = (
                f"{count} traders returned; "
                f"{len(outflow)} of {count} show outflow-only flow "
                "(0 inflow trades): " + "; ".join(parts) + ". "
                f"The remaining {both} show both inflow and outflow "
                "trades. The source states no time window for these "
                "totals."
            )
        else:
            value = (
                f"{count} traders returned; none shows outflow-only "
                "flow: every returned trader has at least one "
                "inflow trade. The source states no time window "
                "for these totals."
            )
        means = (
            "Outflow-only flow means the trader's returned totals "
            "show outflow trades and no inflow trades. "
            f"{len(outflow)} of {count} returned traders fit that "
            "description."
        )
    return _fact(
        fact_id="top_trader_flow",
        subject="Top-trader flow",
        classification="OBSERVED",
        value=value,
        evidence=evidence,
        observed_at=_observed_at(record, generated_at),
        means=means,
        does_not_establish=(
            "This does not establish that these traders have "
            "exited, that the outflow was coordinated, or that any "
            "other trader will follow. The totals are lifetime "
            "totals as returned; the source states no time window, "
            "and the ranking is the source's own."
        ),
    )


# -- (c) Developer holding --------------------------------------------


def _dev_holding_fact(record, generated_at: str) -> dict:
    evidence = "CoinGecko pool info endpoint"
    if isinstance(record, dict) and record.get("pool"):
        evidence = (
            "CoinGecko GET /onchain/networks/solana/pools/"
            f"{record['pool']}/info"
        )
    if record is None:
        return _unknown_fact(
            fact_id="dev_holding",
            subject="Developer holding",
            value=(
                "UNKNOWN — no developer-holding lookup ran in this "
                "check."
            ),
            evidence=evidence,
            generated_at=generated_at,
            means="Nothing is established about the developer holding.",
            does_not_establish=(
                "An unrun lookup is not evidence of any particular "
                "holding."
            ),
        )
    status = record.get("status")
    if status == "blocked":
        return _unknown_fact(
            fact_id="dev_holding",
            subject="Developer holding",
            value=(
                "UNKNOWN — the pool info endpoint is not available "
                "on the current CoinGecko plan "
                f"(HTTP {record.get('http_status')}); no developer "
                "holding is reported."
            ),
            evidence=evidence,
            generated_at=generated_at,
            means="Nothing is established about the developer holding.",
            does_not_establish=(
                "An unavailable endpoint is not evidence of any "
                "particular holding."
            ),
            record=record,
        )
    if status in ("failed", "not_attempted"):
        return _unknown_fact(
            fact_id="dev_holding",
            subject="Developer holding",
            value=(
                "UNKNOWN — the developer-holding lookup "
                f"{'failed' if status == 'failed' else 'did not run'}"
                f" ({record.get('error')})."
            ),
            evidence=evidence,
            generated_at=generated_at,
            means="Nothing is established about the developer holding.",
            does_not_establish=(
                "A failed or unrun lookup is not evidence of any "
                "particular holding."
            ),
            record=record,
        )
    if not record.get("developer_holding_known"):
        return _unknown_fact(
            fact_id="dev_holding",
            subject="Developer holding",
            value=(
                "UNKNOWN — CoinGecko pool info returned no "
                "developer holding figure for this pool; the field "
                "is absent, not zero."
            ),
            evidence=evidence,
            generated_at=generated_at,
            means="Nothing is established about the developer holding.",
            does_not_establish=(
                "An absent field is not evidence of a zero holding, "
                "or of any particular holding."
            ),
            record=record,
        )
    pct = record["developer_holding_percentage"]
    address = record.get("developer_address") or "address not reported"
    return _fact(
        fact_id="dev_holding",
        subject="Developer holding",
        classification="OBSERVED",
        value=(
            f"{pct:.2f}% of supply held by the developer address "
            f"`{address}`."
        ),
        evidence=evidence,
        observed_at=_observed_at(record, generated_at),
        means=(
            "The developer address reported by CoinGecko holds "
            f"{pct:.2f}% of the token supply as reported at the "
            "observation time."
        ),
        does_not_establish=(
            "This does not establish what the developer holds in "
            "other wallets, or that the reported address is the "
            "token's creator: the source does not state how the "
            "developer address is identified. A holding figure is "
            "reported as returned; an absent field would be "
            "reported as unknown, never as zero."
        ),
    )


# -- (d) Pool-trade flow (wash-trade tape) ----------------------------


def _wash_tape_fact(record, generated_at: str) -> dict:
    evidence = "GeckoTerminal pool trades endpoint (keyless)"
    if isinstance(record, dict) and record.get("pool"):
        evidence = (
            "GeckoTerminal GET /api/v2/networks/solana/pools/"
            f"{record['pool']}/trades (keyless)"
        )
    if record is None:
        return _unknown_fact(
            fact_id="wash_tape",
            subject="Recent pool-trade flow (wash-trade tape)",
            value=(
                "UNKNOWN — no pool-trade flow lookup ran in this "
                "check."
            ),
            evidence=evidence,
            generated_at=generated_at,
            means=(
                "Nothing is established about recent pool-trade flow."
            ),
            does_not_establish=(
                "An unrun lookup is not evidence about any trading "
                "pattern."
            ),
        )
    status = record.get("status")
    if status in ("failed", "not_attempted"):
        return _unknown_fact(
            fact_id="wash_tape",
            subject="Recent pool-trade flow (wash-trade tape)",
            value=(
                "UNKNOWN — the pool-trade flow lookup "
                f"{'failed' if status == 'failed' else 'did not run'}"
                f" ({record.get('error')})."
            ),
            evidence=evidence,
            generated_at=generated_at,
            means=(
                "Nothing is established about recent pool-trade flow."
            ),
            does_not_establish=(
                "A failed or unrun lookup is not evidence about any "
                "trading pattern."
            ),
            record=record,
        )
    count = record.get("trade_count") or 0
    if count == 0:
        return _fact(
            fact_id="wash_tape",
            subject="Recent pool-trade flow (wash-trade tape)",
            classification="OBSERVED",
            value=(
                "0 trades returned — no flow to assess in the most "
                "recent page."
            ),
            evidence=evidence,
            observed_at=_observed_at(record, generated_at),
            means=(
                "Nothing is established about recent pool-trade flow "
                "from an empty page."
            ),
            does_not_establish=(
                "An empty page is not evidence of no trading: the "
                "pool may be inactive, or the response may be "
                "transient."
            ),
        )
    wallets = record.get("wallet_count") or 0
    both = record.get("both_direction_wallets") or 0
    bands = record.get("alternation_counts") or {}
    at_least_2 = bands.get("at_least_2") or 0
    top = record.get("top_wallets") or []
    start = record.get("window_start_utc")
    end = record.get("window_end_utc")
    if top:
        most = top[0]
        most_text = (
            f" (most: {most['alternations']} changes over "
            f"{most['trade_count']} trades)"
        )
    else:
        most_text = ""
    value = (
        f"{count} recent trades ({start} to {end}) from {wallets} "
        f"wallets; {both} wallets traded in both directions; "
        f"{at_least_2} wallets changed direction at least twice"
        f"{most_text}. Wash trading is not established by this "
        "pattern."
    )
    return _fact(
        fact_id="wash_tape",
        subject="Recent pool-trade flow (wash-trade tape)",
        classification="OBSERVED",
        value=value,
        evidence=evidence,
        observed_at=_observed_at(record, generated_at),
        means=(
            "Two-sided flow is common in this window: "
            f"{both} of {wallets} wallets traded in both directions."
        ),
        does_not_establish=(
            "This does not establish wash trading. Pool trade "
            "records carry one signer per trade and no counterparty, "
            "so self-trading cannot be established from them; "
            "alternating direction is also produced by ordinary "
            "active trading, so the pattern cannot separate wash "
            "trading from normal flow. A wash-trade finding would "
            "need counterparty-level evidence, which this read does "
            "not have."
        ),
    )


# -- assembly -----------------------------------------------------------


def build_underused_evidence_facts(
    *, token_extensions=None, top_trader_flow=None, dev_holding=None,
    wash_tape=None, generated_at: str,
) -> list[dict]:
    """Build the four insight-08 §10 facts from their records.

    Each argument is the record its resolver returns, or None when
    the read did not run — a missing read renders as an UNKNOWN
    fact with the reason, never a crash and never a guessed value.
    ``generated_at`` is the report's generation time; a record's
    own ``observed_at_utc`` is used when it has one. The facts
    are returned in lane order: extensions, top-trader flow,
    developer holding, pool-trade flow.
    """
    if not isinstance(generated_at, str) or not generated_at:
        generated_at = datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
    return [
        _token_extensions_fact(token_extensions, generated_at),
        _top_trader_flow_fact(top_trader_flow, generated_at),
        _dev_holding_fact(dev_holding, generated_at),
        _wash_tape_fact(wash_tape, generated_at),
    ]


def render_underused_evidence_markdown(
    facts, *, include_disclaimer: bool = True,
) -> list[str]:
    """Render the facts as §10 Markdown blocks (same shape as the
    existing §10 loop), preceded by the written disclaimer when
    ``include_disclaimer`` is set."""
    lines: list[str] = []
    if include_disclaimer:
        lines.append(UNDERUSED_EVIDENCE_DISCLAIMER)
        lines.append("")
    for fact in facts:
        value_text = fact["value"]
        if fact.get("address"):
            value_text += f" (`{fact['address']}`)"
        lines.append(f"### {fact['subject']}")
        lines.append("")
        lines.append(f"- Classification: **{fact['classification']}**")
        lines.append(f"- Value: {value_text}")
        lines.append(
            f"- Evidence: {fact['evidence']} (observed "
            f"{fact['observed_at_utc']})"
        )
        lines.append(f"- What this means: {fact['means']}")
        lines.append(
            "- What this does not establish: "
            f"{fact['does_not_establish']}"
        )
        lines.append("")
    return lines
