"""Automated unit tests for UVExtractor core logic and native helpers."""

import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import storage
from core.converter import (
    AUDIO_PRESETS,
    YouTubeAudioConverter,
    _cleanup_intermediate_files,
    _supports_embed_thumbnail,
    _ytm_innertube_search,
    apply_custom_metadata,
    clean_ansi_text,
    clean_youtube_url,
    extract_playlist_only_url,
    extract_video_only_url,
    format_friendly_error,
    is_compound_url,
    is_http_403_error,
    is_transient_network_error,
    parse_timecode,
    parse_url_list,
    search_youtube_music,
)
from native import native_bridge
from native.native_bridge import clean_youtube_title, sanitize_filename, verify_audio_format


class TestUrlUtilities(unittest.TestCase):
    def test_clean_youtube_url_strips_tracking_params(self):
        self.assertEqual(
            clean_youtube_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ&si=abc123&feature=share"),
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        )
        self.assertEqual(
            clean_youtube_url("https://youtu.be/dQw4w9WgXcQ?si=xyz999"),
            "https://youtu.be/dQw4w9WgXcQ",
        )

    def test_compound_url_detection_and_extraction(self):
        compound = "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PL12345&index=2"
        self.assertTrue(is_compound_url(compound))
        self.assertEqual(extract_video_only_url(compound), "https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        self.assertEqual(extract_playlist_only_url(compound), "https://www.youtube.com/playlist?list=PL12345")
        self.assertFalse(is_compound_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ"))

    def test_parse_url_list_filters_comments_and_duplicates(self):
        content = """
        # comment line
        https://youtu.be/dQw4w9WgXcQ?si=abc
        https://youtu.be/dQw4w9WgXcQ?si=def
        https://www.youtube.com/watch?v=jNQXAC9IVRw
        """
        urls = parse_url_list(content)
        self.assertEqual(
            urls,
            [
                "https://youtu.be/dQw4w9WgXcQ",
                "https://www.youtube.com/watch?v=jNQXAC9IVRw",
            ],
        )


class TestTimecodeAndFilename(unittest.TestCase):
    def test_parse_timecode_formats(self):
        self.assertEqual(parse_timecode("30"), 30.0)
        self.assertEqual(parse_timecode("01:30"), 90.0)
        self.assertEqual(parse_timecode("1:02:03"), 3723.0)
        self.assertIsNone(parse_timecode(""))
        self.assertIsNone(parse_timecode("invalid"))
        self.assertIsNone(parse_timecode("-5"))

    def test_sanitize_filename_windows_rules(self):
        self.assertEqual(sanitize_filename("CON"), "_CON")
        self.assertEqual(sanitize_filename("nul"), "_nul")
        self.assertEqual(sanitize_filename("COM1"), "_COM1")
        self.assertEqual(sanitize_filename("My Song...   "), "My Song")
        self.assertEqual(sanitize_filename('Bad:/\\*?"<>|Name'), "BadName")
        self.assertEqual(len(sanitize_filename("A" * 220)), 150)


class TestErrorsAndPresets(unittest.TestCase):
    def test_ansi_cleaning(self):
        raw = "\x1b[0;31mERROR: Something failed\x1b[0m"
        self.assertEqual(clean_ansi_text(raw), "Something failed")

    def test_error_classification_and_friendly_messages(self):
        dns_err = "Failed to resolve 'www.youtube.com' ([Errno 11001] getaddrinfo failed)"
        self.assertTrue(is_transient_network_error(dns_err))
        self.assertIn("DNS lookup failed", format_friendly_error(dns_err))

        err_403 = "unable to download video data: HTTP Error 403: Forbidden"
        self.assertTrue(is_http_403_error(err_403))
        self.assertIn("403", format_friendly_error(err_403))

        self.assertFalse(is_transient_network_error("Video unavailable"))
        self.assertFalse(is_http_403_error("Video unavailable"))

    def test_presets_schema_and_thumbnail_rules(self):
        for key, preset in AUDIO_PRESETS.items():
            for field in ("name", "short_label", "description", "button_label", "ext", "codec"):
                self.assertIn(field, preset, f"Missing {field} in preset {key}")
        self.assertTrue(_supports_embed_thumbnail(AUDIO_PRESETS["mp3_vbr0"]))
        self.assertTrue(_supports_embed_thumbnail(AUDIO_PRESETS["m4a_aac"]))
        self.assertFalse(_supports_embed_thumbnail(AUDIO_PRESETS["wav"]))


class TestConverterSafety(unittest.TestCase):
    def test_cleanup_preserves_preexisting_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            preexisting = os.path.join(tmp, "keep_me.webm")
            with open(preexisting, "wb") as f:
                f.write(b"old")
            before = {os.path.normcase(os.path.abspath(preexisting))}

            final_mp3 = os.path.join(tmp, "Artist - Song.mp3")
            raw_webm = os.path.join(tmp, "Song [Official].webm")
            raw_webp = os.path.join(tmp, "Song [Official].webp")
            tmp_part = os.path.join(tmp, "Song [Official].webm.part")
            for p in (final_mp3, raw_webm, raw_webp, tmp_part):
                with open(p, "wb") as f:
                    f.write(b"data")

            removed = _cleanup_intermediate_files(tmp, [final_mp3], before, [raw_webm])
            self.assertEqual(removed, 3)
            self.assertEqual(set(os.listdir(tmp)), {"keep_me.webm", "Artist - Song.mp3"})

    def test_download_fails_fast_when_ffmpeg_missing(self):
        conv = YouTubeAudioConverter()
        missing = {
            "available": False,
            "ffprobe_available": False,
            "fully_available": False,
            "ffmpeg": None,
            "ffprobe": None,
            "directory": "",
        }
        with tempfile.TemporaryDirectory() as tmp:
            with patch("core.converter.ensure_ffmpeg", return_value=missing):
                res = conv.download("https://www.youtube.com/watch?v=jNQXAC9IVRw", tmp, preset_key="mp3_vbr0")
            self.assertFalse(res["success"])
            self.assertIn("ffmpeg", res["error"].lower())
            self.assertEqual(os.listdir(tmp), [])

    def test_get_info_retries_dns_with_ipv4_fallback(self):
        attempts = []

        def fake_ydl(opts):
            attempts.append(opts.get("source_address"))
            m = MagicMock()
            m.__enter__.return_value = m
            if len(attempts) == 1:
                m.extract_info.side_effect = Exception("[Errno 11001] getaddrinfo failed")
            else:
                m.extract_info.return_value = {
                    "id": "jNQXAC9IVRw",
                    "title": "Test - Track",
                    "uploader": "Test",
                    "duration": 19,
                    "formats": [{"vcodec": "none", "acodec": "opus", "abr": 128, "asr": 48000}],
                }
            return m

        conv = YouTubeAudioConverter()
        with patch("core.converter.yt_dlp.YoutubeDL", side_effect=fake_ydl), patch("core.converter.time.sleep"):
            res = conv.get_info("https://www.youtube.com/watch?v=jNQXAC9IVRw", force_single=True)
        self.assertTrue(res["success"])
        self.assertEqual(attempts, [None, "0.0.0.0"])

    def test_download_retries_403_with_fallback_client(self):
        seen_clients = []
        conv = YouTubeAudioConverter()
        ready_ff = {
            "available": True,
            "ffprobe_available": True,
            "fully_available": True,
            "ffmpeg": "ffmpeg",
            "ffprobe": "ffprobe",
            "directory": "",
        }
        with tempfile.TemporaryDirectory() as tmp:
            def fake_ydl(opts):
                clients = opts.get("extractor_args", {}).get("youtube", {}).get("player_client")
                seen_clients.append(clients)
                m = MagicMock()
                m.__enter__.return_value = m
                if len(seen_clients) == 1:
                    m.extract_info.side_effect = Exception("HTTP Error 403: Forbidden")
                else:
                    out_mp3 = os.path.join(tmp, "Recovered.mp3")
                    with open(out_mp3, "wb") as f:
                        f.write(b"ID3" + b"\x00" * 64)
                    m.extract_info.return_value = {
                        "title": "Recovered",
                        "uploader": "Artist",
                        "requested_downloads": [{"filepath": out_mp3}],
                    }
                return m

            with patch("core.converter.ensure_ffmpeg", return_value=ready_ff), \
                 patch("core.converter.yt_dlp.YoutubeDL", side_effect=fake_ydl), \
                 patch("core.converter.time.sleep"), \
                 patch("core.converter.apply_custom_metadata", side_effect=lambda p, *a, **kw: p):
                res = conv.download("https://www.youtube.com/watch?v=jNQXAC9IVRw", tmp, preset_key="mp3_vbr0")
            self.assertTrue(res["success"])
            self.assertEqual(seen_clients, [None, ["android_vr", "android", "tv"]])


class TestSearchAndNativeHelpers(unittest.TestCase):
    def test_search_empty_query(self):
        res = search_youtube_music("   ")
        self.assertFalse(res["success"])
        self.assertIn("empty", res["error"].lower())

    def test_innertube_search_parses_songs_and_deduplicates(self):
        sample_payload = {
            "contents": {
                "items": [
                    {
                        "musicResponsiveListItemRenderer": {
                            "playlistItemData": {"videoId": "vid1"},
                            "flexColumns": [
                                {"musicResponsiveListItemFlexColumnRenderer": {"text": {"runs": [{"text": "Track One"}]}}},
                                {"musicResponsiveListItemFlexColumnRenderer": {"text": {"runs": [{"text": "Song • Artist A • Album X • 3:45"}]}}},
                            ],
                            "thumbnail": {"musicThumbnailRenderer": {"thumbnail": {"thumbnails": [{"url": "https://img/small.jpg"}, {"url": "https://img/big.jpg"}]}}},
                        }
                    },
                    {
                        "musicResponsiveListItemRenderer": {
                            "playlistItemData": {"videoId": "vid1"},
                            "flexColumns": [
                                {"musicResponsiveListItemFlexColumnRenderer": {"text": {"runs": [{"text": "Duplicate"}]}}},
                                {"musicResponsiveListItemFlexColumnRenderer": {"text": {"runs": [{"text": "Artist A • 3:45"}]}}},
                            ],
                        }
                    },
                    {
                        "musicResponsiveListItemRenderer": {
                            "playlistItemData": {"videoId": "vid2"},
                            "flexColumns": [
                                {"musicResponsiveListItemFlexColumnRenderer": {"text": {"runs": [{"text": "Live Session"}]}}},
                                {"musicResponsiveListItemFlexColumnRenderer": {"text": {"runs": [{"text": "Channel B • 1.2M views • 4:10"}]}}},
                            ],
                        }
                    },
                ]
            }
        }
        fake_resp = MagicMock()
        fake_resp.raise_for_status.return_value = None
        fake_resp.json.return_value = sample_payload

        with patch("requests.post", return_value=fake_resp):
            songs = _ytm_innertube_search("test", mode="songs", max_results=10)

        self.assertEqual(len(songs), 2)
        self.assertEqual(songs[0]["id"], "vid1")
        self.assertEqual(songs[0]["title"], "Track One")
        self.assertEqual(songs[0]["artist"], "Artist A")
        self.assertEqual(songs[0]["album"], "Album X")
        self.assertEqual(songs[0]["duration_str"], "3:45")
        self.assertEqual(songs[0]["thumbnail"], "https://img/big.jpg")
        self.assertEqual(songs[1]["views_str"], "1.2M views")

    def test_search_falls_back_to_ytdlp_when_innertube_fails(self):
        fallback_items = [{"id": "abc", "title": "Fallback Song", "artist": "Artist", "url": "https://www.youtube.com/watch?v=abc"}]
        with patch("core.converter._ytm_innertube_search", side_effect=RuntimeError("boom")), \
             patch("core.converter._ytdlp_flat_search", return_value=fallback_items) as mock_fb:
            res = search_youtube_music("my track", mode="songs", max_results=5)
        self.assertTrue(res["success"])
        self.assertEqual(res["source"], "ytsearch_fallback")
        self.assertEqual(res["items"], fallback_items)
        mock_fb.assert_called_once_with("my track official audio", max_results=5)

    def test_clean_youtube_title_native_and_python_fallback(self):
        for force_python in (False, True):
            ctx = patch.object(native_bridge, "_has_c_lib", False) if force_python else patch.object(native_bridge, "_has_c_lib", native_bridge._has_c_lib)
            with ctx:
                art, tit = clean_youtube_title("Artist Name - Great Song (Official Music Video) [HD]", "ArtistVEVO")
                self.assertEqual(art, "Artist Name")
                self.assertEqual(tit, "Great Song")

                art2, tit2 = clean_youtube_title("Solo Track [Official Audio] ()", "Singer - Topic")
                self.assertEqual(art2, "Singer")
                self.assertEqual(tit2, "Solo Track")

    def test_verify_audio_format_magic_bytes(self):
        samples = {
            "a.mp3": (b"ID3\x03\x00\x00\x00\x00\x00\x00" + b"\x00" * 16, "mp3"),
            "b.ogg": (b"OggS\x00\x02" + b"\x00" * 16, "opus"),
            "c.m4a": (b"\x00\x00\x00\x18ftypM4A \x00\x00\x00\x00", "m4a"),
            "d.flac": (b"fLaC\x00\x00\x00\x22" + b"\x00" * 16, "flac"),
            "e.wav": (b"RIFF\x24\x00\x00\x00WAVEfmt ", "wav"),
            "f.bin": (b"not audio header bytes", "unknown"),
        }
        with tempfile.TemporaryDirectory() as tmp:
            for fname, (payload, expected) in samples.items():
                p = os.path.join(tmp, fname)
                with open(p, "wb") as f:
                    f.write(payload)
                self.assertEqual(verify_audio_format(p), expected, f"Mismatch for {fname}")
                with patch.object(native_bridge, "_has_c_lib", False):
                    self.assertEqual(verify_audio_format(p), expected, f"Python fallback mismatch for {fname}")

    def test_apply_custom_metadata_templates_and_year_tag(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "raw.mp3")
            with open(src, "wb") as f:
                f.write(b"ID3" + b"\x00" * 32)

            recorded_cmds = []

            def fake_run(cmd, **kwargs):
                recorded_cmds.append(cmd)
                out_tmp = cmd[-1]
                with open(out_tmp, "wb") as f:
                    f.write(b"ID3" + b"\x00" * 64)
                m = MagicMock()
                m.returncode = 0
                return m

            with patch("core.converter.subprocess.run", side_effect=fake_run):
                out1 = apply_custom_metadata(
                    src,
                    {"artist": "Daft Punk", "title": "One More Time", "album": "Discovery", "year": "2001"},
                    ffmpeg_exe="ffmpeg",
                    filename_template="{artist} - {title} ({year})",
                )
            self.assertEqual(os.path.basename(out1), "Daft Punk - One More Time (2001).mp3")
            self.assertIn("date=2001", recorded_cmds[0])

            with patch("core.converter.subprocess.run", side_effect=fake_run):
                out2 = apply_custom_metadata(
                    out1,
                    {"artist": "Daft Punk", "title": "One More Time"},
                    ffmpeg_exe="ffmpeg",
                    filename_template="{title}",
                )
            self.assertEqual(os.path.basename(out2), "One More Time.mp3")

    def test_apply_custom_metadata_keeps_original_on_ffmpeg_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "orig.mp3")
            with open(src, "wb") as f:
                f.write(b"ID3" + b"ORIGINAL")

            fail_res = MagicMock()
            fail_res.returncode = 1
            with patch("core.converter.subprocess.run", return_value=fail_res):
                out = apply_custom_metadata(src, {"artist": "A", "title": "B"}, ffmpeg_exe="ffmpeg")
            self.assertEqual(out, src)
            self.assertTrue(os.path.isfile(src))
            with open(src, "rb") as f:
                self.assertEqual(f.read(), b"ID3" + b"ORIGINAL")

    def test_download_batch_stops_promptly_when_cancelled(self):
        import time as _t
        conv = YouTubeAudioConverter()
        calls = []

        def fake_download(url, *args, **kwargs):
            calls.append(url)
            conv.cancel()
            return {"success": True, "files": []}

        start = _t.monotonic()
        with patch.object(conv, "download", side_effect=fake_download):
            res = conv.download_batch(
                ["https://youtu.be/aaa", "https://youtu.be/bbb"],
                output_dir=tempfile.gettempdir(),
            )
        elapsed = _t.monotonic() - start
        self.assertFalse(res["success"])
        self.assertEqual(calls, ["https://youtu.be/aaa"])
        self.assertLess(elapsed, 0.8)


class TestStorageRoundTrip(unittest.TestCase):
    def test_settings_and_history_persistence(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(storage, "get_app_data_dir", return_value=tmp):
                s = storage.load_settings()
                s["preset_key"] = "flac"
                self.assertTrue(storage.save_settings(s))
                self.assertEqual(storage.load_settings()["preset_key"], "flac")

                entry = storage.build_history_entry(
                    os.path.join(tmp, "song.mp3"),
                    artist="Artist",
                    title="Song",
                    preset="mp3_vbr0",
                    source_url="https://www.youtube.com/watch?v=jNQXAC9IVRw",
                )
                self.assertTrue(storage.save_history([entry]))
                loaded = storage.load_history()
                self.assertEqual(len(loaded), 1)
                self.assertEqual(loaded[0]["source_url"], "https://www.youtube.com/watch?v=jNQXAC9IVRw")
                # Confirm atomic writes leave no stray temp files
                self.assertEqual(sorted(os.listdir(tmp)), ["history.json", "settings.json"])


if __name__ == "__main__":
    unittest.main()
