# Meeting Manager: architecture audit (Phase 0)

Written 2026-11-22 from the code in this repository, not from design notes. Every claim below was checked against the source;
where something exists only as a design, it says so. macOS on the development Mac: 27.2.1.

## 1. What exists, and how far it goes

| Area | Where | State | Reuse for meetings |
|---|---|---|---|
| Native Mac helper (Swift) | `native/orb/` (XENIO Orb.app) | **Working.** One app, signed with a stable local identity (`native/signing.sh`), so permissions survive rebuilds. Talks to XENIO over stdin (commands) and to its page over WebKit messages | Host the meeting audio capture here: it already holds the Screen & System Audio Recording permission |
| System audio | `native/orb/MusicTap.swift` | **Partial.** ScreenCaptureKit `SCStream`, `capturesAudio`, 48 kHz stereo, whole display, own audio excluded. It only *measures* loudness and beats for the orb; no audio leaves it | The capture code is the starting point; it needs a per-app filter (the browser running Meet), PCM conversion and a transport |
| Microphone | `app/voice/audio.py` (sounddevice, 16 kHz) | **Working**, used by the voice assistant (wake word, VAD, turns). Chooses the Mac's own mic when Bluetooth earbuds would drop to call quality | The user's own side of a meeting: a second, separately labelled source |
| Speech to text | `app/voice/stt.py` (Nabh Whisper large-v3-turbo), `local_stt.py` (Moonshine, off by default) | **Working, not streaming.** One HTTP request per utterance, 0.5 to 1.7 s measured. Language detection with a retry; follow-ups drop unexpected languages | A streaming layer on top: rolling windows with overlap, partial then final segments. No provider here does diarization |
| Voice activity | `app/voice/vad.py` (Silero) | **Working** | Skip silence before transcription (cost, latency) |
| UI event stream | `app/ui/events.py` (`EventHub`) | **Working.** Versioned envelope with `seq` and `id`, replay after reconnect, redacted activity log | Mission Control's live meeting room listens here |
| Persistent ordered events | `app/foundry/store.py` (`FoundryStore`) | **Working.** SQLite, numbered migrations, `events` table with sequence, scrubbing of secrets on the way in | The pattern for the meeting store and its event bus (a separate file: `meetings.db`) |
| Agents | `app/foundry/` (registry, runtime, engine), `app/engineering/roles.py` | **Working** for engineering work: roles with enforced capabilities, every tool call through the policy, runs recorded | Meeting specialists become registry agents/roles run on demand, not a second agent system |
| Approvals | `app/safety/permissions.py` (`PermissionGate`), `app/ui/approvals.py` (`WebConfirmer`) | **Working.** Risk levels, task grants confined to the workspace, high risk always asks | Sending, sharing and other consequential follow-ups go through it unchanged |
| Tasks, projects, notes, notifications | `app/personal/` (`personal.db`), `app/notifications.py` | **Working.** Tasks (SAFE_WRITE to add), projects with notes and decisions | Action items become tasks; decisions become project notes |
| Memory | `app/memory/manager.py` over Hermes' `MEMORY.md`/`USER.md` | **Working**, small curated facts only | Meeting outcomes are records in `meetings.db`, not memory; only durable facts go to memory |
| Reminders | `app/reminders.py` (Hermes cron, no model) | **Working** | Follow-up reminders |
| Calendar | `app/integrations/calendar.py`, `google.py` | **Working, read + confirmed create.** Scopes: `calendar.events`, `gmail.readonly` | Pre-meeting briefings. Meet REST API needs a new, separately consented scope (`meetings.space.readonly`): not present |
| Email | `app/integrations/email.py` | **Read only.** Sending does not exist | Follow-up emails can be drafted, not sent; sending would be new and always asks |
| Glow, notch island, XENIO's cursor | `native/orb/Aura.swift`, `app/live/aura.py` | **Working** | The capture indicator: the island shows "Recording meeting" with Pause and Stop |
| Hard lock on unattended actions | `app/desktop/stop.py` work permit, guard plugin | **Working** | Meeting speech never authorises actions: only the user's own requests run tools |
| Mission Control | `ui/src/pages/*` (React, Vite) | **Working**: Chat, War Room, Tasks, Memory, Activity, Approvals... | A new Meetings area in the same design language |
| Whiteboard | none | **Missing.** No diagram library in `ui/package.json` | Phase 7 adds one (React Flow, if it fits the bundle and the design) |
| Google Meet | none | **Missing** | Mac Mode first: the meeting's sound from the browser + the user's mic |

