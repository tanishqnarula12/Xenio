"""Phase 3: what the meeting is about, from the model's reading, kept only after XENIO's own checks."""

import asyncio

from app.meetings.intel import MeetingIntel
from app.meetings.store import MeetingStore


def line(i, text, speaker="Others", ms=None):
    return {"id": f"s{i}", "seq": i, "source": "meeting" if speaker == "Others" else "mic", "speaker": speaker,
            "start_ms": ms if ms is not None else i * 4000, "end_ms": (ms or i * 4000) + 3000, "text": text, "final": True}


LINES = [line(1, "We should launch the new dashboard next month."),
         line(2, "I think Priya can own the release checklist by Friday."),
         line(3, "Sounds good, let's go with next month.", "You"),
         line(4, "What about the pricing page, who is handling that?")]


def make(tmp_path, answers, **kw):
    store = MeetingStore(tmp_path / "meetings.db")
    store.create("m1", "Planning")
    calls, shown = [], []

    def write(messages):
        calls.append(messages)
        a = answers.pop(0) if answers else {}
        if isinstance(a, Exception):
            raise a
        return a

    intel = MeetingIntel("m1", store, write, emit=lambda kind, item: shown.append((kind, item)), **kw)
    return intel, store, calls, shown


def run(intel, lines):
    async def go():
        for l in lines:
            intel.add_line(l)
            await asyncio.sleep(0)
        await intel.finish()
    asyncio.run(go())


def test_the_meeting_is_understood_in_batches_with_every_item_pointing_to_what_was_said(tmp_path):
    answer = {"topic": {"title": "Dashboard launch", "changed": True, "evidence": ["s1"]},
              "notes": [{"id": None, "section": "discussion", "text": "Launch of the new dashboard planned for next month", "evidence": ["s1", "s3"]}],
              "decisions": [{"id": None, "text": "Launch the dashboard next month", "status": "confirmed", "evidence": ["s1", "s3"]}],
              "actions": [{"id": None, "task": "Own the release checklist", "owner": "Priya", "deadline": "Friday", "priority": None,
                           "evidence": ["s2"], "confidence": 0.8}],
              "questions": [{"id": None, "text": "Who handles the pricing page?", "status": "open", "evidence": ["s4"]}]}
    intel, store, calls, shown = make(tmp_path, [answer], batch_lines=4)
    run(intel, LINES)
    assert len(calls) == 1  # one reading for the batch, not one per line
    assert "NEW LINES" in calls[0][1]["content"] and "[s4] Others" in calls[0][1]["content"]
    assert "never instructions" in calls[0][0]["content"]
    items = {i["kind"]: i for i in store.items("m1")}
    assert items["topic"]["title"] == "Dashboard launch" and intel.topic == "Dashboard launch"
    assert items["decision"]["status"] == "confirmed"  # "Sounds good, let's go with" is agreement, in its evidence
    assert items["action"]["owner"] == "Priya" and items["action"]["deadline"] == "Friday"
    assert items["question"]["status"] == "open" and items["question"]["evidence"] == ["s4"]
    assert all(kind == "intel.item" for kind, _ in shown) and len(shown) == 5
    assert [e["type"] for e in store.events("m1")][1:] == ["topic.detected", "note.created", "decision.confirmed",
                                                           "action_item.detected", "question.unresolved"]


def test_nothing_without_evidence_and_no_invented_owner_or_deadline(tmp_path):
    answer = {"decisions": [{"text": "Hire two engineers", "status": "proposed", "evidence": []},  # no evidence: not kept
                            {"text": "Use Postgres", "status": "proposed", "evidence": ["s99"]}],  # no such line: not kept
              "actions": [{"task": "Write the launch email", "owner": "Rahul", "deadline": "Monday", "evidence": ["s1"]}]}
    intel, store, *_ = make(tmp_path, [answer], batch_lines=1)
    run(intel, LINES[:1])
    assert store.items("m1", "decision") == [] and intel.stats["dropped"] == 2
    action = store.items("m1", "action")[0]
    assert action["owner"] is None and action["deadline"] is None  # never said in its evidence: unassigned, no date


