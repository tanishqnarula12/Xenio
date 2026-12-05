"""Phase 7: the meeting's whiteboard. A real board you and XENIO work on at the same time, with every version kept.

The board is items (stickies, shapes, frames, connectors) kept as meeting items of kind "board", each change one
``board.op`` event in the meeting's log. So:
  * **incremental**: XENIO adds or changes one item at a time (a new decision becomes one sticky; a decision that is
    confirmed changes that sticky's colour). It never replaces the whole board;
  * **conflict-aware**: an item you made or changed is yours: XENIO never moves, rewrites or removes it. Two edits of the
    same item from an old view (``base_version``) is a conflict, said, never silently lost;
  * **versioned**: every op is in the log; ``history`` lists them and ``restore(seq)`` brings the board back to how it
    was at any point, as new ops (the history itself is never rewritten).

The same board can be live in Google Meet: Meet's whiteboard is an add-on board (Miro, in Activities -> Whiteboarding),
and app/meetings/miro.py keeps the two in step, both ways.
"""

from __future__ import annotations

import logging
import re
import uuid

from app.logging_setup import event

log = logging.getLogger("xenio.meetings.board")

TYPES = ("sticky", "shape", "frame", "connector", "text")
COLORS = ("light_yellow", "yellow", "orange", "light_green", "green", "light_blue", "blue", "light_pink", "pink", "violet", "gray")
FRAMES = {  # where XENIO puts what it understands: one column each
    "topic": ("Topics", 0), "decision": ("Decisions", 1), "action": ("Actions", 2), "question": ("Open questions", 3),
}
FRAME_W, FRAME_H, GAP, STICKY = 460, 1400, 60, 200
FIELDS = ("type", "text", "color", "x", "y", "w", "h", "start", "end", "frame")


class BoardConflict(Exception):
    def __init__(self, current: dict):
        super().__init__("this item was changed meanwhile")
        self.current = current


class BoardError(Exception):
    pass


def color_for(item: dict) -> str:
    kind, status = item.get("kind"), item.get("status")
    if kind == "decision":
        return {"confirmed": "light_green", "rejected": "gray", "deferred": "orange"}.get(status, "yellow")
    if kind == "action":
        return "gray" if status == "done" else "light_blue"
    if kind == "question":
        return "gray" if status == "answered" else "light_pink"
    return "orange"


def words_for(item: dict) -> str:
    text = item.get("title") or item.get("text") or item.get("task") or ""
    if item.get("kind") == "action":
        extra = " · ".join(x for x in (item.get("owner"), item.get("deadline")) if x)
        text = f"{text}\n{extra}" if extra else text
    if item.get("kind") == "decision" and item.get("status") not in ("confirmed", None):
        text = f"{text}\n({item['status']})"
    return text[:500]


