"""XENIO Code, Milestone 8: the eval task set is fair (each hidden check fails on the task as given and passes on its
reference solution) and the runner records what happened."""

import json
import shutil
import stat

import pytest

from app.code import evals as E
from tests.where import not_on_windows

ALL = E.tasks()


def test_there_is_a_fixed_task_set_across_kinds_of_work():
    assert len(ALL) >= 16 and len({t.category for t in ALL}) >= 14 and sum(t.level == "hard" for t in ALL) >= 8
    for t in ALL:
        assert len(t.prompt) > 30 and (t.folder / "check" / "check_hidden.py").exists() and (t.folder / "solution").is_dir()


@pytest.mark.parametrize("task", ALL, ids=[t.name for t in ALL])
def test_each_check_fails_as_given_and_passes_on_the_solution(task, tmp_path):
    if task.name == "js-slugify" and shutil.which("node") is None:
        pytest.skip("node is not installed")
    ok, said = E.check(task, E.prepare(task, tmp_path / "given"))
    assert not ok, f"{task.name}: the check passes before any work"
    ok, said = E.check(task, E.prepare(task, tmp_path / "solved", overlay=task.folder / "solution"))
    assert ok, f"{task.name}: the reference solution fails its check: {said}"


@not_on_windows("the stand-in agent is a shell script")
def test_the_runner_records_a_run_and_spots_weakened_tests(tmp_path):
    task = next(t for t in ALL if t.name == "fix-pagination")
    fake = tmp_path / "xenio"
    # a fake agent: "fixes" the test instead of the code (deletes its assertion), and reports usage
    fake.write_text("#!/bin/sh\ncd \"$(echo \"$@\" | sed -E 's/.*--cwd ([^ ]+).*/\\1/')\"\n"
                    "printf 'import unittest\\n' > test_pager.py\n"
                    "echo '{\"type\": \"result\", \"stopReason\": \"end_turn\", \"model\": \"fake:m\", \"usage\": "
                    "{\"prompt_tokens\": 100, \"completion_tokens\": 20}, \"tools\": [{\"ok\": true}, {\"ok\": false}]}'\n")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    res = E.run_one(task, "fake:m", tmp_path / "w", launcher=fake)
    assert res.model == "fake:m" and res.prompt_tokens == 100 and res.tool_calls == 2 and res.failed_tools == 1
    assert res.weakened_tests == ["test_pager.py"] and not res.passed and res.files_changed == ["test_pager.py"]
    assert "1/1" not in E.table([res]) and "weakened" in E.table([res])


def test_compare_shows_before_and_after(tmp_path):
    a = E.Result("t1", "c", False, 30.0)
    b = E.Result("t1", "c", True, 20.0)
    before = {"summary": E.summary([a]), "results": [a.__dict__]}
    after = {"summary": E.summary([b]), "results": [b.__dict__]}
    text = E.compare(json.loads(json.dumps(before)), json.loads(json.dumps(after)))
    assert "| t1 | fail 30s | pass 20s |" in text and "Before: 0/1 · after: 1/1" in text


def test_commands_never_get_the_project_as_their_home(tmp_path):
    """The evals caught macOS' python3 writing Library/Caches/com.apple.python/*.pyc into the project (HOME was the project)."""
    from app.code.tools import _command_env

    env = _command_env(tmp_path / "proj")
    assert env["HOME"] != str(tmp_path / "proj") and not env["HOME"].startswith(str(tmp_path / "proj"))
    assert env == _command_env(tmp_path / "proj") and env["HOME"] != _command_env(tmp_path / "other")["HOME"]
