import os
import sys
import re
import time
import shutil
import subprocess
from urllib.parse import urlparse, parse_qs, urlencode, urlunparse
from typing import Dict, Any, Optional, Callable
import yt_dlp

from core.ffmpeg_setup import ensure_ffmpeg
from native.native_bridge import clean_youtube_title, verify_audio_format, sanitize_filename, probe_audio_file

ANSI_ESCAPE_PATTERN = re.compile(r'(?:\x1b\[|\u001b\[|\[\]\[)[0-9;]*[a-zA-Z]')

def clean_ansi_text(text: str) -> str:
    """Removes ANSI terminal color escape codes and formats clean error messages."""
    if not text:
        return ""
    cleaned = ANSI_ESCAPE_PATTERN.sub("", str(text)).strip()
    while cleaned.startswith("ERROR:"):
        cleaned = cleaned[6:].strip()
    return cleaned


def is_transient_network_error(err_text: str) -> bool:
    """Returns True if the error indicates a temporary DNS, socket, or connection failure."""
    if not err_text:
        return False
    low = err_text.lower()
    markers = (
        "getaddrinfo failed",
        "errno 11001",
        "failed to resolve",
        "nameresolutionerror",
        "temporary failure in name resolution",
        "timed out",
        "connection reset",
        "connection aborted",
        "connection refused",
        "incomplete read",
        "network is unreachable",
        "max retries exceeded",
        "remote end closed connection",
    )
    return any(m in low for m in markers)


def is_http_403_error(err_text: str) -> bool:
    """Returns True if the error indicates YouTube rejected the media request (HTTP 403)."""
    if not err_text:
        return False
    low = err_text.lower()
    return any(m in low for m in ("403", "forbidden", "unable to download video data", "sabr"))


def get_ytdlp_version() -> str:
    try:
        return str(yt_dlp.version.__version__)
    except Exception:
        return "unknown"


def format_friendly_error(err_text: str) -> str:
    """Converts noisy yt-dlp/urllib transport traces into concise, actionable messages."""
    cleaned = clean_ansi_text(err_text)
    if not cleaned:
        return "Unknown error occurred."
    low = cleaned.lower()

    if any(k in low for k in ("getaddrinfo failed", "errno 11001", "failed to resolve", "nameresolutionerror")):
        return (
            "Cannot resolve www.youtube.com (DNS lookup failed).\n\n"
            "Check your internet connection, Wi-Fi, VPN, or DNS settings "
            "(try switching DNS to 1.1.1.1 or 8.8.8.8), and make sure "
            "Windows Firewall / antivirus is not blocking UVExtractor.exe."
        )

    if any(k in low for k in ("timed out", "connection reset", "connection aborted", "remote end closed")):
        return (
            "Connection to YouTube timed out or was interrupted.\n\n"
            "Check your connection stability and try again."
        )

    if is_http_403_error(cleaned):
        return (
            "YouTube blocked the audio stream (HTTP 403: Forbidden) even after trying alternate clients.\n\n"
            "Fix: open Settings → YouTube Authentication and select your browser (Chrome/Edge/Firefox/Brave) "
            "or load a cookies.txt file, then retry."
        )

    if "confirm you’re not a bot" in low or "confirm you're not a bot" in low:
        return (
            "YouTube requested bot verification.\n\n"
            "Open Settings → YouTube Authentication and select your browser or load a cookies.txt file."
        )

    if any(k in low for k in ("private video", "video unavailable", "this video is not available", "has been removed")):
        return "This video is unavailable, private, or has been removed."

    if "sign in to confirm your age" in low or "age-restricted" in low:
        return (
            "This video is age-restricted.\n\n"
            "Open Settings → YouTube Authentication and select your browser or load a cookies.txt file."
        )

    return cleaned

def is_compound_url(url: str) -> bool:
    """
    Returns True if the URL contains both a video ID and a playlist ID
    (e.g., https://www.youtube.com/watch?v=...&list=... or https://youtu.be/...&list=...)
    """
    if not url:
        return False
    try:
        parsed = urlparse(url)
        qs = parse_qs(parsed.query)
        has_video = ("v" in qs and bool(qs["v"][0])) or ("youtu.be" in parsed.netloc and bool(parsed.path.strip("/")))
        has_playlist = ("list" in qs and bool(qs["list"][0]))
        return bool(has_video and has_playlist)
    except Exception:
        return False

def clean_youtube_url(url: str) -> str:
    """Strips tracking query params (si, pp, feature, utm_*) from YouTube URLs."""
    if not url:
        return url
    try:
        parsed = urlparse(url.strip())
        if not any(d in parsed.netloc.lower() for d in ("youtube.com", "youtu.be", "music.youtube.com")):
            return url.strip()
        drop_keys = {"si", "pp", "feature", "ab_channel", "kw", "utm_source", "utm_medium", "utm_campaign"}
        qs = parse_qs(parsed.query, keep_blank_values=False)
        cleaned_qs = {k: v for k, v in qs.items() if k.lower() not in drop_keys}
        new_query = urlencode(cleaned_qs, doseq=True)
        return urlunparse((parsed.scheme, parsed.netloc, parsed.path, parsed.params, new_query, ""))
    except Exception:
        return url.strip()


def extract_video_only_url(url: str) -> str:
    """Extracts only the single video URL, stripping playlist and index query parameters."""
    if not url:
        return url
    try:
        parsed = urlparse(url)
        if "youtu.be" in parsed.netloc:
            return f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
        qs = parse_qs(parsed.query)
        if "v" in qs:
            new_query = urlencode({"v": qs["v"][0]})
            return urlunparse((parsed.scheme, parsed.netloc, parsed.path, parsed.params, new_query, parsed.fragment))
    except Exception:
        pass
    return url

def extract_playlist_only_url(url: str) -> str:
    """Extracts the pure playlist URL if list parameter is present."""
    if not url:
        return url
    try:
        parsed = urlparse(url)
        qs = parse_qs(parsed.query)
        if "list" in qs:
            p_id = qs["list"][0]
            return f"https://www.youtube.com/playlist?list={p_id}"
    except Exception:
        pass
    return url

def _format_duration_sec(seconds) -> str:
    try:
        s = int(seconds)
    except Exception:
        return ""
    if s <= 0:
        return ""
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


