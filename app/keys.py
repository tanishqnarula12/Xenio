"""Where XENIO keeps a key or a token: in the place that the system has for that.

* macOS: the login Keychain. That stays where it was written (app/foundry/mcp.py, app/personal/vault.py, app/backup.py).
* Windows: the Credential Manager, which encrypts it for your Windows account.
* Linux: the keyring of your desktop (GNOME Keyring, KWallet), through ``secret-tool``. Without one, a file that only you can read, outside XENIO's data folder
  so that no backup carries it. A server or a minimal desktop has no keyring, and XENIO's .env holds its keys the same way.

Standard library only: it also runs inside Hermes' Python."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

from app.host import LINUX, WINDOWS

MOST = 2000  # characters: Windows takes 2,560 bytes for one


class KeysError(Exception):
    """The system did not take it or give it back."""


class Keys:
    """Keys of one ``service``, each under a name."""

    def __init__(self, service: str, runner=subprocess.run, folder: Path | None = None):
        self.service, self._run = service, runner
        self._folder = folder or Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "xenio"

    def get(self, name: str) -> str:
        """"" when there is none."""
        if WINDOWS:
            return _credential_read(f"{self.service}/{name}")
        if self._ring():
            done = self._tool("lookup", "service", self.service, "account", name)
            if done is not None and done.returncode == 0 and done.stdout:
                return done.stdout.rstrip("\n")
        return self._file().get(self.service, {}).get(name, "")

    def put(self, name: str, secret: str) -> None:
        if not secret or len(secret) > MOST or any(c in secret for c in "\n\r\0"):
            raise KeysError("that is not a key that can be kept")
        if WINDOWS:
            _credential_write(f"{self.service}/{name}", secret)
            return
        if self._ring():
            done = self._tool("store", "--label", f"{self.service} ({name})", "service", self.service, "account", name, given=secret)
            if done is not None and done.returncode == 0 and self.get(name) == secret:
                self._write({**self._file(), self.service: {k: v for k, v in self._file().get(self.service, {}).items() if k != name}}, only_if_there=True)
                return
        self._write({**self._file(), self.service: {**self._file().get(self.service, {}), name: secret}})

    def delete(self, name: str) -> None:
        if WINDOWS:
            _credential_delete(f"{self.service}/{name}")
            return
        if self._ring():
            self._tool("clear", "service", self.service, "account", name)
        self._write({**self._file(), self.service: {k: v for k, v in self._file().get(self.service, {}).items() if k != name}}, only_if_there=True)

    # ---- Linux: the desktop's keyring, else a file ----

    @staticmethod
    def _ring() -> bool:
        """A keyring needs a desktop session: without one ``secret-tool`` waits for an answer that never comes."""
        return LINUX and bool(os.environ.get("DBUS_SESSION_BUS_ADDRESS")) and bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")) and shutil.which("secret-tool") is not None

    def _tool(self, *args: str, given: str | None = None):
        try:
            return self._run(["secret-tool", *args], input=given, stdin=None if given is not None else subprocess.DEVNULL, capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.SubprocessError):  # locked, and nobody typed its password
            return None

    def _file(self) -> dict[str, dict[str, str]]:
        try:
            kept = json.loads((self._folder / "keys.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return {k: v for k, v in kept.items() if isinstance(v, dict)} if isinstance(kept, dict) else {}

    def _write(self, kept: dict, only_if_there: bool = False) -> None:
        path = self._folder / "keys.json"
        if only_if_there and not path.exists():
            return
        try:
            self._folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            fresh = path.with_name("keys.json.new")
            with os.fdopen(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
                json.dump(kept, f)
            os.replace(fresh, path)
        except OSError as exc:
            raise KeysError(f"the key could not be kept ({type(exc).__name__})") from None


# ---- Windows: the Credential Manager ------------------------------------------------------------------------------------


def _advapi():
    import ctypes
    from ctypes import wintypes as w

    class Credential(ctypes.Structure):
        _fields_ = [("Flags", w.DWORD), ("Type", w.DWORD), ("TargetName", w.LPWSTR), ("Comment", w.LPWSTR), ("LastWritten", w.FILETIME), ("BlobSize", w.DWORD),
                    ("Blob", ctypes.POINTER(ctypes.c_ubyte)), ("Persist", w.DWORD), ("AttributeCount", w.DWORD), ("Attributes", ctypes.c_void_p),
                    ("TargetAlias", w.LPWSTR), ("UserName", w.LPWSTR)]

    lib = ctypes.WinDLL("advapi32", use_last_error=True)
    lib.CredReadW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.POINTER(ctypes.POINTER(Credential))]
    lib.CredWriteW.argtypes = [ctypes.POINTER(Credential), w.DWORD]
    lib.CredDeleteW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD]
    lib.CredFree.argtypes = [ctypes.c_void_p]
    lib.CredFree.restype = None
    for f in (lib.CredReadW, lib.CredWriteW, lib.CredDeleteW):
        f.restype = w.BOOL
    return ctypes, lib, Credential


_GENERIC, _THIS_PC, _NOT_FOUND = 1, 2, 1168


def _credential_read(target: str) -> str:
    ctypes, lib, Credential = _advapi()
    found = ctypes.POINTER(Credential)()
    if not lib.CredReadW(target, _GENERIC, 0, ctypes.byref(found)):
        if ctypes.get_last_error() == _NOT_FOUND:
            return ""
        raise KeysError(f"the Windows Credential Manager did not answer (error {ctypes.get_last_error()})")
    try:
        return ctypes.string_at(found.contents.Blob, found.contents.BlobSize).decode("utf-8", "replace")
    finally:
        lib.CredFree(found)


def _credential_write(target: str, secret: str) -> None:
    ctypes, lib, Credential = _advapi()
    blob = secret.encode("utf-8")
    buffer = (ctypes.c_ubyte * len(blob)).from_buffer_copy(blob)
    made = Credential(Type=_GENERIC, TargetName=target, BlobSize=len(blob), Blob=buffer, Persist=_THIS_PC, UserName="XENIO")
    if not lib.CredWriteW(ctypes.byref(made), 0):
        raise KeysError(f"the Windows Credential Manager did not keep the key (error {ctypes.get_last_error()})")


def _credential_delete(target: str) -> None:
    ctypes, lib, _ = _advapi()
    if not lib.CredDeleteW(target, _GENERIC, 0) and ctypes.get_last_error() != _NOT_FOUND:
        raise KeysError(f"the Windows Credential Manager did not delete the key (error {ctypes.get_last_error()})")
