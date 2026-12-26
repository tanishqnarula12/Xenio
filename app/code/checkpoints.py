"""Checkpoints: every turn's file changes, kept so you can go back (``/rewind``, or Esc twice at an empty prompt).

Content-addressed: each version of a file XENIO Code changed is stored once, by its SHA-256, under XENIO's data folder
(``code/checkpoints/<session>/objects``), and each turn records, per file, what it was before XENIO first touched it in
that turn (or that it did not exist) and what XENIO left it as. Nothing in your project is used for this; git is not touched.

Going back is safe around your own work: a file is restored only if it is still exactly as XENIO left it. If you (or
anything else) changed it since, it is left alone and named, so nothing of yours is overwritten. Files XENIO Code did
not change through its own tools (say, what a Bash command did) are not tracked, and going back says so.

You choose what goes back: the code, the conversation (back to before that message), or both.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from pathlib import Path

from app.code.sessions import _masked


@dataclass
class Turn:
    index: int
    prompt: str
    messages_before: int                     # how long the conversation was before this message
    at: float = field(default_factory=time.time)
    files: dict[str, dict] = field(default_factory=dict)   # relative path -> {"before": sha|None, "after": sha|None}


@dataclass
class RewindReport:
    restored: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)       # files XENIO had created
    kept_yours: list[str] = field(default_factory=list)    # changed since XENIO left them: not touched
    conversation: bool = False
    messages_now: int = 0


class Checkpoints:
    def __init__(self, folder: Path, root: Path):
        self.folder = Path(folder)
        self.root = Path(root).resolve()
        self.objects = self.folder / "objects"
        self.objects.mkdir(parents=True, exist_ok=True)
        self.index_file = self.folder / "turns.json"
        self.turns: list[Turn] = self._load()

    # ---- storage -----------------------------------------------------------------------------------------------------

    def _load(self) -> list[Turn]:
        try:
            return [Turn(**t) for t in json.loads(self.index_file.read_text(encoding="utf-8"))]
        except (OSError, ValueError, TypeError):
            return []

    def _save(self) -> None:
        tmp = self.index_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(_masked([t.__dict__ for t in self.turns]), ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.index_file)

    def _put(self, data: bytes) -> str:
        sha = hashlib.sha256(data).hexdigest()
        blob = self.objects / sha
        if not blob.exists():
            tmp = blob.with_suffix(".tmp")
            tmp.write_bytes(data)
            tmp.replace(blob)
        return sha

    def _get(self, sha: str) -> bytes:
        return (self.objects / sha).read_bytes()

    @staticmethod
    def _sha_of(path: Path) -> str | None:
        return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None

    # ---- recording ---------------------------------------------------------------------------------------------------

    def begin(self, prompt: str, messages_before: int) -> Turn:
        turn = Turn(len(self.turns), " ".join(prompt.split("\n\n[")[0].split())[:120], messages_before)
        self.turns.append(turn)
        self._save()
        return turn

    def before_change(self, path: Path) -> None:
        """Called just before XENIO Code changes ``path``: its first state in this turn is kept."""
        if not self.turns:
            return
        rel = Path(path).resolve().relative_to(self.root).as_posix()
        files = self.turns[-1].files
        if rel not in files:
            p = self.root / rel
            files[rel] = {"before": self._put(p.read_bytes()) if p.is_file() else None, "after": None}
            self._save()

    def after_change(self, path: Path) -> None:
        if not self.turns:
            return
        rel = Path(path).resolve().relative_to(self.root).as_posix()
        entry = self.turns[-1].files.get(rel)
        if entry is not None:
            p = self.root / rel
            entry["after"] = self._put(p.read_bytes()) if p.is_file() else None
            self._save()

    # ---- going back --------------------------------------------------------------------------------------------------

    def list(self) -> list[dict]:
        return [{"index": t.index, "prompt": t.prompt, "at": t.at, "files": sorted(t.files)} for t in self.turns]

    def rewind(self, index: int, code: bool = True, conversation: bool = True) -> tuple[RewindReport, int | None]:
        """Back to just before turn ``index``. Returns the report and, when the conversation goes back, how many messages
        it keeps. Your own later changes to a file are never overwritten."""
        if not 0 <= index < len(self.turns):
            raise ValueError("no such checkpoint")
        report = RewindReport()
        if code:
            later = self.turns[index:]
            touched: dict[str, tuple[str | None, str | None]] = {}  # file -> (its state before `index`, what XENIO left last)
            for t in later:
                for rel, e in t.files.items():
                    first_before = touched[rel][0] if rel in touched else e["before"]
                    touched[rel] = (first_before, e["after"])
            for rel, (before, left) in sorted(touched.items()):
                p = self.root / rel
                if self._sha_of(p) != left:  # changed since XENIO left it: yours now
                    report.kept_yours.append(rel)
                    continue
                if before is None:
                    if p.exists():
                        p.unlink()
                    report.removed.append(rel)
                else:
                    p.parent.mkdir(parents=True, exist_ok=True)
                    tmp = p.with_name(f".{p.name}.xenio-rewind")
                    tmp.write_bytes(self._get(before))
                    tmp.replace(p)
                    report.restored.append(rel)
        keep = None
        if conversation:
            keep = self.turns[index].messages_before
            report.conversation = True
            report.messages_now = keep
            self.turns = self.turns[:index]
            self._save()
        return report, keep


__all__ = ["Checkpoints", "Turn", "RewindReport"]
