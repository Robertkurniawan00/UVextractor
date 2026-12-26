"""
Modern reusable Studio UI components for YouXtractor.
Includes ToggleSwitch, UrlDropFrame, VideoPreviewCard, AudioPlayerWidget, and HistoryListItem.
"""

import os
import subprocess
from threading import Thread
from urllib.request import Request, urlopen

from PyQt6.QtCore import Qt, QUrl, QRectF, pyqtSignal, QSize
from PyQt6.QtGui import QColor, QImage, QPainter, QPainterPath, QPixmap
from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer
from PyQt6.QtWidgets import (
    QApplication, QDialog, QFrame, QHBoxLayout, QLabel, QPushButton,
    QSlider, QSizePolicy, QVBoxLayout, QWidget,
)

from core.converter import extract_cover_art_bytes
from ui.icons import svg_icon, svg_pixmap


class ToggleSwitch(QWidget):
    """Sleek modern pill toggle switch with clean label."""

    toggled = pyqtSignal(bool)

    def __init__(self, label: str = "", checked: bool = False, tooltip: str = "", parent=None):
        super().__init__(parent)
        self._checked = bool(checked)
        self._label_text = label
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        if tooltip:
            self.setToolTip(tooltip)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(10)

        self._pill = _SwitchPill(self._checked, self)
        self._pill.toggled.connect(self._on_pill_toggled)
        layout.addWidget(self._pill)

        if label:
            self._lbl = QLabel(label)
            self._lbl.setStyleSheet("font-size: 12px; font-weight: 500; color: #E2E8F0; background: transparent;")
            self._lbl.setWordWrap(True)
            layout.addWidget(self._lbl, stretch=1)
        else:
            self._lbl = None

    def _on_pill_toggled(self, val: bool):
        self._checked = val
        self.toggled.emit(val)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._pill.setChecked(not self._pill.isChecked())
        super().mousePressEvent(event)

    def isChecked(self) -> bool:
        return self._pill.isChecked()

    def setChecked(self, val: bool, emit: bool = False):
        self._checked = bool(val)
        self._pill.setChecked(bool(val), emit=emit)


class _SwitchPill(QWidget):
    toggled = pyqtSignal(bool)

    def __init__(self, checked: bool = False, parent=None):
        super().__init__(parent)
        self._checked = checked
        self.setFixedSize(36, 20)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def isChecked(self) -> bool:
        return self._checked

    def setChecked(self, val: bool, emit: bool = True):
        val = bool(val)
        if self._checked != val:
            self._checked = val
            self.update()
            if emit:
                self.toggled.emit(val)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.setChecked(not self._checked)
            event.accept()
            return
        super().mousePressEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        track_color = QColor("#F4F4F5") if self._checked else QColor("#24242C")
        border_color = QColor("#FFFFFF") if self._checked else QColor("#383844")
        p.setPen(border_color)
        p.setBrush(track_color)
        p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 9.5, 9.5)

        thumb_x = self.width() - 17 if self._checked else 3
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#09090B") if self._checked else QColor("#A1A1AA"))
        p.drawEllipse(QRectF(thumb_x, 3, 14, 14))
        p.end()


class ClickSeekSlider(QSlider):
    """Horizontal slider that jumps directly to clicked position."""

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.width() > 0:
            ratio = max(0.0, min(1.0, event.position().x() / self.width()))
            val = int(self.minimum() + ratio * (self.maximum() - self.minimum()))
            self.setValue(val)
            self.sliderMoved.emit(val)
            event.accept()
            return
        super().mousePressEvent(event)


