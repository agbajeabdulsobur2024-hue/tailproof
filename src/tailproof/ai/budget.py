"""Prompt-size budgeting for the Groq free tier (6 Dec 2026).

Root cause (ACCEPTANCE_RUN_3 §5): the deployed app's follow-up
completion requests exceed Groq's 8,000 tokens-per-minute ceiling
for ``openai/gpt-oss-120b`` and Groq rejects them with HTTP 413
"Request too large … on tokens per minute". A 413 is NOT
retryable by waiting — the same request fails again — and only
429s are retried. The health probe (``GET /models``) is token-free,
so it cannot detect a prompt-size problem.

The numbers below are the single home of the budgets. They are
stdlib-only (no tiktoken — no new dependency) and deliberately
conservative: token counts are ESTIMATES from a chars/4 heuristic,
calibrated against the one observed live data point (4 Dec 2026:
round 1 used 1,955 tokens for a ~7,100-char prompt, ~3.6
chars/token — the heuristic slightly UNDERestimates, so the
ceilings sit well below the 8,000/min limit).

- Per-call ceiling (5,000 est. tokens): one ``complete`` request
  must fit on its own. Enforced by the provider before any HTTP
  call is spent.
- Per-turn budget (6,000 est. tokens): a tool-calling turn sends
  two or more rounds inside one minute, and Groq's limit is per
  MINUTE, not per request — round 1 + round 2 must fit together.
  Enforced by the tool loop across its rounds.
- Tool-result feedback (4,000 chars per result, 6,000 chars per
  round): what the loop feeds back into the next round.
"""

from __future__ import annotations

import json
import math

__all__ = [
    "CHARS_PER_TOKEN",
    "GROQ_TOKENS_PER_MINUTE",
    "MAX_PROMPT_TOKENS_PER_CALL",
    "MAX_PROMPT_TOKENS_PER_TURN",
    "MAX_TOOL_RESULTS_CHARS_PER_ROUND",
    "MAX_TOOL_RESULT_CHARS",
    "estimate_prompt_tokens",
]

# Groq free-tier ceiling for openai/gpt-oss-120b (tokens per minute).
GROQ_TOKENS_PER_MINUTE = 8000

# Chars-per-token heuristic for the estimate. Calibrated against
# the 4 Dec 2026 live observation (1,955 tokens / ~7,100 chars
# ≈ 3.6 chars/token): 4 slightly underestimates, so the ceilings
# below carry margin for tokeniser variance (base58 addresses
# tokenise denser than prose).
CHARS_PER_TOKEN = 4

# One complete() request must fit on its own (62% of the minute
# budget): a single request above this cannot succeed even alone.
MAX_PROMPT_TOKENS_PER_CALL = 5000

# All complete() requests in one tool-loop turn, summed (75% of
# the minute budget): a tool-calling turn sends round 1 + round 2
# inside one minute, and the limit is per minute. The remaining
# 25% covers tokeniser variance and the model's reply tokens.
MAX_PROMPT_TOKENS_PER_TURN = 6000

# One tool result fed back into the next round (~1,000 est. tokens).
MAX_TOOL_RESULT_CHARS = 4000

# All tool results fed back in one round, combined (~1,250 est. tokens).
MAX_TOOL_RESULTS_CHARS_PER_ROUND = 5000


def _message_chars(message: dict) -> int:
    """Characters a message contributes to the request."""
    if not isinstance(message, dict):
        return 0
    chars = 0
    content = message.get("content", "")
    if isinstance(content, dict):
        chars += len(json.dumps(content, default=str))
    elif content is not None:
        chars += len(str(content))
    calls = message.get("tool_calls") or []
    chars += len(json.dumps(calls, default=str))
    if message.get("name"):
        chars += len(str(message["name"]))
    return chars


def estimate_prompt_tokens(
    messages: list[dict] | None, tools: list[dict] | None = None
) -> int:
    """Estimated prompt tokens for a chat-completions request.

    Stdlib-only chars/4 heuristic over message contents (including
    serialised tool calls), role names excluded, plus the JSON of
    the offered tool schemas — schemas ride in the request and
    count toward the minute budget. Always at least 1. This is an
    ESTIMATE for admission control, never a billing count.
    """
    chars = sum(_message_chars(m) for m in (messages or []))
    if tools:
        chars += len(json.dumps(tools, default=str))
    return max(1, math.ceil(chars / CHARS_PER_TOKEN))
