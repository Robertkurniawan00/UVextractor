# UVExtractor

<div align="center">

![UVExtractor](assets/app.png)

**Desktop & CLI YouTube audio extractor with YouTube Music search, mastering, and spectrogram inspection.**

[![CI](https://github.com/Robertkurniawan00/UVextractor/actions/workflows/ci.yml/badge.svg)](https://github.com/Robertkurniawan00/UVextractor/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB.svg)](https://www.python.org/)
[![GUI: PyQt6](https://img.shields.io/badge/GUI-PyQt6-41CD52.svg)](https://www.riverbankcomputing.com/software/pyqt/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

</div>

---

## Features

- **YouTube Music Search (`Ctrl+K`)**: Search **Songs** (album art, artist, album, duration), **Videos**, or **All YouTube** directly inside the app with one-click **`+ Queue`**, **`Select`**, or **`Convert`**.
- **Output Presets**:
  - `MP3 VBR V0` (~245 kbps, recommended)
  - `MP3 320 kbps` (CBR) & `MP3 192 kbps` (CBR)
  - `M4A / AAC` (Apple & mobile compatibility)
  - `Original Audio` (lossless remux to `.opus` / `.m4a` without raw `.webm` output)
  - `FLAC` (lossless archive) & `WAV` (16-bit PCM)
- **Audio Mastering & Utilities**:
  - Optional **EBU R128 loudness normalization** (`-14 LUFS`, True Peak `-1.0 dBTP`)
  - Optional **clip trimming** (`Start → End`, supports `SS`, `MM:SS`, `HH:MM:SS`)
  - Automatic metadata cleaning, custom tag editor, and cover art embedding (`mutagen` + FFmpeg)
  - Filename templates (`Artist - Title`, `Title Only`, `Artist - Title (Year)`)
  - Automatic cleanup of intermediate `.webm`, `.webp`, `.part`, and temp files
- **Resilient Downloads**:
  - Uses `yt-dlp[default]` (including `yt-dlp-ejs`)
  - Automatic DNS/network retry with IPv4 fallback
  - Automatic multi-client fallback chain on `HTTP 403 Forbidden`
  - Optional browser cookies or `cookies.txt` import for bot-check / age-restricted streams
- **Batch Queue**: Paste URLs, drag-and-drop `.txt` lists, remove individual rows, skip existing files, and retry failed items.
- **Persistent Library**: Saves settings and up to 200 converted entries in `%APPDATA%\UVExtractor\` with search, format filters, embedded cover art, `Prune Missing`, and copy source URL.
- **Built-in Player & Spectrogram Analyzer**: Docked audio player (`Space` play/pause, click-to-seek, saved volume) plus 2D time-frequency spectrogram dialog with Goertzel cutoff shelf estimation and PNG export.
- **Full CLI Parity**: Search, convert, trim, normalize, batch download, and analyze local audio files from the terminal.

---

## Project Layout

```text
UVExtractor/
├── app.py                     # PyQt6 GUI entry point & crash logger
├── cli.py                     # Full-featured CLI
├── build_exe.py               # Standalone Windows EXE builder (PyInstaller)
├── Launch_GUI.bat             # Windows GUI launcher
├── Launch_CLI.bat             # Windows CLI launcher
├── requirements.txt           # Python dependencies
├── sample_batch_urls.txt      # Example batch URL list
│
├── assets/                    # Application icon and artwork
├── core/
│   ├── converter.py           # Search, extraction, conversion, trim, tagging, retries
│   ├── ffmpeg_setup.py        # FFmpeg/FFprobe discovery (PATH, bundle, WinGet, static_ffmpeg)
│   └── storage.py             # Persistent settings & library history
├── native/
│   ├── title_cleaner.c        # C99 title cleaner, header check, filename & Goertzel DSP
│   ├── title_cleaner.dll      # Compiled C99 library (Windows)
│   ├── audio_probe.cpp        # C++20 MPEG/ID3v2 inspector
│   ├── audio_probe.exe        # Compiled C++20 binary (Windows)
│   ├── build_native.bat       # MinGW-W64 build script
│   └── native_bridge.py       # ctypes bridge with pure-Python + mutagen fallbacks
├── tests/
│   └── test_core.py           # Automated unit tests
└── ui/
    ├── main_window.py         # Sidebar shell & 5 views (Extract, Search, Batch, Library, Settings)
    ├── components.py          # Reusable widgets, player, search/history rows, dark dialogs
    ├── spectrogram_dialog.py  # Spectrogram & cutoff analyzer modal
    ├── icons.py               # Inline HiDPI SVG icon renderer
    └── styles.py              # Carbon minimal dark theme
```

---

## Installation

### Prerequisites
- **Python 3.11+**
- **FFmpeg & FFprobe** (recommended on Windows: `winget install Gyan.FFmpeg`)

### Setup
```bash
git clone https://github.com/Robertkurniawan00/UVextractor.git
cd UVextractor
pip install -r requirements.txt
```

### Run
- **GUI:**
  ```bash
  python app.py
  ```
  *(or double-click `Launch_GUI.bat`)*
- **CLI:**
  ```bash
  python cli.py --help
  ```
  *(or double-click `Launch_CLI.bat`)*

---

## CLI Examples

```bash
# Search YouTube Music and pick a track interactively
python cli.py --search "Never Gonna Give You Up"

# Search YouTube videos instead of songs
python cli.py -q "Rick Astley live" --mode videos

# Convert single track to MP3 V0 with loudness normalization
python cli.py "https://www.youtube.com/watch?v=jNQXAC9IVRw" --normalize

# Extract a trimmed clip to M4A
python cli.py "https://www.youtube.com/watch?v=jNQXAC9IVRw" --preset m4a_aac --clip-start 00:05 --clip-end 00:15

# Batch download from a .txt file, skipping existing tracks
python cli.py --batch sample_batch_urls.txt --skip-existing

# Inspect spectrogram and cutoff frequency of a local audio file
python cli.py "path/to/track.mp3"
```

---

## Keyboard Shortcuts (GUI)

| Shortcut | Action |
| :--- | :--- |
| `Ctrl+K` | Open Search & focus search box |
| `Ctrl+Enter` | Start conversion (Extract or Batch Queue) |
| `Space` | Play / Pause (when not typing in a text field) |

---

## Tests

```bash
python -m unittest discover -s tests -v
```

---

## Building Standalone Windows Executable

```bash
python build_exe.py
```

The script bundles FFmpeg, FFprobe, `yt-dlp`, `yt-dlp-ejs`, `mutagen`, native helpers, assets, and the required PyQt6 modules into `UVExtractor.exe`.

If you edit files in `native/`, recompile with MinGW-W64:
```bash
cd native && build_native.bat
```

---

## License

Licensed under the [MIT License](LICENSE).
