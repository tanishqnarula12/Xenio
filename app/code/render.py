"""How XENIO Code looks in the terminal. Pure functions (no I/O beyond reading the project's files), tested exactly.

The welcome box, tool cards with one-line summaries (``⏺ Update(calc.py)`` / ``⎿ Updated calc.py with 1 addition and
1 removal``), line-numbered diffs, the question boxes, the pickers and the working line. XENIO's own look: its orb, its
violet; nothing taken from another product's artwork.
"""

from __future__ import annotations

import difflib
import os
import re
import subprocess
import time
from pathlib import Path

from rich.console import Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from app.code import __version__ as VERSION

ACCENT = "#a78bfa"       # XENIO violet
ACCENT2 = "#7dd3fc"      # xenon blue
_MATCH_LINE = re.compile(r"^.+?:\d+:")  # a Grep content line: path:line:text
_MENTION = re.compile(r"(?<!\S)@([\w./\-]+[\w/])")
MENTION_CHARS = 40_000
# XENIO's X, in full blocks only: half blocks (▀▄) do not line up from row to row in every terminal font (seen on the
# user's Mac: the X came out broken)
# Seven rows, each stroke 3 wide stepping 1: the strokes overlap from row to row, so the X reads as two diagonals even in
# a terminal with space between lines (a 5-row X came out as an H on the user's Mac)
LOGO = ["███      ███", " ███    ███ ", "  ███  ███  ", "   ██████   ", "  ███  ███  ", " ███    ███ ", "███      ███"]
LOGO_COLOURS = ("#c4b5fd", "#b4a2fc", "#a78bfa", "#9a9ffa", "#8bb4fb", "#7dd3fc", "#38bdf8")  # violet into xenon blue
VERBS = ("Thinking", "Reading the code", "Working", "Weaving", "Tinkering", "Pondering", "Composing", "Untangling", "Brewing",
         "Calibrating", "Charting", "Distilling", "Forging", "Sketching")
NAMES = {"Edit": "Update", "MultiEdit": "Update", "Grep": "Search", "Glob": "Find", "TodoWrite": "Update Todos"}


# ---- the welcome -------------------------------------------------------------------------------------------------------

def first_name() -> str:
    """Your first name: the Mac account's full name first (``id -F``), then git's; never a login like "tanishqnarula12"."""
    for cmd in (["id", "-F"], ["git", "config", "user.name"]):
        try:
            name = subprocess.run(cmd, capture_output=True, text=True, timeout=2).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            continue
        first = re.sub(r"\d+$", "", name.split()[0]) if name.split() else ""
        if first and (" " in name or not name.lower().startswith(os.environ.get("USER", "\0").lower())):
            return first.capitalize()
    return "there"


def ago(t: float, now: float | None = None) -> str:
    s = max(0, int((now or time.time()) - (t or 0)))
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60)):
        if s >= size:
            return f"{s // size}{unit} ago"
    return "just now"


def welcome(name: str, model: str, mode: str, cwd: str, has_notes: bool, recent: list[dict], now: float | None = None) -> Panel:
    left = Text(justify="center")
    left.append(f"\nWelcome back {name}!\n\n", style="bold")
    for line, colour in zip(LOGO, LOGO_COLOURS):
        left.append(line + "\n", style=f"bold {colour}")
    left.append(f"\n{model}\n", style="dim")
    left.append(_short_path(cwd) + "\n", style="dim")
    right = Text()
    right.append("Tips for getting started\n", style=f"bold {ACCENT}")
    if not has_notes:
        right.append("Run /init to create a XENIO.md with instructions for XENIO\n")
    right.append("Ask XENIO to read, edit, run commands and git\n")
    right.append("Be as specific as you would with another engineer\n")
    right.append("@file attaches a file · Shift+Tab: Manual / Accept edits / Plan / Auto\n", style="dim")
    right.append("\nRecent activity\n", style=f"bold {ACCENT}")
    if recent:
        for s in recent[:3]:
            right.append(f"{ago(s.get('updated') or 0, now):>8}  ", style="dim")
            right.append(f"{(s.get('title') or '(untitled)')[:44]}\n")
        right.append("…/resume for more\n", style="dim")
    else:
        right.append("No recent activity\n", style="dim")
    grid = Table.grid(padding=(0, 3), expand=True)
    grid.add_column(ratio=2, justify="center")
    grid.add_column(ratio=3)
    grid.add_row(left, right)
    return Panel(grid, title=Text(f" XENIO Code v{VERSION} ", style=f"bold {ACCENT}"), title_align="left", border_style=ACCENT,
                 padding=(0, 1), subtitle=Text(f" {mode_label(mode)} ", style="dim"), subtitle_align="right")