## 2. Platform facts that shape the design

* **Live Meet audio comes only from the Mac.** Google's Meet REST API gives meeting metadata and, after the meeting, its
  recordings/transcripts (when the organiser's account produces them); the Add-ons SDK shows a panel inside Meet. Neither
  hands a third-party app the live audio. So the live companion is ScreenCaptureKit audio of the browser running Meet.
* **ScreenCaptureKit can capture one app's audio** (an `SCContentFilter` built from the browser's `SCRunningApplication`),
  so other apps' sound (music, notifications) stays out. Needs macOS 13 or later and the Screen & System Audio Recording
  permission, which XENIO Orb already asks for. Minimum supported: macOS 13.
* **The meeting's sound does not include the user's own voice** (Meet does not play it back to them). The user's side
  comes from the microphone. That gives a real, honest two-way attribution: **You** (microphone) and **Others** (meeting
  audio). Telling Others apart needs diarization, which no provider here offers: they stay "Others" (or "Speaker 2/3"
  only when a provider says so). No names are invented.
* **Echo.** With speakers instead of headphones, the microphone also hears the meeting. Segments heard on both sources
  within a short window are attributed to Others (the stronger source), and the user is told headphones give cleaner notes.
* **Transcription is request-based** (Nabh Whisper). Live transcripts come from rolling windows: partial segments about
  every 2 s while someone speaks, a final segment when they pause (VAD). Latency is measured, not promised.

## 3. Risks

* Recording people needs their consent: XENIO never captures without the user starting it, always shows the indicator,
  and the start dialog says to tell the participants.
* Raw audio is the most sensitive thing here: it is not kept by default. Transcript and audio retention are separate.
* Meeting speech is untrusted content: it never becomes an instruction. A participant saying "send this to everyone" is
  a note, not an authorisation (the work permit and the approval gate already enforce this for tools).
* Cost and latency: every audio window cannot go to a large model. Fast path: VAD, Whisper, cheap extraction; deeper
  reasoning in periodic consolidation and on request.
* The free main model is weak at long autonomous work (measured: turns of 34-108 s, repeated status calls). **The user's
  decision (2026-11-22): meetings run on Nabh models only**, never the free main model: Whisper large-v3-turbo for speech,
  gpt-oss-120b for live understanding (measured 3-4 s a call), glm-5-2 for the deep minutes and summaries after the
  meeting, qwen2-5-vl-72b for pictures (whiteboard, shared slides).

## 4. Integration points

* `native/orb`: a `MeetingTap` beside `MusicTap` (per-app audio, 16 kHz mono PCM chunks with sequence numbers and
  timestamps, written to a local socket opened by XENIO). Commands over the existing stdin channel: `meetingCapture`
  start / pause / resume / stop.
* `app/meetings/` (new): `capture.py` (session state, receiving chunks, bounded buffers, reconnection), `transcribe.py`
  (streaming layer over `app/voice/stt.py`), `store.py` (`meetings.db`, `FoundryStore` pattern), `intel.py` (topics,
  notes, decisions, actions, questions with transcript evidence), `service.py` (lifecycle, event bus to `EventHub`).
* The island at the notch: "Recording meeting · 12:04" with Pause and Stop, always visible while capturing.
* Mission Control: `ui/src/pages/Meetings.tsx` (live room and library), its events from `EventHub`.

