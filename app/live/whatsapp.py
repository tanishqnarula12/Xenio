"""WhatsApp Web in your own Safari, for Phantom Mode: read the chat that is open, open a chat by the person's name, and
write and send a message, the way a person does.

Through Safari's own scripting (app/desktop/safari_script.py): no mouse, no keyboard, any desktop. Every write checks
first that the chat open is still the person Phantom Mode was started for (the header's name, exactly), and it never
touches a message box that already holds something: that is a draft of yours.

WhatsApp changes its page now and then. When this cannot read it with confidence it says so and stops: it never guesses
who it is writing to.
"""

from __future__ import annotations

import random
import time

from app.desktop.service import DesktopError

HOST = "web.whatsapp.com"
URL = "https://web.whatsapp.com/"

# One page script for every command. The command arrives as a JSON literal, never as code.
SCRIPT = r"""JSON.stringify((function (cmd) {
  function clean(s) { return String(s || '').replace(/\s+/g, ' ').trim(); }
  function same(a, b) { return clean(a).toLowerCase() === clean(b).toLowerCase(); }
  var main = document.querySelector('#main');
  var side = document.querySelector('#pane-side, #side');
  /* measured 2026-12-09: the header's only [title] is the "Contact info" button now, and the name is a plain span[dir=auto];
     a button's title is never taken for the name */
  function partnerOf() {
    var header = main && main.querySelector('header');
    if (!header) return '';
    var titled = header.querySelector('span[dir="auto"][title]');
    if (titled) return clean(titled.getAttribute('title') || titled.innerText);
    var spans = Array.prototype.slice.call(header.querySelectorAll('span[dir="auto"]')).filter(function (s) { return clean(s.innerText); });
    if (spans.length) return clean(spans[0].innerText);
    var other = Array.prototype.find.call(header.querySelectorAll('[title]'), function (e) { return !e.closest('button, [role="button"]'); });
    return clean(other ? other.getAttribute('title') : '');
  }
  /* who wrote a row: the classes when WhatsApp still has them; else the sender in its copy prefix ("[12:10, 09/12/2026] Name: "),
     else which side of the chat its bubble sits on */
  function rowsOf() {
    var old = Array.prototype.slice.call(main.querySelectorAll('div.message-in, div.message-out'));
    if (old.length) return old.map(function (r) { return {el: r, dir: r.classList.contains('message-out') ? 'out' : 'in'}; });
    var partner = partnerOf().toLowerCase(), box = main.getBoundingClientRect(), centre = (box.left + box.right) / 2;
    return Array.prototype.slice.call(main.querySelectorAll('[data-id]')).filter(function (r) { return !r.parentElement.closest('[data-id]'); })
      .map(function (r) {
        var pre = r.querySelector('[data-pre-plain-text]');
        var m = pre && /\]\s*(.*?):\s*$/.exec(pre.getAttribute('data-pre-plain-text') || '');
        if (m) return {el: r, dir: clean(m[1]).toLowerCase() === partner ? 'in' : 'out'};
        var inner = Array.prototype.find.call(r.querySelectorAll('div'), function (d) { var b = d.getBoundingClientRect(); return b.width > 20 && b.width < box.width * 0.8; });
        if (!inner) return null;
        var b = inner.getBoundingClientRect();
        return {el: r, dir: (b.left + b.right) / 2 > centre ? 'out' : 'in'};
      }).filter(Boolean);
  }
  function box() { return main && (main.querySelector('footer div[contenteditable="true"][role="textbox"]') || main.querySelector('footer div[contenteditable="true"]')); }
  if (cmd.do === 'state') {
    return {signed_in: !!side, open: !!main, partner: partnerOf(), qr: !side && !!document.querySelector('canvas'), hidden: document.visibilityState === 'hidden'};
  }
  if (cmd.do === 'read') {
    if (!main) return {open: false, signed_in: !!side};
    var messages = rowsOf().slice(-(cmd.limit || 30)).map(function (row) {
      var r = row.el;
      var copy = r.querySelector('[data-pre-plain-text]');
      var said = r.querySelector('span.selectable-text') || copy;
      var text = clean(said ? said.innerText : '');
      var holder = r.closest('[data-id]') || r;
      return {dir: row.dir, text: text.slice(0, 2000),
              when: copy ? clean(copy.getAttribute('data-pre-plain-text')) : '', media: !text && !!r.querySelector('img, video, audio, [data-icon*="audio"], [data-icon*="ptt"]'),
              id: holder.getAttribute('data-id') || ''};
    });
    var header = main.querySelector('header');
    var status = clean(header ? header.innerText : '').toLowerCase();
    var draft = box();
    return {open: true, partner: partnerOf(), messages: messages, typing: /typing|recording/.test(status),
            draft: draft ? clean(draft.innerText) : '', hidden: document.visibilityState === 'hidden'};
  }
  if (cmd.do === 'find') {
    if (!side) return {error: 'not signed in'};
    var hits = Array.prototype.slice.call(side.querySelectorAll('span[title]')).map(function (s) { return clean(s.getAttribute('title')); })
      .filter(function (t, i, all) { return t && all.indexOf(t) === i; });
    return {chats: hits.slice(0, 60)};
  }
  if (cmd.do === 'open') {
    if (!side) return {error: 'not signed in'};
    var hit = Array.prototype.find.call(side.querySelectorAll('span[title]'), function (s) { return same(s.getAttribute('title'), cmd.name); });
    if (!hit) return {error: 'no chat called ' + JSON.stringify(cmd.name) + ' in the list'};
    var row = hit.closest('[role="listitem"], [role="row"], [tabindex]') || hit;
    row.scrollIntoView({block: 'center'});
    var r = hit.getBoundingClientRect();
    ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click'].forEach(function (k) {
      var E = k.indexOf('pointer') === 0 ? PointerEvent : MouseEvent;
      row.dispatchEvent(new E(k, {bubbles: true, cancelable: true, view: window, clientX: r.left + 4, clientY: r.top + r.height / 2}));
    });
    /* where it is on the screen: WhatsApp ignores clicks made by a script, so XENIO may press it the way VoiceOver does */
    return {opened: clean(hit.getAttribute('title')), at: [Math.round(screenX + r.left + Math.min(40, r.width / 2)),
            Math.round(screenY + (outerHeight - innerHeight) + r.top + r.height / 2)]};
  }
  if (cmd.do === 'search') {  /* the search box over the chat list: a chat that is not in the recent ones */
    var search = document.querySelector('#side div[contenteditable="true"], [aria-label*="Search" i][contenteditable="true"]');
    if (!search) return {error: 'no search box'};
    search.focus();
    document.execCommand('selectAll', false, null);
    document.execCommand('insertText', false, cmd.name);
    return {searched: clean(search.innerText)};
  }
  if (cmd.do === 'type' || cmd.do === 'send') {
    if (!same(partnerOf(), cmd.partner)) return {error: 'wrong chat', partner: partnerOf()};
    var b = box();
    if (!b) return {error: 'no message box'};
    if (cmd.do === 'type') {
      if (cmd.first && clean(b.innerText)) return {error: 'draft', holds: clean(b.innerText).slice(0, 120)};
      b.focus();
      if (!document.execCommand('insertText', false, cmd.text)) return {error: 'could not type'};
      return {holds: clean(b.innerText)};
    }
    if (clean(b.innerText) !== clean(cmd.text)) return {error: 'the box holds something else', holds: clean(b.innerText).slice(0, 200)};
    var send = main.querySelector('footer button[aria-label="Send"], footer [data-icon="send"], footer [data-icon="wds-ic-send-filled"]');
    if (send) (send.closest('button') || send).click();
    else b.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true}));
    return {sent: true};
  }
  return {error: 'unknown'};
})(__ARGS__))"""


