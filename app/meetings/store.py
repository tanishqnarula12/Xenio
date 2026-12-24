"""Everything a meeting leaves behind, in one SQLite file in XENIO's data folder (``meetings.db``), readable by the user alone.

The same pattern as The Foundry's store (app/foundry/store.py): numbered migrations, and an ordered event log that is the
source of truth for what happened (Phase 4 builds the replay on it). Free text is redacted on the way in, so a key said in
a meeting is not kept. Raw sound is never stored here.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
import uuid
from pathlib import Path

from app.integrations.base import Database
from app.safety.policy import redact_for_file

MIGRATIONS: list[tuple[int, str]] = [
    (1, """
    CREATE TABLE meetings (id TEXT PRIMARY KEY, title TEXT NOT NULL, source TEXT NOT NULL, app TEXT NOT NULL DEFAULT '',
                           state TEXT NOT NULL, started REAL NOT NULL, ended REAL, body TEXT NOT NULL DEFAULT '{}');
    CREATE TABLE segments (meeting_id TEXT NOT NULL, id TEXT NOT NULL, seq INTEGER NOT NULL, source TEXT NOT NULL,
                           speaker TEXT NOT NULL, start_ms INTEGER NOT NULL, end_ms INTEGER NOT NULL, text TEXT NOT NULL,
                           final INTEGER NOT NULL, language TEXT NOT NULL DEFAULT '', at REAL NOT NULL,
                           PRIMARY KEY (meeting_id, id));
    CREATE INDEX segments_order ON segments (meeting_id, start_ms);
    CREATE TABLE events (seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT NOT NULL UNIQUE, meeting_id TEXT NOT NULL,
                         type TEXT NOT NULL, body TEXT NOT NULL, at REAL NOT NULL);
    CREATE INDEX events_meeting ON events (meeting_id, seq);
    """),
    (2, """
    CREATE TABLE items (meeting_id TEXT NOT NULL, id TEXT NOT NULL, kind TEXT NOT NULL, status TEXT NOT NULL, body TEXT NOT NULL,
                        evidence TEXT NOT NULL, version INTEGER NOT NULL, created REAL NOT NULL, updated REAL NOT NULL,
                        PRIMARY KEY (meeting_id, id));
    CREATE INDEX items_kind ON items (meeting_id, kind);
    """),
    (3, """
    CREATE TABLE briefings (event_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, body TEXT NOT NULL, made REAL NOT NULL);
    """),
]


class MeetingStore:
    def __init__(self, path: Path, clock=time.time):
        self.path = Path(path)
        self._clock = clock
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._migrate()
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10, factory=Database)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def _migrate(self) -> None:
        with self._lock, self.connect() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)")
            row = conn.execute("SELECT MAX(version) AS v FROM schema_version").fetchone()
            current = row["v"] or 0
            for version, sql in MIGRATIONS:
                if version > current:
                    conn.executescript(sql)
                    conn.execute("INSERT INTO schema_version (version) VALUES (?)", (version,))

    # ---- meetings ------------------------------------------------------------------------------------------------------

    def create(self, meeting_id: str, title: str, source: str = "mac", app: str = "") -> dict:
        now = self._clock()
        with self._lock, self.connect() as conn:
            conn.execute("INSERT INTO meetings (id, title, source, app, state, started) VALUES (?, ?, ?, ?, 'live', ?)",
                         (meeting_id, _clean(title, 200), source, app[:80], now))
        self.event(meeting_id, "meeting.started", title=_clean(title, 200), source=source)
        return self.meeting(meeting_id) or {}

    def update(self, meeting_id: str, **fields) -> None:
        allowed = {k: v for k, v in fields.items() if k in ("title", "app", "state", "ended")}
        if not allowed:
            return
        sets = ", ".join(f"{k} = ?" for k in allowed)
        with self._lock, self.connect() as conn:
            conn.execute(f"UPDATE meetings SET {sets} WHERE id = ?", (*allowed.values(), meeting_id))

    def meeting(self, meeting_id: str) -> dict | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM meetings WHERE id = ?", (meeting_id,)).fetchone()
        return dict(row) if row else None

    def meetings(self, limit: int = 50) -> list[dict]:
        """Every meeting, newest first, with what it holds: for the list beside the meeting chat."""
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT m.*, (SELECT COUNT(*) FROM segments s WHERE s.meeting_id = m.id AND s.final = 1) AS lines, "
                "(SELECT COUNT(*) FROM items i WHERE i.meeting_id = m.id AND i.kind = 'decision') AS decisions, "
                "(SELECT COUNT(*) FROM items i WHERE i.meeting_id = m.id AND i.kind = 'action') AS actions, "
                "(SELECT COUNT(*) FROM items i WHERE i.meeting_id = m.id AND i.kind = 'note') AS notes, "
                "(SELECT COUNT(*) FROM items i WHERE i.meeting_id = m.id AND i.kind = 'question' AND i.status = 'open') AS open_questions, "
                "(SELECT text FROM segments s WHERE s.meeting_id = m.id AND s.final = 1 ORDER BY start_ms LIMIT 1) AS first_line "
                "FROM meetings m ORDER BY m.started DESC LIMIT ?", (limit,)).fetchall()
        return [{k: r[k] for k in r.keys() if k != "body"} for r in rows]

    # ---- the transcript ------------------------------------------------------------------------------------------------

    def segment(self, meeting_id: str, seg: dict) -> None:
        """A transcript segment, written or brought up to date (a partial becomes final under the same id)."""
        with self._lock, self.connect() as conn:
            conn.execute(
                "INSERT INTO segments (meeting_id, id, seq, source, speaker, start_ms, end_ms, text, final, language, at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(meeting_id, id) DO UPDATE SET end_ms = excluded.end_ms, "
                "text = excluded.text, final = excluded.final, language = excluded.language, at = excluded.at",
                (meeting_id, seg["id"], int(seg["seq"]), seg["source"], seg["speaker"], int(seg["start_ms"]), int(seg["end_ms"]),
                 _clean(seg["text"], 4000), 1 if seg.get("final") else 0, str(seg.get("language") or "")[:8], self._clock()))

    def transcript(self, meeting_id: str, final_only: bool = False) -> list[dict]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM segments WHERE meeting_id = ? " + ("AND final = 1 " if final_only else "") +
                                "ORDER BY start_ms, seq", (meeting_id,)).fetchall()
        return [dict(r) for r in rows]

    # ---- what the meeting is about: topics, notes, decisions, actions, questions (app/meetings/intel.py) -----------------

    def item(self, meeting_id: str, item: dict) -> dict:
        """One item, written or brought up to date; its version grows with each change. Returns it as stored."""
        now = self._clock()
        body = {k: _scrub(v) for k, v in item.items() if k not in ("id", "kind", "status", "evidence")}
        with self._lock, self.connect() as conn:
            row = conn.execute("SELECT version, created FROM items WHERE meeting_id = ? AND id = ?", (meeting_id, item["id"])).fetchone()
            version, created = ((row["version"] + 1), row["created"]) if row else (1, now)
            conn.execute("INSERT OR REPLACE INTO items (meeting_id, id, kind, status, body, evidence, version, created, updated) "
                         "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (meeting_id, item["id"], item["kind"], str(item.get("status") or ""),
                                                             json.dumps(body, ensure_ascii=False), json.dumps(list(item.get("evidence") or [])),
                                                             version, created, now))
        return {**item, "version": version, "created": created, "updated": now}

    def items(self, meeting_id: str, kind: str = "") -> list[dict]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM items WHERE meeting_id = ?" + (" AND kind = ?" if kind else "") + " ORDER BY created",
                                (meeting_id, kind) if kind else (meeting_id,)).fetchall()
        return [{"id": r["id"], "kind": r["kind"], "status": r["status"], **json.loads(r["body"]), "evidence": json.loads(r["evidence"]),
                 "version": r["version"], "created": r["created"], "updated": r["updated"]} for r in rows]

    # ---- briefings (Phase 9): one per calendar event, made again only when what it rests on changed -----------------------

    def briefing(self, event_id: str) -> dict | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM briefings WHERE event_id = ?", (event_id,)).fetchone()
        return {"fingerprint": row["fingerprint"], "body": json.loads(row["body"]), "made": row["made"]} if row else None

    def save_briefing(self, event_id: str, fingerprint: str, body: dict) -> None:
        with self._lock, self.connect() as conn:
            conn.execute("INSERT OR REPLACE INTO briefings (event_id, fingerprint, body, made) VALUES (?, ?, ?, ?)",
                         (event_id, fingerprint, json.dumps(_scrub(body), ensure_ascii=False), self._clock()))

    # ---- the event log --------------------------------------------------------------------------------------------------

    def event(self, meeting_id: str, event_type: str, event_id: str = "", /, **payload) -> dict:
        """One event, in order. ``event_id`` makes it idempotent: the same event twice is kept once."""
        eid = event_id or uuid.uuid4().hex
        body = json.dumps(_scrub(payload), ensure_ascii=False)
        with self._lock, self.connect() as conn:
            cur = conn.execute("INSERT OR IGNORE INTO events (id, meeting_id, type, body, at) VALUES (?, ?, ?, ?, ?)",
                               (eid, meeting_id, event_type, body, self._clock()))
            seq = cur.lastrowid if cur.rowcount else None
        return {"id": eid, "seq": seq, "type": event_type, "meeting_id": meeting_id, **payload}

    def events(self, meeting_id: str, since: int = 0, limit: int = 1000) -> list[dict]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM events WHERE meeting_id = ? AND seq > ? ORDER BY seq LIMIT ?",
                                (meeting_id, since, limit)).fetchall()
        return [{**dict(r), "body": json.loads(r["body"])} for r in rows]


def _clean(text, limit: int) -> str:
    return redact_for_file("meeting", " ".join(str(text or "").split()))[:limit]


def _scrub(value):
    if isinstance(value, str):
        return redact_for_file("meeting", value)[:4000]
    if isinstance(value, dict):
        return {k: _scrub(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_scrub(v) for v in value][:200]
    return value


__all__ = ["MeetingStore"]
