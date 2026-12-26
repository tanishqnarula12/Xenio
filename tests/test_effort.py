"""The Effort slider beside the model: remembered for each model, told to Hermes, and part of every message."""

import asyncio
import json
import subprocess
from types import SimpleNamespace

import pytest

from app.hermes import effort
from app.hermes.models import ModelChoice

GPT, DEEPSEEK, GLM, LLAMA = ("custom:nabh:" + m for m in ("gpt-oss-20b", "deepseek-v4-1-flash", "glm-5-2", "llama-3-70b-instruct"))
NEMOTRON = "openrouter:nvidia/nemotron-3.5-super-vl:free"


class Hermes:
    """``hermes config get/set`` over a dict, as the real one answers (checked against it on 2026-12-26)."""

    def __init__(self, overrides=None):
        self.overrides, self.calls = dict(overrides or {}), []

    def __call__(self, hermes, *args):
        self.calls.append(args)
        if args[0] == "set":
            self.overrides = json.loads(args[2])
        return subprocess.CompletedProcess(args, 0, json.dumps(self.overrides) if args[0] == "get" else "", "")


def test_each_model_takes_an_effort_in_the_way_it_can():
    assert [effort.kind(m) for m in (GPT, DEEPSEEK, GLM, LLAMA, NEMOTRON)] == ["graded", "switch", "own", "none", "graded"]
    assert effort.kind(NEMOTRON, reasoning=False) == "none"  # OpenRouter says it takes none
    assert [effort.hermes_value(NEMOTRON, x, "graded") for x in effort.LEVELS] == ["low", "medium", "high", "xhigh", "max"]
    assert [effort.hermes_value(GPT, x, "graded") for x in effort.LEVELS] == ["low", "medium", "high", "high", "high"]
    assert [effort.hermes_value(DEEPSEEK, x, "switch") for x in effort.LEVELS] == ["none", "high", "high", "high", "high"]
    assert effort.hermes_value(GLM, "ultra", "own") == effort.hermes_value(LLAMA, "ultra", "none") == ""  # nothing it would listen to


def test_hermes_keeps_what_you_set_yourself_for_other_models(tmp_path, monkeypatch):
    hermes = Hermes({"mine/model": "low"})
    monkeypatch.setattr(effort, "_run", hermes)
    (tmp_path / "config.yaml").write_text("agent: {}\n")
    assert effort.write("hermes", tmp_path, tmp_path / "backups", NEMOTRON, "max") is True
    assert hermes.overrides == {"mine/model": "low", "nvidia/nemotron-3.5-super-vl:free": "max"}
    assert len(list((tmp_path / "backups").iterdir())) == 1
    assert effort.write("hermes", tmp_path, tmp_path / "backups", NEMOTRON, "max") is False  # nothing to change: nothing written
    assert effort.write("hermes", tmp_path, tmp_path / "backups", NEMOTRON, "") is True and hermes.overrides == {"mine/model": "low"}


def test_an_effort_hermes_refuses_is_said(tmp_path, monkeypatch):
    monkeypatch.setattr(effort, "_run", lambda h, *a: subprocess.CompletedProcess(a, 0 if a[0] == "get" else 1, "{}", "read-only file"))
    with pytest.raises(effort.EffortError, match="read-only file"):
        effort.write("hermes", tmp_path, tmp_path / "b", GPT, "high")


def test_the_choice_is_kept_for_each_model_and_beside_the_model(tmp_path):
    (tmp_path / "config.yaml").write_text('agent:\n  reasoning_effort: "low"\n')
    c = ModelChoice(tmp_path, fetch=lambda url: {"data": []}, hermes_home=tmp_path)
    assert c.effort(NEMOTRON) == "low" and c.chosen_effort(NEMOTRON) == ""  # what Hermes is set to, until you choose
    assert c.effort(GLM) == "medium"
    c.save_effort(NEMOTRON, "ultra")
    c.save(GPT)
    c.save_effort(GPT, "high")
    assert (c.current(), c.effort(NEMOTRON), c.effort(GPT)) == (GPT, "ultra", "high")
    rows = {m["id"]: m for m in c.catalog()["measured"]}
    assert rows[GPT]["effort"] == "high" and rows[GPT]["thinks"] == "graded" and rows[LLAMA]["thinks"] == "none"
    (tmp_path / "model_choice.json").write_text("[]")  # a broken file is an empty one
    assert c.current("x") == "x" and c.effort(GPT) == "low"


def controller(tmp_path):
    from app.ui.controller import UiController

    switched, published = [], []

    async def set_model(mid):
        switched.append(mid)
    choice = ModelChoice(tmp_path, fetch=lambda url: {"data": []}, hermes_home=tmp_path)
    choice.save(GPT)
    host = SimpleNamespace(model_choice=lambda: choice, _config_model=lambda: "", hermes_home=tmp_path, _hermes=lambda: "hermes", EFFORT_WAIT_S=0.01,
                           orchestrator=SimpleNamespace(hermes=SimpleNamespace(set_model=set_model, preferred_model=GPT)),
                           settings=SimpleNamespace(data_dir=tmp_path), record_system=lambda *a, **k: None,
                           hub=SimpleNamespace(publish=lambda k, d: published.append((k, d))))
    for name in ("models", "choose_effort", "_apply_effort", "_model_in_use", "_effort_note"):
        setattr(host, name, getattr(UiController, name).__get__(host))
    return host, choice, switched, published


def test_moving_the_slider_answers_at_once_and_tells_hermes_only_where_it_ends_up(tmp_path, monkeypatch):
    from app.ui.controller import UiError

    hermes = Hermes()
    monkeypatch.setattr(effort, "_run", hermes)
    host, choice, switched, published = controller(tmp_path)

    async def go():
        host.loop = asyncio.get_running_loop()
        for level in ("medium", "high", "low"):
            out = host.choose_effort({"effort": level})
            assert next(m for m in out["measured"] if m["id"] == GPT)["effort"] == level
        assert not hermes.calls  # the answer did not wait for Hermes
        for _ in range(200):
            await asyncio.sleep(0.01)
            if switched:
                break
    asyncio.run(go())
    assert hermes.overrides == {"gpt-oss-20b": "low"} and [c[0] for c in hermes.calls].count("set") == 1 and switched == [GPT]
    assert published[-1] == ("effort.changed", {"model": GPT, "effort": "low"})
    assert "Low" in host._effort_note()
    choice.save_effort(GPT, "medium")
    assert host._effort_note() == ""
    with pytest.raises(UiError):
        host.choose_effort({"effort": "turbo"})


async def test_the_effort_goes_with_each_message(make_settings):
    from pathlib import Path

    from app.hermes.client import HermesReply
    from app.orchestrator import Orchestrator
    from app.safety.permissions import PermissionGate
    from tests.test_orchestrator import FakeHermes

    hermes = FakeHermes(HermesReply("Forty two."))
    brain = Orchestrator(hermes, PermissionGate(None), Path(make_settings().hermes.workspace))
    await brain.process_text("what is six times seven, and why")
    assert "effort is" not in hermes.messages[-1]
    brain.effort_note = lambda: effort.NOTES["ultra"]
    await brain.process_text("and what is it twice, and why")
    assert hermes.messages[-1].startswith("and what is it twice, and why") and "effort is Ultra" in hermes.messages[-1]
