"""The words of the ``xenio`` command on Windows (bin/xenio.cmd starts this; on a Mac and on Linux bin/xenio does the same in sh)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent


def main(words: list[str]) -> int:
    word, rest = (words[0].lower(), words[1:]) if words else ("open", [])
    if (HERE / ".venv" / ".code-only").exists() and word != "code":
        if word != "setup":
            print("xenio: only XENIO Code is installed here. In a project folder: xenio code      Its key: xenio setup      "
                  "All of XENIO: run its install line without -CodeOnly", file=sys.stderr)
            return 1
        word, rest = "code", ["--setup", *rest]
    if word == "code":
        from app.code.cli import main as code

        return code(["--cwd", os.getcwd(), *rest])
    if word == "open":
        from app import firstrun

        firstrun.open_xenio()
        print("XENIO is opening in a window of its own.")
        return 0
    from app.main import main as xenio

    return xenio([f"--{word}", *rest] if word in ("setup", "health", "voice") else rest if word == "chat" else words)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
