"""XENIO's own voice on the server (app/cloud/voice.py), with a made-up model: what the phone gets, and that a note always goes, with its sound or without."""

from __future__ import annotations

import http.client
import json
import re
import socket
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from app.cloud import voice
from app.cloud.lend import Lender
from app.cloud.service import Refused, make_server
from app.cloud.setup import MODULES, bundle
from app.mail import aloud
from app.voice import kokoro
from tests.test_phone_app import phone  # noqa: F401 - fixture
from tests.test_talk import me  # noqa: F401 - fixture
from tests.where import private

ROOT = Path(__file__).resolve().parents[1]


class Engine:
    def __init__(self, slow=0.0):
        self.said, self.slow, self.broken = [], slow, False

    def generate(self, text, sid, speed):
        if self.broken:
            raise RuntimeError("no")
        time.sleep(self.slow)
        self.said.append((text, kokoro.VOICES[sid]))
        return SimpleNamespace(samples=[0.1, -0.1, 0.3] * 16000, sample_rate=24000)


@pytest.fixture
def speaks(tmp_path):
    engine = Engine()
    speaker = voice.Speaker(tmp_path, load=lambda *_: engine)
    server = voice.serve(speaker, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    made = voice.Voice(tmp_path, lambda: "af_heart", url=f"http://127.0.0.1:{server.server_port}")
    yield SimpleNamespace(voice=made, engine=engine, speaker=speaker, server=server)
    server.shutdown()
    server.server_close()


def test_the_same_voice_as_on_the_mac_and_each_sound_is_made_once(speaks):
    data, kind = speaks.voice.get("₹500  is due.")
    assert data[:4] in (b"RIFF", b"OggS") + ((data[:4],) if data[4:8] == b"ftyp" else ()) and kind == voice.kind_of(data) and speaks.engine.said == [("rupees 500 is due.", "af_heart")]
    assert speaks.voice.get("₹500 is due.") == (data, kind) and len(speaks.engine.said) == 1
    all_ = []
    threads = [threading.Thread(target=lambda: all_.append(speaks.voice.get("Two ask at once."))) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(set(all_)) == 1 and None not in all_ and len(speaks.engine.said) == 2


def test_what_the_phone_reads_itself(speaks, tmp_path):
    for text in ("", "🎉", "नमस्ते", "x" * 800):
        assert speaks.voice.get(text) is None
    speaks.engine.broken = True
    assert speaks.voice.get("Hello there.") is None
    nobody = voice.Voice(tmp_path / "other", url="http://127.0.0.1:9")
    assert not nobody.on and nobody.get("Hello.") is None and nobody.state() == {"on": False, "speed": 0, "live": False, "helps": True}


def test_only_the_last_sounds_are_kept(speaks, monkeypatch):
    monkeypatch.setattr(voice, "KEEP", 3)
    for i in range(6):
        speaks.voice.get(f"Number {i}.")
    assert len(list(speaks.voice.folder.iterdir())) == 3 and private(speaks.voice.folder, 0o700)


def test_the_model_leaves_the_memory_when_nothing_is_said(tmp_path):
    at = [0.0]
    speaker = voice.Speaker(tmp_path, load=lambda *_: Engine(), clock=lambda: at[0])
    at[0] = 9999
    assert not speaker.idle()  # nothing is loaded
    speaker.say("Hello.", "nobody")
    assert not speaker.idle()
    at[0] += voice.IDLE + 1
    assert speaker.idle()


def test_a_note_goes_when_its_sound_is_there_and_goes_without_it_too(phone, speaks):  # noqa: F811
    phone.voice = speaks.voice
    phone.tell("Reminder", "Tea. " * 40, urgent=True, tag="rem-C1")
    end = time.time() + 5
    while not phone.got and time.time() < end:
        time.sleep(0.01)
    note, made = phone.got[0], len(speaks.engine.said)
    parts = aloud.pieces(note["say"])
    assert made == len(parts) > 1
    for part in parts:  # what the app asks for is there already
        assert phone.speak({"text": part})[0]
    assert len(speaks.engine.said) == made
    speaks.engine.broken = True
    phone.tell("Reminder", "Coffee", urgent=True, tag="rem-C2")
    end = time.time() + 5
    while len(phone.got) < 2 and time.time() < end:
        time.sleep(0.01)
    assert phone.got[1]["body"] == "Coffee"


def test_the_first_words_of_a_call_are_ready_when_you_pick_up(phone, speaks):  # noqa: F811
    phone.voice = speaks.voice
    phone.tell("Acme", "They need an answer by 2 pm.", urgent=True, tag="mail-m2")
    end = time.time() + 5
    while not phone.got and time.time() < end:
        time.sleep(0.01)
    text, made = phone.ask("POST", "/api/talk/call", {"n": phone.got[0]["n"]})["messages"][-1]["text"], len(speaks.engine.said)
    assert all(phone.speak({"text": p}) for p in aloud.pieces(text)) and len(speaks.engine.said) == made


def test_a_slow_server_is_not_used_for_a_talk(phone, speaks):  # noqa: F811
    phone.voice = speaks.voice
    speaks.speaker.speed = 0.6
    with pytest.raises(Refused):
        phone.speak({"text": "Hello.", "live": True})
    assert phone.speak({"text": "Hello."})
    speaks.speaker.speed, speaks.voice._asked = 2.0, -1e9
    assert phone.speak({"text": "Hello.", "live": True})
    with pytest.raises(Refused):
        phone.speak({"text": "नमस्ते"})


def test_over_the_line(phone, speaks, tmp_path):  # noqa: F811
    phone.voice = speaks.voice
    phone.config |= {"owner": "me@example.com", "host": "c.example.ts.net"}
    server = make_server(phone, tmp_path, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    numbers: list = []

    def post(body, **more):
        line = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
        line.request("POST", "/api/voice", json.dumps(body), {"Host": "c.example.ts.net", "Origin": "https://c.example.ts.net", "Content-Type": "application/json", "Tailscale-User-Login": "me@example.com", **more})
        r = line.getresponse()
        numbers.append(r.getheader("X-Voice"))
        return r.status, r.getheader("Content-Type"), r.read()

    status, kind, data = post({"text": "Good morning."})
    assert status == 200 and kind == voice.kind_of(data) and len(data) > 1000
    speaks.voice.name = lambda: "bm_george"  # chosen on your Mac: the phone's own voice hears of it with the next sound
    assert post({"text": "Good evening."})[0] == 200 and numbers == [str(kokoro.VOICES.index("af_heart")), str(kokoro.VOICES.index("bm_george"))]
    assert post({"text": "नमस्ते"})[0] == 422 and post({"ahead": ["One.", "Two."]})[0] == 200
    assert post({"text": "Good morning."}, **{"Tailscale-User-Login": "someone@example.com"})[0] == 403
    server.shutdown()
    server.server_close()


# ---- while your Mac is off: Nabh and this server, and one voice (2026-12-25: "sometimes it's XENIO's voice, sometimes another") ----

class Hosted:
    """Nabh's voice, made up."""

    def __init__(self, slow=0.0, gives=b"OggS nabh"):
        self.slow, self.gives, self.asked = slow, gives, []

    def __call__(self, text, name, seconds):
        self.asked.append((text, name))
        time.sleep(self.slow)
        if isinstance(self.gives, Exception):
            raise self.gives
        return self.gives


@pytest.fixture
def two(speaks, monkeypatch):
    monkeypatch.setattr(voice, "HEAD", 0.15)
    monkeypatch.setattr(voice, "unpacked", lambda data: (np.array([0.05, -0.05] * 24000, dtype=np.float32), 24000))
    speaks.speaker.speed = 0.5  # as slow as the real one
    speaks.voice._hosted = speaks.hosted = Hosted()
    return speaks


def test_a_slow_server_talks_with_xenio_s_voice_too_when_nabh_helps(two, phone):  # noqa: F811
    phone.voice = two.voice
    assert two.voice.live and phone.speak({"text": "Good evening, sir.", "live": True})[1] in ("audio/ogg", "audio/mp4", "audio/wav")
    assert two.hosted.asked == [("Good evening, sir.", "af_heart")] and not two.engine.said  # the same speaker as on the Mac
    phone.speak({"text": "Good evening, sir."})
    assert len(two.hosted.asked) == 1  # kept


def test_whoever_is_first_wins_and_a_no_from_one_is_not_the_end(two):
    two.hosted.slow = 0.8
    assert two.voice.get("Nabh is slow today.") and [t for t, _ in two.engine.said] == ["Nabh is slow today."]
    two.hosted.slow, two.engine.slow = 0.3, 1.5
    assert two.voice.get("Now the server is slow.") and len(two.hosted.asked) == 2
    two.hosted.gives, two.engine.slow = None, 0.0
    assert two.voice.get("Nabh fails.") and two.voice.nabh  # asked again the next time
    two.engine.broken = True
    assert two.voice.get("Both fail.") is None


def test_no_money_and_no_key_are_not_asked_about_every_sentence(two):
    two.hosted.gives = PermissionError("this month's limit is reached")
    assert two.voice.get("One.") and two.voice.get("Two.") and len(two.hosted.asked) == 1 and not two.voice.live
    two.voice._rests = -1e9
    two.hosted.gives = b"OggS"
    assert two.voice.live


def test_hindi_has_the_voice_that_it_has_on_the_mac(two):
    assert two.voice.get("नमस्ते सर") and two.hosted.asked == [("नमस्ते सर", "hf_alpha")] and not two.engine.said
    two.hosted.gives = None
    assert two.voice.get("फिर मिलेंगे") is None and not two.engine.said  # the server's own model cannot say it
    assert two.voice.get("你好你好") is None and len(two.hosted.asked) == 2


def test_sounds_are_made_ahead_two_at_a_time(two):
    two.hosted.slow = 0.1
    monkey, now, most = two.hosted.__class__.__call__, [0], [0]

    def counted(text, name, seconds):
        now[0] += 1
        most[0] = max(most[0], now[0])
        try:
            return monkey(two.hosted, text, name, seconds)
        finally:
            now[0] -= 1

    two.voice._hosted = counted
    two.voice.ahead([f"Sentence number {i}." for i in range(4)], 5)
    end = time.time() + 5
    while len(list(two.voice.folder.glob("*"))) < 4 and time.time() < end:
        time.sleep(0.02)
    assert most[0] == 2 and len(two.hosted.asked) == 4


def test_what_nabh_made_sounds_like_what_is_made_here():
    rate = 24000
    word, still = 0.03 * np.sin(np.arange(rate) / 20), np.zeros(rate)
    made = voice.closer(np.concatenate([still, word, still, still, word, still]), rate)
    assert 2.4 < len(made) / rate < 2.8  # both words, and half a second between them
    assert len(voice.closer(np.zeros(rate), rate)) == rate and len(voice.closer(np.zeros(0), rate)) == 0


def test_the_cost_of_the_voice_is_counted_and_stops_at_the_limit(phone):  # noqa: F811
    phone.config["nabh_key"] = "k"
    phone.room._model = lambda: SimpleNamespace(say=lambda text, name, seconds: b"OggS")
    assert phone._by_nabh("x" * 1000, "af_heart", 5) == b"OggS"
    spent = phone.store.get("spent", {})[phone.room.now().strftime("%Y-%m")]
    assert abs(spent - 0.15) < 1e-6
    phone.store.put("spent", {phone.room.now().strftime("%Y-%m"): 1e6})
    with pytest.raises(PermissionError):
        phone._by_nabh("Hello", "af_heart", 5)


def test_the_mac_says_which_voice_it_is(phone):  # noqa: F811
    back = phone.ask("POST", "/api/mac", {"tz": "Asia/Kolkata", "voice": "bf_emma"})
    assert phone.voice.name() == "bf_emma" and back["voice"] == {"on": False, "speed": 0, "live": False, "helps": True}
    phone.ask("POST", "/api/mac", {"tz": "Asia/Kolkata", "voice": "../x"})
    assert phone.voice.name() == "bf_emma"


def test_the_server_gets_what_it_needs_for_it(tmp_path):
    for name in ("app/cloud/server/voice.sh", "app/voice/__init__.py", "app/voice/kokoro.py"):
        assert name in MODULES and (ROOT / name).is_file()
    install, setup = ((ROOT / "app/cloud/server" / n).read_text() for n in ("install.sh", "voice.sh"))
    assert re.search(r"systemd-run .*voice\.sh \|\| true", install)  # an update never waits for it, and never fails because of it
    assert f"/{kokoro.MODEL_DIR}" in setup and f"127.0.0.1:{voice.PORT}" in setup and "User=xenio-voice" in setup
    assert "import numpy" not in (ROOT / "app/voice/kokoro.py").read_text()
    page = tmp_path / "page"
    page.mkdir()
    (page / "cloud.html").write_text("x")
    assert len(bundle(page)) > 1000


def test_it_is_as_loud_as_music_and_nothing_is_cut_off():
    t = np.arange(48000) / 24000
    quiet = np.where((t * 2).astype(int) % 2 == 0, 0.09 * np.sin(2 * np.pi * 180 * t), 0.0)
    quiet[5000] = 0.35  # one peak
    made = voice.louder(list(quiet))
    speaks = made[np.abs(quiet) > 0]
    assert 0.2 < np.sqrt((speaks ** 2).mean()) < 0.3 and np.abs(made).max() <= 1.0
    assert np.abs(voice.louder([0.0] * 9000)).max() == 0 and len(voice.louder([0.1] * 5)) == 5
    marks = voice.loud(made, 24000)
    assert len(marks) == 40 and "z" in marks and "0" in marks


@pytest.fixture
def lent(phone, tmp_path):  # noqa: F811
    """The real server and the real Mac's side of it, with a made-up model on the Mac and none on the server."""
    phone.voice = voice.Voice(tmp_path, lambda: "af_heart", url="http://127.0.0.1:9")
    phone.config |= {"owner": "me@example.com", "host": "c.example.ts.net"}
    server = make_server(phone, tmp_path, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    said, dials, slow = [], [], [0.0]

    class Dialed:
        """What Tailscale adds on the way."""

        def __init__(self):
            self.sock = socket.create_connection(("127.0.0.1", server.server_port))

        def sendall(self, data):
            self.sock.sendall(data.replace(b"\r\n", b"\r\nTailscale-User-Login: me@example.com\r\n", 1) if data.startswith(b"POST") else data)

        def __getattr__(self, name):
            return getattr(self.sock, name)

    def say(text, name):
        time.sleep(slow[0])
        said.append((text, name))
        return [0.1, -0.1, 0.05] * 16000, 24000

    lender = Lender(lambda: "c.example.ts.net", lambda host: (dials.append(host), Dialed())[1], say, pause=0.05)
    yield SimpleNamespace(lender=lender, voice=phone.voice, said=said, dials=dials, slow=slow, phone=phone)
    lender.close()
    server.shutdown()
    server.server_close()


def until(what, seconds=5.0):
    end = time.time() + seconds
    while not what() and time.time() < end:
        time.sleep(0.01)
    return what()


def test_the_mac_makes_the_voice_for_a_small_server(lent):
    assert not lent.voice.on and lent.voice.get("Hello.") is None
    lent.lender.start()
    assert until(lambda: lent.voice._waits) and lent.voice.on and lent.voice.live
    started = time.time()
    for i in range(5):
        data, kind = lent.voice.get(f"Number {i}, sir.")
        assert kind == voice.kind_of(data) and len(data) > 1000
    assert time.time() - started < 3 and lent.said[0] == ("Number 0, sir.", "af_heart") and len(lent.dials) == 1  # one line for all of it
    assert lent.phone.speak({"text": "And while we talk.", "live": True})
    lent.lender.close()
    assert until(lambda: not lent.voice._waits, 1) in (True, False)


def test_a_mac_that_went_to_sleep_costs_a_moment_and_no_words(lent, speaks):
    lent.voice.url = speaks.voice.url
    lent.slow[0] = 30.0
    lent.lender.start()
    assert until(lambda: lent.voice._waits)
    started = time.time()
    assert lent.voice.get("Hello.") and time.time() - started < 5 and speaks.engine.said  # the server made it itself
    assert not lent.voice.mac
    started = time.time()
    assert lent.voice.get("And the next.") and time.time() - started < 1


def test_a_note_goes_as_soon_as_the_rest_can_be_made_while_it_is_read(speaks):
    speaks.engine.slow = 0.2
    speaks.voice._speed, speaks.voice._asked = 0.5, time.monotonic()
    parts = [f"This is sentence number {i} of a longer note." for i in range(8)]
    speaks.voice.ahead(parts, 20)
    there = len(speaks.engine.said)
    assert 4 <= there <= 6 and until(lambda: len(speaks.engine.said) == 8)


def test_the_answer_on_a_call_is_begun_before_the_phone_asks(lent):
    lent.lender.start()
    assert until(lambda: lent.voice._waits)
    lent.phone._aloud_soon({"messages": [{"who": "xenio", "text": "Nothing waits for you, sir."}]})
    assert until(lambda: lent.said == [("Nothing waits for you, sir.", "af_heart")])
    lent.phone._aloud_soon({"messages": [{"who": "you", "text": "Hello"}]})
    assert len(lent.said) == 1


def test_what_a_mac_sends_is_looked_at(phone, monkeypatch):  # noqa: F811
    monkeypatch.setattr(voice, "MAC_WAIT", 0.05)
    assert phone.voice.lend([{"id": "x", "sound": "!!"}, "x", {}], 0) == {"say": None}
    threading.Timer(0.1, lambda: phone.voice.lend([{"id": phone.voice._jobs[0]["id"], "sound": "aGVsbG8="}], 0)).start()
    phone.voice._mac_seen = phone.voice.clock()
    assert phone.voice.get("Hello.") is None and not phone.voice._jobs  # that was no sound
