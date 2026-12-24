"""Runs the real ffmpeg on generated tones."""

import array
import shutil
import subprocess

import pytest

from ytpipeline.audio import _ENCODERS, Tweak, convert
from ytpipeline.ytdlp import AUDIO_FORMATS

RATE = 48000
# A whole number of AAC frames: without padding, rubberband would cut off the end.
SECONDS = 94 * 1024 / RATE


def has_rubberband():
    return shutil.which("ffmpeg") and "rubberband" in subprocess.run(
        ["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True).stdout


pytestmark = pytest.mark.skipif(not has_rubberband(), reason="ffmpeg has no rubberband filter")


@pytest.fixture(scope="module")
def tone(tmp_path_factory):
    path = tmp_path_factory.mktemp("tone") / "source.m4a"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"sine=440:d={SECONDS}:r={RATE}",
                    "-ac", "2", str(path)], check=True)
    return path


def measure(path):
    """Return (seconds until the tone ends, Hz in the middle second)."""
    pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(RATE),
                          "-f", "s16le", "-"], capture_output=True, check=True).stdout
    samples = array.array("h", pcm)
    end = max(i for i, v in enumerate(samples) if abs(v) > 1000)
    start = (end - RATE) // 2
    middle = samples[start:start + RATE]
    # Counts upward zero crossings.
    return end / RATE, sum(a < 0 <= b for a, b in zip(middle, middle[1:]))


@pytest.mark.parametrize("tweak,hertz", [
    (Tweak(transpose=12), 880), (Tweak(transpose=-12), 220), (Tweak(transpose=2), 493.9),
    (Tweak(pitch=50), 452.9), (Tweak(transpose=1, pitch=-100), 440),
])
def test_pitch_keeps_the_speed(tone, tweak, hertz):
    seconds, actual = measure(convert(tone, "wav", tweak))
    assert seconds == pytest.approx(SECONDS, abs=0.03)
    assert actual == pytest.approx(hertz, abs=2)


@pytest.mark.parametrize("tweak,hertz", [
    (Tweak(speed=2), 440), (Tweak(speed=0.5), 440), (Tweak(speed=1.25, transpose=12), 880),
])
def test_speed_keeps_the_pitch(tone, tweak, hertz):
    seconds, actual = measure(convert(tone, "wav", tweak))
    assert seconds == pytest.approx(SECONDS / tweak.speed, abs=0.03)
    assert actual == pytest.approx(hertz, abs=2)


@pytest.mark.parametrize("fmt,codec", [
    ("mp3", "mp3"), ("aac", "aac"), ("m4a", "aac"), ("opus", "opus"), ("flac", "flac"),
    ("wav", "pcm_s16le"),
])
def test_every_audio_format(tone, fmt, codec):
    path = convert(tone, fmt, Tweak(transpose=12))
    assert path != tone and path.suffix == f".{fmt}"
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name",
                            "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    assert probe.stdout.strip() == codec
    seconds, hertz = measure(path)
    assert seconds == pytest.approx(SECONDS, abs=0.03) and hertz == pytest.approx(880, abs=2)


def test_encoders_cover_the_offered_formats():
    assert set(_ENCODERS) == set(AUDIO_FORMATS)
