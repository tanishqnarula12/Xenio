# XENIO Code: the plan

A coding agent in the terminal (`xenio code`) and in VS Code, at Claude Code's level of features: tool calling, sub-agents,
permission modes, hooks, slash commands, memory, checkpoints, MCP, headless mode. Written 2026-12-05. This replaces
section 3 of `docs/HARNESS_PLAN.md` and builds on its sections 1 and 4.

## How the parts fit (the user's architecture note, 2026-12-05)

XENIO Code owns its specialised coding loop. The War Room owns general task orchestration, and the Meeting Manager owns
meeting lifecycle and intelligence. They talk through defined interfaces and can hand work to each other. For example,
in a meeting: "Xenio, implement the dashboard changes we just agreed on." The Meeting Manager creates a verified task with
the transcript context. The War Room coordinates it. XENIO Code makes the repository changes. Mission Control shows the
diff and the approval. The Meeting Manager records the outcome.

## The one decision: XENIO's own engine, not Hermes

XENIO's chat runs on Hermes (ACP). For coding, XENIO Code runs **its own agent loop**, because:
- **Speed.** Measured 2026-12-05: every Nabh model sits at about 5.5 s for a trivial turn inside Hermes, mostly reading
  Hermes' large prompt. A lean coding prompt with cached files is faster on the same models.
- **Control.** Claude Code's feel comes from the tools' exact behaviour: exact-match edits, diffs you accept, permission
  modes, sub-agents with their own context. Those have to be ours, not a general assistant's.
- **Most of it already exists** in XENIO: `app/foundry/runtime.py` has a native tool-calling loop with read/edit/write/
  grep/terminal, a file cache, step summaries and a budget; `app/foundry/sandbox.py` has the macOS sandbox; `app/safety`
  has the policy; `app/foundry/mcp.py` is an MCP client; `XENIO.md` project memory is built; the model picker
  (`app/hermes/models.py`) knows the measured models.

The engine is Python, one per workspace, spoken to over **stdio with JSON-RPC**, in the shape of ACP (Agent Client
Protocol). The terminal UI and the VS Code extension are two faces of the same engine, and any ACP editor (Zed, and VS Code
ACP clients) can use it too. It does not need Mission Control running. When XENIO is running, it can also use the orb,
memory and the War Room.

```
            ┌──────────── xenio code (terminal UI) ───────────┐
you ──────► │                                                  │
            ├──────── VS Code extension (TypeScript) ─────────┤──stdio JSON-RPC──► engine (Python, per workspace)
            └──────── any ACP editor (Zed, …) ────────────────┘                     │  agent loop, tools, policy,
                                                                                     │  sandbox, sub-agents, hooks
                                                                                     └──► models (OpenRouter / Nabh)
```

## What "Claude Code level" means here, feature by feature

| Area | What XENIO Code does | Exists today |
|---|---|---|
| Tools | Read (line ranges, unchanged files not re-sent), Edit (exact text, must match once), MultiEdit, Write, Glob, Grep (ripgrep), Bash (timeout, background, sandbox), WebFetch, WebSearch, TodoWrite, AskUser, NotebookEdit | most, in `runtime.py`/`webtools.py` |
| Parallel tools | independent reads and searches run at once | no |
| Sub-agents | a `Task` tool: a child loop with its own context and limited tools, returning only its conclusion; several in parallel; definitions in `.xenio/agents/*.md` (name, description, tools, model) | no |
| Permission modes | ask (default), accept edits, plan (read-only until you approve the plan), and allow/deny rules such as `Bash(npm test:*)` in settings | the policy exists; modes no |
| Hooks | shell commands on PreToolUse, PostToolUse, UserPromptSubmit, Stop | no |
| Memory | `XENIO.md` in the project (also reads `CLAUDE.md`/`AGENTS.md`), `~/.xenio/XENIO.md` for you, `@file` imports | project part built |
| Context | automatic compaction before the window fills (no-model step summary first), token and cost count, `/compact` | summaries built |
| Slash commands | `/init` `/clear` `/compact` `/model` `/review` `/cost` `/resume` `/agents` `/permissions`, plus your own in `.xenio/commands/*.md` | no |
| Sessions | resume, continue the last one, fork | no |
| Checkpoints | a snapshot before each turn's edits; `/rewind` (code, chat or both) | no |
| MCP | MCP servers per project or for you | client exists |
| Headless | `xenio code -p "…" --output-format text\|json\|stream-json` for scripts and CI | no |
| Interrupt and steer | Esc stops; typing while it works steers the same task | steering exists in XENIO |
| Models | the measured picker: OpenRouter free models and Nabh, switch with `/model`, automatic switch when one stops working | built today |