class UrlDropFrame(QFrame):
    """Card container that accepts dropped URLs or .txt files."""

    url_dropped = pyqtSignal(str)
    file_dropped = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("DropZoneCard")
        self.setAcceptDrops(True)
        self.setProperty("dragOver", "false")

    def _set_drag_over(self, active: bool):
        self.setProperty("dragOver", "true" if active else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, event):
        md = event.mimeData()
        if md.hasUrls() or md.hasText():
            event.acceptProposedAction()
            self._set_drag_over(True)

    def dragLeaveEvent(self, event):
        self._set_drag_over(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        self._set_drag_over(False)
        md = event.mimeData()
        if md.hasUrls():
            for qurl in md.urls():
                if qurl.isLocalFile() and qurl.toLocalFile().lower().endswith(".txt"):
                    self.file_dropped.emit(qurl.toLocalFile())
                    event.acceptProposedAction()
                    return
                if qurl.scheme() in ("http", "https"):
                    self.url_dropped.emit(qurl.toString().strip())
                    event.acceptProposedAction()
                    return
        if md.hasText():
            text = md.text().strip()
            if text:
                self.url_dropped.emit(text)
                event.acceptProposedAction()


class RoundedThumbnailLabel(QLabel):
    """Rounded image container with clean SVG placeholder and optional duration overlay."""

    def __init__(self, width: int = 160, height: int = 90, radius: int = 10, parent=None):
        super().__init__(parent)
        self._w = width
        self._h = height
        self._radius = radius
        self._pixmap = None
        self._badge_text = ""
        self._placeholder = svg_pixmap("music", color="#475569", size=max(18, min(width, height) // 3))
        self.setFixedSize(width, height)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)

    def set_image(self, pixmap: QPixmap):
        self._pixmap = pixmap
        self.update()

    def clear_image(self):
        self._pixmap = None
        self._badge_text = ""
        self.update()

    def set_badge(self, text: str):
        self._badge_text = text
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, self.width(), self.height()), self._radius, self._radius)
        painter.setClipPath(path)

        painter.fillRect(self.rect(), QColor("#181D29"))

        if self._pixmap and not self._pixmap.isNull():
            scaled = self._pixmap.scaled(
                self.size(),
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            x = (self.width() - scaled.width()) // 2
            y = (self.height() - scaled.height()) // 2
            painter.drawPixmap(x, y, scaled)
        else:
            pw = self._placeholder.width() / self._placeholder.devicePixelRatio()
            ph = self._placeholder.height() / self._placeholder.devicePixelRatio()
            painter.drawPixmap(int((self.width() - pw) / 2), int((self.height() - ph) / 2), self._placeholder)

        if self._badge_text:
            font = painter.font()
            font.setPointSize(8)
            font.setBold(True)
            painter.setFont(font)
            fm = painter.fontMetrics()
            tw = fm.horizontalAdvance(self._badge_text) + 12
            th = fm.height() + 4
            bx = self.width() - tw - 6
            by = self.height() - th - 6
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(9, 11, 16, 215))
            painter.drawRoundedRect(QRectF(bx, by, tw, th), 5, 5)
            painter.setPen(QColor("#F8FAFC"))
            painter.drawText(QRectF(bx, by, tw, th), Qt.AlignmentFlag.AlignCenter, self._badge_text)

        painter.setClipping(False)
        painter.setPen(QColor("#252C3B"))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), self._radius, self._radius)
        painter.end()


