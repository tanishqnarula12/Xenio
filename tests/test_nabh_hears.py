"""What you say to XENIO on the phone becomes words (app/integrations/nabh.py): also when the line is busy for a moment."""

import io
import json
import urllib.error
from email.message import Message

import pytest

from app.integrations import nabh
from app.integrations.nabh import SPEECH_BACKUP, SPEECH_MODEL, Nabh, NabhError


class Line:
    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def __call__(self, request, timeout):
        self.asked.append(SPEECH_BACKUP if f"\r\n\r\n{SPEECH_BACKUP}\r\n".encode() in request.data else SPEECH_MODEL)
        now = self.answers.pop(0)
        if isinstance(now, str):
            return io.BytesIO(json.dumps({"text": now, "language": "english"}).encode())
        code, why, wait = now
        headers = Message()
        if wait:
            headers["Retry-After"] = str(wait)
        raise urllib.error.HTTPError("https://x.example", code, "no", headers, io.BytesIO(json.dumps({"error": {"code": why, "message": "no"}}).encode()))


@pytest.fixture
def slept(monkeypatch):
    waits = []
    monkeypatch.setattr(nabh.time, "sleep", waits.append)
    return waits


def test_a_busy_moment_costs_seconds_and_not_your_words(slept):
    line = Line((429, "", 5), "Call me at five.")
    assert Nabh("nbh_x", opener=line).hear(b"x" * 100, "audio/mp4") == "Call me at five."
    assert slept == [5.3] and line.asked == [SPEECH_MODEL] * 2


@pytest.mark.parametrize("trouble", [(429, "MODEL_BUSY", 0), (503, "", 0)])
def test_when_one_model_has_a_problem_the_other_one_hears(slept, trouble):
    line = Line(trouble, "Hello.")
    assert Nabh("nbh_x", opener=line).hear(b"x" * 100, "audio/mp4") == "Hello."
    assert line.asked == [SPEECH_MODEL, SPEECH_BACKUP] and sum(slept) < 1


@pytest.mark.parametrize("answers, asked", [([(429, "", 60)], 1), ([(401, "", 0)], 1), ([(402, "", 0)], 1), ([(429, "", 1)] * 6, 4)])
def test_it_gives_up_when_waiting_would_not_help(slept, answers, asked):
    line = Line(*answers)
    with pytest.raises(NabhError):
        Nabh("nbh_x", opener=line).hear(b"x" * 100, "audio/mp4")
    assert len(line.asked) == asked


@pytest.mark.parametrize("text, heard", [("Xenio, " * 20, ""), ("no no no", "no no no"), ("Yes, send it.", "Yes, send it.")])
def test_a_word_in_a_loop_is_nothing(slept, text, heard):
    assert Nabh("nbh_x", opener=Line(text)).hear(b"x" * 100, "audio/mp4") == heard
