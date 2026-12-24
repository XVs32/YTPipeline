import shutil
import threading
import time
from pathlib import Path

import pytest

from ytpipeline import create_app
from ytpipeline.config import Config, Destination
from ytpipeline.errors import Busy, PipelineError

V = "dQw4w9WgXcQ"
URL = f"https://www.youtube.com/watch?v={V}"
AUTH = {"Authorization": "Bearer secret"}


class FakeYtDlp:
    """Stands in for the network; writes a small file instead of downloading."""

    entries = [{"id": V, "title": "A/B: 測試"}]
    broken = ()

    def info(self, url, is_playlist, token=None):
        return {"title": "list", "entries": self.entries}

    def download(self, video_id, fmt, directory, token, on_progress):
        if video_id in self.broken:
            raise PipelineError("ERROR: private video")
        path = Path(directory) / f"{video_id}.{fmt}"
        path.write_text(video_id)
        return path, next(e["title"] for e in self.entries if e["id"] == video_id)


@pytest.fixture
def env(tmp_path):
    if not shutil.which("rclone"):
        pytest.skip("rclone not installed")
    base = tmp_path / "nas"
    (base / "Media" / "Music").mkdir(parents=True)
    config = Config(token="secret", work_dir=tmp_path / "work", destinations={
        "nas": Destination("nas", "NAS", str(base), "Media")})
    app = create_app(config)
    fake = app.extensions["jobs"]._ytdlp = FakeYtDlp()
    return app.test_client(), base, fake, app


def submit(client, **body):
    r = client.post("/api/jobs", headers=AUTH,
                    json={"url": URL, "format": "mp3", "destination": "nas", **body})
    assert r.status_code == 202, r.json
    for _ in range(300):
        job = client.get(f"/api/jobs/{r.json['id']}", headers=AUTH).json
        if job["status"] not in ("queued", "running"):
            return job
        time.sleep(0.05)
    raise AssertionError("job did not finish")


def test_token_required(env):
    client = env[0]
    assert client.get("/api/jobs").status_code == 401
    assert client.get("/api/jobs", headers={"Authorization": "Bearer x"}).status_code == 401
    assert client.get("/").status_code == 200


def test_folders(env):
    client, base, *_ = env
    r = client.get("/api/destinations/nas/folders?path=Media", headers=AUTH)
    assert r.json["folders"] == ["Music"]
    r = client.post("/api/destinations/nas/folders", headers=AUTH,
                    json={"root": "Media", "folder": "新 歌/2026"})
    assert r.status_code == 201 and (base / "Media/新 歌/2026").is_dir()
    for url in ("/api/destinations/nas/folders?path=../x",):
        assert client.get(url, headers=AUTH).status_code == 400
    assert client.get("/api/destinations/nas/folders?path=nope", headers=AUTH).status_code == 404
    assert client.get("/api/destinations/nope/folders", headers=AUTH).status_code == 404


def test_default_name_is_normalized_title(env):
    client, base, *_ = env
    job = submit(client, folder="Music")
    assert job["status"] == "done", job
    assert (base / "Media/Music/A_B_ 測試.mp3").read_text() == V


def test_normalize_off_and_custom_name(env):
    client, base, *_ = env
    submit(client, normalize=False)
    assert (base / "Media/A／B: 測試.mp3").exists()
    submit(client, filename="我的:歌", root="Media/Music")
    assert (base / "Media/Music/我的_歌.mp3").exists()


def test_existing_file_is_not_overwritten(env):
    client, base, *_ = env
    (base / "Media/mine.mp3").write_text("original")
    submit(client, filename="Mine")
    assert (base / "Media/mine.mp3").read_text() == "original"
    assert (base / f"Media/Mine [{V}].mp3").exists()


def test_playlist_names_duplicates_and_failures(env):
    client, base, fake, _ = env
    fake.entries = [{"id": i, "title": "same"} for i in ("a", "b", "c", "d")]
    fake.broken = ("d",)
    job = submit(client, url="https://www.youtube.com/playlist?list=PL123", filenames={"c": "custom"})
    assert job["status"] == "partial"
    assert job["items"][3]["error"] == "ERROR: private video"
    assert {p.name for p in (base / "Media").glob("*.mp3")} == {"same.mp3", "same [b].mp3", "custom.mp3"}