def _ytm_innertube_search(query: str, mode: str = "songs", max_results: int = 15) -> list:
    """Queries YouTube Music's public InnerTube WEB_REMIX search endpoint."""
    import requests

    params_map = {
        "songs": "EgWKAQIIAWoMEAMQBBAJEAoQBRAV",
        "videos": "EgWKAQIQAWoMEAMQBBAJEAoQBRAV",
    }
    payload = {
        "context": {
            "client": {
                "clientName": "WEB_REMIX",
                "clientVersion": "1.20241201.01.00",
                "hl": "en",
                "gl": "US",
            }
        },
        "query": query,
    }
    if mode in params_map:
        payload["params"] = params_map[mode]

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Origin": "https://music.youtube.com",
        "Referer": "https://music.youtube.com/",
    }
    resp = requests.post(
        "https://music.youtube.com/youtubei/v1/search?prettyPrint=false",
        json=payload,
        headers=headers,
        timeout=12,
    )
    resp.raise_for_status()
    data = resp.json()

    raw_items = []

    def _walk(obj):
        if isinstance(obj, dict):
            if "musicResponsiveListItemRenderer" in obj:
                raw_items.append(obj["musicResponsiveListItemRenderer"])
            for v in obj.values():
                _walk(v)
        elif isinstance(obj, list):
            for el in obj:
                _walk(el)

    _walk(data)

    results = []
    seen = set()
    for it in raw_items:
        vid = (it.get("playlistItemData") or {}).get("videoId")
        if not vid or vid in seen:
            continue
        seen.add(vid)

        cols = it.get("flexColumns") or []

        def _col_text(idx: int) -> str:
            try:
                runs = cols[idx]["musicResponsiveListItemFlexColumnRenderer"]["text"].get("runs") or []
                return "".join(r.get("text", "") for r in runs).strip()
            except Exception:
                return ""

        title = _col_text(0) or "Unknown Title"
        meta_line = _col_text(1)
        parts = [p.strip() for p in meta_line.split("•") if p.strip()]

        artist = ""
        album = ""
        duration_str = ""
        extra_meta = ""

        # Parse typical shapes:
        # Songs:  "Artist • Album • 3:34"
        # Videos: "Channel • 1.1M views • 3:34"
        for p in parts:
            if re.fullmatch(r"\d{1,2}(?::\d{2}){1,2}", p):
                duration_str = p
            elif p.lower() in ("song", "video"):
                continue
            elif not artist:
                artist = p
            elif not extra_meta and "view" in p.lower():
                extra_meta = p
            elif not album:
                album = p

        thumbs = (
            ((it.get("thumbnail") or {}).get("musicThumbnailRenderer") or {})
            .get("thumbnail", {})
            .get("thumbnails")
            or []
        )
        thumb_url = thumbs[-1].get("url", "") if thumbs else ""

        results.append({
            "id": vid,
            "title": title,
            "artist": artist or "YouTube Music",
            "album": album,
            "duration_str": duration_str,
            "views_str": extra_meta,
            "thumbnail": thumb_url,
            "url": f"https://www.youtube.com/watch?v={vid}",
            "source": "music" if mode == "songs" else "video",
        })
        if len(results) >= max_results:
            break

    return results


def _ytdlp_flat_search(query: str, max_results: int = 15) -> list:
    """Fast flat YouTube search via yt-dlp (used for 'All' mode and InnerTube fallback)."""
    opts = {
        "quiet": True,
        "no_warnings": True,
        "no_color": True,
        "extract_flat": True,
        "skip_download": True,
        "socket_timeout": 15,
        "nocheckcertificate": True,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"ytsearch{max_results}:{query}", download=False)
    entries = list((info or {}).get("entries") or [])
    results = []
    seen = set()
    for e in entries:
        if not isinstance(e, dict):
            continue
        vid = e.get("id")
        if not vid or vid in seen:
            continue
        seen.add(vid)
        thumbs = e.get("thumbnails") or []
        thumb_url = e.get("thumbnail") or (thumbs[-1].get("url", "") if thumbs else "")
        results.append({
            "id": vid,
            "title": e.get("title") or "Unknown Title",
            "artist": e.get("uploader") or e.get("channel") or "YouTube",
            "album": "",
            "duration_str": _format_duration_sec(e.get("duration")),
            "views_str": "",
            "thumbnail": thumb_url,
            "url": f"https://www.youtube.com/watch?v={vid}",
            "source": "youtube",
        })
    return results


def search_youtube_music(query: str, mode: str = "songs", max_results: int = 15) -> Dict[str, Any]:
    """
    Searches YouTube Music ('songs' / 'videos') via InnerTube WEB_REMIX API,
    or YouTube ('all') via yt-dlp flat search. Falls back to yt-dlp automatically.
    """
    q = (query or "").strip()
    if not q:
        return {"success": False, "error": "Search query is empty.", "friendly_error": "Enter a song or artist name."}

    try:
        if mode in ("songs", "videos"):
            try:
                items = _ytm_innertube_search(q, mode=mode, max_results=max_results)
                if items:
                    return {"success": True, "items": items, "source": f"ytm_{mode}"}
            except Exception:
                pass
            # Automatic fallback to yt-dlp search
            fallback_q = f"{q} official audio" if mode == "songs" else q
            items = _ytdlp_flat_search(fallback_q, max_results=max_results)
            return {"success": True, "items": items, "source": "ytsearch_fallback"}

        items = _ytdlp_flat_search(q, max_results=max_results)
        return {"success": True, "items": items, "source": "ytsearch"}
    except Exception as e:
        raw_err = clean_ansi_text(str(e))
        return {
            "success": False,
            "error": raw_err,
            "friendly_error": format_friendly_error(raw_err),
        }


