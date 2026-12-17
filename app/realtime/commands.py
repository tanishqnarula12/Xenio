"""The real-time agent's command language: one command per line, run the moment the line is complete.

Modelled on Freefall (github.com/walidboulanouar/freefall, MIT): the planner writes short lines instead of JSON, so the
first action can start before the rest of the plan exists, and a half-written plan is still useful.

    click #N            press the control numbered N in the element table (right / double: "right #N", "double #N")
    click X Y           a point in the screenshot (only when the turn came with a screenshot)
    type #N "text"      focus field N and type into it  (type "text": into whatever has the keyboard)
    clear #N            empty field N
    press KEYS          one key chord: press cmd+l, press return, press cmd+shift+t
    scroll DY [#N]      DY > 0 scrolls down by about DY lines (over control N, else the window)
    open "App or URL"   bring an app to the front (opening it), or open a web address
    wait MS             at most 5000
    say "text"          a short line for the user (spoken in voice mode)
    ask "question"      stop and ask the user (something only they can decide)
    done "summary"      the whole task is finished
    handoff "why"       this is not a screen job (research, files, code...): XENIO's main agent takes it

Anything else on a line is ignored (models add prose); an unknown verb is reported, never guessed.
"""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass, field

MAX_TYPE = 2000
MAX_WAIT_MS = 5000
MAX_SCROLL = 40

VERBS = ("click", "right", "double", "type", "clear", "press", "scroll", "open", "menu", "drag", "wait", "say", "ask", "done", "handoff")
ACTS = {"click", "right", "double", "type", "clear", "press", "scroll", "open", "menu", "drag", "wait"}
ENDS = {"done", "ask", "handoff"}
_KEY = re.compile(r"^(?:(?:cmd|command|ctrl|control|alt|option|opt|shift|fn)\+)*"
                  r"(?:return|enter|tab|esc|escape|space|delete|backspace|forwarddelete|up|down|left|right|pageup|pagedown"
                  r"|home|end|f\d{1,2}|[a-z0-9]|[=\-\[\];',./`\\])$", re.I)


class CommandError(ValueError):
    pass


@dataclass
class Command:
    verb: str
    ref: int | None = None  # #N in the element table
    x: float | None = None
    y: float | None = None
    text: str = ""
    keys: str = ""
    amount: int = 0
    raw: str = ""
    meta: dict = field(default_factory=dict)

    @property
    def acts(self) -> bool:
        return self.verb in ACTS

    @property
    def ends(self) -> bool:
        return self.verb in ENDS

    def __str__(self) -> str:
        return self.raw or self.verb


def _ref(token: str) -> int | None:
    m = re.fullmatch(r"#?(\d{1,4})", token.strip())
    return int(m.group(1)) if m else None


def _split(rest: str) -> list[str]:
    try:
        return shlex.split(rest, posix=True)
    except ValueError:  # an unclosed quote: the model stopped mid-string, or typed an apostrophe
        rest = rest.strip()
        if rest.startswith('"') and not rest.endswith('"'):
            rest += '"'
        try:
            return shlex.split(rest.replace("'", "’"), posix=True)
        except ValueError:
            return rest.split()


def _quoted(rest: str) -> str:
    """The text of a quoted argument, keeping apostrophes and escapes the way the model meant them."""
    rest = rest.strip()
    if len(rest) >= 2 and rest[0] == '"' and rest.endswith('"'):
        body = rest[1:-1]
    elif rest.startswith('"'):
        body = rest[1:]
    else:
        body = rest
    return body.replace('\\"', '"').replace("\\n", "\n").replace("\\t", "\t")


