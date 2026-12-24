"""yt-dlp wrapper.

yt-dlp runs as a subprocess rather than an import, so an update takes effect
on the next job without restarting the server.
"""

import json
import logging
import sys
import threading
import time
import urllib.request
from collections.abc import Callable
from contextlib import contextmanager
from pathlib import Path

from .config import Config
from .errors import Busy, PipelineError
from .process import CancelToken, run

log = logging.getLogger(__name__)

_PYPI_URL = "https://pypi.org/pypi/yt-dlp/json"

AUDIO_FORMATS = ("mp3", "aac", "m4a", "opus", "flac", "wav")
# Prefer streams that already fit the container; otherwise take the best and convert.
VIDEO_FORMATS = {
    "mp4": ["-S", "res,ext:mp4:m4a", "--merge-output-format", "mp4/mkv", "--recode-video", "mp4"],
    "mkv": ["--merge-output-format", "mkv", "--remux-video", "mkv"],
    "webm": ["-f", "bv*[ext=webm]+ba[ext=webm]/bv*+ba/b",
             "--merge-output-format", "webm/mkv", "--recode-video", "webm"],
}
FORMATS = (*AUDIO_FORMATS, *VIDEO_FORMATS)
# Internal, not offered to clients: the streams as YouTube has them, for edits.convert().
ORIGINAL_AUDIO = "original-audio"
ORIGINAL_VIDEO = "original-video"


def format_args(fmt: str) -> list[str]:
    if fmt in VIDEO_FORMATS:
        return VIDEO_FORMATS[fmt]
    if fmt == ORIGINAL_AUDIO:
        return ["-f", "ba/b"]
    if fmt == ORIGINAL_VIDEO:
        return ["--merge-output-format", "mkv"]
    # yt-dlp cannot write raw .aac: it always wraps AAC in .m4a. See _to_adts.
    codec = "m4a" if fmt == "aac" else fmt
    return ["-f", "ba[ext=m4a]/ba/b" if codec == "m4a" else "ba/b",
            "-x", "--audio-format", codec, "--audio-quality", "0"]


def _version_key(version: str) -> tuple[int, ...]:
    # yt-dlp prints 2026.02.04 while PyPI normalises it to 2026.2.4.
    return tuple(int(p) for p in version.split(".") if p.isdigit())


