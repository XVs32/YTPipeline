"""Background download jobs. State is kept in memory only."""

import logging
import queue
import tempfile
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .edits import Clip, Tweak, convert
from .errors import Cancelled, NotFound, PipelineError
from .names import make_stem, unique_filename
from .process import CancelToken
from .storage import Storage
from .ytdlp import AUDIO_FORMATS, ORIGINAL_AUDIO, ORIGINAL_VIDEO, YtDlp

log = logging.getLogger(__name__)

MAX_FINISHED_JOBS = 100
ACTIVE = ("queued", "running")


class HasError:
    def set_error(self, e: PipelineError) -> None:
        for key, value in e.to_dict().items():
            setattr(self, key, value)


@dataclass
class Item(HasError):
    id: str
    title: str
    status: str = "queued"  # queued, downloading, converting, uploading, done, failed, cancelled
    progress: str = ""
    filename: str | None = None
    error: str | None = None
    error_code: str | None = None
    error_params: dict = field(default_factory=dict)


@dataclass
class Job(HasError):
    url: str
    is_playlist: bool
    format: str
    destination: str
    folder: str
    normalize: bool = True
    tweak: Tweak = Tweak()                                    # audio formats only
    clip: Clip = Clip()                                       # single video only
    filename: str | None = None                               # single video
    filenames: dict[str, str] = field(default_factory=dict)   # playlist: video id -> name
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    created_at: float = field(default_factory=time.time)
    status: str = "queued"  # queued, running, done, partial, failed, cancelled
    title: str = ""
    error: str | None = None
    error_code: str | None = None
    error_params: dict = field(default_factory=dict)
    items: list[Item] = field(default_factory=list)
    token: CancelToken = field(default_factory=CancelToken, repr=False)

    def to_dict(self) -> dict:
        data = {k: v for k, v in vars(self).items() if k not in ("token", "items", "tweak", "clip")}
        data.update(asdict(self.tweak) | asdict(self.clip))
        data["items"] = [dict(vars(i)) for i in self.items]
        return data


class JobManager:
    def __init__(self, ytdlp: YtDlp, storage: Storage, workers: int, work_dir: Path):
        self._ytdlp = ytdlp
        self._storage = storage
        # Not the system default: /tmp is often a small RAM disk.
        self._work_dir = work_dir
        work_dir.mkdir(parents=True, exist_ok=True)
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()
        self._queue: queue.Queue[Job] = queue.Queue()
        self._threads = [threading.Thread(target=self._work, daemon=True) for _ in range(workers)]
        for t in self._threads:
            t.start()

    def submit(self, job: Job) -> Job:
        with self._lock:
            finished = [j.id for j in self._jobs.values() if j.status not in ACTIVE]
            for job_id in finished[:max(0, len(finished) - MAX_FINISHED_JOBS + 1)]:
                del self._jobs[job_id]
            self._jobs[job.id] = job
        self._queue.put(job)
        return job

    def list(self) -> list[Job]:
        with self._lock:
            return list(reversed(self._jobs.values()))

    def get(self, job_id: str) -> Job:
        with self._lock:
            if job_id in self._jobs:
                return self._jobs[job_id]
        raise NotFound("No such job", "job_missing")

    def cancel(self, job_id: str) -> Job:
        job = self.get(job_id)
        job.token.cancel()
        return job

    def shutdown(self) -> None:
        """Stop running subprocesses and let workers delete their temp files."""
        for job in self.list():
            job.token.cancel()
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and any(j.status in ACTIVE for j in self.list()):
            time.sleep(0.05)

    def _work(self):
        while True:
            job = self._queue.get()
            try:
                job.token.check()
                job.status = "running"
                self._run(job)
            except Cancelled:
                for item in job.items:
                    if item.status not in ("done", "failed"):
                        item.status = "cancelled"
                job.status = "cancelled"
            except PipelineError as e:
                job.set_error(e)
                job.status = "failed"
            except Exception as e:
                log.exception("job %s failed", job.id)
                job.set_error(PipelineError(f"Internal error: {e}", "internal", detail=str(e)))
                job.status = "failed"

    def _run(self, job: Job):
        # Listing first also reports a missing folder before anything is downloaded.
        taken = {n.casefold() for n in
                 self._storage.list_files(job.destination, job.folder, job.token)}
        info = self._ytdlp.info(job.url, job.is_playlist, job.token)
        job.title = info["title"]
        job.items = [Item(e["id"], e["title"]) for e in info["entries"]]
        if not job.items:
            raise PipelineError("No videos to download", "no_videos")

        for item in job.items:
            try:
                self._process(job, item, taken)
                item.status = "done"
            except PipelineError as e:
                item.status = "failed"
                item.set_error(e)

        done = sum(i.status == "done" for i in job.items)
        job.status = "done" if done == len(job.items) else "partial" if done else "failed"

    def _process(self, job: Job, item: Item, taken: set[str]):
        edited = bool(job.tweak or job.clip)
        original = ORIGINAL_AUDIO if job.format in AUDIO_FORMATS else ORIGINAL_VIDEO
        with tempfile.TemporaryDirectory(prefix="job-", dir=self._work_dir) as tmp:
            item.status = "downloading"
            path, title = self._ytdlp.download(
                item.id, original if edited else job.format, tmp, job.token,
                lambda p: setattr(item, "progress", p))
            item.title = title
            if edited:
                item.status = "converting"
                path = convert(path, job.format, job.tweak, job.clip, job.token)
            wanted = job.filenames.get(item.id) if job.is_playlist else job.filename
            stem = make_stem(wanted or title, job.normalize,
                             job.clip.suffix + job.tweak.suffix)
            item.filename = unique_filename(stem, path.suffix[1:], item.id, taken)
            item.status = "uploading"
            self._storage.upload(str(path), job.destination, job.folder, item.filename, job.token)
            taken.add(item.filename.casefold())
