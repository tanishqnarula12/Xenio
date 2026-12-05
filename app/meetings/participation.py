"""Phase 8: how XENIO takes part in a meeting. Your voice commands, Silent or Proactive, and your rules for interrupting.

**Voice commands.** During a meeting your microphone is transcribed with the meeting. A line of YOURS that starts with
"Xenio, ..." is a private command to XENIO, done like a typed one (app/meetings/console.py), and kept out of the meeting's
notes. Only your own microphone can command XENIO: the meeting's sound ("Others") never can, whatever is said in it. The
name in the middle of a sentence ("I asked Xenio yesterday") is conversation, not a command. Just "Xenio" with nothing
after it asks you what you want, and your next words (within a few seconds) are the command. "Tell everyone ..." is
answered privately: XENIO does not speak into the meeting.

**Silent** (the default): XENIO captures, understands, keeps the room and the board up to date, does the work you ask
for, and answers you privately. It never raises anything by itself.

**Proactive**: XENIO may raise, privately (Mission Control, the orb, and your own ears only if you turned private voice
on): open questions left unanswered, tasks nobody owns, decisions that may not agree, what an earlier meeting said about
this, deadlines coming up, research that is ready, going off the agenda, risks, and anything you asked it to watch for.
These are checked by rules over what XENIO already holds, so they cost nothing; each is raised once, never more often
than the level you chose, and never in a quiet period.

Nothing is ever said into the meeting: there is no public voice on this Mac, and no model decides to speak.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path

DEFAULTS = {
    "mode": "silent",               # silent | proactive
    "level": "medium",              # low | medium | high: how often at most
    "notify": "important",          # off | important | all: what pops up (everything is still in the chat)
    "private_voice": False,         # say it in your ears: only with headphones (on speakers the call would hear it)
    "public_voice": False,          # into the meeting: not supported on this Mac, never on
    "wake": "voice",                # voice ("Xenio, ...") | typed (only the console)
    "quiet_until": 0.0,
    "kinds": {"questions": True, "owners": True, "contradictions": True, "context": True, "deadlines": True,
              "research": True, "agenda": True, "risks": True, "watch": True},
    "watch": [],                    # words to tell you about when they are said
    "agenda": [],
}
LEVEL_GAP = {"low": 600.0, "medium": 180.0, "high": 60.0}  # seconds between two things raised
IMPORTANT = ("questions", "contradictions", "deadlines", "risks", "watch")
LOW_ONLY = IMPORTANT  # at "low", only these
QUESTION_AGE = 180.0
OWNER_AGE = 90.0
AGENDA_DRIFT = 300.0
FOLLOW_UP_WINDOW = 10.0

def wake_pattern(name: str = "Xenio") -> re.Pattern:
    """The name at the start of a line, as speech recognition writes it. For XENIO: Xenio, Zenio, Xenia, Zenia
    (measured Whisper spellings, as in app/voice/speech_text.strip_wake_words), Xeenio, Zinio."""
    lead = r"^\s*(?:(?:hey|hi|ok|okay|hello)[\s,]+)?"
    if name.strip().lower() in ("xenio", ""):
        core = r"(?:x|z)(?:e|ee|i)n(?:i|e|y)?(?:o+|a)"
    else:
        n = name.strip().lower()
        core = (r"[xz]" if n[0] in "xz" else re.escape(n[0])) + re.escape(n[1:-1]) + r"\w?"
    return re.compile(lead + core + r"\b[\s,:;.!?-]*", re.I)


_WAKE = wake_pattern()
_PUBLIC = re.compile(r"^(tell|say (it )?to|announce (to|it to)|share (it )?with|read (it )?(out )?to) (everyone|all|the (team|room|group|call|meeting))\b[\s,:]*", re.I)
_STOP = frozenset("the a an and or of to in on for with is are was were be it this that we you i they he she our your their "
                  "will can should would could let lets let's do does did have has had not no yes so but if then there here at by "
                  "from as about what who when how which".split())


def words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", str(text or "").lower()) if len(w) > 2 and w not in _STOP}


class Settings:
    """Per meeting, on top of your defaults (``meeting_defaults.json``): kept as the meeting's "participation" item."""

    def __init__(self, store, data_dir: Path):
        self.store = store
        self.path = Path(data_dir) / "meeting_defaults.json"

    def defaults(self) -> dict:
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = {}
        return _valid({**DEFAULTS, **saved, "kinds": {**DEFAULTS["kinds"], **(saved.get("kinds") or {})}})

    def get(self, meeting_id: str) -> dict:
        found = next((i for i in self.store.items(meeting_id, "settings") if i["id"] == "participation"), None)
        base = self.defaults()
        if found is None:
            return base
        mine = {k: found[k] for k in DEFAULTS if k in found}
        return _valid({**base, **mine, "kinds": {**base["kinds"], **(mine.get("kinds") or {})}})

    def set(self, meeting_id: str, changes: dict, as_default: bool = False) -> dict:
        current = self.get(meeting_id)
        now = _valid({**current, **{k: v for k, v in changes.items() if k in DEFAULTS},
                      "kinds": {**current["kinds"], **(changes.get("kinds") or {})}}, current)
        self.store.item(meeting_id, {"id": "participation", "kind": "settings", "status": now["mode"], **now, "evidence": []})
        if as_default:
            keep = {k: v for k, v in now.items() if k not in ("quiet_until", "agenda")}
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(keep, indent=1), encoding="utf-8")
            tmp.replace(self.path)
        return now