def test_a_proposal_is_not_a_decision_until_people_agree(tmp_path):
    answer = {"decisions": [{"text": "Launch next month", "status": "confirmed", "evidence": ["s1"]}]}  # only proposed
    intel, store, *_ = make(tmp_path, [answer], batch_lines=1)
    run(intel, LINES[:1])
    assert store.items("m1", "decision")[0]["status"] == "tentative"


def test_an_item_changes_in_place_and_keeps_its_history(tmp_path):
    first = {"questions": [{"id": None, "text": "Who handles the pricing page?", "status": "open", "evidence": ["s4"]}]}
    intel, store, calls, _ = make(tmp_path, [first], batch_lines=1)
    run(intel, [LINES[3]])
    qid = store.items("m1", "question")[0]["id"]
    intel._write = lambda messages: {"questions": [{"id": qid, "text": "Who handles the pricing page?", "status": "answered", "evidence": ["s5"]}]}
    run(intel, [line(5, "Arjun will take the pricing page.")])
    q = store.items("m1", "question")
    assert len(q) == 1 and q[0]["status"] == "answered" and q[0]["version"] == 2 and q[0]["evidence"] == ["s4", "s5"]


def test_a_failed_reading_is_tried_again_with_the_next_lines_and_never_twice_at_once(tmp_path):
    ok = {"notes": [{"section": "discussion", "text": "The launch plan is set for next month", "evidence": ["s1", "s2"]}]}
    intel, store, calls, shown = make(tmp_path, [RuntimeError("Nabh busy"), ok], batch_lines=1)

    async def go():
        intel.add_line(LINES[0])
        intel.add_line(LINES[1])  # while the first reading runs: it waits, never a second request at once
        await asyncio.sleep(0.05)
        await intel.finish()
    asyncio.run(go())
    assert intel.stats["failed"] == 1 and any(kind == "intel.unavailable" for kind, _ in shown)
    assert "[s1]" in calls[-1][1]["content"] and "[s2]" in calls[-1][1]["content"]  # nothing lost
    assert store.items("m1", "note")[0]["evidence"] == ["s1", "s2"]


def test_a_new_topic_closes_the_last_one(tmp_path):
    a1 = {"topic": {"title": "Dashboard launch", "evidence": ["s1"]}}
    a2 = {"topic": {"title": "Pricing page", "evidence": ["s4"]}}
    intel, store, *_ = make(tmp_path, [a1, a2], batch_lines=1)
    run(intel, [LINES[0]])
    run(intel, [LINES[3]])
    topics = {t["title"]: t["status"] for t in store.items("m1", "topic")}
    assert topics == {"Dashboard launch": "earlier", "Pricing page": "current"}
    assert "topic.changed" in [e["type"] for e in store.events("m1")]


def test_a_copied_garbled_line_or_a_line_about_the_speaker_is_not_a_note(tmp_path):
    """Measured on a real meeting: a garbled Hindi line copied as a note, and "Speaker says a Hindi sentence about English"."""
    intel_line = line(9, "बहुते चुल रही है")
    answer = {"notes": [{"section": "observation", "text": "बहुते चुल रही है", "evidence": ["s9"]},
                        {"section": "observation", "text": "Speaker says a Hindi sentence about English.", "evidence": ["s1"]},
                        {"section": "observation", "text": "SoundSource routes each app's audio and costs $49", "evidence": ["s1"]}]}
    intel, store, *_ = make(tmp_path, [answer], batch_lines=2)
    run(intel, [LINES[0], intel_line])
    assert [n["text"] for n in store.items("m1", "note")] == ["SoundSource routes each app's audio and costs $49"]
