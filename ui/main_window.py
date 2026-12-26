"""
UVExtractor - Modern Sidebar Main Window.
Views: Extract, Search, Batch Queue, Library, Settings.
"""

import os
import subprocess
import sys

from PyQt6.QtCore import Qt, QThread, QTimer, QSize, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QApplication, QButtonGroup, QComboBox, QFileDialog, QFrame,
    QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMainWindow, QPlainTextEdit, QProgressBar,
    QPushButton, QScrollArea,
    QStackedWidget, QTableWidget, QTableWidgetItem, QTextEdit,
    QVBoxLayout, QWidget,
)

from core.converter import (
    AUDIO_PRESETS,
    YouTubeAudioConverter,
    _has_mutagen,
    clean_ansi_text,
    clean_youtube_url,
    extract_playlist_only_url,
    format_friendly_error,
    get_ytdlp_version,
    is_compound_url,
    parse_timecode,
    parse_url_list,
    search_youtube_music,
)
from core.ffmpeg_setup import get_ffmpeg_version
from core.storage import (
    DEFAULT_MUSIC_DIR,
    FILENAME_TEMPLATES,
    build_history_entry,
    load_history,
    load_settings,
    save_history,
    save_settings,
)
from ui.components import (
    AudioPlayerWidget,
    HistoryListItem,
    SearchResultItem,
    ToggleSwitch,
    UrlDropFrame,
    VideoPreviewCard,
    ask_confirm,
    show_dialog,
)
from ui.icons import svg_icon, svg_pixmap
from ui.spectrogram_dialog import SpectrogramDialog
from ui.styles import STYLESHEET


def _build_runtime_stylesheet() -> str:
    """Renders crisp chevron PNG for QComboBox::down-arrow and injects into STYLESHEET."""
    import tempfile
    from PyQt6.QtCore import QByteArray, Qt
    from PyQt6.QtGui import QPainter, QPixmap
    from PyQt6.QtSvg import QSvgRenderer

    cache_dir = os.path.join(tempfile.gettempdir(), "uvextractor_ui")
    os.makedirs(cache_dir, exist_ok=True)
    chevron_path = os.path.join(cache_dir, "chevron_down.png")
    if not os.path.isfile(chevron_path):
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24">'
            '<path d="M6 9l6 6 6-6" stroke="#94A3B8" stroke-width="2.4" stroke-linecap="round" '
            'stroke-linejoin="round" fill="none"/></svg>'
        )
        px = QPixmap(24, 24)
        px.fill(Qt.GlobalColor.transparent)
        p = QPainter(px)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        QSvgRenderer(QByteArray(svg.encode("utf-8"))).render(p)
        p.end()
        px.save(chevron_path, "PNG")
    return STYLESHEET.replace("{CHEVRON_PATH}", chevron_path.replace("\\", "/"))

DEFAULT_DOWNLOAD_DIR = DEFAULT_MUSIC_DIR


class SearchWorker(QThread):
    finished = pyqtSignal(int, dict)
    error = pyqtSignal(int, str, str)

    def __init__(self, gen: int, query: str, mode: str = "songs", max_results: int = 15):
        super().__init__()
        self.gen = gen
        self.query = query
        self.mode = mode
        self.max_results = max_results

    def run(self):
        try:
            res = search_youtube_music(self.query, mode=self.mode, max_results=self.max_results)
            if res.get("success"):
                self.finished.emit(self.gen, res)
            else:
                raw_err = clean_ansi_text(res.get("error", "Search failed."))
                friendly = res.get("friendly_error") or format_friendly_error(raw_err)
                self.error.emit(self.gen, raw_err, friendly)
        except Exception as e:
            raw_err = clean_ansi_text(str(e))
            self.error.emit(self.gen, raw_err, format_friendly_error(raw_err))


class FetchInfoWorker(QThread):
    finished = pyqtSignal(dict)
    error = pyqtSignal(str, str)  # (raw_error, friendly_error)

    def __init__(self, converter: YouTubeAudioConverter, url: str, cookies: str, force_single: bool = True):
        super().__init__()
        self.converter = converter
        self.url = url
        self.cookies = cookies
        self.force_single = force_single

    def run(self):
        try:
            res = self.converter.get_info(self.url, self.cookies, force_single=self.force_single)
            if res.get("success"):
                self.finished.emit(res)
            else:
                raw_err = clean_ansi_text(res.get("error", "Failed to retrieve stream metadata."))
                friendly = res.get("friendly_error") or format_friendly_error(raw_err)
                self.error.emit(raw_err, friendly)
        except Exception as e:
            raw_err = clean_ansi_text(str(e))
            self.error.emit(raw_err, format_friendly_error(raw_err))


class DownloadWorker(QThread):
    progress = pyqtSignal(dict)
    log = pyqtSignal(str)
    finished = pyqtSignal(dict)

    def __init__(
        self,
        converter: YouTubeAudioConverter,
        url: str,
        output_dir: str,
        preset: str,
        cookies: str,
        normalize: bool = True,
        custom_tags: dict = None,
        auto_clean: bool = True,
        force_single: bool = True,
        embed_artwork: bool = True,
        filename_template: str = "{artist} - {title}",
        skip_existing: bool = False,
        clip_start: str = "",
        clip_end: str = "",
    ):
        super().__init__()
        self.converter = converter
        self.url = url
        self.output_dir = output_dir
        self.preset = preset
        self.cookies = cookies
        self.normalize = normalize
        self.custom_tags = custom_tags
        self.auto_clean = auto_clean
        self.force_single = force_single
        self.embed_artwork = embed_artwork
        self.filename_template = filename_template
        self.skip_existing = skip_existing
        self.clip_start = clip_start
        self.clip_end = clip_end

    def run(self):
        try:
            res = self.converter.download(
                url=self.url,
                output_dir=self.output_dir,
                preset_key=self.preset,
                progress_callback=lambda d: self.progress.emit(d),
                log_callback=lambda m: self.log.emit(m),
                browser_cookies=self.cookies,
                normalize=self.normalize,
                custom_tags=self.custom_tags,
                auto_clean_tags=self.auto_clean,
                force_single=self.force_single,
                embed_artwork=self.embed_artwork,
                filename_template=self.filename_template,
                skip_existing=self.skip_existing,
                clip_start=self.clip_start or None,
                clip_end=self.clip_end or None,
            )
            self.finished.emit(res)
        except Exception as e:
            self.finished.emit({"success": False, "error": clean_ansi_text(str(e))})


