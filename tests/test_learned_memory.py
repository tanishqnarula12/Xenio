"""What XENIO learns about the user from their chats (app/memory/learned.py, 2026-12-08)."""

import asyncio

import pytest

from app.integrations.nabh import NabhError
from app.memory.files import MemoryEditError
from app.memory.learned import AGAIN, CORE, HALF_LIFE_DAYS, NEW_CORE_STRENGTH, NEW_STRENGTH, LearnedMemory
from app.ui.history import ChatHistory

DAY = 86400


class Clock:
    def __init__(self):
        self.now = 1_800_000_000.0

    def __call__(self):
        return self.now


class FakeNabh:
    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def chat_json(self, messages, **kw):
        self.asked.append(messages)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture
def world(tmp_path):
    clock = Clock()
    chats = ChatHistory(tmp_path / "chats.db", clock=clock)
    memory = LearnedMemory(tmp_path / "learned.db", tmp_path / "chats.db", clock=clock)
    return memory, chats, clock


def say(chats, *lines, chat=None):
    chat = chat or chats.start(lines[0])
    for i, line in enumerate(lines):
        chats.add(chat, {"role": "user" if i % 2 == 0 else "assistant", "text": line})
    return chat


class TestLearning:
    def test_reads_only_what_is_new_keeps_lasting_facts_and_refuses_secrets_and_guesses(self, world):
        memory, chats, _ = world
        say(chats, "I'm a CS student preparing for placements", "Nice!", "I like short answers with code first", "Sure.", "my api key is sk-abcdefghijklmnopqrstuvwx12345", "Never share it.")
        nabh = FakeNabh({"new": [{"text": "A CS student preparing for placements", "kind": "identity"},
                                 {"text": "Prefers short answers with code first", "kind": "preference"},
                                 {"text": "Their API key is sk-abcdefghijklmnopqrstuvwx12345", "kind": "other"},
                                 {"text": "Probably feels anxious about exams", "kind": "other"}], "again": [], "outdated": []})
        out = memory.learn(nabh)
        assert out["learned"] and out["new"] == 2
        assert sorted(f["text"] for f in memory.facts()) == ["A CS student preparing for placements", "Prefers short answers with code first"]
        assert all(f["strength"] == NEW_CORE_STRENGTH and f["used"] == "always" for f in memory.facts())  # who they are and how they like answers: from the start
        sent = nabh.asked[0][1]["content"]
        assert "CS student" in sent and "<<CHATS>>" in sent
        assert memory.learn(FakeNabh()) == {"learned": False, "reason": "nothing new was said"}  # the same words are not read twice

    def test_seen_again_grows_stronger_until_it_is_in_every_conversation(self, world):
        memory, chats, _ = world
        memory.apply({"new": [{"text": "Is learning DSA in C++", "kind": "skill"}]})
        fact = memory.facts()[0]
        assert fact["strength"] == NEW_STRENGTH and fact["used"] == "when relevant"  # what they know: tentative until it comes up again
        for _ in range(2):
            memory.apply({"again": [fact["id"], fact["id"]]})  # twice in one answer counts once
        now = memory.facts()[0]
        assert now["seen"] == 3 and now["strength"] == pytest.approx(NEW_STRENGTH + 2 * AGAIN) and now["strength"] >= CORE and now["used"] == "always"

    def test_the_same_fact_in_other_words_counts_as_seen_again(self, world):
        memory, _, _ = world
        memory.apply({"new": [{"text": "Prefers short answers with code first"}]})
        out = memory.apply({"new": [{"text": "prefers short answers, with code first"}]})
        assert out == {"new": 0, "again": 1, "outdated": 0} and len(memory.facts()) == 1

    def test_unseen_facts_fade_and_kept_ones_never_do(self, world):
        memory, _, clock = world
        memory.apply({"new": [{"text": "Is learning DSA in C++"}, {"text": "Works on an app called XENIO"}]})
        kept = memory.facts()[1]
        memory.keep(kept["id"])
        clock.now += HALF_LIFE_DAYS * DAY
        by_text = {f["text"]: f for f in memory.facts()}
        assert by_text["Is learning DSA in C++"]["strength"] == pytest.approx(NEW_STRENGTH / 2) and by_text["Is learning DSA in C++"]["used"] == "fading"
        assert by_text[kept["text"]]["strength"] == 1.0

    def test_a_contradicted_fact_is_set_aside_but_a_kept_one_is_not(self, world):
        memory, _, _ = world
        memory.apply({"new": [{"text": "Lives in Delhi"}, {"text": "Uses VS Code for coding"}]})
        delhi, code = sorted(memory.facts(), key=lambda f: f["id"])
        memory.keep(code["id"])
        out = memory.apply({"outdated": [{"id": delhi["id"], "why": "said they moved to Pune"}, {"id": code["id"], "why": "x"}, {"id": 999}],
                            "new": [{"text": "Lives in Pune"}]})
        assert out == {"new": 1, "again": 0, "outdated": 1}
        assert {f["text"] for f in memory.facts()} == {"Uses VS Code for coding", "Lives in Pune"}
        aside = [f for f in memory.facts(include_outdated=True) if f["status"] == "outdated"]
        assert aside[0]["text"] == "Lives in Delhi" and "Pune" in aside[0]["why"]

    def test_odd_answers_change_nothing(self, world):
        memory, _, _ = world
        assert memory.apply({"new": "lots", "again": ["1", None, 5], "outdated": [3, "x"]}) == {"new": 0, "again": 0, "outdated": 0}
        assert memory.apply({"new": [{"text": "x" * 500}, {"text": ""}, "plain"]})["new"] == 0

    def test_waits_for_enough_then_learn_now_does_not(self, world):
        memory, chats, _ = world
        say(chats, "I'm preparing for Google interviews")
        assert memory.learn(FakeNabh())["reason"] == "waiting for more to learn from"
        assert memory.learn(FakeNabh({"new": [{"text": "Preparing for Google interviews", "kind": "goal"}]}), force=True)["new"] == 1

    def test_when_the_model_fails_nothing_is_lost(self, world):
        memory, chats, _ = world
        say(chats, "I'm a CS student", "ok", "I use Python mostly", "ok", "I study at night", "ok")
        assert memory.learn(FakeNabh(NabhError("timeout", "slow")))["learned"] is False
        assert memory.learn(None)["reason"] == "no model to learn with is set up"
        nabh = FakeNabh({"new": []})
        assert memory.learn(nabh)["learned"] and "I study at night" in nabh.asked[0][1]["content"]  # read again on the next pass

    def test_switched_off_it_neither_learns_nor_tells(self, world):
        memory, chats, _ = world
        memory.apply({"new": [{"text": "Is learning DSA in C++"}]})
        memory.keep(memory.facts()[0]["id"])
        memory.set_enabled(False)
        say(chats, "a", "b", "c", "d", "e")
        assert memory.learn(FakeNabh())["reason"] == "learning is switched off"
        assert memory.note("anything at all here") == ""


