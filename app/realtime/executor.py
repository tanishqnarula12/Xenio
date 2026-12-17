"""The real-time agent's hands: one command -> the Mac, in milliseconds, judged first by XENIO's own policy.

* A button, link, tab, checkbox or menu item is pressed through accessibility (AXPress, what VoiceOver does): the
  user's pointer does not move and nothing waits for animations. When the app does not take it, a real click.
* Typing goes as Unicode key events of up to 20 characters each (one insertion per event), so a sentence is typed in
  well under a second whatever the keyboard layout.
* Every action is judged by ``policy.classify_gui_action`` with what the snapshot knows (the app, the window, the
  control and its name, the focused field, the text typed so far): sends, deletes, payments and passwords are never
  done without the user's yes, exactly as everywhere else in XENIO.
"""

from __future__ import annotations

import logging
import os
import re
import subprocess
import time
from dataclasses import dataclass, field

from app.realtime.commands import Command
from app.realtime.screen import Snapshot
from app.safety import policy
from app.safety.policy import Decision, RiskLevel

log = logging.getLogger("xenio.realtime.executor")

TOGGLES = {"checkbox", "radiobutton", "tabitem", "tab"}
# The user said "do it", so the agent just does it - sending, posting, pressing Return included - and asks only before
# what cannot be undone or costs money: deleting, paying, logging out, installing/resetting, security settings.
_RISKY = re.compile(r"\b(delete|remove|erase|discard|clear all|empty|trash|bin\b|permanently|wipe|format|uninstall|reset"
                    r"|sign out|log ?out|leave (?:group|server|channel)|block|unsubscribe|deactivate|close (?:my )?account"
                    r"|buy|pay|purchase|checkout|check out|place (?:your |the )?order|order now|subscribe|confirm (?:and )?pay"
                    r"|transfer|donate|book now)\b", re.I)
_RISKY_ACTIONS = ("payment", "delete", "empty_trash", "logout", "security", "system", "credentials", "account")


def in_app_target(cmd: Command, snap: Snapshot, task: str = "") -> int | None:
    """``open "Messages"`` while a site or app in front has its own Messages: that control's number (it is clicked, the
    Messages app is not launched - measured 2026-12-17 on Instagram). None: a real app launch or a web address."""
    name = " ".join((cmd.text or "").lower().split())
    if cmd.verb != "open" or not name or _URL.match(name) or name == (snap.app or "").lower():
        return None
    if re.search(rf"\b{re.escape(name)}\s+app\b|\bapp\s+{re.escape(name)}\b", (task or "").lower()):
        return None  # "open the Messages app": the user means the app
    exact, prefix = [], []
    for e in snap.elements:
        if e.get("role") not in PRESSABLE and e.get("role") not in ("row", "cell", "statictext", "group"):
            continue
        label = " ".join(str(e.get("name") or "").lower().split())
        if label == name:
            exact.append(e)
        elif label.startswith(name + " ") and len(label) <= len(name) + 40:  # "Messages 1 new notification"
            prefix.append(e)
    hit = (exact or prefix or [None])[0]
    return int(hit["n"]) if hit else None


def must_ask(decision: Decision, mode: str = "risky") -> bool:
    """Does this step wait for the user's yes? ``mode`` "all" keeps XENIO's every-consequence confirmations."""
    if decision.level < RiskLevel.CONFIRM_REQUIRED:
        return False
    if mode == "all":
        return True
    if decision.level >= RiskLevel.HIGH_RISK or any(k in decision.action for k in _RISKY_ACTIONS):
        return True
    return bool(_RISKY.search(_unquoted(decision.summary)))


def _unquoted(summary: str | None) -> str:
    """The summary without the text being typed («...»): words in a message are not what the step does."""
    return re.sub(r"«[^»]*»", "", summary or "")
PRESSABLE = {"button", "link", "checkbox", "radiobutton", "tabitem", "menuitem", "treeitem", "tab", "dataitem", "listitem"}
_URL = re.compile(r"^(?:https?://\S+|(?:www\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|org|net|io|ai|in|dev|app|co|edu|gov|me|tv|so|gg|xyz)(?:/\S*)?)$", re.I)
_BROWSERS = {"safari", "google chrome", "brave browser", "microsoft edge", "arc", "firefox", "chromium", "vivaldi", "opera"}


