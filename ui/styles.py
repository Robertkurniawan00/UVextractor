"""
YouXtractor - Clean Carbon Minimal Design System.
Flat matte dark surfaces, hairline borders, high-contrast neutral typography, no gradients or clutter.
"""

STYLESHEET = """
QMainWindow, QDialog {
    background-color: #0C0C0E;
    color: #E4E4E7;
}

QWidget {
    color: #D4D4D8;
    font-family: 'Segoe UI Variable Text', 'Segoe UI', system-ui, sans-serif;
    font-size: 13px;
    selection-background-color: #3F3F46;
    selection-color: #FFFFFF;
}

/* Explicit dark backgrounds to prevent light viewport bleed on Windows */
QWidget#CentralCanvas,
QWidget#PageView,
QWidget#ScrollContent {
    background-color: #0C0C0E;
}

QScrollArea,
QScrollArea > QWidget,
QScrollArea > QWidget > QWidget {
    background-color: #0C0C0E;
    border: none;
}

QScrollBar:vertical {
    border: none;
    background: transparent;
    width: 6px;
    margin: 2px;
}

QScrollBar::handle:vertical {
    background: #2E2E34;
    min-height: 28px;
    border-radius: 3px;
}

QScrollBar::handle:vertical:hover {
    background: #44444D;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: transparent;
    height: 0;
}

QScrollBar:horizontal {
    height: 0;
    background: transparent;
}

/* Sidebar */
QFrame#Sidebar {
    background-color: #101013;
    border-right: 1px solid #1E1E24;
}

QLabel#BrandTitle {
    font-size: 15px;
    font-weight: 700;
    color: #FAFAFA;
    letter-spacing: -0.3px;
    background: transparent;
}

QPushButton#NavButton {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    color: #A1A1AA;
    font-size: 13px;
    font-weight: 500;
    text-align: left;
    padding: 9px 12px;
}

QPushButton#NavButton:hover {
    background-color: #18181D;
    color: #F4F4F5;
}

QPushButton#NavButton[active="true"] {
    background-color: #1E1E24;
    border: 1px solid #2C2C34;
    color: #FFFFFF;
    font-weight: 600;
}

/* Surfaces & Cards */
QFrame#Card {
    background-color: #131317;
    border: 1px solid #202026;
    border-radius: 10px;
}

QFrame#CardSubtle {
    background-color: #101014;
    border: 1px solid #1D1D23;
    border-radius: 9px;
}

QFrame#DropZoneCard {
    background-color: #131317;
    border: 1px solid #24242B;
    border-radius: 10px;
}

QFrame#DropZoneCard[dragOver="true"] {
    background-color: #18181F;
    border: 1px dashed #A1A1AA;
}

QFrame#StatusCard {
    background-color: #121216;
    border: 1px solid #222229;
    border-radius: 10px;
}

QFrame#PlaylistBanner {
    background-color: #18181F;
    border: 1px solid #2B2B35;
    border-radius: 8px;
}

QFrame#FooterDock {
    background-color: #101013;
    border-top: 1px solid #1F1F26;
}

QFrame#HistoryRow {
    background-color: #131317;
    border: 1px solid #202026;
    border-radius: 9px;
}

QFrame#HistoryRow:hover {
    background-color: #18181D;
    border-color: #2E2E37;
}

/* Typography */
QLabel {
    background: transparent;
}

QLabel#PageTitle {
    font-size: 20px;
    font-weight: 700;
    color: #FAFAFA;
    letter-spacing: -0.4px;
}

QLabel#PageSubtitle {
    font-size: 12px;
    color: #71717A;
}

QLabel#SectionTitle {
    font-size: 10px;
    font-weight: 700;
    color: #71717A;
    letter-spacing: 0.8px;
}

QLabel#FieldLabel {
    font-size: 11px;
    font-weight: 500;
    color: #A1A1AA;
}

QLabel#MutedText {
    font-size: 12px;
    color: #71717A;
}

/* Badges & Pills */
QLabel#SpecPill {
    background-color: #1E1E24;
    border: 1px solid #2C2C35;
    color: #E4E4E7;
    font-size: 11px;
    font-weight: 600;
    font-family: 'Cascadia Mono', 'Consolas', monospace;
    padding: 2px 8px;
    border-radius: 5px;
}

QLabel#InfoPill {
    background-color: #18181E;
    border: 1px solid #282832;
    color: #A1A1AA;
    font-size: 11px;
    font-weight: 600;
    font-family: 'Cascadia Mono', 'Consolas', monospace;
    padding: 2px 8px;
    border-radius: 5px;
}

QLabel#SuccessPill {
    background-color: #112118;
    border: 1px solid #1C3A28;
    color: #4ADE80;
    font-size: 11px;
    font-weight: 600;
    padding: 3px 8px;
    border-radius: 5px;
}

QLabel#WarnPill {
    background-color: #241C0C;
    border: 1px solid #403012;
    color: #FBBF24;
    font-size: 11px;
    font-weight: 600;
    padding: 3px 8px;
    border-radius: 5px;
}

QLabel#DangerPill {
    background-color: #251316;
    border: 1px solid #441E25;
    color: #FB7185;
    font-size: 11px;
    font-weight: 600;
    padding: 3px 8px;
    border-radius: 5px;
}

QLabel#FormatPill {
    background-color: #1C1C22;
    border: 1px solid #2A2A33;
    color: #D4D4D8;
    font-size: 10px;
    font-weight: 700;
    font-family: 'Cascadia Mono', 'Consolas', monospace;
    padding: 2px 7px;
    border-radius: 4px;
}

/* Inputs */
QLineEdit {
    background-color: #0E0E11;
    border: 1px solid #25252D;
    border-radius: 7px;
    padding: 8px 11px;
    color: #FAFAFA;
    font-size: 13px;
}

QLineEdit:hover {
    border-color: #363641;
}

QLineEdit:focus {
    border: 1px solid #71717A;
    background-color: #111115;
}

QLineEdit#HeroUrlInput {
    background-color: #0B0B0E;
    border: 1px solid #272730;
    border-radius: 8px;
    padding: 10px 13px;
    font-size: 13px;
    color: #FFFFFF;
}

QLineEdit#HeroUrlInput:focus {
    border: 1px solid #A1A1AA;
    background-color: #0F0F13;
}

QPlainTextEdit {
    background-color: #0E0E11;
    border: 1px solid #25252D;
    border-radius: 8px;
    padding: 9px 11px;
    color: #E4E4E7;
    font-family: 'Cascadia Mono', 'Consolas', monospace;
    font-size: 12px;
}

QPlainTextEdit:focus {
    border: 1px solid #71717A;
}

/* Buttons */
QPushButton {
    background-color: #1B1B21;
    border: 1px solid #2B2B34;
    border-radius: 7px;
    color: #E4E4E7;
    font-size: 12px;
    font-weight: 600;
    padding: 7px 13px;
}

QPushButton:hover {
    background-color: #24242C;
    border-color: #3A3A46;
    color: #FFFFFF;
}

QPushButton:pressed {
    background-color: #151519;
}

QPushButton:disabled {
    background-color: #151519;
    border-color: #1F1F26;
    color: #52525B;
}

QPushButton#PrimaryCTA {
    background-color: #F4F4F5;
    border: 1px solid #FFFFFF;
    border-radius: 8px;
    color: #09090B;
    font-size: 13px;
    font-weight: 700;
    padding: 10px 20px;
}

QPushButton#PrimaryCTA:hover {
    background-color: #FFFFFF;
    border-color: #FFFFFF;
}

QPushButton#PrimaryCTA:pressed {
    background-color: #D4D4D8;
}

QPushButton#PrimaryCTA:disabled {
    background-color: #222228;
    border-color: #222228;
    color: #52525B;
}

QPushButton#SecondaryAccent {
    background-color: #202027;
    border: 1px solid #32323D;
    border-radius: 7px;
    color: #F4F4F5;
    font-size: 12px;
    font-weight: 600;
    padding: 7px 13px;
}

QPushButton#SecondaryAccent:hover {
    background-color: #2A2A34;
    border-color: #464655;
    color: #FFFFFF;
}

QPushButton#GhostBtn {
    background-color: transparent;
    border: 1px solid #26262F;
    border-radius: 7px;
    color: #A1A1AA;
    font-size: 12px;
    font-weight: 500;
    padding: 6px 12px;
}

QPushButton#GhostBtn:hover {
    background-color: #1A1A20;
    border-color: #363642;
    color: #FAFAFA;
}

QPushButton#IconBtn {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 5px;
}

QPushButton#IconBtn:hover {
    background-color: #1F1F26;
    border-color: #2E2E38;
}

QPushButton#PlayCircleBtn {
    background-color: #F4F4F5;
    border: none;
    border-radius: 19px;
}

QPushButton#PlayCircleBtn:hover {
    background-color: #FFFFFF;
}

QPushButton#DangerBtn {
    background-color: #251316;
    border: 1px solid #4A2028;
    border-radius: 8px;
    color: #FB7185;
    font-size: 13px;
    font-weight: 600;
    padding: 9px 16px;
}

QPushButton#DangerBtn:hover {
    background-color: #361920;
    border-color: #F43F5E;
    color: #FFFFFF;
}

/* Preset, Mode & Filter Chips */
QPushButton#PresetChip {
    background-color: #0E0E11;
    border: 1px solid #23232A;
    border-radius: 7px;
    color: #A1A1AA;
    font-size: 12px;
    font-weight: 600;
    padding: 8px 10px;
    text-align: center;
}

QPushButton#PresetChip:hover {
    background-color: #18181E;
    border-color: #34343F;
    color: #F4F4F5;
}

QPushButton#PresetChip:checked {
    background-color: #F4F4F5;
    border: 1px solid #FFFFFF;
    color: #09090B;
}

QPushButton#FilterChip {
    background-color: #131317;
    border: 1px solid #222229;
    border-radius: 13px;
    color: #A1A1AA;
    font-size: 11px;
    font-weight: 600;
    padding: 4px 12px;
}

QPushButton#FilterChip:hover {
    background-color: #1C1C22;
    color: #F4F4F5;
}

QPushButton#FilterChip:checked {
    background-color: #F4F4F5;
    border-color: #FFFFFF;
    color: #09090B;
}

QPushButton#ModePill {
    background-color: #0E0E11;
    border: 1px solid #282831;
    border-radius: 6px;
    color: #A1A1AA;
    font-size: 11px;
    font-weight: 600;
    padding: 4px 11px;
}

QPushButton#ModePill:hover {
    background-color: #1D1D24;
    color: #F4F4F5;
}

QPushButton#ModePill:checked {
    background-color: #F4F4F5;
    border-color: #FFFFFF;
    color: #09090B;
}

/* Dropdown */
QComboBox {
    background-color: #0E0E11;
    border: 1px solid #25252D;
    border-radius: 7px;
    padding: 7px 11px;
    color: #FAFAFA;
    font-size: 12px;
    min-height: 20px;
}

QComboBox:hover {
    border-color: #363641;
}

QComboBox:focus {
    border-color: #71717A;
}

QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    border: none;
    width: 28px;
}

QComboBox::down-arrow {
    image: url({CHEVRON_PATH});
    width: 12px;
    height: 12px;
    margin-right: 8px;
}

QComboBox QAbstractItemView {
    background-color: #131317;
    border: 1px solid #2A2A34;
    selection-background-color: #272730;
    selection-color: #FFFFFF;
    color: #E4E4E7;
    padding: 4px;
    outline: none;
}

/* Progress Bar */
QProgressBar {
    background-color: #1F1F26;
    border: none;
    border-radius: 3px;
    min-height: 6px;
    max-height: 6px;
}

QProgressBar::chunk {
    background-color: #F4F4F5;
    border-radius: 3px;
}

/* Queue Table */
QTableWidget {
    background-color: #0E0E11;
    border: 1px solid #202026;
    border-radius: 9px;
    gridline-color: transparent;
    color: #E4E4E7;
    font-size: 12px;
    outline: none;
}

QTableWidget::item {
    padding: 6px 10px;
    border-bottom: 1px solid #18181D;
}

QTableWidget::item:selected {
    background-color: #1D1D24;
    color: #FFFFFF;
}

QHeaderView::section {
    background-color: #131317;
    color: #71717A;
    font-weight: 700;
    font-size: 10px;
    letter-spacing: 0.6px;
    padding: 7px 10px;
    border: none;
    border-bottom: 1px solid #202026;
}

/* Player Sliders */
QSlider::groove:horizontal {
    height: 3px;
    background: #2A2A32;
    border-radius: 1.5px;
}

QSlider::sub-page:horizontal {
    background: #F4F4F5;
    border-radius: 1.5px;
}

QSlider::handle:horizontal {
    background: #FFFFFF;
    border: none;
    width: 10px;
    height: 10px;
    margin-top: -3.5px;
    margin-bottom: -3.5px;
    border-radius: 5px;
}

QSlider::handle:horizontal:hover {
    background: #D4D4D8;
}

/* Diagnostics Console */
QTextEdit#LogConsole {
    background-color: #09090B;
    border: 1px solid #1D1D23;
    border-radius: 8px;
    font-family: 'Cascadia Mono', 'Consolas', monospace;
    font-size: 11px;
    color: #A1A1AA;
    padding: 9px;
}

/* Tooltip */
QToolTip {
    background-color: #18181D;
    color: #FAFAFA;
    border: 1px solid #2E2E37;
    border-radius: 5px;
    padding: 4px 8px;
    font-size: 11px;
}
"""
