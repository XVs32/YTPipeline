import pytest

from ytpipeline.edits import Clip, Tweak, parse_time
from ytpipeline.errors import BadRequest
from ytpipeline.names import clean_folder, join_folder, make_stem, normalize_stem, unique_filename
from ytpipeline.urls import parse_url
from ytpipeline.ytdlp import _version_key

V = "dQw4w9WgXcQ"
L = "PLabc_123-x"


@pytest.mark.parametrize("raw,expected", [
    ('AC/DC: "Live" <1080p>?', "AC_DC_ _Live_ _1080p__"),
    ("周杰倫【晴天】官方MV", "周杰倫【晴天】官方MV"),
    ("  trailing dots... ", "trailing dots"),
    ("CON", "_CON"), ("nul.txt", "_nul.txt"), ("Console", "Console"),
    ("???", "___"), ("...", "untitled"), ("", "untitled"),
    ("Ｆｕｌｌ　ｗｉｄｔｈ", "Full width"),
])
def test_normalize(raw, expected):
    assert normalize_stem(raw) == expected


def test_normalize_limits_bytes_on_character_boundary():
    result = normalize_stem("漢" * 300)
    assert set(result) == {"漢"}
    assert len(f"{result} [{V}].webm".encode()) <= 255


def test_raw_name_only_loses_path_separators():
    assert make_stem('a/b: "c"?', normalize=False) == 'a／b: "c"?'
    assert make_stem("..", normalize=False) == "．．"


def test_unique_filename():
    assert unique_filename("Song", "mp3", V, set()) == "Song.mp3"
    assert unique_filename("Song", "mp3", V, {"song.mp3"}) == f"Song [{V}].mp3"


def test_folders():
    assert join_folder("/Music/", "", "a//b ") == "Music/a/b"
    for bad in ("..", "a/../b", "a\\..\\b", "./a", "a\nb"):
        with pytest.raises(BadRequest):
            clean_folder(bad)


@pytest.mark.parametrize("url", [
    f"https://www.youtube.com/watch?v={V}&t=10s", f"https://youtu.be/{V}?si=x",
    f"https://www.youtube.com/shorts/{V}", f"https://music.youtube.com/watch?v={V}&list={L}",
    f"https://www.youtube.com/live/{V}",
])
def test_video_urls(url):
    assert parse_url(url).resolve("auto") == (f"https://www.youtube.com/watch?v={V}", False)


def test_playlist_urls():
    expected = (f"https://www.youtube.com/playlist?list={L}", True)
    assert parse_url(f"https://www.youtube.com/playlist?list={L}").resolve("auto") == expected
    assert parse_url(f"https://www.youtube.com/watch?v={V}&list={L}").resolve("playlist") == expected


@pytest.mark.parametrize("url", [
    "", "file:///etc/passwd", "https://example.com/watch?v=" + V,
    "https://youtube.com.evil.com/watch?v=" + V, "https://www.youtube.com/", "http://[bad",
])
def test_rejected_urls(url):
    with pytest.raises(BadRequest):
        parse_url(url)


def test_version_comparison_ignores_zero_padding():
    assert _version_key("2026.02.04") == _version_key("2026.2.4")
    assert _version_key("2026.10.1") > _version_key("2026.9.30")


def test_tweak_suffix():
    assert not Tweak() and Tweak().suffix == "" and not Tweak(speed=1.001)
    assert Tweak(2, -15, 1.25).suffix == " [+2st -15ct 1.25x]"
    assert Tweak(-3).suffix == " [-3st]"


def test_tweak_suffix_survives_a_long_name():
    suffix = Tweak(-12, -100, 1.25).suffix
    stem = make_stem("漢" * 300, True, suffix)
    assert stem.endswith("漢" + suffix)
    assert len(f"{stem} [{V}].opus".encode()) <= 255


@pytest.mark.parametrize("values", [
    {"transpose": 13}, {"transpose": -13}, {"pitch": 101}, {"speed": 0.4}, {"speed": 2.1},
    {"speed": float("nan")},
])
def test_tweak_limits(values):
    with pytest.raises(BadRequest):
        Tweak(**values)


@pytest.mark.parametrize("value,seconds", [
    ("1:23", 83), ("1:02:03.5", 3723.5), ("83", 83), (83.25, 83.25), ("90:00", 5400), (0, 0),
    (" 1：05 ", 65), ("", None), (None, None),
])
def test_times(value, seconds):
    assert parse_time(value) == seconds


@pytest.mark.parametrize("value", [
    "abc", "-1", -1, "1:2:3:4", "1:", "1:-2", True, float("nan"), float("inf"), 10**400, "9" * 400,
])
def test_rejected_times(value):
    with pytest.raises(BadRequest) as e:
        parse_time(value)
    assert e.value.code == "bad_time"


def test_clip():
    assert not Clip() and Clip().suffix == "" and Clip().input_args == []
    assert Clip(65, 150.5).suffix == " [1m5s-2m30.5s]"
    assert Clip(3600).suffix == " [1h0m0s-end]" and Clip(0, 5).suffix == " [0s-5s]"
    for start, end in ((5, 5), (5, 4), (0, 0)):
        with pytest.raises(BadRequest):
            Clip(start, end)
