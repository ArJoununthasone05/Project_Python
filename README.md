# DevioFetch — Video & Audio Downloader

A modern Python desktop application for downloading **MP4 videos (up to 4K)** and **MP3 audio (128 / 192 / 320 kbps)** from YouTube, TikTok, and other platforms supported by `yt-dlp`.

Built with **CustomTkinter**, **yt-dlp**, **Pillow**, and an Ocean Blue / Sky Cyan / Teal dark & light theme.

---

## Features

- **Guided Single Downloader:** Paste-to-auto-fetch, real available video resolutions (up to 2160p 4K / 60fps) with estimated file sizes, one-click `MP4 Video` / `MP3 Audio` toggle, and inline `Play File` / `Show in Folder` actions upon completion.
- **Cancel Anytime:** Instant cancellation for both single downloads and batch queues with automatic `.part` / `.ytdl` cleanup.
- **Queue & Playlist Batch Downloader:** Load YouTube playlists (up to 150 items) or paste multiple URLs at once, select individual videos, track per-item & overall progress, with smooth pagination.
- **Searchable History:** Real-time debounced search, `All / MP4 / MP3` filter, file size & missing-file detection, plus `Play`, `Show in Explorer`, `Load in Downloader`, and `Copy URL`.
- **Settings & Diagnostics:** Optional **Browser Cookies** (Chrome, Edge, Firefox, Brave, Opera) for login/age-restricted videos, in-app **`yt-dlp` Updater**, live **FFmpeg status re-check**, and one-click access to rotating diagnostic logs (`deviofetch.log`).
- **Persistent Preferences:** Automatically remembers Dark/Light mode, save location, preferred format/quality/bitrate, browser cookie source, and window size in `settings.json`.

---

## Project Architecture

```text
Project_Python/
├── main.py                  # Application shell, sidebar navigation, lazy view coordinator
├── app_paths.py             # Resource & writable data paths (source Python & PyInstaller .exe)
├── logger.py                # RotatingFileHandler logging (1 MB x 3 backups)
├── theme.py                 # Ocean Studio color tokens, ToolTip widget, OS file helpers
├── ui_icons.py              # 4x supersampled cached vector icons & placeholder artwork
├── downloader.py            # yt-dlp backend (metadata, playlists, cookies, cancel, updater)
├── history_manager.py       # Thread-safe, mtime-cached JSON download history
├── settings_manager.py      # Thread-safe atomic JSON preferences
├── views/                   # Modular GUI views (lazy-loaded on demand)
│   ├── downloader_view.py   # Single-video downloader page
│   ├── queue_view.py        # Paginated queue & playlist batch downloader
│   ├── history_view.py      # Debounced search & paginated history page
│   └── settings_view.py     # Cookies, yt-dlp updater, FFmpeg & log viewer
├── docs/                    # Download Landing Page (GitHub Pages / Vercel)
│   ├── index.html           # Bilingual (TH/EN) + Dark/Light landing page
│   ├── style.css            # Ocean Blue / Teal design system
│   ├── script.js            # Interactive mockup + live GitHub Releases lookup
│   └── assets/              # App logo & favicon
├── tests/                   # Automated unittest suite
├── pyproject.toml           # Ruff & Mypy configuration
├── build_exe.bat            # Build Portable standalone (DevioFetch_Portable.exe)
├── build_installer.bat      # Build Windows Installer (DevioFetch_Setup.exe)
├── installer.iss            # Inno Setup 6 installer definition
└── requirements.txt         # Runtime dependencies
```

---

## Installation & Running

1. **Install Python dependencies:**
   ```powershell
   pip install -r requirements.txt
   ```

2. **(Recommended) Install FFmpeg** for MP3 conversion and 1080p / 2K / 4K stream merging:
   ```powershell
   winget install Gyan.FFmpeg
   ```
   *(Alternatively, place `ffmpeg.exe` inside a `bin/` folder next to `main.py` or `DevioFetch.exe`.)*

3. **Run the application:**
   ```powershell
   python main.py
   ```

---

## Testing & Code Quality

Run the automated unit & GUI smoke test suite:
```powershell
python -m unittest discover -s tests -v
```

Optional static checks (configured in `pyproject.toml`):
```powershell
ruff check .
mypy .
```

---

## Building & Distributing for Windows

### 1. Build Portable Standalone (`DevioFetch_Portable.exe`)
```powershell
.\build_exe.bat
```
Output: `dist\DevioFetch_Portable.exe` (single file, no installation required).

### 2. Build Windows Installer (`DevioFetch_Setup.exe`)
First install [Inno Setup 6](https://jrsoftware.org/isinfo.php) once:
```powershell
winget install JRSoftware.InnoSetup
```
Then run:
```powershell
.\build_installer.bat
```
This automatically builds the fast `--onedir` app, bundles your local `ffmpeg.exe` into `bin/`, and compiles `dist\DevioFetch_Setup.exe` with Desktop & Start Menu shortcuts and a Windows uninstaller.

### 3. Publish Download Website (GitHub Pages — Free)
1. Push the repository to GitHub (`git add . && git commit -m "Release v2.0.0" && git push`).
2. Open your repo on GitHub → **Settings → Pages**.
3. Under **Build and deployment**, set **Source** = `Deploy from a branch`, **Branch** = `main`, **Folder** = `/docs`, and click **Save**.
4. Go to **Releases → Draft a new release** (e.g., tag `v2.0.0`) and attach `dist\DevioFetch_Setup.exe` and `dist\DevioFetch_Portable.exe`.
5. Your public website will be live at `https://arjoununthasone05.github.io/Project_Python/` and will automatically detect the latest release version and file sizes!
