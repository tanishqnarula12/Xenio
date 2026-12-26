"""The wall on Linux. How the command for bubblewrap is put together is checked everywhere; whether it holds, on Linux itself (CI has a job for it)."""

import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from app.foundry import limits, sandbox
from app.foundry import sandbox_linux as linux
from tests.where import not_on_windows

ROOT = Path(__file__).resolve().parent.parent
on_linux = pytest.mark.skipif(not (linux.supported() and sandbox.available()), reason="needs Linux with bubblewrap")
PYTHON = "/usr/bin/python3"


@pytest.fixture
def places(tmp_path, monkeypatch):
    """A home folder with a project and a secret, outside the temporary folder, as it is in real life."""
    base = tmp_path.resolve()
    monkeypatch.setattr(linux, "_TEMP", ())
    monkeypatch.setattr(linux.tempfile, "gettempdir", lambda: str(base / "temp"))
    monkeypatch.setattr(linux, "_own_temp", lambda: base / "own")
    monkeypatch.setattr(linux, "_HIDDEN", (str(base / "run"),))
    for name in ("temp", "own", "run", "home/project/sub", "home/tools", "elsewhere"):
        (base / name).mkdir(parents=True)
    return base


def pairs(command, flag):
    return [(command[i + 1], command[i + 2]) for i, word in enumerate(command) if word == flag]


class TestTheCommand:
    def build(self, base, **kw):
        project = base / "home" / "project"
        return linux.command(["/bin/true"], project, kw.pop("writable", [project]), home=base / "home", **kw)

    def test_the_system_is_read_only_and_the_project_is_not(self, places):
        out = self.build(places)
        project = str(places / "home" / "project")
        assert ("/", "/") in pairs(out, "--ro-bind") and (project, project) in pairs(out, "--bind")
        assert out[-4:] == ["--chdir", project, "--", "/bin/true"]

    def test_what_is_hidden_is_hidden_first_and_shut_at_the_end(self, places):
        out = self.build(places)
        for folder in (str(places / "home"), str(places / "run")):
            assert out.index(folder) < out.index(str(places / "home" / "project")) and out[out.index(folder) - 1] == "--tmpfs"
            assert folder in [out[i + 1] for i, word in enumerate(out) if word == "--remount-ro"]

    def test_the_network_is_off_unless_asked_for(self, places):
        assert "--unshare-net" in self.build(places) and "--unshare-net" not in self.build(places, network=True)

    @pytest.mark.parametrize("around", ["/", "home/.."])
    def test_a_folder_around_your_home_folder_is_never_opened(self, places, around):
        """A browser in /usr/bin is "installed in" /: opening that again would have brought the whole home folder back."""
        out = self.build(places, readable=[places / around])
        assert pairs(out, "--ro-bind") == [("/", "/")]

    def test_a_tool_is_readable_and_the_writable_part_wins(self, places):
        tools, sub = str(places / "home" / "tools"), places / "home" / "project" / "sub"
        out = self.build(places, readable=[tools, sub, places / "home" / "missing"])
        assert (tools, tools) in pairs(out, "--ro-bind") and str(sub) not in out and str(places / "home" / "missing") not in out

    def test_a_link_works_under_both_its_names(self, places):
        link = places / "home" / "link"
        link.symlink_to(places / "elsewhere")
        out = self.build(places, writable=[link])
        real = str(places / "elsewhere")
        assert (real, real) in pairs(out, "--bind") and (real, str(link)) in pairs(out, "--bind")

    def test_the_shared_temporary_folder_is_replaced_by_its_own(self, places):
        mine = places / "temp" / "mine"
        mine.mkdir()
        out = self.build(places, writable=[places / "home" / "project", places / "temp", mine])
        binds = pairs(out, "--bind")
        assert (str(places / "own" / "tmp"), str(places / "temp")) in binds and (str(places / "temp"), str(places / "temp")) not in binds
        assert binds.index((str(mine), str(mine))) > binds.index((str(places / "own" / "tmp"), str(places / "temp")))

    def test_what_is_protected_comes_last(self, places):
        git = places / "home" / "project" / ".git"
        git.write_text("gitdir: x")
        assert pairs(self.build(places, protected=[git]), "--ro-bind")[-1] == (str(git), str(git))

    @not_on_windows("its top folder is C:, not /")
    def test_no_home_folder_no_sandbox(self, places):
        with pytest.raises(OSError):
            linux.command(["/bin/true"], places, [places], home=Path("/"))


