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
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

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
        self.config = config or {}
        self.root = Path(root)
        self.session_id = session_id
        self._run = runner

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
                done = self._run(["/bin/sh", "-c", h["command"]], input=data, capture_output=True, text=True, cwd=str(self.root),
                                 env=env, timeout=h.get("timeout") or 60)
            except subprocess.TimeoutExpired:
                result.errors.append(f"hook timed out after {int(h.get('timeout') or 60)}s: {h['command'][:80]}")
                continue
            except OSError as exc:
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