class Board:
    """``store`` is MeetingStore; ``record(kind, event_id, payload)`` keeps and tells through the meeting bus;
    ``on_change(op, item)`` is told after each op (the Miro sync)."""

    def __init__(self, meeting_id: str, store, record=None, on_change=None):
        self.meeting_id = meeting_id
        self.store = store
        self._record = record or (lambda kind, eid, payload: store.event(meeting_id, kind, eid, **payload))
        self.on_change = on_change
        self.stats = {"ops": 0, "kept_yours": 0}

    # ---- reading -------------------------------------------------------------------------------------------------------

    def all(self) -> list[dict]:
        return self.store.items(self.meeting_id, "board")

    def items(self) -> list[dict]:
        return [i for i in self.all() if i["status"] == "live"]

    def get(self, item_id: str) -> dict | None:
        return next((i for i in self.all() if i["id"] == item_id), None)

    def version(self) -> int:
        ops = self.history()
        return ops[-1]["seq"] if ops else 0

    def history(self) -> list[dict]:
        return [{"seq": e["seq"], "at": e["at"], "op": e["body"].get("op"), "actor": e["body"].get("actor"),
                 "id": (e["body"].get("item") or {}).get("id"), "text": ((e["body"].get("item") or {}).get("text") or "")[:80]}
                for e in self.store.events(self.meeting_id, 0, 100000) if e["type"] == "board.op"]

    # ---- changing ------------------------------------------------------------------------------------------------------

    def apply(self, op: str, item: dict, actor: str = "user", base_version: int | None = None) -> dict | None:
        """One change. ``actor`` "xenio" never touches what is yours (returns None); "user" (or "miro", people on the
        board in Meet) with a stale ``base_version`` is a conflict."""
        if op not in ("add", "update", "remove"):
            raise BoardError(f"no such board change: {op}")
        current = self.get(str(item.get("id") or "")) if item.get("id") else None
        if op == "add":
            if current is not None and current["status"] == "live":
                raise BoardError("that item is already on the board")
            kind = item.get("type") if item.get("type") in TYPES else "sticky"
            new = {"id": item.get("id") or f"b-{uuid.uuid4().hex[:10]}", "kind": "board", "status": "live", "type": kind,
                   **_clean(item), "by": actor, "evidence": list(item.get("evidence") or [])[:8]}
            if item.get("link"):
                new["link"] = item["link"]
            if actor != "xenio":
                new["edited_by"] = "user"
            return self._keep("add", new, actor)
        if current is None or current["status"] != "live":
            raise BoardError("no such item on the board")
        if actor == "xenio" and current.get("edited_by") == "user":
            self.stats["kept_yours"] += 1
            return None  # yours: XENIO builds around it, never over it
        if base_version is not None and actor != "xenio" and int(base_version) != current["version"]:
            raise BoardConflict(current)
        if op == "remove":
            return self._keep("remove", {**current, "status": "removed"}, actor)
        changed = {**current, **_clean(item)}
        if actor != "xenio":
            changed["edited_by"] = "user"
        if all(changed.get(k) == current.get(k) for k in FIELDS):
            return current  # nothing changed: no version, no event
        return self._keep("update", changed, actor)

    def _keep(self, op: str, item: dict, actor: str) -> dict:
        stored = self.store.item(self.meeting_id, item)
        self._record("board.op", f"board.op:{stored['id']}:{stored['version']}", {"op": op, "actor": actor, "item": stored})
        self.stats["ops"] += 1
        if self.on_change is not None:
            try:
                self.on_change(op, stored)
            except Exception as exc:  # the Miro side failing never loses the board here
                event(log, "Board change not sent on", logging.WARNING, error=str(exc)[:160])
        return stored

    def restore(self, seq: int, actor: str = "user") -> int:
        """The board as it was at ``seq``, brought back as new changes. Returns how many items changed."""
        then: dict[str, dict] = {}
        for e in self.store.events(self.meeting_id, 0, 100000):
            if e["type"] == "board.op" and e["seq"] <= seq:
                then[e["body"]["item"]["id"]] = e["body"]["item"]
        changed = 0
        for item in self.all():
            old = then.get(item["id"])
            if old is None or old["status"] != "live":
                if item["status"] == "live":
                    self.apply("remove", item, actor)
                    changed += 1
            elif item["status"] != "live":
                self._keep("add", {**old, "status": "live", "edited_by": "user"}, actor)
                changed += 1
            elif any(old.get(k) != item.get(k) for k in FIELDS):
                self.apply("update", {**{k: old.get(k) for k in FIELDS}, "id": item["id"]}, actor)
                changed += 1
        return changed

    # ---- XENIO's part: what the meeting is, as it happens --------------------------------------------------------------

    def _frame(self, kind: str) -> dict:
        title, column = FRAMES[kind]
        fid = f"frame-{kind}"
        found = self.get(fid)
        if found is not None and found["status"] == "live":
            return found
        if found is not None:  # you removed it: not put back
            return found
        return self.apply("add", {"id": fid, "type": "frame", "text": title, "x": column * (FRAME_W + GAP), "y": 0,
                                  "w": FRAME_W, "h": FRAME_H}, "xenio")

    def follow(self, item: dict) -> dict | None:
        """One of XENIO's meeting items (topic, decision, task, question), on the board: added once, kept up to date."""
        kind = item.get("kind")
        if kind not in FRAMES:
            return None
        text = words_for(item)
        if not text.strip():
            return None
        mine = next((b for b in self.all() if b.get("link") == item["id"]), None)
        if mine is not None:
            if mine["status"] != "live":
                return None  # removed by you: not brought back
            return self.apply("update", {"id": mine["id"], "text": text, "color": color_for(item)}, "xenio")
        frame = self._frame(kind)
        if frame is None or frame["status"] != "live":
            return None
        inside = [b for b in self.items() if b.get("frame") == frame["id"]]
        slot = len(inside)
        x = frame["x"] + 20 + (slot % 2) * (STICKY + 20)
        y = frame["y"] + 70 + (slot // 2) * (STICKY + 20)
        return self.apply("add", {"type": "sticky", "text": text, "color": color_for(item), "x": x, "y": y, "w": STICKY,
                                  "h": STICKY, "frame": frame["id"], "link": item["id"], "evidence": item.get("evidence")}, "xenio")

    def catch_up(self, items: list[dict]) -> int:
        """A meeting from before the board existed: its items put on it once."""
        if self.all():
            return 0
        done = 0
        for item in items:
            if self.follow(item) is not None:
                done += 1
        return done

    def mind_map(self, result: dict) -> int:
        """A mind map the team made (app/meetings/team.py, checked against the lines), drawn beside the columns."""
        center_text = str(result.get("center") or result.get("title") or "This meeting")[:120]
        left = len(FRAMES) * (FRAME_W + GAP)
        frame = self.apply("add", {"type": "frame", "text": f"Mind map: {center_text}"[:120], "x": left, "y": 0, "w": 1500, "h": 1400}, "xenio")
        cx, cy = left + 750, 700
        center = self.apply("add", {"type": "shape", "text": center_text, "x": cx - 130, "y": cy - 60, "w": 260, "h": 120,
                                    "color": "violet", "frame": frame["id"]}, "xenio")
        branches = result.get("branches") or []
        made = 2
        import math
        for i, b in enumerate(branches[:10]):
            angle = 2 * math.pi * i / max(1, len(branches[:10]))
            bx, by = cx + 420 * math.cos(angle), cy + 420 * math.sin(angle)
            node = self.apply("add", {"type": "sticky", "text": str(b.get("text") or "")[:200], "x": round(bx - 90), "y": round(by - 90),
                                      "w": 180, "h": 180, "color": "light_yellow", "frame": frame["id"],
                                      "evidence": b.get("evidence")}, "xenio")
            self.apply("add", {"type": "connector", "start": center["id"], "end": node["id"]}, "xenio")
            made += 2
            for j, child in enumerate((b.get("children") or [])[:4]):
                ca = angle + (j - 1.5) * 0.35
                kid = self.apply("add", {"type": "text", "text": str(child)[:140], "x": round(cx + 680 * math.cos(ca) - 80),
                                         "y": round(cy + 680 * math.sin(ca) - 20), "w": 160, "h": 40, "frame": frame["id"]}, "xenio")
                self.apply("add", {"type": "connector", "start": node["id"], "end": kid["id"]}, "xenio")
                made += 2
        return made


def _clean(item: dict) -> dict:
    out = {}
    for k in FIELDS:
        if k not in item:
            continue
        v = item[k]
        if k in ("x", "y", "w", "h"):
            try:
                v = max(-100000, min(100000, round(float(v))))
            except (TypeError, ValueError):
                continue
        elif k == "color":
            v = v if v in COLORS else "light_yellow"
        elif k == "type":
            v = v if v in TYPES else "sticky"
        else:
            v = re.sub(r"[\x00-\x08\x0b-\x1f]", "", str(v or ""))[:500] if v is not None else None
        out[k] = v
    return out


__all__ = ["Board", "BoardConflict", "BoardError", "color_for", "words_for", "COLORS"]