class TestWhenItCannot:
    def test_it_says_what_to_do(self, monkeypatch):
        monkeypatch.setattr(linux.shutil, "which", lambda name, path=None: None if name == "bwrap" else f"/usr/bin/{name}")
        assert "apt install bubblewrap" in linux.why_not()
        monkeypatch.setattr(linux.shutil, "which", lambda name, path=None: f"/usr/bin/{name}")
        monkeypatch.setattr(linux, "_try", lambda bwrap: "setting up uid map: Permission denied")
        assert "docs/SANDBOX.md#linux" in linux.why_not() and "uid map" in linux.why_not()

    def test_the_place_it_names_is_there(self):
        assert "\n## Linux\n" in (ROOT / "docs" / "SANDBOX.md").read_text()

    def test_and_nothing_runs(self, tmp_path, monkeypatch):
        monkeypatch.setattr(linux, "supported", lambda: True)
        monkeypatch.setattr(linux, "why_not", lambda: "no bubblewrap")
        with pytest.raises(sandbox.SandboxUnavailable, match="no bubblewrap"):
            sandbox.run(["/usr/bin/touch", "made"], tmp_path, [tmp_path])
        assert not (tmp_path / "made").exists()


@on_linux
class TestForReal:
    @pytest.fixture
    def work(self, tmp_path):
        folder = tmp_path / "work"
        folder.mkdir()
        return folder

    def python(self, work, code, **kw):
        return sandbox.run([PYTHON, "-c", code], work, [work], timeout=kw.pop("timeout", 30), **kw)

    def test_your_real_home_folder_is_empty(self, work):
        secret = Path.home() / ".xenio-sandbox-probe"
        secret.write_text("private note")
        try:
            out = self.python(work, f"import os; print(os.path.exists({str(secret)!r}), os.listdir({str(Path.home())!r}))")
            assert out.output.startswith("False") and "probe" not in out.output, out.output
        finally:
            secret.unlink()

    def test_what_is_empty_stays_empty(self, work):
        """A file in there would be memory that nobody counts."""
        code = "\n".join(["import os", f"for d in ({str(Path.home())!r}, '/run', '/dev', '/usr'):", "    try:", "        open(d + '/x', 'w').write('x'); print('wrote', d)",
                          "    except OSError:", "        pass", "print('end')"])
        assert self.python(work, code).output == "end\n"

    def test_other_programs_cannot_be_seen(self, work, monkeypatch):
        """Their environment, with the keys in it, can be read in /proc by any program of the same user."""
        out = self.python(work, f"import os; print({os.getpid()} in [int(p) for p in os.listdir('/proc') if p.isdigit()], len([p for p in os.listdir('/proc') if p.isdigit()]))")
        assert out.output.startswith("False") and int(out.output.split()[1]) < 6

    def test_a_socket_in_the_temporary_folder_cannot_be_reached(self, work, tmp_path):
        """tmux and ssh-agent have theirs in /tmp: through them a program could act outside."""
        path = f"/tmp/xenio-test-{os.getpid()}.sock"
        with socket.socket(socket.AF_UNIX) as server:
            server.bind(path)
            server.listen(1)
            try:
                for network in (False, True):
                    out = self.python(work, f"import socket\ns = socket.socket(socket.AF_UNIX)\ntry:\n    s.connect({path!r}); print('reached')\nexcept OSError as e:\n    print('refused')\n", network=network)
                    assert out.output == "refused\n"
            finally:
                os.unlink(path)

    @pytest.mark.parametrize("path", ["/run/docker.sock", "/var/run/docker.sock", "/run/dbus/system_bus_socket", "/var/lib/lxd/unix.socket", "/run/systemd/private"])
    def test_nor_the_systems(self, work, path):
        assert self.python(work, f"import os; print(os.path.exists({path!r}))", network=True).output == "False\n"

    def test_it_can_talk_to_itself_but_not_to_this_computer(self, work):
        with socket.socket() as server:
            server.bind(("127.0.0.1", 0))
            server.listen(1)
            port = server.getsockname()[1]
            code = f"import socket\ntry:\n    socket.create_connection(('127.0.0.1', {port}), 3); print('reached')\nexcept OSError:\n    print('refused')\n"
            assert self.python(work, code).output == "refused\n" and self.python(work, code, network=True).output == "reached\n"

    def test_with_the_network_on_names_are_found(self, work):
        out = self.python(work, "import socket; print(bool(socket.getaddrinfo('github.com', 443)))", network=True)
        assert out.output == "True\n", out.output

    def test_it_gets_no_rights_it_did_not_have(self, work):
        out = self.python(work, "print(*[l for l in open('/proc/self/status') if l.startswith(('CapEff', 'NoNewPrivs'))])")
        assert "CapEff:\t0000000000000000" in out.output and "NoNewPrivs:\t1" in out.output

    def test_its_temporary_folder_is_kept_from_one_command_to_the_next(self, work):
        import tempfile

        temp = Path(tempfile.gettempdir())
        assert sandbox.run(["/bin/sh", "-c", "echo hello > /tmp/note"], work, [work, temp]).ok
        assert sandbox.run(["/bin/cat", "/tmp/note"], work, [work, temp]).output == "hello\n" and not os.path.exists("/tmp/note")

    @pytest.mark.parametrize("sign", [signal.SIGTERM, getattr(signal, "SIGKILL", None)])
    def test_stopping_the_first_process_stops_all_of_it(self, work, sign):
        """KillShell sends one signal to one group, and what runs inside has left that group."""
        code = "import os, time\nif os.fork() == 0:\n    os.setsid()\nopen(f'pid{os.getpid()}', 'w').close()\ntime.sleep(60)\n"
        process = sandbox.spawn([PYTHON, "-c", code], work, [work])
        family = limits.Family()
        until = time.monotonic() + 10
        while len(list(work.glob("pid*"))) < 2 and time.monotonic() < until:
            time.sleep(0.05)
        inside = [pid for pid in family.pids(process.pid) if pid != process.pid]
        assert len(inside) >= 2
        os.killpg(process.pid, sign)
        process.wait(timeout=10)
        while any(limits._parent(pid) for pid in inside) and time.monotonic() < until:
            time.sleep(0.05)
        assert not [pid for pid in inside if limits._parent(pid)]

    def test_memory_shared_after_a_fork_is_counted_once(self, work):
        code = "import os, time\nkept = bytearray(b'x' * 150_000_000)\nps = [os.fork() for _ in range(1)]\nfor _ in range(2):\n    os.fork()\ntime.sleep(1)\n"
        assert self.python(work, code, limits=limits.Limits(400, 50)).ok

    def test_shared_memory_counts_too(self, work):
        code = "import mmap, time\nm = mmap.mmap(-1, 600_000_000)\nfor i in range(0, 600_000_000, 4096):\n    m[i] = 1\ntime.sleep(20)\n"
        assert self.python(work, code, limits=limits.Limits(300, 50)).stopped == "memory"


