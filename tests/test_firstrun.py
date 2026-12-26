"""`xenio setup` (app/firstrun.py): one question, and a newcomer's XENIO works, on a free key too."""

import json
import re
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from app import firstrun
from app.firstrun import Brain, SetupError, check_key, env_for, make_app, provider_of, set_up_hermes, write_env
from tests.where import private

ROOT = Path(__file__).resolve().parents[1]
NABH_KEY, OPEN_KEY = "nbh_test_0123456789abcdef", "sk-or-v1-test_0123456789abcdef"  # made up (.gitleaks.toml knows this pattern)


def asker(answers):
    calls = []

    def ask(url, key, payload=None):
        calls.append((url, (payload or {}).get("model")))
        return answers[(payload or {}).get("model")], {}

    ask.calls = calls
    return ask


def test_env_keeps_every_other_line_and_is_private(tmp_path):
    env = tmp_path / ".env"
    env.write_text("# mine\nXENIO_NAME=Friday\nSTT_API_KEY=PASTE_YOUR_KEY_HERE\nSTT_API_KEY=old\n", encoding="utf-8")
    write_env(env, {"STT_API_KEY": "nbh_new", "HERMES_COMMAND": "'/Users/a b/hermes' acp"})
    assert env.read_text(encoding="utf-8").startswith("# mine\nXENIO_NAME=Friday\nSTT_API_KEY=nbh_new\nHERMES_COMMAND=")
    from dotenv import dotenv_values

    assert dotenv_values(env)["HERMES_COMMAND"] == "'/Users/a b/hermes' acp" and "old" not in env.read_text(encoding="utf-8")
    assert private(env, 0o600)
    with pytest.raises(SetupError):
        write_env(env, {"STT_API_KEY": "a\nEVIL=1"})


def test_a_key_is_known_by_its_look():
    assert (provider_of(NABH_KEY), provider_of(f" {OPEN_KEY} "), provider_of("hello")) == ("nabh", "openrouter", "")
    with pytest.raises(SetupError, match="does not look like a key"):
        check_key("hello")


def test_nabhs_paid_and_free_plans_are_told_apart():
    paid, free = firstrun.PAID_NABH, firstrun.FREE_NABH
    assert check_key(NABH_KEY, ask=asker({paid: 200})) == Brain("nabh", NABH_KEY, paid, False)
    for refused in (400, 402, 403, 404):
        assert check_key(NABH_KEY, ask=asker({paid: refused, free: 200})) == Brain("nabh", NABH_KEY, free, True)
    assert not check_key(NABH_KEY, ask=asker({paid: 429, free: 200})).free  # busy is not refused


@pytest.mark.parametrize("status,words", [(0, "internet"), (401, "copy it again"), (402, "no credit"), (500, "try again")])
def test_a_key_that_does_not_work_says_why(status, words):
    with pytest.raises(SetupError, match=words) as nabh:
        check_key(NABH_KEY, ask=asker({firstrun.PAID_NABH: status, firstrun.FREE_NABH: status}))
    with pytest.raises(SetupError, match=words):
        check_key(OPEN_KEY, ask=asker({None: status}), free_models=lambda: [])
    assert NABH_KEY not in str(nabh.value)


def test_openrouter_takes_a_free_model_that_is_really_there():
    ask = asker({None: 200})
    assert check_key(OPEN_KEY, ask=ask, free_models=lambda: ["a/b:free", firstrun.FREE_OPENROUTER]).model == firstrun.FREE_OPENROUTER
    assert check_key(OPEN_KEY, ask=ask, free_models=lambda: ["a/b:free"]).model == "a/b:free"
    assert check_key(OPEN_KEY, ask=ask, free_models=lambda: []).model == firstrun.FREE_OPENROUTER  # the list did not load


def test_the_question(capsys):
    opened, said = [], iter(["what", "2"])
    keys = iter(["nbh_wrong", NABH_KEY])

    def check(key, provider):
        if key != NABH_KEY:
            raise SetupError("Nabh does not accept this key: copy it again, all of it")
        return Brain(provider, key, "gpt-oss-20b", True)

    brain = firstrun.ask_for_key(read=lambda _q: next(said), secret=lambda _q: next(keys), open_page=opened.append, check=check)
    out = capsys.readouterr().out
    assert brain.provider == "nabh" and opened == ["https://nabh.cloud"] and "copy it again" in out
    assert NABH_KEY not in out and NABH_KEY not in repr(brain)
    assert firstrun.ask_for_key(read=lambda _q: "") is None  # Return: later
    pasted = firstrun.ask_for_key(read=lambda _q: NABH_KEY, open_page=opened.append, check=check)  # the key pasted at the first question
    assert pasted.key == NABH_KEY and len(opened) == 1