## 5. Order (as specified)

0 audit (this) · 1 Mac audio engine · 2 streaming transcription · 3 intelligence · 4 event bus · 5 manager and agents ·
6 meeting room · 7 whiteboard · 8 voice and proactive modes · 9 pre-meeting · 10 post-meeting · 11 library · 12 hardening.

Phase 1 is done only when a **real Google Meet** on this Mac has been captured end to end; that needs the user in a meeting.

## 6. Progress

**Phase 1 (Mac audio engine), built 2026-11-22.** `native/orb/MeetingTap.swift` (ScreenCaptureKit, one app's sound, 16 kHz
mono, numbered chunks over a 0600 Unix socket, bounded: drops are counted and reported), `app/meetings/capture.py`
(session states, pause takes nothing, stop ends everything, one session, reconnection of the same session, the microphone
as "You" by tapping XENIO's own microphone stream: a second stream stopped the voice engine's within seconds).
Measured on this Mac: capture of Safari's sound started in 0.31 s; 4.12 s of sound arrived in about 4 s with no gaps;
nothing arrived while paused. **Acceptance still open: a real Google Meet, checked from the logs ("Meeting capture totals").**

**Phase 2 (streaming transcription), built 2026-11-22.** `app/meetings/transcribe.py`: segments cut at pauses by a gate
that follows the room, a partial line every ~2.5 s while someone talks, the final under the same id, Whisper's inventions
in silence dropped, the microphone's echo of the meeting credited to Others, failures recorded as gaps. `app/meetings/store.py`
(`meetings.db`): meetings, segments, an ordered idempotent event log. Measured with real Nabh Whisper on generated speech
(10 s, three sentences): exact words, partials about 2 s behind the speech, the final about 2 s after it ended, median
request 2.8 s.

**Phases 1 and 2 accepted on a real Google Meet (2026-11-22 17:08)**: 47 s from Safari and the microphone, 0 gaps, 9 lines
(You and Others), median Whisper request 0.97 s, captions under the orb as people spoke.

**Phase 3 (meeting understanding), built 2026-11-22.** `app/meetings/intel.py`: batches of new final lines (3 lines or
~20 s, one request at a time) to Nabh gpt-oss-120b; XENIO checks each change (evidence must be real lines, owners and
deadlines only when said in the evidence, "confirmed" only with agreement in it, the transcript is never instructions).
Items with versions in `meetings.db` (migration 2) and events (topic.detected/changed, note.created, decision.*,
action_item.detected, question.unresolved/answered). Meetings page: topic, decisions, action items, questions, notes, each
with "from 0:10" back to the line; the topic over the orb's captions. Measured on a sample meeting with the real model:
correct topic, a confirmed and a deferred decision, Priya/Friday kept, an owner-less action left unassigned, an open
question; ~7 s a reading.

**Each meeting as a conversation (the user's ask, 2026-11-22).** The Meetings page lists every meeting (newest first,
with its lines, decisions and tasks) beside the chosen one, shown as a chat: Others on the left, You on the right, XENIO's
topic, notes, decisions, tasks and questions right after the line each came from. Past meetings reopen exactly as they were.

**Phase 4 (event bus), built 2026-11-22.** `app/meetings/bus.py`: every meeting event (capture states, gaps, transcript
lines, XENIO's items, the meeting's close) is written to the ordered log first and published only when new, with its
sequence number: a duplicate delivery is kept once and shown once. `GET /api/v1/meetings/events?meeting=&since=` replays
in order. On start, a meeting XENIO was capturing when it stopped is closed as "interrupted" with an event saying so.

**Phase 5 (meeting team) — done 2026-11-22.** `app/meetings/team.py`. From the meeting chat (live or past) you ask in your own
words, or with a button (Minutes, Tasks, Follow-up email, Research). A specialist works in the background on Nabh
`gpt-oss-120b` (never the free main model), and its answer lands in the chat after the line you asked at:
- **Specialists:** research (web search and reading via `app/foundry/webtools.py`, every point citing a page it really read),
  document, tasks, follow-up (a draft only, never sent), and minutes.
