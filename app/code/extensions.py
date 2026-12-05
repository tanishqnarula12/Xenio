"""Your own slash commands and skills, as in Claude Code (and read from Claude Code's folders too, so yours carry over).

**Slash commands**: a Markdown file per command.
    .xenio/commands/review.md         -> /review
    .xenio/commands/frontend/test.md  -> /frontend:test
    ~/.xenio/commands/…               -> yours, in every project      (.claude/commands is read as well)
Optional front matter: ``description``, ``argument-hint``, ``model``. In the body, ``$ARGUMENTS`` is everything you typed
after the command, ``$1`` … ``$9`` the words one by one, and ``@path`` attaches a file as usual.

**Skills**: a folder with a ``SKILL.md`` (front matter ``name``, ``description``), plus any files it needs.
    .xenio/skills/<name>/SKILL.md, ~/.xenio/skills/<name>/SKILL.md   (.claude/skills is read as well)
XENIO Code sees each skill's name and description; when one fits the work it loads it with the Skill tool, which returns the
skill's instructions and the list of its files (any of which it can then read through the same tool).
"""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass
from pathlib import Path

_FRONT = re.compile(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", re.S)
SKILL_CHARS = 20_000


@dataclass
class Command:
    name: str
    description: str
    body: str
    hint: str = ""
    model: str = ""
    source: str = ""


@dataclass
class Skill:
    name: str
    description: str
    folder: Path
    source: str = ""


def _split(text: str) -> tuple[dict, str]:
    m = _FRONT.match(text)
    if not m:
        return {}, text
    meta = {}
    for line in m.group(1).splitlines():
        k, _, v = line.partition(":")
        if k.strip():
            meta[k.strip().lower()] = v.strip().strip('"').strip("'")
    return meta, m.group(2)


def _folders(root: Path, home: Path, kind: str) -> list[tuple[Path, str]]:
    return [(home / ".claude" / kind, "yours (Claude Code)"), (home / ".xenio" / kind, "yours"),
            (root / ".claude" / kind, "this project (Claude Code)"), (root / ".xenio" / kind, "this project")]


def commands(root: Path, home: Path | None = None) -> dict[str, Command]:
    root, home = Path(root), Path(home) if home is not None else Path.home()
    out: dict[str, Command] = {}
    for folder, source in _folders(root, home, "commands"):
        if not folder.is_dir():
            continue
        for f in sorted(folder.rglob("*.md")):
            rel = f.relative_to(folder).with_suffix("")
            name = ":".join(re.sub(r"[^a-z0-9_-]", "-", p.lower()) for p in rel.parts)
            try:
                meta, body = _split(f.read_text(encoding="utf-8"))
            except OSError:
                continue
            first = next((line.strip() for line in body.splitlines() if line.strip()), "")
            out[name] = Command(name, (meta.get("description") or first)[:100], body.strip(), meta.get("argument-hint", ""),
                                meta.get("model", ""), source)
    return out


def expand(cmd: Command, arguments: str) -> str:
    try:
        words = shlex.split(arguments)
    except ValueError:
        words = arguments.split()
    text = cmd.body.replace("$ARGUMENTS", arguments)
    for i in range(9, 0, -1):
        text = text.replace(f"${i}", words[i - 1] if i <= len(words) else "")
    if "$ARGUMENTS" not in cmd.body and arguments and not re.search(r"\$\d", cmd.body):
        text += f"\n\n{arguments}"
    return text


def skills(root: Path, home: Path | None = None) -> dict[str, Skill]:
    root, home = Path(root), Path(home) if home is not None else Path.home()
    out: dict[str, Skill] = {}
    for folder, source in _folders(root, home, "skills"):
        if not folder.is_dir():
            continue
        for f in sorted(folder.glob("*/SKILL.md")):
            try:
                meta, _ = _split(f.read_text(encoding="utf-8"))
            except OSError:
                continue
            name = re.sub(r"[^a-z0-9_-]", "-", (meta.get("name") or f.parent.name).lower())[:60]
            if meta.get("description"):
                out[name] = Skill(name, meta["description"][:300], f.parent, source)
    return out


def load_skill(skill: Skill, file: str = "") -> str:
    """The skill's instructions and its files; or one of its files (only inside the skill's folder)."""
    base = skill.folder.resolve()
    if file:
        target = (base / file).resolve()
        if target != base and base not in target.parents:
            raise ValueError(f"{file} is not inside the skill {skill.name}")
        if not target.is_file():
            raise ValueError(f"the skill {skill.name} has no file {file}")
        return target.read_text(encoding="utf-8", errors="replace")[:SKILL_CHARS]
    _, body = _split((base / "SKILL.md").read_text(encoding="utf-8", errors="replace"))
    files = sorted(str(p.relative_to(base)) for p in base.rglob("*") if p.is_file() and p.name != "SKILL.md")[:60]
    return body.strip()[:SKILL_CHARS] + (f"\n\nFiles in this skill (read one with Skill, file=…): {', '.join(files)}" if files else "")


__all__ = ["Command", "Skill", "commands", "expand", "skills", "load_skill"]