def _short_path(p: str) -> str:
    home = str(Path.home())
    return "~" + p[len(home):] if p.startswith(home) else p


def mode_label(mode: str) -> str:
    return {"default": "Manual · asks before edits", "accept_edits": "⏵⏵ accept edits on", "plan": "⏸ plan mode on",
            "auto": "⏵⏵ auto mode on"}.get(mode, mode)


def mode_picker(current: str, selected: int) -> Panel:
    from app.code.permissions import MODE_INFO, MODES

    t = Text()
    for i, m in enumerate(MODES):
        name, what = MODE_INFO[m]
        on = i == selected
        t.append(("❯ " if on else "  ") + f"{name:13s}", style=f"bold {ACCENT}" if on else "bold")
        t.append(f" {what}", style="" if on else "dim")
        t.append("  ✓\n" if m == current else "\n", style=ACCENT2)
    t.append("↑/↓ to move · enter to choose · esc to keep · shift+tab cycles at the prompt", style="dim")
    return Panel(t, title=Text(" Mode ", style="bold"), title_align="left", border_style=ACCENT, padding=(0, 1))


def shortcuts() -> Panel:
    t = Table.grid(padding=(0, 4))
    t.add_column(style=ACCENT2)
    t.add_column()
    t.add_column(style=ACCENT2)
    t.add_column()
    rows = [("/ ", "commands"), ("@ ", "attach a file"), ("shift+tab", "ask → accept edits → plan"), ("esc", "stop XENIO"),
            ("\\ + enter", "new line"), ("alt+enter", "new line"), ("↑ ↓", "earlier messages"), ("ctrl+c ×2", "exit")]
    for i in range(0, len(rows), 2):
        t.add_row(*rows[i], *rows[i + 1])
    return Panel(t, border_style="dim", title="Shortcuts", title_align="left")


# ---- tool cards --------------------------------------------------------------------------------------------------------

def tool_title(tool: str, args: dict) -> str:
    a = args or {}
    if tool in ("Read", "Edit", "MultiEdit", "Write"):
        what = str(a.get("path", ""))
    elif tool == "Bash":
        what = " ".join(str(a.get("command", "")).split())
    elif tool == "Grep":
        what = f"pattern: \"{a.get('pattern', '')}\"" + (f", path: {a['path']}" if a.get("path") else "") + (f", glob: {a['glob']}" if a.get("glob") else "")
    elif tool == "Glob":
        what = f"{a.get('pattern', '')}" + (f" in {a['path']}" if a.get("path") else "")
    elif tool == "WebSearch":
        what = f"\"{a.get('query', '')}\""
    elif tool == "WebFetch":
        what = str(a.get("url", ""))
    elif tool in ("BashOutput", "KillShell"):
        what = str(a.get("id", ""))
    else:
        what = ""
    what = what if len(what) <= 90 else what[:87] + "…"
    name = NAMES.get(tool, tool)
    return f"{name}({what})" if what else name


