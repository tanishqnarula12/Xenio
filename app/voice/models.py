"""The voice models XENIO keeps on this Mac, fetched once: a download that breaks goes on where it stopped (weak internet is the normal case, not the
exception), is checked against its known checksum, and only then unpacked."""

from __future__ import annotations

import hashlib
import logging
import os
import tarfile
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

log = logging.getLogger("xenio.voice.models")

RELEASES = "https://github.com/k2-fsa/sherpa-onnx/releases/download"
KOKORO_URL = f"{RELEASES}/tts-models/kokoro-int8-multi-lang-v1_0.tar.bz2"
# The makers replaced this file on 2026-12-26: its voices had a faint whistle at 4.8 and 9.6 kHz (their pull request 4603). Compared file by file with the
# one before: only the model and the Chinese word list are new. A voice that is here already stays.
KOKORO_SHA256 = "986f8279096a8feeba7debbb229c9d878cb52caed46ad53279b2a0557bf121d7"
KOKORO_MB = 126
TRIES = 8  # each one goes on where the last stopped
CHUNK = 256 * 1024

Progress = Callable[[int, int], None]  # bytes so far, bytes in all (0: not known)


class DownloadError(Exception):
    pass


def _when_free(change: Callable[[], object], sleep=time.sleep) -> None:
    """On Windows a virus scanner holds a new file for a moment, and until it lets go the file can be neither renamed nor deleted."""
    for wait in (0.2, 0.5, 1, 2, 4, 8):
        try:
            change()
            return
        except PermissionError:
            sleep(wait)
    change()


def fetch(url: str, to: Path, sha256: str, progress: Progress | None = None, opener=urllib.request.urlopen, sleep=time.sleep) -> Path:
    """``url`` at ``to``, whole and checked. What a broken try already brought stays in ``to``.part and is not fetched again."""
    if to.is_file() and _sha256(to) == sha256:
        return to
    to.parent.mkdir(parents=True, exist_ok=True)
    part = to.with_name(to.name + ".part")
    why = ""
    for attempt in range(TRIES):
        have = part.stat().st_size if part.exists() else 0
        request = urllib.request.Request(url, headers={"Range": f"bytes={have}-"} if have else {})
        try:
            with opener(request, timeout=30) as answer:
                go_on = have > 0 and getattr(answer, "status", 200) == 206
                left = int(answer.headers.get("Content-Length") or 0)
                done, total = (have, have + left) if go_on else (0, left)
                with open(part, "ab" if go_on else "wb") as out:
                    while chunk := answer.read(CHUNK):
                        out.write(chunk)
                        done += len(chunk)
                        if progress is not None:
                            progress(done, total)
            if total and done < total:
                raise OSError("the connection was closed early")
        except urllib.error.HTTPError as exc:
            why = f"the server answered {exc.code}"
            if exc.code != 416:  # 416: all of it is here already
                if exc.code < 500 and exc.code != 429:
                    break
                sleep(min(2 ** attempt, 20))
                continue
        except OSError as exc:  # URLError and timeouts are OSErrors
            why = str(getattr(exc, "reason", "") or exc) or type(exc).__name__
            sleep(min(2 ** attempt, 20))
            continue
        if _sha256(part) == sha256:
            _when_free(lambda: os.replace(part, to), sleep)
            return to
        part.unlink(missing_ok=True)  # damaged on the way: from the start
        why = "the file arrived damaged"
    raise DownloadError(f"could not download {to.name}: {why}")


def _sha256(path: Path) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fetch_archive(url: str, models_dir: Path, sha256: str, progress: Progress | None = None, **how) -> None:
    """A .tar.bz2 unpacked into ``models_dir``; the archive itself is not kept."""
    archive = fetch(url, Path(models_dir) / url.rsplit("/", 1)[1], sha256, progress, **how)
    with tarfile.open(archive, mode="r:bz2") as tar:
        tar.extractall(models_dir, filter="data")
    try:
        _when_free(lambda: archive.unlink(missing_ok=True))
    except OSError as exc:  # it is unpacked, and that is what counts
        log.info("The archive %s could not be deleted: %s", archive.name, exc)


def ensure_kokoro(models_dir: Path, progress: Progress | None = None) -> Path:
    """XENIO's own voice on this Mac (English): free, and nothing it says leaves the Mac."""
    from app.voice.kokoro import MODEL_DIR, available

    target = Path(models_dir) / MODEL_DIR
    if not available(target):
        log.info("Downloading XENIO's voice (one-time, %d MB)", KOKORO_MB)
        fetch_archive(KOKORO_URL, Path(models_dir), KOKORO_SHA256, progress)
        if not available(target):
            raise DownloadError("XENIO's voice was unpacked incorrectly")
    return target
