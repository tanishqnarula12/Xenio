"""Pace (2026-12-25, the learner: "one more thing called pace, how well I am performing, with that I will know my level of discipline and
read my own patterns"): a discipline score with its four parts, what the record shows about when and how they practise, and where this pace
leads. Rules over the coach's own record, no model. A pattern is said only when enough days or submissions stand behind it."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from statistics import median

WINDOW = 28            # days the score looks at
EARLY = 5              # fewer days of record than this: too early for a score
WEEKS = 12
PARTS = {"days": 45, "breaks": 20, "own": 20, "again": 15}   # what each part weighs; a part with nothing to judge yet is left out
LEVELS = [(85, "Disciplined"), (70, "Steady"), (50, "Finding your rhythm"), (25, "On and off"), (0, "Getting started")]
BREAK_COST = 0.15      # each missed day in a row
HOURS = {"morning": range(5, 12), "afternoon": range(12, 17), "evening": range(17, 21), "night": (*range(21, 24), *range(5))}
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _s(n: int, word: str, many: str = "") -> str:
    return f"{n} {word if n == 1 else many or word + 's'}"


def _date(day: str) -> date:
    return datetime.strptime(day[:10], "%Y-%m-%d").date()


def _short(d: date) -> str:
    return f"{d.day} {d:%b}"


def _parts(met: dict[date, bool], saved: set[date], solved: list[dict]) -> dict[str, dict]:
    """The three parts that can be worked out for any window of days."""
    shown = sum(met.values())
    out = {"days": {"share": shown / len(met), "text": f"Goal met on {shown} of {_s(len(met), 'day')}"}}
    longest = run = 0
    for day, ok in met.items():
        run = 0 if ok or day in saved else run + 1
        longest = max(longest, run)
    out["breaks"] = {"share": max(0.0, 1 - longest * BREAK_COST),
                     "text": "No missed day without a lifeline" if not longest else f"Longest break: {_s(longest, 'day')}"}
    if solved:
        own = sum(not (r["hints_used"] or r["seen"] or r["fixes"]) for r in solved)
        out["own"] = {"share": own / len(solved), "text": f"{own} of {_s(len(solved), 'solve')} with no hint, fix or solution"}
    return out


def _score(parts: dict[str, dict]) -> int:
    whole = sum(PARTS[k] for k in parts)
    return round(100 * sum(PARTS[k] * p["share"] for k, p in parts.items()) / whole)


def _patterns(met: dict[date, bool], saved: set[date], solved: list[dict], subs: list[dict], minutes: dict[date, int], today: date) -> list[dict]:
    """What the whole record shows, the most useful first. `good`: a strength, a thing to fix, or None for just a fact."""
    out: list[dict] = []
    say = lambda kind, title, text, good=None: out.append({"kind": kind, "title": title, "text": text, "good": good})  # noqa: E731

    last = max((d for d, ok in met.items() if ok), default=None)
    if last and (today - last).days >= 2:
        say("break", f"{_s((today - last).days - 1, 'day')} off right now", f"Your last day with the goal met was {_short(last)}. One problem today ends the break.", False)

    if len(subs) >= 8:
        by = {name: [s for s in subs if int(s["at"][11:13]) in hours] for name, hours in HOURS.items()}
        rate = lambda xs: round(100 * sum(x["accepted"] for x in xs) / len(xs))  # noqa: E731
        name = max(by, key=lambda k: len(by[k]))
        text = f"{len(by[name])} of your {len(subs)} submissions come {'at night' if name == 'night' else f'in the {name}'}, and {rate(by[name])}% of those pass."
        better = [k for k in by if k != name and len(by[k]) >= 4 and rate(by[k]) >= rate(by[name]) + 15]
        if better:
            best = max(better, key=lambda k: rate(by[k]))
            text += f" {'Nights' if best == 'night' else best.capitalize() + 's'} go better: {rate(by[best])}%."
        say("time", f"You are {'an' if name in ('afternoon', 'evening') else 'a'} {name} coder", text)
        late = sum(s["at"][11:13] == "23" for s in subs)
        if late >= 4 and late >= len(subs) * 0.25:
            say("late", "Often in the last hour", f"{late} of {len(subs)} submissions came after 11 pm. One busy evening and the day is lost: start an hour earlier.", False)

    if len(met) >= 14:
        week = [[ok for d, ok in met.items() if d.weekday() == i] for i in range(7)]
        usual = sum(met.values()) / len(met)
        share = [sum(w) / len(w) if len(w) >= 3 else None for w in week]
        known = [(s, i) for i, s in enumerate(share) if s is not None]
        low = min(known, default=(1.0, 0))
        if low[0] <= usual - 0.25 and len(week[low[1]]) - sum(week[low[1]]) >= 2:
            say("weekday", f"{DAYS[low[1]]}s slip", f"You met the goal on {sum(week[low[1]])} of {len(week[low[1]])} {DAYS[low[1]]}s. Put an easy one there, or a re-solve.", False)
        full = [DAYS[i] + "s" for s, i in known if s == 1]
        if full and usual < 0.95:
            say("weekday", f"{full[0]} never miss" if len(full) == 1 else "Days you never miss", f"{' and '.join([', '.join(full[:-1]), full[-1]] if len(full) > 1 else full)}: every one so far.", True)

    for level in ("Easy", "Medium", "Hard"):
        took = [r["solve_seconds"] / 60 for r in solved if r["level"] == level and r["solve_seconds"] >= 60]
        if len(took) >= 8:
            half = len(took) // 2
            before, now = median(took[:half]), median(took[-half:])
            if abs(now - before) >= max(2.0, before * 0.15):
                quicker = now < before
                say("speed", f"{level} problems: {'quicker' if quicker else 'slower'} now", f"About {round(now)} min each lately, {round(before)} min at the start."
                    + ("" if quicker else " Harder ideas can do that; read the approach out loud before you type."), True if quicker else None)

    if len(solved) >= 5:
        tries = [r["tries"] for r in solved]
        first = sum(t <= 1 for t in tries)
        share_ = first / len(tries)
        say("first", "Right the first time" if share_ >= 0.6 else "A few tries each", f"{first} of {len(tries)} solves passed on the first submission."
            + ("" if share_ >= 0.6 else " Run your own edge cases before you submit."), True if share_ >= 0.6 else None)
        hinted = sum(bool(r["hints_used"]) for r in solved)
        if hinted >= len(solved) * 0.5:
            say("hints", "Hints in half your solves or more", f"{hinted} of {len(solved)} used one. Give each problem 20 minutes alone before the first hint.", False)

    breaks, run = [], 0
    for day, ok in met.items():
        if ok:
            if run:
                breaks.append(run)
            run = 0
        else:
            run += 1
    if len(breaks) >= 2:
        usual_break = median(breaks)
        say("back", "You come back quickly" if usual_break <= 1.5 else "Breaks run long", f"You missed days {_s(len(breaks), 'time')} and were usually back after {_s(round(usual_break), 'day')}.",
            usual_break <= 1.5)

    tried = [d for d, m in minutes.items() if m >= 5 and not met.get(d, True)]
    if len(tried) >= 2:
        say("unfinished", "Days that nearly counted", f"On {len(tried)} days you practised and stopped short of the goal. A re-solve counts too.")

    if len(solved) >= 8:
        days = [r["solved_at"][:10] for r in solved]
        top = max(set(days), key=days.count)
        if days.count(top) >= len(days) * 0.35:
            say("burst", "One big day", f"{days.count(top)} of your {len(days)} solves came on {_short(_date(top))}. Spread out, they stay in your head longer.", False)
    return out


def pace(coach) -> dict:
    """The Pace page: the score and its parts, the weeks, when they practise, the patterns, and what is left at which speed."""
    q = coach.store.query
    now = datetime.fromtimestamp(coach._clock())
    today, goal = now.date(), coach.settings()["goal"]
    done = coach._done_by_day()
    saved = {_date(d) for d in coach._lifelines()}
    solved = q("SELECT p.*, (SELECT COUNT(*) FROM dsa_submissions s WHERE s.problem_id = p.id AND s.at <= p.solved_at) AS tries FROM dsa_problems p "
               "WHERE p.status = 'solved' AND p.solved_at IS NOT NULL ORDER BY p.solved_at, p.id")
    subs = q("SELECT at, accepted FROM dsa_submissions ORDER BY id")
    minutes = {_date(r["day"]): round(r["s"] / 60) for r in q("SELECT day, SUM(seconds) AS s FROM dsa_time GROUP BY day")}
    began = min([_date(d) for d in done] + [_date(s["at"]) for s in subs] + list(minutes), default=None)
    if began is None or began > today:
        return {"started": False, "goal": goal}

    # today counts once its goal is met: a day that is not over is not a missed one
    end = today if done.get(today.isoformat(), 0) >= goal else today - timedelta(days=1)
    if end < began:
        end = began
    met = {d: done.get(d.isoformat(), 0) >= goal for d in (began + timedelta(days=i) for i in range((end - began).days + 1))}

    def window(last: date) -> dict[str, dict]:
        first = max(began, last - timedelta(days=WINDOW - 1))
        return _parts({d: ok for d, ok in met.items() if first <= d <= last}, saved, [r for r in solved if first <= _date(r["solved_at"]) <= last])

    parts = window(end)
    score = before = None
    early = len(met) < EARLY
    if not early:
        week_ago = end - timedelta(days=7)
        if (week_ago - began).days + 1 >= EARLY:  # like with like: re-solves due back then are not known any more, so both sides leave them out
            before = _score(parts) - _score(window(week_ago))
        again = coach.resolves()
        late = sum(1 for r in again["due"] if r["late"] >= 1)
        since = (today - timedelta(days=WINDOW - 1)).isoformat()
        kept = coach.store.one("SELECT COUNT(*) AS n FROM dsa_resolve WHERE last >= ?", (since,))["n"]
        if kept + late:
            parts["again"] = {"share": kept / (kept + late), "text": f"{_s(kept, 'problem')} re-solved, {late} overdue"}
        score = _score(parts)

    span = min(WINDOW, (today - began).days + 1)
    recent = [r for r in solved if _date(r["solved_at"]) > today - timedelta(days=span)]
    weeks = []
    monday = today - timedelta(days=today.weekday())
    for i in range(min(WEEKS, (monday - (began - timedelta(days=began.weekday()))).days // 7 + 1) - 1, -1, -1):
        first = monday - timedelta(days=7 * i)
        days = [first + timedelta(days=j) for j in range(7)]
        weeks.append({"from": first.isoformat(), "solved": sum(done.get(d.isoformat(), 0) for d in days), "days": sum(bool(met.get(d)) for d in days)})
    weekday = [{"name": DAYS[i][:3], "met": sum(ok for d, ok in met.items() if d.weekday() == i), "of": sum(d.weekday() == i for d in met)} for i in range(7)]
    hours = [{"name": name, "sent": sum(int(s["at"][11:13]) in when for s in subs), "passed": sum(s["accepted"] for s in subs if int(s["at"][11:13]) in when)}
             for name, when in HOURS.items()]
    open_classics = sum(c["status"] != "solved" for s in coach.roadmap() for c in s["classics"])
    left = [{"name": s["name"], "left": s["total"] - s["solved"]} for s in coach.sheets()] + [{"name": "Interview classics", "left": open_classics}]
    xp = coach.xp()
    return {"started": True, "early": early, "days_needed": max(0, EARLY - len(met)), "goal": goal, "since": began.isoformat(), "window": min(WINDOW, len(met)),
            "score": score, "level": next(name for need, name in LEVELS if score >= need) if score is not None else "", "change": before,
            "parts": [{"key": k, "score": round(100 * parts[k]["share"]), "text": parts[k]["text"]} for k in PARTS if k in parts],
            "weeks": weeks, "weekday": weekday, "hours": hours, "patterns": _patterns(met, saved, solved, subs, minutes, today),
            "per_week": round(7 * len(recent) / max(7, span), 1), "xp_per_week": round(7 * sum(r["points"] for r in recent) / max(7, span)),
            "xp_left": xp["next"] - xp["points"] if xp["next"] else None, "next_level": xp["level"] + 1 if xp["next"] else None,
            "left": [x for x in left if x["left"] > 0], "next": _next(parts, goal) if score is not None else ""}


def _next(parts: dict[str, dict], goal: int) -> str:
    """The one thing that would lift the score most."""
    key = max(parts, key=lambda k: PARTS[k] * (1 - parts[k]["share"]))
    if parts[key]["share"] >= 0.9:
        return "Keep doing exactly this."
    return {"days": "Show up more often. " + ("One Easy problem or one re-solve is enough for a day to count." if goal == 1 else f"Your goal is {goal} a day: 1 that you always meet does more."),
            "breaks": "Keep breaks to one day. After a missed day, do the smallest thing the day after: a re-solve.",
            "own": "Try longer alone. Set a 20 minute timer before you open a hint.",
            "again": "Clear the overdue re-solves, one a day, before you start new problems."}[key]


def describe_pace(p: dict) -> str:
    """The same in a few sentences, for the chat and to be said aloud."""
    if not p["started"]:
        return "There is no pace to read yet: solve your first DSA problem and it starts today."
    if p["score"] is None:
        return f"It is too early for a score: {_s(p['days_needed'], 'more day')} on the record and I can tell you. You solve about {p['per_week']:g} problems a week so far."
    lines = [f"Your DSA discipline is {p['score']} out of 100: {p['level'].lower()}."]
    if p["change"]:
        lines.append(f"That is {'up' if p['change'] > 0 else 'down'} {abs(p['change'])} on a week ago.")
    days = p["parts"][0]["text"]
    lines.append(f"{days[0].upper()}{days[1:]}, about {p['per_week']:g} new problems a week.")
    lines += [f"{x['title']}: {x['text']}" for x in p["patterns"][:2]]
    lines.append(p["next"])
    return " ".join(lines)
