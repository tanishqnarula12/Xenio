"""Music and sound for XENIO's fast path: play a song in one step, pause / resume / next / previous, the volume.

Speed comes from doing exactly one thing per request, with no model in the loop:

* **play a song**: one lookup, one action. YouTube's own search API finds the video (~0.8 s, a warm connection is
  kept) and exactly ONE browser tab opens it. With Spotify keys (a free developer app: ``SPOTIFY_CLIENT_ID`` /
  ``SPOTIFY_CLIENT_SECRET``), Spotify's search API finds the track (~0.2 s) and the Spotify app plays it, verified
  by reading back what is playing;
* **pause / resume / next / previous**: sent to the player that is running (Spotify or Music, through AppleScript,
  and verified), otherwise the system media keys (any player, e.g. YouTube in a browser; not verifiable);
* **volume**: the system output volume, read back after every change.

Nothing here decides what is allowed: ``app/fastpath.py`` classifies every action with XENIO's policy first.
"""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass

import httpx

from app.config import Secret

_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 "
       "Safari/605.1.15")
_YT_SEARCH = "https://www.youtube.com/youtubei/v1/search?prettyPrint=false"
_YT_VIDEOS_ONLY = "EgIQAQ=="  # the "Videos" filter: no channels, playlists or shorts shelves first
_YT_HIT = re.compile(rb'"videoRenderer":\{"videoId":"([\w-]{11})".{0,3000}?"title":\{"runs":\[\{"text":"((?:[^"\\]|\\.)*)"',
                     re.S)
_YT_CLIENT_VERSION = "2.20251015.01.00"
VOLUME_STEP = 10

# 2026-12-16 ("xenio is catching up the song sounds also"): after "play X" the follow-up microphone opened while the song began and
# sent its lyrics to the model as requests. Starting music now ends the conversation: the wake word opens the microphone again.
STARTS_MUSIC = frozenset({"media.play_track", "media.play", "media.next", "media.previous"})
_music_started = 0.0


def music_started(action: str = "", clock=time.monotonic) -> None:
    """Note that music just started (called with a finished action's name; only actions that start music count)."""
    global _music_started
    if not action or action in STARTS_MUSIC:
        _music_started = clock()


def music_started_since(moment: float) -> bool:
    """Whether music was started at or after `moment` (a time.monotonic() reading)."""
    return _music_started > 0 and _music_started >= moment

# "play X on spotify" / "X youtube par chalao" / "spiele X auf Spotify"
_SERVICE_HINT = re.compile(r"\s+(?:on|in|from|auf|par|pe|per)\s+(?P<s>spotify|youtube(?: music)?|apple music|yt)$|"
                           r"\s+(?P<s2>spotify|youtube) (?:par|pe)$", re.IGNORECASE)


class MediaError(Exception):
    status = "FAILED"  # app.tools.base.STATUSES


class MediaChoice(MediaError):
    """Several players could be meant: XENIO asks instead of guessing."""
    status = "NEEDS_CLARIFICATION"


@dataclass
class Track:
    title: str
    service: str  # youtube | spotify
    url: str  # https://www.youtube.com/watch?v=... or spotify:track:...
    artist: str = ""

    @property
    def label(self) -> str:
        return f"{self.title} by {self.artist}" if self.artist else self.title


def split_service(query: str) -> tuple[str, str]:
    """("believer on spotify") -> ("believer", "spotify"); no hint -> (query, "")."""
    m = _SERVICE_HINT.search(query.strip())
    if not m:
        return query.strip(), ""
    word = (m.group("s") or m.group("s2") or "").lower()
    service = "spotify" if word == "spotify" else "music" if word == "apple music" else "youtube"
    return query[:m.start()].strip(), service


def _osascript(script: str, timeout: float = 6.0, runner=subprocess.run) -> str:
    done = runner(["/usr/bin/osascript", "-e", script], capture_output=True, text=True, timeout=timeout)
    if done.returncode != 0:
        err = (done.stderr or "").strip()
        app = re.search(r'application "([^"]+)"', script)
        if "-1743" in err or "not allowed" in err.lower():
            name = app.group(1) if app else "that app"
            raise MediaError(f"macOS has not allowed XENIO to control {name}. Open System Settings > Privacy & Security "
                             f"> Automation and switch on {name} for the app XENIO runs in (Terminal), then ask again.")
        raise MediaError(err[-200:] or f"osascript exited with {done.returncode}")
    return done.stdout.strip()


