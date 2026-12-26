# Contributing to UVExtractor

Thank you for your interest in contributing to **UVExtractor**.

## Reporting Bugs

Before opening an issue:
- Describe the issue and clear reproduction steps.
- Include OS version, Python version, FFmpeg version, and relevant log output from **Settings → Diagnostics Log**.
- Do not include `cookies.txt` or personal authentication data.

## Pull Requests

1. Fork the repository and branch from `main`:
   ```bash
   git clone https://github.com/Robertkurniawan00/UVextractor.git
   cd UVextractor
   git checkout -b feature/my-change
   ```
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Make focused changes with no dead code or unused imports.
4. Run the test suite:
   ```bash
   python -m unittest discover -s tests -v
   ```
5. Keep code, comments, UI text, and commit messages in **English**.

## Architecture

- **`core/`**: Conversion pipeline (`yt-dlp` + FFmpeg + `mutagen`), YouTube Music search, FFmpeg discovery, and JSON persistence.
- **`native/`**: Optional compiled C99 (`title_cleaner.dll`) and C++20 (`audio_probe.exe`) helpers with pure-Python and `mutagen` fallbacks.
- **`ui/`**: PyQt6 carbon-minimal desktop interface (Extract, Search, Batch Queue, Library, Settings, Spectrogram analyzer).
- **`tests/`**: Automated `unittest` suite executed on GitHub Actions CI.
