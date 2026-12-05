"""XENIO Code's tools. Each knows what kind of thing it does (read, edit, exec), whether it may run beside others, and the
one target the permission check judges. None of them decides permission itself: app/code/loop.py asks
app/code/permissions.py first, every time.

Rules that keep your work safe (as in Claude Code):
  * Edit, MultiEdit and Write change a file only if it was read in this session AND is unchanged since: if you (or anything
    else) changed it meanwhile, the tool refuses and says to read it again. Your edits are never overwritten blind.
  * Edit replaces an exact piece of text that must appear exactly once (or every time, with replace_all).
  * MultiEdit applies all its edits or none.
  * Bash runs in the macOS sandbox (app/foundry/sandbox.py): the project is writable, your home folder is not readable,
    the network is off unless the call asks for it (and then you are asked), and it can be stopped mid-run.
  * Nothing outside the project is ever written (permissions.inside).
"""

from __future__ import annotations

import asyncio
import fnmatch
import hashlib
import os
import re
import signal
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

READ_LINES = 2000
LINE_CHARS = 2000
MAX_RESULT = 30_000
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".mypy_cache", ".pytest_cache", "dist", "build", ".next",
             ".cache", ".tox", ".idea", ".turbo", "target", ".gradle"}


class ToolError(Exception):
    """Said to the model as the tool's result (it can correct itself); never a crash."""


@dataclass
class Seen:
    mtime_ns: int
    size: int
    digest: str
    lines: tuple[int, int] = (0, 0)   # the range last shown


@dataclass
class ToolContext:
    root: Path
    inside: Callable[[str], Path]               # permissions.inside: resolves and confines
    seen: dict[str, Seen] = field(default_factory=dict)
    todos: list[dict] = field(default_factory=list)
    on_todos: Callable[[list[dict]], None] | None = None
    procs: set = field(default_factory=set)      # running Bash processes, killed on cancel
    runner: Any = None                           # app.foundry.sandbox.run (tests swap it)


@dataclass
class Tool:
    name: str
    kind: str              # read | edit | exec
    parallel: bool         # may run beside other parallel tools
    description: str
    schema: dict
    run: Callable[[dict, ToolContext], Awaitable[str]]
    target: Callable[[dict], str]      # what permission judges: a path, or the command

    def spec(self) -> dict:
        return {"type": "function", "function": {"name": self.name, "description": self.description, "parameters": self.schema}}


def _stamp(path: Path) -> Seen:
    data = path.read_bytes()
    st = path.stat()
    return Seen(st.st_mtime_ns, st.st_size, hashlib.sha256(data).hexdigest())


def _unchanged(ctx: ToolContext, path: Path) -> bool:
    before = ctx.seen.get(str(path))
    if before is None or not path.exists():
        return False
    st = path.stat()
    if st.st_mtime_ns == before.mtime_ns and st.st_size == before.size:
        return True
    return hashlib.sha256(path.read_bytes()).hexdigest() == before.digest


def _need_fresh_read(ctx: ToolContext, path: Path, rel: str) -> None:
    if str(path) not in ctx.seen:
        raise ToolError(f"read {rel} first: a file is only changed after it has been read")
    if not _unchanged(ctx, path):
        raise ToolError(f"{rel} changed since you read it (perhaps the user edited it): read it again before changing it")


def _text(path: Path) -> str:
    raw = path.read_bytes()
    if b"\x00" in raw[:8000]:
        raise ToolError(f"{path.name} is a binary file")
    return raw.decode("utf-8", "replace")


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".xenio")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        if path.exists():
            os.chmod(tmp, path.stat().st_mode & 0o7777)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _rel(ctx: ToolContext, path: Path) -> str:
    try:
        return str(path.relative_to(ctx.root)) or "."
    except ValueError:
        return str(path)


# ---- read ------------------------------------------------------------------------------------------------------------


