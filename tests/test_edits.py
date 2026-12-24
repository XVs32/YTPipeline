"""Runs the real ffmpeg on generated tones and pictures."""

import array
import shutil
import subprocess

import pytest

from ytpipeline.edits import _AUDIO_ENCODERS, _VIDEO_ENCODERS, Clip, Tweak, convert
from ytpipeline.errors import PipelineError
from ytpipeline.ytdlp import AUDIO_FORMATS, VIDEO_FORMATS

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
    """Return (seconds until the tone ends, Hz in the middle)."""
    pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(RATE),
                          "-f", "s16le", "-"], capture_output=True, check=True).stdout
    samples = array.array("h", pcm)
    end = max(i for i, v in enumerate(samples) if abs(v) > 1000)
    window = min(RATE, end // 2)   # stays clear of encoder noise at the ends
    start = (end - window) // 2
    middle = samples[start:start + window]
    # Counts upward zero crossings.
    return end / RATE, sum(a < 0 <= b for a, b in zip(middle, middle[1:])) * RATE / window


@pytest.mark.parametrize("tweak,hertz", [
    (Tweak(transpose=12), 880), (Tweak(transpose=-12), 220), (Tweak(transpose=2), 493.9),
    (Tweak(pitch=50), 452.9), (Tweak(transpose=1, pitch=-100), 440),
])
def test_pitch_keeps_the_speed(tone, tweak, hertz):
    seconds, actual = measure(convert(tone, "wav", tweak, Clip()))
    assert seconds == pytest.approx(SECONDS, abs=0.03)
    assert actual == pytest.approx(hertz, abs=2)


@pytest.mark.parametrize("tweak,hertz", [
    (Tweak(speed=2), 440), (Tweak(speed=0.5), 440), (Tweak(speed=1.25, transpose=12), 880),
])
def test_speed_keeps_the_pitch(tone, tweak, hertz):
    seconds, actual = measure(convert(tone, "wav", tweak, Clip()))
    assert seconds == pytest.approx(SECONDS / tweak.speed, abs=0.03)
    assert actual == pytest.approx(hertz, abs=2)


@pytest.mark.parametrize("fmt,codec", [
    ("mp3", "mp3"), ("aac", "aac"), ("m4a", "aac"), ("opus", "opus"), ("flac", "flac"),
    ("wav", "pcm_s16le"),
])
def test_every_audio_format(tone, fmt, codec):
    path = convert(tone, fmt, Tweak(transpose=12), Clip())
    assert path != tone and path.suffix == f".{fmt}"
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name",
                            "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    assert probe.stdout.strip() == codec
    seconds, hertz = measure(path)
    assert seconds == pytest.approx(SECONDS, abs=0.03) and hertz == pytest.approx(880, abs=2)


def test_encoders_cover_the_offered_formats():
    assert set(_AUDIO_ENCODERS) == set(AUDIO_FORMATS)
    assert set(_VIDEO_ENCODERS) == set(VIDEO_FORMATS)


@pytest.fixture(scope="module")
def video(tmp_path_factory):
    """3 s at 20 fps: black, white from 1.3 s, black from 2.3 s. The only keyframe is at 0.

    The sound changes from 440 to 880 Hz at 1.3 s.
    """
    path = tmp_path_factory.mktemp("video") / "source.mkv"
    subprocess.run([
        "ffmpeg", "-v", "error",
        "-f", "lavfi", "-i", "color=black:s=64x64:r=20:d=3,"
        "drawbox=color=white:t=fill:enable='between(t,1.29,2.29)'",
        "-f", "lavfi", "-i", f"aevalsrc='0.3*sin(2*PI*440*t*(1+gte(t,1.3)))':s={RATE}:d=3",
        "-c:v", "libx264", "-g", "1000", "-sc_threshold", "0", "-c:a", "aac", str(path)], check=True)
    return path


def frames(path):
    """Return the brightness of every frame, from 0 to 255."""
    return subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v", "-vf",
                           "scale=1:1:flags=area,format=gray", "-f", "rawvideo", "-"],
                          capture_output=True, check=True).stdout


@pytest.mark.parametrize("fmt", ["mp4", "mkv", "webm"])
def test_video_clip_is_exact(video, fmt):
    path = convert(video, fmt, Tweak(), Clip(1.3, 2.3))
    shown = frames(path)
    assert len(shown) == pytest.approx(20, abs=1)
    assert min(shown) > 200   # only the white part, although it has no keyframe
    seconds, hertz = measure(path)
    assert seconds == pytest.approx(1, abs=0.05) and hertz == pytest.approx(880, abs=3)


@pytest.mark.parametrize("clip,tweak,seconds,hertz", [
    (Clip(1.3), Tweak(), 1.7, 880), (Clip(0, 1.2), Tweak(), 1.2, 440),
    (Clip(1.3, 60), Tweak(), 1.7, 880),                      # the end is after the video's
    (Clip(1.4, 2.9), Tweak(-12, 0, 0.5), 3, 440),            # times are those of the original
])
def test_audio_clip(video, clip, tweak, seconds, hertz):
    actual, actual_hertz = measure(convert(video, "wav", tweak, clip))
    assert actual == pytest.approx(seconds, abs=0.04)
    assert actual_hertz == pytest.approx(hertz, abs=3)


def test_clip_after_the_end(video):
    with pytest.raises(PipelineError) as e:
        convert(video, "mp3", Tweak(), Clip(10, 20))
    assert e.value.code == "clip_outside"