class BatchDownloadWorker(QThread):
    item_progress = pyqtSignal(int, dict)
    overall_progress = pyqtSignal(dict)
    log = pyqtSignal(str)
    finished = pyqtSignal(dict)

    def __init__(
        self,
        converter: YouTubeAudioConverter,
        urls: list,
        output_dir: str,
        preset: str,
        cookies: str,
        normalize: bool = True,
        auto_clean: bool = True,
        embed_artwork: bool = True,
        filename_template: str = "{artist} - {title}",
        skip_existing: bool = False,
    ):
        super().__init__()
        self.converter = converter
        self.urls = urls
        self.output_dir = output_dir
        self.preset = preset
        self.cookies = cookies
        self.normalize = normalize
        self.auto_clean = auto_clean
        self.embed_artwork = embed_artwork
        self.filename_template = filename_template
        self.skip_existing = skip_existing

    def run(self):
        try:
            res = self.converter.download_batch(
                urls=self.urls,
                output_dir=self.output_dir,
                preset_key=self.preset,
                item_callback=lambda idx, d: self.item_progress.emit(idx, d),
                overall_callback=lambda d: self.overall_progress.emit(d),
                log_callback=lambda m: self.log.emit(m),
                browser_cookies=self.cookies,
                normalize=self.normalize,
                auto_clean_tags=self.auto_clean,
                embed_artwork=self.embed_artwork,
                filename_template=self.filename_template,
                skip_existing=self.skip_existing,
            )
            self.finished.emit(res)
        except Exception as e:
            self.finished.emit({"success": False, "error": clean_ansi_text(str(e))})


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("UVExtractor")
        self.resize(1120, 810)
        self.setMinimumSize(960, 700)

        icon_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "app.ico"
        )
        if os.path.isfile(icon_path):
            self.setWindowIcon(QIcon(icon_path))

        self.settings = load_settings()
        self.history_items = load_history()

        self.converter = YouTubeAudioConverter()
        self.current_video_info = None
        self.last_completed_file = ""
        self.info_worker = None
        self.search_worker = None
        self._search_gen = 0
        self.active_search_mode = "songs"
        self.download_worker = None
        self.batch_worker = None
        self.batch_urls = []
        self.batch_failed_urls = []
        self.active_filter_ext = "ALL"

        self.custom_cookie_path = self.settings.get("custom_cookie_path", "")
        if not self.custom_cookie_path or not os.path.isfile(self.custom_cookie_path):
            ws_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            auto_cookie = os.path.join(ws_root, "cookies.txt")
            if os.path.isfile(auto_cookie):
                self.custom_cookie_path = auto_cookie

        self._nav_buttons = []
        self._preset_chips = {}
        self._filter_chips = {}
        self._retired_workers = []
        self._inspecting_key = None
        self._auto_inspect_timer = QTimer(self)
        self._auto_inspect_timer.setSingleShot(True)
        self._auto_inspect_timer.timeout.connect(self.check_url_info)

        self.setStyleSheet(_build_runtime_stylesheet())
        self.init_ui()
        self._apply_saved_settings_to_ui()
        self._rebuild_library_list()
        self._navigate(0)

        # Keyboard shortcuts
        QShortcut(QKeySequence("Ctrl+Return"), self).activated.connect(self._shortcut_start)
        QShortcut(QKeySequence("Ctrl+Enter"), self).activated.connect(self._shortcut_start)
        QShortcut(QKeySequence("Ctrl+K"), self).activated.connect(self._focus_search)
        QShortcut(QKeySequence("Space"), self).activated.connect(self._shortcut_play_pause)

    def _focus_search(self):
        self._navigate(1)
        self.txt_search.setFocus()
        self.txt_search.selectAll()

    def _shortcut_play_pause(self):
        focused = QApplication.focusWidget()
        if isinstance(focused, (QLineEdit, QPlainTextEdit, QTextEdit)):
            return
        if self.audio_player.isVisible():
            self.audio_player.toggle_play()

    def _retire_worker(self, worker):
        if worker and worker.isRunning():
            try:
                worker.finished.disconnect()
            except Exception:
                pass
            self._retired_workers.append(worker)
            worker.finished.connect(
                lambda w=worker: self._retired_workers.remove(w) if w in self._retired_workers else None
            )

    def _shortcut_start(self):
        idx = self.stack.currentIndex()
        if idx == 0 and self.btn_download.isEnabled():
            self.start_download()
        elif idx == 2 and self.btn_batch_start.isEnabled():
            self.start_batch_download()

    # ------------------------------------------------------------------
    # Shell Construction
    # ------------------------------------------------------------------
    def init_ui(self):
        central = QWidget()
        central.setObjectName("CentralCanvas")
        self.setCentralWidget(central)

        root_v = QVBoxLayout(central)
        root_v.setContentsMargins(0, 0, 0, 0)
        root_v.setSpacing(0)

        body_h = QHBoxLayout()
        body_h.setContentsMargins(0, 0, 0, 0)
        body_h.setSpacing(0)

        # Sidebar
        body_h.addWidget(self._build_sidebar())

        # Stacked main views
        self.stack = QStackedWidget()
        self.stack.setObjectName("PageView")
        self.stack.addWidget(self._wrap_scroll(self._build_extract_page()))
        self.stack.addWidget(self._wrap_scroll(self._build_search_page()))
        self.stack.addWidget(self._wrap_scroll(self._build_batch_page()))
        self.stack.addWidget(self._wrap_scroll(self._build_library_page()))
        self.stack.addWidget(self._wrap_scroll(self._build_settings_page()))
        body_h.addWidget(self.stack, stretch=1)

        root_v.addLayout(body_h, stretch=1)

        # Docked audio player footer
        self.audio_player = AudioPlayerWidget(initial_volume=int(self.settings.get("volume", 85)))
        self.audio_player.spectrum_requested.connect(self._show_spectrogram)
        self.audio_player.volume_changed.connect(self._on_volume_saved)
        root_v.addWidget(self.audio_player)

    def _wrap_scroll(self, inner: QWidget) -> QScrollArea:
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sa.setFrameShape(QFrame.Shape.NoFrame)
        inner.setObjectName("ScrollContent")
        sa.setWidget(inner)
        return sa

    def _build_sidebar(self) -> QFrame:
        sb = QFrame()
        sb.setObjectName("Sidebar")
        sb.setFixedWidth(204)
        layout = QVBoxLayout(sb)
        layout.setContentsMargins(12, 20, 12, 14)
        layout.setSpacing(4)

        # Minimal Brand Header
        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(6, 0, 0, 0)
        brand_row.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(svg_pixmap("brand", size=28))
        logo.setFixedSize(28, 28)
        brand_row.addWidget(logo)

        lbl_name = QLabel("UVExtractor")
        lbl_name.setObjectName("BrandTitle")
        brand_row.addWidget(lbl_name)
        brand_row.addStretch()
        layout.addLayout(brand_row)

        layout.addSpacing(20)

        nav_defs = [
            ("Extract", "extract", 0),
            ("Search", "search", 1),
            ("Batch Queue", "batch", 2),
            ("Library", "library", 3),
            ("Settings", "settings", 4),
        ]
        for text, icon_name, idx in nav_defs:
            btn = QPushButton(f"  {text}")
            btn.setObjectName("NavButton")
            btn.setIcon(svg_icon(icon_name, "#A1A1AA", 16))
            btn.setIconSize(QSize(16, 16))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setProperty("active", "false")
            btn.setProperty("icon_name", icon_name)
            btn.setProperty("base_label", text)
            btn.clicked.connect(lambda _checked=False, i=idx: self._navigate(i))
            self._nav_buttons.append(btn)
            layout.addWidget(btn)

        layout.addStretch()

        # Only show status pill when FFmpeg is actually missing
        ff_info = self.converter.ffmpeg_info
        self.lbl_tech = QLabel("● FFmpeg Missing")
        self.lbl_tech.setObjectName("WarnPill")
        self.lbl_tech.setToolTip("Install FFmpeg via: winget install Gyan.FFmpeg")
        self.lbl_tech.setVisible(not ff_info.get("fully_available"))
        layout.addWidget(self.lbl_tech)

        layout.addSpacing(4)

        btn_open_out = QPushButton("Open Folder")
        btn_open_out.setObjectName("GhostBtn")
        btn_open_out.setIcon(svg_icon("folder", "#A1A1AA", 14))
        btn_open_out.setIconSize(QSize(14, 14))
        btn_open_out.clicked.connect(self._open_output_dir)
        layout.addWidget(btn_open_out)

        return sb

    def _navigate(self, index: int):
        self.stack.setCurrentIndex(index)
        for i, btn in enumerate(self._nav_buttons):
            active = i == index
            btn.setProperty("active", "true" if active else "false")
            icon_name = btn.property("icon_name")
            btn.setIcon(svg_icon(icon_name, "#FFFFFF" if active else "#A1A1AA", 16))
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        if index == 1 and hasattr(self, "txt_search"):
            self.txt_search.setFocus()
        elif index == 3:
            self._rebuild_library_list()

    def _update_nav_counts(self):
        if len(self._nav_buttons) >= 3:
            q_cnt = len(self.batch_urls)
            self._nav_buttons[2].setText(f"  Batch Queue ({q_cnt})" if q_cnt > 0 else "  Batch Queue")

    # ------------------------------------------------------------------
    # Page 1: Extract Audio
    # ------------------------------------------------------------------
    def _build_extract_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 14, 24, 14)
        layout.setSpacing(10)

        # Page Header
        t = QLabel("Extract")
        t.setObjectName("PageTitle")
        layout.addWidget(t)

        # Hero URL Drop Card
        drop_card = UrlDropFrame()
        drop_card.url_dropped.connect(self._on_url_dropped)
        drop_card.file_dropped.connect(self._on_batch_file_dropped)
        dc_l = QVBoxLayout(drop_card)
        dc_l.setContentsMargins(14, 12, 14, 12)
        dc_l.setSpacing(8)

        input_row = QHBoxLayout()
        input_row.setSpacing(8)

        self.txt_url = QLineEdit()
        self.txt_url.setObjectName("HeroUrlInput")
        self.txt_url.setPlaceholderText("Paste YouTube video or playlist URL...")
        self.txt_url.setClearButtonEnabled(True)
        self.txt_url.returnPressed.connect(self.check_url_info)
        self.txt_url.textChanged.connect(self._on_url_text_changed)
        input_row.addWidget(self.txt_url, stretch=1)

        self.btn_paste = QPushButton("Paste")
        self.btn_paste.setObjectName("GhostBtn")
        self.btn_paste.setIcon(svg_icon("paste", "#D4D4D8", 14))
        self.btn_paste.setIconSize(QSize(14, 14))
        self.btn_paste.setFixedHeight(40)
        self.btn_paste.clicked.connect(self._paste_clipboard)
        input_row.addWidget(self.btn_paste)

        self.btn_inspect = QPushButton("Inspect")
        self.btn_inspect.setObjectName("SecondaryAccent")
        self.btn_inspect.setIcon(svg_icon("search", "#F4F4F5", 14))
        self.btn_inspect.setIconSize(QSize(14, 14))
        self.btn_inspect.setFixedHeight(40)
        self.btn_inspect.clicked.connect(self.check_url_info)
        input_row.addWidget(self.btn_inspect)

        dc_l.addLayout(input_row)

        # Compound Playlist Notice Banner
        self.compound_banner = QFrame()
        self.compound_banner.setObjectName("PlaylistBanner")
        self.compound_banner.setVisible(False)
        cb_l = QHBoxLayout(self.compound_banner)
        cb_l.setContentsMargins(12, 8, 12, 8)
        cb_l.setSpacing(14)

        lbl_pn = QLabel("Playlist link detected:")
        lbl_pn.setStyleSheet("font-size: 12px; font-weight: 600; color: #C7D2FE;")
        cb_l.addWidget(lbl_pn)

        self.btn_group_mode = QButtonGroup(self)
        self.btn_group_mode.setExclusive(True)
        self.radio_mode_single = QPushButton("Single Track")
        self.radio_mode_single.setObjectName("ModePill")
        self.radio_mode_single.setCheckable(True)
        self.radio_mode_single.setChecked(True)
        self.radio_mode_single.setCursor(Qt.CursorShape.PointingHandCursor)
        self.radio_mode_single.toggled.connect(self._on_compound_mode_changed)
        self.btn_group_mode.addButton(self.radio_mode_single)
        cb_l.addWidget(self.radio_mode_single)

        self.radio_mode_playlist = QPushButton("Entire Playlist")
        self.radio_mode_playlist.setObjectName("ModePill")
        self.radio_mode_playlist.setCheckable(True)
        self.radio_mode_playlist.setCursor(Qt.CursorShape.PointingHandCursor)
        self.radio_mode_playlist.toggled.connect(self._on_compound_mode_changed)
        self.btn_group_mode.addButton(self.radio_mode_playlist)
        cb_l.addWidget(self.radio_mode_playlist)

        cb_l.addStretch()

        self.btn_send_batch = QPushButton("Send to Queue")
        self.btn_send_batch.setObjectName("GhostBtn")
        self.btn_send_batch.clicked.connect(self._send_playlist_to_batch)
        cb_l.addWidget(self.btn_send_batch)

        dc_l.addWidget(self.compound_banner)
        layout.addWidget(drop_card)

        # Preview Card
        self.preview_card = VideoPreviewCard()
        layout.addWidget(self.preview_card)

        # Output Format Chips Card
        fmt_card = QFrame()
        fmt_card.setObjectName("Card")
        fc_l = QVBoxLayout(fmt_card)
        fc_l.setContentsMargins(14, 10, 14, 10)
        fc_l.setSpacing(8)

        lbl_fmt = QLabel("OUTPUT FORMAT")
        lbl_fmt.setObjectName("SectionTitle")
        fc_l.addWidget(lbl_fmt)

        chips_row = QHBoxLayout()
        chips_row.setSpacing(8)
        self._preset_btn_group = QButtonGroup(self)
        self._preset_btn_group.setExclusive(True)

        for key, p in AUDIO_PRESETS.items():
            chip = QPushButton(p.get("short_label", p["ext"].upper()))
            chip.setObjectName("PresetChip")
            chip.setCheckable(True)
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.setToolTip(p["name"])
            chip.clicked.connect(lambda _c=False, k=key: self._select_preset(k))
            self._preset_btn_group.addButton(chip)
            self._preset_chips[key] = chip
            chips_row.addWidget(chip, stretch=1)

        fc_l.addLayout(chips_row)

        self.lbl_preset_desc = QLabel(AUDIO_PRESETS["mp3_vbr0"]["description"])
        self.lbl_preset_desc.setObjectName("MutedText")
        self.lbl_preset_desc.setWordWrap(True)
        fc_l.addWidget(self.lbl_preset_desc)

        layout.addWidget(fmt_card)

        # Two-Column Studio Options (Metadata + Mastering/Trim)
        opts_grid = QHBoxLayout()
        opts_grid.setSpacing(14)

        # Left: Metadata & Tags
        self.tag_card = QFrame()
        self.tag_card.setObjectName("Card")
        tc_l = QVBoxLayout(self.tag_card)
        tc_l.setContentsMargins(14, 11, 14, 11)
        tc_l.setSpacing(8)

        th_row = QHBoxLayout()
        lbl_meta = QLabel("METADATA & TAGS")
        lbl_meta.setObjectName("SectionTitle")
        th_row.addWidget(lbl_meta)
        th_row.addStretch()
        self.chk_auto_clean = ToggleSwitch(
            "Smart Clean",
            checked=bool(self.settings.get("auto_clean_tags", True)),
            tooltip="Auto-removes '(Official Video)', '[HD]', etc. and formats tags",
        )
        self.chk_auto_clean.toggled.connect(lambda v: self._save_setting("auto_clean_tags", v))
        th_row.addWidget(self.chk_auto_clean)
        tc_l.addLayout(th_row)

        tag_fields = QGridLayout()
        tag_fields.setHorizontalSpacing(10)
        tag_fields.setVerticalSpacing(5)
        tag_fields.setColumnStretch(0, 1)
        tag_fields.setColumnStretch(1, 1)

        lbl_tit = QLabel("Track Title")
        lbl_tit.setObjectName("FieldLabel")
        self.txt_title = QLineEdit()
        self.txt_title.setPlaceholderText("Auto-detected from YouTube")
        tag_fields.addWidget(lbl_tit, 0, 0, 1, 2)
        tag_fields.addWidget(self.txt_title, 1, 0, 1, 2)

        lbl_art = QLabel("Artist")
        lbl_art.setObjectName("FieldLabel")
        self.txt_artist = QLineEdit()
        self.txt_artist.setPlaceholderText("Auto-detected")
        tag_fields.addWidget(lbl_art, 2, 0)
        tag_fields.addWidget(self.txt_artist, 3, 0)

        lbl_alb = QLabel("Album")
        lbl_alb.setObjectName("FieldLabel")
        self.txt_album = QLineEdit()
        self.txt_album.setPlaceholderText("Single")
        tag_fields.addWidget(lbl_alb, 2, 1)
        tag_fields.addWidget(self.txt_album, 3, 1)

        tc_l.addLayout(tag_fields)
        opts_grid.addWidget(self.tag_card, stretch=6)

        # Right: Mastering & Optional Trim
        mast_card = QFrame()
        mast_card.setObjectName("Card")
        mc_l = QVBoxLayout(mast_card)
        mc_l.setContentsMargins(14, 11, 14, 11)
        mc_l.setSpacing(8)

        lbl_mast = QLabel("MASTERING & TRIM")
        lbl_mast.setObjectName("SectionTitle")
        mc_l.addWidget(lbl_mast)

        self.chk_normalize = ToggleSwitch(
            "Loudness Normalization (-14 LUFS)",
            checked=bool(self.settings.get("normalize", True)),
            tooltip="EBU R128 mastering for consistent volume across tracks",
        )
        self.chk_normalize.toggled.connect(lambda v: self._save_setting("normalize", v))
        mc_l.addWidget(self.chk_normalize)

        self.chk_embed_art = ToggleSwitch(
            "Embed Cover Artwork",
            checked=bool(self.settings.get("embed_artwork", True)),
            tooltip="Embeds thumbnail artwork for MP3, M4A, Opus, and FLAC",
        )
        self.chk_embed_art.toggled.connect(lambda v: self._save_setting("embed_artwork", v))
        mc_l.addWidget(self.chk_embed_art)

        # Optional Clip Trim row
        trim_hdr = QHBoxLayout()
        trim_icon = QLabel()
        trim_icon.setPixmap(svg_pixmap("scissors", "#A1A1AA", 13))
        trim_hdr.addWidget(trim_icon)
        lbl_trim = QLabel("Clip Range")
        lbl_trim.setObjectName("FieldLabel")
        trim_hdr.addWidget(lbl_trim)
        trim_hdr.addStretch()
        mc_l.addLayout(trim_hdr)

        trim_row = QHBoxLayout()
        trim_row.setSpacing(8)
        self.txt_clip_start = QLineEdit()
        self.txt_clip_start.setPlaceholderText("Start  00:00")
        self.txt_clip_end = QLineEdit()
        self.txt_clip_end.setPlaceholderText("End  03:30")
        trim_row.addWidget(self.txt_clip_start)
        lbl_arrow = QLabel("→")
        lbl_arrow.setStyleSheet("color: #64748B; font-weight: 700;")
        trim_row.addWidget(lbl_arrow)
        trim_row.addWidget(self.txt_clip_end)
        mc_l.addLayout(trim_row)

        opts_grid.addWidget(mast_card, stretch=5)
        layout.addLayout(opts_grid)

        # Output Folder & Primary CTA Bar
        action_card = QFrame()
        action_card.setObjectName("Card")
        ac_l = QHBoxLayout(action_card)
        ac_l.setContentsMargins(14, 10, 14, 10)
        ac_l.setSpacing(12)

        folder_icon = QLabel()
        folder_icon.setPixmap(svg_pixmap("folder", "#94A3B8", 17))
        ac_l.addWidget(folder_icon)

        dest_col = QVBoxLayout()
        dest_col.setSpacing(1)
        lbl_save = QLabel("SAVE TO")
        lbl_save.setObjectName("SectionTitle")
        self.lbl_dest_preview = QLabel(self.settings.get("output_dir", DEFAULT_DOWNLOAD_DIR))
        self.lbl_dest_preview.setStyleSheet("font-size: 12px; color: #E2E8F0; font-weight: 500;")
        dest_col.addWidget(lbl_save)
        dest_col.addWidget(self.lbl_dest_preview)
        ac_l.addLayout(dest_col, stretch=1)

        btn_chg = QPushButton("Change")
        btn_chg.setObjectName("GhostBtn")
        btn_chg.clicked.connect(self._browse_directory)
        ac_l.addWidget(btn_chg)

        self.btn_download = QPushButton("Convert to MP3")
        self.btn_download.setObjectName("PrimaryCTA")
        self.btn_download.setMinimumWidth(190)
        self.btn_download.setToolTip("Start conversion (Ctrl+Enter)")
        self.btn_download.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_download.clicked.connect(self.start_download)
        ac_l.addWidget(self.btn_download)

        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setObjectName("DangerBtn")
        self.btn_cancel.setIcon(svg_icon("stop", "#FB7185", 12))
        self.btn_cancel.setIconSize(QSize(12, 12))
        self.btn_cancel.setVisible(False)
        self.btn_cancel.clicked.connect(self.cancel_download)
        ac_l.addWidget(self.btn_cancel)

        layout.addWidget(action_card)

        # Live Conversion Status Card
        self.progress_container = QFrame()
        self.progress_container.setObjectName("StatusCard")
        self.progress_container.setVisible(False)
        pc_l = QVBoxLayout(self.progress_container)
        pc_l.setContentsMargins(16, 14, 16, 14)
        pc_l.setSpacing(8)

        p_top = QHBoxLayout()
        self.lbl_stage_pill = QLabel("WORKING")
        self.lbl_stage_pill.setObjectName("InfoPill")
        p_top.addWidget(self.lbl_stage_pill)

        self.lbl_progress_status = QLabel("Preparing...")
        self.lbl_progress_status.setStyleSheet("font-size: 13px; font-weight: 600; color: #F8FAFC;")
        p_top.addWidget(self.lbl_progress_status, stretch=1)

        self.btn_result_play = QPushButton("Play")
        self.btn_result_play.setObjectName("SecondaryAccent")
        self.btn_result_play.setIcon(svg_icon("play", "#C7D2FE", 12))
        self.btn_result_play.setIconSize(QSize(12, 12))
        self.btn_result_play.setVisible(False)
        self.btn_result_play.clicked.connect(lambda: self.audio_player.play_file(self.last_completed_file))
        p_top.addWidget(self.btn_result_play)

        self.btn_result_spec = QPushButton("Spectrum")
        self.btn_result_spec.setObjectName("GhostBtn")
        self.btn_result_spec.setVisible(False)
        self.btn_result_spec.clicked.connect(lambda: self._show_spectrogram(self.last_completed_file))
        p_top.addWidget(self.btn_result_spec)
        pc_l.addLayout(p_top)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setTextVisible(False)
        pc_l.addWidget(self.progress_bar)

        self.lbl_progress_details = QLabel("Speed: -  |  ETA: -")
        self.lbl_progress_details.setStyleSheet(
            "font-size: 11px; color: #64748B; font-family: 'Cascadia Mono', monospace;"
        )
        pc_l.addWidget(self.lbl_progress_details)

        layout.addWidget(self.progress_container)
        layout.addStretch()
        return page

    # ------------------------------------------------------------------
    # Page 2: YouTube Music Search
    # ------------------------------------------------------------------
    def _build_search_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 18, 24, 20)
        layout.setSpacing(12)

        hdr = QHBoxLayout()
        t = QLabel("Search")
        t.setObjectName("PageTitle")
        hdr.addWidget(t)
        hdr.addStretch()

        self.lbl_search_count = QLabel("YouTube Music")
        self.lbl_search_count.setObjectName("InfoPill")
        hdr.addWidget(self.lbl_search_count, alignment=Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(hdr)

        # Search input card
        search_card = QFrame()
        search_card.setObjectName("Card")
        sc_l = QVBoxLayout(search_card)
        sc_l.setContentsMargins(14, 12, 14, 12)
        sc_l.setSpacing(10)

        bar_row = QHBoxLayout()
        bar_row.setSpacing(8)
        self.txt_search = QLineEdit()
        self.txt_search.setObjectName("HeroUrlInput")
        self.txt_search.setPlaceholderText("Search songs, artists, albums...  (Ctrl+K)")
        self.txt_search.setClearButtonEnabled(True)
        self.txt_search.returnPressed.connect(self.run_search)
        bar_row.addWidget(self.txt_search, stretch=1)

        self.btn_search = QPushButton("Search")
        self.btn_search.setObjectName("PrimaryCTA")
        self.btn_search.setIcon(svg_icon("search", "#09090B", 15))
        self.btn_search.setIconSize(QSize(15, 15))
        self.btn_search.setFixedHeight(40)
        self.btn_search.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_search.clicked.connect(self.run_search)
        bar_row.addWidget(self.btn_search)
        sc_l.addLayout(bar_row)

        mode_row = QHBoxLayout()
        mode_row.setSpacing(6)
        self._search_mode_group = QButtonGroup(self)
        self._search_mode_group.setExclusive(True)
        self._search_mode_chips = {}
        for mode_key, label in (("songs", "Songs"), ("videos", "Videos"), ("all", "All YouTube")):
            chip = QPushButton(label)
            chip.setObjectName("FilterChip")
            chip.setCheckable(True)
            chip.setChecked(mode_key == "songs")
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(lambda _c=False, m=mode_key: self._set_search_mode(m))
            self._search_mode_group.addButton(chip)
            self._search_mode_chips[mode_key] = chip
            mode_row.addWidget(chip)
        mode_row.addStretch()
        sc_l.addLayout(mode_row)

        layout.addWidget(search_card)

        self.search_progress = QProgressBar()
        self.search_progress.setRange(0, 0)
        self.search_progress.setTextVisible(False)
        self.search_progress.setVisible(False)
        layout.addWidget(self.search_progress)

        # Results container
        self.search_list_container = QWidget()
        self.search_list_container.setObjectName("PageView")
        self.search_list_layout = QVBoxLayout(self.search_list_container)
        self.search_list_layout.setContentsMargins(0, 0, 0, 0)
        self.search_list_layout.setSpacing(8)
        layout.addWidget(self.search_list_container)

        self._render_search_placeholder("Search YouTube Music to find tracks quickly.")
        layout.addStretch()
        return page

    def _clear_search_results_ui(self):
        while self.search_list_layout.count():
            child = self.search_list_layout.takeAt(0)
            w = child.widget()
            if w:
                w.close()
                w.deleteLater()

    def _render_search_placeholder(self, text: str):
        self._clear_search_results_ui()
        empty = QFrame()
        empty.setObjectName("CardSubtle")
        el = QVBoxLayout(empty)
        el.setContentsMargins(24, 40, 24, 40)
        el.setSpacing(8)
        el.setAlignment(Qt.AlignmentFlag.AlignCenter)

        ico = QLabel()
        ico.setPixmap(svg_pixmap("search", "#52525B", 30))
        ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        el.addWidget(ico)

        lbl = QLabel(text)
        lbl.setStyleSheet("font-size: 13px; font-weight: 500; color: #71717A;")
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        el.addWidget(lbl)
        self.search_list_layout.addWidget(empty)

    def _set_search_mode(self, mode: str):
        self.active_search_mode = mode
        if self.txt_search.text().strip():
            self.run_search()

    def run_search(self):
        query = self.txt_search.text().strip()
        if not query:
            self.txt_search.setFocus()
            return

        self._search_gen += 1
        gen = self._search_gen
        mode = self.active_search_mode

        self.btn_search.setEnabled(False)
        self.btn_search.setText("Searching...")
        self.search_progress.setVisible(True)
        self.lbl_search_count.setText("Searching...")
        self._render_search_placeholder(f"Searching for \"{query}\"...")
        self.append_log(f"Searching ({mode}): {query}")

        self._retire_worker(self.search_worker)
        self.search_worker = SearchWorker(gen, query, mode=mode, max_results=15)
        self.search_worker.finished.connect(self._on_search_finished)
        self.search_worker.error.connect(self._on_search_error)
        self.search_worker.start()

    def _on_search_finished(self, gen: int, res: dict):
        if gen != self._search_gen:
            return
        self.btn_search.setEnabled(True)
        self.btn_search.setText("Search")
        self.search_progress.setVisible(False)

        items = res.get("items") or []
        self.lbl_search_count.setText(f"{len(items)} result{'s' if len(items) != 1 else ''}")
        self._clear_search_results_ui()

        if not items:
            self._render_search_placeholder("No tracks found. Try a different keyword or switch filter.")
            return

        for item in items:
            row = SearchResultItem(item)
            row.select_requested.connect(self._on_search_select)
            row.queue_requested.connect(self._on_search_queue)
            row.convert_requested.connect(self._on_search_convert)
            self.search_list_layout.addWidget(row)

    def _on_search_error(self, gen: int, raw_err: str, friendly_err: str):
        if gen != self._search_gen:
            return
        self.btn_search.setEnabled(True)
        self.btn_search.setText("Search")
        self.search_progress.setVisible(False)
        self.lbl_search_count.setText("Error")
        self.append_log(f"Search error: {raw_err}")
        self._render_search_placeholder("Search failed. Check your connection and try again.")
        show_dialog(self, "Search Error", friendly_err or raw_err, kind="error", details=raw_err)

    def _on_search_select(self, item: dict):
        url = clean_youtube_url(item.get("url", ""))
        if not url:
            return
        self._navigate(0)
        self._auto_inspect_timer.stop()
        self.txt_url.blockSignals(True)
        self.txt_url.setText(url)
        self.txt_url.blockSignals(False)
        self.compound_banner.setVisible(False)
        self.txt_clip_start.clear()
        self.txt_clip_end.clear()
        # Pre-fill metadata instantly while full inspect runs
        if item.get("title"):
            self.txt_title.setText(item["title"])
            self.txt_title.setCursorPosition(0)
        if item.get("artist"):
            self.txt_artist.setText(item["artist"])
            self.txt_artist.setCursorPosition(0)
        if item.get("album"):
            self.txt_album.setText(item["album"])
            self.txt_album.setCursorPosition(0)
        self.check_url_info()

    def _on_search_queue(self, item: dict):
        url = clean_youtube_url(item.get("url", ""))
        if url:
            self._append_batch_text(url)
            self.append_log(f"Queued from search: {item.get('title', url)}")

    def _on_search_convert(self, item: dict):
        url = clean_youtube_url(item.get("url", ""))
        if not url:
            return
        self._navigate(0)
        self._auto_inspect_timer.stop()
        self.txt_url.blockSignals(True)
        self.txt_url.setText(url)
        self.txt_url.blockSignals(False)
        self.compound_banner.setVisible(False)
        self.txt_clip_start.clear()
        self.txt_clip_end.clear()
        self.txt_title.setText(item.get("title", ""))
        self.txt_artist.setText(item.get("artist", ""))
        self.txt_album.setText(item.get("album") or "Single")
        self.start_download()

    # ------------------------------------------------------------------
    # Page 3: Batch Queue
    # ------------------------------------------------------------------
    def _build_batch_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 24, 28, 28)
        layout.setSpacing(14)

        hdr = QHBoxLayout()
        t = QLabel("Batch Queue")
        t.setObjectName("PageTitle")
        hdr.addWidget(t)
        hdr.addStretch()

        self.lbl_batch_count = QLabel("0 queued")
        self.lbl_batch_count.setObjectName("InfoPill")
        hdr.addWidget(self.lbl_batch_count, alignment=Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(hdr)

        # Toolbar
        tb = QHBoxLayout()
        tb.setSpacing(8)

        btn_imp = QPushButton("Import .txt")
        btn_imp.setObjectName("GhostBtn")
        btn_imp.setIcon(svg_icon("upload", "#CBD5E1", 14))
        btn_imp.setIconSize(QSize(14, 14))
        btn_imp.clicked.connect(self._load_batch_file)
        tb.addWidget(btn_imp)

        btn_pm = QPushButton("Paste URLs")
        btn_pm.setObjectName("GhostBtn")
        btn_pm.setIcon(svg_icon("paste", "#CBD5E1", 14))
        btn_pm.setIconSize(QSize(14, 14))
        btn_pm.clicked.connect(self._paste_multi_clipboard)
        tb.addWidget(btn_pm)

        self.btn_retry_failed = QPushButton("Retry Failed")
        self.btn_retry_failed.setObjectName("SecondaryAccent")
        self.btn_retry_failed.setIcon(svg_icon("refresh", "#C7D2FE", 14))
        self.btn_retry_failed.setIconSize(QSize(14, 14))
        self.btn_retry_failed.setEnabled(False)
        self.btn_retry_failed.clicked.connect(self._retry_failed_batch)
        tb.addWidget(self.btn_retry_failed)

        tb.addStretch()

        btn_clr = QPushButton("Clear Queue")
        btn_clr.setObjectName("GhostBtn")
        btn_clr.setIcon(svg_icon("trash", "#94A3B8", 14))
        btn_clr.setIconSize(QSize(14, 14))
        btn_clr.clicked.connect(self._clear_batch)
        tb.addWidget(btn_clr)
        layout.addLayout(tb)

        # Drop-enabled URL Editor Card
        ed_card = UrlDropFrame()
        ed_card.url_dropped.connect(lambda u: self._append_batch_text(u))
        ed_card.file_dropped.connect(self._on_batch_file_dropped)
        ed_l = QVBoxLayout(ed_card)
        ed_l.setContentsMargins(14, 12, 14, 12)
        ed_l.setSpacing(6)

        lbl_ed = QLabel("URL LIST (ONE PER LINE · DRAG .TXT FILE HERE)")
        lbl_ed.setObjectName("SectionTitle")
        ed_l.addWidget(lbl_ed)

        self.txt_batch_input = QPlainTextEdit()
        self.txt_batch_input.setPlaceholderText(
            "https://www.youtube.com/watch?v=...\nhttps://www.youtube.com/playlist?list=..."
        )
        self.txt_batch_input.setFixedHeight(104)
        self.txt_batch_input.textChanged.connect(self._on_batch_text_changed)
        ed_l.addWidget(self.txt_batch_input)
        layout.addWidget(ed_card)

        # Queue Table (with per-row delete button)
        self.table_batch = QTableWidget(0, 4)
        self.table_batch.setHorizontalHeaderLabels(["#", "URL", "Status", ""])
        self.table_batch.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table_batch.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table_batch.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.table_batch.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.table_batch.setColumnWidth(2, 110)
        self.table_batch.setColumnWidth(3, 40)
        self.table_batch.verticalHeader().setVisible(False)
        self.table_batch.verticalHeader().setDefaultSectionSize(36)
        self.table_batch.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table_batch.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table_batch.setMinimumHeight(220)
        layout.addWidget(self.table_batch, stretch=1)

        # Batch Action & Progress Card
        ba_card = QFrame()
        ba_card.setObjectName("Card")
        ba_l = QVBoxLayout(ba_card)
        ba_l.setContentsMargins(16, 14, 16, 14)
        ba_l.setSpacing(10)

        ba_top = QHBoxLayout()
        self.lbl_overall_status = QLabel("Ready to start batch conversion.")
        self.lbl_overall_status.setStyleSheet("font-size: 13px; font-weight: 600; color: #E2E8F0;")
        ba_top.addWidget(self.lbl_overall_status, stretch=1)

        self.btn_batch_start = QPushButton("Convert All (0 Tracks)")
        self.btn_batch_start.setObjectName("PrimaryCTA")
        self.btn_batch_start.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_batch_start.clicked.connect(self.start_batch_download)
        ba_top.addWidget(self.btn_batch_start)

        self.btn_batch_cancel = QPushButton("Cancel")
        self.btn_batch_cancel.setObjectName("DangerBtn")
        self.btn_batch_cancel.setVisible(False)
        self.btn_batch_cancel.clicked.connect(self.cancel_download)
        ba_top.addWidget(self.btn_batch_cancel)
        ba_l.addLayout(ba_top)

        self.overall_progress_bar = QProgressBar()
        self.overall_progress_bar.setRange(0, 100)
        self.overall_progress_bar.setTextVisible(False)
        ba_l.addWidget(self.overall_progress_bar)

        layout.addWidget(ba_card)
        return page

    # ------------------------------------------------------------------
    # Page 3: Library (Persistent History)
    # ------------------------------------------------------------------
    def _build_library_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 24, 28, 28)
        layout.setSpacing(14)

        hdr = QHBoxLayout()
        t = QLabel("Library")
        t.setObjectName("PageTitle")
        hdr.addWidget(t)
        hdr.addStretch()

        self.lbl_lib_count = QLabel("0 tracks")
        self.lbl_lib_count.setObjectName("FormatPill")
        hdr.addWidget(self.lbl_lib_count, alignment=Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(hdr)

        # Search + Filter Chips
        filter_row = QHBoxLayout()
        filter_row.setSpacing(8)

        self.txt_lib_search = QLineEdit()
        self.txt_lib_search.setPlaceholderText("Search tracks...")
        self.txt_lib_search.setClearButtonEnabled(True)
        self.txt_lib_search.textChanged.connect(lambda _t: self._rebuild_library_list())
        filter_row.addWidget(self.txt_lib_search, stretch=1)

        btn_open_lib = QPushButton("Open Folder")
        btn_open_lib.setObjectName("GhostBtn")
        btn_open_lib.setIcon(svg_icon("folder", "#D4D4D8", 14))
        btn_open_lib.setIconSize(QSize(14, 14))
        btn_open_lib.clicked.connect(self._open_output_dir)
        filter_row.addWidget(btn_open_lib)

        btn_prune = QPushButton("Prune Missing")
        btn_prune.setObjectName("GhostBtn")
        btn_prune.clicked.connect(self._prune_missing_history)
        filter_row.addWidget(btn_prune)

        btn_clr_hist = QPushButton("Clear")
        btn_clr_hist.setObjectName("GhostBtn")
        btn_clr_hist.setIcon(svg_icon("trash", "#A1A1AA", 14))
        btn_clr_hist.setIconSize(QSize(14, 14))
        btn_clr_hist.clicked.connect(self._clear_history)
        filter_row.addWidget(btn_clr_hist)
        layout.addLayout(filter_row)

        chips_row = QHBoxLayout()
        chips_row.setSpacing(6)
        self._filter_group = QButtonGroup(self)
        self._filter_group.setExclusive(True)
        for ext in ("ALL", "MP3", "M4A", "OPUS", "FLAC", "WAV"):
            chip = QPushButton("All" if ext == "ALL" else ext)
            chip.setObjectName("FilterChip")
            chip.setCheckable(True)
            chip.setChecked(ext == "ALL")
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(lambda _c=False, e=ext: self._set_lib_filter(e))
            self._filter_group.addButton(chip)
            self._filter_chips[ext] = chip
            chips_row.addWidget(chip)
        chips_row.addStretch()
        layout.addLayout(chips_row)

        # List container
        self.lib_list_container = QWidget()
        self.lib_list_container.setObjectName("PageView")
        self.lib_list_layout = QVBoxLayout(self.lib_list_container)
        self.lib_list_layout.setContentsMargins(0, 0, 0, 0)
        self.lib_list_layout.setSpacing(8)
        layout.addWidget(self.lib_list_container)

        layout.addStretch()
        return page

    # ------------------------------------------------------------------
    # Page 4: Settings & Diagnostics
    # ------------------------------------------------------------------
    def _build_settings_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 24, 28, 28)
        layout.setSpacing(14)

        t = QLabel("Settings")
        t.setObjectName("PageTitle")
        layout.addWidget(t)

        # Card 1: Output & Naming
        out_card = QFrame()
        out_card.setObjectName("Card")
        oc_l = QVBoxLayout(out_card)
        oc_l.setContentsMargins(18, 16, 18, 16)
        oc_l.setSpacing(12)

        lbl_out = QLabel("OUTPUT & FILE NAMING")
        lbl_out.setObjectName("SectionTitle")
        oc_l.addWidget(lbl_out)

        dest_row = QHBoxLayout()
        dest_row.setSpacing(8)
        self.txt_dest = QLineEdit()
        self.txt_dest.setText(self.settings.get("output_dir", DEFAULT_DOWNLOAD_DIR))
        self.txt_dest.editingFinished.connect(self._on_dest_edited)
        dest_row.addWidget(self.txt_dest, stretch=1)

        btn_browse = QPushButton("Browse...")
        btn_browse.clicked.connect(self._browse_directory)
        dest_row.addWidget(btn_browse)

        btn_open_s = QPushButton("Open")
        btn_open_s.setObjectName("GhostBtn")
        btn_open_s.clicked.connect(self._open_output_dir)
        dest_row.addWidget(btn_open_s)
        oc_l.addLayout(dest_row)

        tpl_row = QHBoxLayout()
        tpl_row.setSpacing(12)
        tpl_col = QVBoxLayout()
        tpl_col.setSpacing(4)
        lbl_tpl = QLabel("Filename Template")
        lbl_tpl.setObjectName("FieldLabel")
        self.combo_template = QComboBox()
        for tpl_key, tpl_label in FILENAME_TEMPLATES.items():
            self.combo_template.addItem(tpl_label, tpl_key)
        self.combo_template.currentIndexChanged.connect(self._on_template_changed)
        tpl_col.addWidget(lbl_tpl)
        tpl_col.addWidget(self.combo_template)
        tpl_row.addLayout(tpl_col, stretch=1)

        def_col = QVBoxLayout()
        def_col.setSpacing(4)
        lbl_def = QLabel("Default Audio Profile")
        lbl_def.setObjectName("FieldLabel")
        self.combo_preset = QComboBox()
        for key, p in AUDIO_PRESETS.items():
            self.combo_preset.addItem(p["name"], key)
        self.combo_preset.currentIndexChanged.connect(self._on_preset_changed)
        def_col.addWidget(lbl_def)
        def_col.addWidget(self.combo_preset)
        tpl_row.addLayout(def_col, stretch=1)
        oc_l.addLayout(tpl_row)

        self.lbl_tpl_preview = QLabel("Preview: Rick Astley - Never Gonna Give You Up.mp3")
        self.lbl_tpl_preview.setStyleSheet("font-size: 11px; color: #64748B; font-family: 'Cascadia Mono', monospace;")
        oc_l.addWidget(self.lbl_tpl_preview)

        toggles_row = QHBoxLayout()
        toggles_row.setSpacing(24)
        self.chk_skip_existing = ToggleSwitch(
            "Skip existing files",
            checked=bool(self.settings.get("skip_existing", False)),
            tooltip="Avoid re-downloading files that already exist in output folder",
        )
        self.chk_skip_existing.toggled.connect(lambda v: self._save_setting("skip_existing", v))
        toggles_row.addWidget(self.chk_skip_existing)

        self.chk_open_done = ToggleSwitch(
            "Open folder when done",
            checked=bool(self.settings.get("open_folder_when_done", False)),
            tooltip="Automatically opens Explorer after a download completes",
        )
        self.chk_open_done.toggled.connect(lambda v: self._save_setting("open_folder_when_done", v))
        toggles_row.addWidget(self.chk_open_done)
        toggles_row.addStretch()
        oc_l.addLayout(toggles_row)

        layout.addWidget(out_card)

        # Card 2: YouTube Auth / Cookies
        auth_card = QFrame()
        auth_card.setObjectName("Card")
        ac_l = QVBoxLayout(auth_card)
        ac_l.setContentsMargins(18, 16, 18, 16)
        ac_l.setSpacing(10)

        lbl_auth = QLabel("YOUTUBE AUTHENTICATION / COOKIES")
        lbl_auth.setObjectName("SectionTitle")
        ac_l.addWidget(lbl_auth)

        cookie_row = QHBoxLayout()
        cookie_row.setSpacing(8)
        self.combo_browser = QComboBox()
        self.combo_browser.addItems(["None", "Chrome", "Edge", "Firefox", "Brave"])
        if self.custom_cookie_path and os.path.isfile(self.custom_cookie_path):
            fname = os.path.basename(self.custom_cookie_path)
            self.combo_browser.addItem(f"File: {fname}")
        self.combo_browser.currentTextChanged.connect(lambda t: self._save_setting("browser_cookie", t))
        cookie_row.addWidget(self.combo_browser, stretch=1)

        self.btn_cookie_file = QPushButton("Load cookies.txt...")
        self.btn_cookie_file.setObjectName("GhostBtn")
        self.btn_cookie_file.clicked.connect(self._browse_cookie_file)
        cookie_row.addWidget(self.btn_cookie_file)
        ac_l.addLayout(cookie_row)

        lbl_auth_hint = QLabel(
            "Use browser cookies or a Netscape cookies.txt file if YouTube asks to confirm you're not a bot or blocks age-restricted tracks."
        )
        lbl_auth_hint.setObjectName("MutedText")
        lbl_auth_hint.setWordWrap(True)
        ac_l.addWidget(lbl_auth_hint)
        layout.addWidget(auth_card)

        # Card 3: Engine Diagnostics & Log Console
        diag_card = QFrame()
        diag_card.setObjectName("Card")
        dc_l = QVBoxLayout(diag_card)
        dc_l.setContentsMargins(18, 16, 18, 16)
        dc_l.setSpacing(10)

        dh_row = QHBoxLayout()
        lbl_diag = QLabel("ENGINE HEALTH & DIAGNOSTICS LOG")
        lbl_diag.setObjectName("SectionTitle")
        dh_row.addWidget(lbl_diag)
        dh_row.addStretch()

        btn_copy_log = QPushButton("Copy Log")
        btn_copy_log.setObjectName("GhostBtn")
        btn_copy_log.setIcon(svg_icon("copy", "#94A3B8", 13))
        btn_copy_log.setIconSize(QSize(13, 13))
        btn_copy_log.clicked.connect(self._copy_log)
        dh_row.addWidget(btn_copy_log)

        btn_clr_log = QPushButton("Clear")
        btn_clr_log.setObjectName("GhostBtn")
        btn_clr_log.clicked.connect(lambda: self.log_console.clear())
        dh_row.addWidget(btn_clr_log)
        dc_l.addLayout(dh_row)

        # Health chips
        health_row = QHBoxLayout()
        health_row.setSpacing(8)
        ff_info = self.converter.ffmpeg_info
        for label, ok in [
            ("FFmpeg", bool(ff_info.get("available"))),
            ("FFprobe", bool(ff_info.get("ffprobe_available"))),
            ("Mutagen", _has_mutagen()),
        ]:
            pill = QLabel(f"{'✓' if ok else '×'} {label}")
            pill.setObjectName("SuccessPill" if ok else "WarnPill")
            health_row.addWidget(pill)
        ytd_pill = QLabel(f"yt-dlp {get_ytdlp_version()}")
        ytd_pill.setObjectName("InfoPill")
        health_row.addWidget(ytd_pill)
        health_row.addStretch()
        dc_l.addLayout(health_row)

        self.log_console = QTextEdit()
        self.log_console.setObjectName("LogConsole")
        self.log_console.setReadOnly(True)
        self.log_console.setMinimumHeight(180)
        dc_l.addWidget(self.log_console)

        if not ff_info.get("fully_available"):
            self.append_log("FFmpeg/FFprobe missing. Install via: winget install Gyan.FFmpeg")
        else:
            self.append_log(f"Ready · FFmpeg {get_ffmpeg_version(ff_info.get('ffmpeg'))}")

        layout.addWidget(diag_card)
        layout.addStretch()
        return page

    # ------------------------------------------------------------------
    # Settings & State Helpers
    # ------------------------------------------------------------------
    def _apply_saved_settings_to_ui(self):
        preset_key = self.settings.get("preset_key", "mp3_vbr0")
        if preset_key not in AUDIO_PRESETS:
            preset_key = "mp3_vbr0"
        self._select_preset(preset_key, persist=False)

        tpl = self.settings.get("filename_template", "{artist} - {title}")
        idx_t = self.combo_template.findData(tpl)
        if idx_t >= 0:
            self.combo_template.setCurrentIndex(idx_t)
        self._update_template_preview()

        saved_cookie = self.settings.get("browser_cookie", "None")
        c_idx = self.combo_browser.findText(saved_cookie)
        if c_idx >= 0:
            self.combo_browser.setCurrentIndex(c_idx)
        elif self.custom_cookie_path and os.path.isfile(self.custom_cookie_path):
            self.combo_browser.setCurrentIndex(self.combo_browser.count() - 1)

    def _save_setting(self, key: str, value):
        self.settings[key] = value
        save_settings(self.settings)

    def _on_volume_saved(self, val: int):
        self.settings["volume"] = val
        save_settings(self.settings)

    def _select_preset(self, key: str, persist: bool = True):
        if key not in AUDIO_PRESETS:
            return
        chip = self._preset_chips.get(key)
        if chip:
            chip.setChecked(True)

        idx = self.combo_preset.findData(key)
        if idx >= 0 and self.combo_preset.currentIndex() != idx:
            self.combo_preset.blockSignals(True)
            self.combo_preset.setCurrentIndex(idx)
            self.combo_preset.blockSignals(False)

        self.lbl_preset_desc.setText(AUDIO_PRESETS[key]["description"])
        if self.btn_download.isEnabled():
            self.btn_download.setText(self._get_primary_button_label())
        self._update_template_preview()
        if persist:
            self._save_setting("preset_key", key)

    def _on_preset_changed(self, _index: int):
        key = self.combo_preset.currentData()
        if key in AUDIO_PRESETS:
            self._select_preset(key)

    def _on_template_changed(self, _index: int):
        tpl = self.combo_template.currentData()
        self._save_setting("filename_template", tpl)
        self._update_template_preview()

    def _update_template_preview(self):
        tpl = self.combo_template.currentData() or "{artist} - {title}"
        key = self.combo_preset.currentData() or "mp3_vbr0"
        ext = AUDIO_PRESETS.get(key, {}).get("ext", "mp3")
        if ext == "original":
            ext = "opus"
        sample = tpl.replace("{artist}", "Rick Astley").replace("{title}", "Never Gonna Give You Up").replace("{year}", "1987")
        self.lbl_tpl_preview.setText(f"Preview: {sample}.{ext}")

    def _get_primary_button_label(self) -> str:
        key = self.combo_preset.currentData() if hasattr(self, "combo_preset") else "mp3_vbr0"
        preset = AUDIO_PRESETS.get(key, AUDIO_PRESETS["mp3_vbr0"])
        return preset.get("button_label", f"Convert to {preset['ext'].upper()}")

    def _current_output_dir(self) -> str:
        out_dir = self.txt_dest.text().strip() or DEFAULT_DOWNLOAD_DIR
        os.makedirs(out_dir, exist_ok=True)
        return out_dir

    def _on_dest_edited(self):
        d = self.txt_dest.text().strip() or DEFAULT_DOWNLOAD_DIR
        self.lbl_dest_preview.setText(d)
        self._save_setting("output_dir", d)

    def _browse_directory(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Output Directory", self.txt_dest.text())
        if folder:
            self.txt_dest.setText(folder)
            self.lbl_dest_preview.setText(folder)
            self._save_setting("output_dir", folder)

    def _reveal_path(self, path: str, select: bool = False):
        norm = os.path.normpath(path)
        if sys.platform.startswith("win"):
            args = ["explorer", f"/select,{norm}"] if select else ["explorer", norm]
            subprocess.run(args)
        elif sys.platform == "darwin":
            args = ["open", "-R", norm] if select else ["open", norm]
            subprocess.run(args)
        else:
            target = os.path.dirname(norm) if select else norm
            subprocess.run(["xdg-open", target])

    def _open_output_dir(self):
        d = self._current_output_dir()
        if os.path.isdir(d):
            self._reveal_path(d, select=False)

    # ------------------------------------------------------------------
    # URL & Metadata Inspection
    # ------------------------------------------------------------------
    def _on_url_dropped(self, text: str):
        cleaned = clean_youtube_url(text.strip())
        self._auto_inspect_timer.stop()
        self.txt_url.blockSignals(True)
        self.txt_url.setText(cleaned)
        self.txt_url.blockSignals(False)
        self.compound_banner.setVisible(is_compound_url(cleaned))
        self.check_url_info()

    def _on_batch_file_dropped(self, path: str):
        self._load_batch_from_path(path)
        self._navigate(2)

    def _on_url_text_changed(self, text: str):
        cleaned = text.strip()
        is_comp = is_compound_url(cleaned)
        self.compound_banner.setVisible(is_comp)

        if self.current_video_info and clean_youtube_url(self.current_video_info.get("url", "")) != clean_youtube_url(cleaned):
            self.current_video_info = None
            self.txt_title.clear()
            self.txt_artist.clear()
            self.txt_album.clear()
            self.txt_clip_start.clear()
            self.txt_clip_end.clear()
            self.preview_card.clear()

        if ("youtube.com" in cleaned or "youtu.be/" in cleaned) and len(cleaned) >= 20:
            if not self.btn_inspect.isEnabled():
                return
            self._auto_inspect_timer.start(450)
        else:
            self._auto_inspect_timer.stop()

    def _on_compound_mode_changed(self):
        sender = self.sender()
        if sender and hasattr(sender, "isChecked") and not sender.isChecked():
            return
        url = self.txt_url.text().strip()
        if url and is_compound_url(url):
            self.check_url_info()

    def _send_playlist_to_batch(self):
        url = self.txt_url.text().strip()
        if not url:
            return
        p_url = extract_playlist_only_url(url) if is_compound_url(url) else url
        self._append_batch_text(p_url)
        self._navigate(2)
        self.append_log(f"Transferred playlist to Batch Queue: {p_url}")

    def _paste_clipboard(self):
        text = QApplication.clipboard().text().strip()
        if text:
            cleaned = clean_youtube_url(text)
            self._auto_inspect_timer.stop()
            self.txt_url.blockSignals(True)
            self.txt_url.setText(cleaned)
            self.txt_url.blockSignals(False)
            self.compound_banner.setVisible(is_compound_url(cleaned))
            self.check_url_info()

    def check_url_info(self):
        self._auto_inspect_timer.stop()
        raw_url = self.txt_url.text().strip()
        if not raw_url:
            return
        url = clean_youtube_url(raw_url)
        if url != raw_url:
            self.txt_url.blockSignals(True)
            self.txt_url.setText(url)
            self.txt_url.blockSignals(False)

        is_comp = is_compound_url(url)
        self.compound_banner.setVisible(is_comp)
        force_single = not (is_comp and self.radio_mode_playlist.isChecked())

        # Deduplicate concurrent inspection of the exact same URL & mode
        req_key = (url, force_single)
        if self.info_worker and self.info_worker.isRunning() and self._inspecting_key == req_key:
            return

        self._inspecting_key = req_key
        self.btn_inspect.setEnabled(False)
        self.btn_inspect.setText("Inspecting...")
        self.append_log(f"Inspecting stream: {url}")

        if self.info_worker and self.info_worker.isRunning():
            try:
                self.info_worker.error.disconnect()
            except Exception:
                pass
            self._retire_worker(self.info_worker)

        cookies = self._get_selected_cookies()
        self.info_worker = FetchInfoWorker(self.converter, url, cookies, force_single=force_single)
        self.info_worker.finished.connect(self._on_info_loaded)
        self.info_worker.error.connect(self._on_info_error)
        self.info_worker.start()

    def _on_info_loaded(self, info: dict):
        self._inspecting_key = None
        self.btn_inspect.setEnabled(True)
        self.btn_inspect.setText("Inspect")
        self.current_video_info = info
        self.preview_card.set_data(info)

        if not info.get("is_playlist"):
            self.txt_title.setText(info.get("clean_title", info.get("title", "")))
            self.txt_title.setCursorPosition(0)
            self.txt_artist.setText(info.get("clean_artist", info.get("uploader", "")))
            self.txt_artist.setCursorPosition(0)
            self.txt_album.setText(info.get("clean_album", "Single"))
            self.txt_album.setCursorPosition(0)
        self.append_log(f"Stream metadata verified: {info.get('title')}")

    def _on_info_error(self, raw_err: str, friendly_err: str = ""):
        self._inspecting_key = None
        self.btn_inspect.setEnabled(True)
        self.btn_inspect.setText("Inspect")
        clean_err = clean_ansi_text(raw_err)
        display_err = friendly_err or format_friendly_error(clean_err)
        self.append_log(f"Inspection error: {clean_err}")
        show_dialog(self, "Stream Error", display_err, kind="error", details=clean_err)

    # ------------------------------------------------------------------
    # Single Download
    # ------------------------------------------------------------------
    def start_download(self):
        raw_url = self.txt_url.text().strip()
        if not raw_url:
            show_dialog(self, "URL Required", "Paste a valid YouTube video or playlist URL.", kind="warning")
            return
        url = clean_youtube_url(raw_url)

        out_dir = self._current_output_dir()
        preset_key = self.combo_preset.currentData() or "mp3_vbr0"
        cookies = self._get_selected_cookies()
        normalize = self.chk_normalize.isChecked()
        embed_art = self.chk_embed_art.isChecked()
        auto_clean = self.chk_auto_clean.isChecked()
        tpl = self.combo_template.currentData() or "{artist} - {title}"
        skip_ex = self.chk_skip_existing.isChecked()
        clip_start = self.txt_clip_start.text().strip()
        clip_end = self.txt_clip_end.text().strip()

        # Validate clip range before running FFmpeg
        s_sec = parse_timecode(clip_start) if clip_start else None
        e_sec = parse_timecode(clip_end) if clip_end else None
        if clip_start and s_sec is None:
            show_dialog(self, "Invalid Clip Start", "Use SS, MM:SS, or HH:MM:SS (e.g. 00:30).", kind="warning")
            return
        if clip_end and e_sec is None:
            show_dialog(self, "Invalid Clip End", "Use SS, MM:SS, or HH:MM:SS (e.g. 02:15).", kind="warning")
            return
        if s_sec is not None and e_sec is not None and e_sec <= s_sec:
            show_dialog(self, "Invalid Clip Range", "End time must be greater than start time.", kind="warning")
            return

        is_comp = is_compound_url(url)
        force_single = not (is_comp and self.radio_mode_playlist.isChecked())

        custom_tags = None
        if not (self.current_video_info and self.current_video_info.get("is_playlist")):
            t_tit = self.txt_title.text().strip()
            t_art = self.txt_artist.text().strip()
            t_alb = self.txt_album.text().strip() or "Single"
            if t_tit or t_art:
                custom_tags = {"title": t_tit, "artist": t_art, "album": t_alb}
                upload_year = (self.current_video_info or {}).get("upload_year", "")
                if upload_year:
                    custom_tags["year"] = str(upload_year)

        self.btn_download.setEnabled(False)
        self.btn_download.setText("Processing...")
        self.btn_cancel.setVisible(True)
        self.btn_cancel.setEnabled(True)
        self.btn_result_play.setVisible(False)
        self.btn_result_spec.setVisible(False)

        self.progress_container.setVisible(True)
        self.progress_bar.setValue(0)
        self.lbl_stage_pill.setText("CONNECTING")
        self.lbl_stage_pill.setObjectName("InfoPill")
        self._repolish(self.lbl_stage_pill)
        self.lbl_progress_status.setText("Connecting to YouTube stream...")
        self.lbl_progress_details.setText("Selecting best available audio stream...")

        self.download_worker = DownloadWorker(
            self.converter,
            url,
            out_dir,
            preset_key,
            cookies,
            normalize=normalize,
            custom_tags=custom_tags,
            auto_clean=auto_clean,
            force_single=force_single,
            embed_artwork=embed_art,
            filename_template=tpl,
            skip_existing=skip_ex,
            clip_start=clip_start,
            clip_end=clip_end,
        )
        self.download_worker.progress.connect(self._on_download_progress)
        self.download_worker.log.connect(self.append_log)
        self.download_worker.finished.connect(self._on_download_finished)
        self.download_worker.start()

    def _on_download_progress(self, data: dict):
        stage = data.get("stage")
        if stage == "downloading":
            pct = int(data.get("percent", 0))
            self.progress_bar.setValue(pct)
            self.lbl_stage_pill.setText("DOWNLOADING")
            self.lbl_stage_pill.setObjectName("InfoPill")
            self._repolish(self.lbl_stage_pill)
            self.lbl_progress_status.setText(f"Downloading audio stream · {pct}%")
            self.lbl_progress_details.setText(
                f"{data.get('filename', '')}  |  {data.get('speed_str', 'N/A')}  |  ETA {data.get('eta_str', '00:00')}"
            )
        elif stage == "retrying":
            self.progress_bar.setValue(0)
            self.lbl_stage_pill.setText("RETRYING")
            self.lbl_stage_pill.setObjectName("WarnPill")
            self._repolish(self.lbl_stage_pill)
            self.lbl_progress_status.setText(data.get("message", "Retrying with fallback client..."))
            self.lbl_progress_details.setText("Switching YouTube stream client automatically...")
        elif stage == "converting":
            self.progress_bar.setValue(100)
            self.lbl_stage_pill.setText("CONVERTING")
            self.lbl_stage_pill.setObjectName("SpecPill")
            self._repolish(self.lbl_stage_pill)
            self.lbl_progress_status.setText(data.get("message", "Running FFmpeg mastering..."))
            self.lbl_progress_details.setText("Removing source intermediates and embedding cover artwork...")
        elif stage == "tagging":
            self.lbl_stage_pill.setText("TAGGING")
            self.lbl_stage_pill.setObjectName("SpecPill")
            self._repolish(self.lbl_stage_pill)
            self.lbl_progress_status.setText(data.get("message", "Writing metadata tags..."))

    def _on_download_finished(self, res: dict):
        self.btn_download.setEnabled(True)
        self.btn_download.setText(self._get_primary_button_label())
        self.btn_cancel.setVisible(False)
        self.btn_cancel.setEnabled(True)

        if res.get("success"):
            files = res.get("files", [])
            preset_key = self.combo_preset.currentData() or "mp3_vbr0"
            self.lbl_stage_pill.setText("COMPLETE")
            self.lbl_stage_pill.setObjectName("SuccessPill")
            self._repolish(self.lbl_stage_pill)
            self.progress_bar.setValue(100)
            self.lbl_progress_status.setText(f"Saved {len(files)} audio file(s) to your library.")
            self.lbl_progress_details.setText(os.path.basename(files[0]) if files else "")

            if files:
                self.last_completed_file = files[0]
                self.btn_result_play.setVisible(True)
                self.btn_result_spec.setVisible(True)
                self._record_history_files(
                    files,
                    preset_key,
                    source_url=self.txt_url.text().strip(),
                    artist=self.txt_artist.text().strip() if len(files) == 1 else "",
                    title=self.txt_title.text().strip() if len(files) == 1 else "",
                )
                self.audio_player.play_file(files[0])
                if self.chk_open_done.isChecked():
                    self._reveal_path(files[0], select=True)
        else:
            err = clean_ansi_text(res.get("error", "Unknown error encountered."))
            display_err = res.get("friendly_error") or format_friendly_error(err)
            self.lbl_stage_pill.setText("FAILED")
            self.lbl_stage_pill.setObjectName("DangerPill")
            self._repolish(self.lbl_stage_pill)
            self.lbl_progress_status.setText("Conversion failed")
            self.lbl_progress_details.setText(display_err.splitlines()[0])
            show_dialog(self, "Download Error", display_err, kind="error", details=err)

    # ------------------------------------------------------------------
    # Batch Queue
    # ------------------------------------------------------------------
    def _append_batch_text(self, text: str):
        existing = self.txt_batch_input.toPlainText()
        new_text = (existing.rstrip() + "\n" + text.strip()) if existing.strip() else text.strip()
        self.txt_batch_input.setPlainText(new_text)

    def _paste_multi_clipboard(self):
        text = QApplication.clipboard().text().strip()
        if text:
            self._append_batch_text(text)

    def _load_batch_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Import Text File with URLs", "", "Text files (*.txt);;All files (*.*)"
        )
        if path and os.path.isfile(path):
            self._load_batch_from_path(path)

    def _load_batch_from_path(self, path: str):
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                self.txt_batch_input.setPlainText(f.read())
        except Exception as e:
            show_dialog(self, "File Error", f"Unable to read file: {e}", kind="error", details=str(e))

    def _clear_batch(self):
        self.txt_batch_input.clear()
        self.table_batch.setRowCount(0)
        self.batch_urls = []
        self.batch_failed_urls = []
        self.btn_retry_failed.setEnabled(False)
        self.overall_progress_bar.setValue(0)
        self.lbl_batch_count.setText("0 queued")
        self.btn_batch_start.setText("Convert All (0)")
        self._update_nav_counts()

    def _retry_failed_batch(self):
        if not self.batch_failed_urls:
            return
        self.txt_batch_input.setPlainText("\n".join(self.batch_failed_urls))
        self.batch_failed_urls = []
        self.btn_retry_failed.setEnabled(False)
        self.start_batch_download()

    def _on_batch_text_changed(self):
        urls = parse_url_list(self.txt_batch_input.toPlainText())
        self.batch_urls = urls
        self.lbl_batch_count.setText(f"{len(urls)} queued")
        self.btn_batch_start.setText(f"Convert All ({len(urls)})")
        self._update_nav_counts()

        self.table_batch.setRowCount(len(urls))
        for row, u in enumerate(urls):
            n_item = QTableWidgetItem(str(row + 1))
            n_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            u_item = QTableWidgetItem(u)
            s_item = QTableWidgetItem("Queued")
            s_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            s_item.setForeground(QColor("#A1A1AA"))
            self.table_batch.setItem(row, 0, n_item)
            self.table_batch.setItem(row, 1, u_item)
            self.table_batch.setItem(row, 2, s_item)

            btn_rm = QPushButton()
            btn_rm.setObjectName("IconBtn")
            btn_rm.setIcon(svg_icon("close", "#71717A", 12))
            btn_rm.setIconSize(QSize(12, 12))
            btn_rm.setToolTip("Remove from queue")
            btn_rm.clicked.connect(lambda _c=False, target_url=u: self._remove_batch_url(target_url))
            self.table_batch.setCellWidget(row, 3, btn_rm)

    def _remove_batch_url(self, target_url: str):
        remaining = [u for u in self.batch_urls if u != target_url]
        self.txt_batch_input.setPlainText("\n".join(remaining))

    def start_batch_download(self):
        if not self.batch_urls:
            show_dialog(self, "Queue Empty", "Add YouTube URLs or import a .txt file first.", kind="warning")
            return

        self.batch_failed_urls = []
        self.btn_retry_failed.setEnabled(False)
        self.btn_batch_start.setEnabled(False)
        self.btn_batch_start.setText("Processing Queue...")
        self.btn_batch_cancel.setVisible(True)
        self.overall_progress_bar.setValue(0)
        self.lbl_overall_status.setText("Starting batch conversion...")

        self.batch_worker = BatchDownloadWorker(
            self.converter,
            list(self.batch_urls),
            self._current_output_dir(),
            self.combo_preset.currentData() or "mp3_vbr0",
            self._get_selected_cookies(),
            normalize=self.chk_normalize.isChecked(),
            auto_clean=self.chk_auto_clean.isChecked(),
            embed_artwork=self.chk_embed_art.isChecked(),
            filename_template=self.combo_template.currentData() or "{artist} - {title}",
            skip_existing=self.chk_skip_existing.isChecked(),
        )
        self.batch_worker.item_progress.connect(self._on_batch_item_progress)
        self.batch_worker.overall_progress.connect(self._on_batch_overall_progress)
        self.batch_worker.log.connect(self.append_log)
        self.batch_worker.finished.connect(self._on_batch_finished)
        self.batch_worker.start()

    def _on_batch_item_progress(self, idx: int, data: dict):
        stage = data.get("stage")
        status_text, color = "Working...", "#94A3B8"
        if stage == "starting":
            status_text, color = "Starting...", "#38BDF8"
        elif stage == "downloading":
            pct = int(data.get("percent", 0))
            status_text, color = f"{pct}%", "#38BDF8"
        elif stage == "retrying":
            status_text, color = "Retrying...", "#FBBF24"
        elif stage == "converting":
            status_text, color = "Converting...", "#FBBF24"
        elif stage == "tagging":
            status_text, color = "Tagging...", "#A5B4FC"
        elif stage == "completed":
            status_text, color = "Ready ✓", "#4ADE80"
            files = data.get("files", [])
            if files:
                src_u = self.batch_urls[idx] if 0 <= idx < len(self.batch_urls) else ""
                self._record_history_files(files, self.combo_preset.currentData() or "", source_url=src_u)
        elif stage == "error":
            status_text, color = "Failed", "#FB7185"
            if 0 <= idx < len(self.batch_urls):
                failed_u = self.batch_urls[idx]
                if failed_u not in self.batch_failed_urls:
                    self.batch_failed_urls.append(failed_u)

        item = QTableWidgetItem(status_text)
        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        item.setForeground(QColor(color))
        self.table_batch.setItem(idx, 2, item)

    def _on_batch_overall_progress(self, data: dict):
        curr = data.get("current_index", 0)
        total = data.get("total_items", 0)
        pct = int(data.get("overall_percent", 0))
        self.lbl_overall_status.setText(f"Processing {curr} of {total} tracks ({pct}%)")
        self.overall_progress_bar.setValue(pct)

    def _on_batch_finished(self, res: dict):
        self.btn_batch_start.setEnabled(True)
        self.btn_batch_start.setText(f"Convert All ({len(self.batch_urls)})")
        self.btn_batch_cancel.setVisible(False)
        self.btn_batch_cancel.setEnabled(True)
        self.btn_retry_failed.setEnabled(bool(self.batch_failed_urls))

        done = len(res.get("downloaded_files", []))
        failed = len(self.batch_failed_urls)
        if res.get("success"):
            self.overall_progress_bar.setValue(100)
            msg = f"Completed: {done} track(s) saved"
            if failed:
                msg += f"  ·  {failed} failed (click Retry Failed)"
            self.lbl_overall_status.setText(msg)
        else:
            self.lbl_overall_status.setText(f"Batch stopped: {done} track(s) completed.")

    def cancel_download(self):
        if self.converter:
            self.converter.cancel()
        self.lbl_progress_status.setText("Cancelling...")
        self.lbl_overall_status.setText("Cancelling batch...")
        self.btn_cancel.setEnabled(False)
        self.btn_batch_cancel.setEnabled(False)

    # ------------------------------------------------------------------
    # Library (Persistent History)
    # ------------------------------------------------------------------
    def _record_history_files(
        self,
        files: list,
        preset: str,
        source_url: str = "",
        artist: str = "",
        title: str = "",
    ):
        existing_paths = {os.path.normcase(os.path.abspath(x.get("filepath", ""))) for x in self.history_items}
        for f in files:
            norm_f = os.path.normcase(os.path.abspath(f))
            art, tit = artist, title
            if not art and not tit:
                stem = os.path.splitext(os.path.basename(f))[0]
                if " - " in stem:
                    art, tit = [p.strip() for p in stem.split(" - ", 1)]
                else:
                    tit = stem
            entry = build_history_entry(f, artist=art, title=tit, preset=preset, source_url=source_url)
            if norm_f in existing_paths:
                self.history_items = [x for x in self.history_items if os.path.normcase(os.path.abspath(x.get("filepath", ""))) != norm_f]
            self.history_items.insert(0, entry)
            existing_paths.add(norm_f)
        save_history(self.history_items)
        self._rebuild_library_list()

    def _prune_missing_history(self):
        before = len(self.history_items)
        self.history_items = [x for x in self.history_items if os.path.isfile(x.get("filepath", ""))]
        removed = before - len(self.history_items)
        if removed > 0:
            save_history(self.history_items)
            self._rebuild_library_list()
            self.append_log(f"Pruned {removed} missing library entry(s).")

    def _set_lib_filter(self, ext: str):
        self.active_filter_ext = ext
        self._rebuild_library_list()

    def _remove_history_entry(self, filepath: str):
        norm = os.path.normcase(os.path.abspath(filepath))
        self.history_items = [x for x in self.history_items if os.path.normcase(os.path.abspath(x.get("filepath", ""))) != norm]
        save_history(self.history_items)
        self._rebuild_library_list()

    def _clear_history(self):
        if not self.history_items:
            return
        if ask_confirm(
            self,
            "Clear Library History",
            "Remove all entries from the history list? Your audio files on disk will NOT be deleted.",
        ):
            self.history_items = []
            save_history(self.history_items)
            self._rebuild_library_list()

    def _rebuild_library_list(self):
        while self.lib_list_layout.count():
            child = self.lib_list_layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()

        query = self.txt_lib_search.text().strip().lower() if hasattr(self, "txt_lib_search") else ""
        filt = self.active_filter_ext

        matched = []
        for item in self.history_items:
            fp = item.get("filepath", "")
            ext = (item.get("ext") or os.path.splitext(fp)[1].replace(".", "")).upper()
            haystack = " ".join((
                os.path.basename(fp),
                str(item.get("artist", "")),
                str(item.get("title", "")),
                ext,
            )).lower()
            if filt != "ALL" and ext != filt:
                continue
            if query and query not in haystack:
                continue
            matched.append(item)

        self.lbl_lib_count.setText(f"{len(self.history_items)} track{'s' if len(self.history_items) != 1 else ''}")

        if not matched:
            empty = QFrame()
            empty.setObjectName("CardSubtle")
            el = QVBoxLayout(empty)
            el.setContentsMargins(24, 36, 24, 36)
            el.setSpacing(8)
            el.setAlignment(Qt.AlignmentFlag.AlignCenter)

            ico = QLabel()
            ico.setPixmap(svg_pixmap("music", "#475569", 36))
            ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
            el.addWidget(ico)

            msg = QLabel("No tracks yet" if not self.history_items else "No matching tracks")
            msg.setStyleSheet("font-size: 13px; font-weight: 600; color: #A1A1AA;")
            msg.setAlignment(Qt.AlignmentFlag.AlignCenter)
            el.addWidget(msg)
            self.lib_list_layout.addWidget(empty)
            return

        for item in matched[:100]:
            row = HistoryListItem(
                item.get("filepath", ""),
                timestamp=item.get("timestamp", ""),
                source_url=item.get("source_url", ""),
            )
            row.play_requested.connect(self.audio_player.play_file)
            row.spectrum_requested.connect(self._show_spectrogram)
            row.remove_requested.connect(self._remove_history_entry)
            row.copy_url_requested.connect(lambda u: QApplication.clipboard().setText(u))
            self.lib_list_layout.addWidget(row)

    # ------------------------------------------------------------------
    # Cookies, Diagnostics & Dialogs
    # ------------------------------------------------------------------
    def _browse_cookie_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select cookies.txt File", "", "Cookie/Text files (*.txt *.cookies);;All files (*.*)"
        )
        if path and os.path.isfile(path):
            self.custom_cookie_path = path
            self._save_setting("custom_cookie_path", path)
            item_text = f"File: {os.path.basename(path)}"
            idx = self.combo_browser.findText(item_text)
            if idx == -1:
                self.combo_browser.addItem(item_text)
                idx = self.combo_browser.count() - 1
            self.combo_browser.setCurrentIndex(idx)
            self.append_log(f"Loaded custom cookies file: {path}")

    def _get_selected_cookies(self):
        text = self.combo_browser.currentText()
        if text.startswith("File:") and self.custom_cookie_path and os.path.isfile(self.custom_cookie_path):
            return self.custom_cookie_path
        low = text.lower()
        for b in ("chrome", "edge", "firefox", "brave"):
            if b in low:
                return b
        return None

    def append_log(self, text: str):
        self.log_console.append(clean_ansi_text(text))
        sb = self.log_console.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _copy_log(self):
        QApplication.clipboard().setText(self.log_console.toPlainText())

    def _show_spectrogram(self, filepath: str):
        if not filepath or not os.path.exists(filepath):
            return
        SpectrogramDialog(filepath, self).exec()

    def _repolish(self, widget: QWidget):
        widget.style().unpolish(widget)
        widget.style().polish(widget)

    def closeEvent(self, event):
        if hasattr(self, "_auto_inspect_timer"):
            self._auto_inspect_timer.stop()
        if self.converter:
            self.converter.cancel()
        if hasattr(self, "audio_player") and self.audio_player:
            try:
                self.audio_player.player.stop()
            except Exception:
                pass
        for worker in (self.info_worker, self.search_worker, self.download_worker, self.batch_worker):
            if worker and worker.isRunning():
                try:
                    worker.quit()
                    worker.wait(500)
                except Exception:
                    pass
        super().closeEvent(event)