AUDIO_PRESETS = {
    "mp3_vbr0": {
        "name": "MP3 VBR V0 (~245 kbps) · Recommended",
        "short_label": "MP3 V0",
        "badge": "REC",
        "description": "Variable bitrate ~245 kbps. Best balance of quality and size.",
        "button_label": "Convert to MP3",
        "ext": "mp3",
        "is_reencode": True,
        "codec": "mp3",
        "quality": "0",  # LAME highest quality VBR
        "sample_rate": "44100",
    },
    "mp3_320": {
        "name": "MP3 320 kbps (CBR)",
        "short_label": "MP3 320",
        "badge": "CBR",
        "description": "Constant 320 kbps bitrate for car stereos, DJ gear, and maximum compatibility.",
        "button_label": "Convert to MP3",
        "ext": "mp3",
        "is_reencode": True,
        "codec": "mp3",
        "quality": "320",
        "sample_rate": "44100",
    },
    "mp3_192": {
        "name": "MP3 192 kbps (CBR)",
        "short_label": "MP3 192",
        "badge": "LITE",
        "description": "Balanced compact audio quality ideal for storage-conscious music libraries.",
        "button_label": "Convert to MP3",
        "ext": "mp3",
        "is_reencode": True,
        "codec": "mp3",
        "quality": "192",
        "sample_rate": "44100",
    },
    "m4a_aac": {
        "name": "M4A / AAC (Apple & Mobile)",
        "short_label": "M4A AAC",
        "badge": "AAC",
        "description": "Clean AAC audio in an M4A container with native iOS, macOS, and Android support.",
        "button_label": "Convert to M4A",
        "ext": "m4a",
        "is_reencode": True,
        "codec": "m4a",
        "quality": "192",
        "sample_rate": "48000",
    },
    "original": {
        "name": "Original Audio (Remuxed Opus / M4A)",
        "short_label": "Original",
        "badge": "0% LOSS",
        "description": "Lossless stream extraction remuxed to .opus or .m4a (no .webm container, zero re-encoding).",
        "button_label": "Extract Original Audio",
        "ext": "original",
        "is_reencode": False,
        "codec": "best",
        "quality": None,
        "sample_rate": None,
    },
    "flac": {
        "name": "FLAC Lossless",
        "short_label": "FLAC",
        "badge": "LOSSLESS",
        "description": "Bit-exact lossless archive container with embedded artwork and metadata tags.",
        "button_label": "Convert to FLAC",
        "ext": "flac",
        "is_reencode": True,
        "codec": "flac",
        "quality": "0",
        "sample_rate": "48000",
    },
    "wav": {
        "name": "WAV (16-bit PCM)",
        "short_label": "WAV",
        "badge": "RAW",
        "description": "Uncompressed PCM audio ready for DAWs, mastering, and video editing software.",
        "button_label": "Convert to WAV",
        "ext": "wav",
        "is_reencode": True,
        "codec": "wav",
        "quality": "0",
        "sample_rate": "48000",
    }
}


def parse_timecode(value: Optional[str]) -> Optional[float]:
    """Parses SS, MM:SS, or HH:MM:SS into seconds. Returns None if empty/invalid."""
    if not value:
        return None
    text = value.strip()
    if not text:
        return None
    parts = text.split(":")
    try:
        nums = [float(p) for p in parts]
    except ValueError:
        return None
    if len(nums) == 1:
        secs = nums[0]
    elif len(nums) == 2:
        secs = nums[0] * 60 + nums[1]
    elif len(nums) == 3:
        secs = nums[0] * 3600 + nums[1] * 60 + nums[2]
    else:
        return None
    return secs if secs >= 0 else None


def extract_cover_art_bytes(filepath: str) -> Optional[bytes]:
    """Extracts embedded cover art image bytes from MP3/M4A/FLAC/Opus/OGG via mutagen."""
    if not filepath or not os.path.isfile(filepath):
        return None
    try:
        import base64
        from mutagen import File as MutagenFile
        from mutagen.flac import Picture

        mf = MutagenFile(filepath)
        if mf is None or not mf.tags:
            return None
        ext = os.path.splitext(filepath)[1].lower()
        if ext == ".mp3":
            for k in mf.tags.keys():
                if k.startswith("APIC"):
                    return bytes(mf.tags[k].data)
        elif ext in (".m4a", ".mp4"):
            covr = mf.tags.get("covr")
            if covr:
                return bytes(covr[0])
        elif ext == ".flac":
            if getattr(mf, "pictures", None):
                return bytes(mf.pictures[0].data)
        elif ext in (".opus", ".ogg"):
            raw_pics = mf.tags.get("metadata_block_picture")
            if raw_pics:
                pic = Picture(base64.b64decode(raw_pics[0]))
                return bytes(pic.data)
    except Exception:
        pass
    return None


def trim_audio_file(
    filepath: str,
    clip_start: Optional[str],
    clip_end: Optional[str],
    ffmpeg_exe: str = "ffmpeg"
) -> str:
    """Trims an audio file between clip_start and clip_end using FFmpeg."""
    start_sec = parse_timecode(clip_start)
    end_sec = parse_timecode(clip_end)
    if start_sec is None and end_sec is None:
        return filepath
    if start_sec is not None and end_sec is not None and end_sec <= start_sec:
        return filepath

    dir_name = os.path.dirname(filepath)
    base_name = os.path.basename(filepath)
    tmp_path = os.path.join(dir_name, f"__tmp_trim_{os.getpid()}_{base_name}")

    cmd = [ffmpeg_exe, "-y"]
    if start_sec is not None:
        cmd.extend(["-ss", str(start_sec)])
    cmd.extend(["-i", filepath])
    if end_sec is not None:
        if start_sec is not None:
            cmd.extend(["-t", str(end_sec - start_sec)])
        else:
            cmd.extend(["-to", str(end_sec)])
    cmd.extend(["-map", "0", "-c", "copy"])
    if base_name.lower().endswith(".mp3"):
        cmd.extend(["-id3v2_version", "3"])
    cmd.append(tmp_path)

    run_kwargs = {"stdout": subprocess.DEVNULL, "stderr": subprocess.PIPE, "text": True, "check": False}
    if sys.platform.startswith("win"):
        run_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    try:
        res = subprocess.run(cmd, **run_kwargs)
        if res.returncode == 0 and os.path.isfile(tmp_path) and os.path.getsize(tmp_path) > 0:
            os.replace(tmp_path, filepath)
    except Exception:
        pass
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass
    return filepath

TEMP_CLEANUP_EXTS = {
    ".webm", ".part", ".ytdl", ".webp", ".jpg", ".jpeg", ".png", ".temp"
}


def _has_mutagen() -> bool:
    try:
        import mutagen  # noqa: F401
        return True
    except Exception:
        return False


def _supports_embed_thumbnail(preset: dict) -> bool:
    codec = preset.get("codec")
    if codec in ("mp3", "m4a"):
        return True
    if codec in ("flac", "opus", "best"):
        return _has_mutagen()
    # WAV does not support thumbnail embedding in yt-dlp
    return False


class _YtdlpLogger:
    """Captures yt-dlp warnings/errors cleanly without spamming stdout."""

    def __init__(self, log_fn: Optional[Callable[[str], None]] = None):
        self.log_fn = log_fn
        self.warnings = []
        self.errors = []

    def debug(self, msg):
        pass

    def info(self, msg):
        pass

    def warning(self, msg):
        cleaned = clean_ansi_text(msg)
        if cleaned:
            self.warnings.append(cleaned)
            if self.log_fn:
                self.log_fn(f"[WARN] {cleaned}")

    def error(self, msg):
        cleaned = clean_ansi_text(msg)
        if cleaned:
            self.errors.append(cleaned)
            if self.log_fn:
                self.log_fn(f"[ERROR] {cleaned}")


