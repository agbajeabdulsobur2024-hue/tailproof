"""Runtime configuration for Tailproof clients.

Values come from the environment only, read at runtime — never from
committed files. Inside this workspace CoinGecko requests go through
the registered helper (no key in the environment needed); standalone
use sets ``COINGECKO_API_KEY``. The Solana RPC endpoint is public and
keyless.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class TailproofConfig:
    """Resolved client configuration (no secrets stored here)."""

    coingecko_use_helper: bool
    solana_rpc_url: str
    accounting_path: Path | None
    helper_path: str = (
        "/home/hatch/workspace/custom-connectors/custom.coingecko/bin/coingecko.py"
    )


def load_config() -> TailproofConfig:
    """Build configuration from the environment.

    ``COINGECKO_API_KEY`` present → standalone direct transport;
    absent → helper transport (registered custom.coingecko connection).
    ``TAILPROOF_ACCOUNTING_PATH`` optionally persists request counts.
    """
    accounting = os.environ.get("TAILPROOF_ACCOUNTING_PATH")
    return TailproofConfig(
        coingecko_use_helper=not (
            os.environ.get("COINGECKO_API_KEY") or ""
        ).strip(),
        solana_rpc_url=os.environ.get(
            "SOLANA_RPC_URL", "https://api.mainnet-beta.solana.com"
        ),
        accounting_path=Path(accounting) if accounting else None,
    )