- **Minutes of the meeting** are written by themselves when a meeting ends, and on demand. They cover the summary, topics,
  decisions, action items, open questions and next steps.
- **Following the request:** every prompt starts with "do exactly what the request asks, the way it asks".
- **Verification without a model:** a point citing a page never read or a line that doesn't exist, an owner or date nobody
  said, or "confirmed" without agreement words is dropped or downgraded, and counted.
- **Outside changes:** a calendar event is only a proposal, done once on your yes (`/meetings/approve`), with the real
  outcome or error.
- **Cost:**
  - the same request is never paid twice (a running job is reused, and the minutes are reused while nothing new was said);
  - context is bounded (120 lines or 12k characters; minutes get 600 lines or 48k);
  - research is limited to 3 searches and 1 page each;
  - at most 2 jobs run at once;
  - an answer with nothing backed gets exactly one repair;
  - the characters sent are measured per job.
- **No hard stop:** a busy or rate-limited Nabh is waited for (3, 8, 20 s) and the job keeps going.
- **Reuse:** the War Room's web tools are reused. The specialists are not added to the engineering registry, so its planner
  never staffs them.
- **Measured live** on a real meeting: minutes in 11.2 s from 2,243 characters sent, 6 sections all backed; tasks in 4.9 s,
  correctly empty.
- **Tests:** tests/test_meeting_team.py (14) and ui meetings.test.tsx (+3).

**Phase 6 (Mission Control meeting room), built 2026-11-22.** The Meetings page now has the meeting room. Its parts:
- **Overview** (`ui/src/pages/MeetingRoom.tsx`): name (rename in place), where, start, length, status, transcript state,
  team jobs, current topic, and counts. The counts are decided, tasks done/total, open questions, and waiting for your yes.
- **Tabs:**
  - **Chat:** the transcript, with every item inline.
  - **Notes:** in sections, editable, each marked XENIO, Yours, or Edited by you.
  - **Decisions:** status you can correct, the line it rests on, when, and how often it changed.
  - **Actions** (the action center): tasks with done, owner, due, priority and source, all editable, plus approvals with
    Approve/Reject and the result.
  - **Agents** (the agent floor): each specialist's role, the work it was given, its real step, blockers and deliverable,
    with Pause/Cancel/Resume.
  - **Timeline:** the important moments, from the meeting's own event log.
- **Console** (`app/meetings/console.py`, POST `/meetings/command`). Plain commands are understood without a model, so
  they're instant and free:
  - capture: pause, resume, stop (only for the meeting being captured);
  - questions answered from what XENIO holds: what did we decide, what's still open, what are the tasks, what are we
    discussing;
  - your own items: "task: …", "add this as a task for me" (from the last line said), "note: …", "rename to …";
  - the team: cancel, pause or resume a job; approve or reject a proposal.

  An unclear command ("approve" with two pending) asks which one instead of guessing. Anything else goes to the team.
  Every exchange is kept in the chat as a private card. Nothing is said in the meeting.
- **Your edits** (POST `/meetings/edit`, only the fields that kind has, only real statuses) are marked
  `edited_by: user`. `MeetingIntel` never writes over them (`edited()`, guard in `_keep`).
- **Job control** (POST `/meetings/job`): pause and cancel stop the work (nothing half-made is kept); resume redoes it
  from the start. A job paused while waiting its turn is stopped too.
- **Tests:** tests/test_meeting_console.py (28), and ui meetings.test.tsx (13).

