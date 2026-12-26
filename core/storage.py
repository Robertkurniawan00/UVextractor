"""
Persistent configuration and conversion history manager for UVExtractor.
Stores JSON files under %APPDATA%/UVExtractor (or ~/.uvextractor fallback).
"""

import json
import os
import tempfile
from datetime import datetime
from typing import Any, Dict, List


DEFAULT_MUSIC_DIR = os.path.join(os.path.expanduser("~"), "Music", "UVExtractor")

DEFAULT_SETTINGS: Dict[str, Any] = {
    "output_dir": DEFAULT_MUSIC_DIR,
    "preset_key": "mp3_vbr0",
    "normalize": True,
    "auto_clean_tags": True,
    "embed_artwork": True,
    "skip_existing": False,
    "open_folder_when_done": False,
    "filename_template": "{artist} - {title}",
    "browser_cookie": "None",
    "custom_cookie_path": "",
    "volume": 85,
}

FILENAME_TEMPLATES = {
    "{artist} - {title}": "Artist - Title",
    "{title}": "Title Only",
    "{artist} - {title} ({year})": "Artist - Title (Year)",
}


def get_app_data_dir() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    if base == os.path.expanduser("~"):
        path = os.path.join(base, ".uvextractor")
    else:
        path = os.path.join(base, "UVExtractor")
    os.makedirs(path, exist_ok=True)
    return path


def _settings_path() -> str:
    return os.path.join(get_app_data_dir(), "settings.json")


def _history_path() -> str:
    return os.path.join(get_app_data_dir(), "history.json")


def load_settings() -> Dict[str, Any]:
    merged = dict(DEFAULT_SETTINGS)
    path = _settings_path()
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                merged.update(data)
        except Exception:
            pass
    # Ensure output directory exists when feasible
    out_dir = merged.get("output_dir") or DEFAULT_MUSIC_DIR
    try:
        os.makedirs(out_dir, exist_ok=True)
    except Exception:
        merged["output_dir"] = os.getcwd()
    return merged


def _atomic_write_json(path: str, payload: Any) -> bool:
    """Writes JSON to a temp file in the same directory and atomically replaces target."""
    tmp_path = ""
    try:
        parent = os.path.dirname(os.path.abspath(path))
        os.makedirs(parent, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(prefix=".tmp_", suffix=".json", dir=parent)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, path)
        return True
    except Exception:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass
        return False


def save_settings(settings: Dict[str, Any]) -> bool:
    return _atomic_write_json(_settings_path(), settings)


def load_history() -> List[Dict[str, Any]]:
    path = _history_path()
    if not os.path.isfile(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return [item for item in data if isinstance(item, dict) and item.get("filepath")]
    except Exception:
        pass
    return []


def save_history(items: List[Dict[str, Any]], max_items: int = 200) -> bool:
    return _atomic_write_json(_history_path(), items[:max_items])


def build_history_entry(
    filepath: str,
    artist: str = "",
    title: str = "",
    preset: str = "",
    source_url: str = "",
) -> Dict[str, Any]:
    exists = os.path.isfile(filepath)
    size_bytes = os.path.getsize(filepath) if exists else 0
    ext = os.path.splitext(filepath)[1].lower().replace(".", "")
    return {
        "filepath": os.path.abspath(filepath),
        "filename": os.path.basename(filepath),
        "artist": artist,
        "title": title,
        "ext": ext,
        "size_bytes": size_bytes,
        "preset": preset,
        "source_url": source_url,
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
