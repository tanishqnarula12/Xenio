"""One call about everything: what you missed, what waits for your word and the news, one after the other. You answer each and XENIO does it, then it goes on to
the next. The order and the list are those of the page (app/mail/digest.py). Nothing is sent, booked or ticked off because you said nothing."""

from __future__ import annotations

import re
import secrets
from datetime import date, datetime, timedelta

from app.cloud import habits
from app.cloud.dayplan import DayPlan
from app.cloud.evening import Evening, order, wants
from app.cloud.week import Week
from app.cloud.phone import AHEAD, ASKED_FOR, EVENING, HEARD, INTERVIEW, OFFER, PRACTICE, ROUND, bare, spoken_soon
from app.integrations.base import IntegrationError
from app.mail import aloud, rules, say
from app.mail.digest import needs as digest_needs
from app.reminders import parse_when

HELLO = f"Hi {aloud.YOU}, it's XENIO."
STAYS = 1800.0  # seconds without a word between you two, and it is not the same round any more
NEWS_FOR, NEWS, AT_ONCE = 12 * 3600, 4, 4  # how old news may be, how many are said, and how much is told in one go
LATER = 15  # minutes, when you do not say how many
AFTER_A_CALL = 1800.0  # seconds after which what you say is not about the evening call any more
ASKS = ("letter", "date_in", "seen", "practise", "heard", "wake", "plan", "goal", "habit", "went")
OURS = ("wake", "plan", "goal", "habit", "went")  # not things that wait for you: they belong to the end of the evening call
HANG_UP = "Shall I hang up, sir?"
_REMINDER = (AHEAD, ASKED_FOR, "rem-")
_COVERS = (ROUND, EVENING, "mail-waits")  # notes that only say how much there is
_NEWS = re.compile(r"L\w+|mail(?:-(?!waits)\w+)?|outreach|sheet|date-.+")
_CALL_BACK = re.compile(r"\W*(?:(?:no|not now|ok(?:ay)?|please|sorry|sir|i(?:['’]| a)m (?:a (?:bit|little) )?busy(?: right)?(?: now)?|i(?:['’]| a)m (?:driving|in a meeting|in (?:a )?class|outside)|can you|could you|just|xenio|bro)\W+)*"
                        r"(?:call|ring)(?: me)?(?:(?P<back> back| again)\b)?(?:\W+(?P<when>(?:in|after|at|tomorrow|tonight) ?[\w :.]{0,24}|later|then))?(?:\W+(?:please|bro|xenio|okay|ok))*\W*", re.IGNORECASE)
_BUSY = re.compile(r"\W*(?:(?:no|sorry|not now|xenio|bro)\W+)*i(?:['’]| a)m (?:(?:a (?:bit|little) )?busy|driving|in a meeting|in (?:a )?class)(?: right)?(?: now)?(?:\W+(?:later|bro|xenio|sorry))*\W*", re.IGNORECASE)
_CALL_ME = re.compile(r"\W*(?:(?:hey|ok(?:ay)?|please|xenio|can you|could you|just|bro)\W+)*(?:call|ring|phone) me(?: up)?(?: back)?(?: now)?(?:\W+(?:and|to|then) (?:tell|go|say|talk|run|discuss|explain)\b(?!.*\b(?:at|in|on|tomorrow|when) )[^?]{0,70})?(?:\W+(?:please|now|bro|xenio))*\W*", re.IGNORECASE)
_ALL = re.compile(r"\W*(?:(?:hey|ok(?:ay)?|please|xenio|so|and|can you|bro|let(?:['’]?s| us))\W+)*(?:(?:go|run) through (?:everything|all(?: of (?:it|them|that))?|them(?: all)?|it all)(?: with me)?|(?:tell me|say) (?:everything|all of it)|what (?:all )?(?:needs|is waiting for|waits for) (?:me|my (?:yes|attention|word|approval))"
                  r"|(?:is there )?(?:what|anything) else(?: is there| needs me| do you have| for me| that needs me)*|what did i miss|what is there(?: for me)?|what (?:do you have|have you got)(?: for me)?)(?:\W+(?:now|today|please|bro|xenio))*\W*", re.IGNORECASE)
