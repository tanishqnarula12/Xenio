"""What the mailroom remembers, in one SQLite file of its own (``mail.db``): the mail it has seen, the letters it wrote and what
became of each, your rules, and a record of every step. Standard library only."""

from __future__ import annotations

import base64
import json
import os
import secrets
import sqlite3
import threading
import time
from pathlib import Path

DB_FILE = "mail.db"
KEEP_MAIL_DAYS = 60
# a letter's life. "waiting" for your yes; "holding": goes by itself at send_at unless you stop it; "unsure": the line broke while
# it was being sent, so it may have gone (it is never sent again by itself)
OPEN = ("waiting", "holding", "failed", "unsure")
STATES = (*OPEN, "sending", "sent", "declined")

DEFAULTS = {"on": False, "alone": True, "hold_minutes": 3, "name": "", "instructions": "", "rules": [], "quiet_from": "23:00", "quiet_to": "07:00", "tz": "", "budget": 150, "calendar": True}

CAMPAIGN = ("cold", "follow")  # the kinds of letters that a campaign sends (app/mail/outreach.py)

TABLES = ("mail", "letters", "record", "kept", "campaigns", "prospects", "dates")
_TABLES = """
CREATE TABLE IF NOT EXISTS mail (id TEXT PRIMARY KEY, thread TEXT, sender TEXT, address TEXT, subject TEXT, at REAL, importance TEXT,
  summary TEXT, deadline TEXT, did TEXT, remind REAL, todo TEXT DEFAULT '', seen INTEGER DEFAULT 0, prospect TEXT DEFAULT '', due TEXT DEFAULT '', good INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS letters (id TEXT PRIMARY KEY, kind TEXT, state TEXT, to_address TEXT, subject TEXT, body TEXT, thread TEXT, reply_to TEXT,
  refs TEXT, mail TEXT, origin TEXT, why TEXT, send_at REAL, made REAL, changed REAL, sent REAL, gmail TEXT, error TEXT, about TEXT, looked REAL, prospect TEXT, attach TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS campaigns (id TEXT PRIMARY KEY, name TEXT, state TEXT, goal TEXT, about TEXT, how TEXT, per_day INTEGER, follow INTEGER, weekdays INTEGER, from_time TEXT,
  to_time TEXT, each_first INTEGER, attach TEXT, why TEXT, made REAL, started REAL, changed REAL, alone INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS prospects (id TEXT PRIMARY KEY, campaign TEXT, n INTEGER, company TEXT, person TEXT, address TEXT, site TEXT, sure INTEGER, note TEXT, state TEXT, step INTEGER,
  next_at REAL, subject TEXT, body TEXT, facts TEXT, thread TEXT, letter TEXT, why TEXT, stance TEXT, answer TEXT, tries INTEGER, sent REAL, answered REAL, changed REAL, anyway INTEGER, role TEXT DEFAULT '', title TEXT DEFAULT '', own INTEGER DEFAULT 0, way TEXT DEFAULT '',
  proof TEXT DEFAULT '', former TEXT DEFAULT '', gone INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS prospects_campaign ON prospects (campaign, state);
CREATE INDEX IF NOT EXISTS prospects_thread ON prospects (thread);
CREATE TABLE IF NOT EXISTS dates (id TEXT PRIMARY KEY, thread TEXT, prospect TEXT, who TEXT, person TEXT, role TEXT, address TEXT, what TEXT, about TEXT, start REAL, minutes INTEGER, whole INTEGER,
  place TEXT, state TEXT, event TEXT, link TEXT, own INTEGER, why TEXT, tries INTEGER, thanked INTEGER, made REAL, changed REAL);
CREATE TABLE IF NOT EXISTS record (n INTEGER PRIMARY KEY AUTOINCREMENT, at REAL, letter TEXT, what TEXT);
CREATE TABLE IF NOT EXISTS kept (key TEXT PRIMARY KEY, value TEXT);
CREATE INDEX IF NOT EXISTS mail_at ON mail (at);
CREATE INDEX IF NOT EXISTS letters_state ON letters (state);
"""
# columns that a mail.db from before does not have
_LATER = (("prospects", "role", "TEXT DEFAULT ''"), ("prospects", "title", "TEXT DEFAULT ''"), ("prospects", "own", "INTEGER DEFAULT 0"), ("prospects", "way", "TEXT DEFAULT ''"), ("letters", "attach", "TEXT DEFAULT ''"), ("mail", "todo", "TEXT DEFAULT ''"),
          ("mail", "seen", "INTEGER DEFAULT 0"), ("mail", "prospect", "TEXT DEFAULT ''"), ("mail", "due", "TEXT DEFAULT ''"), ("mail", "good", "INTEGER DEFAULT 0"), ("campaigns", "alone", "INTEGER DEFAULT 1"),
          ("prospects", "proof", "TEXT DEFAULT ''"), ("prospects", "former", "TEXT DEFAULT ''"), ("prospects", "gone", "INTEGER DEFAULT 0"))


