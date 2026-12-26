"""Your own slash commands and skills, as in Claude Code (and read from Claude Code's folders too, so yours carry over).

**Slash commands**: a Markdown file per command.
    .xenio/commands/review.md         -> /review
    .xenio/commands/frontend/test.md  -> /frontend:test
    ~/.xenio/commands/…               -> yours, in every project      (.claude/commands is read as well)
Optional front matter: ``description``, ``argument-hint``, ``model``. In the body, ``$ARGUMENTS`` is everything you typed
after the command, ``$1`` … ``$9`` the words one by one, and ``@path`` attaches a file as usual.

**Skills**: a folder with a ``SKILL.md`` (front matter ``name``, ``description``), plus any files it needs.
    .xenio/skills/<name>/SKILL.md, ~/.xenio/skills/<name>/SKILL.md   (.claude/skills is read as well, and .agents/skills:
    where ``npx skills add …`` installs, in your home folder with -g or in the project without)
XENIO Code sees each skill's name and description; when one fits the work it loads it with the Skill tool, which returns the
skill's instructions, the folder it lives in and the list of its files (any of which it can then read through the same
tool). As in Claude Code, ``${CLAUDE_SKILL_DIR}`` in a skill means its folder; its scripts can be run with Bash (skill folders
are readable to commands, never writable), and hooks in its front matter (``hooks:``, as in settings) are on from the moment
it is loaded until the session ends; they run in the sandbox, as commands do, not on your Mac.
"""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass, field
from pathlib import Path

try:
    import yaml
except ImportError:  # an older install: one-line values still work
    yaml = None

_FRONT = re.compile(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", re.S)
SKILL_CHARS = 20_000
LISTED_FILES = 80
_TEXT = {".md", ".txt", ".mjs", ".js", ".cjs", ".ts", ".py", ".sh", ".json", ".css", ".html", ".yaml", ".yml", ".toml"}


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
    hooks: dict = field(default_factory=dict)


def _split(text: str) -> tuple[dict, str]:
    m = _FRONT.match(text)
    if not m:
        return {}, text
    meta: dict = {}
    for line in m.group(1).splitlines():  # one-line values as written ("argument-hint: [file]" stays text, not a list)
        if line[:1] in (" ", "\t"):
            continue
        k, _, v = line.partition(":")
        if k.strip():
            meta[k.strip().lower()] = v.strip().strip('"').strip("'")
    if yaml is not None:
        try:
            data = yaml.safe_load(m.group(1))
        except yaml.YAMLError:
            data = None
        for k, v in (data.items() if isinstance(data, dict) else ()):  # what YAML adds: ">-" blocks, nested maps (hooks)
            k = str(k).strip().lower()
            if isinstance(v, str):
                meta[k] = v.strip()
            elif isinstance(v, dict) or not meta.get(k):
                meta[k] = v
    return meta, m.group(2)


def _text(meta: dict, key: str) -> str:
    v = meta.get(key)
    return " ".join(str(v).split()) if isinstance(v, (str, int, float)) else ""


def _folders(root: Path, home: Path, kind: str) -> list[tuple[Path, str]]:
    """Later folders win a name clash: the project over yours, XENIO's own over Claude Code's over npx skills'."""
    shared = [(home / ".agents" / kind, "yours (npx skills)")] if kind == "skills" else []
    project = [(root / ".agents" / kind, "this project (npx skills)")] if kind == "skills" else []
    return [*shared, (home / ".claude" / kind, "yours (Claude Code)"), (home / ".xenio" / kind, "yours"),
            *project, (root / ".claude" / kind, "this project (Claude Code)"), (root / ".xenio" / kind, "this project")]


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
            out[name] = Command(name, (_text(meta, "description") or first)[:100], body.strip(), _text(meta, "argument-hint"),
                                _text(meta, "model"), source)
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
        for f in sorted(folder.glob("*/SKILL.md")):  # a skill linked in (npx skills links its folders) counts as well
            try:
                meta, _ = _split(f.read_text(encoding="utf-8"))
            except OSError:
                continue
            name = re.sub(r"[^a-z0-9_-]", "-", (_text(meta, "name") or f.parent.name).lower())[:60]
            hooks = meta.get("hooks") if isinstance(meta.get("hooks"), dict) else {}
            if _text(meta, "description"):
                out[name] = Skill(name, _text(meta, "description")[:500], f.parent, source, hooks)
    return out


def folders(found: dict[str, Skill]) -> list[Path]:
    """Where the skills really are (links followed): commands may read them (to run a skill's scripts), never write."""
    return list(dict.fromkeys(sk.folder.resolve() for sk in found.values()))


def _listing(base: Path) -> str:
    """Up to LISTED_FILES files: a pack's own guides (nested SKILL.md) first, then text files, shallow before deep; the rest
    (a big skill's images and assets) is counted by folder."""
    every = sorted(p.relative_to(base) for p in base.rglob("*")
                   if p.is_file() and ".git" not in p.parts and p.name != ".DS_Store" and p.relative_to(base) != Path("SKILL.md"))
    if not every:
        return ""

    def rank(p: Path) -> tuple:
        guide = p.name == "SKILL.md"
        return (not guide, p.suffix.lower() != ".md", p.suffix.lower() not in _TEXT, len(p.parts), str(p))

    shown = sorted(every, key=rank)[:LISTED_FILES]
    picked = set(shown)
    rest: dict[str, int] = {}
    for p in every:
        if p not in picked:
            top = "/".join(p.parts[:min(3, len(p.parts) - 1)]) or "."
            rest[top] = rest.get(top, 0) + 1
    text = "\n\nFiles in this skill (read one with Skill, file=…): " + ", ".join(p.as_posix() for p in sorted(shown, key=lambda p: (len(p.parts), str(p))))
    if rest:
        text += "\nAlso (not listed): " + ", ".join(f"{k}/ ({n} files)" for k, n in sorted(rest.items()))
    return text


def load_skill(skill: Skill, file: str = "") -> str:
    """The skill's instructions and its files; or one of its files (only inside the skill's folder)."""
    base = skill.folder.resolve()
    if file:
        target = (base / file).resolve()
        if target != base and base not in target.parents:
            raise ValueError(f"{file} is not inside the skill {skill.name}")
        if not target.is_file():
            raise ValueError(f"the skill {skill.name} has no file {file}")
        text = target.read_text(encoding="utf-8", errors="replace")
        if len(text) > SKILL_CHARS:
            return (text[:SKILL_CHARS] + f"\n\n… cut here: the file has {len(text):,} characters. Read on with Bash, e.g. "
                    f"tail -c +{len(text[:SKILL_CHARS].encode()) + 1} {shlex.quote(str(target))} | head -c {SKILL_CHARS}")
        return text
    _, body = _split((base / "SKILL.md").read_text(encoding="utf-8", errors="replace"))
    body = body.replace("${CLAUDE_SKILL_DIR}", str(base)).replace("${XENIO_SKILL_DIR}", str(base))
    where = (f"\n\nSkill folder: {base} (\"this folder\" / <skill> above; run its scripts from there with Bash. Commands may "
             "read it, never write it: put any output in the project)")
    return body.strip()[:SKILL_CHARS] + where + _listing(base)


__all__ = ["Command", "Skill", "commands", "expand", "folders", "skills", "load_skill"]