def _running(app: str, runner=subprocess.run) -> bool:
    return runner(["/usr/bin/pgrep", "-xq", app], capture_output=True, timeout=3).returncode == 0


class Music:
    def __init__(self, service: str = "auto", spotify_id: str = "", spotify_secret: Secret | None = None,
                 client: httpx.Client | None = None, runner=subprocess.run, spotify_installed=None):
        self.service = (service or "auto").lower()
        self._spotify_id = spotify_id
        self._spotify_secret = spotify_secret or Secret("")
        self._client = client
        self._run = runner
        self._spotify_installed = spotify_installed
        self._token: tuple[str, float] | None = None
        self._lock = threading.Lock()

    # ---- connections ------------------------------------------------------------------------------------------

    def client(self) -> httpx.Client:
        with self._lock:
            if self._client is None:
                # kept open: a warm connection saves the TLS handshake on every song
                self._client = httpx.Client(timeout=httpx.Timeout(6.0, connect=3.0), follow_redirects=True,
                                            headers={"User-Agent": _UA, "Accept-Language": "en-US,en;q=0.9"},
                                            limits=httpx.Limits(keepalive_expiry=300))
            return self._client

    def warm(self) -> None:
        """Open the connection in the background (called when XENIO starts), so the first song is fast too."""
        def run():
            try:
                self.client().head("https://www.youtube.com/")
            except httpx.HTTPError:
                pass
        threading.Thread(target=run, name="xenio-media-warm", daemon=True).start()

    # ---- which service --------------------------------------------------------------------------------------------

    @property
    def spotify_ready(self) -> bool:
        return bool(self._spotify_id and self._spotify_secret) and (sys.platform == "darwin" or sys.platform.startswith("linux")) and self.spotify_installed

    @property
    def spotify_installed(self) -> bool:
        if self._spotify_installed is None and sys.platform.startswith("linux"):
            self._spotify_installed = shutil.which("spotify") is not None and shutil.which("playerctl") is not None
        if self._spotify_installed is None:
            self._spotify_installed = any(os.path.isdir(p) for p in ("/Applications/Spotify.app",
                                                                     os.path.expanduser("~/Applications/Spotify.app")))
        return bool(self._spotify_installed)

    def choose(self, hint: str = "") -> str:
        """The service for a song: what the user said, else XENIO_MUSIC_SERVICE, else Spotify when it is set up."""
        wanted = hint or (self.service if self.service != "auto" else "")
        if wanted == "spotify":
            if not self.spotify_ready:
                raise MediaError("Spotify search is not set up yet: add SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET (a "
                                 "free app at developer.spotify.com) to XENIO's .env, and the Spotify app must be installed.")
            return "spotify"
        if wanted in ("youtube", ""):
            return "spotify" if not wanted and self.spotify_ready else "youtube"
        raise MediaError(f"XENIO cannot search {wanted} for songs; it plays from YouTube or Spotify.")

    # ---- finding a song ---------------------------------------------------------------------------------------------

    def find(self, query: str, service: str) -> Track:
        if not query.strip():
            raise MediaError("which song?")
        return self._spotify(query) if service == "spotify" else self._youtube(query)

    def _youtube(self, query: str) -> Track:
        body = {"context": {"client": {"clientName": "WEB", "clientVersion": _YT_CLIENT_VERSION, "hl": "en"}},
                "query": query, "params": _YT_VIDEOS_ONLY}
        buf = b""
        try:
            with self.client().stream("POST", _YT_SEARCH, json=body) as r:
                if r.status_code != 200:
                    raise MediaError(f"YouTube search answered {r.status_code}")
                for chunk in r.iter_bytes(16384):  # the first result arrives in the first few KB: stop there
                    buf += chunk
                    m = _YT_HIT.search(buf)
                    if m:
                        title = json.loads(b'"' + m.group(2) + b'"')
                        return Track(" ".join(title.split()), "youtube",
                                     f"https://www.youtube.com/watch?v={m.group(1).decode()}")
                    if len(buf) > 2_000_000:
                        break
        except httpx.HTTPError as exc:
            raise MediaError(f"YouTube could not be searched ({type(exc).__name__})") from None
        raise MediaError(f"YouTube found no video for {query!r}")

    def _spotify_bearer(self) -> str:
        if self._token and self._token[1] > time.time() + 30:
            return self._token[0]
        basic = base64.b64encode(f"{self._spotify_id}:{self._spotify_secret.reveal()}".encode()).decode()
        try:
            r = self.client().post("https://accounts.spotify.com/api/token", data={"grant_type": "client_credentials"},
                                   headers={"Authorization": f"Basic {basic}"})
        except httpx.HTTPError as exc:
            raise MediaError(f"Spotify could not be reached ({type(exc).__name__})") from None
        if r.status_code != 200:
            raise MediaError("Spotify refused XENIO's keys (check SPOTIFY_CLIENT_ID / SPOTIFY_CLIENT_SECRET)")
        data = r.json()
        self._token = (data["access_token"], time.time() + float(data.get("expires_in", 3600)))
        return self._token[0]

    def _spotify(self, query: str) -> Track:
        try:
            r = self.client().get("https://api.spotify.com/v1/search", params={"q": query, "type": "track", "limit": 1},
                                  headers={"Authorization": f"Bearer {self._spotify_bearer()}"})
        except httpx.HTTPError as exc:
            raise MediaError(f"Spotify could not be searched ({type(exc).__name__})") from None
        items = (r.json().get("tracks") or {}).get("items") or [] if r.status_code == 200 else []
        if not items:
            raise MediaError(f"Spotify found no song for {query!r}")
        t = items[0]
        return Track(t["name"], "spotify", t["uri"], ", ".join(a["name"] for a in t.get("artists", [])[:2]))

    # ---- playing --------------------------------------------------------------------------------------------------

    def play_spotify(self, track: Track) -> dict:
        """Start ``track`` in the Spotify app and read back what is playing (opens Spotify when it is closed)."""
        if not re.fullmatch(r"spotify:track:[A-Za-z0-9]{8,40}", str(track.url or "")):  # it goes into a script: only a real track address may
            raise MediaError("that is not a Spotify track address")
        if sys.platform.startswith("linux"):
            return self._linux_spotify(track)
        # just opened, Spotify has no current track for a moment, and asking for its name is an error: asked again, up to 5 s
        out = _osascript(f'tell application "Spotify"\nplay track "{track.url}"\nrepeat 24 times\ndelay 0.2\ntry\n'
                         f'if (id of current track) is "{track.url}" and player state is playing then exit repeat\n'
                         'end try\nend repeat\ntry\n'
                         'return (player state as string) & "|" & (name of current track) & "|" & '
                         '(artist of current track)\non error\nreturn (player state as string) & "||"\nend try\nend tell',
                         timeout=20, runner=self._run)
        state, _, rest = out.partition("|")
        name, _, artist = rest.partition("|")
        return {"player": "Spotify", "verified": state == "playing" and name.strip().lower() == track.title.lower(),
                "state": state, "now_playing": f"{name} by {artist}" if artist else name}

    def _players(self) -> dict[str, tuple[str, str]]:
        """Spotify and Music when running: app -> (player state, "track by artist"). Nothing is started to ask."""
        if sys.platform.startswith("linux"):
            return {p["app"]: (p["state"], f"{p['title']} by {p['artist']}" if p["artist"] else p["title"]) for p in self._linux_players()}
        found = {}
        for app in ("Spotify", "Music"):
            if _running(app, self._run):
                out = _osascript(f'tell application "{app}"\nset s to player state as string\nif s is "stopped" then '
                                 'return s & "|"\nreturn s & "|" & (name of current track) & " by " & (artist of current '
                                 'track)\nend tell', runner=self._run)
                state, _, track = out.partition("|")
                found[app] = (state, track)
        return found

    def playing_now(self) -> tuple[bool, dict | None]:
        """(is a player open, the song that is really playing or None), in one quick question to Spotify and Music. It never
        opens either. MediaError when macOS does not let XENIO ask."""
        if sys.platform.startswith("linux"):
            players = self._linux_players()
            now = next((p for p in players if p["state"] == "playing"), None)
            return bool(players), {k: now[k] for k in ("app", "title", "artist")} if now else None
        ask = "".join(f'''if application "{app}" is running then
set found to found & "o"
tell application "{app}"
if player state is playing then return "{app}" & sep & (name of current track) & sep & (artist of current track)
end tell
end if
''' for app in ("Spotify", "Music"))
        out = _osascript(f'set sep to character id 31\nset found to ""\n{ask}return found', runner=self._run)
        app, _, rest = out.partition("\x1f")
        if not rest:
            return bool(out), None
        title, _, artist = rest.partition("\x1f")
        return True, {"app": app, "title": title.strip()[:120], "artist": artist.strip()[:80]}

    def control(self, action: str) -> dict:
        """play | pause | next | previous, for the player that is really playing. Spotify or Music only count when they
        play (a paused Spotify is not what "pause" means while a browser tab plays); with nothing identifiable the
        system media keys go to whatever played last, which XENIO cannot read back (unverified)."""
        if sys.platform.startswith("linux") and (done := self._linux_control(action)) is not None:
            return done
        if sys.platform != "darwin":
            return self._keys({"play": "playpause", "pause": "playpause", "next": "medianext",
                               "previous": "mediaprev"}[action])
        players = self._players()
        playing = [app for app, (state, _) in players.items() if state == "playing"]
        target = playing[0] if playing else None
        if target is None and action != "pause":
            loaded = [app for app, (state, _) in players.items() if state == "paused"]
            if len(loaded) > 1:
                raise MediaChoice(f"Both {' and '.join(loaded)} are paused: which one should I {action}?")
            target = loaded[0] if loaded else None
        if target is not None:
            verbs = {"play": "play", "pause": "pause", "next": "next track", "previous": "previous track"}
            before = players[target][1]
            out = _osascript(f'tell application "{target}"\n{verbs[action]}\ndelay 0.35\n'
                             'return (player state as string) & "|" & (name of current track) & " by " & '
                             '(artist of current track)\nend tell', runner=self._run)
            state, _, now = out.partition("|")
            ok = state == "paused" if action == "pause" else (now != before if action in ("next", "previous")
                                                             else state == "playing")
            return {"player": target, "verified": ok, "state": state, "now_playing": now}
        from app.desktop import macos

        if not macos.trusted():
            raise MediaError(("Spotify and Music are not playing, and the system media keys" if players else
                              "Nothing is playing in Spotify or Music, and the system media keys")
                             + " need the Accessibility permission. " + macos.ACCESSIBILITY_STEP)
        macos.press_media_key({"play": macos.NX_PLAY, "pause": macos.NX_PLAY, "next": macos.NX_NEXT,
                               "previous": macos.NX_PREVIOUS}[action])
        return {"player": "media keys", "verified": None,
                "note": "pressed the system media key (play/pause is a toggle): it reaches the app that played last, "
                        "often a browser tab, which XENIO cannot read back - say it was pressed, not that it worked"}

    def now_playing(self) -> dict:
        """What Spotify and Music are playing (read from the apps). A browser tab's audio cannot be identified."""
        if sys.platform.startswith("linux"):
            players = [{"player": p["app"], "state": p["state"], "track": f"{p['title']} by {p['artist']}" if p["artist"] else p["title"] or None} for p in self._linux_players()]
            return {"players": players, "playing": [p for p in players if p["state"] == "playing"], "note": "" if shutil.which("playerctl") else "playerctl is not installed, so XENIO cannot read what plays"}
        if sys.platform != "darwin":
            raise MediaError("Windows does not tell XENIO what is playing; it can only press the media keys")
        players = [{"player": app, "state": state, "track": track or None} for app, (state, track) in self._players().items()]
        return {"players": players, "playing": [p for p in players if p["state"] == "playing"],
                "note": "Only Spotify and Apple Music can be read. Audio from a browser tab (YouTube) is not visible "
                        "to XENIO, so never say what a browser is playing."}

    # ---- Linux: every player there answers the same questions (MPRIS), browsers too ----

    def _playerctl(self, *args: str) -> str:
        if shutil.which("playerctl") is None:
            return ""
        try:
            return (self._run(["playerctl", *args], capture_output=True, text=True, timeout=5, stdin=subprocess.DEVNULL).stdout or "").strip()
        except (OSError, subprocess.SubprocessError):
            return ""

    def _linux_players(self) -> list[dict]:
        out = []
        for line in self._playerctl("--all-players", "metadata", "--format", "{{playerName}}\x1f{{lc(status)}}\x1f{{title}}\x1f{{artist}}").splitlines():
            parts = (line.split("\x1f") + ["", "", "", ""])[:4]
            if parts[0]:
                out.append({"app": parts[0].capitalize(), "name": parts[0], "state": parts[1], "title": parts[2][:120], "artist": parts[3][:80]})
        return out

    def _linux_control(self, action: str) -> dict | None:
        """None: no player that can be asked, so the media key is pressed instead."""
        players = self._linux_players()
        playing = [p for p in players if p["state"] == "playing"]
        target = playing[0] if playing else None
        if target is None and action != "pause":
            loaded = [p for p in players if p["state"] == "paused"]
            if len(loaded) > 1:
                raise MediaChoice(f"Both {' and '.join(p['app'] for p in loaded[:2])} are paused: which one should I {action}?")
            target = loaded[0] if loaded else None
        if target is None:
            return None
        self._playerctl(f"--player={target['name']}", action)
        time.sleep(0.4)
        now = next((p for p in self._linux_players() if p["name"] == target["name"]), None) or {**target, "state": "stopped"}
        ok = now["state"] == "paused" if action == "pause" else now["title"] != target["title"] if action in ("next", "previous") else now["state"] == "playing"
        return {"player": target["app"], "verified": ok, "state": now["state"], "now_playing": f"{now['title']} by {now['artist']}" if now["artist"] else now["title"]}

    def _linux_spotify(self, track: Track) -> dict:
        if not any(p["name"] == "spotify" for p in self._linux_players()):
            subprocess.Popen(["spotify"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        now: dict = {}
        for turn in range(24):  # just opened, it takes some seconds before it listens
            if turn % 8 == 0:
                self._playerctl("--player=spotify", "open", track.url)
            time.sleep(0.4)
            now = next((p for p in self._linux_players() if p["name"] == "spotify"), {})
            if now.get("state") == "playing" and now.get("title", "").strip().lower() == track.title.lower():
                break
        title, artist = now.get("title", ""), now.get("artist", "")
        return {"player": "Spotify", "verified": now.get("state") == "playing" and title.strip().lower() == track.title.lower(), "state": now.get("state", "stopped"), "now_playing": f"{title} by {artist}" if artist else title}

    def _keys(self, key: str) -> dict:
        from app.desktop.input import DesktopController

        DesktopController().hotkey(key)
        return {"player": "media keys", "verified": None}

    # ---- volume ---------------------------------------------------------------------------------------------------

    def volume(self, change: str) -> dict:
        """up | down | mute | unmute | "0".."100". Returns the volume read back afterwards."""
        if sys.platform != "darwin":
            from app.desktop import volume

            try:
                return volume.change(change, VOLUME_STEP)
            except volume.VolumeError as exc:
                if change in ("up", "down"):
                    return self._keys({"up": "volumeup", "down": "volumedown"}[change])
                raise MediaError(str(exc)) from None
        read = 'return (output volume of (get volume settings) as string) & "|" & (output muted of (get volume settings) as string)'
        if change.isdigit():
            script = f"set volume output volume {max(0, min(int(change), 100))} without output muted\n{read}"
        elif change in ("up", "down"):
            sign = "+" if change == "up" else "-"
            script = (f"set v to output volume of (get volume settings)\nset volume output volume (v {sign} {VOLUME_STEP})"
                      f"{' without output muted' if change == 'up' else ''}\n{read}")
        elif change in ("mute", "unmute"):
            script = f"set volume {'with' if change == 'mute' else 'without'} output muted\n{read}"
        else:
            raise MediaError(f"unknown volume change {change!r}")
        level, _, muted = _osascript(script, runner=self._run).partition("|")
        return {"volume": int(level) if level.isdigit() else None, "muted": muted == "true", "verified": True}
