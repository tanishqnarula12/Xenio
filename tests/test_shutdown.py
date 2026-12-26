"""Closing XENIO always ends the process (app/shutdown.py), also with Reflex at work or a part that will not stop."""

from __future__ import annotations

import asyncio
import subprocess
import sys
import textwrap
import time
from pathlib import Path

from app import host, shutdown
from tests.where import WINDOWS

ROOT = Path(__file__).resolve().parents[1]


async def test_a_task_that_swallows_the_first_cancel_is_asked_again():
    asked = []

    async def stubborn():
        while True:
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                asked.append(1)
                if len(asked) >= 2:
                    raise

    task = asyncio.ensure_future(stubborn())
    await asyncio.sleep(0)
    assert await shutdown.cancel_all([task], within=3) == [] and len(asked) == 2


async def test_a_task_that_never_ends_does_not_hold_the_quit():
    stop = False

    async def never():
        while not stop:
            try:
                await asyncio.sleep(0.05)
            except asyncio.CancelledError:
                pass

    task = asyncio.ensure_future(never())
    await asyncio.sleep(0)
    began = time.monotonic()
    assert await shutdown.cancel_all([task], within=0.5) == [task]
    assert time.monotonic() - began < 2
    stop = True
    await task


def test_the_process_ends_within_the_limit_with_a_stuck_thread_and_its_child():
    """What happened: a worker thread never returned, so Python waited for it for good after "XENIO stopped"."""
    code = textwrap.dedent("""
        import subprocess, sys, threading, time
        from app import shutdown
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        print(child.pid, flush=True)
        threading.Thread(target=time.sleep, args=(60,)).start()  # not a daemon: a normal exit waits for it
        shutdown.arm(0.5)
    """)
    began = time.monotonic()
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0 and time.monotonic() - began < 15
    time.sleep(0.2)
    pid = int(out.stdout.split()[0])  # its child went too
    assert pid not in host.parents() if WINDOWS else subprocess.run(["/bin/ps", "-p", str(pid)], capture_output=True).returncode != 0