class WhatsAppWeb:
    """One person's chat in WhatsApp Web. ``safari`` is an ``app.desktop.safari_script.SafariScript``."""

    where = "WhatsApp"

    def __init__(self, safari, session: str = "phantom", sleep=time.sleep, rng: random.Random | None = None, press_at=None):
        self.safari = safari
        self._press_at = press_at  # (x, y) -> {"pressed": bool}: a real press through accessibility, the mouse untouched
        self.session = session
        self._sleep = sleep
        self._rng = rng or random.Random()
        self.partner = ""

    def _run(self, cmd: dict) -> dict:
        return self.safari.run_script(self.session, SCRIPT, cmd)

    def attach(self, who: str) -> str:
        """Find the WhatsApp tab and the chat with ``who``: the one open if it is theirs, else theirs from the list. The
        name has to match one chat exactly, or be the start of exactly one. Returns the chat's name as WhatsApp shows it."""
        try:
            self.safari.adopt_site(self.session, HOST)
        except DesktopError:
            self.safari.open(URL, self.session)  # a new window of XENIO's own: the CEO's tabs stay as they are
        state = self._run({"do": "state"})
        if not state.get("signed_in"):
            raise DesktopError("WhatsApp Web is not signed in: open web.whatsapp.com in Safari, scan the code with your phone, then ask again",
                               "NEEDS_LOGIN")
        if not who:  # the chat that is open
            if not state.get("partner"):
                raise DesktopError("no chat is open in WhatsApp: open the one to talk in, then ask again", "NOT_FOUND")
            self.partner = str(state["partner"])
            return self.partner
        if _names_match(who, state.get("partner") or ""):
            self.partner = str(state["partner"])
            return self.partner
        names = [str(n) for n in self._run({"do": "find"}).get("chats") or []]
        exact = [n for n in names if n.lower() == who.strip().lower()]
        close = exact or [n for n in names if _names_match(who, n)]
        if not close:  # not among the recent chats: searched for, as a person would
            self._run({"do": "search", "name": who})
            self._sleep(1.0)
            names = [str(n) for n in self._run({"do": "find"}).get("chats") or []]
            exact = [n for n in names if n.lower() == who.strip().lower()]
            close = exact or [n for n in names if _names_match(who, n)]
        if len(close) != 1:
            raise DesktopError(f"{len(close)} chats could be {who!r}: open the right one in WhatsApp, then ask again" if close else
                               f"no chat called {who!r} is in WhatsApp's list: open their chat in WhatsApp, then ask again", "NOT_FOUND")
        done = self._run({"do": "open", "name": close[0]})
        if done.get("error"):
            raise DesktopError(str(done["error"]))
        pressed = False
        for i in range(24):
            self._sleep(0.25)
            if (self._run({"do": "state"}).get("partner") or "").lower() == close[0].lower():
                self.partner = close[0]
                return self.partner
            if i == 3 and not pressed and self._press_at is not None and done.get("at"):
                # measured 2026-11-21: WhatsApp Web ignored the script's click five times. A press through accessibility is a
                # real one, and the user's mouse does not move
                try:
                    pressed = bool(self._press_at(*done["at"]).get("pressed"))
                except Exception:  # noqa: BLE001
                    pressed = False
        raise DesktopError(f"WhatsApp did not open the chat with {close[0]}: open it yourself, then ask again")

    def read(self, limit: int = 30) -> dict:
        """The chat as it stands: who it is with, the last messages (dir "in" from them, "out" from you), whether they
        are typing, and what the message box holds."""
        out = self._run({"do": "read", "limit": limit})
        if not out.get("open"):
            raise DesktopError("no chat is open in WhatsApp any more")
        if self.partner and (out.get("partner") or "").lower() != self.partner.lower():
            raise DesktopError(f"the chat open in WhatsApp is no longer {self.partner}'s", "WRONG_CHAT")
        return out

    def send(self, text: str, typing_speed: float = 9.0, max_typing_s: float = 4.0) -> None:
        """Typed in a few bursts at a person's pace (they see "typing…"), then sent. Raises when anything is not as it
        should be: the wrong chat, a draft of yours in the box, or the box not holding exactly these words."""
        if not self.partner:
            raise DesktopError("Phantom Mode has no chat yet")
        words = text.split(" ")
        chunks, chunk = [], ""
        for word in words:
            piece = (chunk + " " + word) if chunk else word
            if len(piece) > 14 and chunk:
                chunks.append(chunk + " ")
                chunk = word
            else:
                chunk = piece
        if chunk:
            chunks.append(chunk)
        pause = min(max_typing_s, len(text) / max(1.0, typing_speed)) / max(1, len(chunks))
        for i, piece in enumerate(chunks):
            done = self._run({"do": "type", "partner": self.partner, "text": piece, "first": i == 0})
            if done.get("error") == "draft":
                raise DesktopError(f"you have something typed in {self.partner}'s chat ({done.get('holds')!r}): XENIO leaves it alone", "DRAFT")
            if done.get("error"):
                raise DesktopError(str(done["error"]), "WRONG_CHAT" if done["error"] == "wrong chat" else "FAILED")
            self._sleep(pause * self._rng.uniform(0.75, 1.25))
        sent = self._run({"do": "send", "partner": self.partner, "text": text})
        if not sent.get("sent"):
            raise DesktopError(str(sent.get("error") or "the message was not sent"))


def _names_match(wanted: str, shown: str) -> bool:
    """"Riya" fits "Riya Sharma" and "riya ❤️"; "Ri" fits nothing."""
    a, b = " ".join(wanted.lower().split()), " ".join(shown.lower().split())
    if not a or not b:
        return False
    if a == b:
        return True
    first = b.split(" ")[0].strip(".,")
    return len(a) >= 3 and (a == first or b.startswith(a + " "))


__all__ = ["WhatsAppWeb", "SCRIPT", "HOST", "URL"]
