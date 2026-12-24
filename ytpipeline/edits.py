"""Clip a download, or change its key and speed, with ffmpeg."""

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from .errors import BadRequest, PipelineError
from .process import CancelToken, run

MAX_TRANSPOSE = 12   # semitones
MAX_PITCH = 100      # cents
MIN_SPEED, MAX_SPEED = 0.5, 2.0
MAX_TIME = 100 * 3600   # seconds

_TIME = re.compile(r"(?:(?:(\d+):)?(\d+):)?(\d+(?:\.\d*)?)")

# Encoder quality follows what yt-dlp uses for "--audio-quality 0".
_AUDIO_ENCODERS = {
    "mp3": ["-c:a", "libmp3lame", "-q:a", "0"],
    "aac": ["-c:a", "aac", "-q:a", "4", "-f", "adts"],
    "m4a": ["-c:a", "aac", "-q:a", "4", "-movflags", "+faststart"],
    "opus": ["-c:a", "libopus", "-b:a", "160k"],
    # The filter outputs floats, which would otherwise become 24-bit FLAC.
    "flac": ["-c:a", "flac", "-sample_fmt", "s16"],
    "wav": ["-c:a", "pcm_s16le"],
}
_H264 = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "192k"]
_VIDEO_ENCODERS = {
    "mp4": [*_H264, "-movflags", "+faststart"],
    "mkv": _H264,
    "webm": ["-c:v", "libvpx-vp9", "-crf", "30", "-b:v", "0", "-deadline", "good",
             "-cpu-used", "5", "-row-mt", "1", "-c:a", "libopus", "-b:a", "160k"],
}


def parse_time(value: str | int | float | None) -> float | None:
    """Accept seconds, "m:ss" or "h:mm:ss", all with optional decimals. Blank means None."""
    if value is None:
        return None
    if isinstance(value, str):
        # NFKC: Chinese and Japanese keyboards type full-width digits and colons.
        text = unicodedata.normalize("NFKC", value).strip()
        if not text:
            return None
        match = _TIME.fullmatch(text)
        seconds = sum(float(part or 0) * unit
                      for part, unit in zip(match.groups(), (3600, 60, 1))) if match else -1
    else:
        seconds = -1 if isinstance(value, bool) else value
    if not 0 <= seconds <= MAX_TIME:   # refuses NaN too
        raise BadRequest(f"Invalid time: {value}", "bad_time", value=str(value)[:50])
    return round(float(seconds), 3)


def _label(seconds: float) -> str:
    """83.5 -> "1m23.5s": a colon is not allowed in file names."""
    minutes, rest = divmod(round(seconds * 1000), 60_000)
    hours, minutes = divmod(minutes, 60)
    text = f"{rest / 1000:g}s"
    if hours or minutes:
        text = f"{minutes}m{text}"
    return f"{hours}h{text}" if hours else text


@dataclass(frozen=True)
class Clip:
    """The part to keep, in seconds of the original video."""

    start: float = 0.0
    end: float | None = None   # None: until the end of the video

    def __post_init__(self):
        if self.end is not None and self.end <= self.start:
            raise BadRequest("The end time must be after the start time", "clip_order")

    def __bool__(self) -> bool:
        return self != Clip()

    @property
    def suffix(self) -> str:
        """Goes at the end of the file name, e.g. " [1m5s-2m30s]"."""
        if not self:
            return ""
        return f" [{_label(self.start)}-{'end' if self.end is None else _label(self.end)}]"

    @property
    def input_args(self) -> list[str]:
        """Go before -i. ffmpeg then cuts exactly, as long as the stream is re-encoded."""
        args = ["-ss", str(self.start)] if self.start else []
        if self.end is not None:
            args += ["-t", f"{self.end - self.start:.3f}"]
        return args


@dataclass(frozen=True)
class Tweak:
    transpose: int = 0   # semitones
    pitch: int = 0       # cents, on top of transpose
    speed: float = 1.0   # does not affect the pitch, nor the other way round

    def __post_init__(self):
        # Written so that NaN is refused too.
        if not -MAX_TRANSPOSE <= self.transpose <= MAX_TRANSPOSE:
            raise BadRequest(f"transpose must be from -{MAX_TRANSPOSE} to {MAX_TRANSPOSE}")
        if not -MAX_PITCH <= self.pitch <= MAX_PITCH:
            raise BadRequest(f"pitch must be from -{MAX_PITCH} to {MAX_PITCH}")
        if not MIN_SPEED <= self.speed <= MAX_SPEED:
            raise BadRequest(f"speed must be from {MIN_SPEED:g} to {MAX_SPEED:g}")
        object.__setattr__(self, "speed", round(float(self.speed), 2))

    def __bool__(self) -> bool:
        return self != Tweak()

    @property
    def suffix(self) -> str:
        """Goes at the end of the file name, e.g. " [+2st -15ct 1.25x]"."""
        parts = []
        if self.transpose:
            parts.append(f"{self.transpose:+d}st")
        if self.pitch:
            parts.append(f"{self.pitch:+d}ct")
        if self.speed != 1:
            parts.append(f"{self.speed:g}x")
        return f" [{' '.join(parts)}]" if parts else ""

    @property
    def filter(self) -> str:
        ratio = 2 ** ((self.transpose + self.pitch / 100) / 12)
        # For some stream lengths rubberband drops its last block, up to 0.16 s of
        # sound. The added silence is dropped instead, or stays as a short pause.
        return (f"apad=pad_dur=0.1,rubberband=pitch={ratio:.8f}:tempo={self.speed:g}"
                ":pitchq=quality:channels=together")


def _duration(path: Path, token: CancelToken | None) -> float | None:
    code, out, _ = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "csv=p=0", str(path)], token=token)
    try:
        return float(out) if not code else None
    except ValueError:   # "N/A"
        return None


def convert(source: Path, fmt: str, tweak: Tweak, clip: Clip,
            token: CancelToken | None = None) -> Path:
    """Apply the edits to the original download and encode it as fmt, in a single pass."""
    if clip.start:
        # ffmpeg would succeed and write an empty file.
        duration = _duration(source, token)
        if duration is not None and clip.start >= duration:
            raise PipelineError(
                "The start time is after the end of the video", "clip_outside")
    if fmt in _VIDEO_ENCODERS:
        streams = ["-map", "0:v:0", "-map", "0:a:0?", *_VIDEO_ENCODERS[fmt]]
    else:
        streams = ["-map", "0:a:0", *(["-af", tweak.filter] if tweak else []),
                   *_AUDIO_ENCODERS[fmt]]
    # The source can already have the target's extension.
    target = source.with_name(f"{source.stem}.edited.{fmt}")
    code, _, err = run(["ffmpeg", "-v", "error", "-y", *clip.input_args, "-i", str(source),
                        *streams, "-map_chapters", "-1", str(target)], token=token)
    if code:
        if "No such filter" in err:
            raise PipelineError(
                "This ffmpeg was built without the rubberband filter", "rubberband_missing")
        raise PipelineError(f"ffmpeg: {err.strip()[-300:]}")
    return target
