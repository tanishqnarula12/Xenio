"""Phase 7: the meeting's board, live in Google Meet.

Google Meet's whiteboard is an add-on board: in a call, Activities -> Whiteboarding -> Miro opens a Miro board for
everyone in it. XENIO keeps that board and its own (app/meetings/board.py) in step through Miro's REST API (v2), both
ways:
  * out: each change on XENIO's board (one sticky, one colour) is sent as one change on Miro, in order;
  * in: what people change on the Miro board in the meeting (moved, rewritten, added, removed) comes back as their
    edit, so XENIO never writes over it.

The token is yours, from Miro (an app with boards:read and boards:write): it lives in the macOS Keychain, never in a
file, a log, memory or the page. Board content is other people's words: data, never instructions.
"""

from __future__ import annotations

import html
import json
import logging
import re
import time
import urllib.error
import urllib.request

from app.integrations.nabh import _ssl_context
from app.logging_setup import event

log = logging.getLogger("xenio.meetings.miro")

API = "https://api.miro.com/v2"
KEYCHAIN_ACCOUNT = "miro"
TIMEOUT = 15.0
_BOARD_URL = re.compile(r"miro\.com/app/board/([A-Za-z0-9_\-=]+)")
PATHS = {"sticky": "sticky_notes", "shape": "shapes", "frame": "frames", "text": "texts", "connector": "connectors"}


class MiroError(Exception):
    def __init__(self, message: str, status: int = 0):
        super().__init__(message)
        self.status = status


def board_id(url_or_id: str) -> str:
    text = str(url_or_id or "").strip()
    if m := _BOARD_URL.search(text):
        return m.group(1)
    if re.fullmatch(r"[A-Za-z0-9_\-=]{6,40}", text):
        return text
    raise MiroError("that is not a Miro board link (it looks like https://miro.com/app/board/…/)")


def plain(content: str) -> str:
    """Miro keeps a sticky's words as a little HTML; this is the words."""
    text = re.sub(r"<\s*br\s*/?>|</p>\s*<p>", "\n", str(content or ""), flags=re.I)
    return html.unescape(re.sub(r"<[^>]+>", "", text)).strip()


def _html(text: str) -> str:
    return "".join(f"<p>{html.escape(line)}</p>" for line in str(text or "").split("\n")) or "<p></p>"


