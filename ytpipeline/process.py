"""Subprocess helper with cancellation and timeout."""

import os
import signal
import subprocess
import threading
from collections.abc import Callable

from .errors import Cancelled, PipelineError


class CancelToken:
    """Cancels a job and whichever subprocess it is running right now."""

    def __init__(self):
        self._lock = threading.Lock()
        self._proc = None
        self.cancelled = False

    def cancel(self):
        with self._lock:
            self.cancelled = True
            if self._proc:
                _kill(self._proc)

    def check(self):
        if self.cancelled:
            raise Cancelled

    def attach(self, proc):
        with self._lock:
            self._proc = proc
            if self.cancelled:
                _kill(proc)

    def detach(self):
        with self._lock:
            self._proc = None


def _kill(proc):
    # The whole group: yt-dlp starts ffmpeg and deno.
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def run(cmd: list[str], *, timeout: float | None = None, token: CancelToken | None = None,
        on_line: Callable[[str], None] | None = None) -> tuple[int, str, str]:
    """Run cmd and return (returncode, stdout, stderr)."""
    if token:
        token.check()
    try:
        proc = subprocess.Popen(
            cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace", start_new_session=True,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
    except FileNotFoundError:
        raise PipelineError(
            f"Program not found: {cmd[0]}", "program_missing", name=cmd[0]) from None

    if token:
        token.attach(proc)
    timed_out = threading.Event()

    def expire():
        timed_out.set()
        _kill(proc)

    timer = threading.Timer(timeout, expire) if timeout else None
    err: list[str] = []
    err_reader = threading.Thread(target=lambda: err.extend(proc.stderr), daemon=True)
    err_reader.start()
    if timer:
        timer.start()
    out = []
    try:
        for line in proc.stdout:
            out.append(line)
            if on_line:
                on_line(line.rstrip("\n"))
        proc.wait()
        err_reader.join()
    finally:
        if timer:
            timer.cancel()
        if token:
            token.detach()
        if proc.poll() is None:
            _kill(proc)
            proc.wait()

    if token:
        token.check()
    if timed_out.is_set():
        name = os.path.basename(cmd[0])
        raise PipelineError(f"Timed out: {name}", "timeout", name=name)
    return proc.returncode, "".join(out), "".join(err)
