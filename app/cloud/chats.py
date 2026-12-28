"""Your chats, to read on your phone while the Mac is off: a copy of the list that XENIO on your Mac keeps (app/ui/history.py). The Mac brings what
changed twice a minute, and what you delete there goes here too. Kept in a file of its own, readable by the service alone."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
from pathlib import Path

from app.integrations.base import Database, clip

ID = re.compile(r"chat_[0-9a-f]{16}")
MOST, LONGEST, SHOWN = 500, 12_000, 300  # messages of one chat, characters of one message, chats in the list
AT_ONCE, ROUNDS, QUIET = 150_000, 4, 15.0  # what the Mac sends: characters in one go, goes in one round, and only chats that nobody writes in right now
_SCHEMA = """
CREATE TABLE IF NOT EXISTS chats (id TEXT PRIMARY KEY, title TEXT NOT NULL, updated REAL NOT NULL, pinned REAL NOT NULL, sig TEXT NOT NULL, first TEXT NOT NULL, n INTEGER NOT NULL, kind TEXT NOT NULL DEFAULT 'chat');
CREATE TABLE IF NOT EXISTS said (chat TEXT NOT NULL, i INTEGER NOT NULL, who TEXT NOT NULL, at REAL NOT NULL, text TEXT NOT NULL, PRIMARY KEY (chat, i));
"""


def digest(marks: dict[str, str]) -> str:
    """The same on both sides when both have the same chats."""
    return hashlib.sha256(json.dumps(sorted(marks.items())).encode()).hexdigest()[:16]


def around(text: str, query: str, chars: int = 120) -> str:
    """The place where it was said."""
    flat = " ".join(text.split())
    at = flat.lower().find(query.lower())
    if at < 0 or len(flat) <= chars:
        return clip(flat, chars)
    start = max(0, at - chars // 3)
    return ("…" if start else "") + flat[start:start + chars].strip() + ("…" if start + chars < len(flat) else "")


class Chats:
    def __init__(self, folder: Path):
        self.path = Path(folder) / "chats.db"
        with self._open() as db:
            db.executescript(_SCHEMA)
            if "kind" not in {r[1] for r in db.execute("PRAGMA table_info(chats)")}:  # 2026-12-27
                db.execute("ALTER TABLE chats ADD COLUMN kind TEXT NOT NULL DEFAULT 'chat'")
        os.chmod(self.path, 0o600)
        self._digest = ""

    def _open(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10, factory=Database)
        db.row_factory = sqlite3.Row
        return db

    def _rows(self, sql: str, *given) -> list[sqlite3.Row]:
        db = self._open()
        try:
            return db.execute(sql, given).fetchall()
        finally:
            db.close()

    # ---- from the Mac ----

    def have(self) -> dict[str, str]:
        return {r["id"]: r["sig"] for r in self._rows("SELECT id, sig FROM chats")}

    def digest(self) -> str:
        if not self._digest:
            self._digest = digest(self.have())
        return self._digest

    def take(self, put: list, drop: list) -> None:
        db = self._open()
        try:
            with db:
                for chat in [c for c in put if isinstance(c, dict) and ID.fullmatch(str(c.get("id") or ""))]:
                    said = [m for m in list(chat.get("said") or [])[-MOST:] if isinstance(m, dict) and str(m.get("text") or "").strip()]
                    self._drop(db, chat["id"])
                    first = next((m["text"] for m in said if m.get("who") != "you"), said[0]["text"] if said else "")
                    db.execute("INSERT INTO chats (id, title, updated, pinned, sig, first, n, kind) VALUES (?,?,?,?,?,?,?,?)", (chat["id"], clip(chat.get("title"), 120), float(chat.get("updated") or 0), float(chat.get("pinned") or 0), str(chat.get("sig") or ""), clip(first, 140), len(said), clip(chat.get("kind") or "chat", 12)))
                    db.executemany("INSERT INTO said VALUES (?,?,?,?,?)", [(chat["id"], i, "you" if m.get("who") == "you" else "xenio", float(m.get("at") or 0), str(m["text"])[:LONGEST]) for i, m in enumerate(said)])
                for chat_id in drop:
                    self._drop(db, str(chat_id))
        finally:
            db.close()
            self._digest = ""

    @staticmethod
    def _drop(db: sqlite3.Connection, chat_id: str) -> None:
        db.execute("DELETE FROM said WHERE chat=?", (chat_id,))
        db.execute("DELETE FROM chats WHERE id=?", (chat_id,))

    def wipe(self) -> None:
        self.take([], list(self.have()))

    # ---- for the page and the talk ----

    def list(self, query: str = "", most: int = SHOWN) -> list[dict]:
        """The pinned ones first, then the newest. A search looks into every word that was said."""
        query = " ".join(query.split())[:100]
        rows = self._rows("SELECT * FROM chats WHERE n > 0 ORDER BY pinned > 0 DESC, updated DESC")
        out = [{"id": r["id"], "title": r["title"], "at": r["updated"], "pinned": bool(r["pinned"]), "n": r["n"], "text": r["first"], "kind": r["kind"]} for r in rows]
        if not query:
            return out[:most]
        like, found = "%" + re.sub(r"([\\%_])", r"\\\1", query) + "%", {}
        for r in self._rows("SELECT chat, text FROM said WHERE text LIKE ? ESCAPE '\\' ORDER BY i DESC", like):
            found[r["chat"]] = around(r["text"], query)
        return [{**c, "text": found.get(c["id"], c["text"])} for c in out if c["id"] in found or query.lower() in c["title"].lower()][:most]

    def read(self, chat_id: str) -> dict | None:
        kept = self._rows("SELECT * FROM chats WHERE id=?", chat_id)
        if not kept:
            return None
        said = self._rows("SELECT who, at, text FROM said WHERE chat=? ORDER BY i", chat_id)
        return {"id": chat_id, "title": kept[0]["title"], "at": kept[0]["updated"], "messages": [dict(m) for m in said]}


def bring(history, ask, there: object, known: dict, now: float, more: dict) -> dict:
    """On the Mac: gives the server the chats that changed. ``ask(body)`` asks its /api/chats; ``there``: the digest of what it has; ``known``: what this gave back
    the last time, so that nothing is asked twice. ``more`` goes along (what was heard of the talk there). Weak internet: what is missing goes the next time."""
    if not isinstance(there, str):  # a server from before
        return known
    mine = history.marks()
    if digest({k: v["sig"] for k, v in mine.items()}) == there and known.get("more") == more:
        return known
    have = known["have"] if known.get("there") == there else ask({"op": "have"}).get("have") or {}
    drop = [i for i in have if i not in mine]
    late = sorted((i for i, m in mine.items() if have.get(i) != m["sig"] and now - m["updated"] > QUIET), key=lambda i: -mine[i]["updated"])
    if not drop and not late:
        waits = any(have.get(i) != m["sig"] for i, m in mine.items())  # somebody is writing in it: what goes along waits with it
        if known.get("more") != more and not waits:
            ask({"op": "sync", "put": [], "drop": [], **more})
            return {"there": there, "have": have, "more": more}
        return {**known, "there": there, "have": have}
    for _ in range(ROUNDS):
        put, size = [], 0
        while late and (not put or size < AT_ONCE):
            chat = {**mine[late[0]], "id": late[0], "said": history.said(late[0], MOST, LONGEST)}
            put.append(chat)
            size += len(json.dumps(chat, ensure_ascii=False))
            late.pop(0)
        there = str(ask({"op": "sync", "put": put, "drop": drop, **(more if not late else {})}).get("chats") or "")
        have = {k: v for k, v in have.items() if k not in drop} | {c["id"]: c["sig"] for c in put}
        drop = []
        if not late:
            return {"there": there, "have": have, "more": more}
    return {**known, "there": there, "have": have}


__all__ = ["Chats", "around", "bring", "digest"]