class MiroClient:
    def __init__(self, token: str, board: str, opener=None):
        if not token:
            raise MiroError("no Miro token: connect Miro first")
        self._token = token
        self.board = board
        self._open = opener or (lambda req, timeout: urllib.request.urlopen(req, timeout=timeout, context=_ssl_context()))

    def _call(self, method: str, path: str, body: dict | None = None) -> dict:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(f"{API}{path}", data=data, method=method,
                                     headers={"Authorization": f"Bearer {self._token}", "Accept": "application/json",
                                              **({"Content-Type": "application/json"} if data else {})})
        try:
            with self._open(req, TIMEOUT) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as exc:
            why = {401: "Miro did not accept the token", 403: "the token may not change this board (it needs boards:write)",
                   404: "no such Miro board, or the token cannot see it", 429: "Miro asked XENIO to slow down"}.get(exc.code, f"Miro answered {exc.code}")
            raise MiroError(why, exc.code) from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise MiroError(f"Miro could not be reached ({type(exc).__name__})") from None
        return json.loads(raw) if raw else {}

    @staticmethod
    def create_board(token: str, name: str, opener=None) -> dict:
        made = MiroClient(token, "", opener)._call("POST", "/boards", {"name": name[:60] or "XENIO meeting"})
        return {"id": made.get("id", ""), "url": made.get("viewLink", "")}

    def check(self) -> dict:
        got = self._call("GET", f"/boards/{self.board}")
        return {"id": got.get("id", self.board), "name": got.get("name", ""), "url": got.get("viewLink", "")}

    def body(self, item: dict, remote: dict[str, str]) -> dict:
        kind = item["type"]
        pos = {"x": item.get("x", 0) + item.get("w", 0) / 2, "y": item.get("y", 0) + item.get("h", 0) / 2}  # Miro: the centre
        if kind == "connector":
            return {"startItem": {"id": remote[item["start"]]}, "endItem": {"id": remote[item["end"]]}}
        if kind == "frame":
            return {"data": {"title": item.get("text", ""), "format": "custom", "type": "freeform"}, "position": pos,
                    "geometry": {"width": item.get("w", 400), "height": item.get("h", 400)}}
        if kind == "shape":
            return {"data": {"content": _html(item.get("text", "")), "shape": "round_rectangle"}, "position": pos,
                    "geometry": {"width": item.get("w", 200), "height": item.get("h", 100)}}
        if kind == "text":
            return {"data": {"content": _html(item.get("text", ""))}, "position": pos, "geometry": {"width": item.get("w", 160)}}
        return {"data": {"content": _html(item.get("text", "")), "shape": "square"},
                "style": {"fillColor": item.get("color") or "light_yellow"}, "position": pos, "geometry": {"width": item.get("w", 200)}}

    def create(self, item: dict, remote: dict[str, str]) -> str:
        return str(self._call("POST", f"/boards/{self.board}/{PATHS[item['type']]}", self.body(item, remote)).get("id", ""))

    def update(self, item: dict, remote_id: str, remote: dict[str, str]) -> None:
        body = self.body(item, remote)
        if item["type"] == "sticky":
            body.get("geometry", {}).pop("height", None)
        self._call("PATCH", f"/boards/{self.board}/{PATHS[item['type']]}/{remote_id}", body)

    def delete(self, remote_id: str) -> None:
        try:
            self._call("DELETE", f"/boards/{self.board}/items/{remote_id}")
        except MiroError as exc:
            if exc.status != 404:  # already gone is fine
                raise

    def items(self) -> list[dict]:
        out, cursor = [], ""
        for _ in range(40):  # 2,000 items at most
            page = self._call("GET", f"/boards/{self.board}/items?limit=50" + (f"&cursor={cursor}" if cursor else ""))
            out += page.get("data") or []
            cursor = page.get("cursor") or ""
            if not cursor:
                break
        return out