def test_a_free_key_gives_a_whole_xenio(tmp_path, monkeypatch):
    """Free plan: no cloud speech is asked for, one model answers all, and nothing is reported as missing."""
    from app.config import load_settings
    from app.integrations import nabh
    from app.voice import kokoro

    env = tmp_path / ".env"
    write_env(env, env_for(Brain("nabh", NABH_KEY, "gpt-oss-20b", True)))
    s = load_settings(env_file=env, environ={"XENIO_DATA_DIR": str(tmp_path)})
    monkeypatch.setattr(kokoro, "available", lambda _d: True)
    assert s.voice.stt_engine == "local" and not s.tts.configured and s.problems() == []
    assert s.hermes.vision.provider == "main"
    client = nabh.client(s.hermes.nabh.env())
    sent = []

    class Answer:
        def __enter__(self): return self
        def __exit__(self, *_): return False
        def read(self): return b'{"choices":[]}'

    client._open = lambda request, timeout: sent.append(json.loads(request.data)) or Answer()
    client.post("/chat/completions", {"model": "glm-5-2", "max_tokens": 100, "reasoning": {"enabled": False}, "messages": [{"role": "user", "content": "hi"}]})
    assert sent[0]["model"] == "gpt-oss-20b" and sent[0]["reasoning"] == {"effort": "low"} and sent[0]["max_tokens"] > 500  # it refuses not to think
    for path, payload in (("/embeddings", {"model": "x"}), ("/chat/completions", {"messages": [{"role": "user", "content": [{"type": "image_url"}]}]})):
        with pytest.raises(nabh.NabhError, match="paid Nabh plan"):
            client.post(path, payload)
    assert len(sent) == 1


def test_a_paid_key_and_an_openrouter_key(tmp_path):
    from app.config import load_settings

    env = tmp_path / ".env"
    write_env(env, env_for(Brain("nabh", NABH_KEY, "gpt-oss-20b", True)))
    write_env(env, env_for(Brain("nabh", NABH_KEY, "deepseek-v4-1-flash", False)))  # they recharged and ran it again
    s = load_settings(env_file=env, environ={"XENIO_DATA_DIR": str(tmp_path)})
    assert s.stt.configured and s.tts.configured and s.voice.stt_engine == "cloud" and s.hermes.nabh.only_model == ""
    assert env_for(Brain("openrouter", OPEN_KEY, "a:free", True)) == {"OPENROUTER_API_KEY": OPEN_KEY}


def test_a_copied_example_is_not_a_key(tmp_path):
    from app.config import load_settings

    s = load_settings(env_file=ROOT / ".env.example", environ={"XENIO_DATA_DIR": str(tmp_path)})
    assert not s.stt.api_key and not s.tts.api_key and not s.hermes.nabh.api_key


def test_hermes_gets_the_key_by_file_and_a_model_only_when_it_is_ours(tmp_path):
    ran = []

    def run(cmd, **kw):
        ran.append(cmd)
        assert kw["env"]["HERMES_HOME"] == str(tmp_path)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    brain = Brain("nabh", NABH_KEY, "gpt-oss-20b", True)
    set_up_hermes(brain, ("hermes", "acp"), tmp_path, choose=False, run=run)
    assert not any("model.default" in c for c in ran) and "NABH_API_KEY=" in (tmp_path / ".env").read_text()
    set_up_hermes(brain, ("hermes", "acp"), tmp_path, choose=True, run=run)
    assert ["hermes", "config", "set", "model.default", "gpt-oss-20b"] in ran
    assert not any(NABH_KEY in part for c in ran for part in c)  # a command line can be read by every process
    with pytest.raises(SetupError, match="no such key"):
        set_up_hermes(brain, ("hermes",), tmp_path, True, run=lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, "", "no such key"))


def test_their_own_hermes_keeps_every_letter(tmp_path):
    (tmp_path / "config.yaml").write_text("model:\n  default: x:free\n  provider: openrouter\nproviders:\n  nabh:\n    key_cmd: mine\n", encoding="utf-8")

    def never(*_a, **_k):
        raise AssertionError("their settings were touched")

    for provider in ("nabh", "openrouter"):
        set_up_hermes(Brain(provider, NABH_KEY, "m", False), ("hermes",), tmp_path, choose=False, run=never)
    assert [p.name for p in tmp_path.iterdir()] == ["config.yaml"]


