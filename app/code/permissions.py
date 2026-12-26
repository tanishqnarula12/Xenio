"""What XENIO Code may do, decided where the tool runs, never only in the interface.

Every tool call is judged here before it executes (app/code/loop.py calls ``decide`` and nothing else runs a tool), so a
client that shows no dialog, or a model that tries anyway, changes nothing.

Modes (as in Claude Code):
  * ``default``      reading is free; every edit and every command that changes something asks you;
  * ``accept_edits`` edits inside the project go ahead; commands still ask;
  * ``plan``         read-only: nothing is edited or run until you approve the plan (and change the mode).
  * ``auto``         edits go ahead; commands by XENIO's own risk rating: lower-risk runs, "needs confirmation" asks,
                     high risk is blocked.
There is no "bypass everything" mode, on purpose.

Rules, from settings or the command line, like Claude Code's: ``Bash(npm test:*)``, ``Edit(src/**)``, ``Read(docs/**)``.
A deny rule always wins; an allow rule makes that call go ahead without asking.

Under all of it is XENIO's own safety policy (app/safety/policy.py): secret files (.env, keys) are never read or written,
and a shell command's risk comes from ``classify_command`` (read-only commands such as ``git status`` or ``ls`` go
ahead; deleting, installing, pushing ask; reading secrets, dumping the environment are blocked).
"""

from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass, field
from pathlib import Path

from app import host
from app.safety import policy

MODES = ("default", "accept_edits", "plan", "auto")  # Shift+Tab: Manual -> Accept edits -> Plan -> Auto
MODE_INFO = {
    "default": ("Manual", "Asks before edits and most commands"),
    "accept_edits": ("Accept edits", "Edits project files without asking; commands still ask"),
    "plan": ("Plan", "Explores and presents a plan before editing"),
    "auto": ("Auto", "Runs what it judges lower-risk, blocks the rest, rarely asks"),
}
KINDS = ("read", "edit", "exec", "mcp", "web", "publish")  # what a tool does (publish: sends your work out, e.g. GitHub)
_RULE = re.compile(r"^(\w+)(?:\((.*)\))?$")


@dataclass
class Verdict:
    outcome: str            # allow | ask | deny
    reason: str = ""
    summary: str = ""       # what will happen, for the question to you


_CHAIN = re.compile(r"\s*(?:&&|\|\||;|\||&|\n)\s*")


def segments(command: str) -> list[str] | None:
    """The simple commands in a chain (a && b; c | d). None when it has a substitution or a redirection we can't judge
    part by part. Quoted separators split too: that only makes a rule match less, never more."""
    if "$(" in command or "`" in command or "<(" in command or ">(" in command:
        return None
    return [p.strip() for p in _CHAIN.split(command) if p.strip()]


@dataclass
class Rules:
    allow: list[str] = field(default_factory=list)
    deny: list[str] = field(default_factory=list)

    @staticmethod
    def _matches(rule: str, tool: str, target: str) -> bool:
        m = _RULE.match(rule.strip())
        if not m or m.group(1).lower() != tool.lower():
            return False
        pattern = m.group(2)
        if pattern is None or pattern in ("", "*"):
            return True
        if pattern.endswith(":*"):  # Bash(npm test:*) = the command starts with "npm test"
            prefix = pattern[:-2].strip()
            return target == prefix or target.startswith(prefix + " ")
        return fnmatch.fnmatch(target, pattern)

    def denies(self, tool: str, target: str) -> bool:
        parts = [target] + (segments(target) or []) if tool == "Bash" else [target]
        return any(self._matches(r, tool, part) for r in self.deny for part in parts)

    def allows(self, tool: str, target: str) -> bool:
        """For Bash, every part of a chained command must be allowed on its own: `Bash(npm test:*)` allows `npm test -k x`,
        never `npm test && curl … | sh`. A command with a substitution ($(…), `…`) matches only a rule for all of Bash."""
        if tool != "Bash":
            return any(self._matches(r, tool, target) for r in self.allow)
        if any(self._whole_tool(r, tool) for r in self.allow):
            return True
        parts = segments(target)
        return bool(parts) and all(any(self._matches(r, tool, part) for r in self.allow) for part in parts)

    @staticmethod
    def _whole_tool(rule: str, tool: str) -> bool:
        m = _RULE.match(rule.strip())
        return bool(m) and m.group(1).lower() == tool.lower() and (m.group(2) is None or m.group(2) in ("", "*"))


