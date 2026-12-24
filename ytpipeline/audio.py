"""Change the key and speed of audio with ffmpeg's Rubber Band filter."""

from dataclasses import dataclass
from pathlib import Path

from .errors import BadRequest, PipelineError
from .process import CancelToken, run

MAX_TRANSPOSE = 12   # semitones
MAX_PITCH = 100      # cents
MIN_SPEED, MAX_SPEED = 0.5, 2.0

# Encoder quality follows what yt-dlp uses for "--audio-quality 0".
_ENCODERS = {
    "mp3": ["-c:a", "libmp3lame", "-q:a", "0"],
    "aac": ["-c:a", "aac", "-q:a", "4", "-f", "adts"],
    "m4a": ["-c:a", "aac", "-q:a", "4", "-movflags", "+faststart"],
    "opus": ["-c:a", "libopus", "-b:a", "160k"],
    # The filter outputs floats, which would otherwise become 24-bit FLAC.
    "flac": ["-c:a", "flac", "-sample_fmt", "s16"],
    "wav": ["-c:a", "pcm_s16le"],
}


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


def convert(source: Path, fmt: str, tweak: Tweak, token: CancelToken | None = None) -> Path:
    """Apply tweak to the original audio and encode it as fmt, in a single pass."""
    # The source can already have the target's extension.
    target = source.with_name(f"{source.stem}.tweaked.{fmt}")
    code, _, err = run(["ffmpeg", "-v", "error", "-y", "-i", str(source), "-map", "0:a:0",
                        "-af", tweak.filter, *_ENCODERS[fmt], str(target)], token=token)
    if code:
        if "No such filter" in err:
            raise PipelineError(
                "This ffmpeg was built without the rubberband filter", "rubberband_missing")
        raise PipelineError(f"ffmpeg: {err.strip()[-300:]}")
    return target
