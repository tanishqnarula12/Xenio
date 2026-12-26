"""Line ends. Git for Windows writes a project's files with \\r\\n, and models write \\n: an edit matches either way, and a file keeps the ends it has."""

from __future__ import annotations

import re


def windows(text: str) -> bool:
    """Does every line of this end in \\r\\n?"""
    return "\r\n" in text and not re.search(r"(?<!\r)\n", text)


def like(text: str, kept: bool) -> str:
    """``text`` with \\r\\n (``kept``) or \\n."""
    text = text.replace("\r\n", "\n")
    return text.replace("\n", "\r\n") if kept else text
