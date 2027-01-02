<p align="center">
  <img src="docs/assets/xenio-banner.svg?v=6" alt="XENIO — a voice-first AI assistant with its own agent harness" width="100%">
</p>

<h3 align="center">Say it. Your computer does it.</h3>

<p align="center">
  XENIO is an AI that lives on your computer: Mac, Windows or Linux. It hears you, opens and uses your apps, talks back, and asks before anything risky.<br>
  Open source, and free to start.
</p>

<p align="center">
  <b><a href="https://xenio.site">xenio.site</a></b> · see what it does, and try it on the page
</p>

<p align="center">
  <a href="https://github.com/tanishqnarula12/Xenio/raw/main/docs/media/xenio-says-hello.mp4"><img src="docs/media/xenio-says-hello.webp" alt="XENIO, a figure made of light, speaking to you: I'm not a chatbot, I live on a Mac. It listens, opens YouTube, writes emails, and turns amber to ask before it deletes something" width="440"></a><br>
  <sub>XENIO's own agent and its own voice. <b><a href="https://github.com/tanishqnarula12/Xenio/raw/main/docs/media/xenio-says-hello.mp4">▶ With sound (23 s)</a></b></sub>
</p>

## Install it: one line

**Mac or Linux:** open a terminal and paste

```bash
curl -fsSL https://raw.githubusercontent.com/tanishqnarula12/Xenio/main/install.sh | sh
```

**Windows:** open PowerShell and paste

```powershell
irm https://raw.githubusercontent.com/tanishqnarula12/Xenio/main/install.ps1 | iex
```

It brings everything XENIO needs, asks **one question** (which free key to use), and ends with XENIO saying hello. No Python, Node.js or Homebrew needed, no password, no credit card. Run it again at any time: it goes on where it stopped.

