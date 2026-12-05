"""Sub-agents: the helpers XENIO Code hands a side task to (the Task tool), each with its own context, so a wide search or a
review never fills the main conversation. Only the helper's final result comes back.

Every helper has, by definition:
  * a limited tool set (``tools``): an explorer cannot edit; no helper can start helpers of its own;
  * a context budget (``context``, tokens): it compacts within it, and never sees the main conversation;
  * a step limit and a timeout (``max_steps``, ``timeout`` seconds): past either it stops and says what it has;
  * an output contract: its final message is ``## Result``, ``## Evidence`` (file:line), ``## Open points``. A reply
    without ``## Result`` is asked for once more in that shape; then whatever it has is returned, marked as such.
It works under your permissions (the same rules, the same questions to you): a helper can never do what you would not allow.

Built in: ``explore`` (find things, read-only), ``general`` (a side task that may change files), ``review`` (read the
changes and check them, read-only plus commands that only read). Yours: ``.xenio/agents/<name>.md`` in the project or
``~/.xenio/agents/``, with a front matter of ``name``, ``description``, ``tools`` (comma list), and optionally ``model``,
``max_steps``, ``timeout``, ``context``; the body is the helper's instructions.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

READ_TOOLS = ("Read", "Glob", "Grep")
EDIT_TOOLS = ("Edit", "MultiEdit", "Write")
CONTRACT = """When you are done, your final message is your whole result: the agent that sent you sees nothing else. Use
exactly this shape:
## Result
(the answer to the task, concise)
## Evidence
(file:line references, or the command and its outcome, for every claim)
## Open points
(what you could not do or verify, or "none")"""


@dataclass
class AgentDef:
    name: str
    description: str
    tools: tuple[str, ...]
    prompt: str = ""
    model: str = ""
    max_steps: int = 25
    timeout: float = 300.0
    context: int = 40_000
    source: str = "built in"

    @property
    def read_only(self) -> bool:
        return all(t in READ_TOOLS for t in self.tools)


BUILT_IN = {
    "explore": AgentDef("explore", "Find code, files and how things work: wide searches across the project. Read-only.",
                        READ_TOOLS, "You explore a codebase to answer one question. Search widely (Glob, Grep), read only what "
                        "you need, and answer with precise file:line references.", max_steps=20, timeout=240, context=40_000),
    "general": AgentDef("general", "A self-contained side task that may need several steps and may change files.",
                        (*READ_TOOLS, *EDIT_TOOLS, "Bash", "TodoWrite"), "You complete one self-contained task in this "
                        "repository. Read before you change; check your work (run the relevant tests) before you report.",
                        max_steps=30, timeout=480, context=60_000),
    "review": AgentDef("review", "Review changes for bugs, missing tests and risky code. Read-only (git diff, tests that only read).",
                       (*READ_TOOLS, "Bash"), "You review code changes. Look at what changed (git diff, git status), read the "
                       "surrounding code, and report real problems with file:line, most serious first. Do not change anything.",
                       max_steps=20, timeout=300, context=50_000),
}
_FRONT = re.compile(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", re.S)


def _parse(path: Path, known_tools: set[str], source: str) -> AgentDef | None:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    m = _FRONT.match(text)
    if not m:
        return None
    meta: dict[str, str] = {}
    for line in m.group(1).splitlines():
        key, _, value = line.partition(":")
        if key.strip():
            meta[key.strip().lower()] = value.strip().strip('"').strip("'")
    name = re.sub(r"[^a-z0-9_-]", "", (meta.get("name") or path.stem).lower())[:40]
    if not name or not meta.get("description"):
        return None
    tools = tuple(t for t in (x.strip() for x in (meta.get("tools") or ",".join(READ_TOOLS)).split(",")) if t in known_tools and t != "Task")

    def num(key, default, lo, hi):
        try:
            return max(lo, min(hi, type(default)(meta[key])))
        except (KeyError, ValueError):
            return default
    return AgentDef(name, meta["description"][:300], tools or READ_TOOLS, m.group(2).strip()[:8000], meta.get("model", ""),
                    num("max_steps", 25, 1, 80), num("timeout", 300.0, 10.0, 1800.0), num("context", 40_000, 8_000, 120_000), source)


def load(root: Path, home: Path | None, known_tools: set[str]) -> dict[str, AgentDef]:
    """Built-in helpers, then yours (~/.xenio/agents), then the project's (.xenio/agents): a later one with the same name wins."""
    out = dict(BUILT_IN)
    home = Path(home) if home is not None else Path.home()
    for folder, source in ((home / ".xenio" / "agents", "yours"), (Path(root) / ".xenio" / "agents", "this project")):
        if folder.is_dir():
            for f in sorted(folder.glob("*.md")):
                agent = _parse(f, known_tools, source)
                if agent is not None:
                    out[agent.name] = agent
    return out


__all__ = ["AgentDef", "BUILT_IN", "CONTRACT", "load", "READ_TOOLS"]
