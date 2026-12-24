"""File name and folder path handling."""

import re
import unicodedata

from .errors import BadRequest

_ILLEGAL = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
_RESERVED = re.compile(r"^(con|prn|aux|nul|com[0-9]|lpt[0-9])(?=\.|$)", re.IGNORECASE)
# Most file systems cap a name at 255 bytes. Leave room for " [id]" and the extension.
MAX_STEM_BYTES = 220


def normalize_stem(name: str, max_bytes: int = MAX_STEM_BYTES) -> str:
    """Make a name valid on Windows, macOS, Linux, SMB and cloud drives.

    Keeps CJK and other non-ASCII letters; only problematic characters change.
    """
    name = unicodedata.normalize("NFKC", name)
    # Drop invisible format characters, but keep ZWNJ/ZWJ, which scripts and emoji need.
    name = "".join(
        c for c in name if c in "\u200c\u200d" or unicodedata.category(c) not in ("Cf", "Cs")
    )
    name = _ILLEGAL.sub("_", name)
    name = re.sub(r"\s+", " ", name).strip(" .")
    name = _RESERVED.sub(r"_\1", name)
    name = name.encode()[:max_bytes].decode(errors="ignore").rstrip(" .")
    return name or "untitled"


def raw_stem(name: str) -> str:
    """Keep the name as is, except what would change the path itself."""
    name = name.replace("/", "／").replace("\x00", "").strip()
    return {"": "untitled", ".": "．", "..": "．．"}.get(name, name)


def make_stem(name: str, normalize: bool, suffix: str = "") -> str:
    """Return the file name without extension. A long name is cut before the suffix."""
    if normalize:
        return normalize_stem(name, MAX_STEM_BYTES - len(suffix.encode())) + suffix
    return raw_stem(name) + suffix


def unique_filename(stem: str, ext: str, video_id: str, taken: set[str]) -> str:
    """Return stem.ext, adding the video id when that name is already taken.

    If even the name with the id exists, it is an earlier copy of the same
    video, so replacing it is fine.
    """
    name = f"{stem}.{ext}"
    if name.casefold() in taken:
        name = f"{stem} [{video_id}].{ext}"
    return name


def clean_folder(path: str) -> str:
    """Normalise a client supplied folder path, refusing to leave the base."""
    parts = [p.strip() for p in path.replace("\\", "/").split("/")]
    parts = [p for p in parts if p]
    for part in parts:
        if part in (".", "..") or re.search(r"[\x00-\x1f]", part):
            raise BadRequest(f"Invalid folder path: {path!r}", "bad_folder", path=path)
    return "/".join(parts)


def join_folder(*paths: str) -> str:
    return "/".join(p for p in map(clean_folder, paths) if p)
