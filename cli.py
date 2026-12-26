import os
import sys
import shutil
import argparse

# Ensure UTF-8 encoding in Windows console
if sys.platform.startswith("win"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from core.converter import (
    AUDIO_PRESETS,
    YouTubeAudioConverter,
    clean_ansi_text,
    clean_youtube_url,
    format_friendly_error,
    is_compound_url,
    parse_url_list,
    search_youtube_music,
)
from core.ffmpeg_setup import ensure_ffmpeg
from native.native_bridge import inspect_audio_fidelity

# ANSI Colors
CYAN = "\033[96m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"
BOLD = "\033[1m"
RESET = "\033[0m"

TEMPLATE_MAP = {
    "artist-title": "{artist} - {title}",
    "title": "{title}",
    "artist-title-year": "{artist} - {title} ({year})",
}


def print_banner():
    print(f"{BOLD}YouXtractor CLI{RESET}\n")


def progress_bar(data):
    stage = data.get("stage")
    if stage == "downloading":
        pct = data.get("percent", 0)
        speed = data.get("speed_str", "N/A")
        eta = data.get("eta_str", "00:00")
        bar_len = 25
        filled = int(bar_len * pct / 100)
        bar = "=" * filled + "-" * (bar_len - filled)
        sys.stdout.write(f"\r[{bar}] {pct:5.1f}% | {speed:>9} | ETA {eta}")
        sys.stdout.flush()
    elif stage == "retrying":
        sys.stdout.write(f"\n{YELLOW}[RETRY] {data.get('message', 'Switching fallback client...')}{RESET}\n")
        sys.stdout.flush()
    elif stage == "converting":
        sys.stdout.write(f"\n{YELLOW}[CONVERT] {data.get('message', 'Processing with FFmpeg...')}{RESET}\n")
        sys.stdout.flush()
    elif stage == "tagging":
        sys.stdout.write(f"{CYAN}[TAG] {data.get('message', 'Writing metadata...')}{RESET}\n")
        sys.stdout.flush()


def _analyze_spectrogram(audio_path: str):
    ff_info = ensure_ffmpeg()
    ff_bin = ff_info.get("ffmpeg")
    if not ff_bin:
        print(f"{RED}[ERROR] FFmpeg is not available for spectrogram analysis.{RESET}")
        return
    spec_res = inspect_audio_fidelity(audio_path, color_palette="magma", ffmpeg_bin=ff_bin)
    if spec_res.get("success"):
        spec_img = os.path.splitext(audio_path)[0] + "_spectrogram.png"
        shutil.copyfile(spec_res["spectrogram_image"], spec_img)
        print(f"   File        : {os.path.basename(audio_path)}")
        print(f"   Spectrogram : {spec_img}")
        print(f"   Cutoff      : {spec_res.get('cutoff_str')}")
        print(f"   Status      : {spec_res.get('badge')}")
        print(f"   Verdict     : {spec_res.get('verdict')}\n")
    else:
        print(f"{RED}[ERROR] Spectrogram failed: {spec_res.get('error')}{RESET}")


def main():
    parser = argparse.ArgumentParser(
        description="YouXtractor - Audio Extractor & YouTube Music Search CLI"
    )
    parser.add_argument("url", nargs="?", help="YouTube URL, .txt batch file, or local audio file for spectrogram")
    parser.add_argument("--search", "-q", default=None, help="Search YouTube Music and pick a track to convert")
    parser.add_argument("--mode", choices=["songs", "videos", "all"], default="songs", help="Search filter mode (default: songs)")
    parser.add_argument("--batch", "-b", default=None, help="Path to .txt file containing YouTube URLs")
    parser.add_argument("--preset", choices=list(AUDIO_PRESETS.keys()), default="mp3_vbr0", help="Audio preset (default: mp3_vbr0)")
    parser.add_argument("--output", "-o", default=os.path.join(os.path.expanduser("~"), "Music", "YouXtractor"), help="Output directory")
    parser.add_argument("--cookies", type=str, default=None, help="Browser cookies (chrome, edge, firefox, brave) or cookies.txt path")
    parser.add_argument("--normalize", "-n", action="store_true", help="Enable EBU R128 loudness normalization (-14 LUFS)")
    parser.add_argument("--no-clean", action="store_true", help="Disable automatic YouTube title cleaning")
    parser.add_argument("--no-artwork", action="store_true", help="Disable cover artwork embedding")
    parser.add_argument("--skip-existing", action="store_true", help="Skip downloading files that already exist")
    parser.add_argument("--template", choices=list(TEMPLATE_MAP.keys()), default="artist-title", help="Filename template")
    parser.add_argument("--clip-start", default=None, help="Trim start time (SS, MM:SS, or HH:MM:SS)")
    parser.add_argument("--clip-end", default=None, help="Trim end time (SS, MM:SS, or HH:MM:SS)")
    parser.add_argument("--playlist", action="store_true", help="Download entire playlist for compound URLs")
    parser.add_argument("--spectrogram", "-s", action="store_true", help="Generate spectrogram PNG after conversion")
    parser.add_argument("--artist", default=None, help="Custom Artist tag")
    parser.add_argument("--title", default=None, help="Custom Title tag")
    parser.add_argument("--album", default=None, help="Custom Album tag")

    args = parser.parse_args()
    print_banner()

    batch_file = args.batch
    url_input = args.url
    filename_template = TEMPLATE_MAP[args.template]

    # Mode: YouTube Music Search
    if args.search:
        print(f"{CYAN}[SEARCH]{RESET} {args.search} ({args.mode})...")
        s_res = search_youtube_music(args.search, mode=args.mode, max_results=10)
        if not s_res.get("success") or not s_res.get("items"):
            print(f"{RED}[ERROR]{RESET} {s_res.get('friendly_error') or s_res.get('error') or 'No results found.'}")
            return
        items = s_res["items"]
        for i, it in enumerate(items, 1):
            dur = f"[{it['duration_str']}]" if it.get("duration_str") else ""
            meta = f"{it.get('artist', '')}"
            if it.get("album"):
                meta += f" · {it['album']}"
            print(f"  {BOLD}[{i}]{RESET} {it.get('title')} {YELLOW}{dur}{RESET}\n      {meta}")
        try:
            pick = input(f"\nPick track [1-{len(items)}] (Enter to cancel): ").strip()
            if not pick:
                return
            idx = int(pick) - 1
            if not (0 <= idx < len(items)):
                print(f"{RED}[ERROR] Invalid selection.{RESET}")
                return
            url_input = items[idx]["url"]
        except (ValueError, KeyboardInterrupt):
            print("\nCancelled.")
            return

    # Mode: Local audio spectrogram inspection
    if url_input and os.path.isfile(url_input) and url_input.lower().endswith((".mp3", ".flac", ".wav", ".m4a", ".opus", ".ogg")):
        print(f"{CYAN}[ANALYSIS]{RESET} {url_input}")
        _analyze_spectrogram(url_input)
        return

    # Mode: .txt batch file passed positionally
    if url_input and os.path.isfile(url_input) and url_input.lower().endswith(".txt"):
        batch_file = url_input
        url_input = None

    # Interactive prompt if no arguments passed
    if not batch_file and not url_input:
        print(f"{BOLD}Select Mode:{RESET}")
        print("  [1] Single Track / Playlist URL")
        print("  [2] Search YouTube Music")
        print("  [3] Batch Queue from .txt File")
        try:
            mode_choice = input("Choice [1/2/3] (Default 1): ").strip()
            if mode_choice == "2":
                q = input(f"{BOLD}Search query: {RESET}").strip()
                if not q:
                    return
                s_res = search_youtube_music(q, mode=args.mode, max_results=10)
                items = s_res.get("items") or []
                if not s_res.get("success") or not items:
                    print(f"{RED}[ERROR]{RESET} {s_res.get('friendly_error') or 'No results found.'}")
                    return
                for i, it in enumerate(items, 1):
                    dur = f"[{it['duration_str']}]" if it.get("duration_str") else ""
                    print(f"  [{i}] {it.get('title')} — {it.get('artist')} {YELLOW}{dur}{RESET}")
                pick = input(f"Pick [1-{len(items)}]: ").strip()
                idx = int(pick) - 1
                if not (0 <= idx < len(items)):
                    return
                url_input = items[idx]["url"]
            elif mode_choice == "3":
                txt_path = input("Path to .txt file: ").strip().strip('"')
                if os.path.isfile(txt_path):
                    batch_file = txt_path
                else:
                    print(f"{RED}[ERROR] File not found: {txt_path}{RESET}")
                    return
            else:
                url_input = input(f"{BOLD}YouTube URL: {RESET}").strip()
        except (ValueError, KeyboardInterrupt):
            print("\nCancelled.")
            return

    converter = YouTubeAudioConverter()
    if not converter.ffmpeg_info.get("fully_available"):
        print(f"{RED}[ERROR] FFmpeg/FFprobe missing. Install via: winget install Gyan.FFmpeg{RESET}")
        return

    output_dir = os.path.abspath(args.output)
    preset_choice = args.preset

    # --- Batch Download ---
    if batch_file:
        if not os.path.isfile(batch_file):
            print(f"{RED}[ERROR] Batch file not found: {batch_file}{RESET}")
            return
        with open(batch_file, "r", encoding="utf-8", errors="ignore") as f:
            urls = parse_url_list(f.read())
        if not urls:
            print(f"{RED}[ERROR] No valid URLs found in: {batch_file}{RESET}")
            return

        print(f"{GREEN}[OK]{RESET} Loaded {len(urls)} URL(s) from {batch_file}")
        print(f"Preset: {AUDIO_PRESETS[preset_choice]['name']}")
        print(f"Output: {output_dir}\n")

        def item_progress_cb(idx, data):
            stage = data.get("stage")
            if stage == "starting":
                print(f"\n{CYAN}[{idx+1}/{len(urls)}] Starting...{RESET}")
            elif stage in ("downloading", "retrying", "converting", "tagging"):
                progress_bar(data)
            elif stage == "completed":
                print(f"{GREEN}[OK] [{idx+1}/{len(urls)}] Done.{RESET}")
            elif stage == "error":
                print(f"{RED}[ERROR] [{idx+1}/{len(urls)}] {clean_ansi_text(data.get('error'))}{RESET}")

        def overall_cb(data):
            print(f"\n{BOLD}Queue {data.get('current_index')}/{data.get('total_items')} ({data.get('overall_percent'):.0f}%){RESET}")

        res = converter.download_batch(
            urls=urls,
            output_dir=output_dir,
            preset_key=preset_choice,
            item_callback=item_progress_cb,
            overall_callback=overall_cb,
            log_callback=lambda msg: None,
            browser_cookies=args.cookies,
            normalize=args.normalize,
            auto_clean_tags=not args.no_clean,
            embed_artwork=not args.no_artwork,
            filename_template=filename_template,
            skip_existing=args.skip_existing,
        )
        print(f"\n{GREEN}[OK] Batch complete: {len(res.get('downloaded_files', []))} track(s) saved to {output_dir}{RESET}")
        return

    # --- Single Video / Direct Playlist ---
    if not url_input:
        print(f"{RED}[ERROR] URL cannot be empty.{RESET}")
        return

    url_input = clean_youtube_url(url_input)
    is_comp = is_compound_url(url_input)
    force_single = (not args.playlist) if is_comp else False

    print(f"{CYAN}[INFO]{RESET} Inspecting stream...")
    info = converter.get_info(url_input, browser_cookies=args.cookies, force_single=force_single)
    if not info.get("success"):
        print(f"{RED}[ERROR]{RESET} {info.get('friendly_error') or format_friendly_error(info.get('error', ''))}")
        return

    if info.get("is_playlist"):
        print(f"{GREEN}[OK] Playlist:{RESET} {info.get('title')} ({info.get('count')} tracks)")
    else:
        print(f"{GREEN}[OK] Track:{RESET} {info.get('title')}")
        print(f"  Channel : {info.get('uploader')} | {info.get('duration_str')}")
        print(f"  Source  : {info.get('src_codec', '').upper()} ~{info.get('src_bitrate')} kbps ({info.get('src_samplerate')} Hz)")

    print(f"  Preset  : {AUDIO_PRESETS[preset_choice]['name']}")
    print(f"  Output  : {output_dir}\n")

    custom_tags = {}
    if args.title:
        custom_tags["title"] = args.title
    if args.artist:
        custom_tags["artist"] = args.artist
    if args.album:
        custom_tags["album"] = args.album

    result = converter.download(
        url=url_input,
        output_dir=output_dir,
        preset_key=preset_choice,
        progress_callback=progress_bar,
        log_callback=lambda msg: None,
        browser_cookies=args.cookies,
        normalize=args.normalize,
        custom_tags=custom_tags if custom_tags else None,
        auto_clean_tags=not args.no_clean,
        force_single=force_single,
        embed_artwork=not args.no_artwork,
        filename_template=filename_template,
        skip_existing=args.skip_existing,
        clip_start=args.clip_start,
        clip_end=args.clip_end,
    )

    if result.get("success"):
        print(f"\n{GREEN}[OK] Saved:{RESET}")
        for f in result.get("files", []):
            print(f"   -> {f}")
        if args.spectrogram:
            print(f"\n{CYAN}[ANALYSIS]{RESET}")
            for f in result.get("files", []):
                _analyze_spectrogram(f)
    else:
        print(f"\n{RED}[ERROR]{RESET} {result.get('friendly_error') or format_friendly_error(result.get('error', ''))}")


if __name__ == "__main__":
    main()