class TestTheUsersHands:
    def test_add_correct_forget_and_secrets_refused_even_when_asked(self, world):
        memory, _, _ = world
        fact = memory.add("Wants answers in Hinglish", "preference", kept=True)
        assert fact["kept"] and fact["strength"] == 1.0
        with pytest.raises(MemoryEditError, match="secret"):
            memory.add("my password is hunter2-Secret!99", kept=True)
        with pytest.raises(MemoryEditError, match="secret"):
            memory.correct(fact["id"], "card 4111 1111 1111 1111")
        assert memory.correct(fact["id"], "Wants answers in English")["text"] == "Wants answers in English"
        memory.forget(fact["id"])
        assert memory.facts() == []
        with pytest.raises(MemoryEditError):
            memory.forget(fact["id"])

    def test_forget_everything_also_forgets_the_index_and_does_not_reread(self, world):
        memory, chats, _ = world
        say(chats, "graph coloring with backtracking is hard", "ok", "graph coloring again please", "ok", "more backtracking", "ok")
        memory.learn(FakeNabh({"new": [{"text": "Finds backtracking hard"}]}))
        memory.forget_everything()
        assert memory.facts(include_outdated=True) == [] and memory.summary()["indexed"] == 0
        assert memory.learn(FakeNabh())["reason"] == "nothing new was said"