def summarize(tool: str, args: dict, output: str, ok: bool) -> str:
    """One line under a card, as Claude Code does: what happened, not the raw output."""
    out = output or ""
    if not ok:
        return out.replace("Error: ", "").replace("Not done: ", "").splitlines()[0][:160] if out else "failed"
    a = args or {}
    if tool == "Read":
        if " is a folder: " in out:
            return f"Listed {len(out.split(': ', 1)[1].split(', '))} entries"
        if "unchanged since you last read" in out:
            return "Unchanged since the last read"
        n = sum(1 for line in out.splitlines() if re.match(r"^\s*\d+\t", line))
        return f"Read {n} line{'s' if n != 1 else ''}"
    if tool in ("Edit", "MultiEdit"):
        adds, dels = diff_counts(tool, a)
        return f"Updated {a.get('path', '')} with {adds} addition{'s' if adds != 1 else ''} and {dels} removal{'s' if dels != 1 else ''}"
    if tool == "Write":
        n = str(a.get("content", "")).count("\n") + (1 if a.get("content") else 0)
        return f"{'Created' if out.startswith('created') else 'Wrote'} {a.get('path', '')} ({n} lines)"
    if tool == "Glob":
        if out.startswith("no files"):
            return "Found 0 files"
        return f"Found {len(out.splitlines()) - (1 if '… and' in out else 0)} file{'s' if len(out.splitlines()) != 1 else ''}"
    if tool == "Grep":
        if out == "no matches":
            return "Found 0 matches"
        if a.get("output_mode") == "content":
            matching = sum(1 for line in out.splitlines() if _MATCH_LINE.match(line))
            return f"Found {matching} matching lines"
        return out if a.get("output_mode") == "count" else f"Found {len(out.splitlines())} file{'s' if len(out.splitlines()) != 1 else ''}"
    if tool == "Bash":
        lines = out.splitlines()
        body = [line for line in lines[1:] if line.strip()]
        head = lines[0] if lines else ""
        shown = " · ".join(body[:2])[:140]
        more = f" (+{len(body) - 2} lines)" if len(body) > 2 else ""
        return (shown + more + f"  [{head}]") if shown else head
    if tool == "TodoWrite":
        return out[:120]
    if tool == "WebSearch":
        n = len(re.findall(r"^\d+\. ", out, re.M))
        return f"Found {n} result{'s' if n != 1 else ''}" if n else "No results"
    if tool == "WebFetch":
        m = re.search(r"<web_page>\n(.*)\n</web_page>", out, re.S)
        return f"Read {len(m.group(1)) if m else 0:,} characters" + (" (more parts)" if "ask for part" in out else "")
    if tool == "Bash" and out.startswith("started in the background"):
        return out.split(".")[0]
    if tool == "BashOutput":
        lines = out.splitlines()
        return " · ".join(lines[:2])[:160]
    return out.splitlines()[0][:160] if out else "done"


def _diff_lines(old: str, new: str) -> list[str]:
    return list(difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm="", n=2))[2:]


def diff_counts(tool: str, args: dict) -> tuple[int, int]:
    pairs = [(args.get("old_string", ""), args.get("new_string", ""))] if tool == "Edit" else \
        [(e.get("old_string", ""), e.get("new_string", "")) for e in (args.get("edits") or []) if isinstance(e, dict)]
    adds = dels = 0
    for old, new in pairs:
        for line in _diff_lines(str(old), str(new)):
            if line.startswith("+"):
                adds += 1
            elif line.startswith("-"):
                dels += 1
    return adds, dels


def numbered_diff(old: str, new: str, start: int = 1, limit: int = 40) -> Text:
    """A diff with line numbers, removed lines on red, added on green."""
    out = Text()
    shown = 0
    for group in difflib.SequenceMatcher(None, old.splitlines(), new.splitlines()).get_grouped_opcodes(2):
        for tag, i1, i2, j1, j2 in group:
            a, b = old.splitlines()[i1:i2], new.splitlines()[j1:j2]
            if tag == "equal":
                for k, line in enumerate(a):
                    out.append(f"{start + i1 + k:>5}  {line}\n", style="dim")
            if tag in ("replace", "delete"):
                for k, line in enumerate(a):
                    out.append(f"{start + i1 + k:>5} -{line}\n", style="#fecaca on #3f1d1d")
            if tag in ("replace", "insert"):
                for k, line in enumerate(b):
                    out.append(f"{start + j1 + k:>5} +{line}\n", style="#bbf7d0 on #14351f")
            shown += max(i2 - i1, j2 - j1)
            if shown > limit:
                out.append("      …\n", style="dim")
                return out
    return out


def _line_of(root: Path, path: str, needle: str) -> int:
    try:
        text = (root / path).read_text(encoding="utf-8")
    except OSError:
        return 1
    at = text.find(needle) if needle else -1
    return text.count("\n", 0, at) + 1 if at >= 0 else 1


def change_preview(tool: str, args: dict, root: Path, after: bool = False) -> Text | None:
    """What an Update or Write does, as a numbered diff. ``after``: the change is already in the file."""
    path = str(args.get("path") or "")
    if tool == "Edit":
        old, new = str(args.get("old_string", "")), str(args.get("new_string", ""))
        start = _line_of(root, path, new if after else old)
        return numbered_diff(old, new, start) if old != new else None
    if tool == "MultiEdit":
        out = Text()
        for e in args.get("edits") or []:
            if isinstance(e, dict):
                old, new = str(e.get("old_string", "")), str(e.get("new_string", ""))
                out.append_text(numbered_diff(old, new, _line_of(root, path, new if after else old)))
        return out if out.plain else None
    if tool == "Write":
        new = str(args.get("content", ""))
        target = root / path
        current = None
        if not after and target.is_file():
            try:
                current = target.read_text(encoding="utf-8")
            except OSError:
                current = None
        if current is not None:
            return numbered_diff(current, new)
        out = Text()
        lines = new.splitlines()
        for n, line in enumerate(lines[:30], 1):
            out.append(f"{n:>5} +{line}\n", style="#bbf7d0 on #14351f")
        if len(lines) > 30:
            out.append(f"      … {len(lines) - 30} more lines\n", style="dim")
        return out
    return None