def _cleanup_intermediate_files(
    output_dir: str,
    final_files: list,
    existing_before: set,
    raw_candidates: list,
    log_fn: Optional[Callable[[str], None]] = None
) -> int:
    """
    Removes leftover intermediate files (.webm, .webp, .temp.*, .orig.*, .part, etc.)
    created during the current download run without touching unrelated files.
    """
    final_norm = {os.path.normcase(os.path.abspath(f)) for f in final_files if f}
    tracked_stems = set()
    for p in list(raw_candidates) + list(final_files):
        if not p:
            continue
        stem = os.path.splitext(os.path.basename(p))[0]
        if stem:
            tracked_stems.add(stem.lower())

    removed = 0
    try:
        entries = os.listdir(output_dir)
    except Exception:
        return 0

    for name in entries:
        full_path = os.path.join(output_dir, name)
        if not os.path.isfile(full_path):
            continue
        norm_path = os.path.normcase(os.path.abspath(full_path))
        if norm_path in final_norm or norm_path in existing_before:
            continue

        lower_name = name.lower()
        base_stem, ext = os.path.splitext(lower_name)

        is_temp_marker = (
            lower_name.startswith("__tmp_tag_")
            or ".temp." in lower_name
            or ".orig." in lower_name
            or ext in {".part", ".ytdl"}
        )
        is_known_artifact = (
            ext in TEMP_CLEANUP_EXTS
            and any(
                base_stem == s
                or base_stem.startswith(s + ".")
                or s.startswith(base_stem + ".")
                for s in tracked_stems
            )
        )
        is_raw_candidate = any(
            norm_path == os.path.normcase(os.path.abspath(c))
            for c in raw_candidates if c
        )

        if is_temp_marker or is_known_artifact or is_raw_candidate:
            try:
                os.remove(full_path)
                removed += 1
                if log_fn:
                    log_fn(f"Cleaned up intermediate file: {name}")
            except Exception:
                pass

    return removed

def parse_url_list(content: str) -> list:
    """
    Parses a list of URLs from multi-line text or a .txt file.
    Filters out comments, empty lines, and validates YouTube links.
    """
    lines = content.strip().splitlines()
    valid_urls = []
    seen = set()

    for line in lines:
        cleaned = line.strip()
        if not cleaned or cleaned.startswith("#"):
            continue
        url_match = re.search(r"https?://[^\s]+", cleaned)
        raw_url = url_match.group(0) if url_match else cleaned
        url = clean_youtube_url(raw_url)
        
        if any(domain in url.lower() for domain in ["youtube.com", "youtu.be", "music.youtube.com"]):
            if url not in seen:
                seen.add(url)
                valid_urls.append(url)
        elif url.startswith("http://") or url.startswith("https://"):
            if url not in seen:
                seen.add(url)
                valid_urls.append(url)

    return valid_urls

def apply_custom_metadata(
    filepath: str,
    tags: dict,
    ffmpeg_exe: str = "ffmpeg",
    filename_template: str = "{artist} - {title}"
) -> str:
    """
    Injects metadata (Title, Artist, Album, Album Artist) into audio files
    using mutagen (for Opus/OGG/FLAC) or FFmpeg stream-copy (MP3/M4A) without re-encoding.
    Also renames physical file using filename_template.
    Returns final file path.
    """
    if not os.path.exists(filepath):
        return filepath

    dir_name = os.path.dirname(filepath)
    base_name, ext = os.path.splitext(filepath)

    title = tags.get("title", "").strip()
    artist = tags.get("artist", "").strip()
    album = tags.get("album", "").strip()
    year = str(tags.get("year", "") or "").strip()

    if not title and not artist:
        return filepath

    safe_artist = sanitize_filename(artist) if artist else ""
    safe_title = sanitize_filename(title) if title else ""
    safe_year = sanitize_filename(year) if year else ""

    if filename_template == "{title}" and safe_title:
        new_filename = f"{safe_title}{ext}"
    elif filename_template == "{artist} - {title} ({year})" and safe_artist and safe_title and safe_year:
        new_filename = f"{safe_artist} - {safe_title} ({safe_year}){ext}"
    elif safe_artist and safe_title:
        new_filename = f"{safe_artist} - {safe_title}{ext}"
    elif safe_title:
        new_filename = f"{safe_title}{ext}"
    else:
        new_filename = os.path.basename(filepath)
    target_path = os.path.join(dir_name, new_filename)

    # Use mutagen directly for Opus/OGG/FLAC so embedded cover art (METADATA_BLOCK_PICTURE) is preserved
    if ext.lower() in (".opus", ".ogg", ".flac"):
        try:
            from mutagen import File as MutagenFile
            audio = MutagenFile(filepath)
            if audio is not None:
                if audio.tags is None:
                    audio.add_tags()
                if title:
                    audio["title"] = [title]
                if artist:
                    audio["artist"] = [artist]
                    audio["albumartist"] = [artist]
                if album:
                    audio["album"] = [album]
                audio.save()
                if os.path.normcase(os.path.abspath(filepath)) != os.path.normcase(os.path.abspath(target_path)):
                    if os.path.exists(target_path):
                        os.remove(target_path)
                    shutil.move(filepath, target_path)
                    return target_path
                return filepath
        except Exception:
            pass

    tmp_path = os.path.join(dir_name, f"__tmp_tag_{os.getpid()}_{os.path.basename(filepath)}")

    cmd = [
        ffmpeg_exe, "-y",
        "-i", filepath,
        "-map", "0",
        "-c", "copy"
    ]

    if ext.lower() == ".mp3":
        cmd.extend(["-id3v2_version", "3"])

    if title:
        cmd.extend(["-metadata", f"title={title}"])
    if artist:
        cmd.extend(["-metadata", f"artist={artist}"])
        cmd.extend(["-metadata", f"album_artist={artist}"])
    if album:
        cmd.extend(["-metadata", f"album={album}"])

    cmd.append(tmp_path)

    run_kwargs = {"stdout": subprocess.DEVNULL, "stderr": subprocess.PIPE, "text": True, "check": False}
    if sys.platform.startswith("win"):
        run_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    try:
        res = subprocess.run(cmd, **run_kwargs)
        if res.returncode == 0 and os.path.exists(tmp_path) and os.path.getsize(tmp_path) > 0:
            if os.path.normcase(os.path.abspath(filepath)) != os.path.normcase(os.path.abspath(target_path)):
                try:
                    os.remove(filepath)
                except Exception:
                    pass

            if os.path.exists(target_path):
                try:
                    os.remove(target_path)
                except Exception:
                    pass

            shutil.move(tmp_path, target_path)
            return target_path
    except Exception:
        pass
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass

    return filepath

