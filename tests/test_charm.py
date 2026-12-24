"""The face of the XENIO charm (native/charm/face.hpp). It is plain C++, so it is drawn on this computer; without a compiler these tests are left out."""

import shutil
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1] / "native" / "charm"
N = 31
REST, LISTENING, THINKING, SPEAKING, RINGING, HAPPY, MUSIC, ASLEEP = range(8)


@pytest.fixture(scope="module")
def draw(tmp_path_factory):
    cc = shutil.which("c++")
    if cc is None or subprocess.run([cc, "--version"], capture_output=True).returncode:
        pytest.skip("there is no C++ compiler here")
    out = tmp_path_factory.mktemp("charm") / "try"
    subprocess.run([cc, "-std=c++17", "-O1", "-Wall", "-Wextra", "-Werror", HERE / "try.cpp", "-o", out], check=True, capture_output=True)

    def frames(*looks):
        got = subprocess.run([out], input="\n".join(" ".join(map(str, look)) for look in looks), capture_output=True, text=True, check=True).stdout.split()
        return [bytes.fromhex(line) for line in got]

    return frames


def light(frame):
    return sum(d & 127 for d in frame if not d & 128)


def red(frame):
    return [i for i, d in enumerate(frame) if d & 128 and d & 127]


def test_every_face_is_a_frame_inside_the_round_screen(draw):
    looks = [(m, t / 7, level, 9) for m in range(8) for t in range(0, 200, 3) for level in (0, 0.5, 1, 7)]
    for frame in draw(*looks):
        assert len(frame) == N * N
        assert not any(frame[r * N + c] for r in range(N) for c in range(N) if (r - 15) ** 2 + (c - 15) ** 2 > 15.4 ** 2)


def test_one_red_dot_for_each_thing_that_waits(draw):
    frames = draw(*[(REST, 1, 0, n) for n in (0, 1, 2, 5, 12)])
    assert [len(red(f)) for f in frames] == [0, 1, 2, 5, 5]
    assert len(red(draw((ASLEEP, 1, 0, 2))[0])) == 2 and red(draw((HAPPY, 1, 0, 0))[0]) == []


def test_a_call_is_red_all_round_and_nothing_else_is(draw):
    assert max(len(red(f)) for f in draw(*[(RINGING, t / 10, 0, 0) for t in range(20)])) > 80
    assert all(red(f) == [] for f in draw(*[(m, 1.3, 0.7, 0) for m in (REST, LISTENING, THINKING, SPEAKING, HAPPY, MUSIC, ASLEEP)]))


def test_it_moves_with_the_voice_and_the_song(draw):
    for mood in (LISTENING, SPEAKING, MUSIC):
        quiet, loud = draw((mood, 1.2, 0, 0), (mood, 1.2, 1, 0))
        assert light(loud) > light(quiet) * 1.1, mood


def test_it_blinks_looks_around_and_sleeps_darkly(draw):
    lights = [light(f) for f in draw(*[(REST, t / 30, 0, 0) for t in range(300)])]
    assert min(lights) < 0.5 * max(lights)  # shut for a moment
    assert len({f for f in draw(*[(REST, t * 3.1 + 1, 0, 0) for t in range(12)])}) > 3
    assert light(draw((ASLEEP, 1, 0, 0))[0]) < 0.35 * max(lights)


def test_no_frame_is_a_flash(draw):
    """30 times a second, no more than a small part of the light changes at once."""
    for mood in (REST, THINKING, ASLEEP, HAPPY):
        lights = [light(f) for f in draw(*[(mood, t / 30, 0, 0) for t in range(300)])]
        assert max(abs(a - b) for a, b in zip(lights, lights[1:])) < 0.36 * max(lights), mood
