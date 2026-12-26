"""The command that you paste in Azure Cloud Shell (app/cloud/server/make.sh), against a stand-in for Azure's command line: it makes one server, whatever happened before."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from tests.where import not_on_windows

pytestmark = not_on_windows("the command is for Azure's Cloud Shell, which is bash on Linux")
SCRIPT = (Path(__file__).parents[1] / "app/cloud/server/make.sh").read_text().replace("@KEY@", "ssh-ed25519 AAAAmine xenio-cloud")
INDIA = "Standard_B2ats_v2@centralindia"
KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIHOSTKEYHOSTKEYHOSTKEYHOSTKEYHOSTKEYHOST"
LINE = f"XENIO 20.10.20.30 {KEY}"

AZURE = '''
"""A small world in $AZ_WORLD, changed as Azure changes it."""
import fcntl, json, os, sys, time
a, world = sys.argv[1:], os.environ["AZ_WORLD"]
opt = {a[i]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith("-")}
def change(f):
    with open(world + ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        w = json.load(open(world)); r = f(w)
        with open(world + ".new", "w") as out: json.dump(w, out)
        os.replace(world + ".new", world)
        return w if r is None else r
def on(w):  # what it finished by itself in the meantime
    now = time.time()
    if w.get("deploying") and now > w["deploying"]: w.update(deploying=0, vm=w.get("gives", "Succeeded"))
    if w.get("creating") and now > w["creating"]: w.update(creating=0, vm="Succeeded")
    if w.get("clearing") and now > w["clearing"]: w.update(clearing=0, group="", vm="")
def until(over):
    end = time.time() + 15
    while time.time() < end and not over(change(on)): time.sleep(0.05)
w, head = change(on), " ".join(a[:3])
if head.startswith("vm show"):
    if not w.get("vm"): sys.exit(3)
    print("20.10.20.30" if opt.get("--query") == "publicIps" else w["vm"])
elif head.startswith("vm wait"): until(lambda w: w.get("vm") in ("Succeeded", "Failed"))
elif head == "group show -n":
    if not w.get("group"): sys.exit(3)
    if "--query" in opt: print(w["group"])
elif head == "group create -n":
    if w.get("group") == "Deleting": sys.exit(1)
    change(lambda w: w.update(group="Succeeded"))
elif head == "group delete -n": change(lambda w: w.update(group="", vm="", deploying=0, creating=0))
elif head == "group wait -n": until(lambda w: not w.get("group"))
elif head == "deployment group list": print("vm_deploy_x" if w.get("deploying") else "")
elif head == "deployment group wait": until(lambda w: not w.get("deploying"))
elif head == "provider register -n": pass
elif head == "policy assignment list": print("\\n".join(w.get("places", [])))
elif head.startswith("vm create"):
    what = opt["--size"] + "@" + opt["-l"]
    if w.get("group") != "Succeeded": sys.exit(1)
    if "--validate" in a: sys.exit(0 if what in w["has"] + w.get("says", []) else 1)
    if what in w.get("says", []): sys.exit(1)
    change(lambda w: w.update(vm="Succeeded", made=w.get("made", 0) + 1, where=what))
elif head.startswith("vm run-command invoke"):
    if change(lambda w: w.update(deaf=w.get("deaf", 0) - 1) or w)["deaf"] >= 0: sys.exit(1)
    print("Enable succeeded: \\n[stdout]\\n%s root@xenio\\n\\n[stderr]\\n")
else: sys.exit("unknown: " + " ".join(a))
''' % KEY
FLOCK = '''
import fcntl, sys, time
a = sys.argv[1:]; end = time.time() + (0 if a[0] == "-n" else float(a[1]))
while True:
    try: fcntl.flock(int(a[-1]), fcntl.LOCK_EX | fcntl.LOCK_NB); break
    except OSError:
        if time.time() >= end: sys.exit(1)
        time.sleep(0.05)
'''


@pytest.fixture
def azure(tmp_path):
    for name, code in (("az", AZURE), ("flock", FLOCK)):
        (tmp_path / f"{name}.py").write_text(code)
        (tmp_path / name).write_text(f'#!/bin/sh\nexec "{sys.executable}" -SE "{tmp_path / name}.py" "$@"\n')  # the project's folder may have spaces in its name
        (tmp_path / name).chmod(0o755)
    world = tmp_path / "world.json"
    env = {"PATH": f"{tmp_path}:/usr/bin:/bin", "HOME": str(tmp_path), "AZ_WORLD": str(world), "PAUSE": "0.05"}

    def paste(state: dict | None = None):
        if state is not None:
            world.write_text(json.dumps(state))
        p = subprocess.Popen(["/bin/bash"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
        p.stdin.write(SCRIPT)
        p.stdin.close()
        return p

    def run(state: dict):
        p = paste(state)
        out, err = p.stdout.read(), p.stderr.read()
        p.wait(30)
        return out, err, json.loads(world.read_text())

    run.paste, run.world = paste, world
    return run


@pytest.mark.parametrize("state, made, says", [
    ({}, 1, "Getting your account ready"),
    ({"has": ["Standard_B1s@koreacentral"], "places": ["koreacentral", "southeastasia"]}, 1, "Standard_B1s in koreacentral"),  # a student account has its own regions
    ({"has": ["Standard_B1s@centralindia"], "says": [INDIA]}, 1, "trying the next"),  # it said yes, and then had none
    ({"group": "Succeeded", "vm": "Succeeded"}, 0, "Asking the server"),  # pasted again
    ({"group": "Succeeded", "deploying": 6}, 0, "still making the server"),  # the line dropped on the way
    ({"group": "Succeeded", "vm": "Creating", "creating": 1}, 0, "Asking the server"),
    ({"group": "Succeeded", "deploying": 5, "gives": "Failed"}, 1, "did not work out"),
    ({"group": "Deleting", "vm": "Deleting", "clearing": 4}, 1, "still clearing away"),
    ({"deaf": 3}, 1, "Asking the server"),  # a new server needs a moment before it answers
], ids=lambda v: None)
def test_it_ends_with_one_server_and_one_line(azure, state, made, says):
    now = time.time()
    out, err, world = azure({"has": [INDIA], **{k: now + v if k in ("deploying", "creating", "clearing") else v for k, v in state.items()}})
    assert LINE in out and says in out and world.get("made", 0) == made and world["vm"] == "Succeeded", out + err


def test_nothing_is_left_behind_when_azure_has_none(azure):
    out, _, world = azure({"has": []})
    assert "Nothing was made" in out and "XENIO 20." not in out and not world["group"] and "made" not in world


def test_a_server_that_does_not_answer_gives_no_line(azure):
    out, _, world = azure({"has": [INDIA], "deaf": 99})
    assert "paste the same command again" in out and "XENIO 20." not in out and world["made"] == 1


def test_pasted_twice_at_once_is_one_server(azure):
    first = azure.paste({"has": [INDIA]})
    end = time.time() + 10
    while time.time() < end and not (Path(os.fspath(azure.world.parent)) / ".xenio-cloud.lock").exists():
        time.sleep(0.02)
    second = azure.paste()
    outs = [p.stdout.read() for p in (first, second)]
    assert [p.wait(30) for p in (first, second)] == [0, 0]
    assert all(LINE in o for o in outs) and any("still running from before" in o for o in outs) and json.loads(azure.world.read_text())["made"] == 1
