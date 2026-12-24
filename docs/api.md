# API reference

The web window uses this API, and your own scripts can too. The base address is normally `http://127.0.0.1:8080`.

- [Quick example](#quick-example)
- [Authentication and errors](#authentication-and-errors)
- [Endpoints](#endpoints)
- [Create a job](#create-a-job)
- [The job object](#the-job-object)

## Quick example

Run this in the project folder. It downloads a video as mp3 and returns the new [job](#the-job-object):

```bash
curl http://127.0.0.1:8080/api/jobs \
  -H "Authorization: Bearer $(cat .token)" -H 'Content-Type: application/json' \
  -d '{"url": "https://www.youtube.com/watch?v=jNQXAC9IVRw", "format": "mp3",
       "destination": "gdrive", "root": "YTPipeline", "folder": "Music"}'
```

Then check its progress with the returned `id`:

```bash
curl http://127.0.0.1:8080/api/jobs/<id> -H "Authorization: Bearer $(cat .token)"
```

## Authentication and errors

Every request needs the header `Authorization: Bearer <token>`. Request bodies are JSON.

Errors look like this:

```json
{"error": "No such destination: x", "error_code": "destination_missing", "error_params": {"id": "x"}}
```

`error` is always in English. `error_code` is meant for translation and can be `null`.

| Status | Meaning |
|---|---|
| 400 | Something in the request is wrong |
| 401 | The token is missing or wrong |
| 404 | No such job, destination or folder |
| 409 | yt-dlp is in use and cannot be updated now |
| 502 | yt-dlp, ffmpeg or rclone failed |

Errors during a download do not appear here but in the [job](#the-job-object).

## Endpoints

| Method and path | Purpose | Returns |
|---|---|---|
| `GET /api/formats` | List formats | `{"audio": [...], "video": [...]}` |
| `GET /api/destinations` | List destinations | `{"destinations": [{"id", "label", "default_root"}]}` |
| `GET /api/destinations/<id>/folders?path=` | List the folders in a path | `{"path", "folders": [...]}` |
| `POST /api/destinations/<id>/folders` | Create a folder | `{"path"}`, status 201 |
| `GET /api/info?url=&mode=` | Look up a video or playlist | `{"url", "is_playlist", "title", "entries": [{"id", "title"}]}` |
| `POST /api/filename` | Preview a file name | `{"filename"}`, without extension |
| `POST /api/jobs` | [Create a job](#create-a-job) | The job, status 202 |
| `GET /api/jobs` | List jobs, newest first | `{"jobs": [...]}` |
| `GET /api/jobs/<id>` | Get one job | The job |
| `DELETE /api/jobs/<id>` | Cancel a job | The job |
| `GET /api/ytdlp` | Check for a yt-dlp update | `{"installed", "latest", "update_available"}` |
| `POST /api/ytdlp/update` | Update yt-dlp, without a restart | `{"previous", "installed", "updated"}` |

Request bodies:

- **Create a folder:** `{"root": "Music", "folder": "2026/New"}`. `root` defaults to the destination's `default_root`.
- **Preview a file name:** `{"name": "a:b"}`, and optionally `normalize`, `start`, `end`, `transpose`, `pitch` and `speed`
  as in a job.

## Create a job

`POST /api/jobs` takes these fields. The first three are required.

| Field | Default | Description |
|---|---|---|
| `url` | **required** | YouTube video or playlist URL |
| `format` | **required** | `mp3`, `aac`, `m4a`, `opus`, `flac`, `wav`, `mp4`, `mkv` or `webm` |
| `destination` | **required** | A destination `id` |
| `mode` | `"auto"` | `"video"`, `"playlist"` or `"auto"`, which takes only the video if the URL has both |
| `root` | the destination's `default_root` | Root folder |
| `folder` | none | Folder below the root, such as `"Music/2026"`; must already exist |
| `filename` | the video title | File name for a single video, without extension |
| `filenames` | the video titles | File names for a playlist: `{"<video ID>": "<file name>"}` |
| `normalize` | `true` | Replace characters that file systems do not allow |
| `start` | the beginning | Start of the part to keep: seconds (`65`) or a time (`"1:05"`, `"1:02:03.5"`) |
| `end` | the end of the video | End of the part to keep, in the same formats |
| `transpose` | `0` | Semitones, whole number from -12 to 12 |
| `pitch` | `0` | Cents, whole number from -100 to 100, added to `transpose` |
| `speed` | `1` | From 0.5 to 2, rounded to 2 decimals |

- `start` and `end` only work with a single video. They refer to the original video, also when `speed` is changed. An
  `end` after the end of the video is allowed.
- `transpose`, `pitch` and `speed` only work with audio formats. In a playlist they apply to every video.
- Edited files get a suffix such as ` [1m5s-2m30.5s] [+2st -15ct 1.25x]`.
- If the name is taken, ` [<video ID>]` is added. If that name exists too, it is an earlier copy of the same video and is
  replaced.
- Normalizing replaces `< > : " / \ | ? *` and control characters, avoids names reserved by Windows and limits the length.
  When it is off, only characters that would change the path are handled (`/` becomes `／`).

## The job object

It contains the request's settings, with `start` and `end` in seconds, plus:

| Field | Description |
|---|---|
| `id` | Used in `/api/jobs/<id>` |
| `status` | `queued`, `running`, `done`, `partial`, `failed` or `cancelled` |
| `is_playlist` | Whether the job downloads a playlist |
| `title` | Title of the video or playlist |
| `created_at` | Unix time in seconds |
| `error`, `error_code`, `error_params` | Why the whole job failed, or `null` and `{}` |
| `items` | One entry per video |

Each item has `id`, `title`, `progress` (download progress as text, such as `"42.0%"`), `filename` (once known), the same
three error fields, and `status`: `queued`, `downloading`, `converting` (only for edited files), `uploading`, `done`,
`failed` or `cancelled`.

- `partial` means that some videos of a playlist failed and the others were saved.
- Jobs are kept in memory only. They are lost when the server restarts, and only about the last 100 finished ones are
  kept.
