"""Any chat, for Phantom Mode: one shape for every platform, so Phantom Mode is never tied to one.

    attach(who) -> the chat's name, once it is the right one      read() -> the messages, "in" from them, "out" from you
    send(text)  -> typed at a person's pace and sent, or an error  where  -> "Instagram", "Discord", "WhatsApp"...

Three ways in, chosen by ``open_chat``:
  * WhatsApp Web: read exactly (app/live/whatsapp.py).
  * Any other chat page in your Safari (Instagram, Discord, Telegram, Messenger, Slack, X...): ``WebChat`` reads the open
    chat from its layout: your messages sit on the right, theirs on the left (Discord, where everyone is on the left, is
    read by author name). It stays pinned to the page it started on: if that page changes, it stops.
  * A desktop app (WhatsApp, Discord, Telegram, Messenger...): ``AppChat`` reads the window through the Accessibility
    API the same way. Sending in an app needs the keyboard, so the app comes to the front for a moment: said when it starts.

When a page cannot be read with confidence the adapter says so and Phantom Mode stops. It never guesses who it writes to.
"""

from __future__ import annotations

import random
import re
import time

from app.desktop.service import DesktopError

# where -> (the site, its name). The app of the same name is used when it is open and the site is not.
SITES = {
    "whatsapp": ("web.whatsapp.com", "WhatsApp"), "instagram": ("www.instagram.com", "Instagram"), "insta": ("www.instagram.com", "Instagram"),
    "discord": ("discord.com", "Discord"), "telegram": ("web.telegram.org", "Telegram"), "messenger": ("www.messenger.com", "Messenger"),
    "facebook": ("www.messenger.com", "Messenger"), "slack": ("app.slack.com", "Slack"), "x": ("x.com", "X"), "twitter": ("x.com", "X"),
    "linkedin": ("www.linkedin.com", "LinkedIn"), "teams": ("teams.microsoft.com", "Teams"), "snapchat": ("web.snapchat.com", "Snapchat"),
}
APPS = {"whatsapp": "WhatsApp", "discord": "Discord", "telegram": "Telegram", "messenger": "Messenger", "slack": "Slack",
        "signal": "Signal", "teams": "Microsoft Teams", "messages": "Messages", "imessage": "Messages"}