def _valid(s: dict, fallback: dict | None = None) -> dict:
    """Only real values; a wrong one keeps what was there (or the default), never a guess."""
    s, keep = dict(s), fallback or DEFAULTS
    s["mode"] = s.get("mode") if s.get("mode") in ("silent", "proactive") else keep["mode"]
    s["level"] = s.get("level") if s.get("level") in LEVEL_GAP else keep["level"]
    s["notify"] = s.get("notify") if s.get("notify") in ("off", "important", "all") else keep["notify"]
    s["wake"] = s.get("wake") if s.get("wake") in ("voice", "typed") else keep["wake"]
    s["private_voice"] = s.get("private_voice") is True
    s["public_voice"] = False  # not supported: XENIO has no way to speak into a meeting, and is never given one silently
    try:
        s["quiet_until"] = float(s.get("quiet_until") or 0)
    except (TypeError, ValueError):
        s["quiet_until"] = 0.0
    s["kinds"] = {k: bool((s.get("kinds") or {}).get(k, True)) for k in DEFAULTS["kinds"]}
    s["watch"] = [" ".join(str(w).split())[:40] for w in (s.get("watch") or []) if str(w).strip()][:20]
    s["agenda"] = [" ".join(str(w).split())[:120] for w in (s.get("agenda") or []) if str(w).strip()][:20]
    return s


# ---- your voice ----------------------------------------------------------------------------------------------------------


class VoiceCommands:
    """Which of your own transcribed lines are commands to XENIO. ``clock`` for the follow-up window."""

    def __init__(self, clock=time.monotonic, name: str = "Xenio"):
        self._clock = clock
        self._wake = wake_pattern(name)
        self._waiting_until = 0.0

    def hear(self, line: dict, wake: str = "voice") -> dict | None:
        """``{"command": ..., "public": bool}`` for a command, ``{"ask": True}`` for "Xenio" alone, None for conversation."""
        if wake != "voice" or line.get("source") != "mic" or not line.get("final"):
            return None  # only your own microphone, only a finished line, only when voice commands are on
        text = " ".join(str(line.get("text") or "").split())
        if self._clock() < self._waiting_until:  # you said "Xenio" a moment ago: this is what you want
            self._waiting_until = 0.0
            rest = self._wake.sub("", text).strip()
            return self._command(rest) if rest else None
        m = self._wake.match(text)
        if not m:
            return None
        rest = text[m.end():].strip()
        if not re.search(r"\w{2,}", rest) or rest.lower().strip(" ,.!?") in ("um", "uh", "hmm", "so", "okay", "ok"):
            self._waiting_until = self._clock() + FOLLOW_UP_WINDOW
            return {"ask": True}
        return self._command(rest)

    @staticmethod
    def _command(rest: str) -> dict:
        public = _PUBLIC.match(rest)
        return {"command": rest[public.end():].strip() if public else rest, "public": bool(public)}