**What the editor adds (VS Code):** a chat panel in the sidebar; every edit as a diff you Accept or Reject, through VS
Code's own edits (Cmd+Z undoes them); "fix this" means your selection; `@file` and `@selection` mentions; tools only an
editor has: the Problems panel (diagnostics), go to definition, find references, rename a symbol; the terminal; a status
bar item with the model and mode.

## Honest limit

The harness can match Claude Code feature for feature. How well it codes still depends on the model. The free and Nabh
models measured here call tools correctly, but they're not Claude. That's why every milestone is measured on a fixed task
set (section 4 of HARNESS_PLAN), and why the model picker is first-class.

## Milestones (each with tests and a real measured run before the next)

1. **Engine core.** The stdio JSON-RPC engine: a streaming agent loop with parallel tool calls and interrupt; the tool
   set with exact-edit semantics; permission modes and rules; sessions and resume; `XENIO.md`; compaction; headless
   `xenio code -p`.
2. **Terminal UI (`xenio code`).** Streaming text, a card per tool call, diff previews, approvals (yes, always, no), Esc
   to stop, `/model` and the built-in slash commands, `@file` mentions. Installed as the `xenio` command.
3. **Sub-agents and planning.** The `Task` tool (parallel, own context, limited tools), `.xenio/agents/`, TodoWrite shown
   live, and plan mode.
4. **Extending it.** Hooks, custom slash commands, skills, MCP servers, settings in three layers (you, project, local).
5. **Safety net and reach.** Checkpoints and `/rewind`, background Bash, WebFetch and WebSearch.
6. **VS Code extension.** The panel, diffs with Accept/Reject, selection and `@` mentions, diagnostics and language-server
   tools, terminal, status bar. The same engine, spawned over stdio.
7. **Team mode.** Send a job to the War Room from the CLI or VS Code and get one diff back; approvals on the orb.
8. **Evals and release.** The fixed task set before and after; `pipx`/Homebrew for the CLI; a VSIX for the VS Code
   Marketplace and Open VSX, with XENIO's logo.

## Layout

```
app/code/                   the engine (Python)
  server.py                 stdio JSON-RPC (ACP-shaped): initialize, session/new|load|prompt|cancel|set_model|set_mode
  loop.py                   the agent loop: stream, parallel tools, interrupt, steer, compaction
  tools/                    read, edit, multiedit, write, glob, grep, bash, web, todo, task (sub-agents), ask, notebook
  permissions.py            modes and allow/deny rules, on top of app/safety/policy.py
  hooks.py, commands.py, agents.py, memory.py, checkpoints.py, sessions.py
app/code/cli.py             `xenio code`: terminal UI (rich + prompt_toolkit), and headless -p
vscode/                     the extension (TypeScript): panel, diffs, editor tools, engine process
```


## Progress

**Milestone 1 (engine core), built 2026-12-05.** `app/code/`:
- **`protocol.py`:** JSON-RPC 2.0 over stdio. Strict params per method (unknown keys, wrong types and bools-as-numbers
  are refused before anything runs), request ids, notifications that never get an answer, cancellation with
  `$/cancel` (-32800), and a protocol version agreed in `initialize`. Nothing else is accepted before that.