# The open chat in any chat page, read from where things are on the screen. The command arrives as JSON, never as code.
WEB_SCRIPT = r"""JSON.stringify((function (cmd) {
  function clean(s) { return String(s || '').replace(/\s+/g, ' ').trim(); }
  function shown(e) { var r = e.getBoundingClientRect(); var s = getComputedStyle(e); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; }
  var boxes = Array.prototype.slice.call(document.querySelectorAll('[contenteditable="true"], [contenteditable=""], textarea, [role="textbox"]'))
    .filter(function (e) { var r = e.getBoundingClientRect(); return shown(e) && r.width > 160 && !/search/i.test((e.getAttribute('aria-label') || '') + (e.getAttribute('placeholder') || '')); });
  boxes.sort(function (a, b) { return b.getBoundingClientRect().bottom - a.getBoundingClientRect().bottom; });
  var box = boxes[0] || null;
  function boxText() { return box ? clean(box.isContentEditable ? box.innerText : box.value) : ''; }
  function nameAtTop() {  /* the open chat's name: the first short text at the top of the chat column */
    if (!box) return '';
    var col = box;
    while (col.parentElement && col.getBoundingClientRect().height < innerHeight * 0.55) col = col.parentElement;
    var area = col.parentElement || col, c = col.getBoundingClientRect(), best = null;  /* the chat's header sits just above its column */
    var w = document.createTreeWalker(area, NodeFilter.SHOW_TEXT, null), n;
    while ((n = w.nextNode())) {
      var t = clean(n.nodeValue), el = n.parentElement;
      if (t.length < 2 || t.length > 40 || !el || el.closest('button, nav, [role="navigation"], time') || !shown(el)) continue;
      var r = el.getBoundingClientRect();
      /* only over the message box's own column: measured, the inbox beside it gave the user's own name */
      var bx = box.getBoundingClientRect();
      if (r.top > c.top + 140 || r.top < 0 || r.left < bx.left - 40 || r.right > bx.right + 40) continue;
      /* a heading or a link to their profile is the name; a bio line ("AN ENTREPRENEUR", seen on Instagram) is not */
      var named = el.closest('h1, h2, h3, [role="heading"], a[href]') ? 0 : 1;
      var shouty = t === t.toUpperCase() && /[A-Z]/.test(t) ? 1 : 0;
      var rank = named * 10000 + shouty * 5000 + r.top;
      if (!best || rank < best.rank) best = {rank: rank, text: t};
    }
    return best ? best.text : '';
  }
  if (cmd.do === 'state') return {url: location.href, title: document.title, has_box: !!box, name: nameAtTop(), hidden: document.visibilityState === 'hidden', text: clean(document.body ? document.body.innerText : '').slice(0, 3000)};
  if (cmd.do === 'read') {
    if (!box) return {error: 'no message box on this page: open the chat first'};
    var b = box.getBoundingClientRect();
    var left = Math.max(0, b.left - 120), right = Math.min(innerWidth, b.right + 120), mid = (b.left + b.right) / 2, top = Math.min(110, innerHeight * 0.15);
    var out = [], seen = new Set();
    var discord = document.querySelector('[id^="chat-messages-"]');
    if (discord) {
      var author = '';
      Array.prototype.forEach.call(document.querySelectorAll('[id^="chat-messages-"]'), function (li) {
        var name = li.querySelector('[id^="message-username-"]'); if (name) author = clean(name.innerText);
        var body = li.querySelector('[id^="message-content-"]'); var text = clean(body ? body.innerText : '');
        if (text || li.querySelector('img, video')) out.push({author: author, text: text.slice(0, 2000), media: !text, id: li.id});
      });
      return {url: location.href, title: document.title, messages: out.slice(-(cmd.limit || 30)), by_author: true, draft: boxText(),
              typing: /is typing|are typing/i.test(clean((document.querySelector('[class*="typing"]') || {}).innerText || ''))};
    }
    /* only the chat column above the box, not the whole page: a long page took far longer to walk */
    var root = box;
    while (root.parentElement && root.getBoundingClientRect().height < innerHeight * 0.55) root = root.parentElement;
    function linksIn(el) {  /* a shared reel, post or video: its address */
      return Array.prototype.slice.call(el.querySelectorAll('a[href]')).map(function (a) { return a.href; })
        .filter(function (h) { return /\/(reel|reels|p|tv)\/|youtu\.?be|tiktok\.com|instagram\.com\/stories/.test(h); }).slice(0, 2);
    }
    function onScreen(r) {  /* where it is on the screen, for a look at it when it has no words */
      return [Math.round(screenX + r.left), Math.round(screenY + (outerHeight - innerHeight) + r.top), Math.round(r.width), Math.round(r.height)];
    }
    var walker = document.createTreeWalker(root.parentElement || document.body, NodeFilter.SHOW_TEXT, null);
    var node;
    while ((node = walker.nextNode())) {
      if (!clean(node.nodeValue)) continue;
      var el = node.parentElement;
      if (!el || box.contains(el) || el.closest('button, a[role="button"], nav, header, [role="navigation"], [role="banner"], time')) continue;
      var bubble = el;  /* the narrowest block holding the text: a message bubble is narrower than the chat */
      while (bubble.parentElement && bubble.parentElement !== document.body) {
        var p = bubble.parentElement, pr = p.getBoundingClientRect();
        if (pr.width > (right - left) * 0.72 || p.querySelectorAll('[contenteditable], textarea').length) break;
        bubble = p;
      }
      if (seen.has(bubble)) continue;
      var r = bubble.getBoundingClientRect();
      if (!shown(bubble) || r.bottom > b.top || r.top < top || r.right < left || r.left > right) continue;
      var text = clean(bubble.innerText);
      if (!text || text.length < 1 || /^(seen|delivered|sent|read|\d{1,2}:\d{2}( ?[ap]m)?|today|yesterday|active now|typing…?)$/i.test(text)) continue;
      seen.add(bubble);
      var c = (r.left + r.right) / 2;
      out.push({dir: c > mid + (right - left) * 0.08 ? 'out' : 'in', text: text.slice(0, 2000), y: r.top, media: !!bubble.querySelector('img, video'),
                links: linksIn(bubble), box: onScreen(r)});
    }
    /* a reel, a post or a photo with no words of its own: found by its picture */
    Array.prototype.forEach.call((root.parentElement || document.body).querySelectorAll('img, video'), function (pic) {
      var r = pic.getBoundingClientRect();
      if (r.width < 80 || r.height < 80 || r.bottom > b.top || r.top < top || r.right < left || r.left > right || !shown(pic)) return;
      var holder = pic.closest('a[href], [role="button"], [role="link"]') || pic;
      if (seen.has(holder)) return;
      seen.add(holder);
      var c = (r.left + r.right) / 2;
      out.push({dir: c > mid + (right - left) * 0.08 ? 'out' : 'in', text: '', y: r.top, media: true, links: linksIn(holder.parentElement || holder),
                box: onScreen(r), key: String(pic.currentSrc || pic.src || pic.poster || '').slice(-60)});
    });
    out.sort(function (a, z) { return a.y - z.y; });
    var counts = {};
    out = out.map(function (m) { var k = m.dir + ':' + (m.text || 'media:' + (m.key || '')); counts[k] = (counts[k] || 0) + 1;
      return {dir: m.dir, text: m.text, id: k + ':' + counts[k], media: m.media, links: m.links, box: m.box}; });
    var page = clean(document.body.innerText).slice(-400);
    return {url: location.href, title: document.title, messages: out.slice(-(cmd.limit || 30)), draft: boxText(), typing: /is typing|typing…|typing\.\.\./i.test(page)};
  }
  if (cmd.do === 'type' || cmd.do === 'send') {
    if (location.href !== cmd.url) return {error: 'the page changed'};
    if (!box) return {error: 'no message box'};
    if (cmd.do === 'type') {
      if (cmd.first && boxText()) return {error: 'draft', holds: boxText().slice(0, 120)};
      box.focus();
      if (box.isContentEditable) { if (!document.execCommand('insertText', false, cmd.text)) return {error: 'could not type'}; }
      else { var proto = box.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
             Object.getOwnPropertyDescriptor(proto, 'value').set.call(box, box.value + cmd.text);
             box.dispatchEvent(new InputEvent('input', {bubbles: true, data: cmd.text, inputType: 'insertText'})); }
      return {holds: boxText()};
    }
    if (boxText() !== clean(cmd.text)) return {error: 'the box holds something else', holds: boxText().slice(0, 200)};
    var send = Array.prototype.find.call(document.querySelectorAll('button, [role="button"]'), function (e) {
      return shown(e) && /^send( message)?$/i.test(clean(e.getAttribute('aria-label') || e.innerText)); });
    if (send) send.click();
    else ['keydown', 'keypress', 'keyup'].forEach(function (k) { box.dispatchEvent(new KeyboardEvent(k, {key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true, cancelable: true})); });
    return {sent: true};
  }
  return {error: 'unknown'};
})(__ARGS__))"""


