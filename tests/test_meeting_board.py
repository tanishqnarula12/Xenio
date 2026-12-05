"""Phase 7: the meeting's whiteboard. Incremental, never over your edits, every version kept; live in Google Meet (Miro)."""

import asyncio
import io
import json
import urllib.error

import pytest

from app.meetings.board import Board, BoardConflict, BoardError
from app.meetings.miro import MiroClient, MiroError, MiroSync, board_id, plain
from app.meetings.store import MeetingStore
from app.meetings.team import MeetingTeam


def make(tmp_path):
    store = MeetingStore(tmp_path / "meetings.db")
    store.create("m1", "Planning")
    return Board("m1", store), store


def decision(status="proposed", text="Ship in December", iid="decision-1"):
    return {"id": iid, "kind": "decision", "status": status, "text": text, "evidence": ["s1"]}


def test_xenio_puts_the_meeting_on_the_board_one_item_at_a_time(tmp_path):
    board, store = make(tmp_path)
    board.follow(decision())
    board.follow({"id": "action-1", "kind": "action", "status": "detected", "task": "Send the deck", "owner": "Priya", "deadline": "Friday", "evidence": ["s2"]})
    board.follow({"id": "note-1", "kind": "note", "text": "notes stay in the notes", "evidence": ["s1"]})  # not a board thing
    items = {i["type"]: i for i in board.items() if i["type"] == "frame"}
    assert {i["text"] for i in board.items() if i["type"] == "frame"} == {"Decisions", "Actions"} and items
    stickies = [i for i in board.items() if i["type"] == "sticky"]
    assert len(stickies) == 2 and "Send the deck\nPriya · Friday" in [s["text"] for s in stickies]
    first = next(s for s in stickies if s.get("link") == "decision-1")
    assert first["color"] == "yellow" and "(proposed)" in first["text"]
    board.follow(decision("confirmed"))  # confirmed: the same sticky changes, nothing is redrawn
    again = board.get(first["id"])
    assert again["color"] == "light_green" and again["version"] == 2 and len([i for i in board.items() if i["type"] == "sticky"]) == 2


def test_your_change_is_never_written_over_and_what_you_removed_never_comes_back(tmp_path):
    board, _ = make(tmp_path)
    mine = board.follow(decision())
    board.apply("update", {"id": mine["id"], "text": "Ship mid December (my words)", "x": 900}, "user")
    assert board.follow(decision("confirmed")) is None and board.stats["kept_yours"] == 1
    kept = board.get(mine["id"])
    assert kept["text"] == "Ship mid December (my words)" and kept["x"] == 900 and kept["edited_by"] == "user"
    other = board.follow(decision(iid="decision-2", text="Hire two engineers"))
    board.apply("remove", other, "user")
    assert board.follow(decision("confirmed", "Hire two engineers", "decision-2")) is None
    assert board.get(other["id"])["status"] == "removed"


def test_an_edit_from_an_old_view_is_a_conflict_not_a_silent_loss(tmp_path):
    board, _ = make(tmp_path)
    s = board.apply("add", {"type": "sticky", "text": "idea"}, "user")
    board.apply("update", {"id": s["id"], "text": "idea, refined"}, "user", base_version=s["version"])
    with pytest.raises(BoardConflict) as caught:
        board.apply("update", {"id": s["id"], "text": "stale edit"}, "user", base_version=s["version"])
    assert caught.value.current["text"] == "idea, refined"
    with pytest.raises(BoardError):
        board.apply("explode", {"id": s["id"]}, "user")


def test_every_version_is_kept_and_the_board_can_go_back(tmp_path):
    board, _ = make(tmp_path)
    a = board.apply("add", {"type": "sticky", "text": "A", "x": 0, "y": 0}, "user")
    at = board.version()
    board.apply("update", {"id": a["id"], "text": "A changed", "x": 300}, "user")
    b = board.apply("add", {"type": "sticky", "text": "B"}, "user")
    assert [h["op"] for h in board.history()] == ["add", "update", "add"]
    assert board.restore(at) == 2  # A back as it was, B gone
    assert board.get(a["id"])["text"] == "A" and board.get(a["id"])["x"] == 0 and board.get(b["id"])["status"] == "removed"
    assert len(board.history()) == 5  # going back is new history; the old is never rewritten


def test_a_meeting_from_before_gets_its_board_once(tmp_path):
    board, store = make(tmp_path)
    items = [decision(), {"id": "question-1", "kind": "question", "status": "open", "text": "Who owns pricing?", "evidence": ["s3"]}]
    assert board.catch_up(items) == 2 and board.catch_up(items) == 0