def diff_text(lines: list[str], limit: int = 60) -> Text:
    out = Text()
    for line in lines[:limit]:
        style = "green" if line.startswith("+") else "red" if line.startswith("-") else "cyan" if line.startswith("@@") else "dim"
        out.append(line + "\n", style=style)
    return out


# ---- questions and pickers ---------------------------------------------------------------------------------------------

def question(title: str, body, prompt: str, options: list[str], selected: int, chosen: int | None = None) -> Panel:
    parts = []
    if body is not None:
        parts.append(body)
    q = Text()
    q.append(f"\n{prompt}\n", style="bold")
    for i, opt in enumerate(options):
        if chosen is not None:
            if i == chosen:
                q.append(f"❯ {i + 1}. {opt}\n", style=f"bold {ACCENT}")
            else:
                q.append(f"  {i + 1}. {opt}\n", style="dim")
        elif i == selected:
            q.append(f"❯ {i + 1}. {opt}\n", style=f"bold {ACCENT}")
        else:
            q.append(f"  {i + 1}. {opt}\n")
    parts.append(q)
    return Panel(Group(*parts), title=Text(f" {title} ", style="bold"), title_align="left", border_style=ACCENT, padding=(0, 1))


def picker(title: str, rows: list[str], selected: int, hint: str = "↑/↓ to move · enter to choose · esc to cancel") -> Panel:
    t = Text()
    top = max(0, min(selected - 6, len(rows) - 12))
    for i in range(top, min(len(rows), top + 12)):
        t.append(("❯ " if i == selected else "  ") + rows[i] + "\n", style=f"bold {ACCENT}" if i == selected else "")
    t.append(hint, style="dim")
    return Panel(t, title=Text(f" {title} ", style="bold"), title_align="left", border_style=ACCENT, padding=(0, 1))


def working(verb: str, seconds: float, tokens: int, frame: int) -> Text:
    spin = "✻✼✽✾✿❀✿✾✽✼"[frame % 10]
    t = Text()
    t.append(f"{spin} ", style=ACCENT)
    t.append(f"{verb}… ", style=f"bold {ACCENT}")
    t.append(f"({int(seconds)}s · ↓ {tokens / 1000:.1f}k tokens · esc to interrupt)" if tokens else f"({int(seconds)}s · esc to interrupt)", style="dim")
    return t


def todo_text(todos: list[dict]) -> Text:
    out = Text()
    for t in todos:
        mark, style = {"completed": ("☒", "dim strike"), "in_progress": ("◐", f"bold {ACCENT}")}.get(t.get("status"), ("☐", ""))
        out.append(f"  ⎿ {mark} {t.get('content', '')}\n", style=style)
    return out


def mentions(text: str) -> list[str]:
    return list(dict.fromkeys(_MENTION.findall(text or "")))


def files_for_completion(root: Path, limit: int = 5000) -> list[str]:
    from app.code.tools import SKIP_DIRS

    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))
        for name in sorted(filenames):
            out.append((Path(dirpath) / name).relative_to(root).as_posix())
            if len(out) >= limit:
                return out
    return out


__all__ = ["mode_picker", "welcome", "tool_title", "summarize", "change_preview", "numbered_diff", "question", "picker", "working", "shortcuts",
           "todo_text", "mentions", "files_for_completion", "mode_label", "first_name", "ago", "ACCENT"]


def inline_image(path: str, width_cells: int = 60) -> str:
    """The picture itself, for terminals that draw images (iTerm2, WezTerm: the iTerm2 protocol). Empty elsewhere."""
    import base64
    import os

    if os.environ.get("TERM_PROGRAM") not in ("iTerm.app", "WezTerm") or not path:
        return ""
    try:
        data = open(path, "rb").read()
    except OSError:
        return ""
    if len(data) > 6 * 1024 * 1024:
        return ""
    return f"\033]1337;File=inline=1;width={width_cells};preserveAspectRatio=1:{base64.b64encode(data).decode()}\a\n"
