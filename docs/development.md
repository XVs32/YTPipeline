# Developer manual

How YTPipeline works and how to change it. [AGENTS.md](../AGENTS.md) has the full list of rules that the code must
follow; read it before your first change, also if you are not a coding agent.

## Get started

You need Python 3.11+, ffmpeg with the `rubberband` filter, and rclone.

```bash
python3 -m venv venv
venv/bin/pip install -r requirements-dev.txt
venv/bin/python -m pytest
```

To run the server, create a `config.toml` as in the [README](../README.md#set-it-up). For trying things out, a
destination can simply be a local folder:

```toml
[destinations.test]
label = "Test"
remote = "/home/me/ytp-test"
```

`YTPIPELINE_CONFIG=/path/config.toml` uses another configuration file.

## How it works

```
Custom script ──opens window──▶ Flask server ──▶ yt-dlp ──▶ ffmpeg ──▶ rclone ──▶ destination
                                (web UI + API)
```

1. The script in the Enhancer for YouTube™ extension only opens a window and passes the video's URL in the address. The
   window is served by the server, not drawn on the YouTube page, so YouTube's restrictions do not apply and
   the token never reaches youtube.com.
2. The web UI is plain JavaScript that calls the [API](api.md).
3. `POST /api/jobs` checks the request and puts a job in a queue in memory.
4. A worker thread checks the destination folder, then looks up the videos and handles them one at a time:
   1. **Download:** without edits, yt-dlp also converts to the chosen format.
   2. **Convert:** for a clip or a changed pitch or speed, yt-dlp fetches the original streams instead. One ffmpeg pass
      then edits and encodes them, so that quality is lost only once.
   3. **Upload:** rclone copies the file to the destination. The temporary files are deleted.

There is no database and no build step. yt-dlp, ffmpeg and rclone all run as separate programs, so a job can be
cancelled by stopping them, and yt-dlp can be updated without a restart.

## Where things are

| Path | What it does |
|---|---|
| `app.py` | Starts and stops the server |
| `ytpipeline/api.py` | API routes, token check, request validation |
| `ytpipeline/jobs.py` | Job queue, workers and the steps above |
| `ytpipeline/ytdlp.py` | Everything about yt-dlp, including formats and updates |
| `ytpipeline/edits.py` | Clips, pitch and speed |
| `ytpipeline/storage.py` | Everything about rclone |
| `ytpipeline/process.py` | Runs programs, with timeout and cancellation |
| `ytpipeline/names.py`, `urls.py` | Make file names, folders and URLs safe |
| `ytpipeline/config.py` | Reads `config.toml` |
| `ytpipeline/static/` | Web UI; translations are in `i18n/` |
| `client/enhancer-script.js` | The script for the extension |
| `tests/` | See below |

## Tests

| File | Covers | Skipped without |
|---|---|---|
| `test_units.py` | Names, URLs, times and limits | |
| `test_i18n.py` | Translations are complete and match the UI | |
| `test_api.py` | API, jobs and uploads to a temporary folder, with a fake yt-dlp | rclone |
| `test_edits.py` | Real ffmpeg on generated sound and video | ffmpeg with `rubberband` |

Check the summary for skipped tests: they mean that part was not tested. Real YouTube downloads and the web UI have no
automatic tests, so try those by hand.

## Common changes

**Add a language**
1. Copy `ytpipeline/static/i18n/en.json` to `<language>.json` and translate it. Keep the keys and `{placeholders}`.
2. Add it to the menu in `index.html` and to `LANGUAGES` in `client.js`. If the browser's language tag is not the file
   name, also change `detectLanguage`.
3. Add it to the set in `tests/test_i18n.py`, and its pop-up message to `client/enhancer-script.js`.

**Add a format**
1. Add it to `AUDIO_FORMATS` or `VIDEO_FORMATS` in `ytdlp.py`, and its encoder to `edits.py`.
2. Update the lists in the [user guide](user-guide.md#format) and the [API reference](api.md#create-a-job).

**Add a setting**
1. Add it to `Config` and `load_config` in `config.py`, and to `config.example.toml`.
2. Describe it in the [user guide](user-guide.md#settings).

**Change the API**
1. Change `api.py`, and `client.js` if the web UI uses it.
2. Add a test to `test_api.py` and update the [API reference](api.md).

**Add an error message**
1. Raise `PipelineError` or a subclass with an English message and a code.
2. Add `error.<code>` to every file in `ytpipeline/static/i18n/`.
