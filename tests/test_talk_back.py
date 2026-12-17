"""Talk back off (the default in the app): replies are shown, only a question for the user is said."""

from app.voice.assistant import _TALK_BACK, _questions_only


def test_only_the_question_is_said():
    assert _questions_only("Opened the chat.") == ""
    assert _questions_only("Should I delete the chat with Alex? Say yes to go ahead.") == "Should I delete the chat with Alex?"


def test_the_spoken_switch():
    def state(text):
        m = _TALK_BACK.match(text.lower())
        return None if m is None else not (m.group("off") or m.group("stop"))

    assert state("Talk back off.") is False
    assert state("stop talking back") is False
    assert state("turn talk back on") is True
    assert state("talk back on please") is None  # only the plain switch; anything longer is a request
    assert state("open the talk back app") is None


def test_settings_default_is_quiet():
    from app.ui.controller import SETTINGS_DEFAULTS, SETTINGS_SCHEMA

    assert SETTINGS_DEFAULTS["talk_back"] is False and SETTINGS_SCHEMA["talk_back"] is bool