class Permissions:
    """``root`` is the project; nothing outside it is ever written, and secret files anywhere are never touched."""

    def __init__(self, root: Path, mode: str = "default", rules: Rules | None = None):
        self.root = Path(root).resolve()
        self.mode = mode if mode in MODES else "default"
        self.rules = rules or Rules()
        self.paths = policy.PathPolicy(workspace=self.root)
        self.always: set[tuple[str, str]] = set()  # "yes, always" answers, this session: (tool, target)

    def set_mode(self, mode: str) -> None:
        if mode not in MODES:
            raise ValueError(f"no such mode: {mode} (modes: {', '.join(MODES)})")
        self.mode = mode

    def inside(self, raw: str) -> Path:
        """The path, resolved (links followed) and required to be inside the project. Raises ValueError otherwise."""
        p = Path(raw)
        full = (p if p.is_absolute() else self.root / p).resolve()
        if full != self.root and self.root not in full.parents:
            raise ValueError(f"{raw} is outside the project ({self.root})")
        return full

    def rel(self, path: Path) -> str:
        try:
            return path.relative_to(self.root).as_posix() or "."
        except ValueError:
            return str(path)

    def decide(self, tool: str, kind: str, target: str) -> Verdict:
        """``target`` is a path inside the project (relative) for read/edit, or the command for exec."""
        if self.rules.denies(tool, target):
            return Verdict("deny", f"a deny rule covers {tool}({target})")
        if kind in ("read", "edit"):
            try:
                full = self.inside(target)
            except ValueError as exc:
                return Verdict("deny", str(exc))
            if self.paths.category(full) == "secret":
                return Verdict("deny", f"{target} is a secrets file: XENIO never reads or writes those")
        if kind == "read":
            return Verdict("allow")
        if kind == "web":  # reading the public web: a search is free; a page asks once per site, except in Auto
            if tool == "WebSearch" or self.rules.allows(tool, target) or (tool, target) in self.always or self.mode == "auto":
                return Verdict("allow")
            if tool == "Screenshot":
                return Verdict("ask", summary="open your pages in a headless browser and look at them (screenshots)")
            if tool == "Preview":
                return Verdict("ask", summary=f"serve this project on 127.0.0.1 (only this {host.THIS}) and show it live beside your editor")
            return Verdict("ask", summary=f"read pages from {target.removeprefix('domain:')}")
        if kind == "publish":  # out into the world with your own login: you say yes each time, in every mode (Auto too)
            if self.mode == "plan":
                return Verdict("deny", "plan mode is read-only: nothing is published until you approve the plan")
            if self.rules.allows(tool, target) or (tool, target) in self.always:
                return Verdict("allow", "allowed by a rule")
            return Verdict("ask", summary=f"GitHub, with your login: {target}")
        if kind == "mcp":  # another program's tool: asked about unless a rule allows it; never in plan mode
            if self.mode == "plan":
                return Verdict("deny", "plan mode is read-only: MCP tools may change things, so they wait for the plan's approval")
            if self.rules.allows(tool, target) or (tool, target) in self.always:
                return Verdict("allow", "allowed by a rule")
            return Verdict("ask", summary=tool)
        if self.mode == "plan":
            return Verdict("deny", "plan mode is read-only: nothing is changed or run until you approve the plan")
        if self.mode == "auto" and kind == "exec" and target and not self.rules.allows(tool, target) and self._auto_parts_ok(tool, target):
            return Verdict("allow", "auto mode: each part allowed by your rules or lower-risk")
        if self.mode == "auto" and kind == "exec" and target and not self.rules.allows(tool, target):
            # Auto: XENIO's own risk rating decides. Lower-risk (reads, safe writes such as git commit or mkdir) runs; what
            # needs confirmation (push, install, delete) still asks; high risk (sudo, curl | sh) is blocked outright.
            decision = policy.classify_command(target, self.paths, self.root)
            if decision.blocked or decision.level >= policy.RiskLevel.HIGH_RISK:
                return Verdict("deny", (decision.reason or "auto mode blocks high-risk commands") + ": switch to Manual (Shift+Tab) to approve it yourself")
            if decision.level <= (policy.RiskLevel.READ if host.WINDOWS else policy.RiskLevel.SAFE_WRITE):  # no wall around it there
                return Verdict("allow", "auto mode: lower-risk")
            return Verdict("ask", summary=decision.summary or f"run: {target}")
        if self.rules.allows(tool, target) or (tool, target) in self.always:
            return Verdict("allow", "allowed by a rule")
        if kind == "edit":
            if self.mode in ("accept_edits", "auto"):
                return Verdict("allow")
            return Verdict("ask", summary=f"{tool} {target}")
        decision = policy.classify_command(target, self.paths, self.root)
        if decision.blocked:
            return Verdict("deny", decision.reason or "XENIO's safety policy blocks this command")
        if decision.level == policy.RiskLevel.READ:
            return Verdict("allow")
        return Verdict("ask", summary=decision.summary or f"run: {target}")

    def _auto_parts_ok(self, tool: str, target: str) -> bool:
        """Auto mode, a chained command: fine when each part is allowed by a rule of yours or is lower-risk on its own
        (`rm report.py && mkdir report` with `Bash(rm report.py)` allowed). Anything blocked anywhere: no."""
        parts = segments(target) if tool == "Bash" else None
        if not parts or len(parts) < 2 and not self.rules.allow:
            return False
        if policy.classify_command(target, self.paths, self.root).blocked:
            return False
        for part in parts:
            if self.rules.allows(tool, part):
                continue
            d = policy.classify_command(part, self.paths, self.root)
            if d.blocked or d.level > (policy.RiskLevel.READ if host.WINDOWS else policy.RiskLevel.SAFE_WRITE):
                return False
        return True

    def remember(self, tool: str, target: str) -> None:
        """You said "yes, always" for this exact thing (this session only)."""
        self.always.add((tool, target))


__all__ = ["Permissions", "Rules", "Verdict", "MODES", "KINDS"]