class VideoPreviewCard(QFrame):
    """Rich media preview card with rounded thumbnail, duration overlay, and stream spec pills."""

    thumbnail_loaded = pyqtSignal(QPixmap)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.setVisible(False)
        self._load_gen = 0
        self.init_ui()
        self.thumbnail_loaded.connect(self.thumb_label.set_image)

    def init_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 10, 14, 10)
        layout.setSpacing(14)

        self.thumb_label = RoundedThumbnailLabel(144, 81, radius=8)
        layout.addWidget(self.thumb_label)

        meta = QVBoxLayout()
        meta.setSpacing(6)
        meta.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        self.title_label = QLabel("Track Title")
        self.title_label.setStyleSheet("font-size: 15px; font-weight: 700; color: #F8FAFC;")
        self.title_label.setWordWrap(True)
        meta.addWidget(self.title_label)

        self.channel_label = QLabel("Artist / Channel")
        self.channel_label.setStyleSheet("font-size: 12px; color: #94A3B8; font-weight: 500;")
        meta.addWidget(self.channel_label)

        pills_row = QHBoxLayout()
        pills_row.setSpacing(8)

        self.stream_spec_label = QLabel("OPUS 48kHz · ~160 kbps")
        self.stream_spec_label.setObjectName("SpecPill")
        pills_row.addWidget(self.stream_spec_label)

        self.size_pill = QLabel("~4.2 MB")
        self.size_pill.setObjectName("InfoPill")
        self.size_pill.setVisible(False)
        pills_row.addWidget(self.size_pill)

        self.year_pill = QLabel("2025")
        self.year_pill.setObjectName("FormatPill")
        self.year_pill.setVisible(False)
        pills_row.addWidget(self.year_pill)

        pills_row.addStretch()
        meta.addLayout(pills_row)

        layout.addLayout(meta, stretch=1)

    def clear(self):
        self._load_gen += 1
        self.thumb_label.clear_image()
        self.setVisible(False)

    def set_data(self, data: dict):
        if not data:
            self.clear()
            return

        self._load_gen += 1
        current_gen = self._load_gen
        self.thumb_label.clear_image()

        if data.get("is_playlist"):
            self.title_label.setText(data.get("title", "YouTube Playlist"))
            count = data.get("count", 0)
            uploader = data.get("uploader", "Unknown")
            self.channel_label.setText(f"{uploader}  ·  {count} tracks")
            self.thumb_label.set_badge(f"{count} tracks")
            self.stream_spec_label.setText("PLAYLIST BATCH")
            self.size_pill.setVisible(False)
            self.year_pill.setVisible(False)
        else:
            self.title_label.setText(data.get("title", "Track"))
            channel = data.get("uploader", "Artist")
            dur = data.get("duration_str", "00:00")
            self.channel_label.setText(channel)
            self.thumb_label.set_badge(dur)

            codec = str(data.get("src_codec", "Opus")).upper()
            bitrate = data.get("src_bitrate", 160)
            sample = data.get("src_samplerate", 48000)
            self.stream_spec_label.setText(f"{codec} · ~{bitrate} kbps · {int(sample/1000)}kHz")

            est_mb = data.get("estimated_size_mb") or 0
            if est_mb > 0:
                self.size_pill.setText(f"~{est_mb:.1f} MB src")
                self.size_pill.setVisible(True)
            else:
                self.size_pill.setVisible(False)

            year = data.get("upload_year", "")
            if year:
                self.year_pill.setText(str(year))
                self.year_pill.setVisible(True)
            else:
                self.year_pill.setVisible(False)

        thumb_url = data.get("thumbnail")
        if thumb_url:
            self._load_thumbnail(thumb_url, current_gen)

        self.setVisible(True)

    def _load_thumbnail(self, url: str, gen: int):
        def _fetch():
            try:
                req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urlopen(req, timeout=5) as resp:
                    raw = resp.read()
                if gen != self._load_gen:
                    return
                img = QImage()
                if img.loadFromData(raw):
                    self.thumbnail_loaded.emit(QPixmap.fromImage(img))
            except Exception:
                pass

        Thread(target=_fetch, daemon=True).start()


