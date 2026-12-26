"""Pictures made smaller, cut or turned into another format where macOS's own tools (sips, qlmanage) are not there: Windows and Linux, with Pillow, which is
only installed on those two. Each of these gives back nothing when it cannot be done, as the Mac's tools do, and the original is never touched."""

from __future__ import annotations

import io
from pathlib import Path

_MOST_PIXELS = 200_000_000  # a picture that unpacks to more than this is an attack or a mistake


def _open(source: Path | bytes):
    from PIL import Image, ImageOps  # pyrefly: ignore[missing-import] - not installed on a Mac

    Image.MAX_IMAGE_PIXELS = _MOST_PIXELS
    try:
        from pillow_heif import register_heif_opener   # pyrefly: ignore[missing-import] - an iPhone's photos, where somebody installed it

        register_heif_opener()
    except ImportError:
        pass
    return ImageOps.exif_transpose(Image.open(io.BytesIO(source) if isinstance(source, bytes) else source))


def _save(picture, form: str, quality: int = 85) -> bytes:
    out = io.BytesIO()
    if form == "jpeg" and picture.mode not in ("RGB", "L"):
        from PIL import Image  # pyrefly: ignore[missing-import] - not installed on a Mac

        flat = Image.new("RGB", picture.size, "white")  # JPEG has no see-through: white behind it, not black
        whole = picture.convert("RGBA")
        flat.paste(whole, mask=whole.getchannel("A"))
        picture = flat
    picture.save(out, form.upper(), **({"quality": quality} if form == "jpeg" else {}))
    return out.getvalue()


def fit(source: Path | bytes, edge: int, form: str = "jpeg", quality: int = 85) -> bytes | None:
    """The whole picture with its longest side at most ``edge``."""
    try:
        picture = _open(source)
        picture.thumbnail((edge, edge))
        return _save(picture, form, quality)
    except Exception:  # noqa: BLE001 - Pillow missing, or a file that is no picture: the caller goes on without
        return None


def edit(source: Path, target: Path, *, longest: int = 0, crop: tuple[int, int] | None = None, turn: int = 0, flip: str = "", form: str = "") -> str:
    """Several changes at once, in this order: smaller, cut to the middle, turned clockwise, mirrored. "" when it worked, else why not."""
    try:
        picture = _open(source)
        if longest:
            scale = longest / max(picture.size)
            picture = picture.resize((max(1, round(picture.width * scale)), max(1, round(picture.height * scale))))
        if crop:
            wide, high = min(crop[0], picture.width), min(crop[1], picture.height)
            left, top = (picture.width - wide) // 2, (picture.height - high) // 2
            picture = picture.crop((left, top, left + wide, top + high))
        if turn:
            picture = picture.rotate(-turn, expand=True)
        if flip in ("horizontal", "vertical"):
            from PIL import ImageOps  # pyrefly: ignore[missing-import] - not installed on a Mac

            picture = ImageOps.mirror(picture) if flip == "horizontal" else ImageOps.flip(picture)
        form = form or {".jpg": "jpeg", ".jpeg": "jpeg", ".tif": "tiff", ".heic": "heif"}.get(target.suffix.lower(), target.suffix.lower().lstrip(".") or "png")
        target.write_bytes(_save(picture, form))
    except ImportError:
        return "the Python package 'pillow' is missing"
    except Exception as exc:  # noqa: BLE001
        return str(exc)[:200] or type(exc).__name__
    return ""
