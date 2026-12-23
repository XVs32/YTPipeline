"""Turn user supplied YouTube links into canonical ones."""

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

from .errors import BadRequest

_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com",
          "youtube-nocookie.com", "www.youtube-nocookie.com"}
_VIDEO_ID = re.compile(r"[\w-]{11}", re.ASCII)
_LIST_ID = re.compile(r"[\w-]{2,64}", re.ASCII)


@dataclass(frozen=True)
class Target:
    video_id: str | None
    playlist_id: str | None

    def resolve(self, mode: str) -> tuple[str, bool]:
        """Return (url, is_playlist). mode is auto, video or playlist."""
        if mode not in ("auto", "video", "playlist"):
            raise BadRequest("mode 必須是 auto、video 或 playlist")
        if mode == "auto":
            mode = "video" if self.video_id else "playlist"
        if mode == "video":
            if not self.video_id:
                raise BadRequest("網址中沒有影片 ID")
            return f"https://www.youtube.com/watch?v={self.video_id}", False
        if not self.playlist_id:
            raise BadRequest("網址中沒有播放列表 ID")
        if self.playlist_id.startswith("RD") and self.video_id:
            # Mixes only exist relative to a video.
            return (f"https://www.youtube.com/watch?v={self.video_id}"
                    f"&list={self.playlist_id}"), True
        return f"https://www.youtube.com/playlist?list={self.playlist_id}", True


def parse_url(url: str) -> Target:
    try:
        parts = urlsplit(url.strip())
        host = (parts.hostname or "").lower()
    except ValueError:
        raise BadRequest("網址格式錯誤") from None
    if parts.scheme not in ("http", "https"):
        raise BadRequest("網址必須以 http(s):// 開頭")

    query = parse_qs(parts.query)
    segments = [s for s in parts.path.split("/") if s]
    if host == "youtu.be":
        video = segments[0] if segments else ""
    elif host in _HOSTS:
        if len(segments) == 2 and segments[0] in ("shorts", "live", "embed", "v"):
            video = segments[1]
        else:
            video = query.get("v", [""])[0]
    else:
        raise BadRequest("只接受 YouTube 網址")

    playlist = query.get("list", [""])[0]
    target = Target(
        video if _VIDEO_ID.fullmatch(video) else None,
        playlist if _LIST_ID.fullmatch(playlist) else None,
    )
    if not target.video_id and not target.playlist_id:
        raise BadRequest("網址中找不到影片或播放列表")
    return target
