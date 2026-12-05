"""Phase 6: the meeting room's command console. What you type to XENIO during (or after) a meeting.

Plain commands are understood here, without a model: instant and free.
  * Capture: pause, resume, stop.
  * Questions answered from what XENIO already holds: what was decided, what is still open, what the tasks are, what is
    being discussed.
  * Writing your own items: "task: ...", "add this as a task for me", "note: ...", "rename to ...".
  * The team: cancel, pause or resume a job; approve or reject a proposal.
Anything else is work for the team (app/meetings/team.py), in your own words.

Answers are private: they appear in your meeting chat only, never in the meeting itself. A command that is not clear
(two jobs running, "cancel" which one?) asks instead of guessing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

HELP = ("Commands: pause · resume · stop · what did we decide? · what's still open? · what are the tasks? · "
        "what are we discussing? · task: … · add this as a task for me · note: … · board: … · create a mind map · rename to … · cancel / pause / resume "
        "the job · approve / reject · be quiet for 10 minutes · proactive mode / silent mode · watch for … · "
        "or ask the team anything in your own words.")

_LEAD = re.compile(r"^\s*(hey\s+)?(x(e|ee|i)n(i|e|y)?o+|zenio)\b[\s,:.!-]*", re.I)


@dataclass
class Command:
    kind: str                 # capture | answer | task | note | rename | job | approval | help | team
    action: str = ""
    text: str = ""
    target: str = ""          # a job or proposal id, when named
    extra: dict = field(default_factory=dict)


def parse(raw: str) -> Command:
    text = _LEAD.sub("", " ".join(str(raw or "").split())).strip()
    low = text.lower().rstrip("?.! ")
    if not low or low in ("help", "/", "/help", "commands", "what can you do"):
        return Command("help")
    if re.fullmatch(r"/?(pause|pause (listening|capture|capturing|recording)|stop listening for now)", low):
        return Command("capture", "pause")
    if re.fullmatch(r"/?(resume|resume (listening|capture|capturing|recording)|continue listening|start listening again)", low):
        return Command("capture", "resume")
    if re.fullmatch(r"/?(stop|stop (the )?(meeting|session|capture|capturing|recording)|end (the )?(meeting|session))", low):
        return Command("capture", "stop")
    if m := re.fullmatch(r"(?:be |stay |go )?(?:quiet|silent|shush|hush)(?: for (\d+) ?(?:min|mins|minutes?))?(?: please)?", low):
        return Command("settings", "quiet", extra={"minutes": int(m.group(1) or 15)})
    if re.fullmatch(r"(you can (talk|speak) (again|now)|not quiet|unquiet|stop being quiet|end quiet)", low):
        return Command("settings", "unquiet")
    if re.fullmatch(r"(go |switch to |turn on )?proactive( mode)?( on)?|be proactive", low):
        return Command("settings", "proactive")
    if re.fullmatch(r"(go |switch to |turn on )?silent mode|(turn )?proactive( mode)? off|stop being proactive", low):
        return Command("settings", "silent")
    if m := re.match(r"^(?:watch for|tell me (?:when|if)|alert me (?:when|if)|let me know (?:when|if))\s+[\"“]?([^\"”]+?)[\"”]?(?:\s+(?:is|gets|are) (?:mentioned|said|brought up))?$", text, re.I):
        return Command("settings", "watch", text=m.group(1).strip())
    if re.search(r"\b(what|which)\b.*\b(decid|decision)", low) or low in ("/decisions", "decisions"):
        return Command("answer", "decisions")
    if re.search(r"\b(what|which|any)\b.*\b(question|unresolved|open|unanswered|pending)", low) or low in ("/questions", "questions"):
        return Command("answer", "questions")
    if re.search(r"^(what|which|who)\b.*\b(tasks?|action items?|to-?dos?|who does what)\b", low) or low in ("/tasks", "tasks"):
        return Command("answer", "tasks")
    if re.search(r"\bwhat\b.*\b(discuss|talking about|topic)", low) or low in ("/topic", "topic"):
        return Command("answer", "topic")
    if m := re.match(r"^(?:/task|task|todo|to-?do|remind me to|add (?:a )?task(?: for me)?)\s*[:\-]?\s*(.+)$", text, re.I):
        return Command("task", text=m.group(1).strip())
    if re.fullmatch(r"(add|make|mark) (this|that|it) (as )?(a )?(task|to-?do|action item)( for me)?", low):
        return Command("task", text="", extra={"from_last_line": True})
    if m := re.match(r"^(?:/board|board|sticky|on the board|put on the board)\s*[:\-]\s*(.+)$", text, re.I):
        return Command("sticky", text=m.group(1).strip())
    if m := re.match(r"^(?:/note|note|add (?:a )?note)\s*[:\-]?\s*(.+)$", text, re.I):
        return Command("note", text=m.group(1).strip())
    if m := re.match(r"^(?:/rename|rename(?: (?:this|the meeting))?(?: to)?|title)\s*[:\-]?\s*(.+)$", text, re.I):
        return Command("rename", text=m.group(1).strip().strip('"'))
    if m := re.fullmatch(r"(cancel|stop|pause|hold|resume|continue|retry)\s+(?:the\s+)?(?:(last|current)\s+)?(job|agent|research|task job|work)?\s*(job-[0-9a-f]+)?", low):
        verb = {"stop": "cancel", "hold": "pause", "continue": "resume", "retry": "resume"}.get(m.group(1), m.group(1))
        if m.group(3) or m.group(4) or m.group(2):
            return Command("job", verb, target=m.group(4) or "")
    if m := re.fullmatch(r"(approve|yes,? add it|add it|accept|reject|decline|no,? don'?t add it)\s*(approval-[0-9a-f]+)?", low):
        return Command("approval", "yes" if m.group(1).startswith(("approve", "yes", "add", "accept")) else "no", target=m.group(2) or "")
    return Command("team", text=text)


def answer(kind: str, items: list[dict]) -> str:
    """From what XENIO already holds (checked against the lines), with no model: what was asked, or that there is none."""
    if kind == "decisions":
        rows = [i for i in items if i["kind"] == "decision" and i["status"] != "rejected"]
        return _list("Decided so far", [f"{i.get('text')} ({i['status']})" for i in rows], "Nothing has been decided yet.")
    if kind == "questions":
        rows = [i for i in items if i["kind"] == "question" and i["status"] == "open"]
        return _list("Still open", [i.get("text") or "" for i in rows], "No question is open.")
    if kind == "tasks":
        rows = [i for i in items if i["kind"] == "action" and i.get("status") != "dropped"]
        return _list("Tasks", [f"{i.get('task')} · {i.get('owner') or 'unassigned'}{' · ' + i['deadline'] if i.get('deadline') else ''}"
                               f"{' · done' if i.get('status') == 'done' else ''}" for i in rows], "No task has come up yet.")
    if kind == "topic":
        now = [i for i in items if i["kind"] == "topic" and i["status"] == "current"]
        return f"Now discussing: {now[-1].get('title')}" if now else "No topic is clear yet."
    return ""


def _list(title: str, rows: list[str], none: str) -> str:
    rows = [r for r in rows if r.strip()]
    return f"{title}:\n" + "\n".join(f"• {r}" for r in rows) if rows else none


__all__ = ["Command", "parse", "answer", "HELP"]