def test_missing_folder_fails_before_download(env):
    job = submit(env[0], folder="typo")
    assert job["status"] == "failed" and job["error_code"] == "folder_missing" and job["items"] == []


@pytest.mark.parametrize("change", [
    {"format": "exe"}, {"format": None}, {"url": "https://example.com"}, {"folder": "../.."},
    {"normalize": "yes"}, {"filenames": {"a": 1}}, {"mode": "x"}, {"mode": "playlist"},
    {"transpose": 13}, {"transpose": 1.5}, {"transpose": True}, {"pitch": "5"}, {"speed": 0},
    {"format": "mp4", "transpose": 1}, {"start": "x"}, {"start": [1]}, {"start": 5, "end": 5},
    {"url": "https://www.youtube.com/playlist?list=PL123", "start": 5},
])
def test_bad_requests(env, change):
    body = {"url": URL, "format": "mp3", "destination": "nas", **change}
    r = env[0].post("/api/jobs", headers=AUTH, json=body)
    assert r.status_code == 400 and r.json["error"]


def test_tweak_converts_the_original_audio(env, monkeypatch):
    client, base, *_ = env

    def convert(source, fmt, tweak, clip, token):
        assert source.suffix == ".original-audio"   # not converted by yt-dlp first
        target = source.with_name(f"out.{fmt}")
        target.write_text(f"{tweak.transpose} {tweak.pitch} {tweak.speed}")
        return target

    monkeypatch.setattr("ytpipeline.jobs.convert", convert)
    job = submit(client, filename="song", transpose=2, pitch=-15, speed=1.25)
    assert job["status"] == "done", job
    assert (job["transpose"], job["pitch"], job["speed"]) == (2, -15, 1.25)
    assert (base / "Media/song [+2st -15ct 1.25x].mp3").read_text() == "2 -15 1.25"

    # Neutral values, also as whole numbers, take the normal path.
    submit(client, filename="plain", transpose=0, pitch=0, speed=1)
    assert (base / "Media/plain.mp3").read_text() == V


@pytest.mark.parametrize("fmt,original", [
    ("mp3", ".original-audio"), ("mp4", ".original-video"),
])
def test_clip_cuts_the_original(env, monkeypatch, fmt, original):
    client, base, *_ = env

    def convert(source, fmt, tweak, clip, token):
        assert source.suffix == original and not tweak
        target = source.with_name(f"out.{fmt}")
        target.write_text(f"{clip.start} {clip.end}")
        return target

    monkeypatch.setattr("ytpipeline.jobs.convert", convert)
    job = submit(client, format=fmt, filename="song", start="1:05", end=150.5)
    assert job["status"] == "done", job
    assert (job["start"], job["end"]) == (65, 150.5)
    assert (base / f"Media/song [1m5s-2m30.5s].{fmt}").read_text() == "65.0 150.5"

    # What the UI sends when the fields are empty.
    submit(client, format=fmt, filename="plain", start="", end="")
    assert (base / f"Media/plain.{fmt}").read_text() == V


def test_filename_preview_includes_the_edits(env):
    r = env[0].post("/api/filename", headers=AUTH, json={"name": "a:b", "transpose": -1, "end": "0:09"})
    assert r.json == {"filename": "a_b [0s-9s] [-1st]"}


def test_cancel_kills_process(env, monkeypatch):
    client, _, fake, _ = env
    from ytpipeline.process import run
    started = threading.Event()

    def slow(video_id, fmt, directory, token, on_progress):
        started.set()
        run(["sleep", "60"], token=token)

    monkeypatch.setattr(fake, "download", slow)
    job_id = client.post("/api/jobs", headers=AUTH, json={
        "url": URL, "format": "mp3", "destination": "nas"}).json["id"]
    assert started.wait(10)
    client.delete(f"/api/jobs/{job_id}", headers=AUTH)
    for _ in range(100):
        job = client.get(f"/api/jobs/{job_id}", headers=AUTH).json
        if job["status"] == "cancelled":
            break
        time.sleep(0.05)
    assert job["status"] == "cancelled" and job["items"][0]["status"] == "cancelled"


def test_update_refused_while_in_use(env):
    ytdlp = env[3].extensions["ytdlp"]
    with ytdlp._in_use(), pytest.raises(Busy):
        ytdlp.update()