def test_a_set_up_that_stopped_half_way_goes_on_with_the_same_key(tmp_path, monkeypatch):
    monkeypatch.setenv("XENIO_DATA_DIR", str(tmp_path))
    env = tmp_path / ".env"
    assert firstrun.saved_brain(env) is None
    for brain in (Brain("nabh", NABH_KEY, "gpt-oss-20b", True), Brain("nabh", NABH_KEY, firstrun.PAID_NABH, False), Brain("openrouter", OPEN_KEY, firstrun.FREE_OPENROUTER, True)):
        env.unlink(missing_ok=True)
        write_env(env, env_for(brain))
        assert firstrun.saved_brain(env) == brain
    assert firstrun.saved_brain(ROOT / ".env.example") is None


def test_whose_hermes_it_is(tmp_path):
    assert firstrun.hermes_is_ours(tmp_path)  # no model chosen yet
    (tmp_path / "config.yaml").write_text("model:\n  default: gpt-9\n  provider: mine\n", encoding="utf-8")
    assert not firstrun.hermes_is_ours(tmp_path)
    (tmp_path / firstrun.OURS).write_text("")
    assert firstrun.hermes_is_ours(tmp_path)


@pytest.mark.skipif(sys.platform != "darwin", reason="an app for the Dock")
def test_the_app_is_a_door_to_the_real_one(tmp_path):
    bundle = tmp_path / "it's here" / "XENIO Orb.app"
    bundle.mkdir(parents=True)
    app = make_app(bundle, tmp_path / "Applications" / "XENIO.app")
    script = app / "Contents" / "MacOS" / "open-xenio"
    assert subprocess.run(["sh", "-n", str(script)], check=False).returncode == 0 and "XENIO Orb.app" in script.read_text()
    assert make_app(bundle, app) == app  # again: replaced
    other = tmp_path / "Other.app"
    other.mkdir()
    with pytest.raises(SetupError, match="another app"):
        make_app(bundle, other)


def test_only_models_with_a_key_are_offered(tmp_path):
    from app.hermes.models import ModelChoice

    def choice(have, only=""):
        return ModelChoice(tmp_path, fetch=lambda _u: {"data": []}, hermes_home=tmp_path, providers=lambda: have, only_nabh=only)

    ids = {m["id"] for m in choice({"nabh"}, "gpt-oss-20b").catalog()["measured"]}
    assert ids == {"custom:nabh:gpt-oss-20b"}
    assert all(m["provider"] == "OpenRouter" for m in choice({"openrouter"}).catalog()["measured"])
    assert choice({"openrouter"}).next_after("openrouter:nvidia/nemotron-3.5-super-vl:free").startswith("openrouter:")


# ---- the installer itself -------------------------------------------------------------------------------------------------

def test_the_scripts_parse_and_start_only_when_whole():
    for name in ("install.sh", "bin/xenio"):
        assert subprocess.run(["sh", "-n", str(ROOT / name)], check=False).returncode == 0
    text = (ROOT / "install.sh").read_text(encoding="utf-8")
    assert text.rstrip().endswith('main "$@"')  # a download cut half way runs nothing
    assert "sudo " not in re.sub(r"#.*|without sudo", "", text)


def test_the_installer_knows_its_words(tmp_path):
    env = {"HOME": str(tmp_path), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"}
    out = subprocess.run(["sh", str(ROOT / "install.sh"), "--help"], capture_output=True, text=True, env=env, check=False)
    assert out.returncode == 0 and "--code-only" in out.stdout and "--uninstall" in out.stdout
    out = subprocess.run(["sh", str(ROOT / "install.sh"), "--nonsense"], capture_output=True, text=True, env=env, check=False)
    assert out.returncode == 1 and "unknown option" in out.stderr


def test_a_project_with_its_own_app_folder_is_not_run_as_xenio(tmp_path):
    (tmp_path / "app").mkdir()
    for name in ("__init__", "main", "__main__"):
        (tmp_path / "app" / f"{name}.py").write_text("print('THE WRONG CODE')\n")
    if not (ROOT / ".venv/bin/python").exists():
        pytest.skip("no .venv here (CI installs into its own Python)")
    for words in (["code", "--version"], *([["--version"]] if sys.platform == "darwin" else [])):
        out = subprocess.run([str(ROOT / "bin/xenio"), *words], cwd=tmp_path, capture_output=True, text=True, check=False)
        assert out.returncode == 0 and "WRONG" not in out.stdout and "XENIO" in out.stdout