class TestUsingIt:
    def test_strong_facts_once_per_conversation_weak_ones_when_touched(self, world):
        memory, _, _ = world
        memory.add("Prefers short answers with code first", kept=True)
        memory.apply({"new": [{"text": "Finds dynamic programming hard"}, {"text": "Plays football on Sundays"}]})
        told: set[int] = set()
        first = memory.note("explain dynamic programming on grids", told)
        assert first.startswith("[XENIO memory") and first.endswith("]") and first.count("]") == 1
        assert "short answers" in first and "dynamic programming hard" in first and "football" not in first
        again = memory.note("and what about dynamic programming on trees", told)
        assert "short answers" not in again  # told already in this conversation

    def test_recall_brings_back_other_chats_that_share_real_words(self, world):
        memory, chats, clock = world
        old = say(chats, "my startup Fintness needs a pricing page for gyms", "Here is a plan for the pricing page.")
        clock.now += 3 * DAY
        now = say(chats, "fintness pricing page: make the gyms tier cheaper")
        memory.index_chats()
        found = memory.recall("can you redo the fintness pricing page", exclude_chat=now)
        assert found and found[0]["chat_id"] == old and "Fintness" in found[0]["text"]
        assert memory.recall("hello there") == []
        assert memory.recall("pricing page for fintness", exclude_chat=old)[0]["chat_id"] == now
        note = memory.note("can you redo the fintness pricing page", set(), now)
        assert "Earlier chats this touches" in note and note.count("]") == 1

    def test_a_deleted_chat_leaves_the_index(self, world):
        memory, chats, _ = world
        chat = say(chats, "fintness pricing page for gyms")
        memory.index_chats()
        chats.delete(chat)
        memory.index_chats()
        assert memory.recall("fintness pricing page") == []

    def test_brackets_cannot_end_the_note_early(self, world):
        memory, _, _ = world
        memory.add("Calls their project [atlas] internally", kept=True)
        note = memory.note("anything")
        assert note.count("]") == 1 and "(atlas)" in note


class TestInTheConversation:
    def test_the_note_goes_to_the_main_model_and_a_broken_memory_costs_nothing(self, tmp_path):
        from app.orchestrator import Orchestrator

        from tests.test_tutor import Hermes

        class Broken:
            def note(self, *a):
                raise RuntimeError("locked")

        memory = LearnedMemory(tmp_path / "learned.db")
        memory.add("Prefers short answers with code first", kept=True)
        hermes = Hermes()
        orch = Orchestrator(hermes, None, tmp_path)
        orch.memory = memory
        asyncio.run(orch.process_text("write a binary search", on_chunk=lambda w: None))
        asyncio.run(orch.process_text("now in rust", on_chunk=lambda w: None))
        assert "short answers" in hermes.messages[0] and "short answers" not in hermes.messages[1]
        asyncio.run(orch.new_session())
        asyncio.run(orch.process_text("hello again", on_chunk=lambda w: None))
        assert "short answers" in hermes.messages[2]
        orch.memory = Broken()
        assert asyncio.run(orch.process_text("still works?", on_chunk=lambda w: None)).ok


class TestThePage:
    def make(self, tmp_path):
        from types import SimpleNamespace

        from app.ui.controller import UiController

        memory, events = LearnedMemory(tmp_path / "learned.db"), []
        me = SimpleNamespace(orchestrator=SimpleNamespace(memory=memory), _memory_files=lambda: None, redact=lambda t: t,
                             hub=SimpleNamespace(publish=lambda name, data: events.append((name, data))))
        me._learned_change = lambda action, payload: UiController._learned_change(me, action, payload)
        me._learned_list = lambda words: UiController._learned_list(me, words)
        return UiController, me, memory, events

    def test_every_action_and_no_text_in_events(self, tmp_path):
        ctl, me, memory, events = self.make(tmp_path)
        fact = ctl.memory_change(me, {"action": "learned_add", "text": "Wants answers in Hinglish"})["fact"]
        assert ctl.memory_change(me, {"action": "learned_keep", "id": fact["id"], "kept": False})["fact"]["kept"] is False
        assert ctl.memory_change(me, {"action": "learned_correct", "id": fact["id"], "text": "Wants answers in English"})["fact"]["text"] == "Wants answers in English"
        assert ctl._learned_list(me, ["english"])["facts"][0]["id"] == fact["id"] and ctl._learned_list(me, ["french"])["facts"] == []
        assert ctl.memory_change(me, {"action": "learned_switch", "on": False})["enabled"] is False
        ctl.memory_change(me, {"action": "learned_forget", "id": fact["id"]})
        assert memory.facts() == []
        assert all(set(data) == {"store", "action"} for _, data in events)

    def test_refusals_are_errors_the_page_can_show(self, tmp_path):
        from app.ui.controller import UiError

        ctl, me, _, _ = self.make(tmp_path)
        with pytest.raises(UiError, match="secret"):
            ctl.memory_change(me, {"action": "learned_add", "text": "my password is hunter2-Secret!99"})
        with pytest.raises(UiError, match="unknown"):
            ctl.memory_change(me, {"action": "learned_drop_table"})
        with pytest.raises(UiError, match="not there"):
            ctl.memory_change(me, {"action": "learned_forget", "id": 42})
