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
  out on weekdays from 9:30 to 17:30.
- **Your yes:** nothing goes out before you press *Start*. For a linked sheet that covers the companies added later, and
  the page says so. Chat can prepare or pause a campaign, but it cannot start one.

## XENIO Mobile, the Android app

`native/phone` is a small app without libraries. It opens XENIO Cloud's page and adds what a page cannot do:

- **Notifications that are read to you**, also while the phone is locked. Only XENIO's own: the app has no permission to
  see those of other apps.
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
- **Talking:** the app records with Android's own recorder, and music pauses while you speak. When the speech service is busy the server
  asks again for some seconds instead of losing what you said.
- **Your yes on the notification:** when XENIO wrote an answer to an email, the notification shows it, with *Send it* and
  *Change it* (you type what should be different). A date that somebody proposes has *Put it in* and *Leave it out*. This
  needs Android 12 or newer, and the phone asks to be unlocked first.
- **XENIO's own voice:** the server speaks with the same Kokoro voice as your Mac. It is set up in the background after an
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

### Build it

```sh
native/phone/build.sh
```

It needs a JDK, Google's build tools and the Android 36 platform in `~/Library/Caches/xenio-android` (or in
`XENIO_ANDROID_TOOLS`); Google's own licence applies to its tools. The app is made for your server's name, which it takes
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
chats. The newest parts are tested on a computer only: calls that end by themselves, calls about interested companies, the
phone's own recorder in the app, and the check whether music is really heard.