def _chunks(text: str, size: int = 14) -> list[str]:
    out, chunk = [], ""
    for word in text.split(" "):
        piece = f"{chunk} {word}" if chunk else word
        if len(piece) > size and chunk:
            out.append(chunk + " ")
            chunk = word
        else:
            chunk = piece
    return out + ([chunk] if chunk else [])


_INVISIBLE = dict.fromkeys(map(ord, "\u200e\u200f\u200b\u200c\u200d\u2060\ufeff"))


def same_app(process: str, app: str) -> bool:
    """WhatsApp's Mac app is called "\u200eWhatsApp" (an invisible mark first): it was not found by its name."""
    return " ".join(process.translate(_INVISIBLE).lower().split()) == " ".join(app.translate(_INVISIBLE).lower().split())


def mentions(page_text: str, who: str) -> bool:
    words = " ".join(page_text.lower().split())
    name = " ".join(who.lower().split())
    return len(name) >= 2 and name in words


class WebChat:
    """The open chat on a chat page in your Safari, read from its layout."""

    def __init__(self, safari, host: str, where: str, session: str = "phantom", sleep=time.sleep, rng: random.Random | None = None):
        self.safari, self.host, self.where, self.session = safari, host, where, session
        self._sleep, self._rng = sleep, rng or random.Random()
        self.url = ""
        self.partner = ""

    def _run(self, cmd: dict) -> dict:
        return self.safari.run_script(self.session, WEB_SCRIPT, cmd)

    def attach(self, who: str) -> str:
        """``who`` empty: the chat that is open (its name read from the page). Either way it stays pinned to that page."""
        self.safari.adopt_site(self.session, self.host)
        state = self._run({"do": "state"})
        if not state.get("has_box"):
            raise DesktopError(f"open the chat{f' with {who}' if who else ''} in {self.where} in Safari (so its message box shows), then ask again", "NOT_FOUND")
        if not who:
            self.url = str(state.get("url") or "")
            self.partner = " ".join(str(state.get("name") or "").split())[:40] or "the open chat"
            return self.partner
        if not (mentions(state.get("title") or "", who) or mentions(state.get("text") or "", who)):
            raise DesktopError(f"the chat open in {self.where} does not look like {who}'s: open theirs, then ask again", "NOT_FOUND")
        self.url = str(state.get("url") or "")
        self.partner = who
        return who

    def read(self, limit: int = 30) -> dict:
        out = self._run({"do": "read", "limit": limit})
        if out.get("error"):
            raise DesktopError(str(out["error"]))
        if self.url and out.get("url") != self.url:
            raise DesktopError(f"the {self.where} page changed: it is no longer the chat with {self.partner}", "WRONG_CHAT")
        if out.get("by_author"):  # Discord: everyone is on the left; theirs are the ones with their name
            last = ""
            for m in out["messages"]:
                last = m.get("author") or last
                m["dir"] = "in" if mentions(last, self.partner) else "out"
        return out

    def send(self, text: str, typing_speed: float = 9.0, max_typing_s: float = 4.0) -> None:
        parts = _chunks(text)
        pause = min(max_typing_s, len(text) / typing_speed) / max(1, len(parts))
        for i, piece in enumerate(parts):
            done = self._run({"do": "type", "url": self.url, "text": piece, "first": i == 0})
            if done.get("error") == "draft":
                raise DesktopError(f"you have something typed in that chat ({done.get('holds')!r}): XENIO leaves it alone", "DRAFT")
            if done.get("error"):
                raise DesktopError(str(done["error"]))
            self._sleep(pause * self._rng.uniform(0.75, 1.25))
        sent = self._run({"do": "send", "url": self.url, "text": text})
        if not sent.get("sent"):
            raise DesktopError(str(sent.get("error") or "the message was not sent"))


