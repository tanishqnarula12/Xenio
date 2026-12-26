"""Hooks: your own commands at fixed points of XENIO Code's work, as in Claude Code.

  PreToolUse        before a tool runs (``matcher``: a regular expression on the tool's name, e.g. "Edit|Write", "Bash")
  PostToolUse       after it ran
  UserPromptSubmit  when you send a message
  Stop              when XENIO Code is about to finish its answer

Each command gets the event as JSON on stdin ({"hook_event_name", "session_id", "cwd", "tool_name", "tool_input",
"tool_response", "prompt"}) and runs in the project folder, with XENIO_PROJECT_DIR (and CLAUDE_PROJECT_DIR) set.

What it answers:
  * exit code 0: fine. For UserPromptSubmit, what it prints is added to your message as context. It may also print JSON:
    {"decision": "block", "reason": "…"} to block, or {"decision": "approve"} (PreToolUse) to let the call go ahead
    without asking you (a deny rule or the safety policy still wins).
  * exit code 2: block. What it printed on stderr is the reason, given to the model (PreToolUse: the call is not made;
    PostToolUse: the model is told; UserPromptSubmit: your message is not sent; Stop: XENIO Code keeps working on it).
  * anything else: an error, shown to you; the work goes on.

A skill may bring hooks of its own (``hooks:`` in its SKILL.md front matter, the same shape). They are added when the skill
is loaded and stay on for the rest of the session; unlike yours, they run in the sandbox as commands do (the project
writable, the skill's folder readable, no network but localhost, a private HOME), with CLAUDE_SKILL_DIR set to its folder.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from app import host

OUTPUT_CHARS = 4000


@dataclass
class HookResult:
    block: bool = False
    approve: bool = False
    reason: str = ""
    context: str = ""
    errors: list[str] = field(default_factory=list)
    ran: int = 0


class Hooks:
    def __init__(self, config: dict[str, list[dict]], root: Path, session_id: str = "", runner=subprocess.run):
        self.config = {k: list(v) for k, v in (config or {}).items() if isinstance(v, list)}  # a copy: skills add to it
        self.root = Path(root)
        self.session_id = session_id
        self._run = runner
        self.sandbox_run = None  # app.foundry.sandbox.run for a skill's hooks (tests swap it)
        self.from_skills: list[str] = []
        self.skill_folders: list[Path] = []  # the skills' folders (commands may read them), shared with helpers

    def add_skill(self, name: str, config: dict, folder: Path, env: dict, readable: list[Path]) -> list[str]:
        """Turn on a loaded skill's own hooks (once). Returns the events they hook into."""
        if name in self.from_skills or not isinstance(config, dict):
            return []
        events = []
        for event, groups in config.items():
            for g in groups if isinstance(groups, list) else []:
                if not isinstance(g, dict):
                    continue
                hooks = [{"command": str(h["command"]), "timeout": h.get("timeout"), "skill": name, "folder": str(folder),
                          "env": {**env, "CLAUDE_SKILL_DIR": str(folder), "XENIO_SKILL_DIR": str(folder)}, "readable": [Path(folder), *readable]}
                         for h in g.get("hooks") or [] if isinstance(h, dict) and h.get("command") and h.get("type", "command") == "command"]
                if hooks:
                    self.config.setdefault(str(event), []).append({"matcher": str(g.get("matcher") or ""), "hooks": hooks})
                    events.append(str(event))
        self.from_skills.append(name)
        return list(dict.fromkeys(events))

    def _sandboxed(self, h: dict, data: str, timeout: float):
        from app.foundry import sandbox

        run = self.sandbox_run or sandbox.run
        env = {**h["env"], "XENIO_PROJECT_DIR": str(self.root), "CLAUDE_PROJECT_DIR": str(self.root)}
        temp, home = Path(tempfile.gettempdir()).resolve(), Path(env.get("HOME") or "/").resolve()
        own = [home] if temp in home.parents else []  # its private HOME; a run on Linux has a temporary folder of its own, so it has to be named
        res = run(["/bin/sh", "-c", h["command"]], self.root, [self.root, Path(tempfile.gettempdir()), *own], readable=h["readable"],
                  env=env, timeout=timeout, stdin=data, localhost=True)
        if res.timed_out:
            raise subprocess.TimeoutExpired(h["command"], timeout)
        return subprocess.CompletedProcess(h["command"], res.code if res.code is not None else 1, res.output or "", res.output or "")

    def has(self, event: str) -> bool:
        return bool(self.config.get(event))

    def _matching(self, event: str, tool: str) -> list[dict]:
        out = []
        for g in self.config.get(event, []):
            m = g.get("matcher") or ""
            if event in ("PreToolUse", "PostToolUse") and m not in ("", "*"):
                try:
                    if not re.fullmatch(m, tool or ""):
                        continue
                except re.error:
                    continue
            out += g["hooks"]
        return out

    def fire(self, event: str, payload: dict) -> HookResult:
        hooks = self._matching(event, str(payload.get("tool_name") or ""))
        result = HookResult()
        if not hooks:
            return result
        data = json.dumps({"hook_event_name": event, "session_id": self.session_id, "cwd": str(self.root), **payload}, default=str)
        env = {**os.environ, "XENIO_PROJECT_DIR": str(self.root), "CLAUDE_PROJECT_DIR": str(self.root)}
        for h in hooks:
            result.ran += 1
            try:
                if h.get("skill"):
                    done = self._sandboxed(h, data, float(h.get("timeout") or 60))
                else:
                    done = self._run(host.shell(h["command"]), input=data, capture_output=True, text=True, cwd=str(self.root),
                                     env=env, timeout=h.get("timeout") or 60)
            except subprocess.TimeoutExpired:
                result.errors.append(f"hook timed out after {int(h.get('timeout') or 60)}s: {h['command'][:80]}")
                continue
            except Exception as exc:  # OSError, or the sandbox not being there (a skill's hook never runs outside it)
                result.errors.append(f"hook could not run: {h['command'][:80]} ({exc})")
                continue
            out, err = (done.stdout or "")[:OUTPUT_CHARS], (done.stderr or "")[:OUTPUT_CHARS]
            if done.returncode == 2:
                result.block = True
                result.reason = (result.reason + "\n" + (err.strip() or f"blocked by: {h['command'][:80]}")).strip()
                continue
            if done.returncode != 0:
                result.errors.append(f"hook failed (exit {done.returncode}): {h['command'][:80]}" + (f": {err.strip()[:200]}" if err.strip() else ""))
                continue
            decided = _json(out)
            if decided is not None:
                if decided.get("decision") == "block":
                    result.block = True
                    result.reason = (result.reason + "\n" + str(decided.get("reason") or "blocked by a hook")).strip()
                elif decided.get("decision") == "approve":
                    result.approve = True
                if decided.get("additionalContext"):
                    result.context += str(decided["additionalContext"])[:OUTPUT_CHARS] + "\n"
            elif event == "UserPromptSubmit" and out.strip():
                result.context += out.strip() + "\n"
        if result.block:
            result.approve = False
        return result

    async def afire(self, event: str, payload: dict) -> HookResult:
        if not self.has(event):
            return HookResult()
        return await asyncio.to_thread(self.fire, event, payload)


def _json(text: str) -> dict | None:
    t = text.strip()
    if not (t.startswith("{") and t.endswith("}")):
        return None
    try:
        data = json.loads(t)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


__all__ = ["Hooks", "HookResult"]