class MailStore:
    def __init__(self, folder: Path, clock=time.time):
        self.path = Path(folder) / DB_FILE
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.clock = clock
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.path, check_same_thread=False, timeout=10)
        self._db.row_factory = sqlite3.Row
        with self._lock, self._db:
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.executescript(_TABLES)
            for table, column, kind in _LATER:
                if column not in {r["name"] for r in self._db.execute(f"PRAGMA table_info({table})")}:
                    self._db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _do(self, sql: str, *values) -> sqlite3.Cursor:
        with self._lock, self._db:
            return self._db.execute(sql, values)

    def _all(self, sql: str, *values) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._db.execute(sql, values)]

    # ---- small things kept ----

    def get(self, key: str, default=None):
        row = self._all("SELECT value FROM kept WHERE key=?", key)
        return json.loads(row[0]["value"]) if row else default

    def put(self, key: str, value) -> None:
        self._do("INSERT INTO kept VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", key, json.dumps(value, ensure_ascii=False))

    def settings(self) -> dict:
        kept = self.get("settings", {})
        return {k: kept.get(k, v) for k, v in DEFAULTS.items()}

    def version(self) -> str:
        """Another one after every change, also one made by another program (a tool of the model), so a page knows when to look again."""
        with self._lock:
            return f"{self._db.total_changes}.{self._db.execute('PRAGMA data_version').fetchone()[0]}"

    # ---- what the models cost, in rupees ----

    def spend(self, month: str, rupees: float, campaign: str = "") -> float:
        """Added to this month and to the campaign. What the month has come to."""
        with self._lock:
            months = self.get("spent", {})
            months[month] = round(months.get(month, 0) + rupees, 5)
            self.put("spent", dict(sorted(months.items())[-13:]))
            if campaign:
                each = self.get("spent_on", {})
                each[campaign] = round(each.get(campaign, 0) + rupees, 5)
                self.put("spent_on", each)
            return months[month]

    # ---- mail that came in ----

    def seen(self, mail_id: str) -> bool:
        return bool(self._all("SELECT 1 FROM mail WHERE id=?", mail_id))

    def add_mail(self, m: dict) -> None:
        words = ("id", "thread", "sender", "address", "subject", "importance", "summary", "deadline", "did", "todo", "prospect", "due")
        self._do(f"INSERT OR REPLACE INTO mail ({','.join(words)},at,remind,good) VALUES ({','.join('?' * len(words))},?,?,?)", *(m.get(k) or "" for k in words), m.get("at") or self.clock(), m.get("remind"), int(bool(m.get("good"))))

    def mail(self, limit: int = 40) -> list[dict]:
        return self._all("SELECT * FROM mail WHERE did != 'before' ORDER BY at DESC LIMIT ?", limit)

    def tidy(self) -> None:
        """Old mail is forgotten, but never what a company answered: forgotten, it would look like a new answer when they are written to again in March."""
        self._do("DELETE FROM mail WHERE at < ? AND prospect=''", self.clock() - KEEP_MAIL_DAYS * 86400)

    # ---- letters ----

    def add(self, letter: dict, what: str) -> dict:
        now, lid = self.clock(), "L" + secrets.token_hex(6)
        row = {"kind": "new", "state": "waiting", "thread": "", "reply_to": "", "refs": "", "mail": "", "origin": "xenio", "why": "", "send_at": None, "gmail": "",
               "error": "", "about": "", "prospect": "", "attach": "", **letter, "id": lid, "made": now, "changed": now, "sent": None}
        names = ("id", "kind", "state", "to_address", "subject", "body", "thread", "reply_to", "refs", "mail", "origin", "why", "send_at", "made", "changed", "sent", "gmail", "error", "about", "prospect", "attach")
        self._do(f"INSERT INTO letters ({','.join(names)}) VALUES ({','.join('?' * len(names))})", *(row[n] for n in names))
        self.note(lid, what)
        return row

    def letter(self, letter_id: str) -> dict | None:
        rows = self._all("SELECT * FROM letters WHERE id=?", letter_id)
        return rows[0] if rows else None

    def letters(self, states: tuple[str, ...], limit: int = 60) -> list[dict]:
        marks = ",".join("?" * len(states))
        return self._all(f"SELECT * FROM letters WHERE state IN ({marks}) ORDER BY changed DESC LIMIT ?", *states, limit)

    def done(self, limit: int = 40) -> list[dict]:
        """What became of your letters, newest first. A campaign's own are on its page."""
        return self._all("SELECT * FROM letters WHERE state IN ('sent','sending','declined') AND kind NOT IN ('cold','follow') ORDER BY changed DESC LIMIT ?", limit)

    def move(self, letter_id: str, before: tuple[str, ...], after: str, what: str, **more) -> bool:
        """From one state to the next, by one asker only: two taps on Send are one letter."""
        sets = "".join(f",{k}=?" for k in more)
        marks = ",".join("?" * len(before))
        done = self._do(f"UPDATE letters SET state=?,changed=?{sets} WHERE id=? AND state IN ({marks})", after, self.clock(), *more.values(), letter_id, *before)
        if done.rowcount == 1:
            self.note(letter_id, what)
            return True
        return False

    def forget(self, letter_id: str) -> None:
        """It lives on XENIO Cloud from now on."""
        self._do("DELETE FROM letters WHERE id=?", letter_id)
        self._do("DELETE FROM record WHERE letter=?", letter_id)

    def note(self, letter_id: str, what: str) -> None:
        self._do("INSERT INTO record (at,letter,what) VALUES (?,?,?)", self.clock(), letter_id, what)

    def steps(self, letter_id: str) -> list[dict]:
        return self._all("SELECT at,what FROM record WHERE letter=? ORDER BY n", letter_id)

    def looked_at(self, letter_id: str) -> None:
        self._do("UPDATE letters SET looked=? WHERE id=?", self.clock(), letter_id)

    def in_thread(self, thread: str) -> list[dict]:
        """What XENIO wrote in this conversation and you have not sent or changed yourself."""
        return self._all("SELECT * FROM letters WHERE thread=? AND thread!='' AND origin!='you' AND state IN ('waiting','holding','failed')", thread)

    def examples(self, limit: int = 3) -> list[str]:
        """Letters you changed, or asked for, and sent: how you write."""
        return [r["body"] for r in self._all("SELECT body FROM letters WHERE state='sent' AND origin='you' AND kind NOT IN ('cold','follow','try') AND length(body) BETWEEN 20 AND 900 ORDER BY sent DESC LIMIT ?", limit)]

    def not_wanted(self, address: str) -> bool:
        """You dropped XENIO's last two answers to this person and sent none since."""
        last = self._all("SELECT state FROM letters WHERE to_address=? AND kind='reply' AND (state='sent' OR (state='declined' AND error!='withdrawn')) ORDER BY changed DESC LIMIT 2", address)
        return len(last) == 2 and all(r["state"] == "declined" for r in last)

    def unanswered(self, after: float, before: float) -> list[dict]:
        """Letters with a question that went between these times and were not followed up."""
        return self._all("SELECT * FROM letters l WHERE state='sent' AND origin!='alone' AND kind NOT IN ('cold','follow','try') AND thread!='' AND sent>? AND sent<? AND body LIKE '%?%' AND kind!='nudge' "
                         "AND NOT EXISTS (SELECT 1 FROM letters n WHERE n.kind='nudge' AND n.thread=l.thread) ORDER BY sent LIMIT 10", after, before)

    def alone_since(self, since: float, address: str = "", thread: str = "") -> int:
        """Letters that went (or will go) without your yes since then: to anyone, to one person, or in one conversation."""
        sql, values = "SELECT COUNT(*) n FROM letters WHERE origin='alone' AND state IN ('holding','sending','sent','unsure') AND made>?", [since]
        if address:
            sql, values = sql + " AND to_address=?", [*values, address]
        if thread:
            sql, values = sql + " AND thread=?", [*values, thread]
        return self._all(sql, *values)[0]["n"]

    # ---- campaigns (app/mail/outreach.py) ----

    def insert(self, table: str, row: dict) -> None:
        self._do(f"INSERT INTO {table} ({','.join(row)}) VALUES ({','.join('?' * len(row))})", *row.values())

    def change(self, table: str, row_id: str, was: str = "", **changes) -> bool:
        """``was``: only while it is still in this state (you may have skipped a company while its letter was being written)."""
        changes["changed"] = self.clock()
        sql, values = f"UPDATE {table} SET {','.join(f'{k}=?' for k in changes)} WHERE id=?", [*changes.values(), row_id]
        return self._do(sql + (" AND state=?" if was else ""), *values, *([was] if was else [])).rowcount == 1

    def drop_campaigns(self, ids: list[str] | None = None) -> None:
        """They live on the other side from now on."""
        for c in self._all("SELECT id FROM campaigns") if ids is None else [{"id": i} for i in ids]:
            self._do("DELETE FROM prospects WHERE campaign=?", c["id"])
            self._do("DELETE FROM campaigns WHERE id=?", c["id"])
            self._do("DELETE FROM kept WHERE key=?", f"sheet_{c['id']}")
            self.drop_file(f"{c['id']}.pdf")

    def one(self, table: str, row_id: str) -> dict | None:
        rows = self._all(f"SELECT * FROM {table} WHERE id=?", row_id)
        return rows[0] if rows else None

    def file(self, name: str) -> Path:
        return self.path.parent / "mail_files" / Path(name).name

    def keep_file(self, name: str, data: bytes) -> None:
        path = self.file(name)
        path.parent.mkdir(mode=0o700, exist_ok=True)
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
            f.write(data)

    def drop_file(self, name: str) -> None:
        self.file(name).unlink(missing_ok=True)

    # ---- moving house (the Mac to XENIO Cloud) ----

    def pack(self) -> dict:
        folder = self.path.parent / "mail_files"
        files = {p.name: base64.b64encode(p.read_bytes()).decode() for p in folder.iterdir() if p.is_file()} if folder.is_dir() else {}
        return {**{t: self._all(f"SELECT * FROM {t}") for t in TABLES}, "files": files}

    def unpack(self, packed: dict) -> None:
        for name, data in (packed.get("files") or {}).items():
            self.keep_file(name, base64.b64decode(data))
        with self._lock, self._db:
            for table in TABLES:
                columns = [r["name"] for r in self._db.execute(f"PRAGMA table_info({table})")]
                self._db.execute(f"DELETE FROM {table}")
                for row in packed.get(table) or []:
                    row = {**{c: json.loads(kind.split("DEFAULT ")[1].replace("'", '"')) for t, c, kind in _LATER if t == table}, **row}  # packed by a side that did not know them yet
                    self._db.execute(f"INSERT INTO {table} ({','.join(columns)}) VALUES ({','.join('?' * len(columns))})", [row.get(c) for c in columns])
