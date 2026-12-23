"""How good the internet connection is right now, measured only when an answer takes long: so XENIO can say "it is your connection" instead of
leaving you to guess (2026-12-23: on a phone's hotspot every step took a second, and it looked as if XENIO had become slow)."""

from __future__ import annotations

import asyncio
import time

SLOW_S = 0.35  # one round trip; at home it is 0.01-0.08 s
TRIES = 3


async def round_trip(host: str, port: int = 443, timeout: float = 5.0) -> float | None:
    """Seconds to open a connection (one round trip), the middle of three; None when it cannot be opened. Nothing is sent."""
    async def once() -> float | None:
        started = time.monotonic()
        try:
            _, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout)
        except (OSError, TimeoutError):
            return None
        took = time.monotonic() - started
        writer.close()
        return took

    took = sorted(t for t in await asyncio.gather(*(once() for _ in range(TRIES))) if t is not None)
    return took[len(took) // 2] if took else None


async def why_slow(host: str) -> str:
    """One short sentence when the connection is the reason, "" when it is not."""
    took = await round_trip(host)
    if took is None:
        return "No answer from the internet right now"
    return f"Slow internet right now: {took:.1f} s for each step" if took >= SLOW_S else ""