async def read(args: dict, ctx: ToolContext) -> str:
    path = ctx.inside(str(args["path"]))
    rel = _rel(ctx, path)
    if path.is_dir():
        names = sorted(p.name + ("/" if p.is_dir() else "") for p in path.iterdir() if p.name not in SKIP_DIRS)
        return f"{rel} is a folder: " + ", ".join(names[:300])
    if not path.exists():
        raise ToolError(f"{rel} does not exist")
    text = _text(path)
    lines = text.splitlines()
    start = max(1, int(args.get("offset") or 1))
    count = max(1, min(int(args.get("limit") or READ_LINES), READ_LINES))
    end = min(len(lines), start + count - 1)
    before = ctx.seen.get(str(path))
    if before is not None and _unchanged(ctx, path) and before.lines == (start, end):
        return f"{rel} lines {start}-{end}: unchanged since you last read them (they are earlier in this conversation)"
    stamp = _stamp(path)
    stamp.lines = (start, end)
    ctx.seen[str(path)] = stamp
    if not lines:
        return f"{rel} is empty"
    body = "\n".join(f"{n:>6}\t{lines[n - 1][:LINE_CHARS]}" for n in range(start, end + 1))
    more = f"\n… {len(lines) - end} more lines (read with offset {end + 1})" if end < len(lines) else ""
    return body + more


async def glob(args: dict, ctx: ToolContext) -> str:
    base = ctx.inside(str(args.get("path") or "."))
    pattern = str(args["pattern"])
    found = []
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            full = Path(dirpath) / name
            rel = str(full.relative_to(base))
            if fnmatch.fnmatch(rel, pattern) or fnmatch.fnmatch(name, pattern) or ("**/" in pattern and fnmatch.fnmatch(rel, pattern.replace("**/", ""))):
                found.append(full)
        if len(found) > 5000:
            break
    found.sort(key=lambda p: p.stat().st_mtime, reverse=True)  # most recently changed first
    if not found:
        return f"no files match {pattern}"
    shown = [_rel(ctx, p) for p in found[:200]]
    return "\n".join(shown) + (f"\n… and {len(found) - 200} more" if len(found) > 200 else "")


async def grep(args: dict, ctx: ToolContext) -> str:
    base = ctx.inside(str(args.get("path") or "."))
    try:
        rx = re.compile(str(args["pattern"]), re.IGNORECASE if args.get("ignore_case") else 0)
    except re.error as exc:
        raise ToolError(f"not a valid regular expression: {exc}") from None
    only = str(args.get("glob") or "")
    mode = str(args.get("output_mode") or "files")
    around = max(0, min(int(args.get("context") or 0), 10))
    out, files, total = [], [], 0
    candidates = [base] if base.is_file() else None
    walker = ((str(base.parent), [], [base.name]),) if candidates else os.walk(base)
    for dirpath, dirnames, filenames in walker:
        if isinstance(dirnames, list):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            if only and not fnmatch.fnmatch(name, only):
                continue
            full = Path(dirpath) / name
            try:
                if full.stat().st_size > 2_000_000:
                    continue
                raw = full.read_bytes()
            except OSError:
                continue
            if b"\x00" in raw[:4000]:
                continue
            lines = raw.decode("utf-8", "replace").splitlines()
            hits = [i for i, line in enumerate(lines) if rx.search(line)]
            if not hits:
                continue
            files.append(full)
            total += len(hits)
            if mode == "content":
                rel = _rel(ctx, full)
                shown: set[int] = set()
                for i in hits:
                    for j in range(max(0, i - around), min(len(lines), i + around + 1)):
                        if j not in shown:
                            shown.add(j)
                            out.append(f"{rel}:{j + 1}{':' if j == i else '-'}{lines[j][:LINE_CHARS]}")
                if sum(len(x) for x in out) > MAX_RESULT:
                    out.append("… (cut: be more precise)")
                    return "\n".join(out)
    if not files:
        return "no matches"
    if mode == "count":
        return f"{total} matching lines in {len(files)} files"
    if mode == "content":
        return "\n".join(out)
    return "\n".join(_rel(ctx, f) for f in files[:300]) + (f"\n… and {len(files) - 300} more files" if len(files) > 300 else "")


# ---- change ----------------------------------------------------------------------------------------------------------