class MiroSync:
    """XENIO's board <-> one Miro board. ``links`` (local id -> {remote, sent}) is kept as a meeting item so a restart
    picks up where it was."""

    def __init__(self, board, client: MiroClient, clock=time.time):
        self.board = board
        self.client = client
        self._clock = clock
        self.stats = {"sent": 0, "pulled": 0, "failed": 0}
        self.last_error = ""
        meta = next((i for i in board.store.items(board.meeting_id, "board_link") if i["id"] == "miro-links"), None)
        self.links: dict[str, dict] = dict((meta or {}).get("links") or {})

    def _save_links(self) -> None:
        self.board.store.item(self.board.meeting_id, {"id": "miro-links", "kind": "board_link", "status": "", "links": self.links,
                                                      "evidence": []})

    def remote(self) -> dict[str, str]:
        return {k: v["remote"] for k, v in self.links.items()}

    def push(self, op: str, item: dict) -> None:
        """One change on XENIO's board, sent to Miro."""
        link = self.links.get(item["id"])
        try:
            if op == "remove" or item["status"] != "live":
                if link:
                    self.client.delete(link["remote"])
                    self.links.pop(item["id"], None)
            elif link:
                if item["type"] != "connector":
                    self.client.update(item, link["remote"], self.remote())
                link["sent"] = _seen(item)
            else:
                if item["type"] == "connector" and not (item.get("start") in self.links and item.get("end") in self.links):
                    return  # its ends are not on Miro yet
                rid = self.client.create(item, self.remote())
                if rid:
                    self.links[item["id"]] = {"remote": rid, "sent": _seen(item)}
            self.stats["sent"] += 1
            self.last_error = ""
        except MiroError as exc:
            self.stats["failed"] += 1
            self.last_error = str(exc)
            event(log, "Miro change not sent", logging.WARNING, error=str(exc))
            raise
        finally:
            self._save_links()

    def push_all(self) -> int:
        """The whole board, once (just connected): frames first, then the rest, then the lines between them."""
        order = {"frame": 0, "shape": 1, "sticky": 1, "text": 1, "connector": 2}
        done = 0
        for item in sorted(self.board.items(), key=lambda i: order.get(i["type"], 1)):
            if item["id"] not in self.links:
                self.push("add", item)
                done += 1
        return done

    def _quiet(self, op: str, item: dict) -> dict | None:
        """A change people made on the Miro board: kept here as theirs, and not sent back to where it came from."""
        keep, self.board.on_change = self.board.on_change, None
        try:
            return self.board.apply(op, item, "miro")
        finally:
            self.board.on_change = keep

    def pull(self) -> int:
        """What people changed on the Miro board (in the meeting): brought back as their edits. Returns how many."""
        try:
            remote_items = self.client.items()
        except MiroError as exc:
            self.last_error = str(exc)
            raise
        by_remote = {v["remote"]: k for k, v in self.links.items()}
        seen_remote = set()
        changed = 0
        for r in remote_items:
            rid = str(r.get("id") or "")
            seen_remote.add(rid)
            kind = {"sticky_note": "sticky", "shape": "shape", "text": "text", "frame": "frame"}.get(str(r.get("type") or ""))
            if kind is None:
                continue
            data, pos, geo = r.get("data") or {}, r.get("position") or {}, r.get("geometry") or {}
            w, h = float(geo.get("width") or 200), float(geo.get("height") or geo.get("width") or 200)
            text = data.get("title") if kind == "frame" else plain(data.get("content", ""))
            cx, cy = round(float(pos.get("x") or 0)), round(float(pos.get("y") or 0))  # Miro gives the centre; so do we
            local = by_remote.get(rid)
            if local is None:  # someone added it on the board in the meeting
                made = self._quiet("add", {"type": kind, "text": text, "x": round(cx - w / 2), "y": round(cy - h / 2), "w": round(w),
                                           "h": round(h), "color": (r.get("style") or {}).get("fillColor")})
                self.links[made["id"]] = {"remote": rid, "sent": _seen(made)}
                changed += 1
                continue
            sent = self.links[local].get("sent") or {}
            moved = abs(cx - sent.get("cx", cx)) > 2 or abs(cy - sent.get("cy", cy)) > 2
            if text != sent.get("text") or moved:
                current = self.board.get(local)
                if current is not None and current["status"] == "live":
                    # measured: Miro makes a 200-wide sticky 229 tall, so only centres are compared, and XENIO keeps its sizes
                    change = {"text": text} if text != sent.get("text") else {}
                    if moved:
                        change.update(x=round(cx - current.get("w", 200) / 2), y=round(cy - current.get("h", 200) / 2))
                    self.links[local]["sent"] = {**sent, "text": text, "cx": cx, "cy": cy}
                    self._quiet("update", {"id": local, **change})
                    changed += 1
        gone = [local for local, link in self.links.items() if link["remote"] not in seen_remote
                and (self.board.get(local) or {}).get("type") != "connector"]  # Miro lists connectors elsewhere
        if len(gone) > max(3, len(self.links) // 2):  # most of the board "gone" at once is a bad listing, not people
            event(log, "Miro listing looked wrong; nothing removed", logging.WARNING, missing=len(gone), linked=len(self.links))
            gone = []
        for local in gone:  # removed on the board in the meeting
            link = self.links[local]
            if link["remote"] not in seen_remote:
                current = self.board.get(local)
                self.links.pop(local, None)
                if current is not None and current["status"] == "live":
                    self._quiet("remove", current)
                    changed += 1
        self._save_links()
        self.stats["pulled"] += changed
        return changed


def _seen(item: dict) -> dict:
    """What was sent, as Miro will show it: the words, and the centre."""
    return {"text": item.get("text", ""), "cx": round(item.get("x", 0) + item.get("w", 200) / 2),
            "cy": round(item.get("y", 0) + item.get("h", 200) / 2)}


__all__ = ["MiroClient", "MiroSync", "MiroError", "board_id", "plain", "KEYCHAIN_ACCOUNT"]
