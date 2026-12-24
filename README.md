# YTPipeline

Download YouTube videos or playlists with yt-dlp, convert them to the format you choose, and upload them to
Google Drive, OneDrive, SSH or a NAS. Start it from any YouTube page with the Custom script button of
[Enhancer for YouTube™](https://www.mrfdev.com/enhancer-for-youtube).

```
Custom script ──opens window──▶ Flask server ──▶ yt-dlp + ffmpeg ──▶ rclone ──▶ destination
                               (options UI + API)
```

## Install the server

You need Python 3.11+, [ffmpeg](https://ffmpeg.org/) and [rclone](https://rclone.org/install/).
Use a venv: updating yt-dlp from the server needs write access to its packages.

```bash
sudo apt install ffmpeg rclone
python3 -m venv venv
venv/bin/pip install -r requirements.txt
cp config.example.toml config.toml
```

### Set up upload destinations

rclone handles the uploads, and account credentials stay on the server. Create a remote with `rclone config`:

| Destination | rclone type | Example `remote` in `config.toml` |
|---|---|---|
| Google Drive | `drive` | `gdrive:` |
| OneDrive | `onedrive` | `onedrive:` |
| SSH | `sftp` | `myssh:/home/me/media` |
| NAS (SMB / WebDAV) | `smb` / `webdav` | `nas:share/media` |
| NAS (mounted on this machine) | not needed | `/mnt/nas/media` |

Then add a matching `[destinations.<id>]` to `config.toml`. Clients can only access what is below the `remote` path.

For a personal Google Drive, sign in with OAuth (the default in `rclone config`). The service account used by earlier
versions has no storage of its own and can usually only upload to shared drives.

### Start

```bash
venv/bin/python app.py
```

The terminal shows the address and the API token. The token is generated on the first start and saved in `.token`.

### "Sign in to confirm you're not a bot"

YouTube sometimes asks for this, often for cloud server IPs. Set `extra_args` under `[ytdlp]` in `config.toml` so that
yt-dlp uses cookies from a signed-in browser:

```toml
extra_args = ["--cookies-from-browser", "firefox"]   # or ["--cookies", "/path/cookies.txt"]
```

Downloading a lot with an account's cookies can get that account restricted, so consider using a secondary one.

## Install the client

1. Open the Enhancer for YouTube™ options and paste [`client/enhancer-script.js`](client/enhancer-script.js) into the
   Custom script field.
2. If the server is on another machine, change `SERVER` at the top of the script.
3. Show the Custom script button in the player controls and allow pop-ups from youtube.com. Do **not** enable
   automatic execution.
4. Click the button on a video page. Enter the API token the first time.

The window opens with the current video filled in. Choose the format, destination, root folder, folder (or create one),
file name, and whether to normalize the file name (always on by default). The format, destination and folders are
remembered.

Enter a start time, an end time or both to keep only that part of a single video, for example `1:05` to `2:30.5`. The
whole video is downloaded first. Clipping a video format re-encodes the clip so that it starts exactly where you asked,
which can take a while on a small server.

Audio formats can also be transposed, fine-tuned in pitch and sped up or slowed down. Pitch and speed are independent:
changing one keeps the other. The change is applied to the original audio, which is then encoded once to your format.
This needs an ffmpeg with the `rubberband` filter (`ffmpeg -filters | grep rubberband`); Debian's has it.

The UI is available in English, Japanese and Traditional Chinese. It follows the browser language, and you can switch
at the top right. To add a language, add a file to `ytpipeline/static/i18n/` and list it in `index.html` and
`LANGUAGES` in `client.js`.

## API

Every request to `/api` needs `Authorization: Bearer <token>`. Errors look like this:

```json
{"error": "No such destination: x", "error_code": "destination_missing", "error_params": {"id": "x"}}
```

`error` is always in English. `error_code` is meant for translation and can be `null`.

| Method and path | Purpose |
|---|---|
| `GET /api/ytdlp` | Check for a yt-dlp update: `installed`, `latest`, `update_available` |
| `POST /api/ytdlp/update` | Update yt-dlp without a restart; returns 409 while it is in use |
| `GET /api/formats` | Available formats: mp3, aac, m4a, opus, flac, wav, mp4, mkv, webm |
| `GET /api/destinations` | Available upload destinations |
| `GET /api/destinations/<id>/folders?path=` | List the folders in a path |
| `POST /api/destinations/<id>/folders` | Create a folder: `{"root": "Music", "folder": "2026/New"}` |
| `GET /api/info?url=&mode=` | Get a video title or the contents of a playlist |
| `POST /api/filename` | Preview a file name: `{"name": "a:b", "normalize": true}`; also takes `start`, `end`, `transpose`, `pitch` and `speed` |
| `POST /api/jobs` | Create a download job |
| `GET /api/jobs`, `GET /api/jobs/<id>` | Get job progress |
| `DELETE /api/jobs/<id>` | Cancel a job |

### `POST /api/jobs`

```bash
curl http://127.0.0.1:8080/api/jobs \
  -H "Authorization: Bearer $(cat .token)" -H 'Content-Type: application/json' \
  -d '{"url": "https://www.youtube.com/watch?v=jNQXAC9IVRw", "format": "mp3",
       "destination": "gdrive", "root": "YTPipeline", "folder": "Music"}'
```

| Field | Required | Description |
|---|---|---|
| `url` | ✓ | YouTube video or playlist URL |
| `format` | ✓ | See `/api/formats` |
| `destination` | ✓ | See `/api/destinations` |
| `mode` | | `video`, `playlist` or `auto` (default; downloads only the video when the URL has both) |
| `root` | | Root folder; defaults to the destination's `default_root` |
| `folder` | | Folder below the root, can be nested; must already exist |
| `filename` | | File name for a single video, without extension; defaults to the YouTube title |
| `filenames` | | File names for a playlist: `{"video ID": "file name"}` |
| `normalize` | | Normalize file names, `true` by default |
| `start` | | Start of the part to keep: seconds (`65`) or a time (`"1:05"`, `"1:02:03.5"`); single videos only |
| `end` | | End of the part to keep, in the same formats; until the end of the video by default |
| `transpose` | | Semitones, whole number from -12 to 12; audio formats only |
| `pitch` | | Cents (1/100 semitone) on top of `transpose`, whole number from -100 to 100; audio formats only |
| `speed` | | From 0.5 to 2, rounded to 2 decimals; 1 by default; audio formats only |

- Normalizing replaces `< > : " / \ | ? *` and control characters, avoids names reserved by Windows and limits the
  length. Chinese, Japanese and Korean characters are kept. When it is off, only characters that would change the path
  are handled (`/` becomes `／`).
- If the destination already has a file with the same name, ` [video ID]` is added to the new name instead of
  overwriting it. Downloading the same video again does overwrite the earlier copy that has its ID in the name.
- `start` and `end` refer to the original video, also when `speed` is changed. The file name gets a suffix such as
  ` [1m5s-2m30.5s]`. An `end` after the end of the video is allowed.
- `transpose` and `pitch` keep the speed, and `speed` keeps the pitch. They apply to every video of a playlist, and the
  file name gets a suffix such as ` [+2st -15ct 1.25x]`.
- When some videos of a playlist fail, the others continue and the job ends as `partial`.
- Jobs are kept in memory only and are lost when the server restarts.

## Security

The server only accepts local connections by default. With `host = "0.0.0.0"` the token is sent over plain HTTP, so
only do this on a network you trust, or put an HTTPS reverse proxy in front.

## Tests

```bash
venv/bin/pip install -r requirements-dev.txt
venv/bin/python -m pytest
```

The API tests need rclone and the editing tests need ffmpeg with `rubberband`; they are skipped without them.
