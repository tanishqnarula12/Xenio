"""What XENIO is really doing shows while it does it, also when it has just said "Checking..." out loud (2026-12-22: every
phase of a spoken request showed as speaking, from the first word to the end)."""

import sys

import pytest

from app.ui.assistant import AssistantState
from tests.test_ui_backend import settings, stack, wait_for  # noqa: F401
from tests.test_ui_voice import engine_for, on_loop
from app.voice.assistant import State


def spoken_turn(**kw) -> AssistantState:
    s = AssistantState(connection="connected", **kw)
    s.turn_started("t1")
    s.first_output()
    return s


def test_a_search_shows_while_checking_is_said():
    s = spoken_turn()
    s.voice, s.saying = "speaking", "quiet"
    assert s.derive() == "THINKING"
    s.tool_changed("web_search: a", "search", "in_progress", "c1")
    assert s.derive() == "SEARCHING"
    s.saying = "answer"  # the end of a sentence said before the search began
    assert s.derive() == "SEARCHING"
    s.tool_changed("web_search: a", "search", "completed", "c1")
    assert s.derive() == "SPEAKING"


def test_the_rest_of_the_answer_after_the_turn_is_speaking():
    s = spoken_turn()
    s.voice, s.saying = "speaking", "quiet"
    s.turn_finished(True)
    assert s.derive() == "SPEAKING"


def test_reflex_shows_its_steps_though_its_ear_is_open():
    s = spoken_turn(hands=True, voice="listening")
    s.tool_changed("Click Riya", "realtime", "in_progress", "rt-1")
    assert s.derive() == "EXECUTING" and s.tool == "Click Riya"
    s.turn_finished(True)
    assert s.derive() == "LISTENING"
    s.hands = False
    s.turn_started("t2")
    assert s.derive() == "LISTENING"  # talking over XENIO's own reply


def test_the_talk_engine_tells_an_answer_from_a_filler(stack):  # noqa: F811
    engine = engine_for(stack)
    state = stack.ctl.state

    async def walk():
        seen = []
        state.connection = "connected"
        state.turn_started("t1")
        state.first_output()
        engine._guard_name("Checking your calendar.", True)
        engine.set_state(State.SPEAKING)
        seen.append(state.derive())
        engine._guard_name("Checking your calendar.", False)
        engine._guard_name("You have two meetings today.", True)
        seen.append(state.derive())
        engine._guard_name("You have two meetings today.", False)
        return seen

    assert on_loop(stack, walk()) == ["THINKING", "SPEAKING"]
    assert wait_for(lambda: state.derive() == "THINKING")  # silent, and still working

    async def end():
        state.turn_finished(True)
        engine.set_state(State.IDLE)
        return state.saying

    assert on_loop(stack, end()) == ""


@pytest.mark.skipif(sys.platform != "darwin", reason="Spotify and Music by AppleScript; Linux has playerctl (tests/test_everywhere.py)")
def test_the_song_playing_now_is_read_without_opening_a_player():
    from types import SimpleNamespace

    from app.media import Music

    said = []

    def run(answer):
        def runner(cmd, **_):
            said.append(cmd)
            return SimpleNamespace(returncode=0, stdout=answer, stderr="")
        return Music(runner=runner)

    assert run("Spotify\x1fBlinding Lights\x1fThe Weeknd\n").playing_now() == (True, {"app": "Spotify", "title": "Blinding Lights", "artist": "The Weeknd"})
    assert run("o\n").playing_now() == (True, None)  # open, and paused
    assert run("\n").playing_now() == (False, None)
    assert all('is running' in " ".join(map(str, c)) for c in said)


def test_home_is_told_when_a_song_starts_and_stops(stack):  # noqa: F811
    song = {"app": "Spotify", "title": "A", "artist": "B"}
    looks = [(True, song), (True, song), (True, None)]

    class Player:
        def playing_now(self):
            if not looks:
                raise RuntimeError("no more")
            return looks.pop(0)

    stack.ctl.MUSIC_CHECK_S = stack.ctl.MUSIC_CLOSED_S = 0.01
    on_loop(stack, stack.ctl.watch_music(Player()))
    told = [e["data"].get("playing") for e in stack.hub.since(0)[0] if e["type"] == "assistant.state"]
    assert told[-2:] == [song, None] and stack.ctl.state.playing is None
