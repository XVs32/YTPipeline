# YTPipeline

Save YouTube videos or music to Google Drive, OneDrive, a NAS or your own server, with one click from the YouTube page.

## How to use it

**1. Open a video on YouTube and click the Custom script button `<>` in the player.**

<img src="docs/images/youtube_download_button.png" width="700" alt="YouTube player with the Custom script button marked in red">

**2. Choose what you want in the window that opens, then click Download and upload.**

<img src="docs/images/popup_window.png" width="380" alt="YTPipeline window with the download options">

| Option | What it does |
|---|---|
| **Format** | Audio (such as mp3) or video (such as mp4) |
| **Start / End time** | Keeps only part of the video, e.g. `1:05` to `2:30`. Leave empty to keep everything |
| **Transpose / Fine pitch / Speed** | Changes the key or speed of the music. Audio formats only |
| **Upload to** | Where the file goes |
| **Root folder / Folder** | The folder to save in. **Create folder** makes a new one |
| **File name** | The video title, unless you change it |

Progress appears under **Jobs** at the bottom of the window.

## Set it up

You do this once. You need Python 3.11 or newer, and the
[Enhancer for YouTube™](https://www.mrfdev.com/enhancer-for-youtube) browser extension.

**1. Install** (Debian or Ubuntu), in the YTPipeline folder:

```bash
sudo apt install ffmpeg rclone python3-venv
python3 -m venv venv
venv/bin/pip install -r requirements.txt
cp config.example.toml config.toml
```

**2. Connect your storage.** For Google Drive, run `rclone config` and create a remote named `gdrive`. For anything
else, see [upload destinations](docs/user-guide.md#upload-destinations).

**3. Start the server.** Keep it running while you use YTPipeline. It prints an **API token**, which you need in step 5.

```bash
venv/bin/python app.py
```

**4. Add the button.** In the extension's options, paste [this script](client/enhancer-script.js) into the Custom script
field and show the Custom script button in the player. Leave automatic execution **off**.

**5. Try it.** Click the button on a YouTube video, allow pop-ups if the browser asks, and enter the API token.

## More help

- [User guide](docs/user-guide.md): all options, other destinations, settings and **troubleshooting**
- [API reference](docs/api.md): control YTPipeline from your own scripts
- [Developer manual](docs/development.md): how the code works and how to change it