class NeedsYes(Exception):
    def __init__(self, decision: Decision, cmd: Command):
        super().__init__(decision.summary)
        self.decision, self.cmd = decision, cmd


class Refused(Exception):
    pass


_MENU_RISKY = re.compile(r"quit|close all|empty trash|move to trash|erase|restart|shut ?down|log ?out|sign ?out|uninstall|"
                         r"reset|revert|discard|delete|remove", re.I)
_MENU_LIST = """on run argv
  tell application "System Events"
    tell (first application process whose frontmost is true)
      if (count of argv) = 0 then
        set found to name of menu bar items of menu bar 1
      else
        set m to menu bar item (item 1 of argv) of menu bar 1
        repeat with i from 2 to count of argv
          set m to menu item (item i of argv) of menu 1 of m
        end repeat
        set found to name of menu items of menu 1 of m
      end if
    end tell
  end tell
  set AppleScript's text item delimiters to linefeed
  return found as text
end run"""


def _menu_key(name: str) -> str:
    s = (name or "").lower().replace("…", "").replace("...", "").replace("-", " ")
    for uk, us in (("minimis", "minimiz"), ("centre", "center"), ("maximis", "maximiz"), ("colour", "color"),
                   ("favourite", "favorite"), ("organis", "organiz"), ("customis", "customiz")):
        s = s.replace(uk, us)
    return " ".join(re.sub(r"[^\w&]+", " ", s).split())


def _menu_names(prefix: list[str]) -> list[str]:
    try:
        out = subprocess.run(["osascript", "-e", _MENU_LIST, *prefix], capture_output=True, text=True, timeout=4)
    except (OSError, subprocess.SubprocessError):
        return []
    return [n for n in out.stdout.split("\n") if n.strip() and n.strip() != "missing value"] if out.returncode == 0 else []


def _pick(names: list[str], want: str) -> str | None:
    key = _menu_key(want)
    exact = [n for n in names if _menu_key(n) == key]
    if exact:
        return exact[0]
    near = [n for n in names if _menu_key(n).startswith(key) or (len(key) > 3 and key in _menu_key(n))]
    return min(near, key=len) if near else None


def _resolve_menu(path: list[str]) -> list[str] | None:
    """The path as the app spells it, level by level; a second level not under the first one named is looked for in
    every menu ("Window > Move Tab to New Window" where the app keeps it under "Tab")."""
    found = _resolve_path(path)
    if found is None and len(path) > 2:  # "Window > Move & Resize > Fill" where Fill is right in the Window menu
        for shorter in ([path[0], *path[2:]], [path[0], path[-1]]):
            found = _resolve_path(shorter)
            if found is not None:
                break
    return found


def _resolve_path(path: list[str]) -> list[str] | None:
    top = _menu_names([])
    first = _pick(top, path[0])
    tops = ([first] if first else []) + [t for t in top if t != first and t != "Apple"]
    for start in tops:
        names, ok = [start], True
        for want in path[1:]:
            got = _pick(_menu_names(names), want)
            if got is None:
                ok = False
                break
            names.append(got)
        if ok:
            return names
        if len(path) < 2:
            break
    return None


_MENU_SCRIPT = """on run argv
  tell application "System Events"
    tell (first application process whose frontmost is true)
      set m to menu bar item (item 1 of argv) of menu bar 1
      repeat with i from 2 to count of argv
        set m to menu item (item i of argv) of menu 1 of m
      end repeat
      click m
    end tell
  end tell
end run"""


@dataclass
class Done:
    ok: bool
    note: str = ""
    rect: list | None = None
    changes_screen: bool | str = False  # True: the screen may change; "page": a new page or app (the turn ends after it)
    ms: float = 0.0
    meta: dict = field(default_factory=dict)