# measured 2026-12-09 (WhatsApp for Mac): each message is one accessibility label, "message, <text>, 12:08 PM, Received from Name"
# or "Your message, <text>, 12:16 PM, Sent to Name, Delivered"; stickers and photos have no "message," part
_LABEL = re.compile(r"^(?:(?P<mine>your message)|message),\s*(?P<text>.*),\s*(?P<time>\d{1,2}[:.]\d{2}(?:\s*[ap]\.?m\.?)?),\s*"
                    r"(?P<way>received from|sent to)\s+(?P<who>.+?)(?:,\s*(?:delivered|read|sent|seen|pending|played))*\s*$", re.IGNORECASE)
_MEDIA = re.compile(r"^(?P<text>.*?),\s*(?P<time>\d{1,2}[:.]\d{2}(?:\s*[ap]\.?m\.?)?),\s*(?P<way>received from|sent to)\s+(?P<who>.+?)"
                    r"(?:,\s*(?:delivered|read|sent|seen|pending|played))*\s*$", re.IGNORECASE)


def _label(node: dict) -> dict | None:
    """One message read from a chat app's accessibility label: {dir, text, time, who, media}; None when it is not one."""
    raw = " ".join(str(node.get("text") or node.get("name") or "").translate(_INVISIBLE).split())
    m = _LABEL.match(raw)
    media = False
    if not m:
        m = _MEDIA.match(raw)
        media = bool(m)
    if not m:
        return None
    way = m.group("way").lower()
    return {"dir": "in" if way.startswith("received") else "out", "text": "" if media else m.group("text").strip(), "time": m.group("time"),
            "who": m.group("who").strip(), "media": media}


