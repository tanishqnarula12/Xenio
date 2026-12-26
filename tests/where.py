"""What a test may expect of the computer that it runs on. XENIO's tests run on a Mac, on Linux and on Windows (.github/workflows/ci.yml)."""

import os
import stat
from pathlib import Path

import pytest

WINDOWS = os.name == "nt"

# Windows has no wall like the Mac's sandbox-exec or Linux' bubblewrap, so there XENIO's agents write code and never run it (docs/SANDBOX.md)
walled = pytest.mark.skipif(WINDOWS, reason="Windows has no sandbox: XENIO's agents run no code there")


def not_on_windows(why: str):
    return pytest.mark.skipif(WINDOWS, reason=why)


def private(path, mode: int = 0o600) -> bool:
    """Only you can read it. On a Mac and Linux the file says so; on Windows everything in your own folder is yours, and a mode says nothing."""
    return Path(path).exists() if WINDOWS else stat.S_IMODE(os.stat(path).st_mode) == mode


def slashes(text) -> str:
    return str(text).replace("\\", "/")
