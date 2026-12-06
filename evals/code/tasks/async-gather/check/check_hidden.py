import asyncio
import time

from fetcher import fetch_all

started = time.monotonic()
got = asyncio.run(fetch_all(list(range(12))))
took = time.monotonic() - started
assert [g["id"] for g in got] == list(range(12)), got
assert took < 0.5, f"not concurrent: {took:.2f}s"
assert asyncio.run(fetch_all([])) == []
