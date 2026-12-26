# Changelog

All notable changes to XENIO. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and
versions follow [Semantic Versioning](https://semver.org/): see [docs/RELEASING.md](docs/RELEASING.md).

## [Unreleased]

### Added
- **Effort:** a slider beside the model says how hard XENIO thinks, from Low to **Ultra**, and lights up on the way. Each model keeps its own level. Models that can grade their
  thinking think longer with each step; the others work more carefully, and the panel says which kind yours is ([how](docs/UI.md#model-and-effort)).
- **A new look:** a calm, dark chat with a clear message box, three things to start with and panels that float. The window's title bar is part of the page now. Light shows only
  where something happens: a fine line round the message box while XENIO works, and round the window's edge when you reach Ultra. Settings have groups and switches. All of it keeps still
  when your computer asks for less motion.
- **XENIO on Windows and Linux.** One line installs all of it, on a PC with nothing on it: voice, chat, apps, mouse and keyboard, your day, mail, the coach and XENIO Code.
  It opens in a window of its own and is in the Start menu or among your apps. Some parts are only on the Mac so far, and Wayland lets no program click:
  [what works where](docs/WINDOWS_AND_LINUX.md). Nothing changes on a Mac.
- **XENIO Code runs on Linux.** The same install line brings the terminal agent, and commands run in a bubblewrap sandbox with the same rules as on the Mac
  ([#4](https://github.com/tanishqnarula12/Xenio/issues/4), [how](docs/INSTALLATION.md#xenio-code-on-linux)). `xenio code --setup` asks for its key.
- **Sandboxed code has limits on memory and processes.** A runaway allocation or a fork bomb in code an agent wrote (or in your own DSA solution) is stopped with all it
  started, and says why; also when it tries to slip away ([#3](https://github.com/tanishqnarula12/Xenio/issues/3), [how](docs/SANDBOX.md#memory-and-processes)).
- **Choose XENIO's voice:** 28 voices in Settings, Voice, each with a button to hear it. It is used from the next reply on, without a restart, and your server and your phone
  speak with the same one ([#1](https://github.com/tanishqnarula12/Xenio/issues/1)).
- **My day:** say in the evening call (or the chat, or on the page) what tomorrow is for, and XENIO plans it round your calendar. "You decide" and a chill day are there too, and the
  day repairs itself when you are late, tired or need longer. One line takes everything in your own words; each thing can be changed, moved or deleted, with Undo. On the phone and on the
  Mac, under My day in the menu; on a weak line it shows the day as it was, and it says so when the server is away or too old.
- **Daily things:** "gym every day but Sunday at six" once, and it has its place in each day, with a streak.
- **Your week on Sundays:** a short call about how it went, and one thing for the next week.
- **XENIO's own voice kept on the phone**, if you want it (132 MB): fetched once, checked, and used when your server cannot be reached and the phone is quick enough.
- **Pace** in the DSA coach: a discipline score with its four parts, your own patterns (when you work, which weekday slips, speed, first tries, breaks), and when your
  sheet is done at this speed. Also in the chat: "what's my DSA pace".
- **The bracket at the cursor and its partner get a box** in every code editor of the coach, with a line between them; one without a partner is red.
- **My Mac inside XENIO Mobile:** the Mac's page opens in the app itself, with its microphone, "Hey XENIO", downloads and the way back. The phone is allowed once on the Mac.
- **Ordinary mail that is worth it:** XENIO tells you of kind words, good news and invitations, and answers a nice mail from a real person with a few words (three a day to people
  you do not know yet; a second model reads each one first). Placement mail is always read and told, also over a college list, and what cannot wait is a call.
  Advertising, newsletters and frauds stay silent.
- **Send now** on every company of a campaign: that one letter goes at once, as it stands on the screen, whatever the hour. Its follow-ups come by themselves, like for the others.
- **Write mail yourself** in the Mailroom: your words, one press on Send. And **Answer** on every email that came in.
- **One line installs all of XENIO**, on a Mac with nothing on it: its own Python, its screens, its Mac app, its voice and Hermes. It asks
  one question and ends with XENIO speaking. Safe to run again; `--uninstall` takes it off. (`--code-only`: XENIO Code alone, as before.)
- **`xenio setup`, `xenio health`, `xenio update`**, and `xenio` alone opens it.
- **A free key is enough:** OpenRouter's free models, or Nabh's free plan. XENIO then hears with Apple's speech recognition and speaks with
  its own voice, both on the Mac; the picker only offers models your key can use.
- **XENIO Mobile**, an Android app: XENIO calls you (reminders, calendar, urgent mail, interested companies), reads its
  notifications out loud, briefs you at nine, and has widgets made of dots. Calls end by themselves when all is settled.
- **"Hey XENIO" on the phone**, recognised on the phone itself: while XENIO Mobile is open, and everywhere if you switch it on.
- **One call for everything** that needs you, **Call back** on missed calls, and **Later** while it rings.
- **Talk without unlocking** in a call on the phone, if you switch it on.
- **XENIO Cloud**: mail, outreach, reminders, the briefing and talking on a small server of your own, also while the Mac is off.
- **Outreach** from a file, a list or a linked Google Sheet: a letter for each company, follow-ups, answers, and interviews
  in your calendar. Nothing is sent before you press Start.
- **Mail** that is sorted, summarised and answered by your rules, with an approval queue.
- **Phone access to the Mac** over Tailscale, with approvals and the screen live.
- **A figure for XENIO on Home**, made of particles, with its own look for each activity and for music.
- **Notifications read out loud** on the Mac, for the apps you choose.
- **The evening call:** what got done, what is first tomorrow and what still waits, once a day at your time, with an offer to wake you.
- **Your other notifications** on the phone (WhatsApp, bank, college), if you allow it: only what matters is told, and an answer
  goes out only after your yes.
- **Interviews:** a page and a plan for each one, and practice calls like the real thing, with a review of every answer.
- **Wrong addresses in outreach:** each address is checked before a letter goes, one that surely does not work is replaced from the
  company's website or left out, a letter that came back gets one second try, and companies can be deleted from the list.
- **Updating the server** goes on by itself when the internet drops for a moment.
- **Outreach that learns** which letters get answers, leaves out public holidays, and reports on Sunday.
- **DeepSeek V4.1 Flash** in the model picker, and as the first to step in when the chosen model does not answer.
- **The XENIO charm:** a plan, a drawing and a face for a small astronaut that talks ([docs/CHARM.md](docs/CHARM.md)).
- **Mark and ask** in lessons, and solutions in the language you are coding in.

### Removed
- The web app for the phone (installing XENIO from the browser): XENIO Mobile does all of it. The pages still open in a browser.

### Fixed
- **The floating orb is always there.** macOS can take the graphics away from a program (after sleep, or when memory is short), and then its box came without the orb. It now draws
  itself again at once. The old dark card that sometimes took its place is gone: listening, working and problems are all shown by the orb and the glass under it.
- **Cleared notifications stay cleared.** Chat and the briefing went by whether a notification had been shown on the screen, not by the bell, so they told of old ones you had cleared.
  All three now say the same, and clearing them in chat clears the bell.
- **Websites open again on a phone's hotspot.** Many mobile networks wrap a site's address in a special one, and Hermes refused those as "private". They are now judged by the
  address inside, so what is really private stays blocked.
- **A long job no longer covers the whole chat with its steps.** They are one line, "24 steps, 4 didn't work", which opens into a short list in plain words.
- The coach's Format button for Python works on a one-line install: its formatter came only with the developers' tools.
- **New installs get XENIO's voice again.** The makers of the voice model replaced their file on 26 December 2026, so it no longer matched the fingerprint that XENIO checks, and the
  set-up went on without a voice. The new file is the better one: a faint whistle in the voices is gone. The set-up now also says why a download failed.
- XENIO Code with only a free OpenRouter key, or Nabh's free plan, began on a model that the key cannot use.
- `xenio update` on a `--code-only` install brings only XENIO Code.
- A tool installed in `~/bin` opened your whole home folder to sandboxed code for reading, and one in `~/.local/bin` everything in `~/.local`. Now only the tool itself.
- One voice on the phone: with the Mac off, answers no longer change between XENIO's voice and the phone's own. The same voice at Nabh helps when the small server is
  too slow, a late sentence is waited for, and an answer that began in one voice ends in it. Hindi has its own voice there, too.
- The heat map on the profile shows the days that a lifeline saved, like the one on the DSA page, and such a day says so when you open it.
- In the lesson editor the coloured code was smaller than what you type, so the cursor stood beside its letter.
- A call about a mail no longer writes over the reminders' own note, which made the server refuse the Mac; a server with that damage repairs itself.
- A server that answers with an error says so, and can be updated from the page.
- Mail opens at once with what it last knew, also when the server answers slowly, and a Mac that is newer than its server says so.
- An update of the server sends the phone app only when it is a new one: about 3 MB instead of 15.
- A call ends when you say so, in your own words ("you can hung up", "okay that's it, cut the call", "phone rakh do"), and when XENIO says goodbye itself.
- Mail that a college sends over a list (Gmail's "Forums") was left unread.
- `xenio` started in a folder with its own `app/` package ran that folder's code instead of XENIO's (also `xenio code`).
- A copied, unfilled `.env` no longer counts as having a key.
- On the phone's Messages page a newer suggested answer no longer replaces the words you are typing.
- Listening no longer stops in the middle of a sentence, and long answers and messages are not cut.
- Backups to Google Drive work again.
- Reflex no longer keeps running after XENIO is closed.
- XENIO closes its databases after each use. After long War Room jobs too many files stayed open, and reading windows could fail.
- The daily brief shows its mails and appointments again, and a DSA re-solve counts for the streak.
- Phone: a call that Android does not open over the locked screen lights it and opens by itself, and the app says what is in the way.
- Phone: "Vibing" without music, words lost at the start of a sentence, notifications that went silent midway.

## [0.2.0] - 2026-12-16

### Added
- **Streak lifelines.** Two a month: when a streak breaks on one or two recent missed days, "Recover streak" covers
  them. Covered days keep the streak alive without adding to it, and show as hearts on the heat map.
- **A voice that runs on the Mac.** English replies are spoken by Kokoro through sherpa-onnx (optional ~185 MB model,
  see docs/INSTALLATION.md); other languages and any local failure use the remote voice. Remote streams now start
  playing only once enough audio is buffered to play through without stalls.
- **Chats with real titles**, written by a model after the first reply, plus pin, rename, and Phantom chats kept apart.
  "XENIO can make mistakes. Check important info." under the composer on Home and Chat.
- **What you did on a day:** click any heat-map day for its lessons, solves, drills, interviews and XP.
- **Speed drills, interview replay, and a DSA report in the chat.** Finished lessons give XP; a solve after seeing the
  solution earns 30%; "fix my code" costs 2 XP. A new level-up animation.
- Issue and pull request templates, a code of conduct, and a social preview image (`docs/assets/social-preview.png`).

### Removed
- Voice ID (recognising who is speaking). Everyone who can reach the microphone can talk to XENIO again; approvals still guard every risky action.

- **Project notes in `XENIO.md`.** Every agent reads a project's notes first (`XENIO.md`, or `AGENTS.md` / `CLAUDE.md`
  in your own repositories), so nobody rediscovers the basics or undoes a decision. After a job on a project XENIO made,
  it updates how the project starts, how it is tested and what was decided. The "Your notes" section is yours alone.
- **Agents keep a task list you can watch.** A `todo` tool: each agent writes its plan, marks one step doing and
  each step done, and its seat on the Floor shows the list live. One short line per update, so it costs almost nothing.
- **Real names for what the War Room makes.** A project is named for what it is (`arts-college-landing-page`, not
  `build-a-landing-page-for-a-new-a-b69f`): the folder, the README's title, and the name offered for GitHub, which the
  plan chooses and you can change. A repository already on GitHub can be renamed from the War Room.
- **Commits are yours, with XENIO as co-author**, like Claude Code: a `Co-Authored-By: XENIO` line on every commit
  XENIO makes, linked to XENIO's GitHub account ([@xenio101](https://github.com/xenio101)) so its picture shows. A
  hook in `.githooks/` adds the same line to commits you make in this repository.
- **The War Room grew into a digital company.** One sentence starts a team; you can talk to any agent mid-task; every
  message is acknowledged.
- **Agents in your own Safari**, through Safari's own scripting, on any desktop and without your mouse, with
  auto-waiting for slow pages.
- **Token limits** for a whole job and for one agent's task, with saved defaults and a Limits control on a running job.
- **MCP connectors:** add a server as a program or an address, or paste an `mcpServers` block. Tokens are kept in the
  macOS Keychain; agents ask you the first time in each job.
- **GitHub from the War Room:** create a repository for finished work (private by default), push, and pull
  (fast-forward only). Never forced.
- **Figma:** a XENIO plugin and a local bridge, so a designer agent draws whole frames in your open file.
- **A password vault** agents can use but never read, opened by your fingerprint.
- **CI:** Python lint and tests on macOS (3.12 and 3.14), the interface's type check, tests and build, a dependency
  audit, and a secret scan of the whole history.
- **Docs:** installation, development, the sandbox audit, security policy, contributing guide, roadmap, release
  process. Screenshots and the demo video in the README.
- `requirements.lock` (exact, tested versions) and `requirements-dev.txt`.

### Changed
- **An agent on a long task keeps its place.** Before older steps are trimmed to save room, XENIO writes down what
  they did: the files changed, the commands run and how they ended, and what failed. It is read from the conversation
  itself, so it costs no tokens and invents nothing.
- **The chat feels alive.** A soft light in the input bar, a send button that lights up, a nudge on an empty send, a
  line saying what XENIO is really doing (the tool it is running, then Writing), and answers that settle in. XENIO's
  orb is unchanged. Motion follows your Mac's and XENIO's reduce-motion settings.
- **The orb moves with the answer.** As a typed answer's words arrive, the orb swells with them, as it does with a
  spoken one; the orb and the chat say the same thing at the same moment ("Writing", "Searching the web"). The
  chat reads as a column, each answer carries XENIO's mark (breathing while it works), and answers can be copied.
- **A builder's own tests run straight after its answer.** One that wrote everything in one go could not run anything;
  XENIO now runs its tests at once, and when they fail the builder gets the real output back once, with tools, before
  any reviewer spends a turn on it.
- **The War Room's live graph:** a count of where the work is, work flowing along the line into the running step,
  corner brackets on what is running or waiting for you, and pointing at a step lights its own lines. Motion stops
  when you ask for reduced motion.
- **One builder per small or medium job**, end to end, instead of hand-overs between agents: real jobs failed at every
  hand-over.
- Agents get the files they work on at the start, and **a read of a file they already have, unchanged, does not run**.
  Page updates happen in one call that sees the whole page.
- **Fix rounds may only edit existing files**, never rewrite them whole: a real fix round rewrote `main.py` and broke 19
  tests.
- Reviews of a personal tool no longer demand logins and server hardening nobody asked for.
- A new medium-sized project is no longer debated before it is built (a real one spent 130 s on whether a personal
  to-do app should be single-user); a medium change to your own code still settles one question first.
- **README:** how a request flows, how approvals work, and the system's parts, as diagrams, with screenshots of Home,
  the chat and Approvals from a real conversation.
- Django projects' own tests are found and run; a multi-line `.xenio-run` start script runs as a whole.

### Fixed
- **XENIO heard songs as requests.** After "play X", the follow-up microphone opened while the song began and sent its
  lyrics to the model. A turn that starts music now ends the conversation; "Hey XENIO" opens the microphone again.
- **The code editor's caret drifted off the line** in long or wide code: the textarea scrolled on its own inside the
  scrolling editor. It is now as large as the code, so the caret always sits on the highlighted line.
- **A new problem could take minutes** when the first model hung: after 20 s the next model is asked too and the first
  good answer is used.
- **CI's dependency audit failed** on `cryptography` 47.0.0 (seven advisories): now 50.0.2.
- **XENIO quit unexpectedly on every start.** The window could open before the orb app had finished starting, and
  reaching for the orb panel that did not exist yet crashed it. What XENIO says while the orb is starting now waits for
  it, and the window code checks the panel is there.
- **Security:** agent-written tests ran unsandboxed when the sandbox was missing; they are now refused.
- **Security:** the test runner's sandbox let agent-written tests read your home folder; it no longer does.
- **Security:** the menu tool built AppleScript from an agent's text, so a crafted menu name could run a shell
  command; names now travel as data. Spotify track addresses are validated before they reach a script.
- **Security:** the guard plugin's own output masking never ran (an unbound name, caught and hidden); it runs now.
- `certifi` updated to 2026.10.18 (PYSEC-2026-4320).
- **Deleting to the Trash failed on every Mac.** macOS's `trash` command took the `--` XENIO passed for a file name,
  so every delete failed and Hermes fell back to `rm`. Tested now against the real command.
- C and C++ lessons in the Teacher stopped compiling after a macOS update: the newest SDK could not be read by its own
  linker. XENIO now picks the newest SDK that really links.
- A War Room task failed with "is not in the subpath of" when its folder was reached through a link (on macOS, `/var`
  is `/private/var`).
- A one-answer build cut off at its token limit was paid for again and reported as finished; it now keeps what came
  complete, says what is missing, and is not run again.
- The demo video plays as it downloads (its index was at the end), and the README shows a moving preview of it.
- CI: tests that assumed India's time zone, a `~/.zshrc`, or being run from `.venv` now pass on any Mac.
- The repository holds only XENIO: coding-assistant skill packs and a stray root `package.json` were removed, and
  version notes moved to `docs/history/`.
- A one-page site skipped its fast single-call path after the planner shortcut for small apps; pages keep it.
- A review written as JSON showed raw braces in the conversation.
- On the home screen, a running job's title was squeezed to one word per line.
- A connection to the model provider that dropped mid-answer ended a whole job; it is now treated as a network error.

## [0.1.0] - 2026-11-05

The first version on GitHub, before this changelog existed. In short, by date:

- **2026-11-05** The Foundry: an engineering team you command from one sentence. Start XENIO from its Dock icon.
  A plain page costs 25,000 tokens instead of 990,000.
- **2026-11-04** Teaching in the chat; chats are kept.
- **2026-11-03** XENIO V4: the real-time desktop, forms, the Teacher, Image Studio and chat.
- **2026-10-25** Mission Control.
- **2026-10-18** The desktop app, the README and its banner, the MIT license.
- **2026-10-17** The macOS port, the fast path, and the V6 engineering team: roles, task graph, isolated repositories,
  verification and a security scan.

[Unreleased]: https://github.com/tanishqnarula12/Xenio/compare/2f1fb73...HEAD
[0.1.0]: https://github.com/tanishqnarula12/Xenio/commits/2f1fb73
