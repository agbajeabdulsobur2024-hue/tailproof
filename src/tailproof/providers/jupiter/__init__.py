"""Jupiter provider: keyless exit quotes (Swap API v1).

See :mod:`tailproof.providers.jupiter.client`.
"""

from .client import (
    BASE_URL,
    DEFAULT_SLIPPAGE_BPS,
    QUOTE_PATH,
    WSOL_DECIMALS,
    WSOL_MINT,
    JupiterClient,
    JupiterError,
    JupiterQuote,
    TransportError,
    parse_quote_response,
)

__all__ = [
    "BASE_URL",
    "DEFAULT_SLIPPAGE_BPS",
    "QUOTE_PATH",
    "WSOL_DECIMALS",
    "WSOL_MINT",
    "JupiterClient",
    "JupiterError",
    "JupiterQuote",
    "TransportError",
    "parse_quote_response",
]
