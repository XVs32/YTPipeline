# User guide

The [README](../README.md) covers the quick setup and everyday use. This guide has the details.

- [Download options](#download-options)
- [Playlists](#playlists)
- [Upload destinations](#upload-destinations)
- [Settings](#settings)
- [Use it from another device](#use-it-from-another-device)
- [Update yt-dlp](#update-yt-dlp)
- [Troubleshooting](#troubleshooting)

## Download options

The window remembers your format, destination and folders. You can also open it without the extension: go to the
server's address (normally <http://127.0.0.1:8080>) and paste a YouTube link. The menu at the top right changes the
language: English, Japanese or Traditional Chinese.
Hold the mouse over a time, pitch or speed field to see what it accepts.

### Format

- **Audio:** mp3, aac, m4a, opus, flac, wav
- **Video:** mp4, mkv, webm

If you are not sure, use mp3 for music and mp4 for video. YouTube's audio is already compressed, so flac and wav make
bigger files, not better sound.

### Start and end time

Keeps only part of a video. Write times as `1:05`, `1:02:03.5` or seconds (`65`). Fill in only one of them to cut only
the beginning or only the end.

- The whole video is downloaded first and then cut.
- Cutting a **video** format takes extra time, because the clip is encoded again to start exactly where you asked. On a
  small server, webm is much slower than mp4.

### Transpose, fine pitch and speed

For audio formats only.

| Option | Range | Example |
|---|---|---|
| Transpose | -12 to 12 semitones | `-2` lowers the key by two semitones |
| Fine pitch | -100 to 100 cents (100 cents = 1 semitone) | `-15` lowers the pitch very slightly |
| Speed | 0.5 to 2 | `0.75` plays at three quarters of the speed |

Changing the pitch does not change the speed, and changing the speed does not change the pitch. Start and end times
always mean the times in the original video.

### Folders

Files are saved in **Folder**, inside **Root folder**. The folder must exist: pick one from the list or type a name and
click **Create folder**. Use `/` for folders inside folders, such as `Music/2026`.

### File name

The video title is used unless you type another name. Below the field you can see the name if it will be saved
differently:

- **Normalize file name** replaces characters that some systems do not allow, such as `:` and `?`. Chinese, Japanese and
  Korean characters are kept. Leave it on unless you have a reason not to.
- **Edited files** get a note at the end, so they do not replace the full version: `Song [1m5s-2m30s] [-2st].mp3`.
- **If the name is taken**, the video's ID is added instead of overwriting the other file. Downloading the same video
  again replaces only the earlier copy that has the ID in its name.

### Jobs

You can close the window during a download; the server continues. **Cancel** stops a job. The list is cleared when the
server restarts, and unfinished jobs are lost.

## Playlists

If a link has both a video and a playlist, choose **This video only** or **Whole playlist**. For a playlist you can
change the name of each file under **Edit individual file names**.

- Transpose, pitch and speed apply to every video. Start and end times are not available.
- If some videos fail, for example private ones, the others are still saved and the job shows **Partly done**.
- At most 200 videos are downloaded. You can change this in the [settings](#settings).

## Upload destinations

Uploads use [rclone](https://rclone.org/), which supports many kinds of storage. Your account details stay on the server.

1. Run `rclone config` and create a remote for your storage. You do not need this for a folder on the server itself.
2. Add the destination to `config.toml`:

   ```toml
   [destinations.nas]              # any short name
   label = "NAS"                   # shown in the menu
   remote = "nas:share/media"      # see the table
   default_root = "YTPipeline"     # optional: the root folder filled in at first
   ```

3. Restart the server.

| Storage | Type in `rclone config` | Example `remote` |
|---|---|---|
| Google Drive | `drive` | `gdrive:` |
| OneDrive | `onedrive` | `onedrive:` |
| Another computer over SSH | `sftp` | `myssh:/home/me/media` |
| NAS | `smb` or `webdav` | `nas:share/media` |
| A folder on the server, or a mounted NAS | not needed | `/mnt/nas/media` |

YTPipeline can only use folders below the `remote` path. Remove the `gdrive` example from `config.toml` if you do not use
Google Drive.

For a personal Google Drive, sign in with your browser, which is the default in `rclone config`. Service accounts have no
storage of their own and can usually only upload to shared drives.

## Settings

Edit `config.toml` and restart the server.

| Section | Setting | Default | Meaning |
|---|---|---|---|
| `[server]` | `host` | `"127.0.0.1"` | `"0.0.0.0"` allows [other devices](#use-it-from-another-device) to connect |
| | `port` | `8080` | If you change it, also change `SERVER` in the extension script |
| | `token` | created for you | The API token. A created one is saved in the file `.token` |
| | `workers` | `2` | How many jobs run at the same time |
| | `max_playlist_items` | `200` | Most videos to download from one playlist |
| | `work_dir` | `tmp/` in the project | Temporary files; needs space for complete videos |
| `[ytdlp]` | `auto_update_hours` | `24` | How often to update yt-dlp; `0` turns it off |
| | `extra_args` | none | Extra yt-dlp options, such as [cookies](#sign-in-to-confirm-youre-not-a-bot) |
| `[rclone]` | `binary` | `"rclone"` | The rclone program to use |
| | `config` | rclone's own | Path of the rclone configuration file |

## Use it from another device

By default only the computer that runs the server can use it. To allow other devices on your network:

1. Set `host = "0.0.0.0"` under `[server]` and restart the server.
2. On the other device, change `SERVER` at the top of the extension script to the server's address, such as
   `http://192.168.1.20:8080`.

**Only do this on a network you trust.** The token is sent without encryption, and anyone who has it can use the server.
To use it over the internet, put an HTTPS reverse proxy in front.

## Update yt-dlp

yt-dlp is the program that downloads from YouTube. It needs regular updates, because YouTube changes often. The server
checks for one every day. To do it yourself, click **Check for yt-dlp updates** at the bottom of the window, then
**Update now**. This only works while nothing is downloading.

## Troubleshooting

### Nothing opens when I click the button

Allow pop-ups for youtube.com in your browser. If the window opens but the page does not load, check that the server is
running and that `SERVER` in the extension script is correct.

### It asks for an API token

The server prints the token when it starts. It is also in the file `.token` in the project folder.

### Sign in to confirm you're not a bot

YouTube sometimes asks for this. Let yt-dlp use the cookies of a browser that is signed in to YouTube on the server, or a
cookies file, in `config.toml`:

```toml
[ytdlp]
extra_args = ["--cookies-from-browser", "firefox"]   # or ["--cookies", "/path/cookies.txt"]
```

Downloading a lot can get the account restricted, so consider using a second one.

### Downloads suddenly stopped working

[Update yt-dlp](#update-yt-dlp) first. YouTube has often changed something.

### The destination folder does not exist

Check the spelling, or click **Create folder**.

### This ffmpeg was built without the rubberband filter

Transpose, pitch and speed need this filter. Debian's ffmpeg has it. Check yours with
`ffmpeg -filters | grep rubberband`.

### The server does not start

- **`config.toml not found`:** copy `config.example.toml` to `config.toml`.
- **`At least one [destinations.<id>] is required`:** add an [upload destination](#upload-destinations).
