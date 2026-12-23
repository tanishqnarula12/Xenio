"""Notifications on your phone (Web Push), with nothing in between able to read them.

Chrome on Android gives the page an address at Google's push service. XENIO encrypts each note for that one phone (RFC 8291,
aes128gcm: only the phone holds the key) and signs the request with its own key (RFC 8292, VAPID). Google carries a sealed
envelope: it sees that something was sent and when, never the words. No account, no key to buy, no third party library.
"""

from __future__ import annotations

import base64
import json
import os
import time
from collections.abc import Callable
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

# a phone may only name a real push service: XENIO never posts to an address of a page's choosing
SERVICES = ("fcm.googleapis.com", "updates.push.services.mozilla.com", "web.push.apple.com")
SERVICE_ENDINGS = (".push.apple.com", ".notify.windows.com", ".push.services.mozilla.com")
MAX_BODY = 2800  # a push may hold 4096 bytes, sealed
CONTACT = "mailto:push@example.com"  # the signature has a contact field; the user's address is never put in it


class PushError(Exception):
    pass


class PushGone(PushError):
    """The phone took its address back (the app was removed, or notifications were switched off there)."""


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64(text: str) -> bytes:
    try:
        return base64.urlsafe_b64decode(str(text) + "=" * (-len(str(text)) % 4))
    except ValueError as exc:
        raise PushError("that is not a push address") from exc


def service_ok(endpoint: str) -> bool:
    parts = urlsplit(str(endpoint))
    host = (parts.hostname or "").lower()
    try:
        port = parts.port
    except ValueError:
        return False
    return (parts.scheme == "https" and port in (None, 443) and not parts.username and len(endpoint) < 1500
            and (host in SERVICES or host.endswith(SERVICE_ENDINGS)))


def clean_subscription(raw: dict) -> dict:
    """What a phone sends when notifications are switched on, checked; raises PushError."""
    keys = raw.get("keys") if isinstance(raw.get("keys"), dict) else {}
    out = {"endpoint": str(raw.get("endpoint") or ""), "p256dh": str(keys.get("p256dh") or ""), "auth": str(keys.get("auth") or "")}
    if not service_ok(out["endpoint"]):
        raise PushError("that is not a push service XENIO knows")
    point = unb64(out["p256dh"])
    if len(point) != 65 or len(unb64(out["auth"])) != 16:
        raise PushError("the phone's key is damaged: switch notifications off and on again")
    try:
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), point)
    except ValueError as exc:
        raise PushError("the phone's key is damaged: switch notifications off and on again") from exc
    return out


def new_key() -> str:
    """XENIO's own signing key, as text to keep."""
    key = ec.generate_private_key(ec.SECP256R1())
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()


def _load(pem: str) -> ec.EllipticCurvePrivateKey:
    return serialization.load_pem_private_key(pem.encode(), password=None)  # type: ignore[return-value]


def _point(key: ec.EllipticCurvePublicKey) -> bytes:
    return key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def public_key(pem: str) -> str:
    return b64(_point(_load(pem).public_key()))


def _hkdf(salt: bytes, secret: bytes, info: bytes, length: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(secret)


def seal(message: bytes, p256dh: str, auth: str, *, salt: bytes | None = None, sender: ec.EllipticCurvePrivateKey | None = None) -> bytes:
    """RFC 8291. ``salt`` and ``sender`` are fresh each time (given only to check against the RFC's own example)."""
    if len(message) > 3900:
        raise PushError("the note is too long")
    salt = salt or os.urandom(16)
    sender = sender or ec.generate_private_key(ec.SECP256R1())
    theirs, mine = unb64(p256dh), _point(sender.public_key())
    shared = sender.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), theirs))
    ikm = _hkdf(unb64(auth), shared, b"WebPush: info\x00" + theirs + mine, 32)
    key = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    header = salt + (4096).to_bytes(4, "big") + bytes([len(mine)]) + mine
    return header + AESGCM(key).encrypt(nonce, message + b"\x02", None)


def authorization(endpoint: str, pem: str, now: float | None = None) -> str:
    """The signed "it is really XENIO" header, good for 12 hours at this one push service."""
    parts = urlsplit(endpoint)
    head = b64(json.dumps({"typ": "JWT", "alg": "ES256"}).encode())
    body = b64(json.dumps({"aud": f"{parts.scheme}://{parts.netloc}", "exp": int((now or time.time()) + 12 * 3600), "sub": CONTACT}).encode())
    key = _load(pem)
    r, s = decode_dss_signature(key.sign(f"{head}.{body}".encode(), ec.ECDSA(hashes.SHA256())))
    signature = b64(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
    return f"vapid t={head}.{body}.{signature}, k={public_key(pem)}"


def clip(text: str, limit: int) -> str:
    text = " ".join("".join(ch if ch.isprintable() else " " for ch in str(text or "")).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _post(url: str, body: bytes, headers: dict) -> int:
    import httpx

    return httpx.post(url, content=body, headers=headers, timeout=15, follow_redirects=False).status_code


def send(subscription: dict, note: dict, pem: str, ttl: int = 12 * 3600, urgent: bool = False,
         post: Callable[[str, bytes, dict], int] = _post) -> None:
    """One note to one phone. PushGone when that phone does not take them any more; PushError otherwise."""
    if not service_ok(subscription["endpoint"]):
        raise PushError("that is not a push service XENIO knows")
    data = json.dumps(note, ensure_ascii=False).encode()
    if len(data) > MAX_BODY:
        data = json.dumps({**note, "body": clip(note.get("body", ""), 500)}, ensure_ascii=False).encode()
    body = seal(data, subscription["p256dh"], subscription["auth"])
    try:
        status = post(subscription["endpoint"], body, {
            "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream", "TTL": str(ttl),
            "Urgency": "high" if urgent else "normal", "Authorization": authorization(subscription["endpoint"], pem)})
    except Exception as exc:  # noqa: BLE001 - offline, a timeout: the note is on the Mac anyway
        raise PushError(f"the push service could not be reached ({type(exc).__name__})") from None
    if status in (404, 410):
        raise PushGone("this phone does not take notifications any more")
    if status >= 300:
        raise PushError(f"the push service answered {status}")