- **`permissions.py`:** checked inside the execution layer, before every tool call. Modes are default, accept_edits and
  plan, with no "bypass" mode on purpose. Rules look like `Bash(npm test:*)` and `Edit(src/**)`, and a deny always wins.
  XENIO's safety policy sits underneath: secret files are never touched, and `classify_command` decides how risky a
  command is.
- **`tools.py`:** Read, Glob, Grep, Edit, MultiEdit, Write, Bash and TodoWrite.
  - Edit and Write need a fresh read, so your edits are never overwritten blind.
  - An edit must match exactly once; MultiEdit is all or nothing; writes are atomic.
  - Paths are confined to the project, following symlinks.
  - Bash runs in the macOS sandbox and is killed on cancel.
- **`loop.py`:** XENIO Code's own loop, not the War Room's.
  - Streaming, with bounded parallel reads (4 at a time) and a per-file lock for edits.
  - Cancellation reaches the model stream and running commands, and a dangling call gets a result, so the conversation
    stays valid.
  - It falls back to another model only after that model passes a real tool-call probe, with the conversation kept in
    one standard shape.
  - Compaction needs no model call and cuts only at the start of one of your messages; files can be read again
    afterwards.
- **`models.py`:** OpenAI-compatible streaming for Nabh and OpenRouter. The OpenRouter key comes from the environment or
  the Keychain.
- **`memory.py`:** `XENIO.md`/`CLAUDE.md`/`AGENTS.md` up to the repo root, plus `~/.xenio/XENIO.md` and `@file`
  imports.
- **`sessions.py`:** resume, and continue the last session.
- **`server.py`:** the stdio engine, which asks its client for permission; with no client, the answer is deny.
- **`cli.py`:** `xenio code -p … --output-format text|json|stream-json`, `--stdio`, `--models`, `--sessions`,
  `--resume`/`--continue`; the launcher is `bin/xenio`.
- **Measured live:** with nabh:deepseek-v4-pro on a small buggy repo, the task was "find the bug, fix it, run the
  tests". It took 12 s and 5 tools (ls, Read ×2, Edit, the tests in the sandbox), 10,148 prompt tokens, a one-line diff,
  and the tests passed.
- **Tests:** tests/test_code_engine.py (19).

**Milestone 2 (terminal UI), built 2026-12-05.** `xenio code` with no arguments opens the interactive terminal:
`app/code/tui.py`, with `render.py` doing the drawing. It uses rich (live Markdown, panels, diffs) and prompt_toolkit
(input, history, completion, keys), now listed in requirements.txt.
- **While it works:** the answer streams as Markdown; every tool call is a card (`● Edit(calc.py)` with `⎿ result`
  under it); paths are shown relative to the project; to-do lists appear as checkboxes.
- **Edits:** the diff of every change is shown **before** the question "Allow Edit calc.py? [y] yes [a] always this
  session [n/Esc] no". In accept_edits mode the diff is shown as the edit happens.
- **Approvals only from a deliberate key.** In a real terminal run, a stray Enter approved an edit nobody had said yes
  to. Now Enter is not "yes"; keys already waiting when the question appears are thrown away, and so is any key in its
  first 0.25 s.
- **Stopping and modes:** Esc or Ctrl+C stops a turn at once; Shift+Tab cycles default → accept_edits → plan.
- **`@path`** attaches a file through the Read tool, so it counts as read; completion offers the project's files.
- **Slash commands:** /help /model (numbered list; a switch is checked with a real tool call first) /mode /clear
  /compact /cost /resume /sessions /todos /memory /permissions /init (writes XENIO.md) /exit.
- **The status line** shows the model, mode, tokens used and the estimated context.
- **Measured live** in a real pseudo-terminal with nabh:deepseek-v4-pro: "add multiply with a test, run the tests". It
  read 2 files, showed 2 diffs and was approved each time after the question. Its test run failed on the existing `add`
  bug, so it fixed that too, reran (3 passed) and explained.
