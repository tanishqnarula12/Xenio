# XENIO Cloud and XENIO Mobile

XENIO Cloud is a small part of XENIO on a server of your own. It keeps working while your Mac is off: it reads and
answers mail, runs outreach campaigns, reminds you, writes the morning brief, and talks with you. The rest of XENIO
(your files, your screen, the War Room) stays on your Mac.

## The server

- **Where:** any small Ubuntu server. It was built on a free Azure for Students machine.
- **Set it up:** Settings > XENIO Cloud. Paste one command into Azure's Cloud Shell, paste the line it prints back into
  XENIO, and sign the server in to your Tailscale network. XENIO does the rest.
- **Who can reach it:** only you, over your own Tailscale network. The page has no public address, and the server
  answers only the account that owns the Mac.
- **Who sends mail:** either the Mac or the server, never both. The mail queue moves to the server when it is set up.
- **Updates:** Settings > XENIO Cloud > *Update the server* appears when your Mac has newer code or a newer app.
  Reopen XENIO first when you have just updated it.

## Outreach from a Google Sheet

A campaign can take its companies from a file, from a list you type, or from a link to a Google Sheet.

- **Columns:** Company, Contact name, Email, Role, Website, Note. XENIO matches other names too, and you can correct it.
- **It stays linked:** XENIO looks into the sheet every 10 minutes and adds new rows. A person who is in the campaign already
  is not added again, and nobody gets the first letter twice.
- **Access:** the sheet can be open to anyone with the link. Otherwise you allow `spreadsheets.readonly` once on Google's
  own page. XENIO cannot change a sheet.
- **Pace:** 10 letters on the first day, 5 more on each day it sent, up to the number you set (15 at first). Letters go
  out on weekdays from 9:30 to 17:30, and not on public holidays. Which days those are comes from Google's public holiday
  calendar for your country, read once a week without a sign-in; India, the UK, Germany, Singapore, the UAE, the USA, Canada
  and Australia are known.
- **It learns what works:** for each kind of role it counts which first letters got an answer: short or long, how they begin,
  what the subject says, when they went, and to whom. A letter counts after six days. XENIO writes more in the way that does
  better, but keeps trying the other one. It says "short letters work better" only with at least 15 letters of each kind and
  when the numbers make it at least 90 % sure; before that it says that it is still too early.
- **Wrong addresses:** before a letter goes, XENIO looks whether the address stands on the company's website, and asks a public name
  server (dns.google) whether its domain takes email. A shared address that is not on their website is replaced by the one that is.
  One that surely does not work is left out. One that is only not shown anywhere is written to last, and when two of those come
  back, the others of that kind are left out too. Nobody can ask a mailbox whether it exists, so a few letters still come back.
- **A letter that came back** goes once more, to another address on their website when there is one.
- **Delete** companies that were skipped or came back, one by one or all of them, with Undo. The linked sheet does not bring them back.
- **The week on Sunday:** what went out, who answered, what works, and what comes next. Or ask: "what works best in my outreach?"
- **Your yes:** nothing goes out before you press *Start*. For a linked sheet that covers the companies added later, and
  the page says so. Chat can prepare or pause a campaign, but it cannot start one.

## XENIO Mobile, the Android app

`native/phone` is an app of about 13 MB in plain Java. Its one library is sherpa-onnx, which recognises "Hey XENIO"
(Apache License 2.0). It opens XENIO Cloud's page and adds what a page cannot do:

