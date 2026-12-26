"""What XENIO Code knows before it starts: the project's own notes, and yours.

  * ``XENIO.md`` (or ``CLAUDE.md``, ``AGENTS.md``) in the project folder and every folder above it up to the repository root;
  * ``~/.xenio/XENIO.md``: your own notes for every project;
  * ``@path/to/file`` on its own line in any of them brings that file in (one level, inside the project only).

These are your words and the project's rules, given to the model as instructions. Nothing outside the project is read
through an import, and the whole is capped so it never crowds out the work.
"""

from __future__ import annotations

import re
from pathlib import Path

NAMES = ("XENIO.md", "CLAUDE.md", "AGENTS.md")
MAX_CHARS = 24_000
_IMPORT = re.compile(r"^@(\S+)\s*$", re.M)


def _repo_root(start: Path) -> Path:
    for p in (start, *start.parents):
        if (p / ".git").exists():
            return p
    return start


def load(root: Path, home: Path | None = None) -> tuple[str, list[str]]:
    """(the notes, the files they came from)."""
    root = Path(root).resolve()
    home = Path(home) if home is not None else Path.home()
    top = _repo_root(root)
    folders = [p for p in (root, *root.parents) if p == top or top in p.parents][::-1]
    found: list[Path] = []
    personal = home / ".xenio" / "XENIO.md"
    if personal.is_file():
        found.append(personal)
    for folder in folders:
        for name in NAMES:
            f = folder / name
            if f.is_file():
                found.append(f)
                break  # one per folder: XENIO.md first
    parts, sources, size = [], [], 0
    for f in found:
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        text = _IMPORT.sub(lambda m: _imported(m.group(1), f.parent, root), text)
        label = "your notes (~/.xenio/XENIO.md)" if f == personal else f.relative_to(top).as_posix() if top in f.parents or f.parent == top else str(f)
        block = f"## From {label}\n{text.strip()}"
        if size + len(block) > MAX_CHARS:
            block = block[: max(0, MAX_CHARS - size)] + "\n… (cut: the notes are longer than XENIO Code reads)"
        parts.append(block)
        sources.append(str(f))
        size += len(block)
        if size >= MAX_CHARS:
            break
    return "\n\n".join(parts), sources


def _imported(raw: str, base: Path, root: Path) -> str:
    target = (base / raw).resolve()
    if target != root and root not in target.parents:
        return f"(@{raw} not read: it is outside the project)"
    if not target.is_file():
        return f"(@{raw} not found)"
    try:
        return f"### {raw}\n" + target.read_text(encoding="utf-8", errors="replace")[:8000]
    except OSError:
        return f"(@{raw} could not be read)"


__all__ = ["load", "NAMES"]