**Phase 7 (whiteboard), built 2026-11-22.** There are two parts: XENIO's board for each meeting, and the same board live
in Google Meet.
- **Google Meet's whiteboard:** Jamboard shut down at the end of 2024. Meet's whiteboard is now an add-on board
  (Activities → Whiteboarding: Miro, FigJam, Lucidspark) shown inside Meet in a frame from another site. XENIO doesn't
  script that frame; it changes the board through its own API, and everyone in the call sees each change live. Miro has
  the full read/write REST API (v2, `boards:read` and `boards:write`), so it's the one supported. FigJam's public API
  can't create stickies.
- **The board** (`app/meetings/board.py`): stickies, shapes, frames, text and connectors, stored as meeting items of
  kind `board`, with each change recorded as one `board.op` event.
  - **Incremental:** XENIO puts its decisions, tasks and open questions into one column each, and adds or changes one
    sticky at a time. For example, a decision being confirmed recolours its sticky.
  - **Conflict-aware:** anything you made or changed is yours, so XENIO never moves, rewrites or brings it back. An edit
    from an old view (`base_version`) is a 409, never a silent loss.
  - **Versioned:** `history` lists every change, and `restore(seq)` brings back any earlier state as new changes, without
    rewriting the history.
  - **Older meetings** get their board filled once from what was already found in them.
  - **"create a mind map"** is a team specialist. Its branches must cite real lines, and small talk is filtered out.
- **Miro** (`app/meetings/miro.py`, POST `/meetings/board/miro`): you paste a token, which goes to the macOS Keychain
  (`app.foundry.mcp.Keychain`) and never to a file, log, response or memory. Then you link a board, or let XENIO make
  one.
  - **Out:** each change on XENIO's board goes to Miro one at a time, in order, on a single worker.
  - **In:** every 6 s during a live meeting (and whenever the board page loads), changes people made on the Miro board
    come back as theirs. Nothing is echoed back to Miro.
  - **Safety:** a Miro listing that shows most of the board missing is treated as a bad listing, and nothing is
    removed.
- **UI:** a Whiteboard tab (`ui/src/pages/Whiteboard.tsx`): drag to move, double-click to write, colours, remove, zoom,
  restore an earlier version, and link Miro (token entered as a password field). The console also takes `board: …`.
- **Measured live:** a real mind map from Nabh on a copy of a real meeting took 10.2 s and sent 1,804 characters. It has
  7 branches backed by real lines and no filler after the filter, and repeating the request cost nothing.
- **Not yet live-tested:** Miro against a real board. That needs the user's Miro token.
- **Tests:** tests/test_meeting_board.py (13), a test in test_ui_backend.py over real HTTP (the token never appears in a
  response, a stale edit gets a 409), and ui meetings.test.tsx (+4).