class YouTubeAudioConverter:
    def __init__(self):
        self.ffmpeg_info = ensure_ffmpeg()
        self.ffmpeg_dir = self.ffmpeg_info.get("directory", "")
        self._is_cancelled = False

    def cancel(self):
        """Requests cancellation of active download."""
        self._is_cancelled = True

    def reset_cancel(self):
        self._is_cancelled = False

    def refresh_ffmpeg(self) -> dict:
        """Re-checks FFmpeg/FFprobe availability dynamically."""
        self.ffmpeg_info = ensure_ffmpeg()
        self.ffmpeg_dir = self.ffmpeg_info.get("directory", "")
        return self.ffmpeg_info

    def _get_base_ydl_opts(
        self,
        browser_cookies: Optional[str] = None,
        ignore_errors: bool = False,
        logger: Optional[_YtdlpLogger] = None,
        force_ipv4: bool = False,
    ) -> Dict[str, Any]:
        """Base yt-dlp configuration for maximum speed and reliability."""
        opts = {
            "quiet": True,
            "no_warnings": True,
            "no_color": True,
            "ignoreerrors": ignore_errors,
            "remote_components": ["ejs:github"],
            "socket_timeout": 20,
            "retries": 10,
            "extractor_retries": 5,
            "fragment_retries": 10,
            "http_chunk_size": 10485760,
            "geo_bypass": True,
            "nocheckcertificate": True,
        }

        if force_ipv4:
            opts["source_address"] = "0.0.0.0"

        if logger is not None:
            opts["logger"] = logger

        node_bin = shutil.which("node")
        if node_bin:
            opts["js_runtimes"] = {"node": {"path": node_bin}}
        else:
            opts["js_runtimes"] = {"node": {}}

        if self.ffmpeg_dir:
            opts["ffmpeg_location"] = self.ffmpeg_dir

        if browser_cookies and browser_cookies.lower() not in ("none", "", "tidak ada"):
            if os.path.isfile(browser_cookies):
                opts["cookiefile"] = os.path.abspath(browser_cookies)
            else:
                opts["cookiesfrombrowser"] = (browser_cookies.lower(),)
        else:
            # Auto-detect local cookies.txt in workspace root or current directory
            for candidate in [
                os.path.join(os.getcwd(), "cookies.txt"),
                os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cookies.txt")
            ]:
                if os.path.isfile(candidate):
                    opts["cookiefile"] = os.path.abspath(candidate)
                    break

        return opts

    def get_info(self, url: str, browser_cookies: Optional[str] = None, force_single: bool = False) -> Dict[str, Any]:
        """
        Retrieves complete YouTube metadata without downloading content.
        Retries transient DNS/network errors with automatic IPv4 fallback.
        """
        is_compound = is_compound_url(url)
        target_url = extract_video_only_url(url) if (force_single and is_compound) else url

        info = None
        last_err = ""
        retry_delays = (0.8, 1.6)
        max_attempts = len(retry_delays) + 1

        for attempt in range(max_attempts):
            force_ipv4 = attempt >= 1
            opts = self._get_base_ydl_opts(
                browser_cookies,
                ignore_errors=False,
                force_ipv4=force_ipv4,
            )
            if force_single and is_compound:
                opts["noplaylist"] = True
            else:
                opts["extract_flat"] = "in_playlist"

            try:
                with yt_dlp.YoutubeDL(opts) as ydl:
                    info = ydl.extract_info(target_url, download=False)
                break
            except Exception as e:
                last_err = clean_ansi_text(str(e))
                if attempt < max_attempts - 1 and is_transient_network_error(last_err):
                    time.sleep(retry_delays[attempt])
                    continue
                return {
                    "success": False,
                    "error": last_err,
                    "friendly_error": format_friendly_error(last_err),
                }

        if not info:
            return {
                "success": False,
                "error": last_err or "Unable to extract stream metadata from URL.",
                "friendly_error": format_friendly_error(last_err or "Unable to extract stream metadata from URL."),
            }

        is_playlist = ("_type" in info and info["_type"] == "playlist") and not (force_single and is_compound)
        
        if is_playlist:
            raw_entries = info.get("entries") or []
            try:
                entries = list(raw_entries)
            except Exception:
                entries = []
            playlist_title = info.get("title", "YouTube Playlist")
            item_count = len(entries)
            first_entry = entries[0] if entries and len(entries) > 0 and isinstance(entries[0], dict) else {}
            
            return {
                "success": True,
                "is_playlist": True,
                "is_compound": is_compound,
                "video_url": extract_video_only_url(url) if is_compound else "",
                "playlist_url": extract_playlist_only_url(url) if is_compound else url,
                "title": playlist_title,
                "uploader": info.get("uploader") or info.get("channel") or "Unknown Channel",
                "count": item_count,
                "thumbnail": first_entry.get("thumbnail") or info.get("thumbnail") or "",
                "url": url,
                "raw_info": info
            }

        # Single Video
        formats = info.get("formats", [])
        best_audio_opus = None
        best_audio_aac = None
        highest_abr = 0

        for f in formats:
            acodec = f.get("acodec", "")
            if f.get("vcodec") == "none" and acodec and acodec != "none":
                abr = f.get("abr") or 0
                asr = f.get("asr") or 0
                if "opus" in acodec.lower():
                    if not best_audio_opus or abr > (best_audio_opus.get("abr") or 0):
                        best_audio_opus = f
                elif "mp4a" in acodec.lower() or "aac" in acodec.lower():
                    if not best_audio_aac or abr > (best_audio_aac.get("abr") or 0):
                        best_audio_aac = f
                if abr > highest_abr:
                    highest_abr = abr

        primary_audio = best_audio_opus or best_audio_aac or (formats[0] if formats else {})
        src_codec = primary_audio.get("acodec", "Unknown") if primary_audio else "Unknown"
        src_abr = primary_audio.get("abr") or highest_abr or 160
        src_asr = primary_audio.get("asr") or 48000

        stream_note = (
            f"Native YouTube audio stream: {src_codec.upper()} ~{int(src_abr)} kbps ({src_asr} Hz)."
        )

        duration = info.get("duration", 0)
        minutes = int(duration // 60)
        seconds = int(duration % 60)
        duration_str = f"{minutes:02d}:{seconds:02d}" if duration else "00:00"

        raw_title = info.get("title", "Unknown Title")
        raw_uploader = info.get("uploader") or info.get("channel") or "Unknown Artist"
        clean_artist, clean_title = clean_youtube_title(raw_title, raw_uploader)

        upload_date = info.get("upload_date", "") or ""
        upload_year = upload_date[:4] if len(upload_date) >= 4 else ""
        est_bytes = primary_audio.get("filesize") or primary_audio.get("filesize_approx") or 0
        if not est_bytes and duration and src_abr:
            est_bytes = (src_abr * 1000 / 8) * duration
        est_mb = round(est_bytes / (1024 * 1024), 1) if est_bytes else 0.0

        return {
            "success": True,
            "is_playlist": False,
            "is_compound": is_compound,
            "video_url": extract_video_only_url(url) if is_compound else url,
            "playlist_url": extract_playlist_only_url(url) if is_compound else "",
            "id": info.get("id"),
            "title": raw_title,
            "uploader": raw_uploader,
            "clean_title": clean_title,
            "clean_artist": clean_artist,
            "clean_album": "Single",
            "duration": duration,
            "duration_str": duration_str,
            "thumbnail": info.get("thumbnail") or "",
            "view_count": info.get("view_count", 0),
            "upload_date": upload_date,
            "upload_year": upload_year,
            "estimated_size_mb": est_mb,
            "src_codec": src_codec,
            "src_bitrate": int(src_abr) if src_abr else 160,
            "src_samplerate": src_asr,
            "stream_note": stream_note,
            "url": url,
            "raw_info": info
        }

    def download(
        self,
        url: str,
        output_dir: str,
        preset_key: str = "mp3_vbr0",
        progress_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        log_callback: Optional[Callable[[str], None]] = None,
        browser_cookies: Optional[str] = None,
        normalize: bool = False,
        custom_tags: Optional[Dict[str, str]] = None,
        auto_clean_tags: bool = True,
        force_single: bool = False,
        embed_artwork: bool = True,
        filename_template: str = "{artist} - {title}",
        skip_existing: bool = False,
        clip_start: Optional[str] = None,
        clip_end: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Downloads and converts YouTube audio with highest fidelity,
        embedding ID3v2 tags, high-resolution album artwork,
        EBU R128 loudness normalization, and native title cleaning.
        """
        self.reset_cancel()
        os.makedirs(output_dir, exist_ok=True)
        preset = AUDIO_PRESETS.get(preset_key, AUDIO_PRESETS["mp3_vbr0"])

        def log(msg: str):
            if log_callback:
                log_callback(msg)

        def emit_progress(data: Dict[str, Any]):
            if progress_callback:
                progress_callback(data)

        is_compound = is_compound_url(url)
        target_url = extract_video_only_url(url) if (force_single and is_compound) else url
        looks_like_playlist = ("list=" in target_url or "/playlist" in target_url) and not (force_single and is_compound)

        # Refresh FFmpeg status and fail loudly instead of silently outputting raw .webm files
        ff_info = self.refresh_ffmpeg()
        if not ff_info.get("fully_available"):
            missing_parts = []
            if not ff_info.get("available"):
                missing_parts.append("ffmpeg")
            if not ff_info.get("ffprobe_available"):
                missing_parts.append("ffprobe")
            missing_str = " & ".join(missing_parts)
            err_msg = (
                f"FFmpeg dependency missing ({missing_str}). "
                f"Cannot convert or remux audio to {preset['ext'].upper()} — "
                "aborting instead of leaving raw .webm files. "
                "Install dependencies with: pip install -r requirements.txt"
            )
            log(err_msg)
            emit_progress({"stage": "error", "message": err_msg})
            return {"success": False, "error": err_msg}

        log(f"Starting conversion task: {preset['name']}")
        log(f"Output directory: {output_dir}")
        if force_single and is_compound:
            log("Single Track mode active (ignoring playlist parameter).")
        if normalize and preset["is_reencode"]:
            log("Loudness Normalization active: EBU R128 (Target: -14 LUFS, True Peak: -1.0 dBTP)")

        existing_before = set()
        try:
            for name in os.listdir(output_dir):
                full_p = os.path.join(output_dir, name)
                if os.path.isfile(full_p):
                    existing_before.add(os.path.normcase(os.path.abspath(full_p)))
        except Exception:
            pass

        ydl_logger = _YtdlpLogger(log_fn=log)
        ydl_opts = self._get_base_ydl_opts(
            browser_cookies,
            ignore_errors=looks_like_playlist,
            logger=ydl_logger
        )
        ydl_opts["format"] = "bestaudio[acodec^=opus]/bestaudio[acodec^=mp4a]/bestaudio/best"
        ydl_opts["outtmpl"] = os.path.join(output_dir, "%(title).120B.%(ext)s")
        ydl_opts["trim_file_name"] = 120
        ydl_opts["keepvideo"] = False

        if force_single and is_compound:
            ydl_opts["noplaylist"] = True

        if skip_existing:
            ydl_opts["nooverwrites"] = True

        embed_thumb = bool(embed_artwork) and _supports_embed_thumbnail(preset)
        ydl_opts["writethumbnail"] = embed_thumb
        if not embed_artwork:
            log("Cover art embedding disabled by user preference.")
        elif not embed_thumb:
            if preset.get("codec") == "wav":
                log("Skipping cover art embedding (WAV format does not support embedded artwork).")
            elif preset.get("codec") in ("flac", "opus", "best"):
                log("Skipping cover art embedding (install 'mutagen' to embed covers in Opus/FLAC).")

        if normalize and preset["is_reencode"]:
            loudnorm_args = ["-af", "loudnorm=I=-14:TP=-1.0:LRA=11"]
            if preset.get("sample_rate"):
                loudnorm_args.extend(["-ar", str(preset["sample_rate"])])
            ydl_opts["postprocessor_args"] = {
                "ExtractAudio": loudnorm_args
            }

        postprocessors = []

        if preset["is_reencode"]:
            postprocessors.append({
                "key": "FFmpegExtractAudio",
                "preferredcodec": preset["codec"],
                "preferredquality": preset["quality"],
            })
            postprocessors.append({
                "key": "FFmpegMetadata",
                "add_metadata": True,
            })
            if embed_thumb:
                postprocessors.append({
                    "key": "EmbedThumbnail",
                    "already_have_thumbnail": False,
                })
        else:
            # Losslessly remux Opus-in-WebM -> .opus and AAC -> .m4a (avoids raw .webm output)
            postprocessors.append({
                "key": "FFmpegExtractAudio",
                "preferredcodec": "best",
                "preferredquality": "0",
            })
            postprocessors.append({
                "key": "FFmpegMetadata",
                "add_metadata": True,
            })
            if embed_thumb:
                postprocessors.append({
                    "key": "EmbedThumbnail",
                    "already_have_thumbnail": False,
                })

        ydl_opts["postprocessors"] = postprocessors

        downloaded_files = []
        raw_candidates = []

        def ydl_hook(d):
            if self._is_cancelled:
                raise Exception("Process cancelled by user.")

            status = d.get("status")
            if status == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                downloaded = d.get("downloaded_bytes") or 0
                percent = (downloaded / total * 100) if total > 0 else 0
                speed = d.get("speed") or 0
                eta = d.get("eta") or 0

                speed_str = f"{speed / (1024 * 1024):.2f} MB/s" if speed else "N/A"
                eta_str = f"{int(eta // 60):02d}:{int(eta % 60):02d}" if eta else "00:00"

                emit_progress({
                    "stage": "downloading",
                    "percent": percent,
                    "speed_str": speed_str,
                    "eta_str": eta_str,
                    "downloaded_bytes": downloaded,
                    "total_bytes": total,
                    "filename": os.path.basename(d.get("filename", ""))
                })
            elif status == "finished":
                raw_fn = d.get("filename", "")
                if raw_fn:
                    raw_candidates.append(raw_fn)
                emit_progress({
                    "stage": "converting",
                    "percent": 100,
                    "message": (
                        f"Converting audio to {preset['ext'].upper()} & embedding metadata..."
                        if preset["is_reencode"]
                        else "Remuxing lossless audio stream & embedding metadata..."
                    ),
                    "filename": os.path.basename(raw_fn)
                })
                log("Download stream complete. Starting FFmpeg post-processing...")

        ydl_opts["progress_hooks"] = [ydl_hook]

        def _collect_entry_paths(ydl_obj, entry_dict):
            paths = []
            req_dl = entry_dict.get("requested_downloads") or []
            for rd in req_dl:
                if isinstance(rd, dict) and rd.get("filepath"):
                    paths.append(rd["filepath"])
            if not paths:
                try:
                    paths.append(ydl_obj.prepare_filename(entry_dict))
                except Exception:
                    pass
            return paths

        try:
            info = None
            strategies = [
                ("default", {}),
                (
                    "android_vr / tv",
                    {
                        "cachedir": False,
                        "extractor_args": {"youtube": {"player_client": ["android_vr", "android", "tv"]}},
                    },
                ),
                (
                    "mweb / web_safari (IPv4)",
                    {
                        "cachedir": False,
                        "source_address": "0.0.0.0",
                        "extractor_args": {"youtube": {"player_client": ["mweb", "web_safari", "ios"]}},
                    },
                ),
            ]
            last_dl_err = None
            for idx, (strat_name, extra_opts) in enumerate(strategies):
                if self._is_cancelled:
                    raise Exception("Process cancelled by user.")
                attempt_opts = dict(ydl_opts)
                attempt_opts.update(extra_opts)
                if idx > 0:
                    msg = f"Retrying stream with fallback client ({strat_name})..."
                    log(msg)
                    emit_progress({"stage": "retrying", "percent": 0, "message": msg})
                try:
                    with yt_dlp.YoutubeDL(attempt_opts) as ydl:
                        info = ydl.extract_info(target_url, download=True)
                        if info:
                            if "entries" in info:
                                for entry in info["entries"]:
                                    if entry and isinstance(entry, dict):
                                        downloaded_files.extend(_collect_entry_paths(ydl, entry))
                            else:
                                downloaded_files.extend(_collect_entry_paths(ydl, info))
                    # Verify at least one real file or entry exists when retrying 403
                    if downloaded_files or not is_http_403_error("; ".join(ydl_logger.errors)):
                        last_dl_err = None
                        break
                    raise Exception("; ".join(ydl_logger.errors[-2:]) or "HTTP Error 403: Forbidden")
                except Exception as dl_err:
                    last_dl_err = dl_err
                    dl_err_str = clean_ansi_text(str(dl_err))
                    retryable = is_transient_network_error(dl_err_str) or is_http_403_error(dl_err_str)
                    # On playlists, don't wipe already-completed tracks just to retry
                    if idx < len(strategies) - 1 and not self._is_cancelled and retryable and (not looks_like_playlist or not downloaded_files):
                        # Clean partial .part/.ytdl before switching client
                        _cleanup_intermediate_files(output_dir, [], existing_before, raw_candidates, log_fn=None)
                        downloaded_files.clear()
                        raw_candidates.clear()
                        ydl_logger.errors.clear()
                        time.sleep(1.0)
                        continue
                    raise
            if last_dl_err is not None:
                raise last_dl_err

            # Deduplicate preserving order
            seen_dl = set()
            unique_dl = []
            for p in downloaded_files:
                norm_p = os.path.normcase(os.path.abspath(p))
                if norm_p not in seen_dl:
                    seen_dl.add(norm_p)
                    unique_dl.append(p)
            downloaded_files = unique_dl

            final_files = []
            rejected_files = []
            expected_ext = ("." + preset["ext"]).lower() if preset["is_reencode"] else None

            for fpath in downloaded_files:
                base, ext = os.path.splitext(fpath)
                if expected_ext:
                    target_path = base + expected_ext
                    if os.path.exists(target_path):
                        final_files.append(target_path)
                    elif ext.lower() == expected_ext and os.path.exists(fpath):
                        final_files.append(fpath)
                    else:
                        rejected_files.append(fpath)
                else:
                    # For 'original' mode, prefer remuxed .opus / .m4a / .ogg over raw .webm
                    remuxed_found = None
                    for cand_ext in (".opus", ".m4a", ".ogg", ".mp3", ".flac"):
                        cand_path = base + cand_ext
                        if os.path.exists(cand_path):
                            remuxed_found = cand_path
                            break
                    if remuxed_found:
                        final_files.append(remuxed_found)
                    elif os.path.exists(fpath):
                        final_files.append(fpath)

            if rejected_files and not final_files:
                detail = "; ".join(ydl_logger.errors[-3:]) if ydl_logger.errors else "FFmpeg post-processing did not produce the requested output file."
                _cleanup_intermediate_files(output_dir, [], existing_before, raw_candidates + rejected_files, log_fn=log)
                raise Exception(f"Conversion to {preset['ext'].upper()} failed: {detail}")

            if rejected_files:
                for rf in rejected_files:
                    log(f"[WARN] Skipped unconverted file (expected {expected_ext}): {os.path.basename(rf)}")

            if not final_files:
                detail = "; ".join(ydl_logger.errors[-3:]) if ydl_logger.errors else "The video or playlist may be unavailable, deleted, or private."
                raise Exception(f"No audio files were converted. {detail}")

            # Smart Title Cleaning & Custom Tag Injection
            tagged_files = []
            ffmpeg_bin = ff_info.get("ffmpeg") or "ffmpeg"
            is_playlist = bool(info and (info.get("_type") == "playlist" or "entries" in info))
            playlist_name = info.get("title", "Playlist") if is_playlist else "Single"

            # Create entry lookup mapping by clean title or filename base
            entry_map = {}
            if is_playlist and info and "entries" in info:
                for ent in info["entries"]:
                    if ent and isinstance(ent, dict):
                        e_title = ent.get("title")
                        if e_title:
                            clean_base = sanitize_filename(e_title).lower()
                            entry_map[clean_base] = ent

            for fpath in final_files:
                target_tags = {}
                base_name = os.path.splitext(os.path.basename(fpath))[0]
                if custom_tags and not is_playlist and (custom_tags.get("title") or custom_tags.get("artist")):
                    target_tags = dict(custom_tags)
                    if not target_tags.get("year") and info and info.get("upload_date"):
                        target_tags["year"] = str(info.get("upload_date"))[:4]
                elif auto_clean_tags:
                    if is_playlist:
                        matched_ent = entry_map.get(base_name.lower())
                        v_title = matched_ent.get("title", base_name) if matched_ent else base_name
                        v_artist = matched_ent.get("uploader", "") if matched_ent else ""
                        v_year = str(matched_ent.get("upload_date", "") or "")[:4] if matched_ent else ""
                        c_art, c_tit = clean_youtube_title(v_title, v_artist)
                        target_tags = {
                            "artist": c_art,
                            "title": c_tit,
                            "album": playlist_name,
                            "year": v_year,
                        }
                    else:
                        v_title = info.get("title", "") if info else base_name
                        v_artist = info.get("uploader", "") if info else ""
                        v_year = str(info.get("upload_date", "") or "")[:4] if info else ""
                        c_art, c_tit = clean_youtube_title(v_title, v_artist)
                        target_tags = {
                            "artist": c_art,
                            "title": c_tit,
                            "album": "Single",
                            "year": v_year,
                        }

                # Optional section trimming before rename/final report
                if (clip_start or clip_end) and not is_playlist:
                    log(f"Trimming clip range: {clip_start or '00:00'} -> {clip_end or 'end'}")
                    fpath = trim_audio_file(fpath, clip_start, clip_end, ffmpeg_bin)

                if target_tags:
                    emit_progress({
                        "stage": "tagging",
                        "percent": 100,
                        "message": f"Writing tags: {target_tags.get('artist')} - {target_tags.get('title')}"
                    })
                    log(f"Embedding clean tags: {target_tags.get('artist')} - {target_tags.get('title')}")
                    new_fpath = apply_custom_metadata(
                        fpath, target_tags, ffmpeg_bin, filename_template=filename_template
                    )
                    tagged_files.append(new_fpath)
                else:
                    tagged_files.append(fpath)

            final_files = tagged_files

            # Clean up any leftover intermediate source/temp/thumbnail files created during this run
            _cleanup_intermediate_files(
                output_dir=output_dir,
                final_files=final_files,
                existing_before=existing_before,
                raw_candidates=raw_candidates + rejected_files,
                log_fn=log
            )

            # Format verification & stream inspection
            for f in final_files:
                fmt_detected = verify_audio_format(f)
                if fmt_detected != "unknown":
                    log(f"Format verified: {fmt_detected.upper()}")

                probe_res = probe_audio_file(f)
                if probe_res.get("valid"):
                    br = probe_res.get("bitrate_kbps", 0)
                    sr = probe_res.get("sample_rate", 0)
                    art_status = "yes" if probe_res.get("has_cover_art") else "no"
                    log(f"Stream: {br} kbps | {sr} Hz | Artwork: {art_status}")

            log("Conversion and metadata tagging completed.")
            emit_progress({
                "stage": "completed",
                "percent": 100,
                "message": "Audio conversion completed.",
                "files": final_files
            })

            return {
                "success": True,
                "files": final_files,
                "output_dir": output_dir
            }

        except Exception as e:
            raw_err = str(e)
            err_msg = clean_ansi_text(raw_err)
            friendly = format_friendly_error(err_msg)
            log(f"Error encountered: {err_msg}")
            emit_progress({
                "stage": "error",
                "message": friendly
            })
            return {
                "success": False,
                "error": err_msg,
                "friendly_error": friendly,
            }

    def download_batch(
        self,
        urls: list,
        output_dir: str,
        preset_key: str = "mp3_vbr0",
        item_callback: Optional[Callable[[int, Dict[str, Any]], None]] = None,
        overall_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        log_callback: Optional[Callable[[str], None]] = None,
        browser_cookies: Optional[str] = None,
        normalize: bool = False,
        auto_clean_tags: bool = True,
        embed_artwork: bool = True,
        filename_template: str = "{artist} - {title}",
        skip_existing: bool = False,
    ) -> Dict[str, Any]:
        """
        Processes a sequential queue of URLs with per-item and overall progress reporting.
        """
        self.reset_cancel()
        total_items = len(urls)
        results = []
        all_downloaded_files = []

        if log_callback:
            log_callback(f"Starting Batch Download task: {total_items} items queued.")
            if normalize:
                log_callback("Loudness Normalization active: EBU R128 (-14 LUFS) for all queue items.")

        for idx, url in enumerate(urls):
            if self._is_cancelled:
                if log_callback:
                    log_callback("Batch download cancelled by user.")
                break

            if idx > 0:
                time.sleep(1.2)  # Cooldown between requests to minimize YouTube bot flags

            current_num = idx + 1
            if overall_callback:
                overall_callback({
                    "current_index": current_num,
                    "total_items": total_items,
                    "current_url": url,
                    "overall_percent": (idx / total_items) * 100
                })

            if item_callback:
                item_callback(idx, {
                    "stage": "starting",
                    "status": "Processing...",
                    "percent": 0
                })

            def per_item_progress(prog_data):
                if item_callback:
                    item_callback(idx, prog_data)

            res = self.download(
                url=url,
                output_dir=output_dir,
                preset_key=preset_key,
                progress_callback=per_item_progress,
                log_callback=log_callback,
                browser_cookies=browser_cookies,
                normalize=normalize,
                auto_clean_tags=auto_clean_tags,
                embed_artwork=embed_artwork,
                filename_template=filename_template,
                skip_existing=skip_existing,
            )

            res["url"] = url
            res["index"] = idx
            results.append(res)

            if res.get("success"):
                files = res.get("files", [])
                all_downloaded_files.extend(files)
                if item_callback:
                    item_callback(idx, {
                        "stage": "completed",
                        "status": "Ready",
                        "percent": 100,
                        "files": files
                    })
            else:
                if item_callback:
                    item_callback(idx, {
                        "stage": "error",
                        "status": "Failed",
                        "error": res.get("error")
                    })

        if overall_callback:
            overall_callback({
                "current_index": total_items,
                "total_items": total_items,
                "overall_percent": 100
            })

        return {
            "success": not self._is_cancelled,
            "total_processed": len(results),
            "total_items": total_items,
            "downloaded_files": all_downloaded_files,
            "results": results
        }
