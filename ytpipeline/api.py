import hmac

from flask import Blueprint, current_app, jsonify, request
from werkzeug.exceptions import HTTPException

from .edits import Clip, Tweak, parse_time
from .errors import BadRequest, PipelineError
from .jobs import Job
from .names import clean_folder, join_folder, make_stem
from .urls import parse_url
from .ytdlp import AUDIO_FORMATS, FORMATS, VIDEO_FORMATS

api = Blueprint("api", __name__, url_prefix="/api")
pages = Blueprint("pages", __name__)


def _ext(name):
    return current_app.extensions[name]


# --- pages ----------------------------------------------------------------

@pages.get("/")
def index():
    return current_app.send_static_file("index.html")


@pages.after_app_request
def security_headers(response):
    response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


# --- helpers --------------------------------------------------------------

@api.before_request
def authenticate():
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    expected = current_app.config["YTP"].token
    if scheme != "Bearer" or not hmac.compare_digest(token.encode(), expected.encode()):
        return jsonify(error="Invalid API token", error_code="bad_token", error_params={}), 401


@api.errorhandler(PipelineError)
def pipeline_error(e):
    return jsonify(e.to_dict()), e.status


@api.errorhandler(HTTPException)
def http_error(e):
    return jsonify(error=e.description, error_code=None, error_params={}), e.code


class Body:
    """Typed access to a JSON request body."""

    def __init__(self):
        self._data = request.get_json()
        if not isinstance(self._data, dict):
            raise BadRequest("The request body must be a JSON object")

    def get(self, key, kind, default=None):
        value = self._data.get(key)
        if value is None:
            return default
        if not isinstance(value, kind):
            raise BadRequest(f"{key} must be of type {kind.__name__}")
        return value

    def number(self, key, kind, default):
        """Like get(), but takes whole numbers for a float and no booleans."""
        value = self._data.get(key)
        if value is None:
            return default
        if isinstance(value, bool) or not isinstance(value, (int, kind)):
            raise BadRequest(f"{key} must be of type {kind.__name__}")
        return value

    def tweak(self):
        return Tweak(self.number("transpose", int, 0), self.number("pitch", int, 0),
                     self.number("speed", float, 1.0))

    def clip(self):
        return Clip(parse_time(self._time("start")) or 0.0, parse_time(self._time("end")))

    def _time(self, key):
        value = self._data.get(key)
        if value is not None and not isinstance(value, (str, int, float)):
            raise BadRequest(f"{key} must be a number of seconds or a time such as 1:23")
        return value

    def require(self, key, kind):
        value = self.get(key, kind)
        if value is None or value == "":
            raise BadRequest(f"{key} is required")
        return value


# --- yt-dlp ---------------------------------------------------------------

@api.get("/ytdlp")
def ytdlp_status():
    return _ext("ytdlp").status()


@api.post("/ytdlp/update")
def ytdlp_update():
    return _ext("ytdlp").update()


# --- options --------------------------------------------------------------

@api.get("/formats")
def formats():
    return {"audio": list(AUDIO_FORMATS), "video": list(VIDEO_FORMATS)}


@api.get("/destinations")
def destinations():
    return {"destinations": [
        {"id": d.id, "label": d.label, "default_root": d.default_root}
        for d in current_app.config["YTP"].destinations.values()
    ]}


@api.get("/destinations/<dest_id>/folders")
def list_folders(dest_id):
    path = clean_folder(request.args.get("path", ""))
    return {"path": path, "folders": _ext("storage").list_folders(dest_id, path)}


@api.post("/destinations/<dest_id>/folders")
def create_folder(dest_id):
    body = Body()
    dest = _ext("storage").destination(dest_id)
    root = body.get("root", str, dest.default_root)
    folder = clean_folder(body.require("folder", str))
    path = join_folder(root, folder)
    _ext("storage").create_folder(dest_id, path)
    return {"path": path}, 201


# --- videos ---------------------------------------------------------------

@api.get("/info")
def info():
    url, is_playlist = parse_url(request.args.get("url", "")).resolve(
        request.args.get("mode", "auto"))
    return {"url": url, "is_playlist": is_playlist, **_ext("ytdlp").info(url, is_playlist)}


@api.post("/filename")
def preview_filename():
    body = Body()
    return {"filename": make_stem(body.require("name", str), body.get("normalize", bool, True),
                                  body.clip().suffix + body.tweak().suffix)}


@api.post("/jobs")
def create_job():
    body = Body()
    url, is_playlist = parse_url(body.require("url", str)).resolve(body.get("mode", str, "auto"))
    fmt = body.require("format", str)
    if fmt not in FORMATS:
        raise BadRequest(f"format must be one of {', '.join(FORMATS)}")
    tweak = body.tweak()
    if tweak and fmt not in AUDIO_FORMATS:
        raise BadRequest("transpose, pitch and speed only work with audio formats")
    clip = body.clip()
    if clip and is_playlist:
        raise BadRequest("start and end only work with a single video")
    dest = _ext("storage").destination(body.require("destination", str))
    filenames = body.get("filenames", dict, {})
    if not all(isinstance(v, str) for v in filenames.values()):
        raise BadRequest("filenames must be {video ID: file name}")
    if is_playlist and body.get("filename", str):
        raise BadRequest("Use filenames to name the videos of a playlist")

    job = _ext("jobs").submit(Job(
        url=url,
        is_playlist=is_playlist,
        format=fmt,
        destination=dest.id,
        folder=join_folder(body.get("root", str, dest.default_root), body.get("folder", str, "")),
        normalize=body.get("normalize", bool, True),
        tweak=tweak,
        clip=clip,
        filename=body.get("filename", str),
        filenames=filenames,
    ))
    return job.to_dict(), 202


@api.get("/jobs")
def list_jobs():
    return {"jobs": [j.to_dict() for j in _ext("jobs").list()]}


@api.get("/jobs/<job_id>")
def get_job(job_id):
    return _ext("jobs").get(job_id).to_dict()


@api.delete("/jobs/<job_id>")
def cancel_job(job_id):
    return _ext("jobs").cancel(job_id).to_dict()