# ---- proactive ---------------------------------------------------------------------------------------------------------


class Proactive:
    """Rules over what XENIO holds, raised as nudges. ``past(meeting_id)`` gives other meetings' items (for context);
    ``raise_(nudge, notify)`` keeps and tells one."""

    def __init__(self, meeting_id: str, store, settings: Settings, raise_, past=None, clock=time.time):
        self.meeting_id = meeting_id
        self.store = store
        self.settings = settings
        self._raise = raise_
        self._past = past
        self._clock = clock
        self._last_raised = 0.0
        self._said: set[str] = {n["about"] for n in store.items(meeting_id, "nudge") if n.get("about")}
        self._topic_since: tuple[str, float] = ("", 0.0)
        self._history: list[dict] | None = None

    def _ok(self, kind: str, s: dict) -> bool:
        if s["mode"] != "proactive" or not s["kinds"].get(kind, True) or self._clock() < s["quiet_until"]:
            return False
        return not (s["level"] == "low" and kind not in LOW_ONLY)

    def _nudge(self, kind: str, about: str, text: str, evidence: list[str], s: dict) -> bool:
        if about in self._said or not self._ok(kind, s):
            return False
        self._said.add(about)
        notify = s["notify"] == "all" or (s["notify"] == "important" and kind in IMPORTANT)
        self._raise({"id": "nudge-" + hashlib.sha1(about.encode()).hexdigest()[:12], "kind": "nudge", "status": "new", "type": kind, "about": about,
                     "text": text[:400], "evidence": evidence[:6]}, notify)
        return True

    def line(self, line: dict) -> None:
        """A final line: the words you asked XENIO to watch for."""
        s = self.settings.get(self.meeting_id)
        heard = str(line.get("text") or "").lower()
        for w in s["watch"]:
            if re.search(rf"\b{re.escape(w.lower())}\b", heard):
                self._nudge("watch", f"watch:{w.lower()}:{line['id']}", f"“{w}” was said: {line.get('speaker')}: {line.get('text')}",
                            [line["id"]], s)

    def check(self) -> int:
        """Everything else, from the meeting's items now. Returns how many were raised."""
        s = self.settings.get(self.meeting_id)
        if s["mode"] != "proactive":
            return 0
        now, raised = self._clock(), 0
        if now - self._last_raised < LEVEL_GAP[s["level"]]:
            return 0  # not more often than the level you chose
        items = self.store.items(self.meeting_id)
        live = [i for i in items if i.get("status") not in ("dropped", "removed")]
        order = [  # the most important first; one per check unless the level is high
self._contradictions, self._deadlines, self._risks, self._questions, self._owners, self._research,
                 self._agenda, self._context]
        for rule in order:
            if rule(live, s, now):
                raised += 1
                if s["level"] != "high":
                    break
        if raised:
            self._last_raised = now
        return raised

    def _contradictions(self, items, s, now) -> bool:
        decisions = [i for i in items if i["kind"] == "decision" and i["status"] != "rejected"]
        for n, a in enumerate(decisions):
            for b in decisions[n + 1:]:
                wa, wb = words(a.get("text")), words(b.get("text"))
                if not wa or not wb or len(wa & wb) / len(wa | wb) < 0.4:
                    continue
                na, nb = set(re.findall(r"\d+", a.get("text", ""))), set(re.findall(r"\d+", b.get("text", "")))
                neg = bool(re.search(r"\b(not|no|never|don'?t|won'?t)\b", a.get("text", ""), re.I)) != \
                    bool(re.search(r"\b(not|no|never|don'?t|won'?t)\b", b.get("text", ""), re.I))
                if (na and nb and na != nb) or neg or (wa ^ wb and len(wa ^ wb) <= 3 and a["status"] == b["status"] == "confirmed"):
                    if self._nudge("contradictions", f"contra:{min(a['id'], b['id'])}:{max(a['id'], b['id'])}",
                                   f"These decisions may not agree: “{a.get('text')}” and “{b.get('text')}”. Which one stands?",
                                   a["evidence"][:2] + b["evidence"][:2], s):
                        return True
        return False

    def _deadlines(self, items, s, now) -> bool:
        soon = re.compile(r"\b(today|tonight|tomorrow|eod|end of (the )?day|this (afternoon|evening|week)|in \d+ (hours?|days?)|"
                          r"monday|tuesday|wednesday|thursday|friday|saturday|sunday|asap|urgent)\b", re.I)
        for i in items:
            if i["kind"] == "action" and i.get("status") != "done" and i.get("deadline") and soon.search(i["deadline"]):
                if self._nudge("deadlines", f"due:{i['id']}", f"Due soon: {i.get('task')} ({i['deadline']}) · {i.get('owner') or 'nobody owns it yet'}",
                               i["evidence"], s):
                    return True
        return False

    def _risks(self, items, s, now) -> bool:
        for i in items:
            if i["kind"] == "note" and (i.get("section") == "risk" or i.get("status") == "risk"):
                if self._nudge("risks", f"risk:{i['id']}", f"Risk raised: {i.get('text')}", i["evidence"], s):
                    return True
        return False

    def _questions(self, items, s, now) -> bool:
        for i in items:
            if i["kind"] == "question" and i["status"] == "open" and now - float(i.get("created") or now) >= QUESTION_AGE:
                if self._nudge("questions", f"open:{i['id']}", f"Still unanswered: {i.get('text')}", i["evidence"], s):
                    return True
        return False

    def _owners(self, items, s, now) -> bool:
        for i in items:
            if i["kind"] == "action" and not i.get("owner") and i.get("status") != "done" and now - float(i.get("created") or now) >= OWNER_AGE:
                if self._nudge("owners", f"owner:{i['id']}", f"Nobody owns this yet: {i.get('task')}. Ask who takes it?", i["evidence"], s):
                    return True
        return False

    def _research(self, items, s, now) -> bool:
        for i in items:
            if i["kind"] == "job" and i.get("specialist") == "research" and i["status"] == "done":
                title = (i.get("result") or {}).get("title") or i.get("ask")
                if self._nudge("research", f"research:{i['id']}", f"Research ready: {title}", i["evidence"], s):
                    return True
        return False

    def _agenda(self, items, s, now) -> bool:
        if not s["agenda"]:
            return False
        topic = next((i for i in reversed(items) if i["kind"] == "topic" and i["status"] == "current"), None)
        if topic is None:
            return False
        if self._topic_since[0] != topic["id"]:
            self._topic_since = (topic["id"], now)
            return False
        on = any(words(topic.get("title")) & words(a) for a in s["agenda"])
        if not on and now - self._topic_since[1] >= AGENDA_DRIFT:
            return self._nudge("agenda", f"agenda:{topic['id']}", f"Off the agenda for {int((now - self._topic_since[1]) // 60)} min: "
                               f"now on “{topic.get('title')}”. Still to cover: {', '.join(s['agenda'][:3])}", topic["evidence"], s)
        return False

    def _context(self, items, s, now) -> bool:
        topic = next((i for i in reversed(items) if i["kind"] == "topic" and i["status"] == "current"), None)
        if topic is None or self._past is None:
            return False
        if self._history is None:
            self._history = self._past(self.meeting_id)
        want = words(topic.get("title"))
        best, score = None, 0
        for p in self._history:
            overlap = len(want & words(p.get("text") or p.get("task") or p.get("title")))
            if overlap > score and p["kind"] in ("decision", "action", "question"):
                best, score = p, overlap
        if best is not None and score >= 2:
            what = {"decision": "decided", "action": "had a task", "question": "left open"}[best["kind"]]
            return self._nudge("context", f"context:{topic['id']}:{best['id']}",
                               f"Last time ({best.get('meeting_title', 'an earlier meeting')}) you {what}: {best.get('text') or best.get('task')}",
                               topic["evidence"], s)
        return False


__all__ = ["Settings", "VoiceCommands", "Proactive", "DEFAULTS", "words"]