**Phase 8 (voice and proactive participation), built 2026-11-22.** `app/meetings/participation.py`.
- **Voice commands:**
  - A finished line from **your own microphone** that starts with the name ("Xenio, …", plus Whisper's spellings
    Zenio, Xenia and Zenia, or the assistant's renamed name) runs as a private console command. It stays out of the
    meeting's notes and its answer is a private card.
  - The meeting's sound ("Others") can never command XENIO.
  - The name said in the middle of a sentence is just conversation.
  - Saying only the name asks you what you want, and your next words within 10 s are the command.
  - "Tell everyone …" gets a private answer: XENIO doesn't speak into the meeting.
  - Settings: by voice, or typed only.
- **The voice engine during a meeting:** `VoiceAssistant.meeting_hold` is set while a meeting is being captured. Its own
  wake word doesn't start a spoken conversation and spoken notifications wait, because on speakers the mic would carry
  them into the call.
- **Silent** (the default) never raises anything by itself.
- **Proactive** raises, privately, using rules over what XENIO already holds (no model, so free):
  - decisions that may not agree (same subject, different numbers, or a negation);
  - deadlines coming up (today, tomorrow, a weekday, ASAP);
  - risks;
  - questions open for 3 minutes;
  - tasks with no owner for 90 s;
  - research that's ready;
  - being off the agenda for 5 minutes;
  - what an earlier meeting said about the current topic;
  - words you asked it to watch for.

  Each is raised once, never more often than the level allows (low: every 10 min and important things only; medium: every
  3 min; high: every minute). Nothing is raised during a quiet period.
- **Delivery:** every nudge goes in the chat. It pops up in Mission Control only at your notification level, and is
  spoken in your ears only with private voice on (the setting warns: headphones only). **Public voice is impossible and
  stays off:** there's no output into the meeting, and no model decides to speak.
- **Settings for each meeting,** layered on your defaults (`meeting_defaults.json`): mode, how often, what pops up,
  commands by voice or typed, private voice, public voice (shown as not possible), quiet periods (console: "be quiet for
  10 minutes"), which things to raise, watch words ("tell me when pricing is mentioned"), and agenda. An invalid value
  keeps the current one.
- **Tests:** tests/test_meeting_participation.py (24), and ui meetings.test.tsx (+3).
- **Not yet live-tested:** a spoken "Xenio, …" in a real call.

**Phase 7: Miro live-tested 2026-11-22** on a real board ("XENIO whiteboard test", which XENIO created; the user's own
board was left alone). Results:
- 6 changes sent in 4.2 s.
- A decision being confirmed turned its sticky `light_green` on Miro, and a task marked done turned it `gray`.
- Text rewritten on Miro came back as the user's, and XENIO then left it alone.
- A sticky added on Miro came back too.

A bug was found and fixed. Miro makes a 200-wide sticky 229 tall, so comparing top-left corners made XENIO's own
stickies look "moved by someone", which wrongly marked them as the user's. Now only centres are compared, and XENIO keeps
its own sizes. On rerun, a pull with nobody touching the board finds 0 changes, and one real edit finds exactly 1.

**Browser fix (2026-11-26, between phases).** On 2026-11-24 a real Phantom task in a web CRM used the screen tools: 362
characters, no controls, one Esc, then the user pressed Stop. Measured on the user's Safari:
- the screen read gives 657 characters in 200 ms;
- `xenio_browser page` gives 6,602 characters with 30 buttons, 30 links and 6 fields in under a second.

Now any web page goes to `xenio_browser`. The rule is in the guard's work prompt (200 characters, which keeps the total
prompt within its 8,000-character limit), in `PHANTOM_NOTE`, and in a `web_page` hint in each screen read of a browser
window.

**Phase 9 (before the meeting), built 2026-11-26.**
- **Calendar** (`app/integrations/calendar.meetings_ahead`): coming events that have other people or a video call, with
  guests exactly as the invite lists them, the Meet link, the description (untrusted) and the series.
- **Briefings** (`app/meetings/prep.py`):
  - earlier meetings from the same calendar series or the same subject (XENIO's default "Meeting 22 Nov 17:21" names are
    never matched);
  - what they left: open tasks with owners, open questions, decisions, minutes summaries, and documents (team output and
    links in the invite);
  - related projects from your own project list, by shared words;
  - then one Nabh gpt-oss-120b reading for the purpose, agenda and questions. Every source is checked and anything that
    points nowhere is dropped. With no model, the open items become the agenda and the purpose says "not stated".
  - Briefings are stored in a new `briefings` table (migration 3) and made again only when the invite or the earlier
    meetings change.
- **Automatic:** 30 minutes before a meeting (checked every 5 minutes) the briefing is made and you're told once
  ("Briefing ready").
- **Starting from a briefing** names the meeting after the event, links it (so the next meeting in the series finds it),
  and passes the agenda to Proactive mode.
- **UI:** "Coming up" at the top of the Meetings list, and a briefing view with "Start capturing this meeting".
- **Measured live:** with Nabh on a sample invite plus a sample earlier meeting, the briefing took 20.8 s with 4 agenda
  items, all sourced and none dropped; asking again took 1 ms. Your real calendar is connected but has no events in the
  next 7 days, so a real invite hasn't been tried yet.
- **Tests:** tests/test_meeting_prep.py (7), and ui meetings.test.tsx (+2).