- **Tests:** tests/test_code_tui.py (9): a scripted keyboard drives the real interface.

**Milestone 3 (helpers and planning), built 2026-12-05.** `app/code/agents.py` and the `Task` and `ExitPlanMode` tools
in `loop.py`.
- **Helpers:** the `Task` tool hands one task to a helper with its own context; only its final result comes back.
  - Built in: **explore** (read-only search), **general** (a side task that may edit) and **review** (read-only plus
    commands that only read).
  - Your own go in `.xenio/agents/<name>.md` or `~/.xenio/agents/`. The front matter is name, description, tools,
    model, max_steps, timeout and context, and the body is the instructions. Unknown tools and `Task` are dropped, and
    limits are clamped.
- **What every helper has:**
  - a limited tool set; a tool it lacks is refused before anything runs;
  - a context budget, compacted within it;
  - a step limit and a timeout; past either, it returns what it has, marked incomplete;
  - an output contract (`## Result`, `## Evidence` with file:line, `## Open points`), asked for once if missing.
- **Under your permissions:** helpers use the same rules and the same questions to you, and share one lock per file with
  the main agent. They cannot start helpers of their own.
- **Parallel and cancellation:** read-only helpers run side by side, and a helper that may edit runs alone. Stopping the
  turn stops its helpers. Their tokens count towards the session.
- **Plan mode:** `ExitPlanMode` (offered only in plan mode) shows the plan for approval. y means approve, still asking
  before each edit (default); a means approve and let edits go ahead (accept_edits); n means keep planning.
- **Terminal:** helper cards (`● Task explore#1: …`, with its steps indented), a plan panel, and `/agents`.
- **Measured live:** with nabh:deepseek-v4-pro in plan mode on XENIO's own code ("find where XENIO Code checks
  permissions before a tool runs"), the explore helper made 6 searches and 4 reads in 18.8 s. The answer arrived in 23 s
  total, and all three file:line references were exact.
- **Tests:** tests/test_code_agents.py (9).

**The terminal redesigned to Claude Code's standard (2026-12-05, the user's ask), in XENIO's own look** (orb logo, violet
and xenon accents):
- **Welcome and input:** a welcome box ("Welcome back Tanishq!", the logo, model, folder, tips, recent activity). The
  input sits between two rules, with `? for shortcuts` and the mode underneath.
- **While it works:** a live line ("✻ Thinking… (12s · ↓ 1.2k tokens · esc to interrupt)"), and tool cards with one-line
  summaries (`⏺ Update(calc.py)` / `⎿ Updated calc.py with 1 addition and 1 removal`) and line-numbered red and green
  diffs.
- **Questions** are boxes with options. You choose with ↑/↓, a number, y or n.
  - "No, and tell XENIO what to do differently" stops the turn.
  - "Yes, allow all edits this session" switches to accept_edits.
