# The sandbox: what runs where, and its limits

Agents in the War Room write code, install packages and run tests. None of that code was written by XENIO, so none
of it may run with your rights. This page lists every place XENIO starts a program, how each is contained, what
macOS's sandbox does and does not give us, and where this is going.

## The rule

**Code XENIO did not write never runs unprotected.** If the sandbox is not available, the step is refused: it is
never quietly run without it. This holds for every path below marked *sandboxed*, and tests prove it
(`tests/test_foundry_sandbox.py`, `tests/test_engineering_verify.py`).

## Every place XENIO starts a program

Audited 2026-11-14 over `app/foundry/` and `app/engineering/`.

| Where | What runs | Contained how |
|---|---|---|
| `foundry/runtime.py` (agent terminal) | commands an agent asks for | **sandboxed** (`sandbox.run`): no network beyond this Mac, writes only in its task folder, your home folder unreadable, clean environment, limits on time, CPU, memory and processes |
| `engineering/verify.py` (tests) | the project's tests, written by agents | **sandboxed** (`sandbox-exec`): no network beyond this Mac, writes only in the work folder and caches, your home folder unreadable except the language tools themselves, clean environment, limits on time, memory and processes. Refused without a sandbox (fixed 2026-11-14: it used to run anyway). |
| `foundry/deps.py`, `foundry/skills/sources.py` | installing packages, fetching skills | **sandboxed**, network on for that step only, wheels only (no build scripts), npm with `--ignore-scripts`, public registries only |
| `foundry/skills/manager.py` | running a skill's scripts | **sandboxed** |
| `foundry/preview.py` | starting the finished app for you to try | **sandboxed** (`sandbox.spawn`), on a port of this Mac only |
| `engineering/repo.py`, `foundry/engine.py`, `foundry/deps.py` | `git` on the job's own folders | not sandboxed: XENIO's own commands, argument lists (no shell), git hooks switched off (`core.hooksPath=/dev/null`), environment cleaned |
| `engineering/service.py`, `foundry/github_ops.py` | `git push`, `gh pr create`, `gh repo create` | not sandboxed (they must reach GitHub): only on your click or your yes, never forced, hooks off, no token passes through XENIO |
| `engineering/security.py` | `bandit` (static scan) | reads code, does not run it |
| `foundry/toolbox.py`, `foundry/sight.py`, `foundry/deliverables.py` | Apple's `sips`, `avconvert`, `qlmanage`, `textutil` | fixed system programs with argument lists; the files they touch are checked against your safety policy first |
| `foundry/computer.py`, `desktop/safari_script.py` | `osascript` (AppleScript) | fixed scripts; what an agent says is passed as data (`argv`), never as script |
| `foundry/hands.py`, `foundry/vault.py` | XENIO's own Swift helpers | XENIO's code, built from `native/` |
| `foundry/mcp.py` | MCP servers **you** added | not sandboxed, like in every MCP app: they are your programs. They get a clean environment (never XENIO's keys), only you can add one, and an agent's first use in each job asks you. |

## What `sandbox-exec` gives us, and what it does not

XENIO uses macOS's own sandbox (`/usr/bin/sandbox-exec` with a profile written per run).

**It gives:** real, kernel-enforced rules on file reads and writes and on the network, per process tree, at no cost
and with nothing to install. Tests run real escape attempts against it: reading the home folder and `~/.ssh`,
writing outside, symlinks leading out, reaching the internet, inheriting secrets.

**Its limits:**

- **Deprecated, though still used by Apple itself.** Apple marks `sandbox-exec` deprecated and documents neither the
  profile language nor its future. It works on macOS 26, and macOS's own services use the same mechanism.
- **macOS only.** On Linux bubblewrap does this work ([below](#linux)). Windows has no wall here, so nothing runs without your yes ([below](#windows)).
- **No memory limit of its own.** macOS accepts one (`ulimit -v`) and ignores it, so XENIO watches each run itself: see
  the next section.
- **Same user.** The sandboxed process runs as you, inside the rules. Anything the rules allow, it can do.
- **Reads outside the home folder are allowed** (system libraries, `/usr`, `/opt/homebrew`), because language tools
  need them. Nothing secret is kept there by XENIO.
- **`localhost` is reachable**, so a test can talk to a server it started. That also means it could talk to other
  local services on this Mac.

## Memory and processes

A run, with everything it starts counted together, may use **half of this Mac's memory (at least 2 GB, at most 8 GB)** and
**400 processes**. A lesson's code in the coach gets 2 GB and 64. XENIO looks ten times a second and stops all of a run that is
over; its output then ends with a line that says so. (`app/foundry/limits.py`)

- **What belongs to a run is asked of the kernel.** Each run's sandbox rules carry a secret mark, which everything it starts
  inherits and cannot take off. Leaving the process group, or being adopted by `launchd`, does not hide a process.
- **A fork bomb stands still first.** `ulimit -u` puts a ceiling in the kernel on how many processes can be started at all, so it
  cannot outrun the watching.
- **What a run leaves behind is stopped when the run ends.** It would go on without a limit otherwise.
- **Fail closed.** If the limits cannot be set, the command does not start; if a run cannot be watched any more, it is stopped.
- **What it cannot do:** memory is looked at, not walled off, so a run can be over its limit for a tenth of a second. If XENIO itself
  is killed, a preview that is still running is no longer watched.

A big build can need more: `XENIO_SANDBOX_MEMORY_MB=12000` and `XENIO_SANDBOX_PROCESSES=800` in the environment XENIO starts
in. There is no value that switches them off. It costs about 2.5 ms per run and 2% of one core while something runs
(measured on an M-series Mac, 2026-12-26). The tests really run a fork bomb, a memory hog and programs that try to slip away:
`tests/test_sandbox_limits.py`.

## Linux

On Linux the wall is
[bubblewrap](https://github.com/containers/bubblewrap), the sandbox under Flatpak: `sudo apt install bubblewrap` (Fedora: `dnf`,
Arch: `pacman -S`). The rule is the same: **without it XENIO reads and edits, but refuses to run anything.**
(`app/foundry/sandbox_linux.py`; the tests run on Linux in CI)

- The system is read-only. Your home folder, other people's, other drives and `/run` are empty, except for the project and the
  language tools themselves. So the sockets of Docker, LXD, D-Bus, tmux and your SSH agent are not there.
- Own process list (nothing can read another program's environment in `/proc`), own `/tmp`, no capabilities, no new privileges.
- Own network, which reaches only itself. With the network on for a step, it is the computer's, so local servers can be reached.
- The same limits on memory and processes, counted over everything the run started.

**Ubuntu 23.10 and later** forbid what bubblewrap does to programs without an AppArmor profile, and XENIO Code says
`setting up uid map: Permission denied`. This gives the profile to bubblewrap alone (any program may then use it to make a sandbox):

```bash
printf 'abi <abi/4.0>,\ninclude <tunables/global>\nprofile bwrap /usr/bin/bwrap flags=(unconfined) {\n  userns,\n}\n' | sudo tee /etc/apparmor.d/bwrap
sudo apparmor_parser -r /etc/apparmor.d/bwrap
```

**Not there on Linux:** a server that XENIO Code starts in the background cannot be reached from outside its sandbox, so not from
Screenshot or your browser either (the built-in Preview works). Hidden folders are a list: a socket of some other service in an
unusual place could be reached. There is no seccomp filter, so the kernel's whole interface is open to the code.

## Windows

There is no wall on Windows. So the War Room's agents, their skills and the DSA coach's judge do not run code there; they say why. Only XENIO
Code runs commands, and each one that is more than reading asks you first, in Auto mode too. Such a run gets none of your keys or
environment, a home folder of its own, a time limit, and a Job Object: Windows itself then limits its memory and processes, and ends
everything that it started (`app/foundry/bare.py`). That is order, not a sandbox: a command that you allow can read your files.
The next step is an AppContainer, which Windows' own browsers use for the same purpose.

## Where this is going

A replaceable backend, so the same rules can be enforced by something stronger where it exists:

```python
class Sandbox(Protocol):
    def available(self) -> bool: ...
    def run(self, argv, cwd, writable, *, readable, network, timeout, env, limits) -> Result: ...
    def spawn(self, argv, cwd, writable, *, readable, env, limits) -> Process: ...
```

Every caller already goes through `app/foundry/sandbox.py` (and `engineering/verify.py`, to be moved behind it), so
the backend can change without touching them.

| Candidate | For | Notes |
|---|---|---|
| `sandbox-exec` (today) | macOS | as above |
| Apple's Containerization framework (macOS 26) | macOS | a lightweight Linux VM per container: memory and process limits, a separate kernel. Needs the code to run on Linux. |
| Virtualization.framework VM | macOS | the strongest wall, the most cost per run |
| bubblewrap (today) | Linux | [as above](#linux) |
| AppContainer | Windows | no administrator needed; every folder that a run may see has to be opened to it one by one |
| gVisor | Linux | a kernel of its own in between; heavier |
| Docker / OrbStack | both | familiar, but needs a daemon and is heavier than the work it would wrap |

Open items, tracked in [ROADMAP.md](ROADMAP.md): the backend interface, `localhost`
limited to ports the job opened, and moving `verify.py` onto the shared sandbox module.