def _replace(text: str, old: str, new: str, replace_all: bool, rel: str) -> tuple[str, int]:
    if old == new:
        raise ToolError("old_string and new_string are the same")
    if not old:
        raise ToolError("old_string is empty: use Write for a new file")
    count = text.count(old)
    if count == 0:
        raise ToolError(f"old_string is not in {rel}: copy it exactly from the file, with its spacing")
    if count > 1 and not replace_all:
        raise ToolError(f"old_string appears {count} times in {rel}: add more surrounding text so it is unique, or set replace_all")
    return text.replace(old, new) if replace_all else text.replace(old, new, 1), count if replace_all else 1


def _snippet(text: str, new: str) -> str:
    at = text.find(new) if new else -1
    if at < 0:
        return ""
    line = text.count("\n", 0, at) + 1
    lines = text.splitlines()
    lo, hi = max(1, line - 2), min(len(lines), line + new.count("\n") + 2)
    return "\n".join(f"{n:>6}\t{lines[n - 1][:LINE_CHARS]}" for n in range(lo, hi + 1))


async def edit(args: dict, ctx: ToolContext) -> str:
    path = ctx.inside(str(args["path"]))
    rel = _rel(ctx, path)
    _need_fresh_read(ctx, path, rel)
    text = _text(path)
    changed, n = _replace(text, str(args["old_string"]), str(args["new_string"]), bool(args.get("replace_all")), rel)
    _write(path, changed)
    ctx.seen[str(path)] = _stamp(path)
    return f"edited {rel} ({n} change{'s' if n != 1 else ''}):\n" + _snippet(changed, str(args["new_string"]))


async def multiedit(args: dict, ctx: ToolContext) -> str:
    path = ctx.inside(str(args["path"]))
    rel = _rel(ctx, path)
    _need_fresh_read(ctx, path, rel)
    edits = args.get("edits") or []
    if not isinstance(edits, list) or not edits:
        raise ToolError("edits must be a non-empty list")
    text = _text(path)
    for i, e in enumerate(edits, 1):
        try:
            text, _n = _replace(text, str(e.get("old_string", "")), str(e.get("new_string", "")), bool(e.get("replace_all")), rel)
        except ToolError as exc:
            raise ToolError(f"edit {i} of {len(edits)}: {exc}. Nothing was changed.") from None
    _write(path, text)
    ctx.seen[str(path)] = _stamp(path)
    return f"edited {rel}: all {len(edits)} edits applied"


async def write(args: dict, ctx: ToolContext) -> str:
    path = ctx.inside(str(args["path"]))
    rel = _rel(ctx, path)
    if path.is_dir():
        raise ToolError(f"{rel} is a folder")
    existed = path.exists()
    if existed:
        _need_fresh_read(ctx, path, rel)
    content = str(args["content"])
    _write(path, content)
    ctx.seen[str(path)] = _stamp(path)
    return f"{'replaced' if existed else 'created'} {rel} ({content.count(chr(10)) + (1 if content else 0)} lines)"


# ---- run -------------------------------------------------------------------------------------------------------------


