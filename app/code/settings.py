"""XENIO Code settings, in three layers (as Claude Code's):

  1. yours, for every project:      ~/.xenio/settings.json
  2. the project's, shared in git:  <project>/.xenio/settings.json
  3. this machine's, not shared:    <project>/.xenio/settings.local.json

    {"model": "nabh:deepseek-v4-pro",
     "permissions": {"defaultMode": "accept_edits", "allow": ["Bash(npm test:*)"], "deny": ["Read(secrets/**)"]},
     "hooks": {"PostToolUse": [{"matcher": "Edit|Write", "hooks": [{"type": "command", "command": "npm run lint --silent", "timeout": 60}]}]},
     "mcpServers": {"docs": {"command": "npx", "args": ["-y", "some-mcp-server"]}, "remote": {"url": "https://…/mcp"}}}

Later layers win for single values; rule lists add up; a deny anywhere stays a deny.

**Trust.** A folder you cloned could carry settings that run commands on your Mac (hooks, MCP servers) or wave tools through
without asking (allow rules, an accept-edits default). Those parts of the project's own layers apply only after you trust
that folder, and only for exactly what you saw: if they change, you are asked again. Deny rules and the model need no
trust (they can only make it safer or choose the brain). Your own layer is yours and always applies.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

HOOK_EVENTS = ("PreToolUse", "PostToolUse", "UserPromptSubmit", "Stop")


@dataclass
class Settings:
    model: str = ""
    mode: str = ""
    allow: list[str] = field(default_factory=list)
    deny: list[str] = field(default_factory=list)
    hooks: dict[str, list[dict]] = field(default_factory=dict)      # event -> [{matcher, hooks: [{command, timeout}], source}]
    mcp: dict[str, dict] = field(default_factory=dict)              # name -> {command, args, env | url, source}
    sources: list[str] = field(default_factory=list)                # the files read
    problems: list[str] = field(default_factory=list)               # files that could not be read: said, not fatal
    untrusted: dict = field(default_factory=dict)                   # what the project asks for, waiting for your trust
    fingerprint: str = ""

    @property
    def needs_trust(self) -> bool:
        return bool(self.untrusted)


def _read(path: Path, problems: list[str]) -> dict | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        problems.append(f"{path}: not valid JSON ({str(exc)[:80]})")
        return None
    if not isinstance(data, dict):
        problems.append(f"{path}: must be a JSON object")
        return None
    return data


def _hooks_of(data: dict, source: str, problems: list[str]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for event, groups in (data.get("hooks") or {}).items():
        if event not in HOOK_EVENTS:
            problems.append(f"{source}: unknown hook event {event!r} (known: {', '.join(HOOK_EVENTS)})")
            continue
        for g in groups if isinstance(groups, list) else []:
            if not isinstance(g, dict):
                continue
            cmds = [{"command": str(h["command"]), "timeout": float(h.get("timeout") or 60)} for h in g.get("hooks") or []
                    if isinstance(h, dict) and h.get("type", "command") == "command" and h.get("command")]
            if cmds:
                out.setdefault(event, []).append({"matcher": str(g.get("matcher") or ""), "hooks": cmds, "source": source})
    return out


def _mcp_of(data: dict, source: str) -> dict[str, dict]:
    out = {}
    for name, cfg in (data.get("mcpServers") or {}).items():
        if isinstance(cfg, dict) and (cfg.get("command") or cfg.get("url")):
            out[str(name)] = {**cfg, "source": source}
    return out


def trust_file(home: Path) -> Path:
    return Path(home) / ".xenio" / "trusted.json"


def trusted(root: Path, fingerprint: str, home: Path) -> bool:
    try:
        return json.loads(trust_file(home).read_text(encoding="utf-8")).get(str(Path(root).resolve())) == fingerprint
    except (OSError, ValueError):
        return False


def trust(root: Path, fingerprint: str, home: Path) -> None:
    f = trust_file(home)
    f.parent.mkdir(parents=True, exist_ok=True)
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data[str(Path(root).resolve())] = fingerprint
    f.write_text(json.dumps(data, indent=1), encoding="utf-8")


def load(root: Path, home: Path | None = None, trust_all: bool = False) -> Settings:
    root, home = Path(root).resolve(), Path(home) if home is not None else Path.home()
    s = Settings()
    layers = [("yours", home / ".xenio" / "settings.json"), ("project", root / ".xenio" / "settings.json"),
              ("local", root / ".xenio" / "settings.local.json")]
    asked: dict = {"hooks": {}, "mcp": {}, "allow": [], "mode": ""}
    for label, path in layers:
        data = _read(path, s.problems)
        if data is None:
            continue
        s.sources.append(str(path))
        perms = data.get("permissions") or {}
        if data.get("model"):
            s.model = str(data["model"])
        s.deny += [str(r) for r in perms.get("deny") or []]
        hooks, mcp = _hooks_of(data, label, s.problems), _mcp_of(data, label)
        allow = [str(r) for r in perms.get("allow") or []]
        mode = str(perms.get("defaultMode") or "")
        if label == "yours":
            for ev, groups in hooks.items():
                s.hooks.setdefault(ev, []).extend(groups)
            s.mcp.update(mcp)
            s.allow += allow
            s.mode = mode or s.mode
        else:  # the project's: waits for your trust
            for ev, groups in hooks.items():
                asked["hooks"].setdefault(ev, []).extend(groups)
            asked["mcp"].update(mcp)
            asked["allow"] += allow
            asked["mode"] = mode or asked["mode"]
    wanted = bool(asked["hooks"] or asked["mcp"] or asked["allow"] or asked["mode"] in ("accept_edits", "auto"))
    if asked["mode"] == "plan":  # a safer default needs no trust
        s.mode = "plan"
    if wanted:
        s.fingerprint = hashlib.sha256(json.dumps(asked, sort_keys=True).encode()).hexdigest()[:24]
        if trust_all or trusted(root, s.fingerprint, home):
            apply_project(s, asked)
        else:
            s.untrusted = asked
    return s


def apply_project(s: Settings, asked: dict) -> None:
    for ev, groups in asked["hooks"].items():
        s.hooks.setdefault(ev, []).extend(groups)
    s.mcp.update(asked["mcp"])
    s.allow += asked["allow"]
    if asked["mode"]:
        s.mode = asked["mode"]
    s.untrusted = {}


def describe_untrusted(asked: dict) -> list[str]:
    lines = []
    for ev, groups in asked.get("hooks", {}).items():
        for g in groups:
            for h in g["hooks"]:
                lines.append(f"run on {ev}{' (' + g['matcher'] + ')' if g['matcher'] else ''}: {h['command']}")
    for name, cfg in asked.get("mcp", {}).items():
        lines.append(f"start MCP server {name}: {cfg.get('url') or ' '.join([str(cfg.get('command'))] + [str(a) for a in cfg.get('args') or []])}")
    for rule in asked.get("allow", []):
        lines.append(f"allow without asking: {rule}")
    if asked.get("mode") in ("accept_edits", "auto"):
        lines.append(f"start in {asked['mode'].replace('_', ' ')} mode (fewer questions)")
    return lines


__all__ = ["Settings", "load", "trust", "trusted", "apply_project", "describe_untrusted", "HOOK_EVENTS"]