class YtDlp:
    def __init__(self, config: Config):
        self._config = config
        self._cond = threading.Condition()
        self._active = 0
        self._updating = False

    # --- update -----------------------------------------------------------

    def status(self) -> dict:
        installed = self._installed()
        latest = self._latest()
        return {
            "installed": installed,
            "latest": latest,
            "update_available": _version_key(latest) > _version_key(installed),
        }

    def update(self) -> dict:
        """Upgrade to the latest release. Refuses while yt-dlp is in use."""
        with self._cond:
            if self._active or self._updating:
                raise Busy(
                    "yt-dlp is in use; update it after the current jobs finish", "ytdlp_busy")
            self._updating = True
        try:
            before = self._installed()
            code, _, err = run(
                [sys.executable, "-m", "pip", "install", "--upgrade",
                 "--disable-pip-version-check", "yt-dlp[default,deno]"], timeout=600)
            if code:
                detail = err.strip()[-500:]
                raise PipelineError(f"Update failed: {detail}", "update_failed", detail=detail)
            after = self._installed()
        finally:
            with self._cond:
                self._updating = False
                self._cond.notify_all()
        return {"previous": before, "installed": after, "updated": before != after}

    def start_auto_update(self) -> None:
        if self._config.auto_update_hours > 0:
            threading.Thread(target=self._auto_update, daemon=True).start()

    def _auto_update(self):
        while True:
            delay = self._config.auto_update_hours * 3600
            try:
                if self.status()["update_available"]:
                    log.warning("yt-dlp updated: %s", self.update())
            except Busy:
                delay = min(delay, 600)
            except Exception as e:  # keep the updater alive through network trouble
                log.warning("yt-dlp auto update failed: %s", e)
            time.sleep(delay)

    def _installed(self) -> str:
        code, out, err = run([sys.executable, "-m", "yt_dlp", "--ignore-config", "--version"],
                             timeout=60)
        if code:
            detail = err.strip()[-300:]
            raise PipelineError(f"yt-dlp does not run: {detail}", "ytdlp_broken", detail=detail)
        return out.strip()

    def _latest(self) -> str:
        try:
            with urllib.request.urlopen(_PYPI_URL, timeout=15) as r:
                return json.load(r)["info"]["version"]
        except (OSError, ValueError, KeyError) as e:
            raise PipelineError(
                f"Could not look up the latest yt-dlp version: {e}",
                "version_check_failed", detail=str(e)) from None

    # --- videos -----------------------------------------------------------

    def info(self, url: str, is_playlist: bool, token: CancelToken | None = None) -> dict:
        """Return {title, entries: [{id, title}]} without downloading."""
        args = ["-J", "--flat-playlist"]
        if is_playlist:
            args += ["--yes-playlist", "-I", f"1:{self._config.max_playlist_items}"]
        else:
            # Only the title is needed, so do not fail over missing formats.
            args += ["--no-playlist", "--ignore-no-formats-error"]
        data = json.loads(self._run([*args, "--", url], timeout=180, token=token))
        entries = data.get("entries") if is_playlist else [data]
        return {
            "title": data.get("title") or "",
            "entries": [{"id": e["id"], "title": e.get("title") or e["id"]}
                        for e in entries or [] if e and e.get("id")],
        }

    def download(self, video_id: str, fmt: str, directory: str, token: CancelToken,
                 on_progress: Callable[[str], None]) -> tuple[Path, str]:
        """Download and convert one video. Returns (file, title)."""
        result = {}

        def on_line(line):
            kind, _, value = line.partition(" ")
            if kind == "YTP_PROGRESS":
                on_progress(value.strip())
            elif kind == "YTP_FILE":
                result.update(json.loads(value))

        self._run([
            *format_args(fmt), "--no-playlist", "--newline", "--progress", "--no-simulate",
            "--progress-template", "download:YTP_PROGRESS %(progress._percent_str)s",
            "--print", "after_move:YTP_FILE %(.{filepath,title})j",
            "-o", f"{directory}/%(id)s.%(ext)s",
            "--", f"https://www.youtube.com/watch?v={video_id}",
        ], token=token, on_line=on_line)
        if not result.get("filepath"):
            raise PipelineError("yt-dlp did not produce a file", "no_output")
        path = Path(result["filepath"])
        if fmt == "aac":
            path = self._to_adts(path, token)
        return path, result.get("title") or video_id

    @staticmethod
    def _to_adts(path: Path, token: CancelToken) -> Path:
        """Copy the AAC stream out of an .m4a into a raw .aac file, without re-encoding."""
        target = path.with_suffix(".aac")
        code, _, err = run(["ffmpeg", "-v", "error", "-y", "-i", str(path), "-vn",
                            "-c:a", "copy", "-f", "adts", str(target)], token=token)
        if code:
            raise PipelineError(f"ffmpeg: {err.strip()[-300:]}")
        return target

    def _run(self, args, **kwargs) -> str:
        cmd = [sys.executable, "-m", "yt_dlp", "--ignore-config", "--no-warnings",
               *self._config.ytdlp_extra_args, *args]
        with self._in_use():
            code, out, err = run(cmd, **kwargs)
        if code:
            errors = [x for x in err.splitlines() if x.startswith("ERROR:")]
            raise PipelineError(errors[-1] if errors else f"yt-dlp: {err.strip()[-300:]}")
        return out

    @contextmanager
    def _in_use(self):
        with self._cond:
            self._cond.wait_for(lambda: not self._updating)
            self._active += 1
        try:
            yield
        finally:
            with self._cond:
                self._active -= 1
