"""Live preview: the project's pages served on this Mac only (127.0.0.1), reloading by themselves after every change.

The editor opens it beside your code (VS Code's Simple Browser), so you watch the page come together as XENIO writes it.
One server per project folder, started on the first Preview and kept while XENIO Code runs.

What it serves: files inside the project, read-only, GET only. Never a dot path (.git, .env, .agents' own folder names
in the address), never a secrets file, never anything outside the folder (links are followed, then checked again).
It answers only requests addressed to 127.0.0.1/localhost on its own port, so a web page elsewhere cannot use a DNS
trick to read your files through it.
"""

from __future__ import annotations

import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

RELOAD_PATH = "/__xenio_reload"
SKIP_DIRS = {"node_modules", "__pycache__", ".git", ".venv", "venv", "dist-cache"}
MAX_FILES = 5000
POLL = 0.5

RELOAD_SCRIPT = (
    "<script>/* XENIO live preview: reloads after every change (not in a headless browser: a screenshot would wait on it) */"
    "(function(){if(/Headless/.test(navigator.userAgent))return;var s=new EventSource('" + RELOAD_PATH + "');"
    "s.onmessage=function(e){if(e.data==='reload'){var y=scrollY;sessionStorage.setItem('xenio-y',y);location.reload();}};"
    "var y=sessionStorage.getItem('xenio-y');if(y!==null){sessionStorage.removeItem('xenio-y');"
    "addEventListener('load',function(){scrollTo(0,+y);});}})();</script>"
)

TYPES = {".html": "text/html; charset=utf-8", ".htm": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".js": "text/javascript; charset=utf-8", ".mjs": "text/javascript; charset=utf-8", ".json": "application/json",
         ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
         ".webp": "image/webp", ".avif": "image/avif", ".ico": "image/x-icon", ".woff": "font/woff", ".woff2": "font/woff2",
         ".ttf": "font/ttf", ".otf": "font/otf", ".mp4": "video/mp4", ".webm": "video/webm", ".mp3": "audio/mpeg",
         ".txt": "text/plain; charset=utf-8", ".xml": "application/xml", ".wasm": "application/wasm", ".glb": "model/gltf-binary",
         ".gltf": "model/gltf+json"}

_servers: dict[str, "Preview"] = {}
_lock = threading.Lock()


def signature(root: Path) -> tuple:
    """What changed: every file's path, size and time (dot folders and node_modules left out)."""
    out = []
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in SKIP_DIRS]
        for name in files:
            if name.startswith("."):
                continue
            try:
                st = os.stat(os.path.join(dirpath, name))
            except OSError:
                continue
            out.append((dirpath, name, st.st_size, st.st_mtime_ns))
            if len(out) >= MAX_FILES:
                return tuple(sorted(out))
    return tuple(sorted(out))


class Preview:
    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        from app.safety import policy

        self._paths = policy.PathPolicy(workspace=self.root)
        handler = self._handler()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, name="xenio-preview", daemon=True)
        self.thread.start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def resolve(self, raw_path: str) -> Path | None:
        """The file an address names, or None when it may not be served."""
        parts = [p for p in unquote(urlsplit(raw_path).path).split("/") if p]
        if any(p.startswith(".") or "\\" in p or "\x00" in p for p in parts):
            return None
        full = (self.root.joinpath(*parts) if parts else self.root).resolve()
        if full != self.root and self.root not in full.parents:
            return None
        if full.is_dir():
            full = full / "index.html"
        if not full.is_file() or self._paths.category(full) == "secret":
            return None
        return full

    def _handler(self):
        preview = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "XENIO-preview"

            def log_message(self, *args):  # quiet: the terminal UI shares this process
                pass

            def _host_ok(self) -> bool:
                return (self.headers.get("Host") or "") in (f"127.0.0.1:{preview.port}", f"localhost:{preview.port}")

            def do_GET(self):  # noqa: N802
                if not self._host_ok():
                    return self._plain(403, "Forbidden: XENIO's preview answers only 127.0.0.1")
                if self.path.split("?")[0] == RELOAD_PATH:
                    return self._events()
                path = preview.resolve(self.path)
                if path is None:
                    return self._plain(404, "Not found")
                data = path.read_bytes()
                kind = TYPES.get(path.suffix.lower(), "application/octet-stream")
                if kind.startswith("text/html"):
                    text = data.decode("utf-8", "replace")
                    at = text.lower().rfind("</body>")
                    text = text[:at] + RELOAD_SCRIPT + text[at:] if at >= 0 else text + RELOAD_SCRIPT
                    data = text.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)

            def do_HEAD(self):  # noqa: N802
                self._plain(405, "GET only")

            do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD  # noqa: N815

            def _plain(self, code: int, text: str):
                body = text.encode()
                self.send_response(code)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(body)

            def _events(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                seen = signature(preview.root)
                beat = time.monotonic()
                try:
                    while True:
                        time.sleep(POLL)
                        now = signature(preview.root)
                        if now != seen:
                            time.sleep(0.15)  # let a burst of writes finish
                            seen = signature(preview.root)
                            self.wfile.write(b"data: reload\n\n")
                            self.wfile.flush()
                            return
                        if time.monotonic() - beat > 15:
                            self.wfile.write(b": still here\n\n")
                            self.wfile.flush()
                            beat = time.monotonic()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    return

        return Handler


def serve(root: Path) -> Preview:
    """This project's preview server, started on first use."""
    key = str(Path(root).resolve())
    with _lock:
        p = _servers.get(key)
        if p is None or not p.thread.is_alive():
            p = _servers[key] = Preview(Path(key))
        return p


def stop_all() -> None:
    with _lock:
        for p in _servers.values():
            p.stop()
        _servers.clear()


__all__ = ["Preview", "serve", "stop_all", "signature", "RELOAD_PATH"]
