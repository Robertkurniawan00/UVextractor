import os
import re
import shutil
import site
import subprocess
import sys

_CACHED_FFMPEG_VERSION = None


def _candidate_dirs() -> list:
    """Returns ordered candidate directories that may contain ffmpeg/ffprobe binaries."""
    dirs = []

    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            dirs.append(meipass)
        dirs.append(os.path.dirname(sys.executable))
    else:
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        dirs.append(project_root)
        dirs.append(os.path.join(project_root, "bin"))

    # Include WinGet Links & Gyan.FFmpeg package bin folders on Windows so newly installed FFmpeg works immediately
    if sys.platform.startswith("win"):
        local_app_data = os.environ.get("LOCALAPPDATA", "")
        if local_app_data:
            dirs.append(os.path.join(local_app_data, "Microsoft", "WinGet", "Links"))
            wg_pkgs = os.path.join(local_app_data, "Microsoft", "WinGet", "Packages")
            if os.path.isdir(wg_pkgs):
                try:
                    for pkg_name in os.listdir(wg_pkgs):
                        if "ffmpeg" in pkg_name.lower():
                            pkg_dir = os.path.join(wg_pkgs, pkg_name)
                            dirs.append(os.path.join(pkg_dir, "bin"))
                            for sub in os.listdir(pkg_dir):
                                sub_bin = os.path.join(pkg_dir, sub, "bin")
                                if os.path.isdir(sub_bin):
                                    dirs.append(sub_bin)
                except Exception:
                    pass

    site_roots = []
    try:
        site_roots.extend(site.getsitepackages())
    except Exception:
        pass
    try:
        user_site = site.getusersitepackages()
        if user_site:
            site_roots.append(user_site)
    except Exception:
        pass

    for site_dir in site_roots:
        for arch in ("win32", "win64", ""):
            candidate = os.path.join(site_dir, "static_ffmpeg", "bin", arch) if arch else os.path.join(site_dir, "static_ffmpeg", "bin")
            dirs.append(candidate)

    # Deduplicate while preserving order
    seen = set()
    unique = []
    for d in dirs:
        norm = os.path.normcase(os.path.abspath(d)) if d else ""
        if norm and norm not in seen:
            seen.add(norm)
            unique.append(d)
    return unique


def _find_binary_in_dirs(exe_name: str, dirs: list) -> str:
    for d in dirs:
        candidate = os.path.join(d, exe_name)
        if os.path.isfile(candidate):
            return candidate
    return ""


def _prepend_to_path(dir_path: str):
    if not dir_path:
        return
    current_path = os.environ.get("PATH", "")
    parts = [os.path.normcase(p) for p in current_path.split(os.pathsep) if p]
    if os.path.normcase(dir_path) not in parts:
        os.environ["PATH"] = dir_path + os.pathsep + current_path


def ensure_ffmpeg(allow_download: bool = False) -> dict:
    """
    Ensures BOTH FFmpeg and FFprobe binaries are available.
    Checks PyInstaller bundle first, then system PATH, then local/site-packages
    static_ffmpeg directories. Only downloads via static_ffmpeg when
    allow_download=True so GUI startup never freezes on slow connections.
    """
    is_win = sys.platform.startswith("win")
    ffmpeg_exe = "ffmpeg.exe" if is_win else "ffmpeg"
    ffprobe_exe = "ffprobe.exe" if is_win else "ffprobe"

    candidates = _candidate_dirs()

    ffmpeg_path = None
    ffprobe_path = None

    # 1. Prefer bundled binaries when running as a frozen PyInstaller executable
    if getattr(sys, "frozen", False):
        bundled_ff = _find_binary_in_dirs(ffmpeg_exe, candidates[:2])
        bundled_fp = _find_binary_in_dirs(ffprobe_exe, candidates[:2])
        if bundled_ff:
            ffmpeg_path = bundled_ff
            _prepend_to_path(os.path.dirname(bundled_ff))
        if bundled_fp:
            ffprobe_path = bundled_fp
            _prepend_to_path(os.path.dirname(bundled_fp))

    # 2. Check system PATH
    if not ffmpeg_path:
        ffmpeg_path = shutil.which("ffmpeg")
    if not ffprobe_path:
        ffprobe_path = shutil.which("ffprobe")

    # 3. Scan local & site-packages directories directly (fast, non-blocking)
    if not ffmpeg_path:
        found = _find_binary_in_dirs(ffmpeg_exe, candidates)
        if found:
            ffmpeg_path = found
            _prepend_to_path(os.path.dirname(found))

    if not ffprobe_path:
        found = _find_binary_in_dirs(ffprobe_exe, candidates)
        if found:
            ffprobe_path = found
            _prepend_to_path(os.path.dirname(found))

    # 4. Optionally download via static_ffmpeg when explicitly allowed
    if allow_download and (not ffmpeg_path or not ffprobe_path):
        try:
            import static_ffmpeg
            static_ffmpeg.add_paths(weak=True)
            if not ffmpeg_path:
                ffmpeg_path = shutil.which("ffmpeg")
            if not ffprobe_path:
                ffprobe_path = shutil.which("ffprobe")
        except Exception:
            pass

    # Keep directory pointing to ffmpeg if available, else ffprobe
    ffmpeg_dir = os.path.dirname(ffmpeg_path) if ffmpeg_path else (os.path.dirname(ffprobe_path) if ffprobe_path else "")

    return {
        "available": bool(ffmpeg_path and os.path.isfile(ffmpeg_path)),
        "ffprobe_available": bool(ffprobe_path and os.path.isfile(ffprobe_path)),
        "fully_available": bool(
            ffmpeg_path and os.path.isfile(ffmpeg_path)
            and ffprobe_path and os.path.isfile(ffprobe_path)
        ),
        "ffmpeg": ffmpeg_path,
        "ffprobe": ffprobe_path,
        "directory": ffmpeg_dir
    }


def get_ffmpeg_version(ffmpeg_path: str = None) -> str:
    """Returns a short version string like '7.1' or 'Missing'."""
    global _CACHED_FFMPEG_VERSION
    if _CACHED_FFMPEG_VERSION is not None:
        return _CACHED_FFMPEG_VERSION

    if not ffmpeg_path:
        info = ensure_ffmpeg()
        ffmpeg_path = info.get("ffmpeg")

    if not ffmpeg_path or not os.path.isfile(ffmpeg_path):
        return "Missing"

    try:
        kwargs = {"capture_output": True, "text": True, "timeout": 5, "check": False}
        if sys.platform.startswith("win"):
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        res = subprocess.run([ffmpeg_path, "-version"], **kwargs)
        first_line = (res.stdout or "").splitlines()[0] if res.stdout else ""
        match = re.search(r"ffmpeg version\s+([0-9]+\.[0-9]+(?:\.[0-9]+)?|N-\d+)", first_line, re.IGNORECASE)
        version = match.group(1) if match else ("Available" if res.returncode == 0 else "Missing")
        _CACHED_FFMPEG_VERSION = version
        return version
    except Exception:
        return "Available"


if __name__ == "__main__":
    status = ensure_ffmpeg(allow_download=True)
    print("FFmpeg Status:", status)
    print("FFmpeg Version:", get_ffmpeg_version(status.get("ffmpeg")))
