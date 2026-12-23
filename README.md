# YTPipeline

用 yt-dlp 下載 YouTube 影片或播放列表，轉成指定格式，再上傳到 Google Drive、OneDrive、SSH 或 NAS。
在 YouTube 頁面點一下 [Enhancer for YouTube™](https://www.mrfdev.com/enhancer-for-youtube) 的 Custom script 按鈕即可使用。

```
Custom script ──開啟視窗──▶ Flask server ──▶ yt-dlp + ffmpeg ──▶ rclone ──▶ 目的地
                           （選項介面 + API）
```

## 安裝 server

需要 Python 3.11+、[ffmpeg](https://ffmpeg.org/) 與 [rclone](https://rclone.org/install/)。
請務必使用 venv，更新 yt-dlp 的功能需要寫入權限。

```bash
sudo apt install ffmpeg rclone
python3 -m venv venv
venv/bin/pip install -r requirements.txt
cp config.example.toml config.toml
```

### 設定上傳目的地

上傳由 rclone 負責，帳號憑證只存在 server。先用 `rclone config` 建立 remote：

| 目的地 | rclone 類型 | `config.toml` 的 `remote` 範例 |
|---|---|---|
| Google Drive | `drive` | `gdrive:` |
| OneDrive | `onedrive` | `onedrive:` |
| SSH | `sftp` | `myssh:/home/me/media` |
| NAS（SMB / WebDAV） | `smb` / `webdav` | `nas:share/media` |
| NAS（已掛載到本機） | 不需要 | `/mnt/nas/media` |

再到 `config.toml` 加上對應的 `[destinations.<id>]`。client 只能存取 `remote` 路徑之下的內容。

個人的 Google Drive 請用 OAuth 登入（`rclone config` 的預設流程）。舊版使用的 service account 沒有自己的儲存空間，
通常只能上傳到共用雲端硬碟。

### 啟動

```bash
venv/bin/python app.py
```

終端機會顯示網址與 API token。token 第一次啟動時自動產生，存在 `.token`。

### 出現「Sign in to confirm you're not a bot」

YouTube 有時會要求驗證，常見於雲端主機的 IP。在 `config.toml` 的 `[ytdlp]` 設定 `extra_args`，讓 yt-dlp 使用已登入的 cookies：

```toml
extra_args = ["--cookies-from-browser", "firefox"]   # 或 ["--cookies", "/path/cookies.txt"]
```

用帳號 cookies 大量下載可能導致帳號受限，建議使用次要帳號。

## 安裝 client

1. 打開 Enhancer for YouTube™ 的設定頁，把 [`client/enhancer-script.js`](client/enhancer-script.js) 的內容貼到 Custom script 欄位。
2. server 不在本機時，修改腳本開頭的 `SERVER`。
3. 在控制列顯示 Custom script 按鈕，並允許 youtube.com 開啟彈出式視窗。**不要**啟用自動執行。
4. 在影片頁點擊按鈕，第一次使用時輸入 API token。

視窗會帶入目前的影片，可選擇格式、目的地、根目錄、資料夾（也能直接建立）、檔名，以及是否正規化檔名（每次預設啟用）。
格式、目的地和資料夾會記住上次的選擇。

## API

除了首頁，所有請求都要帶 `Authorization: Bearer <token>`。錯誤一律回傳 `{"error": "說明"}`。

| 方法與路徑 | 用途 |
|---|---|
| `GET /api/ytdlp` | 檢測 yt-dlp 更新：`installed`、`latest`、`update_available` |
| `POST /api/ytdlp/update` | 更新 yt-dlp，不需重啟 server；有任務正在使用時回傳 409 |
| `GET /api/formats` | 可用格式：mp3、aac、m4a、opus、flac、wav、mp4、mkv、webm |
| `GET /api/destinations` | 可用的上傳目的地 |
| `GET /api/destinations/<id>/folders?path=` | 列出某路徑下的資料夾 |
| `POST /api/destinations/<id>/folders` | 建立資料夾：`{"root": "Music", "folder": "2026/新歌"}` |
| `GET /api/info?url=&mode=` | 取得影片標題或播放列表內容 |
| `POST /api/filename` | 預覽檔名：`{"name": "a:b", "normalize": true}` |
| `POST /api/jobs` | 建立下載任務 |
| `GET /api/jobs`、`GET /api/jobs/<id>` | 查詢任務進度 |
| `DELETE /api/jobs/<id>` | 取消任務 |

### `POST /api/jobs`

```bash
curl http://127.0.0.1:8080/api/jobs \
  -H "Authorization: Bearer $(cat .token)" -H 'Content-Type: application/json' \
  -d '{"url": "https://www.youtube.com/watch?v=jNQXAC9IVRw", "format": "mp3",
       "destination": "gdrive", "root": "YTPipeline", "folder": "Music"}'
```

| 欄位 | 必填 | 說明 |
|---|---|---|
| `url` | ✓ | YouTube 影片或播放列表網址 |
| `format` | ✓ | 見 `/api/formats` |
| `destination` | ✓ | 見 `/api/destinations` |
| `mode` | | `video`、`playlist` 或 `auto`（預設；網址同時含兩者時只下載影片） |
| `root` | | 根目錄，省略時用目的地的 `default_root` |
| `folder` | | 根目錄下的資料夾，可多層；必須已存在 |
| `filename` | | 單一影片的檔名，不含副檔名；省略時用 YouTube 影片名稱 |
| `filenames` | | 播放列表的檔名：`{"影片 ID": "檔名"}` |
| `normalize` | | 正規化檔名，預設 `true` |

- 正規化會取代 `< > : " / \ | ? *` 與控制字元、避開 Windows 保留名稱並限制長度，中日韓文字不變。
  關閉時只處理會影響路徑的字元（`/` 換成 `／`）。
- 目的地已有同名檔案時，新檔名會加上 ` [影片 ID]`，不會覆蓋原檔。但重複下載同一部影片時，會覆蓋先前帶有該 ID 的檔案。
- 播放列表中有影片失敗時，其餘影片會繼續，任務狀態為 `partial`。
- 任務紀錄只存在記憶體，server 重啟後會清空。

## 安全性

server 預設只接受本機連線。改成 `host = "0.0.0.0"` 後，token 會以明文 HTTP 傳輸，請只在可信任的區網使用，
或在前面加上 HTTPS 反向代理。

## 測試

```bash
venv/bin/pip install -r requirements-dev.txt
venv/bin/python -m pytest
```