async def bash(args: dict, ctx: ToolContext) -> str:
    from app.foundry import sandbox

    command = str(args["command"])
    timeout = max(1.0, min(float(args.get("timeout") or 120), 600.0))
    runner = ctx.runner or sandbox.run
    started: list = []

    def on_start(proc):
        started.append(proc)
        ctx.procs.add(proc)

    def go():
        return runner(["/bin/bash", "-c", command], ctx.root, [ctx.root, Path(tempfile.gettempdir())],
                      network=bool(args.get("network")), timeout=timeout, readable=sandbox.tool_roots("node", "npm", "python3", "uv", "git"),
                      env={"HOME": str(ctx.root), "TMPDIR": tempfile.gettempdir()}, on_start=on_start)
    try:
        result = await asyncio.to_thread(go)
    except asyncio.CancelledError:
        for proc in started:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                pass
        raise
    except sandbox.SandboxUnavailable as exc:
        raise ToolError(str(exc)) from None
    finally:
        for proc in started:
            ctx.procs.discard(proc)
    out = (result.output or "").rstrip()
    if len(out) > MAX_RESULT:
        out = out[:MAX_RESULT // 2] + f"\n… {len(out) - MAX_RESULT} characters cut …\n" + out[-MAX_RESULT // 2:]
    status = "timed out" if result.timed_out else f"exit code {result.code}"
    return f"{status} ({result.seconds}s)\n{out}" if out else f"{status} ({result.seconds}s), no output"


async def todo_write(args: dict, ctx: ToolContext) -> str:
    items = args.get("todos")
    if not isinstance(items, list):
        raise ToolError("todos must be a list")
    clean = []
    for t in items[:50]:
        if not isinstance(t, dict) or not str(t.get("content") or "").strip():
            continue
        status = t.get("status") if t.get("status") in ("pending", "in_progress", "completed") else "pending"
        clean.append({"content": " ".join(str(t["content"]).split())[:200], "status": status})
    if sum(1 for t in clean if t["status"] == "in_progress") > 1:
        raise ToolError("only one task can be in_progress at a time")
    ctx.todos[:] = clean
    if ctx.on_todos is not None:
        ctx.on_todos(list(clean))
    done = sum(1 for t in clean if t["status"] == "completed")
    return f"todo list updated: {done}/{len(clean)} done"


_P = {"type": "string"}
TOOLS: list[Tool] = [
    Tool("Read", "read", True, "Read a file (numbered lines) or list a folder; offset/limit for long files.",
         {"type": "object", "properties": {"path": _P, "offset": {"type": "integer"}, "limit": {"type": "integer"}}, "required": ["path"]},
         read, lambda a: str(a.get("path") or "")),
    Tool("Glob", "read", True, "Find files by pattern (**/*.py), newest first.",
         {"type": "object", "properties": {"pattern": _P, "path": _P}, "required": ["pattern"]}, glob, lambda a: str(a.get("path") or ".")),
    Tool("Grep", "read", True, "Regex search in files. output_mode: files|content|count; context: lines around; glob: e.g. *.ts.",
         {"type": "object", "properties": {"pattern": _P, "path": _P, "glob": _P, "output_mode": {"type": "string", "enum": ["files", "content", "count"]},
                                           "ignore_case": {"type": "boolean"}, "context": {"type": "integer"}}, "required": ["pattern"]},
         grep, lambda a: str(a.get("path") or ".")),
    Tool("Edit", "edit", False, "Replace exact text in a file you read. old_string must be unique (add context) unless replace_all.",
         {"type": "object", "properties": {"path": _P, "old_string": _P, "new_string": _P, "replace_all": {"type": "boolean"}},
          "required": ["path", "old_string", "new_string"]}, edit, lambda a: str(a.get("path") or "")),
    Tool("MultiEdit", "edit", False, "Several exact replacements in one read file, in order, all or none.",
         {"type": "object", "properties": {"path": _P, "edits": {"type": "array", "items": {"type": "object", "properties": {
             "old_string": _P, "new_string": _P, "replace_all": {"type": "boolean"}}, "required": ["old_string", "new_string"]}}},
          "required": ["path", "edits"]}, multiedit, lambda a: str(a.get("path") or "")),
    Tool("Write", "edit", False, "Create a file, or replace a whole file you read (prefer Edit for changes).",
         {"type": "object", "properties": {"path": _P, "content": _P}, "required": ["path", "content"]}, write, lambda a: str(a.get("path") or "")),
    Tool("Bash", "exec", False, "Run a command in the project sandbox (tests, builds, git). network=true to allow network; timeout s "
         "(max 600). Not for reading/searching files.",
         {"type": "object", "properties": {"command": _P, "timeout": {"type": "number"}, "network": {"type": "boolean"},
                                           "description": _P}, "required": ["command"]}, bash, lambda a: str(a.get("command") or "")),
    Tool("TodoWrite", "read", False, "The whole task list for multi-step work; one item in_progress at a time.",
         {"type": "object", "properties": {"todos": {"type": "array", "items": {"type": "object", "properties": {
             "content": _P, "status": {"type": "string", "enum": ["pending", "in_progress", "completed"]}}, "required": ["content", "status"]}}},
          "required": ["todos"]}, todo_write, lambda a: "."),
]
BY_NAME = {t.name: t for t in TOOLS}

__all__ = ["TOOLS", "BY_NAME", "Tool", "ToolContext", "ToolError", "Seen"]
