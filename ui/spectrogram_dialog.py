"""
Audio Frequency Spectrogram & Cutoff Shelf Inspector Dialog.
"""

import os
import shutil

from PyQt6.QtCore import Qt, QThread, QSize, pyqtSignal
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout,
    QLabel, QProgressBar, QPushButton, QVBoxLayout,
)

from core.ffmpeg_setup import ensure_ffmpeg
from native.native_bridge import inspect_audio_fidelity, probe_audio_file
from ui.components import show_dialog
from ui.icons import svg_icon


class SpectrogramWorker(QThread):
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)

    def __init__(self, filepath: str, palette: str, ffmpeg_bin: str):
        super().__init__()
        self.filepath = filepath
        self.palette = palette
        self.ffmpeg_bin = ffmpeg_bin

    def run(self):
        try:
            res = inspect_audio_fidelity(
                audio_path=self.filepath,
                color_palette=self.palette,
                ffmpeg_bin=self.ffmpeg_bin,
            )
            if res.get("success"):
                res["probe"] = probe_audio_file(self.filepath)
                self.finished.emit(res)
            else:
                self.error.emit(res.get("error", "Analysis failed."))
        except Exception as e:
            self.error.emit(str(e))


class SpectrogramDialog(QDialog):
    """Studio-grade Audio Spectrogram & Frequency Shelf Inspector Dialog."""

    def __init__(self, filepath: str, parent=None):
        super().__init__(parent)
        self.filepath = filepath
        self.ffmpeg_info = ensure_ffmpeg()
        self.ffmpeg_bin = self.ffmpeg_info.get("ffmpeg") or "ffmpeg"
        self.current_analysis = None
        self._raw_pixmap = None
        self.worker = None

        self.setWindowTitle("Spectrogram Analyzer")
        self.resize(860, 600)
        self.setMinimumSize(740, 500)
        from ui.main_window import _build_runtime_stylesheet
        self.setStyleSheet(_build_runtime_stylesheet())

        self.init_ui()
        self.run_analysis("magma")

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(20, 18, 20, 18)
        main_layout.setSpacing(14)

        # Header card
        header_card = QFrame()
        header_card.setObjectName("Card")
        h_layout = QVBoxLayout(header_card)
        h_layout.setContentsMargins(16, 14, 16, 14)
        h_layout.setSpacing(8)

        top_meta = QHBoxLayout()
        self.lbl_title = QLabel(os.path.basename(self.filepath))
        self.lbl_title.setStyleSheet("font-size: 15px; font-weight: 700; color: #F8FAFC;")
        top_meta.addWidget(self.lbl_title, stretch=1)

        self.lbl_badge = QLabel("Analyzing...")
        self.lbl_badge.setObjectName("InfoPill")
        top_meta.addWidget(self.lbl_badge)
        h_layout.addLayout(top_meta)

        chips_row = QHBoxLayout()
        chips_row.setSpacing(8)
        ext = os.path.splitext(self.filepath)[1].upper().replace(".", "")
        size_mb = os.path.getsize(self.filepath) / (1024 * 1024) if os.path.isfile(self.filepath) else 0
        self.pill_fmt = QLabel(ext or "AUDIO")
        self.pill_fmt.setObjectName("FormatPill")
        chips_row.addWidget(self.pill_fmt)

        self.pill_size = QLabel(f"{size_mb:.2f} MB")
        self.pill_size.setObjectName("InfoPill")
        chips_row.addWidget(self.pill_size)

        self.pill_probe = QLabel("Probing frame headers...")
        self.pill_probe.setStyleSheet("font-size: 11px; color: #64748B;")
        chips_row.addWidget(self.pill_probe)
        chips_row.addStretch()
        h_layout.addLayout(chips_row)

        main_layout.addWidget(header_card)

        # Spectrogram canvas card
        spec_card = QFrame()
        spec_card.setObjectName("Card")
        s_layout = QVBoxLayout(spec_card)
        s_layout.setContentsMargins(16, 14, 16, 14)
        s_layout.setSpacing(10)

        ctrl_row = QHBoxLayout()
        lbl_p = QLabel("Palette")
        lbl_p.setObjectName("FieldLabel")
        ctrl_row.addWidget(lbl_p)

        self.combo_palette = QComboBox()
        self.combo_palette.addItems(["Magma (Default)", "Fire", "Plasma", "Viridis", "Cool", "Rainbow"])
        self.combo_palette.currentIndexChanged.connect(self._on_palette_changed)
        ctrl_row.addWidget(self.combo_palette)

        ctrl_row.addStretch()

        lbl_scale = QLabel("Log Amplitude (dB)  ×  Linear Freq (0 – 22 kHz)")
        lbl_scale.setStyleSheet("font-size: 11px; color: #64748B; font-family: 'Cascadia Mono', monospace;")
        ctrl_row.addWidget(lbl_scale)
        s_layout.addLayout(ctrl_row)

        self.spec_frame = QFrame()
        self.spec_frame.setObjectName("CardSubtle")
        f_layout = QVBoxLayout(self.spec_frame)
        f_layout.setContentsMargins(6, 6, 6, 6)

        self.lbl_image = QLabel("Rendering high-resolution spectrogram...")
        self.lbl_image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_image.setStyleSheet("color: #64748B; font-size: 12px; min-height: 250px;")
        f_layout.addWidget(self.lbl_image)
        s_layout.addWidget(self.spec_frame, stretch=1)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setVisible(False)
        s_layout.addWidget(self.progress_bar)

        main_layout.addWidget(spec_card, stretch=1)

        # Verdict card
        verdict_card = QFrame()
        verdict_card.setObjectName("Card")
        v_layout = QHBoxLayout(verdict_card)
        v_layout.setContentsMargins(16, 12, 16, 12)
        v_layout.setSpacing(18)

        cut_col = QVBoxLayout()
        cut_col.setSpacing(2)
        lbl_c = QLabel("CUTOFF")
        lbl_c.setObjectName("SectionTitle")
        cut_col.addWidget(lbl_c)
        self.lbl_cutoff_val = QLabel("-- kHz")
        self.lbl_cutoff_val.setStyleSheet(
            "font-size: 20px; font-weight: 700; color: #F8FAFC; font-family: 'Cascadia Mono', monospace;"
        )
        cut_col.addWidget(self.lbl_cutoff_val)
        v_layout.addLayout(cut_col)

        div = QFrame()
        div.setFrameShape(QFrame.Shape.VLine)
        div.setStyleSheet("background-color: #202633; max-width: 1px;")
        v_layout.addWidget(div)

        verd_col = QVBoxLayout()
        verd_col.setSpacing(3)
        lbl_v = QLabel("VERDICT")
        lbl_v.setObjectName("SectionTitle")
        verd_col.addWidget(lbl_v)
        self.lbl_verdict_text = QLabel("Running Goertzel frequency cutoff analysis...")
        self.lbl_verdict_text.setStyleSheet("font-size: 12px; color: #CBD5E1;")
        self.lbl_verdict_text.setWordWrap(True)
        verd_col.addWidget(self.lbl_verdict_text)
        v_layout.addLayout(verd_col, stretch=1)

        main_layout.addWidget(verdict_card)

        # Footer buttons
        btn_row = QHBoxLayout()
        self.btn_save_png = QPushButton("Export PNG")
        self.btn_save_png.setObjectName("GhostBtn")
        self.btn_save_png.setIcon(svg_icon("upload", "#CBD5E1", 15))
        self.btn_save_png.setIconSize(QSize(15, 15))
        self.btn_save_png.setEnabled(False)
        self.btn_save_png.clicked.connect(self._save_png)
        btn_row.addWidget(self.btn_save_png)

        btn_row.addStretch()

        btn_close = QPushButton("Close")
        btn_close.setObjectName("PrimaryCTA")
        btn_close.clicked.connect(self.accept)
        btn_row.addWidget(btn_close)
        main_layout.addLayout(btn_row)

    def _render_scaled_pixmap(self):
        if self._raw_pixmap and not self._raw_pixmap.isNull():
            avail_w = max(320, self.spec_frame.width() - 16)
            avail_h = max(220, self.spec_frame.height() - 16)
            scaled = self._raw_pixmap.scaled(
                avail_w,
                avail_h,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self.lbl_image.setPixmap(scaled)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._render_scaled_pixmap()

    def run_analysis(self, palette_name: str):
        self.progress_bar.setVisible(True)
        self.lbl_image.setText("Rendering high-resolution spectrogram...")
        palette_code = palette_name.lower().split(" ")[0]
        self.worker = SpectrogramWorker(self.filepath, palette_code, self.ffmpeg_bin)
        self.worker.finished.connect(self._on_analysis_finished)
        self.worker.error.connect(self._on_analysis_error)
        self.worker.start()

    def _on_analysis_finished(self, data: dict):
        self.progress_bar.setVisible(False)
        self.current_analysis = data

        img_path = data.get("spectrogram_image")
        if img_path and os.path.isfile(img_path):
            self._raw_pixmap = QPixmap(img_path)
            self._render_scaled_pixmap()
            self.btn_save_png.setEnabled(True)

        badge_text = data.get("badge", "ANALYZED")
        color_code = data.get("color_code", "#4ADE80")
        self.lbl_badge.setText(badge_text)
        self.lbl_badge.setStyleSheet(
            f"background-color: #111622; border: 1px solid {color_code}; color: {color_code}; "
            "font-size: 11px; font-weight: 700; padding: 3px 10px; border-radius: 6px;"
        )

        self.lbl_cutoff_val.setText(data.get("cutoff_str", "N/A"))
        self.lbl_cutoff_val.setStyleSheet(
            f"font-size: 20px; font-weight: 700; color: {color_code}; font-family: 'Cascadia Mono', monospace;"
        )
        self.lbl_verdict_text.setText(data.get("verdict", ""))

        probe = data.get("probe") or {}
        if probe.get("valid"):
            br = probe.get("bitrate_kbps", 0)
            sr = probe.get("sample_rate", 0)
            art = "Cover Art ✓" if probe.get("has_cover_art") else "No Cover Art"
            parts = []
            if br:
                parts.append(f"{br} kbps")
            if sr:
                parts.append(f"{sr} Hz")
            parts.append(art)
            self.pill_probe.setText("  ·  ".join(parts))

    def _on_analysis_error(self, err: str):
        self.progress_bar.setVisible(False)
        self.lbl_image.setText(f"Spectrogram error:\n{err}")
        show_dialog(self, "Analysis Warning", f"Could not generate spectrogram:\n\n{err}", kind="warning", details=err)

    def _on_palette_changed(self, _idx: int):
        self.run_analysis(self.combo_palette.currentText())

    def _save_png(self):
        if not self.current_analysis or not self.current_analysis.get("spectrogram_image"):
            return
        src_png = self.current_analysis["spectrogram_image"]
        base_name = os.path.splitext(os.path.basename(self.filepath))[0]
        save_path, _ = QFileDialog.getSaveFileName(
            self, "Save Spectrogram Image", f"{base_name}_spectrogram.png", "PNG Image (*.png)"
        )
        if save_path:
            try:
                shutil.copyfile(src_png, save_path)
                show_dialog(self, "Export Complete", f"Saved to:\n{save_path}", kind="info")
            except Exception as e:
                show_dialog(self, "Export Error", f"Unable to save image: {e}", kind="error", details=str(e))