def parse(line: str) -> Command | None:
    """One line -> a Command, None for a line that is not a command (prose, a code fence, an empty line).
    Raises CommandError for a command with bad arguments."""
    raw = line.strip().strip("`").strip()
    raw = re.sub(r"^(?:[-*•]\s+|\d{1,2}[.)]\s+)", "", raw)  # list markers some models add
    if not raw:
        return None
    m = re.match(r"([A-Za-z_]+)\b\s*(.*)$", raw)
    if not m:
        return None
    verb, rest = m.group(1).lower(), m.group(2).strip()
    verb = {"tap": "click", "rightclick": "right", "right_click": "right", "doubleclick": "double", "double_click": "double",
            "key": "press", "hotkey": "press", "goto": "open", "launch": "open", "finish": "done", "complete": "done",
            "reply": "say", "answer": "say", "drag_and_drop": "drag", "draganddrop": "drag", "move_mouse_drag": "drag"}.get(verb, verb)
    if verb == "click" and rest.lower().startswith(("right ", "double ")):
        verb, rest = rest.split(None, 1)[0].lower(), rest.split(None, 1)[1] if " " in rest else ""
    if verb not in VERBS:
        return None
    cmd = Command(verb, raw=raw)
    if verb in ("click", "right", "double"):
        parts = rest.replace(",", " ").split()
        if parts and _ref(parts[0]) is not None and parts[0].startswith("#"):
            cmd.ref = _ref(parts[0])
            named = _quoted(rest.split(None, 1)[1]) if len(rest.split(None, 1)) > 1 else ""
            if named and named != rest:
                cmd.meta["name"] = named.strip()
        elif len(parts) >= 2:
            try:
                cmd.x, cmd.y = float(parts[0]), float(parts[1])
            except ValueError:
                raise CommandError(f"{verb} needs #N or X Y: {raw!r}") from None
        elif parts and _ref(parts[0]) is not None:
            cmd.ref = _ref(parts[0])
        else:
            raise CommandError(f"{verb} needs #N or X Y: {raw!r}")
    elif verb == "type":
        m2 = re.match(r"#(\d{1,4})\s+(.*)$", rest, re.S)
        if m2:
            cmd.ref, rest = int(m2.group(1)), m2.group(2)
        cmd.text = _quoted(rest)
        if not cmd.text:
            raise CommandError("type needs text")
        if len(cmd.text) > MAX_TYPE:
            raise CommandError("text too long")
    elif verb == "clear":
        cmd.ref = _ref(rest.split()[0]) if rest.split() else None
        if cmd.ref is None:
            raise CommandError("clear needs #N")
    elif verb == "press":
        keys = rest.strip().strip('"').lower().replace(" + ", "+").replace(" ", "")
        if not keys or not _KEY.match(keys):
            raise CommandError(f"unknown key chord {rest!r}")
        cmd.keys = keys
    elif verb == "scroll":
        parts = rest.split()
        word = {"down": 5, "up": -5}
        try:
            if parts and parts[0].lower() in word:
                cmd.amount = word[parts[0].lower()] * (int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 1)
            else:
                cmd.amount = int(float(parts[0])) if parts else 5
        except ValueError:
            raise CommandError(f"scroll needs a number: {raw!r}") from None
        cmd.amount = max(-MAX_SCROLL, min(MAX_SCROLL, cmd.amount))
        refs = [_ref(p) for p in parts if p.startswith("#")]
        cmd.ref = refs[0] if refs else None
    elif verb == "open":
        cmd.text = _quoted(rest).strip()
        if not cmd.text:
            raise CommandError("open needs a name or address")
    elif verb == "drag":
        point = r"(#\d{1,4}|-?\d+(?:\.\d+)?[ ,]+-?\d+(?:\.\d+)?)"
        m3 = re.match(point + r"\s+(?:to\s+|->\s+)?" + point + r"\s*$", rest.strip(), re.I)
        if not m3:
            raise CommandError("drag needs FROM TO: drag #3 to #7, or drag 100 200 to 300 400")

        def at(token: str) -> dict:
            if token.startswith("#"):
                return {"ref": int(token[1:])}
            a, b = re.split(r"[ ,]+", token.strip())
            return {"x": float(a), "y": float(b)}

        start, end = at(m3.group(1)), at(m3.group(2))
        cmd.ref, cmd.x, cmd.y = start.get("ref"), start.get("x"), start.get("y")
        cmd.meta["to"] = end
    elif verb == "menu":
        cmd.text = _quoted(rest).strip()
        parts = [p.strip() for p in re.split(r"\s*(?:>|→|->)\s*", cmd.text) if p.strip()]
        if len(parts) < 2:
            raise CommandError('menu needs "Menu > Item" (e.g. "Window > Move & Resize > Left & Right")')
        cmd.meta["path"] = parts
    elif verb == "wait":
        try:
            cmd.amount = max(0, min(MAX_WAIT_MS, int(float(rest.split()[0])))) if rest else 300
        except ValueError:
            cmd.amount = 300
    else:  # say / ask / done / handoff
        cmd.text = _quoted(rest)[:600]
    return cmd


class LineSplitter:
    """Feed streamed text; get each complete line once (Freefall: a command runs as soon as its line ends)."""

    def __init__(self) -> None:
        self._buf = ""
        self._fence = False

    def feed(self, piece: str) -> list[str]:
        self._buf += piece
        out = []
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            if line.strip().startswith("```"):
                self._fence = not self._fence
                continue
            out.append(line)
        return out

    def flush(self) -> list[str]:
        rest, self._buf = self._buf, ""
        return [rest] if rest.strip() and not rest.strip().startswith("```") else []


__all__ = ["Command", "CommandError", "LineSplitter", "parse", "ACTS", "ENDS"]
