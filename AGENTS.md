# AGENTS.md

Guidance for coding agents. See `docs/user-guide.md` for setup and configuration, and `docs/api.md`
for the API.

## What this is

A small Flask server that downloads YouTube videos with yt-dlp, converts them with ffmpeg and uploads them with
rclone. A script in the Enhancer for YouTube™ extension opens the web UI, which the server hosts itself. Plain
JavaScript, no build step, no database.

## Commands

```bash
python3 -m venv venv                                  # Python 3.11+ (tomllib)
venv/bin/pip install -r requirements-dev.txt
venv/bin/python -m pytest                             # all tests
venv/bin/python -m pytest tests/test_units.py -k urls # some tests
venv/bin/python app.py                                # needs config.toml, see README
```

- Tests in `tests/test_api.py` are **skipped without rclone**. Check the summary: a green run with skips has not
  tested the API, jobs or uploads. Say so when reporting results.
- `tests/test_edits.py` is skipped without an ffmpeg that has the `rubberband` filter. The other tests need no ffmpeg.
- Tests need no network: `FakeYtDlp` replaces yt-dlp, and rclone writes to a temporary local folder.
  Real downloads and yt-dlp's conversion (`format_args`, `_to_adts`) are therefore not covered.
- There is no linter, formatter, CI or JavaScript test runner. Check UI changes in a browser.

## Layout

| Path | Responsibility |
|---|---|
| `app.py` | Entry point: load config, serve with waitress, clean up jobs on exit |
| `ytpipeline/__init__.py` | `create_app(config)`; services are stored in `app.extensions` |
| `ytpipeline/api.py` | Routes, token check, body validation (`Body`), error responses |
| `ytpipeline/jobs.py` | In-memory job queue and worker threads; the download → upload flow |
| `ytpipeline/ytdlp.py` | yt-dlp arguments, formats, version check and update |
| `ytpipeline/edits.py` | Start and end time (`Clip`), transpose, pitch and speed (`Tweak`), and the ffmpeg pass that applies them |
| `ytpipeline/storage.py` | All rclone calls |
| `ytpipeline/process.py` | `run()`: subprocesses with timeout and cancellation |
| `ytpipeline/names.py` | File name normalization and folder path checks |
| `ytpipeline/urls.py` | Parse YouTube URLs and rebuild them in canonical form |
| `ytpipeline/config.py` | `config.toml` → frozen dataclasses; creates `.token` |
| `ytpipeline/static/` | Web UI and translations (`i18n/*.json`) |
| `client/enhancer-script.js` | Script users paste into the extension; only opens the UI window |
| `README.md` | Short manual for users. Keep it short: details go in `docs/user-guide.md` |
| `docs/` | User guide, API reference, developer manual and screenshots |

## Rules that are easy to break

**Subprocesses**
- Start them with `process.run()` and a list of arguments, never a shell. Inside a job, pass `job.token`, or
  cancelling and shutting down will not stop them.
- Run yt-dlp as a subprocess (`sys.executable -m yt_dlp`), do not import it: updates must work without a restart.
- Go through `YtDlp._run()`, which holds `_in_use()` so that an update cannot replace yt-dlp mid-download.
- Keep `--` before URLs in yt-dlp arguments.

**Untrusted input**
- URLs go through `parse_url(...).resolve(mode)`. Never pass a client's URL to yt-dlp.
- Folders go through `clean_folder` / `join_folder`, file names through `make_stem`. Clients must not get outside
  the destination's `remote`.
- Everything under `/api` needs the token. Put API routes on the `api` blueprint, not `pages`.
- The CSP is `default-src 'self'`: no inline scripts or styles, no CDNs. In `client.js`, insert text with
  `textContent`, not `innerHTML`.

**Behavior to preserve**
- Never overwrite an unrelated file at the destination (`unique_filename`).
- One failed video does not stop a playlist; the job ends as `partial`.
- Changing the pitch keeps the speed and the other way round. Edits run on the original download, encoded only once.
- Clips start and end exactly where asked. Do not use `-c copy` for them: it can only start at a keyframe.
- Normalizing keeps Chinese, Japanese and Korean characters.

**Errors and translations**
- Raise `PipelineError` or a subclass for anything the client should see. The message is English; add a `code` when
  the UI should translate it, and pass the placeholder values as keyword arguments.
- For each code, add `error.<code>` to **every** file in `static/i18n/`. Keys and `{placeholders}` must match across
  languages.
- `tests/test_i18n.py` finds codes and keys with regular expressions. Write codes as literals right after a single
  double-quoted message, and UI keys as literals in `t('key')` / `setText(el, 'key')`, or they go unchecked.
- UI text belongs in `data-i18n` attributes or `t()` / `setText()`, not hard-coded.

## Changes that touch several files

- **Format:** `AUDIO_FORMATS` or `VIDEO_FORMATS` in `ytdlp.py`, its encoder in `edits.py`,
  `docs/user-guide.md` and `docs/api.md`. The UI reads formats from the API.
- **Language:** a new `static/i18n/<lang>.json`, the `<select>` in `index.html`, `LANGUAGES` in `client.js`
  (and `detectLanguage` if the browser tag differs), the set in `tests/test_i18n.py`, and the messages in
  `client/enhancer-script.js`.
- **Config option:** `Config` and `load_config` in `config.py`, `config.example.toml`, and `docs/user-guide.md`.
- **UI option:** `docs/user-guide.md`, and the table in the README. Tell the user if a screenshot is out of date.
- **API:** `docs/api.md`, and `client.js` if the UI uses it.

## Conventions

- Write code, comments and docs in English. Comments explain why, not what.
- Match the surrounding style: 4 spaces, lines up to about 100 characters in Python, small modules, few dependencies.
- Add tests for behavior changes: pure functions in `test_units.py`, anything through HTTP in `test_api.py`.
- Never commit `config.toml`, `.token` or `tmp/`; they are ignored by git. Do not print the token or rclone credentials.
