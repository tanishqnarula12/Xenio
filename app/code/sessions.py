"""XENIO Code sessions: kept on disk so a conversation can be resumed (``--resume <id>``, ``--continue`` = the last one here).

One JSON file per session in XENIO's data folder (``code/sessions/``), written atomically after every step: the
messages exactly as the model saw them (so a resumed session keeps every tool call with its result), the model, the mode,
the to-do list, and where it ran.
"""

from __future__ import annotations

import json
import os
import secrets
import tempfile
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class Session:
    id: str
    cwd: str
    model: str
    mode: str = "default"
    title: str = ""
    created: float = field(default_factory=time.time)
    updated: float = field(default_factory=time.time)
    messages: list[dict] = field(default_factory=list)   # without the system prompt: that is rebuilt each time
    todos: list[dict] = field(default_factory=list)
    usage: dict = field(default_factory=lambda: {"prompt_tokens": 0, "completion_tokens": 0})
    shown: list[dict] = field(default_factory=list)      # what you saw (your messages, replies, steps): the panel redraws it on reopen;
                                                         # compaction never touches it


def _masked(value):
    """A session on disk never keeps a secret: a token you pasted, or one in a command (git push https://user:TOKEN@...)."""
    from app.safety.policy import redact_secrets

    if isinstance(value, str):
        return redact_secrets(value)
    if isinstance(value, list):
        return [_masked(v) for v in value]
    if isinstance(value, dict):
        return {k: _masked(v) for k, v in value.items()}
    return value


class SessionStore:
    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)

    def new(self, cwd: Path, model: str, mode: str = "default") -> Session:
        return Session(id=f"xc-{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}", cwd=str(Path(cwd).resolve()), model=model, mode=mode)

    def _path(self, sid: str) -> Path:
        if not sid.replace("-", "").replace("_", "").isalnum():
            raise ValueError("not a session id")
        return self.folder / f"{sid}.json"

    def save(self, s: Session) -> None:
        s.updated = time.time()
        if not s.title:
            first = next((m.get("content") for m in s.messages if m.get("role") == "user" and isinstance(m.get("content"), str)), "")
            s.title = " ".join(str(first).split("\n\n[")[0].split("\n\n<file")[0].split())[:80]  # what you typed, not what was attached
        fd, tmp = tempfile.mkstemp(dir=str(self.folder), suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(_masked(asdict(s)), f, ensure_ascii=False)
        os.replace(tmp, self._path(s.id))

    def load(self, sid: str) -> Session:
        path = self._path(sid)
        if not path.exists():
            raise FileNotFoundError(f"no session {sid}")
        data = json.loads(path.read_text(encoding="utf-8"))
        return Session(**{k: v for k, v in data.items() if k in Session.__dataclass_fields__})

    def list(self, cwd: Path | None = None, limit: int = 30) -> list[dict]:
        out = []
        for p in sorted(self.folder.glob("xc-*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if cwd is not None and d.get("cwd") != str(Path(cwd).resolve()):
                continue
            out.append({k: d.get(k) for k in ("id", "title", "cwd", "model", "mode", "updated")} | {"messages": len(d.get("messages") or [])})
            if len(out) >= limit:
                break
        return out

    def latest(self, cwd: Path) -> Session | None:
        found = self.list(cwd, 1)
        return self.load(found[0]["id"]) if found else None


__all__ = ["Session", "SessionStore"]
