"""GeckoTerminal provider: keyless second source for the pool list.

Route 3 — the free keyless GeckoTerminal token->pools endpoint as
a cross-check of the CoinGecko pool list. Zero CoinGecko cost.
See :mod:`tailproof.providers.geckoterminal.client`.
"""

from .client import (
    BASE_URL,
    PAGE_SIZE,
    GeckoTerminalClient,
    GeckoTerminalPool,
    GeckoTerminalPoolsResult,
    compare_pool_lists,
    parse_token_pool,
)

__all__ = [
    "BASE_URL",
    "PAGE_SIZE",
    "GeckoTerminalClient",
    "GeckoTerminalPool",
    "GeckoTerminalPoolsResult",
    "compare_pool_lists",
    "parse_token_pool",
]