class AudioPlayerWidget(QFrame):
    """Studio docked mini audio player with album art, circular transport, and SVG controls."""

    spectrum_requested = pyqtSignal(str)
    volume_changed = pyqtSignal(int)

    def __init__(self, initial_volume: int = 85, parent=None):
        super().__init__(parent)
        self.setObjectName("FooterDock")
        self.current_filepath = ""
        self.setVisible(False)
        self.setFixedHeight(72)
        self.init_player(initial_volume)
        self.init_ui(initial_volume)

    def init_player(self, initial_volume: int):
        self.player = QMediaPlayer()
        self.audio_output = QAudioOutput()
        self.player.setAudioOutput(self.audio_output)
        self.audio_output.setVolume(max(0, min(100, initial_volume)) / 100.0)

        self.player.positionChanged.connect(self._on_position_changed)
        self.player.durationChanged.connect(self._on_duration_changed)
        self.player.playbackStateChanged.connect(self._on_state_changed)

    def init_ui(self, initial_volume: int):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 10, 18, 10)
        layout.setSpacing(14)

        # Album art
        self.art_label = RoundedThumbnailLabel(46, 46, radius=8)
        layout.addWidget(self.art_label)

        # Track info (left-center)
        info_col = QVBoxLayout()
        info_col.setSpacing(2)
        info_col.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        self.file_title = QLabel("No active track")
        self.file_title.setStyleSheet("font-size: 13px; font-weight: 600; color: #F8FAFC;")
        self.file_title.setMinimumWidth(140)
        self.file_title.setMaximumWidth(280)
        info_col.addWidget(self.file_title)

        self.file_meta = QLabel("Ready to play")
        self.file_meta.setStyleSheet("font-size: 11px; color: #64748B;")
        info_col.addWidget(self.file_meta)

        layout.addLayout(info_col)

        # Transport + Scrub bar (center)
        transport_col = QVBoxLayout()
        transport_col.setSpacing(4)
        transport_col.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        top_t = QHBoxLayout()
        top_t.setSpacing(10)

        self.btn_play = QPushButton()
        self.btn_play.setObjectName("PlayCircleBtn")
        self.btn_play.setFixedSize(40, 40)
        self.btn_play.setIcon(svg_icon("play", "#0B0D12", 16))
        self.btn_play.setIconSize(QSize(16, 16))
        self.btn_play.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_play.setToolTip("Play / Pause")
        self.btn_play.clicked.connect(self.toggle_play)
        layout.addWidget(self.btn_play)

        self.time_cur = QLabel("00:00")
        self.time_cur.setStyleSheet("font-family: 'Cascadia Mono', monospace; font-size: 11px; color: #94A3B8;")
        top_t.addWidget(self.time_cur)

        self.slider = ClickSeekSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 1000)
        self.slider.sliderMoved.connect(self._set_position)
        top_t.addWidget(self.slider, stretch=1)

        self.time_tot = QLabel("00:00")
        self.time_tot.setStyleSheet("font-family: 'Cascadia Mono', monospace; font-size: 11px; color: #64748B;")
        top_t.addWidget(self.time_tot)

        transport_col.addLayout(top_t)
        layout.addLayout(transport_col, stretch=1)

        # Volume
        vol_row = QHBoxLayout()
        vol_row.setSpacing(6)

        self.btn_mute = QPushButton()
        self.btn_mute.setObjectName("IconBtn")
        self.btn_mute.setFixedSize(32, 32)
        self.btn_mute.setIcon(svg_icon("volume", "#94A3B8", 16))
        self.btn_mute.setIconSize(QSize(16, 16))
        self.btn_mute.setToolTip("Mute / Unmute")
        self.btn_mute.clicked.connect(self._toggle_mute)
        vol_row.addWidget(self.btn_mute)

        self.vol_slider = QSlider(Qt.Orientation.Horizontal)
        self.vol_slider.setRange(0, 100)
        self.vol_slider.setValue(max(0, min(100, initial_volume)))
        self.vol_slider.setFixedWidth(78)
        self.vol_slider.valueChanged.connect(self._on_volume_changed)
        vol_row.addWidget(self.vol_slider)

        layout.addLayout(vol_row)

        # Right actions
        self.btn_spectrum = QPushButton("Spectrum")
        self.btn_spectrum.setObjectName("GhostBtn")
        self.btn_spectrum.setIcon(svg_icon("spectrum", "#D4D4D8", 15))
        self.btn_spectrum.setIconSize(QSize(15, 15))
        self.btn_spectrum.clicked.connect(self._open_spectrum)
        layout.addWidget(self.btn_spectrum)

        self.btn_open_folder = QPushButton()
        self.btn_open_folder.setObjectName("IconBtn")
        self.btn_open_folder.setFixedSize(32, 32)
        self.btn_open_folder.setIcon(svg_icon("folder", "#94A3B8", 16))
        self.btn_open_folder.setIconSize(QSize(16, 16))
        self.btn_open_folder.setToolTip("Reveal in Explorer")
        self.btn_open_folder.clicked.connect(self._open_in_explorer)
        layout.addWidget(self.btn_open_folder)

        self.btn_close = QPushButton()
        self.btn_close.setObjectName("IconBtn")
        self.btn_close.setFixedSize(28, 28)
        self.btn_close.setIcon(svg_icon("close", "#64748B", 14))
        self.btn_close.setIconSize(QSize(14, 14))
        self.btn_close.setToolTip("Stop and hide player")
        self.btn_close.clicked.connect(self.stop_and_hide)
        layout.addWidget(self.btn_close)

    def _open_spectrum(self):
        if self.current_filepath and os.path.exists(self.current_filepath):
            self.spectrum_requested.emit(self.current_filepath)

    def play_file(self, filepath: str):
        if not os.path.exists(filepath):
            return

        self.current_filepath = filepath
        filename = os.path.basename(filepath)
        base, ext = os.path.splitext(filename)
        size_mb = os.path.getsize(filepath) / (1024 * 1024)
        self.file_title.setText(base)
        self.file_title.setToolTip(filename)
        self.file_meta.setText(f"{ext.upper().replace('.', '')}  ·  {size_mb:.2f} MB")

        # Load embedded album art if available
        self.art_label.clear_image()
        art_bytes = extract_cover_art_bytes(filepath)
        if art_bytes:
            img = QImage()
            if img.loadFromData(art_bytes):
                self.art_label.set_image(QPixmap.fromImage(img))

        self.player.setSource(QUrl.fromLocalFile(filepath))
        self.player.play()
        self.setVisible(True)

    def stop_and_hide(self):
        self.player.stop()
        self.setVisible(False)

    def toggle_play(self):
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def _set_position(self, pos):
        dur = self.player.duration()
        if dur > 0:
            self.player.setPosition(int((pos / 1000.0) * dur))

    def _on_position_changed(self, position):
        dur = self.player.duration()
        if dur > 0:
            self.slider.blockSignals(True)
            self.slider.setValue(int((position / dur) * 1000))
            self.slider.blockSignals(False)
            self._update_time_labels(position, dur)

    def _on_duration_changed(self, duration):
        self._update_time_labels(self.player.position(), duration)

    def _update_time_labels(self, pos, dur):
        p_s = max(0, int(pos // 1000))
        d_s = max(0, int(dur // 1000))
        self.time_cur.setText(f"{p_s // 60:02d}:{p_s % 60:02d}")
        self.time_tot.setText(f"{d_s // 60:02d}:{d_s % 60:02d}")

    def _on_state_changed(self, state):
        if state == QMediaPlayer.PlaybackState.PlayingState:
            self.btn_play.setIcon(svg_icon("pause", "#0B0D12", 16))
        else:
            self.btn_play.setIcon(svg_icon("play", "#0B0D12", 16))

    def _toggle_mute(self):
        muted = not self.audio_output.isMuted()
        self.audio_output.setMuted(muted)
        self.btn_mute.setIcon(svg_icon("mute" if muted else "volume", "#FB7185" if muted else "#94A3B8", 16))

    def _on_volume_changed(self, val: int):
        self.audio_output.setVolume(val / 100.0)
        if self.audio_output.isMuted() and val > 0:
            self.audio_output.setMuted(False)
            self.btn_mute.setIcon(svg_icon("volume", "#94A3B8", 16))
        self.volume_changed.emit(val)

    def _open_in_explorer(self):
        if self.current_filepath and os.path.exists(self.current_filepath):
            subprocess.run(["explorer", f"/select,{os.path.normpath(self.current_filepath)}"])
        elif self.current_filepath:
            folder = os.path.dirname(self.current_filepath)
            if os.path.exists(folder):
                subprocess.run(["explorer", os.path.normpath(folder)])


class SearchResultItem(QFrame):
    """Compact YouTube Music search result row with async cover art and quick actions."""

    select_requested = pyqtSignal(dict)
    queue_requested = pyqtSignal(dict)
    convert_requested = pyqtSignal(dict)
    thumbnail_loaded = pyqtSignal(QPixmap)

    def __init__(self, item: dict, parent=None):
        super().__init__(parent)
        self.item = item
        self._alive = True
        self.setObjectName("HistoryRow")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.thumbnail_loaded.connect(self._apply_thumbnail)
        self.init_ui()
        thumb_url = item.get("thumbnail", "")
        if thumb_url:
            self._fetch_thumb(thumb_url)

    def init_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 9, 12, 9)
        layout.setSpacing(12)

        is_music = self.item.get("source") == "music"
        tw, th = (50, 50) if is_music else (80, 46)
        self.thumb = RoundedThumbnailLabel(tw, th, radius=7)
        dur = self.item.get("duration_str", "")
        if dur and not is_music:
            self.thumb.set_badge(dur)
        layout.addWidget(self.thumb)

        meta = QVBoxLayout()
        meta.setSpacing(3)
        meta.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        title = self.item.get("title", "Unknown Title")
        lbl_t = QLabel(title)
        lbl_t.setStyleSheet("font-size: 13px; font-weight: 600; color: #F4F4F5;")
        lbl_t.setToolTip(title)
        meta.addWidget(lbl_t)

        sub_row = QHBoxLayout()
        sub_row.setSpacing(7)

        artist = self.item.get("artist", "")
        album = self.item.get("album", "")
        views = self.item.get("views_str", "")
        parts = [p for p in (artist, album or views) if p]
        lbl_sub = QLabel("  ·  ".join(parts) if parts else "YouTube")
        lbl_sub.setStyleSheet("font-size: 11px; color: #A1A1AA;")
        sub_row.addWidget(lbl_sub)

        if dur and is_music:
            dur_pill = QLabel(dur)
            dur_pill.setObjectName("FormatPill")
            sub_row.addWidget(dur_pill)

        sub_row.addStretch()
        meta.addLayout(sub_row)
        layout.addLayout(meta, stretch=1)

        self.btn_queue = QPushButton("+ Queue")
        self.btn_queue.setObjectName("GhostBtn")
        self.btn_queue.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_queue.setToolTip("Add to Batch Queue")
        self.btn_queue.clicked.connect(self._on_queue)
        layout.addWidget(self.btn_queue)

        btn_sel = QPushButton("Select")
        btn_sel.setObjectName("SecondaryAccent")
        btn_sel.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_sel.setToolTip("Open in Extract to trim, edit tags, or pick format")
        btn_sel.clicked.connect(lambda: self.select_requested.emit(self.item))
        layout.addWidget(btn_sel)

        btn_conv = QPushButton("Convert")
        btn_conv.setStyleSheet(
            "background-color: #F4F4F5; border: 1px solid #FFFFFF; border-radius: 7px; "
            "color: #09090B; font-size: 12px; font-weight: 700; padding: 6px 14px;"
        )
        btn_conv.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_conv.setToolTip("Convert immediately with active format")
        btn_conv.clicked.connect(lambda: self.convert_requested.emit(self.item))
        layout.addWidget(btn_conv)

    def _on_queue(self):
        self.queue_requested.emit(self.item)
        self.btn_queue.setText("Added ✓")
        self.btn_queue.setEnabled(False)

    def _apply_thumbnail(self, pixmap: QPixmap):
        if self._alive:
            self.thumb.set_image(pixmap)

    def _fetch_thumb(self, url: str):
        def _load():
            try:
                req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urlopen(req, timeout=5) as resp:
                    raw = resp.read()
                if not self._alive:
                    return
                img = QImage()
                if img.loadFromData(raw):
                    self.thumbnail_loaded.emit(QPixmap.fromImage(img))
            except Exception:
                pass

        Thread(target=_load, daemon=True).start()

    def closeEvent(self, event):
        self._alive = False
        super().closeEvent(event)


class HistoryListItem(QFrame):
    """Library track row card with real embedded album art, format pill, and icon actions."""

    play_requested = pyqtSignal(str)
    spectrum_requested = pyqtSignal(str)
    remove_requested = pyqtSignal(str)
    copy_url_requested = pyqtSignal(str)

    def __init__(self, filepath: str, timestamp: str = "", source_url: str = "", parent=None):
        super().__init__(parent)
        self.filepath = filepath
        self.timestamp = timestamp
        self.source_url = source_url
        self.setObjectName("HistoryRow")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.init_ui()

    def init_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(12)

        exists = os.path.isfile(self.filepath)

        # Cover Art Thumbnail
        self.art = RoundedThumbnailLabel(44, 44, radius=7)
        if exists:
            raw_art = extract_cover_art_bytes(self.filepath)
            if raw_art:
                img = QImage()
                if img.loadFromData(raw_art):
                    self.art.set_image(QPixmap.fromImage(img))
        layout.addWidget(self.art)

        # Track Info
        meta = QVBoxLayout()
        meta.setSpacing(3)
        meta.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        filename = os.path.basename(self.filepath)
        base, ext = os.path.splitext(filename)
        name_lbl = QLabel(base)
        name_lbl.setStyleSheet(
            f"font-size: 13px; font-weight: 600; color: {'#F1F5F9' if exists else '#64748B'};"
        )
        name_lbl.setToolTip(self.filepath)
        meta.addWidget(name_lbl)

        sub_row = QHBoxLayout()
        sub_row.setSpacing(8)

        ext_pill = QLabel(ext.upper().replace(".", "") or "AUDIO")
        ext_pill.setObjectName("FormatPill")
        sub_row.addWidget(ext_pill)

        if exists:
            size_mb = os.path.getsize(self.filepath) / (1024 * 1024)
            info_text = f"{size_mb:.2f} MB"
            if self.timestamp:
                info_text += f"  ·  {self.timestamp}"
            sub_lbl = QLabel(info_text)
            sub_lbl.setStyleSheet("color: #64748B; font-size: 11px;")
            sub_row.addWidget(sub_lbl)
        else:
            miss_pill = QLabel("File moved / missing")
            miss_pill.setObjectName("WarnPill")
            sub_row.addWidget(miss_pill)

        sub_row.addStretch()
        meta.addLayout(sub_row)
        layout.addLayout(meta, stretch=1)

        # Actions
        btn_play = QPushButton("Play")
        btn_play.setObjectName("SecondaryAccent")
        btn_play.setIcon(svg_icon("play", "#F4F4F5", 11))
        btn_play.setIconSize(QSize(11, 11))
        btn_play.setEnabled(exists)
        btn_play.clicked.connect(lambda: self.play_requested.emit(self.filepath))
        layout.addWidget(btn_play)

        if self.source_url:
            btn_copy = QPushButton()
            btn_copy.setObjectName("IconBtn")
            btn_copy.setFixedSize(30, 30)
            btn_copy.setIcon(svg_icon("link", "#A1A1AA", 15))
            btn_copy.setIconSize(QSize(15, 15))
            btn_copy.setToolTip("Copy source URL")
            btn_copy.clicked.connect(lambda: self.copy_url_requested.emit(self.source_url))
            layout.addWidget(btn_copy)

        btn_spec = QPushButton()
        btn_spec.setObjectName("IconBtn")
        btn_spec.setFixedSize(30, 30)
        btn_spec.setIcon(svg_icon("spectrum", "#A1A1AA", 15))
        btn_spec.setIconSize(QSize(15, 15))
        btn_spec.setToolTip("Spectrogram")
        btn_spec.setEnabled(exists)
        btn_spec.clicked.connect(lambda: self.spectrum_requested.emit(self.filepath))
        layout.addWidget(btn_spec)

        btn_folder = QPushButton()
        btn_folder.setObjectName("IconBtn")
        btn_folder.setFixedSize(30, 30)
        btn_folder.setIcon(svg_icon("folder", "#A1A1AA", 15))
        btn_folder.setIconSize(QSize(15, 15))
        btn_folder.setToolTip("Reveal in Explorer")
        btn_folder.setEnabled(exists)
        btn_folder.clicked.connect(self._open_folder)
        layout.addWidget(btn_folder)

        btn_del = QPushButton()
        btn_del.setObjectName("IconBtn")
        btn_del.setFixedSize(30, 30)
        btn_del.setIcon(svg_icon("trash", "#71717A", 14))
        btn_del.setIconSize(QSize(14, 14))
        btn_del.setToolTip("Remove from list")
        btn_del.clicked.connect(lambda: self.remove_requested.emit(self.filepath))
        layout.addWidget(btn_del)

    def _open_folder(self):
        if os.path.exists(self.filepath):
            subprocess.run(["explorer", f"/select,{os.path.normpath(self.filepath)}"])


class StudioDialog(QDialog):
    """Minimal carbon-dark replacement for native QMessageBox dialogs."""

    def __init__(
        self,
        title: str,
        message: str,
        kind: str = "info",
        confirm: bool = False,
        details: str = "",
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(420)
        self.setMaximumWidth(540)
        self.setStyleSheet(
            """
            QDialog { background-color: #111115; color: #E4E4E7; border: 1px solid #26262E; }
            QLabel { background: transparent; color: #E4E4E7; }
            QPushButton {
                background-color: #1C1C22; border: 1px solid #2C2C35; border-radius: 7px;
                color: #E4E4E7; font-size: 12px; font-weight: 600; padding: 7px 16px;
            }
            QPushButton:hover { background-color: #272730; border-color: #3C3C48; color: #FFFFFF; }
            QPushButton#DlgPrimary {
                background-color: #F4F4F5; border: 1px solid #FFFFFF; color: #09090B;
            }
            QPushButton#DlgPrimary:hover { background-color: #FFFFFF; }
            QPushButton#DlgGhost {
                background-color: transparent; border: 1px solid #282832; color: #A1A1AA;
            }
            QPushButton#DlgGhost:hover { background-color: #1B1B22; color: #FAFAFA; }
            """
        )

        accent_map = {
            "error": ("close", "#FB7185", "#2A1418"),
            "warning": ("warning", "#FBBF24", "#271E0C"),
            "info": ("check", "#4ADE80", "#112218"),
            "question": ("sparkles", "#E4E4E7", "#1F1F26"),
        }
        icon_name, icon_color, badge_bg = accent_map.get(kind, accent_map["info"])

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(14)

        top = QHBoxLayout()
        top.setSpacing(12)
        top.setAlignment(Qt.AlignmentFlag.AlignTop)

        badge = QLabel()
        badge.setFixedSize(32, 32)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setStyleSheet(
            f"background-color: {badge_bg}; border: 1px solid {icon_color}44; border-radius: 8px;"
        )
        badge.setPixmap(svg_pixmap(icon_name, color=icon_color, size=16))
        top.addWidget(badge)

        text_col = QVBoxLayout()
        text_col.setSpacing(5)
        lbl_t = QLabel(title)
        lbl_t.setStyleSheet("font-size: 14px; font-weight: 700; color: #FAFAFA;")
        text_col.addWidget(lbl_t)

        lbl_m = QLabel(message)
        lbl_m.setWordWrap(True)
        lbl_m.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lbl_m.setStyleSheet("font-size: 12px; color: #CBD5E1; line-height: 1.4;")
        text_col.addWidget(lbl_m)
        top.addLayout(text_col, stretch=1)
        root.addLayout(top)

        btns = QHBoxLayout()
        btns.setSpacing(8)
        if details:
            btn_copy = QPushButton("Copy Details")
            btn_copy.setObjectName("DlgGhost")
            btn_copy.clicked.connect(lambda: QApplication.clipboard().setText(details))
            btns.addWidget(btn_copy)

        btns.addStretch()

        if confirm:
            btn_cancel = QPushButton("Cancel")
            btn_cancel.setObjectName("DlgGhost")
            btn_cancel.clicked.connect(self.reject)
            btns.addWidget(btn_cancel)

            btn_ok = QPushButton("Confirm")
            btn_ok.setObjectName("DlgPrimary")
            btn_ok.setDefault(True)
            btn_ok.clicked.connect(self.accept)
            btns.addWidget(btn_ok)
        else:
            btn_ok = QPushButton("OK")
            btn_ok.setObjectName("DlgPrimary")
            btn_ok.setDefault(True)
            btn_ok.clicked.connect(self.accept)
            btns.addWidget(btn_ok)

        root.addLayout(btns)


def show_dialog(parent, title: str, message: str, kind: str = "info", details: str = "") -> None:
    StudioDialog(title=title, message=message, kind=kind, confirm=False, details=details, parent=parent).exec()


def ask_confirm(parent, title: str, message: str) -> bool:
    return StudioDialog(title=title, message=message, kind="question", confirm=True, parent=parent).exec() == QDialog.DialogCode.Accepted
