import os
import secrets
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Destination:
    id: str
    label: str
    remote: str
    default_root: str = ""


@dataclass(frozen=True)
class Config:
    token: str
    destinations: dict[str, Destination]
    work_dir: Path
    host: str = "127.0.0.1"
    port: int = 8080
    workers: int = 2
    max_playlist_items: int = 200
    auto_update_hours: float = 0
    ytdlp_extra_args: list[str] = field(default_factory=list)
    rclone_binary: str = "rclone"
    rclone_config: str | None = None


def _load_token(path: Path) -> str:
    if path.exists() and (token := path.read_text().strip()):
        return token
    token = secrets.token_urlsafe(24)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(token + "\n")
    return token


def load_config(path: str | os.PathLike | None = None) -> Config:
    path = Path(path or os.environ.get("YTPIPELINE_CONFIG") or BASE_DIR / "config.toml")
    try:
        with path.open("rb") as f:
            raw = tomllib.load(f)
    except FileNotFoundError:
        raise ConfigError(f"{path} not found; copy config.example.toml first") from None
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path}: {e}") from None

    destinations = {}
    for dest_id, d in raw.get("destinations", {}).items():
        remote = d.get("remote", "")
        # A bare relative path would silently resolve against the server's cwd.
        if ":" not in remote and not remote.startswith("/"):
            raise ConfigError(
                f"destinations.{dest_id}.remote must be 'remote:path' or an absolute path")
        destinations[dest_id] = Destination(
            dest_id, d.get("label", dest_id), remote, d.get("default_root", "")
        )
    if not destinations:
        raise ConfigError("At least one [destinations.<id>] is required")

    server = raw.get("server", {})
    ytdlp = raw.get("ytdlp", {})
    rclone = raw.get("rclone", {})
    return Config(
        token=server.get("token") or _load_token(path.parent / ".token"),
        destinations=destinations,
        work_dir=Path(server.get("work_dir") or BASE_DIR / "tmp").expanduser().resolve(),
        host=server.get("host", "127.0.0.1"),
        port=server.get("port", 8080),
        workers=max(1, server.get("workers", 2)),
        max_playlist_items=max(1, server.get("max_playlist_items", 200)),
        auto_update_hours=ytdlp.get("auto_update_hours", 24),
        ytdlp_extra_args=ytdlp.get("extra_args", []),
        rclone_binary=rclone.get("binary", "rclone"),
        rclone_config=rclone.get("config"),
    )
