"""The Mac's own sound is not the user (app/voice/mac_sound.py): nothing here asks the real Mac."""

import asyncio
import os

import pytest

from app.realtime import command_over_sound, steers_over_sound
from app.voice.mac_sound import DUCK_TO, QUIET, MacSound


class Core:
    """A Mac that plays what the test says."""

    def __init__(self, apps=(), **out):
        self.apps = dict(enumerate(apps, start=900))
        self.out = {"id": 7, "way": "bltn", "source": "ispk", "mic": False, "muted": False, "volume": 0.8, **out}
        self.set = []

    def players(self):
        return list(self.apps)

    def app_of(self, pid):
        return self.apps.get(pid, "python")

    def output(self):
        return dict(self.out)

    def set_volume(self, device, volume):
        self.set.append((device, volume))
        self.out["volume"] = volume
        return True


def test_an_app_on_the_speakers_is_heard():
    assert MacSound(Core(["Safari"])).playing() == "Safari"
    assert MacSound(Core()).playing() == ""


@pytest.mark.parametrize("out", [{"source": "hdpn"}, {"way": "blue", "mic": True}, {"muted": True}, {"volume": 0.0}])
def test_what_the_microphone_cannot_hear_does_not_count(out):
    assert MacSound(Core(["Safari"], **out)).playing() == ""


def test_a_wireless_speaker_and_a_screen_without_a_volume_count():
    assert MacSound(Core(["Safari"], way="blue")).playing() == "Safari"
    assert MacSound(Core(["Safari"], way="hdmi", volume=None)).playing() == "Safari"


def test_xenio_itself_does_not_count():
    core = Core(["XenioOrb"])
    core.apps[os.getpid()] = "python"
    assert MacSound(core).playing() == ""


def test_a_mac_that_cannot_say_is_a_quiet_one():
    core = Core(["Safari"])
    core.players = lambda: 1 / 0
    assert MacSound(core).playing() == ""


def test_the_sound_goes_down_while_xenio_listens_and_comes_back():
    core = Core(["Safari"])
    sound = MacSound(core)
    sound.duck()
    sound.duck()  # twice is once: the low volume is never taken for the user's
    sound.close()
    assert core.set == [(7, round(0.8 * DUCK_TO, 3)), (7, 0.8)]


def test_a_volume_that_the_user_moved_meanwhile_stays():
    core = Core(["Safari"])
    sound = MacSound(core)
    sound._down()
    core.out["volume"] = 0.5
    sound._up()
    assert core.out["volume"] == 0.5


def test_a_xenio_that_was_killed_puts_the_volume_back_when_it_starts(tmp_path):
    core = Core(["Safari"])
    MacSound(core, tmp_path)._down()
    assert core.out["volume"] < 0.3
    MacSound(core, tmp_path).close()
    assert core.out["volume"] == 0.8 and not list(tmp_path.iterdir())
    (tmp_path / "sound_was.json").write_text("not this")
    MacSound(core, tmp_path).close()
    assert core.out["volume"] == 0.8 and not list(tmp_path.iterdir())


def test_ending_in_the_middle_of_a_recording_puts_it_back():
    core = Core(["Safari"])
    sound = MacSound(core)
    sound._down()
    sound._at_the_end()
    assert core.out["volume"] == 0.8


def test_it_is_never_turned_down_step_by_step():
    core = Core(["Safari"])
    for _ in range(9):  # each one ended without a word (2026-12-27: 1.0 became 0.008)
        MacSound(core)._down()
    assert core.out["volume"] >= QUIET


def test_a_quiet_mac_is_left_alone():
    core = Core()
    sound = MacSound(core)
    sound.duck()
    sound.close()
    assert core.set == []


def test_reflex_beside_a_video():
    for said in ("next one", "Pause the video.", "open YouTube", "okay scroll down", "xenio, tell her I am late", "like it", "go back"):
        assert command_over_sound(said), said
    for video in ("Let's go!", "Keep going, you can do it.", "Reels.", "Thank you so much.", "I want you to make sure that you open the box first.",
                  "Open the oven and put the tray on the middle shelf for about ten minutes.", "Tell me something I don't know."):
        assert not command_over_sound(video), video
    assert steers_over_sound("no, the third one") and steers_over_sound("stop")
    assert not steers_over_sound("No way that this is the end of the story for him.")


class Playing:
    def __init__(self, app=""):
        self.app, self.did = app, []

    def playing(self):
        return self.app

    def duck(self):
        self.did.append("down")

    def restore(self):
        self.did.append("up")

    def close(self):
        pass


async def _talk(make_settings, sound, answers, prepare=lambda a: None, during=None):
    """One "Hey XENIO", then speech without it, as in test_voice_assistant."""
    from pathlib import Path

    from app.hermes.client import HermesReply
    from app.orchestrator import Orchestrator
    from app.safety.permissions import PermissionGate
    from app.voice.assistant import VoiceAssistant
    from tests.test_voice_assistant import FakeHermes, FakeSpeaker, FakeSTT, FakeTTS, FireOnce, ScriptedMic, _level_frame

    settings, lines = make_settings(XENIO_FOLLOW_UP_SECONDS="1", XENIO_SILENCE_SECONDS="0.4"), []
    hermes = FakeHermes(HermesReply("Sure."))
    quiet, talk = [_level_frame(5)], [_level_frame(300)]
    mic = ScriptedMic(quiet * 5 + talk * 12 + quiet * 8 + talk * 6 + quiet * 8)
    a = VoiceAssistant(settings, Orchestrator(hermes, PermissionGate(None), Path(settings.hermes.workspace)), FakeSTT(answers), FakeTTS(), mic,
                       FakeSpeaker(), FireOnce(at=11), None, out=lines.append)
    a.mac_sound = mic_sound = sound
    mic.assistant = a
    prepare(a)
    run = asyncio.ensure_future(a.run())
    for _ in range(300):
        await asyncio.sleep(0.01)
        if any("when you need me" in line for line in lines):
            break
    await asyncio.sleep(0.05)
    run.cancel()
    await asyncio.gather(run, return_exceptions=True)
    assert mic_sound.did[:2] == ["down", "up"]  # it was turned down for the request, and up for the answer
    return [m.split("\n")[0] for m in hermes.messages], lines


async def test_a_video_is_not_the_users_reply(make_settings):
    asked, lines = await _talk(make_settings, Playing("Safari"), ["what's the time", "and that is why I left"])
    assert asked == ["what's the time"] and any("Safari is playing" in line for line in lines)


async def test_without_a_video_the_talk_goes_on(make_settings):
    asked, _ = await _talk(make_settings, Playing(), ["what's the time", "and the date?"])
    assert asked == ["what's the time", "and the date?"]


async def test_a_video_that_starts_while_the_microphone_is_open(make_settings):
    sound = Playing()

    def prepare(a):
        finish = a._finish_recording

        async def finished(recorder):
            audio = await finish(recorder)
            sound.app = sound.app if len(sound.did) < 3 else "Safari"
            return audio

        a._finish_recording = finished

    asked, _ = await _talk(make_settings, sound, ["what's the time", "welcome back to my channel"], prepare)
    assert asked == ["what's the time"]


async def test_stop_ends_the_listening_too(make_settings):
    def prepare(a):
        ask = a.orchestrator.process_text

        async def stopped(*args, **kwargs):
            a._sent_away = True  # what the Stop button does (UiVoice.hush)
            return await ask(*args, **kwargs)

        a.orchestrator.process_text = stopped

    asked, _ = await _talk(make_settings, Playing(), ["what's the time", "and the date?"], prepare)
    assert asked == ["what's the time"]
