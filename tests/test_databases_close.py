"""XENIO's stores open their database for each action. Each of them has to close it again: a long job would run out of files."""

import os
import sqlite3

import pytest

from app.cloud.chats import Chats
from app.foundry.store import FoundryStore
from app.integrations.base import Database
from app.meetings.store import MeetingStore
from app.memory.learned import LearnedMemory
from app.ui.history import ChatHistory


def open_files() -> int:
    return len(os.listdir("/dev/fd"))


@pytest.mark.parametrize("make, use", [
    (lambda p: FoundryStore(p / "f.db"), lambda s: s.execute("SELECT 1")),
    (lambda p: MeetingStore(p / "m.db"), lambda s: s.create(os.urandom(4).hex(), "Standup")),
    (lambda p: ChatHistory(p / "c.db"), lambda s: s.start("hello")),
    (lambda p: LearnedMemory(p / "l.db"), lambda s: s.enabled()),
    (lambda p: Chats(p), lambda s: s.take([], ["x"])),
], ids=["war room", "meetings", "chats", "learned", "cloud chats"])
def test_nothing_stays_open(tmp_path, make, use):
    import gc

    gc.disable()  # nobody tidies up behind it
    try:
        store = make(tmp_path)
        before = open_files()
        for _ in range(12):
            use(store)
        assert open_files() <= before + 1
    finally:
        gc.enable()


def test_what_went_wrong_is_taken_back_and_closed(tmp_path):
    with sqlite3.connect(tmp_path / "x.db", factory=Database) as db:
        db.execute("CREATE TABLE t (a)")
    with pytest.raises(ZeroDivisionError), sqlite3.connect(tmp_path / "x.db", factory=Database) as db:
        db.execute("INSERT INTO t VALUES (1)")
        1 / 0
    with pytest.raises(sqlite3.ProgrammingError):
        db.execute("SELECT 1")
    with sqlite3.connect(tmp_path / "x.db", factory=Database) as db:
        assert db.execute("SELECT count(*) FROM t").fetchone()[0] == 0