class AppChat:
    """The open chat in a desktop app, read through the Accessibility API (its texts and where they are on the screen).
    ``desktop`` is app/desktop/service.DesktopService."""

    focus_note = "Sending in a desktop app needs its window in front for a moment, each time."
    slow = True  # reading an app costs more than a page: Phantom Mode checks it less often

    def __init__(self, desktop, app: str, where: str, sleep=time.sleep):
        self.desktop, self.app, self.where, self._sleep = desktop, app, where, sleep
        self.window = None
        self.partner = ""
        self.header = ""

    def _find_window(self):
        found = [w for w in self.desktop.windows.list_windows() if same_app(w.process, self.app) and not w.minimized]
        if not found:
            raise DesktopError(f"{self.app} is not open with a window", "NOT_FOUND")
        return found[0]

    def _nodes(self) -> tuple[list[dict], dict | None]:
        # small and time-capped: a full window read can take seconds, and this runs every few seconds
        tree, _count, _complete, _pid = self.desktop.uia.snapshot(self.window.hwnd, max_nodes=2500, budget=0.9)
        flat, inputs = [], []

        def walk(node):
            role = node.get("role")
            if role in ("AXTextArea", "AXTextField") and node.get("rect"):
                inputs.append(node)
            elif role == "AXStaticText" and node.get("rect") and (node.get("text") or node.get("name")):
                flat.append(node)
            for kid in node.get("kids") or []:
                walk(kid)

        walk(tree)
        inputs.sort(key=lambda n: n["rect"][1] + n["rect"][3])
        return flat, inputs[-1] if inputs else None

    def _header(self, texts: list[dict], box: dict) -> str:
        """The open chat's name: the topmost text above the messages, over the message box's column."""
        bx, _by, bw, _bh = box["rect"]
        above = [n for n in texts if n["rect"][0] + n["rect"][2] > bx - 40 and n["rect"][0] < bx + bw + 40
                 and 2 <= len(" ".join(str(n.get("text") or n.get("name") or "").split())) <= 40]
        top = min(above, key=lambda n: n["rect"][1], default=None)
        return " ".join(str(top.get("text") or top.get("name") or "").split()) if top else ""

    def _open_from_list(self, who: str, texts: list[dict], box: dict):
        """Their name in the chat list beside the conversation, pressed through accessibility (the mouse untouched)."""
        press = getattr(self.desktop.uia, "press_at", None)
        bx = box["rect"][0]
        hits = [n for n in texts if n["rect"][0] + n["rect"][2] < bx and mentions(str(n.get("text") or n.get("name") or ""), who)]
        if press is None or len(hits) != 1:
            return texts, box
        x, y, w, h = hits[0]["rect"]
        try:
            press(x + min(30, w / 2), y + h / 2)
        except Exception:  # noqa: BLE001
            return texts, box
        for _ in range(8):
            self._sleep(0.3)
            texts, box2 = self._nodes()
            if box2 is not None and mentions(self._header(texts, box2), who):
                return texts, box2
        return texts, box

    @staticmethod
    def _labelled(texts: list[dict]) -> str:
        """Whose chat it is, from its messages' own labels ("Received from Name", "Sent to Name"): one name, or "" when unclear."""
        names = {m["who"] for m in (_label(n) for n in texts) if m}
        return next(iter(names)) if len(names) == 1 else ""

    def attach(self, who: str) -> str:
        self.window = self._find_window()
        texts, box = self._nodes()
        if box is None:
            raise DesktopError(f"open the chat{f' with {who}' if who else ''} in {self.app}, so its message box shows, then ask again", "NOT_FOUND")
        if not who:
            self.partner = self._header(texts, box) or self._labelled(texts) or "the open chat"
            self.header = self._header(texts, box)
            return self.partner
        if not mentions(self._header(texts, box), who) and not mentions(self._labelled(texts), who):
            texts, box = self._open_from_list(who, texts, box)
        if not mentions(self._header(texts, box), who) and not mentions(self._labelled(texts), who) and not mentions(self.window.title, who):
            raise DesktopError(f"the chat open in {self.app} does not look like {who}'s: open theirs, then ask again", "NOT_FOUND")
        self.partner = who
        self.header = self._header(texts, box)
        return who

    def read(self, limit: int = 30) -> dict:
        texts, box = self._nodes()
        if box is None:
            raise DesktopError(f"{self.app}'s message box is gone: the chat was closed")
        if getattr(self, "header", "") and self._header(texts, box) not in ("", self.header):
            raise DesktopError(f"another chat is open in {self.app} now: no longer {self.partner}'s", "WRONG_CHAT")
        if self.partner and self.partner != "the open chat":
            labelled = self._labelled(texts)
            if labelled and not mentions(labelled, self.partner):
                raise DesktopError(f"another chat is open in {self.app} now: no longer {self.partner}'s", "WRONG_CHAT")
        parsed = [(n, _label(n)) for n in sorted(texts, key=lambda n: n["rect"][1])]
        if any(m for _, m in parsed):  # the app says who wrote each message: trusted over where it sits on the screen
            lines, counts = [], {}
            for _n, m in parsed:
                if not m:
                    continue
                key = f"{m['dir']}:{m['time']}:{m['text']}"
                counts[key] = counts.get(key, 0) + 1
                lines.append({"dir": m["dir"], "text": m["text"][:2000], "media": m["media"], "when": m["time"], "id": f"{key}:{counts[key]}"})
            return {"messages": lines[-limit:], "draft": " ".join(str(box.get("text") or "").split()), "typing": False}
        bx, by, bw, _bh = box["rect"]
        left, right, mid = bx - 120, bx + bw + 120, bx + bw / 2
        lines, counts = [], {}
        for n in sorted(texts, key=lambda n: n["rect"][1]):
            x, y, w, h = n["rect"]
            text = " ".join(str(n.get("text") or n.get("name") or "").split())
            if y + h > by or x + w < left or x > right or not text:
                continue
            centre = x + w / 2
            d = "out" if centre > mid + (right - left) * 0.08 else "in"
            key = f"{d}:{text}"
            counts[key] = counts.get(key, 0) + 1
            lines.append({"dir": d, "text": text[:2000], "id": f"{key}:{counts[key]}"})
        return {"messages": lines[-limit:], "draft": " ".join(str(box.get("text") or "").split()), "typing": False}

    def send(self, text: str) -> None:
        current = self.read(limit=1)
        if current.get("draft"):
            raise DesktopError(f"you have something typed in {self.app} ({current['draft'][:60]!r}): XENIO leaves it alone", "DRAFT")
        title = self.window.title or self.app
        self.desktop.gui({"action": "type", "window": title, "text": text}, session="phantom")
        self.desktop.gui({"action": "key", "keys": "enter", "window": title}, session="phantom")