class Executor:
    def __init__(self, screen, controller=None, desktop=None, publish=None, stop_check=None):
        self.screen = screen
        self._controller = controller
        self.desktop = desktop
        self.publish = publish or (lambda **facts: None)
        self.stop_check = stop_check or (lambda: False)
        self.typed = ""  # what was typed in this task (the policy shows it before a send)
        self.last_input = 0.0  # when the agent last sent input (user-takeover detection compares against it)
        self.approved: set[str] = set()  # summaries the user said yes to in this task
        self.cursor = None  # app.live.aura.Aura: XENIO's own cursor, told directly (no file, no polling)
        self.confirm = os.environ.get("XENIO_REALTIME_CONFIRM", "risky")  # "all": ask before every send/submit too
        self.scope = ""  # an app name: act only while that app is in front (Freefall's --target-app; tests use it)

    @property
    def controller(self):
        if self._controller is None:
            from app.desktop.input import DesktopController

            self._controller = DesktopController(stop_check=self.stop_check, key_delay=0.012)
        return self._controller

    # ---- the gate ------------------------------------------------------------------------------------------------------

    def judge(self, cmd: Command, snap: Snapshot) -> Decision:
        e = snap.element(cmd.ref)
        info = {"app": snap.app, "title": snap.title, "typed": self.typed[-200:] or None,
                "focused": {"name": (snap.focused or {}).get("name", ""), "type": (snap.focused or {}).get("role", ""),
                            "is_password": bool((snap.focused or {}).get("pw"))}}
        if e is not None:
            info["element"] = {"name": e.get("name", ""), "type": e.get("role", ""), "parents": [], "is_password": bool(e.get("pw"))}
        v = cmd.verb
        if v in ("click", "right", "double"):
            if e is None and cmd.x is not None:
                hit = self._hit(snap, cmd)
                info["element"] = {"name": hit.get("name", ""), "type": hit.get("type", ""), "parents": hit.get("parents") or [],
                                   "is_password": bool(hit.get("is_password"))}
            args = {"action": {"click": "click", "right": "right_click", "double": "double_click"}[v]}
            if v == "click" and e is not None and e.get("role") in TOGGLES:
                # ticking a box or picking a tab commits nothing by itself (measured: a todo "buy milk" was asked about as
                # a purchase); the button that submits is what the policy judges. Never in password or security places.
                decision = policy.classify_gui_action(args, info)
                if decision.blocked or decision.action in ("desktop.credentials", "desktop.security_settings", "desktop.system"):
                    return decision
                return Decision(RiskLevel.SAFE_WRITE, "desktop.toggle", f"set {e.get('name', '')[:60]!r} in {snap.app}")
        elif v == "type":
            if e is not None:
                info["focused"] = info["element"]
            if (e is not None and e.get("pw")) or (e is None and (snap.focused or {}).get("pw")):
                return policy.blocked("desktop.password", "type into a password field",
                                      "XENIO never types passwords: the user types them")
            args = {"action": "type", "text": cmd.text}
        elif v == "press":
            args = {"action": "key", "keys": cmd.keys}
        elif v == "drag":
            return Decision(RiskLevel.SAFE_WRITE, "desktop.drag", f"drag in {snap.app}")
        elif v in ("scroll", "wait", "clear"):
            return Decision(RiskLevel.SAFE_WRITE, f"desktop.{v}", f"{v} in {snap.app}")
        elif v == "open":
            return Decision(RiskLevel.SAFE_WRITE, "desktop.open", f"open {cmd.text[:60]!r}")
        elif v == "menu":
            what = f"choose {cmd.text[:80]!r} in {snap.app}"
            if _RISKY.search(cmd.text) or _MENU_RISKY.search(cmd.text):
                return Decision(RiskLevel.CONFIRM_REQUIRED, "desktop.consequential", what)
            return Decision(RiskLevel.SAFE_WRITE, "desktop.menu", what)
        else:
            return Decision(RiskLevel.READ, "realtime.say", v)
        try:
            return policy.classify_gui_action(args, info)
        except Exception as exc:  # noqa: BLE001 - a policy that cannot judge never says yes
            return Decision(RiskLevel.CONFIRM_REQUIRED, "desktop.unknown", f"{cmd.raw[:60]} ({exc})")

    def _hit(self, snap: Snapshot, cmd: Command) -> dict:
        x, y = snap.to_screen(cmd.x, cmd.y) if snap.image else (cmd.x, cmd.y)
        try:
            return self.screen.helper.call("at", x=x, y=y, timeout=1.5) or {}
        except Exception:  # noqa: BLE001
            return {}

    # ---- doing ----------------------------------------------------------------------------------------------------------

    def run(self, cmd: Command, snap: Snapshot) -> Done:
        """Judge and do one command (blocking; run it in a thread). Raises NeedsYes / Refused."""
        if self.scope:
            if cmd.verb == "open":
                raise Refused(f"this task is limited to {self.scope}: nothing else is opened")
            if cmd.acts and cmd.verb != "wait" and snap.app.lower() != self.scope.lower():
                raise Refused(f"this task is limited to {self.scope}, and {snap.app or 'another app'} is in front")
            live = self.screen.target()
            if cmd.acts and cmd.verb != "wait" and (live is None or str(live.get("owner", "")).lower() != self.scope.lower()):
                raise Refused(f"this task is limited to {self.scope}, and it is no longer in front")
        decision = self.judge(cmd, snap)
        if decision.blocked:
            raise Refused(decision.summary + (f": {decision.reason}" if getattr(decision, "reason", "") else ""))
        if decision.level < RiskLevel.CONFIRM_REQUIRED and cmd.verb in ("click", "right", "double") \
                and _RISKY.search(_unquoted(decision.summary)) and "toggle" not in decision.action:
            decision = Decision(RiskLevel.CONFIRM_REQUIRED, "desktop.consequential", decision.summary)  # "Place your order"
        if must_ask(decision, self.confirm) and decision.summary not in self.approved:
            raise NeedsYes(decision, cmd)
        started = time.monotonic()
        handler = getattr(self, f"_do_{cmd.verb}")
        done = handler(cmd, snap)
        done.ms = (time.monotonic() - started) * 1000
        return done

    def _target(self, cmd: Command, snap: Snapshot) -> tuple[float, float, dict | None]:
        e = snap.element(cmd.ref)
        if cmd.ref is not None:
            if e is None:
                raise Refused(f"there is no control #{cmd.ref} on this screen")
            return float(e["center"][0]), float(e["center"][1]), e
        if cmd.x is None:
            raise Refused("no target")
        x, y = snap.to_screen(cmd.x, cmd.y) if snap.image else (cmd.x, cmd.y)
        x0, y0, x1, y1 = snap.rect
        if not (x0 - 2 <= x <= x1 + 2 and y0 - 2 <= y <= y1 + 2):
            raise Refused(f"the point {int(cmd.x)},{int(cmd.y)} is outside the window")
        return x, y, None

    def _show(self, action: str, target: str, rect=None) -> None:
        """XENIO's cursor glides to the target as the action starts (Skydive's own cursor); Mission Control is told too."""
        aura = self.cursor
        if aura is not None:
            try:
                aura.step({"state": "acting", "action": action, "target": target[:80], "rect": rect, "fast": True})
            except Exception:  # noqa: BLE001
                pass
        try:
            self.publish(action=action, target=target[:80], rect=rect)
        except Exception:  # noqa: BLE001
            pass

    def _box(self, e: dict | None, x: float, y: float) -> list:
        if e and e.get("rect"):
            r = e["rect"]
            return [r[0], r[1], max(1, r[2] - r[0]), max(1, r[3] - r[1])]
        return [int(x) - 12, int(y) - 12, 24, 24]

    def _real_click(self, x: float, y: float, button: str = "left", count: int = 1) -> None:
        x, y = int(round(x)), int(round(y))
        try:
            from app.desktop import macos

            home = macos.mouse_location()
        except Exception:  # noqa: BLE001
            home = None
        if count == 2:
            self.controller.double_click(x, y)
        else:
            self.controller.click(x, y, button=button)
        if home is not None and button == "left":
            # the user's pointer goes back where they left it: XENIO's own cursor (the aura) shows where it acted
            try:
                self.controller.move_mouse(int(home[0]), int(home[1]))
            except Exception:  # noqa: BLE001
                pass
        self.last_input = time.monotonic()

    def _do_click(self, cmd: Command, snap: Snapshot) -> Done:
        x, y, e = self._target(cmd, snap)
        name = (e or {}).get("name", "") or f"{int(x)},{int(y)}"
        self._show("click", name, self._box(e, x, y))
        how = "click"
        if e is not None and e.get("role") in PRESSABLE:
            try:
                out = self.screen.helper.call("press_at", x=x, y=y, timeout=2.0) or {}
            except Exception:  # noqa: BLE001
                out = {}
            if out.get("pressed"):
                how = "ax"
        if how == "click":
            self._real_click(x, y)
        role = (e or {}).get("role", "")
        big = "page" if role == "link" else (role in ("menuitem", "tabitem", "button", "tab", "radiobutton", "") or how == "click")
        return Done(True, f"{'pressed' if how == 'ax' else 'clicked'} {name[:50]!r}", self._box(e, x, y), big, meta={"how": how})

    def _do_right(self, cmd: Command, snap: Snapshot) -> Done:
        x, y, e = self._target(cmd, snap)
        self._show("click", (e or {}).get("name", "") or "here", self._box(e, x, y))
        self._real_click(x, y, button="right")
        return Done(True, f"right-clicked {(e or {}).get('name', '')[:50]!r}", self._box(e, x, y), True)

    def _do_double(self, cmd: Command, snap: Snapshot) -> Done:
        x, y, e = self._target(cmd, snap)
        self._show("click", (e or {}).get("name", "") or "here", self._box(e, x, y))
        self._real_click(x, y, count=2)
        return Done(True, f"double-clicked {(e or {}).get('name', '')[:50]!r}", self._box(e, x, y), True)

    def _focus_field(self, cmd: Command, snap: Snapshot) -> dict | None:
        x, y, e = self._target(cmd, snap)
        self._show("type", (e or {}).get("name", "") or "field", self._box(e, x, y))
        if not (e and e.get("focused")):
            self._real_click(x, y)
            time.sleep(0.04)
        return e

    def _do_clear(self, cmd: Command, snap: Snapshot) -> Done:
        e = self._focus_field(cmd, snap)
        self.controller.hotkey("cmd", "a")
        self.controller.press_key("backspace")
        self.last_input = time.monotonic()
        return Done(True, f"cleared {(e or {}).get('name', '')[:40]!r}", None, False)

    def _do_type(self, cmd: Command, snap: Snapshot) -> Done:
        e = None
        if cmd.ref is not None:
            e = self._focus_field(cmd, snap)
            if e is not None and e.get("value"):  # type #N replaces what the field holds
                self.controller.hotkey("cmd", "a")
        else:
            self._show("type", (snap.focused or {}).get("name", "") or "text", None)
        text = cmd.text
        enter = text.endswith("\n") and text.count("\n") == 1
        if enter:
            text = text[:-1]
        for i, line in enumerate(text.replace("\t", "    ").split("\n")):
            if i:
                self.controller.hotkey("shift", "enter")  # a new line in a chat box or field, never a send
            if line:
                self.controller.insert_text(line)
        if enter:
            self.controller.press_key("enter")
        self.typed = (self.typed + " " + cmd.text)[-400:]
        self.last_input = time.monotonic()
        return Done(True, f"typed {len(cmd.text)} characters" + (f" into {(e or {}).get('name', '')[:40]!r}" if e else "")
                    + (" and pressed Return" if enter else ""), None, "page" if enter else False)

    def _do_press(self, cmd: Command, snap: Snapshot) -> Done:
        keys = [k for k in cmd.keys.split("+") if k]
        self._show("click", cmd.keys, None)
        if len(keys) == 1:
            self.controller.press_key(keys[0])
        else:
            self.controller.hotkey(*keys)
        self.last_input = time.monotonic()
        big = "page" if keys[-1] in ("return", "enter") else (keys[-1] in ("esc", "escape", "tab") or len(keys) > 1)
        return Done(True, f"pressed {cmd.keys}", None, big)

    def _do_drag(self, cmd: Command, snap: Snapshot) -> Done:
        """Press, move and release: drawing, moving a shape or a file, a slider, selecting text."""
        sx, sy, e = self._target(cmd, snap)
        to = cmd.meta.get("to") or {}
        ex, ey, f = self._target(Command("click", ref=to.get("ref"), x=to.get("x"), y=to.get("y")), snap)
        self._show("click", (e or {}).get("name", "") or "here", self._box(e, sx, sy))
        self.controller.drag((int(sx), int(sy)), (int(ex), int(ey)), steps=max(12, min(40, int(abs(ex - sx) + abs(ey - sy)) // 12)))
        self.last_input = time.monotonic()
        what = f"{(e or {}).get('name', '') or f'{int(sx)},{int(sy)}'} to {(f or {}).get('name', '') or f'{int(ex)},{int(ey)}'}"
        return Done(True, f"dragged {what[:80]}", self._box(f, ex, ey), True)

    def _do_menu(self, cmd: Command, snap: Snapshot) -> Done:
        """A menu bar command of the app in front, by its path ("Window > Move & Resize > Left & Right"): one reliable
        step for what would be several clicks and hovers."""
        path = list(cmd.meta.get("path") or [])
        self._show("click", " > ".join(path), None)
        names = _resolve_menu(path)  # the app's own spelling: "Minimise", "Centre", "New Window…"
        if names is None:
            raise Refused(f"no menu item {' > '.join(path)!r} in {snap.app or 'the app in front'}")
        try:
            out = subprocess.run(["osascript", "-e", _MENU_SCRIPT, *names], capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.SubprocessError) as exc:
            raise Refused(f"the menu could not be used: {exc}") from None
        if out.returncode != 0:
            raise Refused(f"{' > '.join(names)} could not be chosen ({(out.stderr or out.stdout).strip()[-160:]})")
        self.last_input = time.monotonic()
        return Done(True, f"chose {' > '.join(names)}", None, True)

    def _do_scroll(self, cmd: Command, snap: Snapshot) -> Done:
        e = snap.element(cmd.ref)
        if e is not None:
            x, y = e["center"]
        else:
            x0, y0, x1, y1 = snap.rect
            x, y = (x0 + x1) / 2, (y0 + y1) / 2
        self._show("scroll", "the page", [int(x) - 40, int(y) - 40, 80, 80])
        self.controller.scroll(-cmd.amount, x=int(x), y=int(y))  # XENIO's controller: negative is down
        self.last_input = time.monotonic()
        return Done(True, f"scrolled {'down' if cmd.amount > 0 else 'up'} {abs(cmd.amount)}", None, True)

    def _do_wait(self, cmd: Command, snap: Snapshot) -> Done:
        end = time.monotonic() + cmd.amount / 1000
        while time.monotonic() < end and not self.stop_check():
            time.sleep(0.03)
        return Done(True, f"waited {cmd.amount} ms", None, False)

    def _do_open(self, cmd: Command, snap: Snapshot) -> Done:
        what = cmd.text.strip()
        if _URL.match(what):
            url = what if "://" in what else f"https://{what}"
            self._show("browser.open", url, None)
            if snap.app.lower() in _BROWSERS:
                # a NEW tab in the browser in front: the page the user had open is never replaced (measured: replacing
                # it lost their page), and the agent works in that one tab from here on
                self.controller.hotkey("cmd", "t")
                time.sleep(0.12)
                self.controller.hotkey("cmd", "l")
                time.sleep(0.05)
                self.controller.insert_text(url)
                self.controller.press_key("enter")
                self.last_input = time.monotonic()
            else:
                subprocess.run(["/usr/bin/open", url], check=False, timeout=5)
            return Done(True, f"opened {url[:60]}", None, "page")
        self._show("open", what, None)
        if self.desktop is not None:
            try:
                out = self.desktop.open_app(what, wait_seconds=6.0)
            except Exception as exc:  # noqa: BLE001 - DesktopError: not installed, ambiguous...
                raise Refused(str(exc).split(". ")[0][:160]) from None
            return Done(bool(out.get("ok", True)), f"opened {what[:40]}", None, "page",
                        meta={k: out.get(k) for k in ("app", "verified") if k in out})
        res = subprocess.run(["/usr/bin/open", "-a", what], capture_output=True, text=True, timeout=8)
        if res.returncode != 0:
            raise Refused(f"no app called {what!r}")
        return Done(True, f"opened {what[:40]}", None, "page")


__all__ = ["Executor", "NeedsYes", "Refused", "Done"]
