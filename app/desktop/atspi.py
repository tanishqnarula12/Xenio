"""What is on a Linux screen, by name: the same data that screen readers use there (AT-SPI), in the same shape as Windows' UI Automation (app/desktop/uia.py).

It needs the ``gi`` package of the system's own Python, which GNOME, Cinnamon, MATE and others install for their screen reader, so this file runs by itself with
that Python: ``/usr/bin/python3 atspi.py at 100 200``, and prints one JSON object. Where it is missing XENIO looks at the picture of the screen instead."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time

LIMIT = 4000


def _score(query: str, name: str) -> float:  # as app/desktop/common.score_name, which this Python cannot import
    q, n = (" ".join(t.lower().replace("&", " and ").split()) for t in (query, name))
    if not q or not n:
        return 0.0
    if q == n:
        return 1.0
    if n.startswith(q) or q in n.split(" ") or n in q:
        return 0.85
    if q in n:
        return 0.75
    words = [t for t in q.split() if len(t) > 1]
    return 0.6 * sum(1 for t in words if t in n) / len(words) if words else 0.0


class Reader:
    def __init__(self):
        import gi

        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi

        self.a = Atspi
        Atspi.init()
        try:
            Atspi.set_timeout(800, 2000)  # an app that does not answer holds nobody up
        except (AttributeError, TypeError):
            pass

    def has(self, el, state) -> bool:
        try:
            return el.get_state_set().contains(state)
        except Exception:  # noqa: BLE001 - it closed meanwhile
            return False

    def rect(self, el) -> list[int]:
        try:
            r = el.get_component_iface().get_extents(self.a.CoordType.SCREEN)
            return [r.x, r.y, r.x + r.width, r.y + r.height]
        except Exception:  # noqa: BLE001
            return [0, 0, 0, 0]

    def name(self, el) -> str:
        try:
            return (el.get_name() or el.get_description() or "")[:200]
        except Exception:  # noqa: BLE001
            return ""

    def describe(self, el) -> dict:
        s, box = self.a.StateType, self.rect(el)
        role = el.get_role()
        return {"name": self.name(el), "type": (el.get_role_name() or "").replace(" ", "_"), "automation_id": "", "class": "", "rect": box,
                "center": [(box[0] + box[2]) // 2, (box[1] + box[3]) // 2], "enabled": self.has(el, s.ENABLED) or self.has(el, s.SENSITIVE), "focused": self.has(el, s.FOCUSED),
                "is_password": role == self.a.Role.PASSWORD_TEXT, "pid": el.get_process_id(), "offscreen": not self.has(el, s.SHOWING), "hwnd": 0}

    def value(self, el) -> str | None:
        try:
            if el.get_text_iface() is None:
                return None
            return self.a.Text.get_text(el, 0, min(self.a.Text.get_character_count(el), LIMIT))
        except Exception:  # noqa: BLE001
            return None

    def windows(self):
        desktop = self.a.get_desktop(0)
        for i in range(desktop.get_child_count()):
            app = desktop.get_child_at_index(i)
            for j in range(app.get_child_count() if app else 0):
                window = app.get_child_at_index(j)
                if window is not None and self.has(window, self.a.StateType.SHOWING):
                    yield window

    def window(self, pid: int, title: str):
        """The window by its process and its title: AT-SPI does not know the X server's numbers."""
        mine = [w for w in self.windows() if not pid or w.get_process_id() == pid] or list(self.windows())
        return next((w for w in mine if title and self.name(w) == title), None) or next((w for w in mine if self.has(w, self.a.StateType.ACTIVE)), None) or (mine[0] if mine else None)

    def walk(self, top, most: int, seconds: float):
        queue, seen, until = [top], 0, time.monotonic() + seconds
        while queue and seen < most and time.monotonic() < until:
            el = queue.pop(0)
            seen += 1
            yield el
            try:
                queue += [c for c in (el.get_child_at_index(i) for i in range(min(el.get_child_count(), 500))) if c is not None]
            except Exception:  # noqa: BLE001
                continue

    def at(self, x: int, y: int) -> dict:
        front = sorted(self.windows(), key=lambda w: not self.has(w, self.a.StateType.ACTIVE))
        for window in front:
            box = self.rect(window)
            if not (box[0] <= x < box[2] and box[1] <= y < box[3]):
                continue
            el, names = window, []
            for _ in range(40):
                try:
                    inner = el.get_component_iface().get_accessible_at_point(x, y, self.a.CoordType.SCREEN)
                except Exception:  # noqa: BLE001
                    inner = None
                if inner is None or inner == el:
                    break
                names.insert(0, self.name(el))
                el = inner
            return {"found": True, **self.describe(el), "parents": [n for n in names if n][:3]}
        return {"found": False}

    def focused(self, with_value: bool) -> dict:
        for window in self.windows():
            if not self.has(window, self.a.StateType.ACTIVE):
                continue
            for el in self.walk(window, 3000, 3.0):
                if self.has(el, self.a.StateType.FOCUSED):
                    info = {"found": True, **self.describe(el)}
                    if with_value and not info["is_password"]:
                        info["value"] = self.value(el)
                    return info
        return {"found": False}

    def find(self, pid: int, title: str, query: str, limit: int, most: int, seconds: float) -> dict:
        top = self.window(pid, title)
        if top is None:
            return {"found": False, "elements": [], "error": "window not accessible"}
        results, seen = [], 0
        for el in self.walk(top, most, seconds):
            seen += 1
            try:
                info = self.describe(el)
            except Exception:  # noqa: BLE001
                continue
            if info["name"] and not info["offscreen"]:
                score = _score(query, info["name"]) if query else 0.5
                if score > 0:
                    results.append((score, info))
        results.sort(key=lambda si: -si[0])
        return {"found": bool(results), "scanned": seen, "complete": seen < most, "elements": [dict(i, score=round(s, 2)) for s, i in results[:limit]]}


