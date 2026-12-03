"""Population construction for Tailproof Signal A.

Route A (Old Faithful one-day test, 1 Oct 2026) lives here:
``pumpswap.decode_block`` extracts PumpSwap ``create_pool`` records
from historical Solana blocks. The frozen population frame is
creation events; cohorts are by pool creation; the unit is the pool.
"""

from tailproof.population.pumpswap import (
    CREATE_POOL_DISCRIMINATOR,
    PUMPSWAP_PROGRAM,
    CreatePoolRecord,
    decode_block,
    decode_transaction,
)

__all__ = [
    "CREATE_POOL_DISCRIMINATOR",
    "PUMPSWAP_PROGRAM",
    "CreatePoolRecord",
    "decode_block",
    "decode_transaction",
]