# ---- Miro: the same board, live in Google Meet ------------------------------------------------------------------------


class FakeMiro:
    """Miro's REST API as far as XENIO uses it: every request is recorded."""

    def __init__(self):
        self.calls, self.items, self.n = [], {}, 0

    def __call__(self, req, timeout):
        method, url = req.get_method(), req.full_url
        body = json.loads(req.data) if req.data else None
        self.calls.append((method, url.replace("https://api.miro.com/v2", ""), body, req.headers.get("Authorization")))
        path = url.split("/v2")[1]
        if method == "GET" and "/items" in path:
            return io.BytesIO(json.dumps({"data": list(self.items.values())}).encode())
        if method == "GET":
            return io.BytesIO(json.dumps({"id": "uXjVBoard=", "name": "Planning", "viewLink": "https://miro.com/app/board/uXjVBoard=/"}).encode())
        if method == "POST":
            self.n += 1
            rid = f"r{self.n}"
            kind = path.rsplit("/", 1)[-1]
            self.items[rid] = {"id": rid, "type": {"sticky_notes": "sticky_note", "frames": "frame", "shapes": "shape", "texts": "text"}.get(kind, kind),
                               "data": (body or {}).get("data", {}), "position": (body or {}).get("position", {}),
                               "geometry": (body or {}).get("geometry", {})}
            return io.BytesIO(json.dumps({"id": rid}).encode())
        if method == "PATCH":
            return io.BytesIO(b"{}")
        if method == "DELETE":
            self.items.pop(path.rsplit("/", 1)[-1], None)
            return io.BytesIO(b"")
        raise AssertionError(method)


def linked(tmp_path):
    board, store = make(tmp_path)
    miro = FakeMiro()
    sync = MiroSync(board, MiroClient("testsecretvalue-123", "uXjVBoard=", miro))
    board.on_change = sync.push
    return board, store, miro, sync


def test_a_miro_board_link_is_understood_and_anything_else_refused():
    assert board_id("https://miro.com/app/board/uXjVN1a2b3c=/?share_link_id=9") == "uXjVN1a2b3c="
    with pytest.raises(MiroError):
        board_id("https://evil.example/board")
    assert plain("<p>Ship it</p><p>by Friday &amp; done</p>") == "Ship it\nby Friday & done"


def test_each_change_reaches_the_board_in_meet_as_one_change(tmp_path):
    board, store, miro, sync = linked(tmp_path)
    s = board.follow(decision())
    posts = [c for c in miro.calls if c[0] == "POST"]
    assert [p[1] for p in posts] == ["/boards/uXjVBoard=/frames", "/boards/uXjVBoard=/sticky_notes"]
    assert posts[1][2]["style"]["fillColor"] == "yellow" and "<p>Ship in December</p>" in posts[1][2]["data"]["content"]
    assert posts[1][3] == "Bearer testsecretvalue-123"
    board.follow(decision("confirmed"))
    patch = [c for c in miro.calls if c[0] == "PATCH"][-1]
    assert patch[1] == f"/boards/uXjVBoard=/sticky_notes/{sync.links[s['id']]['remote']}" and patch[2]["style"]["fillColor"] == "light_green"
    board.apply("remove", board.get(s["id"]), "user")
    assert miro.calls[-1][0] == "DELETE" and s["id"] not in sync.links


def test_what_people_change_on_the_board_in_meet_comes_back_as_theirs(tmp_path):
    board, store, miro, sync = linked(tmp_path)
    s = board.follow(decision())
    rid = sync.links[s["id"]]["remote"]
    miro.items[rid]["data"]["content"] = "<p>Ship in January</p>"  # someone rewrote it in the meeting
    miro.items["r99"] = {"id": "r99", "type": "sticky_note", "data": {"content": "<p>New idea from Arjun</p>"},
                         "position": {"x": 100, "y": 100}, "geometry": {"width": 200}}
    sent_before = len(miro.calls)
    assert sync.pull() == 2
    now = board.get(s["id"])
    assert now["text"] == "Ship in January" and now["edited_by"] == "user" and now["by"] == "xenio"
    assert any(i["text"] == "New idea from Arjun" and i["by"] == "miro" for i in board.items())
    assert [c[0] for c in miro.calls[sent_before:]] == ["GET"]  # theirs is not sent back to where it came from
    assert board.follow(decision("confirmed")) is None  # and XENIO now leaves it alone
    del miro.items[rid]  # someone removed it in the meeting
    sync.pull()
    assert board.get(s["id"])["status"] == "removed"


