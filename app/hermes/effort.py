"""How hard XENIO thinks: the Effort slider beside the model (Low, Medium, High, Extra, Ultra), remembered for each model.

Two things change with it, so that it does something on every model:

* **the thinking itself.** Hermes keeps an effort for each model (``agent.reasoning_overrides`` in its config.yaml) and passes it on with every
  request. It is written with ``hermes config set`` after a backup, never by hand, and read when a conversation's agent is built, so choosing the same
  model again (``set_model``) puts it to work without losing the conversation.
* **the way of working.** Low, Extra and Ultra also add one line to each message: answer straight away, or take the time to check. This is all that a
  model has which thinks as long as it likes, or not at all.

What a model does with an effort was measured on 2026-12-26 with one hard question (Nabh): GPT-OSS thinks 1,100 tokens on Low and 9,000 on High.
DeepSeek and GLM think as long as they like on every level, but DeepSeek can be told not to think at all, and that is its Low.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import time
from pathlib import Path

from app.hermes.models import provider_model

LEVELS = ("low", "medium", "high", "extra", "ultra")
DEFAULT = "medium"
KEY = "agent.reasoning_overrides"
HERMES = {"low": "low", "medium": "medium", "high": "high", "extra": "xhigh", "ultra": "max"}  # Hermes brings these down to what a model takes
NOTES = {
    "low": "(XENIO: effort is Low. Answer straight away, in as few words and steps as the request allows.)",
    "extra": "(XENIO: effort is Extra. Think it through before you answer, and check the facts that matter.)",
    "ultra": "(XENIO: effort is Ultra. Take all the time you need: look at it from more than one side, look up what you are not sure of, check your "
             "answer against the request before you give it, and correct it if something is off. Say the result, not how you checked it.)",
}


def kind(model_id: str, reasoning: bool | None = None) -> str:
    """How a model takes an effort: "graded" (thinks longer with each level), "switch" (thinks or does not), "own" (thinks as long as it likes) or
    "none" (never thinks first). ``reasoning``: what OpenRouter's list says about this model, None when it is not known."""
    provider, name = provider_model(model_id)
    if provider == "openrouter":
        return "none" if reasoning is False else "graded"
    if name.startswith("gpt-oss"):
        return "graded"
    if name.startswith("deepseek"):
        return "switch"
    return "none" if name.startswith("llama") else "own"


def standing(how: str, hermes_effort: str) -> str:
    """The level a model works on before you choose one: Hermes' own setting, for the models that follow it."""
    if how != "graded":
        return DEFAULT
    return {"none": "low", "minimal": "low", "low": "low", "high": "high", "xhigh": "extra", "max": "ultra", "ultra": "ultra"}.get(hermes_effort.lower(), DEFAULT)


def hermes_value(model_id: str, level: str, how: str) -> str:
    """What Hermes is told for this level, or "" when nothing should be sent for this model."""
    if how in ("none", "own"):
        return ""
    if how == "switch":
        return "none" if level == "low" else "high"
    if provider_model(model_id)[0] == "nabh":  # GPT-OSS knows three levels; Nabh does not bring the others down
        return level if level in ("low", "medium", "high") else "high"
    return HERMES[level]


class EffortError(Exception):
    pass


def _run(hermes: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([hermes, "config", *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)


def read(hermes: str) -> dict[str, str]:
    """Hermes' effort for each model, yours included."""
    done = _run(hermes, "get", KEY, "--json")
    try:
        value = json.loads((done.stdout or "").strip())
    except ValueError:
        return {}
    return {str(k): str(v) for k, v in value.items()} if isinstance(value, dict) else {}


def write(hermes: str, hermes_home: Path, backup_dir: Path, model_id: str, value: str) -> bool:
    """One model's effort in Hermes' config, beside those that are there. True when it had to change."""
    _provider, name = provider_model(model_id)
    now = read(hermes)
    wanted = {k: v for k, v in now.items() if k != name} | ({name: value} if value else {})
    if wanted == now:
        return False
    config = hermes_home / "config.yaml"
    if config.is_file():
        backup_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(config, backup_dir / f"hermes-config-{time.strftime('%Y%m%d')}-effort.yaml")  # one a day: a slider is moved often
    done = _run(hermes, "set", KEY, json.dumps(wanted))
    if done.returncode != 0:
        raise EffortError((done.stderr or done.stdout or "").strip()[:200] or "Hermes did not take it")
    return True


__all__ = ["DEFAULT", "LEVELS", "NOTES", "EffortError", "hermes_value", "kind", "read", "standing", "write"]