- **Notifications that are read to you**, also while the phone is locked: XENIO's own, and from other apps only what matters,
  when you allowed that (see [below](#your-other-notifications)).
- **Your day at 9:** the briefing comes by itself every morning, with your name: your calendar, reminders, mail and tasks.
  The server sends it when your Mac is off. Calendar events are announced about ten minutes before they start.
- **Calls:** XENIO rings about five minutes before each of your reminders, twelve minutes before what is in your calendar,
  and for urgent mail (that one not in your quiet hours). A reminder set for the next minutes rings when it is due, and one
  that repeats within six hours stays a notification. You pick up, hear what it is about, unlock the phone, and then you
  talk: it can change your calendar, set a reminder, look something up or answer an email. A letter is read to you and goes
  only after your "yes", spoken or touched, and then comes the next one that waits. Say "bye", or hang up.
  When a company that you wrote to is interested, or asks you something, XENIO calls you too, right when it answers. At night it
  waits: the call comes when your quiet hours end. You hear what they said and the answer. When the answer has a gap that only you
  can fill, like a time, XENIO asks for it. When it goes by itself in some minutes, "stop it" keeps it back.
  When your words could not be understood on the way, XENIO says so and listens again by itself, twice.
  When it is settled, XENIO asks "Shall I hang up, sir?" and your yes ends the call. When you say nothing, it asks once, and then says goodbye and
  hangs up by itself. Silence never sends or approves anything.
- **One call for everything.** When several things are open, XENIO goes through them in one call: what you missed, then each
  thing that waits for your word (a letter to send, a date for your calendar, something you had to do), then the news. You
  answer each, XENIO does it and goes on. "Next" skips one, a question in between does not lose the place, and silence or
  hanging up settles nothing: what is left waits in the app. It starts when you say "call me and tell me what needs me",
  from the button on the first screen or on Today, and by itself: when three or more notes come within a quarter of an hour
  and at least two things need you (at most once an hour, never in your quiet hours), or when several answers have waited
  for hours.
- **Missed calls** stand in one notification with **Call back**. One call: XENIO tells you that one thing. Several: it goes
  through all of them, and through whatever else needs you. On a locked phone you unlock first. If the phone was off or
  had no internet, a call that comes more than ten minutes late is shown as missed.
- **The evening call:** once a day, at 21:30 until you choose another time (Menu, This app, or "call me at ten for the wrap-up").
  You hear what got done (DSA, tasks, interviews, outreach, mail, what you spent), what is first tomorrow, what is due, and the
  weather when it matters. Then you settle what still waits, as in every call. When tomorrow begins before noon and nothing of
  yours rings before it, XENIO offers to wake you an hour earlier; "no, at 7:30" works too. It waits while something in your
  calendar goes on or you two are talking, up to 90 minutes; after that you get a note and no call. When there is nothing to
  tell, it does not call. What you spent is said in the call and never stands on the locked screen. No model is involved.
  "How was my day?" and "good night" tell it at any time.
- **My day:** planned the evening before, in that call or in your own words at any time ("plan tomorrow: …", "you decide", "chill day tomorrow", "what's my plan", "I'm running late", "done with the gym",
  "gym every day at six"). On Sundays the call is about your week. Planning, the week and the silent notes have a switch each (Menu, This app).
- **What you got done:** when something in today's plan had its time and is not ticked, the evening call asks for it first. "All of them", "only the gym", "everything except the bank", "gym ho gaya, assignment nahi" and
  "I'll finish it after this call" are read by plain rules; only what they cannot read whole goes to the small model, and that can name nothing that was not asked. What you did is ticked, on your task list too; the rest goes to
  tomorrow; what you did not speak of stays open. "Wait, I did the gym too" corrects it for five minutes. "Don't ask me this again", three evenings without an answer, or its switch ends the question.
- **XENIO's voice on the phone itself:** Menu, This app, *My voice on this phone*, *Get it*. 132 MB, once. The app tries how fast your phone speaks with it: quick ones use it in talks and calls too, slower ones
  for short notes, and one that is too slow takes it off again. It is used when your server cannot be reached or has no voice; to understand and answer you, XENIO still needs the internet.
- **Later:** the middle button while it rings, or "call me back in half an hour" in the call. XENIO calls again, after 15
  minutes when you name no time.
- **On the locked phone** a call opens over the lock screen. Android can refuse that, so the app checks each time whether the
  call really opened: if not, it lights the screen, and opens the call itself when you allowed "Display over other apps".
  When something is in the way, the app says so on its first screen, with the button that leads to the right switch.
  *Do not disturb* keeps XENIO's calls quiet unless you let the app through.
- **Talk without unlocking** (Menu, This app) is off at first: XENIO tells you why it calls, and you unlock the phone to
  answer. Switched on, you pick up and talk. Then whoever holds your phone during a call can talk to XENIO as well.
- **"Hey XENIO":** while the app is open and XENIO has nothing to do, the phone listens for the name with the same small
  model as your Mac. It runs on the phone alone, and Android shows its green microphone dot meanwhile. Only the last second
  is held in memory; when the name was said, the sound from there on goes to your server like any other question. It stops
  when you leave the app, lock the phone or switch it off (Menu, This app). A word that sounds alike can wake it: it then
  waits six seconds, and is quiet again when nobody speaks. It needs a 64-bit phone, as nearly all are.
- **"Hey XENIO everywhere"** (Menu, This app; off at first) listens also when the app is not open: always, or only while the
  phone charges. Say the name, wait a moment, and XENIO's call opens over whatever is there; on the locked phone you unlock
  first, unless you allowed talking without it. Opening over other apps needs Android's "Display over other apps"; without
  it you get a note to touch. Android shows a permanent note and the microphone's dot meanwhile. Good to know:
  - A normal app has no use of the low-power chip that "Hey Google" runs on, so *Always* costs battery. While the room is
    quiet the model rests and only the loudness is measured.
  - It is stricter than in the open app. With computer voices it knew the name in 21 of 30 sentences and was never wrong in 50
    minutes of other talk (in the open app: 24 of 30, and wrong four times). Real rooms and voices differ.
  - During phone calls, and while another app records, Android gives it silence.
  - After a restart of the phone or an update of the app Android wants one touch: XENIO leaves a note for that.
- **Talking:** the app records with Android's own recorder, and music pauses while you speak. When the speech service is busy the server
  asks again for some seconds instead of losing what you said.
- **Your yes on the notification:** when XENIO wrote an answer to an email, the notification shows it, with *Send it* and
  *Change it* (you type what should be different). A date that somebody proposes has *Put it in* and *Leave it out*. This
  needs Android 12 or newer, and the phone asks to be unlocked first.
- **XENIO's own voice:** the server speaks with the same Kokoro voice as your Mac, also after you chose another one in Settings, Voice. It is set up in the background after an
  update (about 200 MB, over the server's own line) and runs as a separate user that cannot read your mail. Until it is
  there, for text that is not in Latin letters, and when the server cannot be reached, the phone's own voice reads.
  While your Mac is on, the Mac makes the voice for the phone (it is about three times as fast as a small server); the server does it alone when
  the Mac is off. XENIO calls you "sir"; your name is only in the morning briefing. **Louder** (Menu, This app) lifts the phone's volume to three
  quarters while XENIO speaks and puts it back afterwards.
- **Your chats:** Menu > *Chats* has those from the phone and those from your Mac: search in every word, read one, or go on
  with it by typing or talking. The Mac brings what changed twice a minute, and what you say on the phone goes into the Mac's
  list. A chat that you delete on the Mac goes here too. The copy lies on your own server only, readable by XENIO alone.
- **Music:** while the app is open and any app on the phone plays a song, XENIO's figure moves with its beats. Android hands
  over the sound that comes out (not the microphone, though it asks for that permission); it is measured on the phone, and
  nothing of it is kept or sent.
- **Widgets:** in dots and in the colours of your wallpaper: your day (what needs you or what is next, and three numbers to
  touch), what is next with a countdown, your outreach (every company a dot), your DSA streak, and the orb to talk to. Add
  them in the app (Menu, This app). There is also a quick settings tile.

### Your other notifications

Off until you allow it: Menu, *This app*, *Go through them for me*. Android then opens its own page where you switch XENIO Mobile
on. If it says **Restricted setting**, as it does for apps from outside the Play Store: open XENIO Mobile's app info (there is a
button), touch the three dots at the top, *Allow restricted settings*, and try again.

- **What it does.** WhatsApp and other chats, your bank, your college: XENIO reads what comes, tells you what matters, and rings
  only when one person writes that it is urgent. A date in a message becomes a reminder. The rest waits on the *Messages* page
  without a sound. Ask: "any messages?", "what did Priya write?", "how much did I spend today?"
- **Your yes sends.** An answer may be ready on the notification, on the page and in a call. It goes out through the chat's own
  notification, from your phone, and never without your yes. That works while the chat's notification is there; when it is gone,
  XENIO says so.
- **What leaves the phone.** Codes for signing in never do. The rest goes to your own server, sealed like everything else, is
  kept for three days and never goes to the Mac. Chats are read by the same model as your mail, through Nabh. What your bank
  writes is read by plain code only, and its amounts are never read out loud from a notification.
- **What it costs.** About 3 paise for each chat that is read, and at most 60 a day. A busy group is looked at every ten minutes
  at most, and only when a word in it could matter to you.
- **Which apps.** Each app has its own switch. XENIO's own notes, the system's, Gmail and the calendar are left out: those it
  knows from the source.

This uses what Android itself offers. XENIO does not sign in to WhatsApp and uses no unofficial client, which could get your
number blocked.

### Interviews

For each interview in your calendar the *Interviews* page has what the company does, what of yours fits, likely questions, what
to ask them, and a plan for the days until then. XENIO offers a practice call the evening before.

- **A real one:** it calls and plays the interviewer: you, your project, the work, the basics, a problem out loud, a design, how
  you work with others, why them, and then your questions. It asks further into what you said. *Whole* takes about 20 minutes,
  *Technical* 15, *HR* 10, *Short* 8.
- **It waits for you.** It knows a pause for thinking from the end of an answer, and one answer may take five minutes.
- **What you get after it:** a mark for each part, what was good, what to work on, and for each answer how it could sound, made only
  from what you said and what is in your papers. *Coach me* gives you a tip after each answer.

### Build it

```sh
native/phone/build.sh
```

It needs a JDK, Google's build tools and the Android 36 platform in `~/Library/Caches/xenio-android` (or in
`XENIO_ANDROID_TOOLS`); Google's own licence applies to its tools. The first build also fetches sherpa-onnx (about 39 MB) and
its model, and checks both. The app is made for your server's name, which it takes
from XENIO's data folder. The app and its signing key stay in that folder and never go into the repository. **Keep the
key:** Android accepts an update only when it is signed with the same one.

Then press *Update the server*, open XENIO Cloud in the phone's browser, and choose Menu > *Get it*.

### How notifications travel

The server encrypts each notification for your phone (RFC 8291) and hands it to Google's push service, which cannot read
it. There is no Firebase project. The way the app asks the phone's Google service for an address was learned from
[UnifiedPush's embedded FCM distributor](https://codeberg.org/UnifiedPush/android-embedded_fcm_distributor) (Apache-2.0).
Google does not document this way for apps, so it could stop working one day.

## How far it is tried

The app has run on a real Android phone since December 2026: talking, spoken notifications, reminder calls, widgets and the
chats. The newest parts are tested on a computer only: your other notifications, the evening call, planning the day, the voice on the phone itself, the new interviews, the one call for everything, calling back, calls that end by themselves, calls about interested companies, the
phone's own recorder in the app, and the check whether music is really heard.
