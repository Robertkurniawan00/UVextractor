import os
import sys
import subprocess
import shutil
import tempfile

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_NAME = "UVExtractor"
APP_VERSION = "1.1.0"
APP_VERSION_TUPLE = (1, 1, 0, 0)


def _create_windows_version_file() -> str:
    """Creates a temporary PyInstaller VSVersionInfo file for Windows PE metadata."""
    ver_str = f"{APP_VERSION_TUPLE[0]}.{APP_VERSION_TUPLE[1]}.{APP_VERSION_TUPLE[2]}.{APP_VERSION_TUPLE[3]}"
    content = f"""VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={APP_VERSION_TUPLE},
    prodvers={APP_VERSION_TUPLE},
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable(
        '040904B0',
        [
          StringStruct('CompanyName', 'Robert Kurniawan'),
          StringStruct('FileDescription', 'UVExtractor - YouTube Audio Extractor'),
          StringStruct('FileVersion', '{ver_str}'),
          StringStruct('InternalName', '{PROJECT_NAME}'),
          StringStruct('OriginalFilename', '{PROJECT_NAME}.exe'),
          StringStruct('ProductName', '{PROJECT_NAME}'),
          StringStruct('ProductVersion', '{APP_VERSION}')
        ]
      )
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""
    fd, path = tempfile.mkstemp(prefix="uvextractor_ver_", suffix=".txt")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(content)
    return path


def _pkg_version(name: str) -> str:
    try:
        from importlib.metadata import version
        return version(name)
    except Exception:
        return "unknown"


def build():
    print("==================================================")
    print(f"      {PROJECT_NAME} v{APP_VERSION} - Build Standalone EXE")
    print("==================================================")

    # 1. Ensure native C & C++ binaries are compiled
    c_dll = os.path.join(BASE_DIR, "native", "title_cleaner.dll")
    cpp_exe = os.path.join(BASE_DIR, "native", "audio_probe.exe")
    if not os.path.isfile(c_dll) or not os.path.isfile(cpp_exe):
        print("[INFO] Compiling native C DLL and C++ Audio Probe...")
        bat_file = os.path.join(BASE_DIR, "native", "build_native.bat")
        subprocess.run(["cmd", "/c", bat_file], cwd=os.path.join(BASE_DIR, "native"), check=True)
        if not os.path.isfile(c_dll) or not os.path.isfile(cpp_exe):
            print("[ERROR] Native build finished without producing required binaries.")
            return False

    # 2. Locate FFmpeg & FFprobe binaries
    from core.ffmpeg_setup import ensure_ffmpeg, get_ffmpeg_version
    ff_info = ensure_ffmpeg(allow_download=True)
    ffmpeg_exe = ff_info.get("ffmpeg")
    ffprobe_exe = ff_info.get("ffprobe")
    if not ffmpeg_exe or not os.path.isfile(ffmpeg_exe):
        print("[ERROR] FFmpeg binary not found! Install 'static-ffmpeg' or add ffmpeg to PATH before building.")
        return False
    if not ffprobe_exe or not os.path.isfile(ffprobe_exe):
        print("[ERROR] FFprobe binary not found! Install 'static-ffmpeg' or add ffprobe to PATH before building.")
        return False

    print(f"[INFO] yt-dlp     : {_pkg_version('yt-dlp')}")
    print(f"[INFO] yt-dlp-ejs : {_pkg_version('yt-dlp-ejs')}")
    print(f"[INFO] mutagen    : {_pkg_version('mutagen')}")
    print(f"[INFO] FFmpeg     : {get_ffmpeg_version(ffmpeg_exe)}")

    icon_path = os.path.join(BASE_DIR, "assets", "app.ico")
    version_file = _create_windows_version_file() if sys.platform.startswith("win") else ""

    cmd = [
        sys.executable, "-m", "PyInstaller",
        f"--name={PROJECT_NAME}",
        "--windowed",
        "--onefile",
        "--clean",
        "--noconfirm",
        "--collect-all=yt_dlp",
        "--collect-all=yt_dlp_ejs",
        "--collect-all=mutagen",
        "--hidden-import=PyQt6.QtCore",
        "--hidden-import=PyQt6.QtGui",
        "--hidden-import=PyQt6.QtWidgets",
        "--hidden-import=PyQt6.QtMultimedia",
        "--hidden-import=PyQt6.QtSvg",
        f"--add-binary={c_dll};native",
        f"--add-binary={cpp_exe};native",
        f"--add-data={os.path.join(BASE_DIR, 'assets')};assets",
    ]

    if version_file:
        cmd.append(f"--version-file={version_file}")

    if os.path.isfile(icon_path):
        cmd.append(f"--icon={icon_path}")
        print(f"[ICON] Bundling application icon: {icon_path}")

    cmd.append(f"--add-binary={ffmpeg_exe};.")
    print(f"[FFmpeg] Bundling FFmpeg binary: {ffmpeg_exe}")
    cmd.append(f"--add-binary={ffprobe_exe};.")
    print(f"[FFprobe] Bundling FFprobe binary: {ffprobe_exe}")

    cmd.append(os.path.join(BASE_DIR, "app.py"))

    print("\nRunning PyInstaller packaging... Please wait.")
    try:
        subprocess.run(cmd, cwd=BASE_DIR, check=True)
    finally:
        if version_file and os.path.isfile(version_file):
            try:
                os.remove(version_file)
            except Exception:
                pass

    dist_file = os.path.join(BASE_DIR, "dist", f"{PROJECT_NAME}.exe")
    root_file = os.path.join(BASE_DIR, f"{PROJECT_NAME}.exe")

    if os.path.exists(dist_file):
        # Move to root directory for 1-click execution
        try:
            shutil.copy2(dist_file, root_file)
        except PermissionError:
            print(f"[ERROR] Cannot overwrite {root_file}. Close any running {PROJECT_NAME}.exe and try again.")
            return False

        # Clean up temporary build artifacts
        for tmp_dir in (os.path.join(BASE_DIR, "build"), os.path.join(BASE_DIR, "dist")):
            if os.path.isdir(tmp_dir):
                shutil.rmtree(tmp_dir, ignore_errors=True)

        spec_file = os.path.join(BASE_DIR, f"{PROJECT_NAME}.spec")
        if os.path.isfile(spec_file):
            try:
                os.remove(spec_file)
            except Exception:
                pass

        file_size_mb = os.path.getsize(root_file) / (1024 * 1024)
        print("==================================================")
        print("[SUCCESS] Executable built successfully:")
        print(f"[FILE] : {root_file}")
        print(f"[SIZE] : {file_size_mb:.2f} MB")
        print("==================================================")
        return True
    else:
        print("[ERROR] Build failed: Output executable not found in dist.")
        return False

if __name__ == "__main__":
    success = build()
    sys.exit(0 if success else 1)