<sub>Mac with Apple silicon and macOS 26 or later, Windows 10 or 11, or Linux. [What works on which](#mac-windows-and-linux) · [What it installs, and where](docs/INSTALLATION.md) · Take it off again: <code>~/.local/share/xenio-app/install.sh --uninstall</code></sub>

**Then say:**

> "Hey XENIO, open YouTube and play some music."<br>
> "Put Safari on the left and my notes on the right."<br>
> "What does my day look like?"

<p align="center">
  <a href="https://github.com/tanishqnarula12/Xenio/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/tanishqnarula12/Xenio/actions/workflows/ci.yml/badge.svg"></a>
  <a href="https://github.com/tanishqnarula12/Xenio/stargazers"><img alt="GitHub stars" src="https://img.shields.io/github/stars/tanishqnarula12/Xenio?style=flat&color=8b9cff&label=stars"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-8b9cff?style=flat"></a>
  <img alt="macOS" src="https://img.shields.io/badge/macOS-26%2B-111111?style=flat&logo=apple&logoColor=white">
  <a href="docs/WINDOWS_AND_LINUX.md"><img alt="Windows 10 and 11, new" src="https://img.shields.io/badge/Windows-10%2F11%20(new)-0078D4?style=flat"></a>
  <a href="docs/WINDOWS_AND_LINUX.md"><img alt="Linux, new" src="https://img.shields.io/badge/Linux-new-E95420?style=flat&logo=linux&logoColor=white"></a>
  <a href="https://www.opensourcealternatives.to"><img src="https://www.opensourcealternatives.to/badge-osa.svg" alt="As seen on Open Source Alternatives" height="20"></a>
</p>

## What it does

| | |
|---|---|
| **Hears you and talks back** | "Hey XENIO", or the talk button. On a free key it hears you and speaks right on your computer. |
| **Uses your computer** | Opens apps, clicks, types, arranges windows, plays music. On a Mac also in real time, with its own cursor: [Reflex](#reflex) |
| **Asks first** | Deleting, sending and paying wait for your yes. [Safety](docs/SECURITY_MODEL.md) |
| **Knows your day** | Calendar, tasks, reminders and a morning brief. |
| **Builds software** | One sentence to [the War Room](#the-war-room), and a team of agents builds, tests and reviews it. |

**More, when you want it:** [XENIO Code](#xenio-code) for the terminal and VS Code · [the DSA coach](#the-dsa-coach) for coding interviews · [your phone](#xenio-mobile) · [mail](#the-mailroom) and [outreach](#outreach-that-runs-itself) · [what works today, honestly](#what-is-verified-and-what-is-not-yet) · [architecture](docs/ARCHITECTURE.md) · [roadmap](docs/ROADMAP.md)

<p align="center"><sub>Built by a student, in the open. If you want to see where it goes, a ⭐ helps other people find it.</sub></p>

---

## Mac, Windows and Linux

The Mac is where XENIO was born and where it can do everything. Windows and Linux are new (December 2026), and this is what you get there today:

| | Mac | Windows | Linux |
|---|:---:|:---:|:---:|
| Chat, voice, "Hey XENIO", spoken answers | ✅ | ✅ | ✅ |
| Opens apps, clicks, types, arranges windows | ✅ | ✅ | ✅ on X11 |
| My day, reminders, mail, briefing, outreach | ✅ | ✅ | ✅ |
| DSA coach | ✅ | lessons and interviews | ✅ |
| XENIO Code | ✅ | ✅ asks before each command | ✅ |
| War Room | ✅ | plans and writes, does not run code | ✅ |
| Your phone | ✅ | through XENIO Cloud | ✅ |
| Floating orb, Reflex, Phantom Mode, meeting sound, form filling | ✅ | not yet | not yet |

Why some boxes are empty, where things are kept, and how to take it off again: [XENIO on Windows and Linux](docs/WINDOWS_AND_LINUX.md). Tried it on your PC? [Tell us how it went](https://github.com/tanishqnarula12/Xenio/issues), good or bad: it helps a lot.

## Watch it work

<p align="center">
  <a href="https://github.com/tanishqnarula12/Xenio/raw/main/docs/media/xenio-launch-film.mp4"><img src="docs/media/xenio-launch-film-preview.gif" alt="The XENIO launch film, sped up: the voice orb listening, speaking and acting, approvals, what it can do, the War Room building and testing an app, XENIO Code fixing a bug, and the DSA coach teaching and judging" width="45%"></a><br>
  <sub>All of XENIO in one film, sped up three times. <b><a href="https://github.com/tanishqnarula12/Xenio/raw/main/docs/media/xenio-launch-film.mp4">▶ With sound (81 s, 36 MB)</a></b>. Every result on screen comes from a real run.</sub>
</p>

## The idea

Talk naturally. XENIO handles the voice, your desktop, approvals and the interface. It has **its own agent harness**: the engine that runs XENIO Code and every agent in the War Room, with its own tool loop, helpers, hooks, MCP, sandboxed tests and token limits. For everyday chat it also works with [Hermes Agent](https://github.com/NousResearch/hermes-agent). Every action that touches your Mac or leaves it passes XENIO's safety policy first.

```text
  your voice / chat ──► XENIO ──► Hermes Agent ──► tools & skills      (everyday chat)
                          │
                          ├──► XENIO's own harness ──► XENIO Code · the War Room's agents
                          │
                          ├──► the War Room ──► planner · engineers · tester · reviewers
                          │                        (each in an isolated copy, code in a sandbox)
                          ▼
                 safety policy + your approvals ──► spoken reply / finished work
```

**Who it is for**

- **People who want a real assistant**, on a Mac, a Windows PC or Linux: one that opens apps, plays music, handles your day and talks back, not only a chat window.
- **Developers**: a coding agent in the terminal and in VS Code, and a team of agents that builds, tests and reviews whole apps.
- **Students preparing for coding interviews**: a DSA coach that teaches each pattern, judges your code on your Mac and keeps you consistent.
- **People writing to companies**: XENIO writes a letter for each company in your sheet, follows up, and calls you when one is interested.
- **People who care about control**: risky actions wait for your yes, agents never see your passwords, and nothing of XENIO has a public address.

## Reflex

**Say it, and it happens on your Mac, right away.** Reflex is XENIO's real-time mode, for now only on the Mac. Turn it on with the glowing button in the top-right corner of XENIO, then just talk: "open my messages and reply to Riya that I'm on my way", "put these two tabs side by side", "like this reel", "draw a red line across the canvas". XENIO moves its own black cursor and does it while you watch. It never talks back: you get a short line of text under the orb, and the orb shows each step as it happens.

- **Fast:** XENIO reads the screen through the Mac's accessibility tree, not screenshots. The model writes one command per line, and each line runs while the next is still being written. In our test app the first action started about 90 ms after the plan began, and a short request took about 2.3 s from start to finish.
- **Accurate:** every click carries the control's name as well as its number, so a click lands on the right thing or doesn't happen at all. XENIO looks at the screen again after anything changes it, and checks that the work is really done before it says so. Closing a tab or window names what will close first. It won't send a message you didn't ask for.
- **Anything you can do with a mouse:** clicks, typing, dragging, any app's menus ("View > Enter Full Screen"), arranging windows, drawing and editing. Long jobs are split into parts and checked off one by one.
- **Asks only when it matters:** deleting and paying wait for your "yes". Everything else just happens. Press Esc or move your mouse to pause it.
- **One model, chosen for this job:** Reflex runs on the model that did best in our tests (DeepSeek V4.1 Flash), set apart from the chat's model picker. You can change it in Settings.
- **Only your requests:** while your Mac plays something out loud (a video, a reel), only XENIO's name or a short plain command counts.

<sub>Measured on XENIO's own test app: 10/10 short tasks and 6/6 long multi-step tasks, the long ones in 12–31 s. Everyday use in Safari and other apps is newer and still being tuned.</sub>

## Chat, with effort

Not in the mood to talk? The chat is the same XENIO, typed. Pick the model beside your message and slide how hard it thinks, from quick answers to **Ultra**. At Ultra, the thousands of particles that XENIO is made of on Home fall into line.

<p align="center"><img src="docs/media/chat-effort.webp" alt="The chat with the Effort slider at Ultra: its colour flows from blue to violet and a light runs round the edge, above the list of models with their measured times" width="80%"></p>
<p align="center"><img src="docs/media/home-ultra.webp" alt="XENIO on Home at Ultra: its particles stand in fine lines round the head and shoulders, at rest on the left and thinking on the right" width="80%"></p>

**Or dictate it:** press the microphone and speak. Each time you pause, what you said is written into the box, for you to read over and send. Nothing is sent by itself; for a real conversation, press the voice button beside it.

<p align="center"><img src="docs/media/chat-dictate.webp" alt="Dictating a message: a heap of letters and signs as high as the voice is loud, and the words flying from it into the message box" width="80%"></p>

Each model keeps its own effort. GPT-OSS, for one, thought about eight times as long on High as on Low in our test. Some models decide that themselves; then effort changes how carefully XENIO works, and the panel says so.

## The War Room

Your digital company. You are the CEO, XENIO is the manager, and the agents do the work. Every screenshot below is from one real job, run start to finish on real models: *build a habit tracker with a FastAPI backend, a SQLite database and a weekly streak chart*.

**1. One sentence starts it.** Give the command, and set limits if you want them: the most tokens for the whole job, and for one agent's task.

<img src="docs/media/war-room-command.png" alt="The War Room's command box, with token limits for the job and for each agent's task" width="100%">

**2. XENIO assembles the team.** Each agent works in its own isolated copy of the project. A small or medium job is done end to end by one builder, so nothing is lost in hand-overs; reviewers and a tester check the work. You can watch each one, and message any of them while they work.

<img src="docs/media/war-room-team.png" alt="The Floor: the planner, code reviewer, test engineer, backend and frontend engineer, and what each is doing" width="100%">

**3. They report as they go, and the checks are XENIO's, not the agents'.** XENIO runs the tests itself, in the macOS sandbox. A security reviewer and a code reviewer read the change independently, pointing at real lines.

<img src="docs/media/war-room-conversation.png" alt="The conversation: the engineer's report, XENIO's test run (16 passed, sandboxed), the security and code reviews" width="100%">

**Watch it move.** The live graph shows where the work is: finished steps in green, a pulsing frame on the one running, work flowing into it along its line, and what is waiting for you in gold. Point at a step to light up what it depends on and what depends on it.

<img src="docs/media/war-room-live-graph.png" alt="The War Room's live graph: five steps done, 'Test, review, fix' running with work flowing into it, 'Push to GitHub?' waiting for you, and the goal check and report still ahead" width="100%">
<sub>The live graph component, shown here with sample steps.</sub>

**4. Test, review, fix, until it is clean.** Every round is shown. Here round 1 passed all 16 tests, the review was clean, and an independent check confirmed the goal was met.

<img src="docs/media/war-room-rounds.png" alt="The graph: build, test-review-fix (round 1: 16 passed, clean), goal check, report" width="100%">

**5. It comes back running and verified.** The app starts inside the War Room for you to try. One click puts it on your GitHub (private by default); nothing is ever force-pushed.

<img src="docs/media/war-room-result.png" alt="Done and verified: the app running inside the War Room, with a button to put it on GitHub" width="100%">

**What the team built,** in 3 minutes and 62,700 tokens, and used by hand afterwards: habits stored in SQLite, ticked off by day, with real streaks.

<p align="center"><img src="docs/media/built-habit-tracker.png" alt="The habit tracker the team built: three habits with weekly ticks and 4-, 2- and 1-day streaks" width="70%"></p>

```mermaid
flowchart LR
    A[Your command] --> B[XENIO reads the job<br/>and assembles a team]
    B --> C[Builder works in an<br/>isolated copy]
    C --> D[XENIO runs the tests<br/>in the sandbox]
    D --> E[Security + code review]
    E -->|problems| F[Targeted fix round]
    F --> D
    E -->|clean| G[Is the goal really met?]
    G --> H[Running, verified,<br/>ready for GitHub]
```

**What XENIO can really do right now** is found by asking the Mac, never assumed: if something is missing, the job says what would fix it before a token is spent.

<img src="docs/media/war-room-capabilities.png" alt="What it can do: thinking, web search, vision, private browsers, your own Safari, code in the sandbox, documents, decks, pictures" width="100%">

<details>
<summary><b>The agents</b></summary>

<img src="docs/media/war-room-agents.png" alt="The agents: documentation engineer, code reviewer, security reviewer and more, each with its model and permissions" width="100%">

Built-in roles (planner, engineers, tester, reviewers, documentation) plus specialists XENIO creates for a job. Reviewers are read-only. Only you can widen an agent's permissions.
</details>

**It remembers your projects.** Each project keeps an `XENIO.md` with how it starts, how it is tested and what was decided, and every agent reads it first. Commits are yours, with XENIO as co-author.

**Beyond code:** research and reports (Word, Excel, PowerPoint, checked when made), work on websites in your own Safari where you are already signed in, designs in Figma through XENIO's plugin, and any service you connect over MCP. Passwords go into a vault agents can use but never read. More in [WAR_ROOM.md](docs/WAR_ROOM.md).

## XENIO Code

Your coding agent, in the terminal and in your editor. XENIO's own coding loop, in the spirit of Claude Code. It reads your code, edits it as exact diffs, runs your tests in a sandbox, and tells you what changed and what it checked. Both pictures are real sessions (the model was deepseek-v4-pro on Nabh):

<p align="center">
  <img src="docs/media/xenio-code-terminal.png" alt="XENIO Code in the terminal: it finds the pagination bug, shows the diff, runs the tests and sums up" width="62%">
  &nbsp;
  <img src="docs/media/xenio-code-vscode.png" alt="XENIO Code in VS Code: each step in a timeline, edits accepted as diffs, the tests as IN/OUT, then a summary" width="30%">
</p>

```bash
curl -fsSL https://raw.githubusercontent.com/tanishqnarula12/Xenio/main/install.sh | sh -s -- --code-only    # or ./install.sh --code-only in a clone
```

You get `xenio code` in any project folder, and the extension in VS Code, Cursor, Antigravity or Windsurf (the X in the sidebar). It uses the model keys in XENIO's `.env`; `xenio code --setup` asks for one.

**On Linux and Windows too.** On Linux commands run in a [bubblewrap](https://github.com/containers/bubblewrap) sandbox with the same rules as on the Mac: no network, your home folder out of reach, limits on memory and processes. Windows has no such sandbox, so there every command waits for your yes. [How it works there](docs/WINDOWS_AND_LINUX.md).

- **Modes** (Shift+Tab): Manual, Accept edits, Plan and Auto. Diffs to accept or reject, and `/rewind` to go back.
- **Context:** `@files`, your selection, and pasted screenshots, which XENIO's vision model reads.
- **Tools:** helpers (sub-agents), skills, hooks, MCP servers and your own `/commands`.
- **`/team <job>`:** hands a bigger job to XENIO's War Room. One diff comes back, applied only if you confirm.
- **Measured** on 16 fixed tasks with hidden checks ([evals/code](evals/code/README.md)): **15/16** on the default model, median 20 s per task.

## The DSA coach

Interview prep that teaches first and only counts your own work. Pick a pattern, learn it in small steps with a quick check after each one, then solve real problems in Python, C++ or JavaScript. Your code is judged on your Mac against visible and hidden tests.

<img src="docs/media/dsa-coach.png" alt="The DSA page: today's step on the Teach & Solve path (Two pointers, fast and slow), the pattern roadmap, progress by difficulty, level and XP, a 12-day streak with one of two monthly lifelines left, and the solve heat map" width="100%">
<sub>The real DSA page, filled with sample data.</sub>

- **Teach & Solve:** the roadmap one pattern at a time: a lesson, then problems on that pattern. The interview classics and your own sheets sit beside it.
- **A real judge:** your code runs against the tests and you get a verdict. A C++ step-through shows what your code does line by line, and a Big-O check compares your complexity with the expected one.
- **Interview practice:** strict mock interviews by level, a talking interviewer, timed contests with an Elo rating, speed drills, and a replay of each interview.
- **Habits:** a daily goal, a plan for the week, streaks with **two lifelines a month** to cover missed days, XP and levels, a heat map where each day opens what you did, and weekly and monthly reports.
- **Pace:** how disciplined you are, from 0 to 100, and what it is made of: showing up, no long breaks, working on your own, re-solving on time. It reads your patterns from your own record (when you work, which weekday slips, whether you got quicker) and says when your sheet is done at this speed. A pattern is only named when enough days are behind it.
- **An editor that helps you see:** put the cursor at a bracket and it and its partner get a box, with a line between them. One without a partner turns red.
- **Honest XP:** solving after seeing the solution earns less, and each "fix my code" costs a little.

<img src="docs/media/dsa-pace.png" alt="The Pace page: discipline 79 of 100, called Steady, with four parts; problems week by week, goals met on each weekday, submissions by time of day; and patterns such as: you are a night coder, Tuesdays slip, Easy problems are quicker now" width="100%">
<sub>Pace, filled with sample data.</sub>

## XENIO Mobile

**XENIO in your pocket, also while your Mac is off.** An Android app, and a small server of your own behind it.

<img src="docs/media/xenio-mobile.webp" alt="XENIO Mobile, five screens: the figure at rest with '3 things need you, go through them on a call'; listening, with sound running into both ears; speaking; vibing, with bars of light round its head; and Today, with the day and what needs you" width="100%">
<sub>The app's real screens, with sample data: ready, listening, speaking, vibing to a song, and Today.</sub>

**XENIO has a face here.** The agent is a figure made of thousands of points of light, drawn live on the phone. You see what it is doing: sound runs into its ears while you talk, its voice moves with the words it says, and thinking, searching, reading and writing each have their own light.

**Vibing.** Play music in any app and XENIO vibes along: bars of light stand round its head and move with the beat and the sound of that very song. When the music stops, it rests again.

<p align="center">
  <img src="native/phone/res/drawable-nodpi/p_day.png" alt="The day widget: what is next as a clock made of dots, how long until then, a button to talk, and three numbers" height="130">
  <img src="native/phone/res/drawable-nodpi/p_next.png" alt="The next widget: the time and a countdown" height="130">
  <img src="native/phone/res/drawable-nodpi/p_streak.png" alt="The streak widget: your DSA streak" height="130">
  <img src="native/phone/res/drawable-nodpi/p_talk.png" alt="The talk widget: XENIO's orb in dots" height="130"><br>
  <sub>Some of its widgets, with sample data. They take the colours of your wallpaper.</sub>
</p>

- **It calls you.** Before your reminders and what is in your calendar, for urgent mail, and when a company you wrote to is interested. The phone rings, you pick up, hear what it is about and settle it by talking: "tell them Monday at four", "yes, send it", "stop it". When all is settled it asks whether it may hang up, and does.
- **One call for everything.** Several things open? XENIO goes through them one after the other, you answer each, and it does it: sends the letter, puts the interview in your calendar, ticks off the task. Say "call me and tell me what needs me", or let it call by itself when a lot comes at once.
- **Missed it? Call back.** All missed calls stand in one notification with a *Call back* button: XENIO tells you what you missed and what needs you. Busy? *Later*, or "call me back in half an hour".
- **"Hey XENIO" works there too.** Say it while the app is open and go straight on: "Hey XENIO, call me in ten minutes". The phone recognises the name by itself; nothing leaves it before you said it. If you switch it on, it works everywhere: in other apps, with the screen off and on the locked phone.
- **It speaks.** XENIO's notifications are read to you in the same voice as on your Mac, also while the phone is locked. If you want, that voice is kept on the phone itself (132 MB, once), for when your server cannot be reached. Your briefing comes by itself every morning at nine.
- **The evening call.** At half past nine XENIO calls once more: what got done, what is first tomorrow, what still needs you, and [what you want to do tomorrow](#my-day). Something in your plan is not ticked yet? It asks: "Did you do them all, or only some?" You say "the gym and the bank, not the assignment", and your day is marked. If tomorrow begins early, it offers to wake you.
- **Your other notifications, sorted.** If you allow it, XENIO goes through WhatsApp, your bank and your college for you, tells you only what matters, and has the answer ready for your yes. Codes for signing in never leave the phone.
- **Answer from the notification.** A reply that XENIO wrote shows up with *Send it* and *Change it*.
- **One XENIO on both.** Chats, reminders and tasks stay in sync between the phone and the Mac.
- **Your Mac from your phone.** **My Mac** in the app opens the XENIO on your Mac: give it commands, answer approvals, and watch the screen live. You allow the phone once, on the Mac. Everything is one app; nothing has to be installed from the browser.

<img src="docs/media/xenio-assistant.webp" alt="Five screens of XENIO Mobile: an interview with four kinds of practice, an answer with a mark and how it could sound, the plan until the interview, the Messages page with a ready answer to Priya, and the settings with the evening call" width="100%">
<sub>Interview practice, the review of an answer, the plan until then, Messages, and the evening call. Real screens with invented people.</sub>

### My day

**Say in the evening what tomorrow is for, and wake up to a day that is planned.** "Two hours for the assignment, gym at six, call mom." XENIO puts it between what is in your calendar, hard work first, with breaks and room to breathe. Write or say it as it comes, in one long sentence and in any language: XENIO takes it apart. "You decide" plans it for you, and "nothing" makes it a chill day: XENIO stays quiet, unless something cannot wait.

<img src="docs/media/my-day.webp" alt="Four screens of My day: one sentence written as it comes; the planned day with the question which of it is for every day; a day going on, with one thing open to change its name, time and length or delete it; and a chill day with nothing to do" width="100%">
<sub>Real screens with an invented day. The same plan is in XENIO's window on the Mac, under My day.</sub>

- **Everything can be changed.** Touch a thing to give it another name, time or length, move it to the other day or delete it, with Undo. Or write it: "jog at 7", "remove the gym", "add dinner at 8:30".
- **The day repairs itself.** "I'm running late", "I need more time", "I'm tired": the rest is moved, and what does not fit any more goes to tomorrow, without a lecture.
- **"What now?"** always has one answer. "I have half an hour" gets something that fits into it.
- **What you do every day** is said once: "gym every day but Sunday at six". From then on it has its place in each day, with a streak that a chill day does not break.
- **Sunday looks back.** Two minutes on a call about the week, and one thing for the next.
- **It does not nag.** One question in the evening, and it stops asking when you do not answer. At most four silent notes a day, only for what you gave a time, and none after you left two alone. Each part has its own switch.

**Interviews.** XENIO finds them in your mail and calendar, reads up on the company and makes a plan for the days until then. Then it calls you and plays the interviewer: your project, the work itself, the basics, a problem out loud, a design, how you work with others. It asks further into what you say, lets you think, and afterwards goes through every answer with you.

**XENIO Cloud** is the part that stays awake: mail, reminders, the briefing and talking run on a small Ubuntu server of yours (it was built on a free Azure for Students machine). Only your own devices reach it, over your Tailscale network. How to set it up, build the app, and what each part does: **[docs/XENIO_CLOUD.md](docs/XENIO_CLOUD.md)**.

## The Mailroom

Your inbox, with somebody in it who reads everything and only comes to you with what matters.

The Mail page opens with a live map of the whole thing: which steps XENIO does, where it waits for you, today's numbers, and what it is doing this moment.

<img src="docs/media/mail-map.webp" alt="The map of the mailroom: Gmail and a Google Sheet on the left, XENIO reading, telling, keeping dates and writing in the middle, your yes, and Sent; the card that is working is lit" width="100%">

<img src="docs/media/mailroom.png" alt="The Mail page: 'Needs you' with a transcript to send, a call tomorrow, a campaign that is ready and a company without an address; below it a reply that waits for a yes" width="100%">
<sub>The real Mail page, with an invented mailbox.</sub>

- **It sorts and sums up.** Each new mail becomes one plain sentence: who wrote, what they want, and until when. Newsletters, adverts and frauds stay quiet.
- **It tells you the good things, too:** a kind word from a professor, an invitation, news about a placement. A nice mail from a real person gets a few words back.
- **Write one yourself:** your words, one press on Send. Or press **Answer** on any email that came in.
- **The answer is written before you ask.** Read it, make it *shorter*, *warmer* or *more formal*, or say in your words what should change. Then **Send**.
- **It answers alone only when it surely can:** a short thank-you, an answer you worded yourself in a rule, or in your outreach a company's question whose answer it knows. Such a letter waits a few minutes first, and you can stop it. Whatever names a time, a promise or something only you know waits for your yes, and XENIO says why.
- **What you have to do is on top:** documents to send, deadlines, interviews and dates that wait for your calendar.
- **It tells you the way you want:** in the morning briefing, as a notification that is read aloud, or as a call when it cannot wait, like a shortlist for tomorrow. With XENIO Cloud it works while your Mac is off.
- **You set the rules:** quiet hours, your own instructions, and a monthly limit for the model. Emails are treated as information, never as orders to XENIO.

## Outreach that runs itself

Give XENIO a list of companies: a spreadsheet, typed names, or a link to a Google Sheet that you (or another tool) keep filling. You press **Start** once.

<img src="docs/media/outreach.png" alt="A running campaign: 11 of 13 companies written to, 6 answered, 4 interested, 2 calls and interviews, and a company's question with the reply ready" width="100%">
<sub>A running campaign, with invented companies.</sub>

- **A letter for each company,** written for the role and the company from your resume, GitHub, LinkedIn and portfolio. XENIO looks companies up first and finds a shared address on their website when you have none.
- **It checks each address first.** One that surely does not work is replaced from the company's website, or left out. A letter that came back gets one second try, and you can delete such companies from the list.
- **At a human pace:** weekdays in working hours, never on a public holiday, ten letters on the first day and then up to 15 a day, two follow-ups, and never the same address twice.
- **Or send one yourself:** **Send now** on a company sends that letter at once, and its follow-ups come by themselves.
- **It reads the answers.** What it can surely answer, it answers by itself after a pause in which you can stop it. For what only you know, it writes the reply and asks you. Interviews go into your Google Calendar.
- **It tells you:** who answered, what waits for you and what goes out next, in the briefing, in the app, and whenever you ask.
- **It learns what works.** Which letters get answers, for which roles and from whom: XENIO counts it, writes more of those, and tells you only what the numbers really show. On Sunday you get the week.
- **Cheap:** it runs on small models with a monthly limit that you set.

## Everything else XENIO does

|  |  |
|---|---|
| **Talk, then keep talking**<br>Wake word, interruption, follow-up listening, and replies spoken as they arrive. On a Mac, a video on the speakers is not taken for you: its sound goes down while XENIO listens, and after an answer it waits for its name. | **A real desktop companion**<br>Open and control apps, work with files and windows, play music, and see what XENIO is doing. |
| **Approvals where they matter**<br>Permission checks sit in front of every tool action; risky actions need a clear yes, and some are blocked. | **Mission Control**<br>Conversation, voice orb, tasks, projects, schedules, memory, activity and pending approvals in one place. |
| **Fast without a model round-trip**<br>Common commands like opening apps, volume, music and time use a fast path. | **Learn anything**<br>The Teacher explains in the chat, step by step, with diagrams and follow-ups. |
| **A voice that runs on your computer**<br>English replies are spoken by an on-device Kokoro model: no network round-trip for each sentence. Choose from 28 voices in Settings and hear each one first; your phone speaks with the same one. Other languages use a remote voice.<br><img src="docs/media/voice-picker.webp" alt="Settings, Voice: 28 voices in four groups, American and British, each with a button to hear it" width="360"> | **Today**<br>A morning brief from your calendar, important mail, tasks, reminders and your DSA streak. It names the one thing to do first and can read it aloud. No model is involved. |
| **Meetings**<br>Live transcription of a Google Meet, then minutes with decisions and action items, a shared whiteboard, and a briefing before the next meeting. | **Phantom Mode**<br>XENIO takes over a chat or a task while you watch. A glow around the screen shows it is working, and Stop is always on screen. |
| **Mail that sorts itself**<br>XENIO reads new mail, tells you what matters and why, drafts the answers, and sends one alone only when your rules allow it. | **Notifications out loud**<br>Your Mac reads the banners of the apps you choose, and never a one-time code. |
| **A figure with a life**<br>Home shows XENIO as a figure made of particles. Listening, thinking, searching and speaking each look different, and it moves with your music. | **Mark and ask**<br>In a lesson, mark any sentence or line of code and ask about just that. Solutions come in the language you are coding in. |
| **Ask about your screen**<br>"What does this error mean?" XENIO looks at what is on your screen when you ask, and only then. | **Forms, filled for you**<br>"Fill this form" uses your saved details, checks every field and leaves the submit to you. The details are encrypted on your Mac. |
| **Pictures**<br>Say "generate an image of a harbour at dawn" and it appears in the chat while you go on talking. Then vary, refine or crop it. | **Checks on a schedule**<br>"Tell me if an important email arrives", "check my GitHub issues every morning". XENIO looks by itself and speaks up only when something matters. |
| **It gets to know you**<br>XENIO learns your habits and what you correct, and uses it next time. You see all of it on the Memory page and can change or delete it. | **Your languages**<br>Talk in English, Hindi, a mix of both, or German, and it answers in the same one. |
| **Chats like the apps you know**<br>Chats get short titles written by a model. You can pin, rename and search them. The list has three parts: your chats, what Reflex and Phantom Mode did on your screen, and your evening calls. | **Your data stays yours**<br>Memory you can read and edit, and backups encrypted with AES-256-GCM before they leave the Mac. |

## How it works

### 1. You talk or type

The same path serves the voice orb, the chat and the terminal. Simple commands never wait for a model, and nothing is said to be done until XENIO's own records show it was.

```mermaid
flowchart TD
    V["🎙️ 'Hey XENIO…'<br/>wake word, on this Mac"] --> R["Voice activity detection<br/>knows when you finished"]
    R --> S["Speech to text"]
    T["⌨️ Chat or terminal"] --> O
    S --> O{"XENIO orchestrator"}
    O -->|"open Spotify, volume, time…"| F["Fast path<br/>done by XENIO itself, no model"]
    O -->|"everything else"| H["Hermes Agent<br/>reasons, remembers, picks tools"]
    O -->|"build me an app…"| W["The War Room<br/>a team of agents"]
    H --> G["Every tool call:<br/>XENIO's safety policy"]
    F --> G
    G --> A["Approvals, when needed"]
    A --> C["Truth check:<br/>the reply is compared with<br/>what the tools really did"]
    C --> P["🔊 Spoken sentence by sentence<br/>+ shown in the chat"]
```

A reply that claims "Done" when a tool failed is replaced with what really happened, before it is ever spoken.

**Home** is the orb, a quick chat, and everything at a glance: the last job to pick up, what is running, your tasks, what is coming up, and how healthy each part of XENIO is.

<img src="docs/media/home.png" alt="XENIO's home screen: the orb, a quick chat, and at a glance the last War Room job (done, 16 tests passed), running jobs, tasks and system health" width="100%">

### 2. You stay in control

Every action is classified before it runs. The more it can change, the more XENIO needs from you, and anything unclear counts as **no**.

```mermaid
flowchart LR
    Q["A tool wants to act"] --> P{"Safety policy"}
    P -->|"read: a file, the screen, the time"| OK["Runs"]
    P -->|"safe change in XENIO's workspace"| OK
    P -->|"send, delete, install, push, pay"| Y["Asks you<br/>orb · Approvals page · voice"]
    P -->|"high risk"| Z["You must say 'confirm'"]
    P -->|"secrets, system files"| B["Blocked, always"]
    Y -->|"yes"| OK
    Z -->|"confirm"| OK
    Y -->|"no · silence · unclear · time-out"| N["Refused, and said plainly"]
    Z -->|"anything else"| N
```

The same policy runs inside Hermes through the `xenio-guard` plugin, so an action cannot go around XENIO by going through Hermes. Every decision is kept in **Activity**.

One real conversation, start to finish. XENIO writes a file in its workspace without asking: that is a safe change. Then you ask it to delete the file, and it stops and asks you first, saying why:

<img src="docs/media/chat-asks-first.png" alt="The chat: XENIO wrote launch-checklist.md and summed it up; asked to delete it, it shows 'Needs your yes: XENIO wants to move the file to the Trash. Asked because it permanently deletes something.'" width="100%">

<table>
<tr>
<td width="50%"><img src="docs/media/approvals.png" alt="The Approvals page: the same request waiting, with Allow for this task, Allow once, Decline and Decline and stop" width="100%"></td>
<td width="50%"><img src="docs/media/chat-done.png" alt="After the yes: 'Deleted. launch-checklist.md was moved to the Trash', with the tool shown as done" width="100%"></td>
</tr>
<tr>
<td><sub>The same request on the <b>Approvals</b> page. It expires on its own if you say nothing; silence is never a yes.</sub></td>
<td><sub>After your yes: moved to the Trash, so it can still be put back.</sub></td>
</tr>
</table>

### 3. The pieces

```mermaid
flowchart LR
    subgraph You
        Voice["Voice orb"]
        UI["Desktop app<br/>React + TypeScript"]
        CLI["Terminal"]
    end
    subgraph XENIO["XENIO, on your Mac"]
        Core["Orchestrator<br/>+ fast path"]
        Policy["Safety policy<br/>+ approvals"]
        API["Local API<br/>127.0.0.1, per-run key"]
        WR["War Room engine"]
        Desk["Desktop control<br/>apps · windows · Safari"]
        Vault["Vault + Keychain"]
    end
    subgraph Hermes["Hermes Agent"]
        Brain["Reasoning, memory,<br/>skills, MCP"]
        Guard["xenio-guard plugin"]
    end
    subgraph Work["Where agents work"]
        Tree["Isolated git copies"]
        Box["macOS sandbox<br/>for tests"]
    end
    Voice --> Core
    CLI --> Core
    UI <--> API
    API <--> Core
    Core <-->|"ACP"| Brain
    Brain --> Guard --> Policy
    Core --> Policy
    API --> WR
    WR --> Tree --> Box
    WR --> Policy
    Policy --> Desk
    Desk --> Vault
```

In depth: [Architecture](docs/ARCHITECTURE.md) · [the War Room](docs/WAR_ROOM.md) · [the security model](docs/SECURITY_MODEL.md).

## What is verified, and what is not yet

| Feature | Status |
|---|---|
| Voice, chat through Hermes, fast path, desktop control | Used daily on macOS |
| XENIO on Windows and Linux | New. Each change is installed for real on GitHub's Windows and Ubuntu machines, where XENIO's window is started and its hands write into a real editor. Not yet used daily by anyone, so voice and rare desktops are the least tried |
| Reflex (real-time control of your Mac) | **Verified in XENIO's test app** (10/10 short tasks, 6/6 long ones). Now in daily use on real apps; a few flows (like comparing prices across a shop's pages) still need work |
| War Room: full-stack apps (backend, database, page, tests) | **Verified in real runs** with real models, then checked by hand. Not every run ends verified: when the checks still fail after three rounds, XENIO says so plainly instead of calling it done. |
| XENIO Code (terminal and VS Code) | **Verified on 16 fixed tasks** with hidden checks (15/16 on the default model). `/team` was verified in a live War Room run. The terminal agent is tested on Linux and Windows in CI. The editor extension installs from this repo's release; it is not yet on the VS Code Marketplace or Open VSX. |
| Tests of agent-written code in the macOS sandbox | Verified, including escape attempts (home folder, SSH keys, network, secrets), a fork bomb and runaway memory |
| Token limits, GitHub push and pull requests | Verified |
| MCP connectors | Verified against a real MCP server over stdio and HTTP; tokens in the Keychain |
| Agents in your own Safari | Verified on a local copy of a profile page in the real Safari; a full edit on a live site with your sign-in is not yet proven |
| Figma | The plugin and its bridge are built and tested against a stand-in for Figma; a full design inside the Figma app is not yet proven |
| DSA coach: lessons, judge, interviews, contests, streaks | Used daily. The judge runs Python, C++ and JavaScript on the Mac against each problem's tests |
| On-device voice (Kokoro) | Used daily for English replies; other languages use the remote voice |
| XENIO Mobile and XENIO Cloud | In use on a real Android phone since December 2026: talking, spoken notifications, reminder calls and widgets. Newest and least tried: going through your other notifications, the evening call, planning the day, the voice that is kept on the phone, the interviews, the one call for everything and calling back, calls that end by themselves, calls about interested companies, and recording with the phone's own recorder, "Hey XENIO" in the app and everywhere, calls that open themselves on a locked phone, and My Mac inside the app |
| Mail and outreach | Tested end to end against a stand-in for Gmail, with real models, and connected to a real inbox and sheet. The first real campaign is only just starting, so there are no real reply numbers yet |
| The XENIO charm, a small astronaut that talks | A plan, a drawing, a parts list and its face, tested on a computer ([docs/CHARM.md](docs/CHARM.md)). No hardware yet |
| Meetings | Capture and live transcription verified on a real Google Meet in Safari; the later phases (minutes, room, whiteboard, briefings) are built and tested, with fewer real meetings behind them |
| Phantom Mode | Reading WhatsApp chats verified live; sending as you in a real chat is not yet proven |
| Canva | Not built |

## Get started

```bash
curl -fsSL https://raw.githubusercontent.com/tanishqnarula12/Xenio/main/install.sh | sh
```

| Then | |
|---|---|
| `xenio` | open XENIO (or: Spotlight, the Start menu or your apps, "XENIO") |
| `xenio setup` | change its key, or finish a set-up that stopped |
| `xenio health` | check every part, in plain words |
| `xenio update` | get the newest XENIO |

**The key.** Both start free and need no card. [OpenRouter](https://openrouter.ai/settings/keys) has free models (about 50 requests a day). [Nabh](https://nabh.cloud) gives 50 free credits for one model; a paid plan there adds the War Room's stronger models, pictures and Hindi speech.

**In a clone,** `./install.sh` (on Windows `install.ps1`) does the same with your copy. Every step by hand, macOS permissions and the extras: **[docs/INSTALLATION.md](docs/INSTALLATION.md)**. Every setting: [docs/SETUP.md](docs/SETUP.md).

Closing the window leaves XENIO running; **Quit** (Cmd+Q; on Windows and Linux: Settings, Quit XENIO) stops all of it.

## Safety, by design

- Every tool request is checked against XENIO's permission policy before it runs. Destructive, external or sensitive actions need your approval; high-risk ones need a stronger confirmation; secrets are blocked.
- Code XENIO did not write runs in a sandbox (macOS' own, bubblewrap on Linux): no network beyond your computer, your home folder unreadable, writes only in its own folder. Without a sandbox it is refused; only XENIO Code on Windows runs a command after your yes to that command. [How, and its limits](docs/SANDBOX.md).
- Agents never see a password. Logins are placed by a native helper after your fingerprint; tokens live in the macOS Keychain, Windows' Credential Manager or your Linux desktop's keyring (without one, a file that only you can read).
- The interface listens on this computer only and needs a per-run key. Phone access is off until you set it up, and then only your own devices reach it, over your Tailscale network. Nothing has a public address.
- A campaign never starts without your press of *Start*. Silence on a call never sends or approves anything.

More: [security model](docs/SECURITY_MODEL.md) · [prompt-injection defenses](docs/PROMPT_INJECTION_SECURITY.md) · [War Room security](docs/FOUNDRY_SECURITY.md) · [reporting a vulnerability](SECURITY.md).

## Under the hood

- **Core:** Python · XENIO's own agent harness (XENIO Code and the War Room) · Hermes Agent over ACP for chat · a permission gate and the `xenio-guard` plugin
- **War Room:** its own agent runtime on Nabh models · isolated git worktrees · `sandbox-exec` · native Swift helpers for browsers, the vault and the Figma bridge
- **Voice:** wake word · voice activity detection · speech recognition · on-device Kokoro speech (sherpa-onnx) with a streaming remote fallback
- **Interface:** React · TypeScript · GSAP · a local HTTP API with server-sent events

## Project map

```text
app/                 assistant, orchestration, safety, voice, tools, integrations
app/foundry/         the War Room: engine, agent runtime, sandbox, connectors, GitHub, Figma bridge
app/engineering/     isolated workspaces, tests, reviews
app/realtime/        Reflex: the real-time screen agent (planner, executor, screen reader, cursor)
app/mail/            mail: reading, answers, outreach, interviews
app/cloud/           XENIO Cloud: the part that runs on your server, with calls and its voice
app/ui/              local API, events, approvals, and UI controller
ui/                  React + TypeScript interface
native/              Swift helpers (orb, hands, vault) and the Figma plugin
native/phone/        XENIO Mobile, the Android app (plain Java; sherpa-onnx hears the wake word)
hermes_plugin/       xenio-guard: policy enforcement inside Hermes
tests/               Python test suite (the interface's tests are in ui/src/test)
docs/                guides, architecture, security, media
docs/history/        design notes from earlier versions
```

## Development

```bash
.venv/bin/pip install -r requirements.lock -r requirements-dev.txt
.venv/bin/python -m pytest -q          # Python tests
ruff check .                           # lint
(cd ui && npm test && npm run typecheck)
```

CI runs all of this on every pull request, plus a dependency audit and a secret scan of the whole history. See [DEVELOPMENT.md](docs/DEVELOPMENT.md) and [CONTRIBUTING.md](CONTRIBUTING.md).

## FAQ

**How is it different from Siri, Skydive, OpenClaw or Hermes?** Each of them does something better. Siri is built in and needs no setup. OpenAI's Skydive has a stronger model for controlling a Mac by voice. OpenClaw and Hermes Agent have far bigger communities, and XENIO's everyday chat runs on Hermes. XENIO's point is the mix, in one free and open project made for one person's day: it controls your Mac, calls your Android phone, plans tomorrow with you, coaches you for coding interviews, and has a team of agents that builds and tests apps. It is young and made by one student, so see [what is verified, and what is not yet](#what-is-verified-and-what-is-not-yet).

**Is there an iPhone app?** No, the app is for Android. The same pages open in any phone's browser, without the calls, the widgets and the voice on a locked phone.

**Does it run on Windows or Linux?** Yes, since December 2026: voice, chat, apps, mouse and keyboard, your day, mail and XENIO Code. It is newer there than on the Mac, and some parts are not there yet: [what works where, and why](docs/WINDOWS_AND_LINUX.md).

**Which models does it use? Does it cost money?** You choose. The chat runs through Hermes Agent with the model you set, and XENIO has a model picker that can switch to a fallback when one is slow. Free models on OpenRouter work for chat; speech and some War Room work use the keys in your `.env`. The War Room lets you set a token limit for a whole job and for each agent's task.

**Is my data sent anywhere?** Your memory, learning progress and settings stay on your Mac, and your chats too, unless you set up XENIO Cloud: then your own server keeps a copy of the chats, mail and reminders that it works with. What you ask goes to the model provider you configured. Backups are encrypted before they leave the Mac. The interface listens only on this Mac, and on your own Tailscale network if you switch on phone access.

**Can it do something dangerous on my Mac?** Every action passes the safety policy first. Deleting, sending, installing, pushing or paying waits for your yes; secrets and system files are blocked. See the [security model](docs/SECURITY_MODEL.md).

## Contributing and community

Ideas, bug reports and pull requests are welcome. Start with [CONTRIBUTING.md](CONTRIBUTING.md), pick an [open issue](https://github.com/tanishqnarula12/Xenio/issues), or ask a question in [Discussions](https://github.com/tanishqnarula12/Xenio/discussions). Report security problems privately: see [SECURITY.md](SECURITY.md). Everyone here follows the [code of conduct](CODE_OF_CONDUCT.md).

If XENIO helps you, star the repo: it is the simplest way to help other people find it.

<a href="https://star-history.com/#tanishqnarula12/Xenio&Date">
  <img src="https://api.star-history.com/svg?repos=tanishqnarula12/Xenio&type=Date&theme=dark" alt="Star history of XENIO" width="70%">
</a>

## Docs

- **Start:** [Installation](docs/INSTALLATION.md) · [Configuration](docs/SETUP.md) · [Development](docs/DEVELOPMENT.md) · [Roadmap](docs/ROADMAP.md) · [Changelog](CHANGELOG.md)
- **The War Room:** [your digital company](docs/WAR_ROOM.md) · [the vault](docs/VAULT.md) · [the Foundry](docs/FOUNDRY.md) · [API](docs/FOUNDRY_API.md) · [acceptance results](docs/FOUNDRY_ACCEPTANCE.md)
- **Safety:** [Security model](docs/SECURITY_MODEL.md) · [The sandbox](docs/SANDBOX.md) · [War Room security](docs/FOUNDRY_SECURITY.md) · [Engineering security](docs/ENGINEERING_SECURITY.md) · [Prompt injection](docs/PROMPT_INJECTION_SECURITY.md)
- **How it works:** [Architecture](docs/ARCHITECTURE.md) · [Hermes integration](docs/HERMES_INTEGRATION.md) · [Interface and local API](docs/UI.md) · [Real-time desktop](docs/REALTIME_DESKTOP.md) · [Memory](docs/MEMORY_ARCHITECTURE.md)
- **Always on:** [XENIO Cloud, outreach and XENIO Mobile for Android](docs/XENIO_CLOUD.md)
- **Features:** [Profile vault and forms](docs/AUTOFILL.md) · [The Teacher](docs/TEACHER.md) · [Image Studio](docs/IMAGE_STUDIO.md) · [Personal integrations](docs/PERSONAL_INTEGRATIONS.md) · [Screen awareness](docs/VISION_CAPABILITIES.md)
- **Team:** [Engineering team](docs/ENGINEERING_TEAM.md) · [Agent roles](docs/AGENT_ROLES.md)

## License

MIT. See [LICENSE](LICENSE).

---

<p align="center"><sub>Built to make a capable assistant feel natural to use — while keeping you in control.</sub></p>