def test_connecting_later_sends_the_whole_board_once_frames_first(tmp_path):
    board, store = make(tmp_path)
    board.follow(decision())
    miro = FakeMiro()
    sync = MiroSync(board, MiroClient("testsecretvalue", "uXjVBoard=", miro))
    assert sync.push_all() == 2 and sync.push_all() == 0
    assert [c[1].rsplit("/", 1)[-1] for c in miro.calls] == ["frames", "sticky_notes"]
    assert MiroSync(board, MiroClient("testsecretvalue", "uXjVBoard=", miro)).links == sync.links  # kept across a restart


def test_miro_saying_no_is_said_plainly_and_the_token_never_in_it(tmp_path):
    def refuse(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, None)
    with pytest.raises(MiroError) as caught:
        MiroClient("testsecretvalue-xyz", "uXjVBoard=", refuse).check()
    assert "did not accept the token" in str(caught.value) and "testsecretvalue-xyz" not in str(caught.value)
    with pytest.raises(MiroError):
        MiroClient("", "b")


def test_a_mind_map_is_drawn_on_the_board_from_real_lines(tmp_path):
    board, store = make(tmp_path)
    store.segment("m1", {"id": "s1", "seq": 1, "source": "meeting", "speaker": "Others", "start_ms": 0, "end_ms": 3000,
                         "text": "We need pricing, a launch date and hiring.", "final": True})
    answer = {"title": "Launch", "center": "Launch plan",
              "branches": [{"text": "Pricing", "children": ["Pro tier", "Free tier"], "evidence": ["s1"]},
                           {"text": "Invented branch", "children": [], "evidence": ["s99"]}]}
    team = MeetingTeam("m1", store, lambda m: answer, board=board)

    async def go():
        team.ask("Xenio, create a mind map")
        await team.finish()
    asyncio.run(go())
    job = store.items("m1", "job")[0]
    assert job["specialist"] == "mind_map" and job["status"] == "done" and job["result"]["dropped"] == 1
    kinds = [i["type"] for i in board.items()]
    assert kinds.count("frame") == 1 and kinds.count("shape") == 1 and kinds.count("sticky") == 1 and kinds.count("text") == 2
    assert kinds.count("connector") == 3 and job["result"]["drawn"] == 8


def test_a_bad_listing_from_miro_never_wipes_the_board(tmp_path):
    board, store, miro, sync = linked(tmp_path)
    for i in range(6):
        board.follow(decision(iid=f"decision-{i}", text=f"Decision number {i}"))
    miro.items.clear()  # Miro answered with nothing (a bad page, an outage): not six people deleting at once
    sync.pull()
    assert len([i for i in board.items() if i["type"] == "sticky"]) == 6


def test_small_talk_is_never_put_on_the_board():
    from app.meetings.team import verify
    lines = {"s1": {"id": "s1", "speaker": "Others", "text": "Pricing and hiring, oh I see."}}
    out = verify("mind_map", {"center": "Plan", "branches": [
        {"text": "Pricing", "children": ["Pro tier", "Oh, I see", "Nevermind", "Provides ..."], "evidence": ["s1"]},
        {"text": "User reactions", "children": ["I see"], "evidence": ["s1"]}]}, lines)
    assert [b["text"] for b in out["branches"]] == ["Pricing"] and out["branches"][0]["children"] == ["Pro tier"] and out["dropped"] == 1


def test_miro_drawing_a_sticky_taller_is_not_someone_moving_it(tmp_path):
    """Measured on a real board: a 200-wide sticky comes back 229 tall. Only a real move counts."""
    board, store, miro, sync = linked(tmp_path)
    s = board.follow(decision())
    rid = sync.links[s["id"]]["remote"]
    miro.items[rid]["geometry"] = {"width": 199.99999999999997, "height": 229.14572864321605}
    assert sync.pull() == 0 and board.get(s["id"]).get("edited_by") is None  # still XENIO's
    miro.items[rid]["position"] = {"x": miro.items[rid]["position"]["x"] + 300, "y": miro.items[rid]["position"]["y"]}
    assert sync.pull() == 1
    moved = board.get(s["id"])
    assert moved["x"] == s["x"] + 300 and moved["h"] == 200 and moved["edited_by"] == "user"
