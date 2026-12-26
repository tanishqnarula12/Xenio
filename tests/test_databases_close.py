"""XENIO's stores open their database for each action. Each of them has to close it again: a long job would run out of files."""

import os
import sqlite3
from pathlib import Path

import pytest

from app.cloud.chats import Chats
from app.foundry.store import FoundryStore
from app.integrations.base import Database
from app.meetings.store import MeetingStore
from app.memory.learned import LearnedMemory
from app.ui.history import ChatHistory

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None


def open_files(folder) -> list[str]:
    """The files in this folder that are open now. Not all that this process has open: threads of other tests open and close theirs meanwhile."""
    found = []
    if fcntl is None:  # there an open database cannot get a new name
        for path in (p for p in Path(folder).rglob("*") if p.is_file()):
            try:
                path.rename(path.with_name(path.name + ".free")).rename(path)
            except OSError:
                found.append(str(path))
        return found
    for fd in os.listdir("/dev/fd"):
        try:
            if hasattr(fcntl, "F_GETPATH"):
                name = fcntl.fcntl(int(fd), fcntl.F_GETPATH, bytes(1024)).split(b"\0")[0].decode()
            else:
                name = os.readlink(f"/proc/self/fd/{fd}")
        except OSError:
            continue  # closed again already
        if name.startswith(os.path.realpath(folder)):
            found.append(name)
    return found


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
        before = open_files(tmp_path)
        for _ in range(12):
            use(store)
        assert len(open_files(tmp_path)) <= len(before) + 1, open_files(tmp_path)
    finally:
        gc.enable()


def test_one_that_stays_open_would_be_noticed(tmp_path):
    left = sqlite3.connect(tmp_path / "x.db")
    left.execute("CREATE TABLE t (a)")
    assert open_files(tmp_path)
    left.close()
    assert not open_files(tmp_path)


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
