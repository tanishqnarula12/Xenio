# XENIO Code for VS Code

XENIO's coding agent in your editor. Ask in the sidebar, and XENIO reads your code, edits it, and runs your tests. Each change is a real diff that you accept or reject.

> **Needs XENIO on this Mac.** The extension is the editor face of `xenio code`, XENIO's own engine, which runs locally and is spoken to over stdio. Install XENIO first ([installation](https://github.com/tanishqnarula12/Xenio/blob/main/docs/INSTALLATION.md)) so that `xenio` is on your PATH or in `~/.local/bin`, or set `xenio.command`.

## What it does

- **Chat in the sidebar.** A timeline of what XENIO does: the files it reads, its searches, and commands as IN/OUT cards.
- **Diffs you decide on.** Every edit opens in VS Code's diff view, where you choose Accept or Reject. Edits go through VS Code itself, so Cmd+Z undoes them.
- **Modes:** Manual (asks before edits and commands), Accept edits, Plan (explores, then shows a plan), and Auto. Switch with Shift+Tab.
- **Your context:** the selection, and `@file` mentions. You can paste or drop a screenshot, or attach images with +.
- **Editor tools:** the Problems panel, go to definition and find references, answered by your language servers.
- **`/` commands:** `/model`, `/mode`, `/compact`, `/cost`, `/init`, `/agents`, `/skills`, `/mcp`, `/rewind`, and your own `.xenio/commands`.
- **`/team <job>`:** hands a bigger job to XENIO's War Room, a team of agents working in its own copy of your repo. One diff comes back, and it's applied only if you confirm.
- **Safety:** commands run in a sandbox, secrets are masked, and you choose what runs without asking.

## Settings

| Setting | What |
|---|---|
| `xenio.command` | Path to the `xenio` launcher (default: on PATH, then `~/.local/bin/xenio`) |
| `xenio.model` | The model to start with (`/model` lists the ones measured to work) |
| `xenio.mode` | The mode to start in |
| `xenio.includeSelection` | Send your selection with your message |

## Privacy

Your code goes only to the model you choose, through XENIO on your Mac. The extension itself makes no network requests.

MIT licensed. Source: [github.com/tanishqnarula12/Xenio](https://github.com/tanishqnarula12/Xenio/tree/main/vscode).
