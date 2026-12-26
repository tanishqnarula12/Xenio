"""XENIO's Android app (native/phone): what it can open, say and reach. Its plain Java runs on this computer; without a JDK these tests are left out."""

from __future__ import annotations

import base64
import bz2
import io
import json
import math
import os
import re
import shutil
import subprocess
import tarfile
import wave
from pathlib import Path
from xml.etree import ElementTree

import pytest

from app.cloud import phone, voice
from app.cloud.voice import sound
from app.mail import aloud
from app.ui import push
from app.voice import kokoro

APP = Path(__file__).resolve().parents[1] / "native" / "phone"
SRC = APP / "src" / "local" / "xenio" / "app"
ANDROID = "{http://schemas.android.com/apk/res/android}"


def _jdk() -> Path | None:
    own = Path(os.environ.get("XENIO_ANDROID_TOOLS") or Path.home() / "Library/Caches/xenio-android") / "jdk/Contents/Home/bin"
    for folder in (own, Path(shutil.which("javac") or "/nowhere/javac").parent):
        if (folder / "javac").is_file() and subprocess.run([folder / "javac", "-version"], capture_output=True).returncode == 0:
            return folder
    return None


@pytest.fixture(scope="module")
def java(tmp_path_factory):
    jdk = _jdk()
    if jdk is None:
        pytest.skip("there is no JDK here")
    out = tmp_path_factory.mktemp("java")
    subprocess.run([jdk / "javac", "--release", "11", "-Xlint:-options", "-d", out, SRC / "Seal.java", SRC / "Words.java", SRC / "Beat.java", SRC / "Shape.java", SRC / "Loud.java", SRC / "Dots.java", SRC / "Song.java", SRC / "Tape.java", SRC / "Gate.java", SRC / "Unpack.java", APP / "test" / "Check.java"], check=True, capture_output=True)
    run = subprocess.Popen([jdk / "java", "-cp", out, "local.xenio.app.Check"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    def ask(what, *more):
        run.stdin.write(" ".join([what, *(base64.b64encode(m if isinstance(m, bytes) else m.encode()).decode() for m in more)]) + "\n")
        run.stdin.flush()
        return base64.b64decode(run.stdout.readline()).decode()

    yield ask
    run.stdin.close()
    run.wait(10)


def test_the_app_opens_what_the_server_seals(java):
    for i in range(12):  # another key each time: some have numbers that begin with a zero
        auth = os.urandom(16)
        point = java("key", auth)
        address = push.clean_subscription({"endpoint": "https://fcm.googleapis.com/fcm/send/abc:def", "keys": {"p256dh": point, "auth": push.b64(auth)}})
        note = json.dumps({"title": "Acme wrote to you", "body": "नमस्ते, “yes” 🎉 " * (1 + i * 6), "n": i}, ensure_ascii=False)
        sealed = push.seal(note.encode(), address["p256dh"], address["auth"])
        assert java("open", sealed) == note
        broken = bytearray(sealed)
        broken[-3] ^= 1
        assert java("open", bytes(broken)) == java("open", sealed[:60]) == java("open", b"") == "REFUSED"
    assert java("open", push.seal(b"for another phone", push.public_key(push.new_key()), push.b64(os.urandom(16)))) == "REFUSED"


@pytest.mark.parametrize("title, body, said", [
    ("Acme wrote to you", "They ask when you can talk.", "Acme wrote to you. They ask when you can talk."), ("Can you talk now?", "", "Can you talk now?"),
    ("🔔 New  reply", "See https://x.example/a?b=1 for more", "New reply. See for more"), ("Your bank", "The OTP is 482913, do not share it", "Your bank."),
    ("Login code 48 29 13", "Do not share it", "Login code."), ("Room 204", "Lecture at 14:30, bring 1500 rupees", "Room 204. Lecture at 14:30, bring 1500 rupees"), ("कल इंटरव्यू है।", "", "कल इंटरव्यू है।"), ("", "", "")])
def test_what_is_said_out_loud(java, title, body, said):
    assert java("spoken", title, body) == said


def test_what_xenio_worded_is_said_as_it_is_but_never_a_code(java):
    long = "Good morning, Sam. It's Thursday, 24 December. " + "One more thing for today. " * 40
    assert java("aloud", long, "Good morning, Sam", "x") == long.strip()
    assert java("aloud", "", "Acme", "Thanks") == "Acme. Thanks" and java("aloud", "Sam, your OTP is 482913.", "Your bank", "OTP 482913") == "Your bank."


def test_the_server_and_the_app_cut_the_words_the_same_way(java):
    for text in ("Hi Sam, it's XENIO. In 5 minutes: call your mother.", "One. Two! Three? " * 30, "Hello sir! It's XENIO. Your mail, your reminders, and your briefing at nine every morning: I tell you, also while your phone is locked.", "a, b; c: " * 60, "word " * 70 + ", and then; " * 20, "No end at all, " * 30, "“Shall I send it?” Yes.\nThen this. And that…", "नमस्ते। कैसे हो? ठीक।", ""):
        assert [p for p in java("pieces", text).split("|") if p] == aloud.pieces(text)


def test_it_knows_when_you_have_finished_speaking(java):
    room, talk = ["150"] * 10, ["6000", "9000", "3000", "300", "7000"] * 6
    said = java("hush", ",".join(["0", *room, *talk, *["200"] * 30]))
    assert 80 * 41 + 1200 <= int(said) <= 80 * 41 + 1700
    assert java("hush", ",".join(["0", *room * 8])) == "never false"  # nobody spoke
    assert java("hush", ",".join(["0", *["1400"] * 120])) == "never false"  # a street that hums
    assert java("hush", ",".join(["0", *["200"] * 5, "9000", *["200"] * 40])) == "never false"  # a door
    assert int(java("hush", ",".join([*talk, *["200"] * 30]))) < 80 * 31 + 1700  # you spoke at once
    soft = ["700", "850", "300", "620", "780"] * 6
    assert int(java("hush", ",".join(["0", *["90"] * 10, *soft, *["100"] * 30]))) < 80 * 41 + 1700  # quietly, at night


def test_a_long_answer_is_not_cut_in_the_middle(java):
    """2026-12-24: it stopped listening in the middle of a sentence. The mark for "quiet" rose while you spoke, a minute was the most, and 1.2 s of thinking ended it."""
    talk, tail = ["6000", "9000", "3000", "300", "7000"], ["200"] * 60
    assert int(java("hush", ",".join(talk * 60 + ["200"] * 24 + talk * 60 + tail))) > 80 * 624  # 24 s, almost two seconds to think, and on
    fading = [str(max(250, int(int(x) * (1 - i / 600 * 0.75)))) for i, x in enumerate(talk * 120)]
    assert 80 * 600 + 1200 <= int(java("hush", ",".join(fading + tail))) <= 80 * 600 + 2800  # your voice drops towards the end
    street = [str(max(1200, int(x))) for x in talk * 90]
    assert 80 * 450 <= int(java("hush", ",".join(street + ["1200", "1350", "1100"] * 30))) <= 80 * 450 + 2900  # with traffic all the time
    assert int(java("hush", ",".join(talk * 4 + tail))) <= 80 * 20 + 1400  # and a short order goes at once
    assert int(java("hush", ",".join(talk * 4 + tail), "calm")) >= 80 * 20 + 3200  # in an interview you may think


def looks(java, sound, seconds, each=0.02, n=1024, rate=44100):
    """What the phone would hand over of this sound, and what is felt in it: [(when, beat, bass, the strongest band)]."""
    took = b"".join(bytes(max(0, min(255, round(128 + 127 * sound(k * each + i / rate)))) for i in range(n)) for k in range(int(seconds / each)))
    rows = [r.split() for r in java("beat", f"{each},{n},{rate}", took).split(";") if r]
    return [(k * each + n / rate, r[0] == "1", float(r[1]), float(r[2])) for k, r in enumerate(rows)]


@pytest.mark.parametrize("loud, pace", [(1, 0.5), (0.25, 0.5), (1, 0.36)])
def test_it_feels_the_beats_of_a_song(java, loud, pace):
    def song(t):
        since = t % pace
        return loud * (0.5 * math.exp(-since * 14) * math.sin(2 * math.pi * 55 * since) + 0.14 * math.sin(2 * math.pi * 82 * t) + 0.12 * math.sin(2 * math.pi * 440 * t) + 0.08 * math.sin(2 * math.pi * 3000 * t))
    felt = looks(java, song, 8)
    beats, kicks = [t for t, beat, *_ in felt if beat], 8 / pace
    assert abs(len(beats) - kicks) <= 2 and max(min(t % pace, pace - t % pace) for t in beats) < 0.06
    later = [f for f in felt if f[0] > 2]
    assert max(f[2] for f in later) - min(f[2] for f in later) > 0.4 and max(f[3] for f in later) > 0.9


def test_a_hum_and_silence_are_no_beats(java):
    assert not [t for t, beat, *_ in looks(java, lambda t: 0.3 * math.sin(2 * math.pi * 60 * t), 6) if beat and t > 1]
    assert not [t for t, beat, *_ in looks(java, lambda t: 0, 3) if beat]


def vibes(java, feels, *parts):
    """What the page is told, each tenth of a second. ``parts``: (seconds, how far the sound goes, Android says "music", XENIO speaks)."""
    looks_ = [f"{swing},{int(active)},{int(own)}" for s, swing, active, own in parts for _ in range(round(s * 10))]
    said, knows = java("song", " ".join([str(int(feels)), *looks_])).split()
    return [c == "1" for c in said], knows == "1"


def test_a_speaker_that_is_held_open_without_a_sound_is_no_song(java):
    """You talked to XENIO, it answered, and something in the phone kept the speaker open: "Vibing" for ever (2026-12-24)."""
    said, knows = vibes(java, False, (3, 40, True, True), (60, 0, True, False))
    assert knows and not any(said)
    assert not any(vibes(java, True, (60, 0, True, False))[0])


def test_a_real_song_counts_and_its_quiet_places_too(java):
    said, _ = vibes(java, True, (10, 50, True, False), (3, 0, True, False), (10, 30, True, False), (12, 0, True, False), (1, 0, False, False))
    assert not any(said[:19]) and all(said[25:229]) and not any(said[300:])
    said, _ = vibes(java, True, (5, 50, True, False), (3, 50, True, True), (6, 50, True, False), (1, 0, False, False))  # XENIO speaks over it
    assert said[49] and not any(said[50:80]) and said[135] and not said[-1]


def test_a_short_sound_is_no_song(java):
    assert not any(vibes(java, True, *[(0.4, 60, True, False), (4, 0, True, False)] * 5)[0])


def test_a_phone_that_keeps_its_sound_to_itself_has_only_androids_word(java):
    said, knows = vibes(java, False, (4, 0, True, False), (1, 0, False, False))
    assert not knows and all(said[:40]) and not any(said[40:])


def test_the_orb_moves_with_the_loudness_that_the_server_sends_along(java):
    rate = 24000
    voice = [0.4 * math.sin(i / 9) * (1 if (i // 6000) % 2 else 0.05) for i in range(rate * 2)]  # loud every other quarter of a second
    data, _kind = sound(voice, rate)
    felt = [float(x) for x in java("loud", data).split()]
    assert len(felt) in (39, 40, 41) and min(felt[6:9]) > 0.8 and max(felt[1:4]) < 0.2
    out = io.BytesIO()  # as the phone's own voice writes it: measured there
    with wave.open(out, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes(b"".join(int(x * 32767).to_bytes(2, "little", signed=True) for x in voice))
    own = [float(x) for x in java("loud", out.getvalue()).split()]
    assert len(own) == 40 and max(abs(a - b) for a, b in zip(own, felt)) < 0.12
    inside = java("loud", b"OggS\0\2" + b"\0" * 40 + b"OggS OpusTags\x0b\0\0\0libopus 1.5\1\0\0\0loud=0hz.OggS" + b"\x99" * 900)
    assert [round(float(x), 3) for x in inside.split()] == [0.0, 0.486, 1.0]
    assert java("loud", b"OggS no loudness in here") == java("loud", b"") == java("loud", b"RIFF" + b"x" * 60) == ""


def test_the_orb_is_the_one_of_the_mac(java):
    def orb(how):
        sane, *rest = java("orb", how).split()
        assert sane == "true"
        return [float(x) for x in rest]
    calm, loud = orb("4,0"), orb("4,0.8")
    assert 170 < calm[0] < 260 and loud[0] > calm[0] * 1.15 and loud[5] > calm[5] * 1.5  # its voice swells it, and its light
    for state in range(7):
        assert orb(f"{state},0.5,ring")[0] < 420  # whatever it does, it stays on the screen
    assert orb("1,0.9")[2] > orb("1,0.9")[4]  # warm while it listens, also when it is loud
    looks = re.search(r"LISTENING: .*?color: (\w+), spin: ([\d.]+), wave: (\d+)", (APP.parents[1] / "ui/src/orb/renderer.ts").read_text())
    assert looks and f"{{0, 255, 222, 190, {looks[2]}f, {looks[3]}, " in (SRC / "Shape.java").read_text()


def test_long_notes_end_with_a_whole_sentence_and_go_in_pieces(java):
    long = java("spoken", "A long letter", "This is one sentence of it. " * 40)
    assert len(long) <= 321 and long.endswith(".")
    pieces = java("pieces", long).split("|")
    assert len(pieces) >= 2 and " ".join(pieces) == long and all(len(p) < 190 for p in pieces)


def test_calls_that_you_missed_stand_on_one_line(java):
    assert java("together", "Water the plants") == "Water the plants" and java("together", "A|B") == "A and B"
    assert java("together", "A|B|C|D") == "A, B, C and D" and java("together", "A|B|C|D|E|F") == "A, B, C and 3 more"


def test_hindi_has_its_own_voice_and_the_night_is_quiet(java):
    assert java("hindi", "कल सुबह इंटरव्यू है") == "true" and java("hindi", "Interview tomorrow") == "false"
    assert java("home", "https://a.ts.net/x", "a.ts.net") == java("home", "https://a.ts.net", "a.ts.net") == "true"
    assert {java("home", u, "a.ts.net") for u in ("http://a.ts.net/", "https://a.ts.net.evil.example/", "https://evil.example/https://a.ts.net/", "javascript:1")} == {"false"}


def test_only_a_mac_of_your_own_network_opens_in_the_app(java):
    host = "xenio-cloud.tail1.ts.net"
    assert java("mac", "https://xenio.tail1.ts.net/", host) == java("mac", "https://xenio.tail1.ts.net", host) == "xenio.tail1.ts.net"
    for bad in ("", "http://xenio.tail1.ts.net/", "https://xenio.tail2.ts.net/", "https://xenio-cloud.tail1.ts.net/", "https://evil.example/", "https://a@xenio.tail1.ts.net/", "https://xenio.tail1.ts.net.evil.example/",
                "https://xenio.tail1.ts.net/x", "https://xenio.tail1.ts.net:8443/", "https://a.b.tail1.ts.net/", "javascript:1"):
        assert java("mac", bad, host) == "", bad
    assert java("mac", "https://xenio.tail1.ts.net/", "") == ""


def test_your_macs_page_may_ask_the_phone_for_less_than_xenios_own():
    names = {n: set(re.findall(r"@JavascriptInterface public \w+ (\w+)\(", (SRC / f"{n}.java").read_text())) for n in ("Bridge", "MacBridge")}
    assert names["MacBridge"] == {"ready", "home", "root", "listen", "enough", "deaf", "wake", "info", "set", "save"}
    assert {"mac", "see", "ask", "call", "every"} <= names["Bridge"]
    page = (APP.parents[1] / "ui/src/cloud/app.ts").read_text()
    assert all(re.search(rf"\b{n}\??\(", page) for n in names["Bridge"] | names["MacBridge"])


def test_only_xenio_s_own_doors_are_open():
    root = ElementTree.parse(APP / "AndroidManifest.xml").getroot()
    asked = {p.get(ANDROID + "name") for p in root.iter("uses-permission")}
    assert not any(re.search(r"READ_(SMS|CONTACTS|CALL_LOG)|ACCESSIBILITY|LOCATION|CAMERA|STORAGE", p or "") for p in asked)
    doors = {x.get(ANDROID + "name"): x.get(ANDROID + "permission") for tag in ("activity", "service", "receiver") for x in root.iter(tag) if x.get(ANDROID + "exported") == "true"}
    assert doors == {".MainActivity": None, ".TalkTile": "android.permission.BIND_QUICK_SETTINGS_TILE", ".PushReceiver": "com.google.android.c2dm.permission.SEND", ".Others": "android.permission.BIND_NOTIFICATION_LISTENER_SERVICE", **{f".Glance${w}": None for w in ("Day", "Next", "Letters", "Streak", "Talk")}}
    assert root.find("application").get(ANDROID + "usesCleartextTraffic") == "false" and root.find("application").get(ANDROID + "allowBackup") == "false"


def test_the_dots_of_the_widgets(java):
    dots = lambda *q: java("dots", ",".join(map(str, q))).split("\n")  # noqa: E731
    some = "".join(dots("people", 66, 24, 3))
    assert (some.count("r"), some.count("#"), some.count("-")) == (3, 21, 42)
    for all_, sent, answered in ((1, 0, 0), (1, 1, 1), (7, 3, 0), (500, 499, 1), (500, 1, 0), (2000, 900, 40)):
        rows = dots("people", all_, sent, answered)
        assert len({len(r) for r in rows}) == 1 and 3 <= len(rows) <= 6 and len(rows[0]) <= 35 and ("r" in "".join(rows)) == (answered > 0) and ("#" in "".join(rows)) == (sent > max(answered, 0))
    assert "r" in "".join(dots("streak", 11, 0)) and "r" not in "".join(dots("streak", 11, 1)) and len(dots("streak", 365, 1)) == 8
    time_ = dots("panel", "23:58", 27)
    assert len(time_) == 11 and {len(r) for r in time_} == {27} and set(time_[0] + time_[-1]) == {"-"} and all(r[0] == r[-1] == "-" for r in time_)  # the widest time fits its panel
    first, last = ([float(x) for x in java("dots", f"orb,{p}").split()] for p in (0, 1))
    assert max(abs(a - b) for a, b in zip(first, last)) < 1e-6 and 0.7 < max(first) <= 1 and len(first) == 23 * 23  # it goes round without a jump


def test_no_address_of_yours_is_in_the_repository():
    for path in APP.rglob("*"):
        if path.is_file() and path.suffix != ".png":
            assert not re.search(r"[a-z0-9-]+\.tail[a-z0-9]+\.ts\.net|BEGIN [A-Z ]*PRIVATE KEY", path.read_text(encoding="utf-8")), path


def test_the_app_and_the_page_know_the_same_places():
    places = re.search(r"PLACES = \[(.+?)\]", (APP.parents[1] / "ui/src/cloud/places.ts").read_text())[1]
    known = re.search(r'asList\("talk", (.+?)\)', (SRC / "MainActivity.java").read_text())[1]
    assert set(re.findall(r'"(\w+)"', places)) == set(re.findall(r'"(\w+)"', known))


def test_after_its_name_it_keeps_what_you_said_and_only_that(java):
    before, over, ms, spoke, wav = java("tape", "3000x100|3000x3,40x2,3000x20,40x30").split(" ")
    assert int(before) == 17600  # of eight seconds before the name, the last one: more was never kept
    assert (over, spoke) == ("true", "true") and 3100 < int(ms) < 3400
    with wave.open(io.BytesIO(base64.b64decode(wav))) as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (16000, 1, 2) and w.getnframes() == 17600 + int(ms) * 16
    assert java("tape", "40x30|2000x3,40x60").split(" ")[3] == "false"  # only the end of the name itself: nobody spoke


@pytest.mark.parametrize("text", ["Good morning, sir. Your train is at 9:40.", "It costs ₹250 · that is 20° more…", "Done 🎉 , sir  →  next: the gym", "Café Zürich — “on time”", "कल सुबह जिम", "kal subah gym jaana hai", "🎉", "Привет", "a\u200bb\u00a0c × 3"])
def test_its_own_voice_on_the_phone_reads_what_the_macs_reads(java, text):
    can, _, said = java("said", text).partition(" ")
    assert said == kokoro.cleaned(text) and (can == "true") == bool(said and kokoro.can_speak(text))


def _tar(files: dict[str, bytes]) -> bytes:
    into = io.BytesIO()
    with tarfile.open(fileobj=into, mode="w", format=tarfile.GNU_FORMAT) as tar:
        for name, what in files.items():
            one = tarfile.TarInfo(name)
            one.size = len(what)
            tar.addfile(one, io.BytesIO(what))
    return into.getvalue()


def test_the_phone_unpacks_the_voice_and_nothing_that_is_broken(java, tmp_path):
    random = os.urandom(300_000)  # does not get smaller, and needs more than one block at every level
    files = {"v/one.txt": b"hello", "v/deep/two.bin": random, "v/zero": b"", "v/same": b"a" * 1_200_000, "v/words": b"the cat sat on the mat. " * 60_000, "v/left.not": b"no", "v/" + "long" * 30 + "/x": b"far"}
    for level in (1, 9):
        whole, out = bz2.compress(_tar(files), level), tmp_path / f"out{level}"
        (tmp_path / "v.bz2").write_bytes(whole)
        out.mkdir()
        assert java("unpack", str(tmp_path / "v.bz2"), str(out)) == "6"
        assert {str(p.relative_to(out)): p.read_bytes() for p in out.rglob("*") if p.is_file()} == {k[2:]: v for k, v in files.items() if not k.endswith(".not")}
    for i, bad in enumerate((whole[: len(whole) // 2], whole[:200_000] + bytes([whole[200_000] ^ 1]) + whole[200_001:], b"<html>no</html>", b"", bz2.compress(_tar({"v/../../away": b"x"})))):
        (tmp_path / "v.bz2").write_bytes(bad)
        out = tmp_path / f"bad{i}"
        out.mkdir()
        assert java("unpack", str(tmp_path / "v.bz2"), str(out)) == "REFUSED", i
    assert not (tmp_path / "away").exists() and not (tmp_path.parent / "away").exists()


def test_the_voice_is_the_one_that_was_checked_and_only_the_phone_fetches_it():
    mouth = (SRC / "Mouth.java").read_text()
    assert "72c347230107ef8a31098ec4d468a605244beef5f1ed00db97efa13518800653" in mouth and "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/" + kokoro.MODEL_DIR in mouth
    needs = re.search(r'matches\("(.+?)"\)', (SRC / "Speaker.java").read_text())[1].replace("\\\\", "\\")
    assert all(re.fullmatch(needs, f) for f in ("model.int8.onnx", "voices.bin", "tokens.txt", "lexicon-us-en.txt", "LICENSE", "espeak-ng-data/en_dict", "espeak-ng-data/phontab", "espeak-ng-data/lang/gmw/en-US"))
    assert not re.fullmatch(needs, "espeak-ng-data/ru_dict") and not re.fullmatch(needs, "lexicon-zh.txt")
    louder = re.search(r"LOUD = ([\d.]+)", (SRC / "Speaker.java").read_text())[1]
    assert float(louder) == voice.LOUD


ENGINE = Path.home() / "Library/Caches/xenio-android/ears"
MODEL = Path.home() / ".local/share/xenio/models/sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01"


@pytest.mark.skipif(not (ENGINE / "engine-mac.jar").is_file() or not MODEL.is_dir() or not shutil.which("say"), reason="the engine that hears the name is not here")
def test_the_phone_knows_its_name_and_hears_what_follows(tmp_path):
    jdk, model = _jdk(), tmp_path / "model"
    model.mkdir()
    shutil.copy(MODEL / "tokens.txt", model)
    shutil.copy(APP / "names.txt", model)
    for part in ("encoder", "decoder", "joiner"):
        shutil.copy(MODEL / f"{part}-epoch-12-avg-2-chunk-16-left-64.int8.onnx", model / f"{part}.onnx")
    subprocess.run([jdk / "javac", "--release", "11", "-Xlint:-options", "-cp", ENGINE / "engine.jar", "-d", tmp_path, SRC / "Names.java", SRC / "Tape.java", SRC / "Gate.java", SRC / "Words.java", APP / "test" / "Hears.java"], check=True, capture_output=True)
    files = []
    for i, text in enumerate(("Hey Xenio, call me in ten minutes", "Hey Xenio", "I need to go to the radio station, zero to nine", "Hey Siri, play some music")):
        subprocess.run(["say", "-v", "Samantha", "-o", tmp_path / f"{i}.wav", "--data-format=LEI16@16000", text], check=True)
        with wave.open(str(tmp_path / f"{i}.wav")) as w:
            (tmp_path / f"{i}.pcm").write_bytes(bytes(16000) + w.readframes(w.getnframes()) + bytes(96000))
        files.append(tmp_path / f"{i}.pcm")
    for how in ("open", "strict"):
        run = subprocess.run([jdk / "java", "-cp", os.pathsep.join(map(str, (tmp_path, ENGINE / "engine.jar", ENGINE / "engine-mac.jar"))), "local.xenio.app.Hears", model, how, *files], capture_output=True, text=True, timeout=60)
        asked, alone, *others = [line.split(" ") for line in run.stdout.splitlines()]
        assert asked[1] == "true" and float(asked[2]) > 2 and alone[0] != "no" and alone[1] == "false" and [o[0] for o in others] == ["no", "no"], how


def test_the_battery_is_saved_while_the_room_is_quiet(java):
    assert java("gate", "30x100").split(" ") == ["0", "0"]  # silence: nobody looks for the name
    looked, shut = map(int, java("gate", "30x50,4000x10,30x60").split(" "))
    assert looked == 10 + 10 + 14 and shut == 1  # what came just before, the words, a second after them; then it rests again
    hum = int(java("gate", "900x400").split(" ")[0])
    assert hum < 200  # a fan is not somebody who speaks


@pytest.mark.parametrize("text, stays", [
    ("482913 is your OTP for login. Do not share it.", True), ("Your WhatsApp code: 123-456", True), ("PIN - 4821 for your parcel", True), ("the zip code: B7", False), ("Your verification code is 5512", True), ("G-482913 is your Google verification code", True),
    ("One-time password 9921 for your card ending 4412", True), ("Use 771 204 as your login code", True),
    ("Rs 1,250.00 debited from a/c XX4412 on 24-12. Never share your OTP with anyone.", False), ("Meet me at 7, the exam is in room 2041", False), ("Can you review my code before 2026?", False),
])
def test_codes_for_signing_in_never_leave_the_phone(java, text, stays):
    assert java("secret", text) == str(stays).lower()


def test_a_chat_keeps_its_name_when_whatsapp_counts(java):
    assert [java("chat", t) for t in ("Family (3 messages)", "Priya (1 message)", "Batch 2027 (CSE)", "Work (12 new messages) ")] == ["Family", "Priya", "Batch 2027 (CSE)", "Work"]


VOICE = Path.home() / ".local/share/xenio/models" / kokoro.MODEL_DIR


@pytest.mark.skipif(not (ENGINE / "engine-mac.jar").is_file() or not kokoro.available(VOICE), reason="the voice is not here")
def test_the_phones_own_voice_speaks_as_loud_as_the_servers(tmp_path):
    jdk = _jdk()
    subprocess.run([jdk / "javac", "--release", "11", "-Xlint:-options", "-cp", ENGINE / "engine.jar", "-d", tmp_path, SRC / "Speaker.java", SRC / "Words.java", APP / "test" / "Speaks.java"], check=True, capture_output=True)
    subprocess.run([jdk / "java", "-cp", os.pathsep.join(map(str, (tmp_path, ENGINE / "engine.jar", ENGINE / "engine-mac.jar"))), "local.xenio.app.Speaks", VOICE, tmp_path / "out.wav", "Good evening, sir. The gym is in your plan at 6 PM.", "3"], check=True, capture_output=True, timeout=90)
    with wave.open(str(tmp_path / "out.wav")) as w:
        rate, n, raw = w.getframerate(), w.getnframes(), w.readframes(w.getnframes())
    x = [int.from_bytes(raw[i:i + 2], "little", signed=True) / 32768 for i in range(0, len(raw), 2)]
    parts = [math.sqrt(sum(v * v for v in x[i:i + 480]) / 480) for i in range(0, len(x) - 480, 480)]
    speaks = [p for p in parts if p > max(parts) * 0.15]
    assert rate == 24000 and 2.5 < n / rate < 6 and max(map(abs, x)) < 1
    assert voice.LOUD * 0.85 < math.sqrt(sum(p * p for p in speaks) / len(speaks)) < voice.LOUD * 1.1