def open_chat(where: str, safari, desktop=None, session: str = "phantom"):
    """The adapter for "WhatsApp", "insta", "Discord", "this chat"... The site when it is open in Safari, else the app when it
    is open, else the site (opened in a window of XENIO's own). Unknown places are refused plainly."""
    from app.live.whatsapp import WhatsAppWeb

    key = " ".join(str(where or "whatsapp").lower().split()).removesuffix(" web").removesuffix(" app")
    host, name = SITES.get(key, (None, None))
    if host is None and key not in APPS:
        raise DesktopError(f"Phantom Mode does not know {where!r} yet: it works in WhatsApp, Instagram, Discord, Telegram, "
                           "Messenger, Slack, X, LinkedIn, Teams, Snapchat, and their Mac apps", "NOT_SUPPORTED")
    tab_open = False
    if host is not None:
        try:
            tab_open = any(url.lower().split("://", 1)[-1].split("/", 1)[0] == host for w in safari.tabs()["_all"] for url in w["urls"])
        except DesktopError:
            tab_open = False
    if not tab_open and key in APPS and desktop is not None:
        app = APPS[key]
        try:
            if any(same_app(w.process, app) for w in desktop.windows.list_windows()):
                return AppChat(desktop, app, name or app)
        except Exception:  # noqa: BLE001 - no app windows readable: the site
            pass
    if host is None:
        raise DesktopError(f"open {APPS[key]} with your chat showing, then ask again", "NOT_FOUND")
    if key == "whatsapp":
        press = getattr(getattr(desktop, "uia", None), "press_at", None) if desktop is not None else None
        return WhatsAppWeb(safari, session, press_at=press)
    return WebChat(safari, host, name, session)


__all__ = ["WebChat", "AppChat", "open_chat", "SITES", "APPS", "WEB_SCRIPT", "mentions", "same_app"]