_SKIP = re.compile(r"\W*(?:(?:ok(?:ay)?|no|please|then|and|just|xenio|bro)\W+)*(?:next(?: one| thing| please)?|skip(?: it| that| this)?|later|not now|not yet|go on|continue|carry on|move on|aage|agla)(?:\W+(?:one|please|then|bro|xenio|now))*\W*", re.IGNORECASE)
_IN = re.compile(r"\W*(?:(?:yes|yeah|ok(?:ay)?|sure|please|haan?)\W+)*(?:put|add|keep|save) (?:it|that|this)(?: (?:in|there|to|on|my|the|calendar))*(?:\W+(?:please|bro|xenio))*\W*", re.IGNORECASE)
_OUT = re.compile(r"\W*(?:(?:no|please)\W+)*(?:leave (?:it|that) out|(?:do not|don['’]?t) (?:put|add) (?:it|that)(?: (?:in|there|to|on|my|the|calendar))*)(?:\W+(?:please|bro|xenio))*\W*", re.IGNORECASE)
_DONE = re.compile(r"\W*(?:(?:yes|yeah|yep|ok(?:ay)?|haan?|ji|all)\W+)*(?:i(?:['’]ve| have)? (?:already )?(?:did|done|sent|finished|submitted|filled)(?: (?:it|that|this|them))?|(?:it(?:['’]s| is)|that(?:['’]s| is)) (?:already )?done|(?:already )?done|ho gaya|kar diya)(?:\W+(?:already|yesterday|today|bro|xenio|that|it))*\W*", re.IGNORECASE)
_NOT_YET = re.compile(r"\W*(?:(?:no|nahi+n?)\W+)*(?:not (?:yet|done)(?: yet)?|i (?:have not|haven['’]?t|did not|didn['’]?t)(?: (?:yet|done|do) ?(?:it|that)?(?: yet)?)?|i(?:['’]ll| will) do (?:it|that)(?: (?:later|today|tomorrow|soon))?|abhi nahi+n?)(?:\W+(?:bro|xenio))*\W*", re.IGNORECASE)


# ---- a letter, on the phone ----

def hang_up() -> dict:
    return {"id": f"H{secrets.token_hex(6)}", "text": HANG_UP, "yes": "Hang up", "hang": True, "title": ""}


def send_it(letter: dict) -> dict:
    """The question whose "yes" is the press on Send."""
    return {"id": f"S{letter['id']}", "text": f"Send it to {letter['to_address']}?", "yes": "Send it", "letter": letter["id"], "title": letter["to_address"]}


def about(letter: dict) -> dict | None:
    """What your "yes" means for this letter: send it, or let it go by itself. Nothing while there is a gap in it."""
    if rules.gaps(letter["body"]):
        return None
    if letter["state"] == "holding":
        return {"id": f"G{letter['id']}", "text": f"Let my answer to {letter['to_address']} go?", "yes": "Let it go", "goes": letter["id"], "title": letter["to_address"]}
    return send_it(letter)


def read_out(letter: dict) -> str:
    if gap := rules.gaps(letter["body"]):
        return f"My answer is written, and I only need one thing from you: {gap}. What should I write?"
    words = " ".join(str(letter["body"]).split())
    return f"Here is what I would write to {letter['to_address'].split('@')[0].replace('.', ' ')}: “{words}” Shall I send it?" if len(words) <= 700 else f"It is written, and a long one. It begins: “{aloud.short(words, 300)}” The rest is in the app. Shall I send it?"


def means(asked: dict, text: str) -> bool | None:
    """Your own ways to say yes or no to a date or to something you had to do. None: it is neither."""
    if asked.get("put"):
        return True if _IN.fullmatch(text) else False if _OUT.fullmatch(text) else None
    if asked.get("seen"):
        return True if _DONE.fullmatch(text) else False if _NOT_YET.fullmatch(text) else None
    return None