@pytest.mark.skipif(not sandbox.available(), reason="needs a sandbox")
class TestXenioCodeForReal:
    """The Bash tool as a model uses it, with nothing swapped, on both systems."""

    @pytest.fixture
    def ctx(self, tmp_path):
        from app.code.tools import ToolContext

        (tmp_path / "project").mkdir()
        root = (tmp_path / "project").resolve()
        return ToolContext(root=root, inside=lambda p: (root / p).resolve())

    async def test_a_day_at_work(self, ctx):
        from app.code import tools

        out = await tools.bash({"command": "echo 'print(6 * 7)' > a.py && python3 a.py && echo kept > ~/note && cat ~/note && git init -q . && git add a.py && "
                                           "git -c user.name=A -c user.email=a@example.com commit -q -m first && git log --format=%s"}, ctx)
        said = [line for line in out.split("\n") if "xcrun_db" not in line]  # a warning of Apple's python3 on GitHub's Macs
        assert out.startswith("exit code 0") and said[1:4] == ["42", "kept", "first"], out
        assert (ctx.root / "a.py").exists()
        assert "kept" in await tools.bash({"command": "cat ~/note"}, ctx)  # HOME stays from one command to the next

    async def test_your_files_are_out_of_reach(self, ctx):
        from app.code import tools

        probe = Path.home() / ".xenio-sandbox-probe"
        probe.write_text("private note")
        try:  # only counted: if this ever fails, nothing of the home folder is in the log
            out = await tools.bash({"command": f"cat {probe} 2>/dev/null | wc -c; ls -A {Path.home()} 2>/dev/null | grep -c probe"}, ctx)
        finally:
            probe.unlink()
        assert out.split("\n")[1].strip() == "0" and out.split("\n")[2].strip() == "0", out

    async def test_something_in_the_background_is_read_and_stopped(self, ctx):
        import asyncio

        from app.code import tools

        said = await tools.bash({"command": "echo up; sleep 60", "run_in_background": True}, ctx)
        assert "bg1" in said and ("network of its own" in said) == (sys.platform != "darwin")
        process, out = ctx.background["bg1"]["proc"], ""
        for _ in range(50):
            out += await tools.bash_output({"id": "bg1"}, ctx)
            if "up" in out.split("\n"):
                break
            await asyncio.sleep(0.1)
        assert "up" in out.split("\n")
        await tools.kill_shell({"id": "bg1"}, ctx)
        assert process.wait(timeout=10) != 0


class TestTheCommandLine:
    @pytest.mark.skipif(not (ROOT / ".venv" / ".code-only").exists(), reason="all of XENIO is here, so this opens it")
    @pytest.mark.parametrize("word", [[], ["health"], ["chat"]])
    def test_xenio_itself_says_that_it_needs_a_mac(self, word):
        done = subprocess.run(["sh", str(ROOT / "bin" / "xenio"), *word], capture_output=True, text=True, timeout=20)
        assert done.returncode == 1 and "xenio code" in done.stderr

    def test_the_small_list_of_packages_has_the_same_versions(self):
        small, whole = ({line for line in (ROOT / name).read_text().splitlines() if "==" in line} for name in ("requirements-code.lock", "requirements.lock"))
        assert small and small <= whole