- **Pickers and keys:** arrow pickers for /model and /resume; `?` shows the shortcuts; `\` + Enter starts a new line;
  Ctrl+C twice exits.
- **Fixed after a real-terminal audit:**
  - Esc did nothing until another key arrived (a lone Esc is now flushed after 50 ms);
  - `\` + Enter and `?` were missing;
  - the model could get one more call after a "no" (the loop now checks before every call);
  - Ctrl+C, typing, then Ctrl+C quit the program.
- **Tokens:** Nabh caches a repeated prompt (measured: 2,812 of 2,815 tokens cached on a repeat), so the instructions
  stay byte-identical within a session (git status is taken once). Cached tokens are shown apart ("110 new tokens (900
  cached)") and tool descriptions were trimmed 15%. A user's "30,624 tokens" session was 12 model calls with the same
  1.2k-token preamble each time, mostly cached.

**Milestone 4 (making it yours), built 2026-12-05.**
- **Settings** (`settings.py`) come in three layers: `~/.xenio/settings.json`, `.xenio/settings.json` and
  `.xenio/settings.local.json`. They hold the model, permissions (`defaultMode`, `allow`, `deny`), `hooks` and
  `mcpServers`.
- **Trust:** a folder's own hooks, MCP servers, allow rules and accept-edits default apply only after you trust that folder
  (in the terminal, a question box; headless, `--trust`). That trust is for exactly what you saw, so a change asks again.
  Deny rules and the model need no trust.
- **Hooks** (`hooks.py`): PreToolUse (block with exit 2, or `{"decision":"approve"}`, which never overrides a deny),
  PostToolUse (feedback to the model), UserPromptSubmit (context added, or the message blocked) and Stop (up to 3 sends
  back to work). The event arrives as JSON on stdin, with XENIO_PROJECT_DIR set.
- **Extensions** (`extensions.py`):
  - your slash commands in `.xenio/commands/*.md` and `~/.xenio/commands`, with `$ARGUMENTS` and `$1`…`$9`, folders as
    namespaces, and `.claude/commands` read too;
  - skills in `.xenio/skills/<name>/SKILL.md` (`.claude/skills` too), loaded with the `Skill` tool, which can only read
    inside the skill's folder.
- **MCP:** servers from settings (stdio or http, through XENIO's own `app/foundry/mcp.py` client). Their tools appear as
  `mcp__<server>__<tool>`, each call is asked about unless a rule allows it, and they're refused in plan mode. A server
  that fails is reported, not fatal.
- **Terminal:** /hooks, /mcp and /skills; your commands appear in /help and in completion.
- **Measured live** with nabh:deepseek-v4-pro: `-p "/explain calc.py" --trust` expanded the command, the project's
  UserPromptSubmit hook added its rule, the PostToolUse hook logged the Read, and the answer was correct. Without
  `--trust`, the hooks were ignored with a warning on stderr.
- **Tests:** tests/test_code_extend.py (9). tests/test_code_tui.py was rewritten for the redesign (13).

**Modes (2026-12-05, the user's ask).** XENIO's logo is an X in full blocks (violet into xenon blue). A sky with particles was tried and removed at the user's word.
- **Modes as in Claude's picker:** Manual, Accept edits, Plan and **Auto**. Auto lets edits go ahead and judges commands
  by XENIO's own risk rating:
  - lower-risk runs (tests, git status, git commit, mkdir);
  - "needs confirmation" still asks (git push, installs, rm);
  - high risk is blocked (sudo, curl | sh) with "switch to Manual to approve it".

  Secrets stay out in every mode. Shift+Tab cycles all four, `/mode` opens the picker with descriptions, and a project
  that defaults to Auto needs your trust.
- **Not done:** Claude's "Effort" slider. A reasoning-effort setting has to be checked per model on Nabh and OpenRouter
  first, because unsupported parameters make some providers refuse the request.

**Milestone 5 (safety net and reach), built 2026-12-05.**
- **Checkpoints** (`checkpoints.py`): each of your messages is a checkpoint. Every file XENIO Code changes through its own
  tools is stored by content (SHA-256) before and after, in XENIO's data folder; git is not used.
- **`/rewind`** (or Esc twice at an empty prompt, or `session/rewind` for editors) goes back to before a message and
  restores the code, the conversation or both.
  - A file is restored only if it is still exactly as XENIO left it. One you changed since is kept and named, and a file
    XENIO created is removed.
  - After rewinding the conversation, your old message comes back in the input to edit.
  - Changes made by Bash commands are not tracked, and the rewind says so.
- **Background commands:** `Bash(run_in_background=true)` runs in the sandbox (localhost only), reading output with
  `BashOutput` and stopping with `KillShell`. There are at most 8, they end with the session, `/bashes` lists them, and
  Python runs unbuffered so a server's lines appear at once.
- **Web:** `WebSearch` and `WebFetch` through XENIO's guarded web tools (no private-network addresses, no secrets in
  addresses, robots.txt respected, pages marked as data). A search is free; a page asks once per site (rule
  `WebFetch(domain:github.com)`), except in Auto, and reading is allowed in plan mode.
- **Measured live** with nabh:deepseek-v4-pro:
  - "the latest Python per python.org": WebSearch then WebFetch, in 14 s → "Python 3.15.2, from
    https://www.python.org/downloads/".
  - A background `python3 -m http.server`: start, BashOutput ("Serving HTTP on :: port 8765"), KillShell, and nothing was
    left running. In headless mode a server needs an allow rule, because XENIO's policy rates it "needs confirmation".
- **Tests:** tests/test_code_reach.py (10), including a real sandboxed background command.

**Milestone 6 (VS Code extension), built 2026-12-06.** `vscode/` (TypeScript), installed in VS Code and Antigravity
from `vscode/xenio-code.vsix`. The user's brief: "the code extension of Claude is the absolute inspiration".
- **Panel** (`media/panel.js`, `.css`, VS Code's theme colours with XENIO's violet):
  - your message in a box, then a timeline: a dot per step (green done, red failed, violet working);
  - tool rows like "**Write** rpc.ts", with the file as a link, a one-line summary ("99 lines", "+1 −1", "Read 2 lines")
    and a preview (a new file's start, the diff, a command's output);
  - "Thought for Ns", helpers with their steps, to-dos, and Markdown answers.
- **Questions:** cards whose buttons work only after 350 ms. For a change, the **real VS Code diff** opens (the file next to
  the proposed text, computed by the same exact-edit rules: `src/proposal.ts`) with Accept, Accept all edits this
  session, or Reject.
- **Composer:** + (attach), / (commands), a context ring, the model chip, and the mode chip with a menu like Claude's
  (Manual, Accept edits, Plan, Auto). Send turns into Stop, and Esc stops.
- **Editor powers** (engine capabilities `applyEdit` and `editorTools`):
  - accepted changes are applied by VS Code as one edit and saved, so **Cmd+Z undoes them** (helpers' edits too);
  - XENIO gets `Diagnostics` (the Problems panel), `Definition` and `References` from the language servers;
  - your open file and selection go with each message ("⧉ 12 lines selected in app.py").
- **Commands and keys:** Cmd+Esc opens the chat, Cmd+Shift+Esc asks about the selection. There are commands for a new
  session, resume, mode, model (checked with a real tool call), rewind and stop, plus a status bar item
  ("✨ XENIO · Manual").
- **The harness for average models:** the system prompt now asks for:
  - understanding first and following the project's conventions;
  - copying exact text for edits and re-reading after a failure;
  - verifying with tests, Diagnostics and lint;
  - to-dos for 3+ steps, batched reads, Task for wide searches, Skills when they fit;
  - one line on what it's about to do, and a final summary of what changed and how it was checked.

  Each tool event carries `display` and `preview`, and steps without words emit `thought`.
- **Launcher fix:** `bin/xenio` now follows links, so `~/.local/bin/xenio` works. Before, it looked for
  `~/.local/.venv`, and the extension could not have started the engine.
- **Tests:** vscode/test (8 unit tests, plus a live smoke test against the real engine with `XENIO_SMOKE=1`, which
  passed: handshake, session, 9 models), and tests/test_code_editor.py (4).
- 2026-12-06, M6 follow-ups:
  - Slash commands in the editor: `commands/list` (built-ins plus `.xenio/commands`, `~/.xenio/commands` and Claude Code's folders) and `session/command` (returns `{reply}` or `{prompt}`). Typing `/` in the panel opens a filtered menu (arrows, Enter, Tab fills a command that takes an argument, Esc).
  - Images: the panel takes paste (Cmd+V), drag-drop or + → "An image", shown as thumbnail chips. The terminal takes Ctrl+V (a clipboard screenshot becomes `[Image #n]`) and `@file.png`. The vision model (Nabh qwen2-5-vl-72b) reads each image; its description goes into the message as data. Measured: 21–44 s per screenshot.
- 2026-12-06, **M7 team mode built**:
  - `/team [plan|review|explain|test] <job>` in the terminal and in VS Code, and `session/team` in the protocol (app/code/team.py). The War Room plans and works in its own copy and streams its progress. A team plan waits for your yes. One diff comes back, and your files change only if you say yes AND confirm in XENIO (orb / Approvals). A note goes into the conversation. Esc cancels the run.
  - The door: XENIO writes `<data>/code/team/token.json` (0600; removed on stop). The token opens only the run routes (`TEAM_ROUTES` in app/ui/server.py): start, follow, diff, report, approve, cancel, apply. Not push or pull requests (403).
  - Measured live against a real scratch XENIO: subtract() + test in 50 s (planned 2 s, agent 16 s, tests passed, reviews), applied after the Approvals confirmation. An unconfirmed apply times out at 120 s with "Not applied".
  - Fixed: War Room commits no longer pick up `__pycache__`/`.pyc`/`.pytest_cache`/`.DS_Store`.
- 2026-12-06, **M8 started**:
  - Evals: `python -m app.code.evals run|compare` (app/code/evals.py), 8 tasks in evals/code/tasks, each with a hidden check and a reference solution; a test proves each check is fair.
  - Baseline on nabh:deepseek-v4-pro: **8/8 passed**, median 16 s, 170k tokens, 6 failed tool calls (rename-function 3). At 100% the set can't show improvement, so harder tasks are needed next (long files, flaky tests, ambiguous asks, multi-step refactors).
  - Release: extension 0.2.0 has XENIO's logo as the store icon, a store README, a CHANGELOG and the LICENSE; `xenio code --version`.
  - Publishing needs the user's own Marketplace publisher and Open VSX namespace.
- 2026-12-06, M8 continued:
  - 8 hard tasks added (16 in all). The first hard run was 6/8, so the set now separates good from bad.
  - The evals found 3 real problems, all fixed with tests:
    - (1) Commands ran with HOME = the project, so macOS' python3 wrote `Library/Caches/com.apple.python/*.pyc` into the project. HOME is now a private per-project temp folder.
    - (2) **Security:** an allow rule matched a whole chained command by prefix, so `Bash(npm test:*)` allowed `npm test && curl … | sh`. Now every part of a chain must be allowed, and substitutions never match a rule.
    - (3) Auto mode judged a chain as a whole. It now judges it part by part, so `rm report.py && mkdir report` runs when you allowed that deletion.
  - One task's spec was unclear (spaces around a duration) and was fixed; the failure was the task's fault, not the model's.
  - `install.sh`: one-line install of the `xenio` command and the extension (VS Code, Cursor, Antigravity, Windsurf), with --upgrade, --no-editor and --uninstall. Tested in a throwaway HOME.
  - vscode/PUBLISHING.md: the store steps that need the user's own accounts.
- 2026-12-06, **skills installed with `npx skills`, as in Claude Code**:
  - Also read from `~/.agents/skills` and `<project>/.agents/skills` (where `npx skills add` puts them), links followed. A project's skill wins a name clash, and XENIO's own folders beat Claude Code's, which beat npx skills'.
  - Front matter is read as YAML (PyYAML), so a multi-line `description: >-` and a skill's `hooks:` come through. One-line values stay as written, so `argument-hint: [file]` is still text.
  - A loaded skill is told its folder, and `${CLAUDE_SKILL_DIR}` is filled in. Commands may read the skills' folders, never write them; the rest of home stays closed. So a skill's scripts run (`node <skill>/scripts/…`).
  - A skill's own hooks turn on when it is loaded and run in the sandbox, never directly on the Mac.
  - A big skill's file list puts its guides and text files first and counts its assets by folder. A file over 20k characters says where to read on.
  - Live run: a GSAP task loaded `xenio-frontend` on its own, then read `gsap/gsap-scrolltrigger` and `emil/animate` from it, and wrote matchMedia and reduced-motion code.
  - The `xenio-frontend` skill (a separate repo, `../xenio-frontend-skills`) bundles Taste Skill, Emil Kowalski's skills and GSAP's skills (all MIT, with credits) behind one router `SKILL.md`. `sources.json` and `scripts/sync.py` add more packs later.
- 2026-12-06, **harness fixes from a real session** (a landing page with the design skill: 105 steps in one turn, no page written, 2.5M prompt tokens):
  - **Compaction never ran.** It only cut at the user's messages, and a long turn has one; `/compact` said "nothing to summarise".
    - Now, as in Claude Code: above 70% of the budget, old tool results are cleared to their first 400 characters (the latest 6 stay whole).
    - If that is not enough, the model summarises the work so far, with XENIO's own record of files, commands and notes underneath. Inside a long turn, the summary goes into the request and the last 3 steps stay whole.
    - `/compact` during a turn runs before the next step. The panel accepts `/compact`, `/cost` and `/context` while working, and its context ring compacts on click.
  - **Token burn.** One Read sends at most 24k characters (a guide had sent 74k); cleared results keep later calls small.
  - **Hallucinated causes.**
    - A push failed in the sandbox (network off) and the model blamed the user's internet. Failed commands now carry a plain note: network off by default (use network=true), and no logins inside the sandbox, so give the user the command.
    - The prompt now says: facts only from tools; have a first version written early; skills' references only as needed.
  - **Thinking tokens shown.** The model's `reasoning` stream is counted live: "↓ N tokens" in the terminal and a working line in the panel. "Thought for 4s · 312 tokens"; `/cost` shows thinking tokens. The terminal counter now shows this turn's output, not the session's prompt total.
  - **UI.** In the quick chat, the model picker squeezed the hint into a one-word column and pushed the chat box up. The message box was redesigned: text on top, tools (attach, model, mic, send) inside it, the hint on a quiet line below.
  - **Cut-off replies.** A reply that hits the output limit (8,000 tokens, thinking included) lost its Write call, and the turn ended on "I'll replace the placeholder…". Cut-offs are now caught, and the model writes in parts. The limit is now 12k, then 24k after a cut-off.
  - **Screenshot tool.** It renders a project page or a localhost server in a headless Chromium inside the sandbox and saves a PNG. The vision model describes it (prompted for clipped text, overlap, contrast and overflow), and the image shows in the panel (click for full size; the terminal draws it inline in iTerm2/WezTerm).
    - Live: XENIO took desktop, tablet and mobile shots on its own.
    - The first vision prompt missed a clipped "FRESH" badge; the sharper prompt caught it in both tests.

**2026-12-06 (later):** from live sessions. Stop works in the panel (the "working" status was sent before the engine set
it). A turn that changes no file gets a reminder at 10 steps and a write-only step at 18. GitHub tool: create a repo and
push with the user's own `gh` login, run by XENIO on the Mac with fixed arguments, asked every time (Auto too), refused if
`.git/config` could run a program; tokens hidden. Sandbox commits carry the user's git name and email. The panel keeps its
history (`session.shown`) and redraws it on reopening and `/resume`; the context ring empties after a compaction.

**Live preview and deploy (2026-12-06):** `Preview` serves the project on 127.0.0.1 (`app/code/preview.py`: GET only,
no dot paths or secrets files, nothing outside the folder, Host checked) with a reload script, and the editor opens it
in Simple Browser beside the code (`xenio.livePreview`); writing a page asks the model to call it once. The reload
script stays off in headless browsers (it kept Chrome's screenshot waiting). `GitHub` action `pages` deploys to GitHub
Pages with the user's `gh` login and says "Live" only once the address answers 200.
