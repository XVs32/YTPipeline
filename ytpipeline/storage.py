"""Uploads through rclone, which covers Drive, OneDrive, SFTP, SMB, WebDAV and local paths."""

import json

from .config import Config, Destination
from .errors import NotFound, PipelineError
from .names import clean_folder
from .process import CancelToken, run

_DIR_NOT_FOUND = 3  # documented rclone exit code


class Storage:
    def __init__(self, config: Config):
        self._config = config

    def destination(self, dest_id: str) -> Destination:
        try:
            return self._config.destinations[dest_id]
        except KeyError:
            raise NotFound(
                f"No such destination: {dest_id}", "destination_missing", id=dest_id) from None

    def list_folders(self, dest_id: str, path: str = "") -> list[str]:
        entries = self._list(dest_id, path, "--dirs-only")
        return sorted((e["Name"] for e in entries), key=str.casefold)

    def list_files(self, dest_id: str, path: str, token: CancelToken | None = None) -> list[str]:
        return [e["Name"] for e in self._list(dest_id, path, "--files-only", token=token)]

    def create_folder(self, dest_id: str, path: str) -> None:
        self._rclone("mkdir", self._remote(dest_id, path), timeout=60)

    def upload(self, local: str, dest_id: str, folder: str, filename: str,
               token: CancelToken | None = None) -> None:
        target = self._remote(dest_id, folder)
        if not target.endswith((":", "/")):
            target += "/"
        self._rclone("copyto", local, target + filename, token=token)

    def _list(self, dest_id, path, kind, token=None):
        return json.loads(self._rclone(
            "lsjson", kind, "--no-modtime", "--no-mimetype",
            self._remote(dest_id, path), timeout=60, token=token))

    def _remote(self, dest_id: str, path: str) -> str:
        base = self.destination(dest_id).remote
        path = clean_folder(path)
        if not path:
            return base
        return base + path if base.endswith((":", "/")) else f"{base}/{path}"

    def _rclone(self, *args, timeout=None, token=None) -> str:
        cmd = [self._config.rclone_binary, "--ask-password=false", "--retries", "3"]
        if self._config.rclone_config:
            cmd += ["--config", self._config.rclone_config]
        code, out, err = run([*cmd, *args], timeout=timeout, token=token)
        if code == _DIR_NOT_FOUND:
            raise NotFound("The destination folder does not exist", "folder_missing")
        if code:
            lines = err.strip().splitlines()
            raise PipelineError(f"rclone: {lines[-1] if lines else f'exit code {code}'}")
        return out