class Agenda:
    """The part of Talk (app/cloud/talk.py) that goes through things with you on the phone."""

    ring_round = staticmethod(lambda: False)  # rings you about everything, now; False when no phone can ring

    evening: Evening
    plan: DayPlan
    week: Week

    def _begin(self) -> None:
        self._round: dict | None = None  # {"at", "left": what comes, "now": what you were asked about, "n": the message that began it}

    def catch_up(self, missed: list[dict]) -> dict:
        """You picked up a call about everything, or called back. ``missed``: the notes of calls that you did not take."""
        digest = self.room.state()["digest"]
        with self._change:
            if (r := self._round) and r["n"] == self.last() and self.clock() - r["at"] < 60:  # picked up twice, on a weak line
                return self.state()
            self._interrupt()
            turn = self._turn_of_ours()
            r = self._new_round(digest, missed)
            kept = self.store.get("talk", [])
            if r["evening"] and not (kept and self._in().get("kind") == "evening" and self.clock() - kept[-1]["at"] < AFTER_A_CALL):
                self._new(kind="evening")  # each evening's call stands apart in your list of chats; called back at once, it goes on
            said = self._opening(turn, r)
            self._round = r if r["now"] or r["left"] else None
            self._answer(turn, said)
            r["n"] = self.last()
        return self.state()

    def preview(self, missed: list[dict]) -> str:
        """What ``catch_up`` would say first. It changes nothing: its sound is made before the phone rings."""
        return self._opening(self._turn_of_ours(), self._new_round(self.room.state()["digest"], missed), dry=True)

    def _new_round(self, digest: dict, missed: list[dict], evening: bool = False) -> dict:
        r = {"at": self.clock(), "left": self._items(digest, missed), "now": None, "n": 0, "evening": evening or any(x.get("tag") == EVENING and datetime.fromtimestamp(x["at"], self.room.now().tzinfo).date() == self.room.now().date() for x in missed)}
        if r["evening"]:  # what goes on tomorrow and what went on today is told in one go, and the news is part of it
            r["left"] = [i for i in r["left"] if i["do"] != "news" and i.get("kind") != "date"] + self._plan_items(True) + ([wake] if (wake := self.evening.wake()) else [])
            if self.plan.asks_back():  # first of all, so that tomorrow takes along what is really open
                r["left"].insert(0, {"do": "went", "id": f"went{self.plan.today().isoformat()}", "title": "Your day"})
        return r

    def _turn_of_ours(self):
        turn = type(self).TURN()
        turn.call = True
        return turn

    def _opening(self, turn, r: dict, dry: bool = False, hello: str = HELLO) -> str:
        n, yours = len(r["left"]), sum(i["do"] in ASKS for i in r["left"])
        if r["evening"]:
            n = sum(i["do"] not in OURS for i in r["left"])
            still = f"{'One thing' if n == 1 else f'{n} things'} still wait{'s' if n == 1 else ''} for you." if n else "Nothing waits for you tonight."
            said = " ".join(x for x in (hello and self.evening.hello(), *self.evening.lines(asks=any(i["do"] == "went" for i in r["left"])), still, self._next(turn, r, first=True, dry=dry)) if x)
            if not dry:
                self.evening.told()
            if turn.ends:
                turn.ask = hang_up()
                said += f" {HANG_UP}"
            return said
        if not n:
            return f"{hello} Nothing waits for you right now. What can I do for you?".strip()
        much = "There is one thing" if n == 1 else f"I have {n} things for you" + (f", and {yours} of them need{'s' if yours == 1 else ''} your word" if 0 < yours < n else "")
        said = f"{hello} {much}. {self._next(turn, r, first=True, dry=dry)}".strip()
        if turn.ends:
            turn.ask = hang_up()
            said += f" {HANG_UP}"
        return said

    # ---- what there is ----

    def _items(self, digest: dict, missed: list[dict]) -> list[dict]:
        listed = digest["needs"] if digest["n"] <= len(digest["needs"]) else digest_needs(self.room, self.room.outreach.state())
        needs = [{**x, **{k: _names(x[k]) for k in ("title", "text", "said")}} for x in listed]
        first, told = [], set()
        for note in sorted(missed, key=lambda x: x["n"]):
            tag = str(note.get("tag") or "")
            told.add(note["n"])
            if tag in _COVERS:
                continue
            found = next((x for x in needs if tag and tag in (x.get("id"), x.get("letter"), f"mail-{x.get('mail')}", f"date-{x.get('thread')}")), None)
            if found:
                needs.remove(found)
                first.append(found)
            elif (letter := self.store.letter(tag) if tag else None) and letter["state"] == "holding":
                first.append({"do": "letter", "id": tag, "title": self._whom(letter)})
            elif tag.startswith((OFFER, PRACTICE)):
                key = tag.removeprefix(OFFER).removeprefix(PRACTICE)
                if (x := self.room.prep.one(key)) and self.room.prep.shown(x)["can_practise"] and not x["off"] and not any(y["id"] == key for y in first if y["do"] == "practise"):
                    first.append({"do": "practise", "id": key, "title": f"{x['what']} with {x['who']}", "when": self.room.prep.shown(x)["when"]})
            elif tag.startswith(HEARD) and self.heard is not None and self.heard.one(tag.removeprefix(HEARD)):
                continue  # it is among your chats, when it still matters
            elif not any(x.get("tag") == tag for x in first):
                first.append({"do": "", "tag": tag, "note": note, "missed": True})
        for x in needs:
            if x.get("do") not in ASKS or x.get("kind") in ("asked", "failed"):  # a campaign's letters and those that did not go: on their page
                x["do"] = ""
        chats = [{"do": "heard" if c["reply"] else "", "id": c["id"], "said": say.full(c["say"]) + (" Tell me what to say when you want to answer." if c["asks"] and c["can"] and not c["reply"] else ""), "title": f"{c['who']} on {c['app']}"}
                 for c in (self.heard.open()[:5] if self.heard is not None else [])]
        items = [*first, *chats, *needs]
        news = self._news(items, told)
        return [*items, *([{"do": "news", "notes": news}] if news else [])]

    def _news(self, items: list[dict], told: set[int]) -> list[dict]:
        heard, since = {*told, *self.store.get("picked", [])}, self.store.get("news_n", 0)
        known = {t for x in items for t in (x.get("id"), x.get("letter"), f"mail-{x.get('mail')}", f"date-{x.get('thread')}") if t}
        out: dict[str, dict] = {}
        for note in self.store.get("notes", []):
            tag = str(note.get("tag") or "")
            if note["n"] <= since or note["n"] in heard or tag in known or not _NEWS.fullmatch(tag) or self.clock() - note["at"] > NEWS_FOR:
                continue
            key = note["title"] if tag in ("mail", "outreach", "sheet") else tag
            out.pop(key, None)  # the newest about the same thing is enough
            out[key] = note
        return [{**x, "line": line} for x in out.values() if (line := self._line_of(x))]

    def _line_of(self, note: dict) -> str:
        """A note, as somebody tells it later."""
        title, body, tag = str(note.get("title") or ""), bare(note.get("body")), str(note.get("tag") or "")
        if letter := self.store.letter(tag) if tag else None:
            who = self._whom(letter)
            if letter["state"] == "sent":
                return f"I answered {who}." if letter["kind"] == "reply" else f"I wrote to {who}."
            return f"I answer {who} {spoken_soon(self.room, letter)}." if letter["state"] == "holding" else ""
        return aloud.short(f"{say.full(aloud.said(_names(title)))} {say.full(body)}".strip(), 200)

    def _whom(self, letter: dict) -> str:
        wrote = self.store.one("mail", letter["mail"] or "") or {}
        return next((p["company"] for p in self.room.outreach.people() if p["id"] == letter["prospect"]), "") or rules.name_of(wrote.get("sender") or "") or letter["to_address"]

    def _missed(self, note: dict) -> str:
        title, body, tag, now = str(note["title"]), str(note["body"]), str(note.get("tag") or ""), self.clock()
        if tag.startswith(_REMINDER):
            rid = next(tag.removeprefix(p) for p in sorted(_REMINDER, key=len, reverse=True) if tag.startswith(p))
            due = next((r["at"] for r in self.watch.reminders() if r["id"] == rid), 0)
            if due and now < due < now + 3600:
                return f"In {_minutes(due - now)}: {say.full(body)}"
            return f"You missed a reminder: {say.full(body)}"
        if tag == "calendar" or tag.startswith(INTERVIEW):
            what, _, left = title.rpartition(" in ")
            if what and (m := re.fullmatch(r"(\d+) min", left)):
                begins = note["at"] + int(m[1]) * 60
                return f"{what} begins in {_minutes(begins - now)}." if begins > now else f"{what} began {say.when(begins, False, self.room.now())}."
        return self._line_of(note)

    # ---- one after the other ----

    def _next(self, turn, r: dict, first: bool = False, dry: bool = False) -> str:
        """Goes on until something needs your word. ``turn``: what is asked goes into it; ``turn.ends`` when nothing is left."""
        out: list[str] = []
        while r["left"]:
            item = r["left"].pop(0)
            text, ask, letter = self._present(item, dry)
            if not text:  # it was settled meanwhile
                continue
            if item["do"] in ASKS:
                r["now"], turn.ask, turn.letter = item, ask, letter
                more = any(i["do"] not in OURS for i in r["left"])
                lead = "" if item["do"] in OURS or first and not more and not out else "First, " if first and not out else "And the last one: " if not more else "Next, "
                return " ".join([*out, lead + (text[0].lower() + text[1:] if lead and text.startswith("For ") else text)])
            out.append(text)
            if len(out) >= AT_ONCE and r["left"]:
                r["now"] = None
                turn.ask = {"id": f"M{secrets.token_hex(6)}", "text": "Shall I go on?", "yes": "Go on", "more": True, "title": ""}
                return " ".join([*out, "Shall I go on?"])
        r["now"], turn.ends = None, True
        return " ".join([*out, *([] if first and len(out) < 2 else ["That was everything for today. Sleep well." if r["evening"] and self.room.now().hour >= 20 else "That was everything."])])

    def _present(self, item: dict, dry: bool) -> tuple[str, dict | None, str]:
        do = item["do"]
        if do == "news":
            if not dry:
                self.store.put("news_n", max([self.store.get("news_n", 0), *(x["n"] for x in item["notes"])]))
            lines, more = [x["line"] for x in item["notes"][-NEWS:]], max(0, len(item["notes"]) - NEWS)
            return f"The news: {' '.join(lines)}" + (f" And {more} more, in the app." if more else ""), None, ""
        if do == "" and item.get("missed"):
            return self._missed(item["note"]), None, ""
        if do in ASKS and not self._open(item):
            return "", None, ""
        if do == "letter":
            letter = self.store.letter(item["id"])
            wrote = self.store.one("mail", letter["mail"] or "") or {}
            busy = f"But {letter['why']}." if "not free" in (letter["why"] or "") else ""
            how = (f"I answer them {spoken_soon(self.room, letter)}: “{aloud.short(' '.join(letter['body'].split()), 400)}” Is that all right?" if letter["state"] == "holding" and not rules.gaps(letter["body"]) else read_out(letter))
            return " ".join(x for x in (say.full(item["title"]), say.full(wrote.get("summary") or ""), busy, how) if x), about(letter), letter["id"]
        if do == "date_in":
            why = "" if (item.get("text") or "").startswith("Shall I") else say.full(item.get("text") or "")
            return " ".join(x for x in (say.full(item["title"]), why, "Shall I put it in your calendar?") if x), {"id": f"D{item['id']}", "text": f"Put it in your calendar? {item['title']}", "yes": "Put it in", "put": item["id"], "title": item["title"]}, ""
        if do == "practise":
            return f"{say.full(item['title'] + ' ' + item['when'])} Shall we do a practice interview?", {"id": f"P{item['id']}", "text": "Shall we do a practice interview now?", "yes": "Practise", "practise": item["id"], "title": item["title"]}, ""
        if do == "heard":
            c = self.heard.one(item["id"])
            return f"{item['said']} I would answer: “{c['reply']}” Shall I send it?", self.answer_to(c), ""
        if do == "wake":
            text, ask = self.evening.asks(item)
            return text, ask, ""
        if do == "went":
            text, ask = self._asks_went(item)
            return text, ask, ""
        if do == "habit":
            text, ask = habits.Habits.question(item["offers"])
            return text, {**ask, "habit_of": item["id"]}, ""
        if do in ("plan", "goal"):
            text, ask = self.plan.question(date.fromisoformat(item["id"])) if do == "plan" else self.week.question()
            return text, {**ask, "id": f"{ask['id']}{item['id'][-2:]}"}, ""
        if do == "seen":
            asks = "Is that done already?" if item.get("kind") == "todo" else "Have you seen to that?"
            return f"{say.full(item['said'])} {asks}", {"id": f"T{item['id']}", "text": f"Done? {item['title']}", "yes": "Yes, done", "seen": item["id"], "title": item["title"]}, ""
        return say.full(item["said"]), None, ""

    def _open(self, item: dict) -> bool:
        """Does it still wait for you?"""
        if item["do"] == "letter":
            letter = self.store.letter(item["id"])
            return letter is not None and letter["state"] in ("waiting", "holding", "failed")
        if item["do"] == "practise":
            x = self.room.prep.one(item["id"])
            return x is not None and not x["off"] and x["start"] > self.clock()
        if item["do"] == "wake":
            return item["at"] > self.clock()
        if item["do"] == "went":
            return item["id"].endswith(self.plan.today().isoformat()) and bool(self.plan.unsure())
        if item["do"] == "habit":
            return any(self.plan.habits.match(x["title"]) is None for x in item["offers"])
        if item["do"] in ("plan", "goal"):
            return self.plan.get(date.fromisoformat(item["id"])) is None if item["do"] == "plan" else self.week.goal() is None
        if item["do"] == "heard":
            c = self.heard.one(item["id"])
            return c is not None and c["state"] in ("now", "today") and bool(c["reply"])
        if item["do"] == "date_in":
            row = self.store.one("dates", item["id"])
            return row is not None and row["state"] == "ask"
        row = self.store.one("mail", item["id"])
        return row is not None and not row["seen"]

    def _in_round(self, turn) -> dict | None:
        r = self._round if turn.call and not turn.bye else None
        return r if r and self.clock() - r["at"] < STAYS else None

    def _was_asked(self, asked: dict, yes: bool) -> None:
        """You answered it, one way or the other: it does not come again."""
        if (r := self._round) and (now := r["now"]) and now["id"] in (asked.get("letter"), asked.get("goes"), asked.get("put"), asked.get("seen"), asked.get("practise"), asked.get("heard"), asked.get("wake"), asked.get("plan"), asked.get("goal"), asked.get("habit_of"), asked.get("went")):
            r["now"] = None
            if yes and asked.get("seen") and now.get("letter"):  # the answer waited until you had done that
                r["left"].insert(0, {"do": "letter", "id": now["letter"], "title": f"My answer to {self._whom(self.store.letter(now['letter']) or {'mail': '', 'prospect': '', 'to_address': 'them'})}"})

    def _settle_round(self, turn, asked: dict, yes: bool) -> str | None:
        """Your word on what only a round asks. None: it asked something else."""
        if asked.get("more"):
            if not yes:
                self._round, turn.ends = None, True
            return "" if yes else "Okay, it is all in the app."
        if asked.get("wake"):
            if not yes:
                return "Okay, I let you sleep."
            at = self.evening.wakes(asked)
            turn.did.append(f"A call {at}: to wake you")
            return f"Good, I call you {at}."
        if asked.get("went"):
            return self._settle_went(turn, asked, yes)
        if asked.get("plan"):
            return self._settle_plan(turn, asked, yes)
        if asked.get("goal"):
            return self._settle_goal(yes)
        if asked.get("habit"):
            return self._settle_habit(turn, asked, yes)
        if put := asked.get("put"):
            self.room.act("date_in" if yes else "date_out", {"id": put})
            self._forget_days()
            turn.did.append(f"{'In your calendar' if yes else 'Left out of your calendar'}: {asked['title']}")
            return "Done, it is in your calendar." if yes else "Okay, I leave it out."
        if mail := asked.get("seen"):
            if yes:
                self.room.act("seen", {"id": mail})
                turn.did.append(f"Done: {asked['title']}")
            return "Good, I take it off the list." if yes else "Okay, it stays on the list."
        return None

    def _go_on_with(self, turn, said: str) -> str:
        """After each of your answers: back to what still waits for one, or on to the next thing."""
        r, turn.ends = self._round, False  # settled is only what you two just had: the rest still comes
        r["at"] = self.clock()
        if (now := r["now"]) and self._open(now):
            _, turn.ask, turn.letter = self._present(now, True)
            return f"{said} {self._again(now)}".strip()
        said = f"{said} {self._next(turn, r)}".strip()
        if turn.ends:
            self._round = None
        return said

    def _again(self, item: dict) -> str:
        if item["do"] == "wake":
            return f"So, s{self.evening.asks(item)[0][1:]}"
        if item["do"] in ("plan", "goal", "habit", "went"):
            text = self._present(item, True)[0]
            return f"So, {text[0].lower()}{text[1:]}"
        if item["do"] == "date_in":
            return f"So, shall I put {item['title']} in your calendar?"
        if item["do"] == "heard":
            return f"So, shall I send that to {item['title']}?"
        if item["do"] == "practise":
            return f"So, shall we practise for your {say.small(item['title'])}?"
        if item["do"] == "seen":
            return f"So, is this done: {say.small(item['title'])}?" if item.get("kind") == "todo" else f"So, have you seen to the mail from {item['title'].rpartition(': ')[2]}?"
        letter = self.store.letter(item["id"])
        if gap := rules.gaps(letter["body"]):
            return f"So, for {self._whom(letter)}, I still need this: {gap}. What should I write?"
        return f"So, {'may my answer to ' + self._whom(letter) + ' go' if letter['state'] == 'holding' else 'shall I send it to ' + self._whom(letter)}?"

    # ---- what you say about calls ----

    def _about_calls(self, turn, text: str) -> str:
        """"Call me back in ten minutes", "what else needs me?", "next", or ""."""
        if turn.call:
            m = _CALL_BACK.fullmatch(text)
            if m and (m["back"] or m["when"]) or _BUSY.fullmatch(text):
                return self._call_back(turn, (m["when"] if m else "") or "")
            r = self._in_round(turn)
            if r and _SKIP.fullmatch(text):
                r["now"] = None
                return "Okay."
            if _ALL.fullmatch(text):
                return "Yes." if r else self._start(turn)
        elif _CALL_ME.fullmatch(text):
            return "I am calling you, sir." if self.ring_round() else "I can call you once XENIO's app is on your phone."
        return ""

    def _start(self, turn, evening: bool = False) -> str:
        """You are on the phone anyway, and ask for all of it."""
        r = self._new_round(self.room.state()["digest"], [], evening)
        said, turn.ours = self._opening(turn, r, hello=""), True
        self._round = r if r["now"] or r["left"] else None
        return said

    def _change_evening(self, turn, on: bool | None, at: str) -> str:
        now = self.evening.set(on, at)
        turn.did.append(f"The evening call comes at {self.evening.when()}" if now["on"] else "No more evening calls")
        return f"Okay, I call you every evening at {self.evening.when()}." if now["on"] else "Okay, no more evening calls. Ask me how your day was whenever you like."

    def _wraps_up(self, turn, text: str) -> str:
        """"How was my day?", "good night", or "seven thirty" to "shall I wake you at eight?"; else ""."""
        if (wish := order(text)) is not None:
            try:
                return self._change_evening(turn, *wish)
            except ValueError as exc:
                return f"That did not work: {exc}."
        kind = wants(text)
        if not kind:
            return ""
        if kind == "day" and turn.call:
            return "Yes." if self._in_round(turn) else self._start(turn, evening=True)
        n, wake = self.evening.waits() if kind == "day" else 0, self.evening.wake()
        words = [*self.evening.lines(), *([f"{'One thing waits' if n == 1 else f'{n} things wait'} for you, on your Today page."] if n else [])] if kind == "day" else ["Good night, sir.", *self.evening.ahead()]
        if self.room.now().hour >= 17 and kind == "day":
            self.evening.told()  # then I need not call you for it
        if kind == "day" and self.plan.asks() and self.room.now().hour >= 17:
            said, turn.ask = self.plan.question(self.plan.next_day())
            words.append(said)
        elif wake:
            said, turn.ask = self.evening.asks(wake)
            words.append(said)
        turn.ends = kind == "night"
        return " ".join(words)

    def _call_back(self, turn, when: str) -> str:
        when = re.sub(r"^after ", "in ", " ".join(when.lower().split()).rstrip("."))
        try:
            at = parse_when(when, self.room.now().replace(tzinfo=None)) if when not in ("", "later", "then") else None
            stamp = self._zoned(at.schedule).timestamp() if at and at.once else 0.0
        except (IntegrationError, ValueError):
            stamp = 0.0
        if stamp <= self.clock():
            stamp = self.clock() + LATER * 60
        self.watch.call_back(stamp)
        self._round, turn.bye = None, True
        soon = stamp - self.clock()
        return f"Okay, I call you back {'in ' + _minutes(soon) if soon < 3540 else say.when(stamp, False, self.room.now())}, sir."


def _names(text: str) -> str:
    """Nobody reads an address out."""
    return re.sub(r"\s*<[^<>\s]+@[^<>\s]+>", "", text)


def _minutes(seconds: float) -> str:
    n = max(1, round(timedelta(seconds=seconds) / timedelta(minutes=1)))
    return f"{n} minute{'' if n == 1 else 's'}"