def main(argv: list[str]) -> int:
    try:
        r = Reader()
        out = (r.at(int(argv[1]), int(argv[2])) if argv[0] == "at" else r.focused("--value" in argv) if argv[0] == "focused"
               else r.find(int(argv[1]), argv[2], argv[3], int(argv[4]), int(argv[5]), float(argv[6])) if argv[0] == "find" else {"error": f"unknown command {argv[0]!r}"})
    except ImportError:
        out = {"error": "this system's Python has no accessibility package (python3-gi and gir1.2-atspi-2.0)"}
    except Exception as exc:  # noqa: BLE001 - reported to the caller as data
        out = {"error": f"{type(exc).__name__}: {exc}"}
    sys.stdout.write(json.dumps(out, ensure_ascii=False))
    return 0


class AtspiClient:
    """As UIAClient (app/desktop/uia.py): one short process for each question, so that a crash or a hang costs one answer."""

    def __init__(self, timeout: float = 8.0, runner=subprocess.run):
        self.timeout, self._run = timeout, runner

    def _call(self, *args: str, timeout: float | None = None) -> dict:
        from app.desktop.common import UIAError

        env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "VIRTUAL_ENV"))}
        try:
            done = self._run(["/usr/bin/python3", "-I", os.path.abspath(__file__), *args], capture_output=True, timeout=timeout or self.timeout, env=env, stdin=subprocess.DEVNULL)
            data = json.loads((done.stdout or b"").decode("utf-8", "replace") or "{}")
        except subprocess.TimeoutExpired:
            raise UIAError("the accessibility lookup timed out") from None
        except (OSError, ValueError) as exc:
            raise UIAError(f"the accessibility helper failed ({type(exc).__name__})") from None
        if data.get("error"):
            raise UIAError(str(data["error"])[:200])
        return data

    def at(self, x: int, y: int) -> dict:
        return self._call("at", str(int(x)), str(int(y)))

    def focused(self, with_value: bool = False) -> dict:
        return self._call("focused", *(["--value"] if with_value else []))

    def find(self, hwnd: int, query: str, limit: int = 8, max_nodes: int = 2500, budget: float = 4.0) -> dict:
        from app.desktop import linux

        window = next((w for w in linux.list_windows() if w.hwnd == hwnd), None)
        return self._call("find", str(window.pid if window else 0), window.title if window else "", query or "", str(limit), str(max_nodes), str(budget), timeout=budget + 6)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
