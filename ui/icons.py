"""
Crisp vector SVG icon factory for UVExtractor Studio UI.
Renders inline SVG markup into HiDPI QPixmaps / QIcons with zero external files.
"""

from typing import Dict
from PyQt6.QtCore import QByteArray, Qt
from PyQt6.QtGui import QIcon, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer


_SVG_PATHS: Dict[str, str] = {
    "brand": (
        '<rect x="2" y="2" width="20" height="20" rx="5" fill="#F4F4F5"/>'
        '<path d="M7 14V10M10.3 17V7M13.7 15.5V8.5M17 13.5V10.5" '
        'stroke="#09090B" stroke-width="2" stroke-linecap="round"/>'
    ),
    "extract": (
        '<path d="M12 3v12m0 0l-4-4m4 4l4-4M4 17v2a2 2 0 002 2h12a2 2 0 002-2v-2" '
        'stroke="{c}" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
    ),
    "batch": (
        '<path d="M4 6h16M4 12h16M4 18h10" stroke="{c}" stroke-width="1.9" stroke-linecap="round" fill="none"/>'
        '<circle cx="19" cy="18" r="2" fill="{c}"/>'
    ),
    "library": (
        '<path d="M9 18V6l11-2v12" stroke="{c}" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
        '<circle cx="6.5" cy="18" r="2.5" stroke="{c}" stroke-width="1.8" fill="none"/>'
        '<circle cx="17.5" cy="16" r="2.5" stroke="{c}" stroke-width="1.8" fill="none"/>'
    ),
    "settings": (
        '<path d="M4 7h4m4 0h8M4 17h8m4 0h4M4 12h10m4 0h2" stroke="{c}" stroke-width="1.8" stroke-linecap="round" fill="none"/>'
        '<circle cx="10" cy="7" r="2" stroke="{c}" stroke-width="1.8" fill="none"/>'
        '<circle cx="16" cy="12" r="2" stroke="{c}" stroke-width="1.8" fill="none"/>'
        '<circle cx="14" cy="17" r="2" stroke="{c}" stroke-width="1.8" fill="none"/>'
    ),
    "paste": (
        '<rect x="8" y="2" width="8" height="4" rx="1" stroke="{c}" stroke-width="1.8" fill="none"/>'
        '<path d="M16 4h2a2 2 0 012 2v14a2 2 0 01-2 2H6a2 2 0 01-2-2V6a2 2 0 012-2h2" '
        'stroke="{c}" stroke-width="1.8" stroke-linecap="round" fill="none"/>'
    ),
    "search": (
        '<circle cx="11" cy="11" r="7" stroke="{c}" stroke-width="1.9" fill="none"/>'
        '<path d="M20 20l-3.8-3.8" stroke="{c}" stroke-width="1.9" stroke-linecap="round" fill="none"/>'
    ),
    "folder": (
        '<path d="M3 7a2 2 0 012-2h4l2 2h8a2 2 0 012 2v9a2 2 0 01-2 2H5a2 2 0 01-2-2V7z" '
        'stroke="{c}" stroke-width="1.8" stroke-linejoin="round" fill="none"/>'
    ),
    "play": '<path d="M7 5l12 7-12 7V5z" fill="{c}"/>',
    "pause": (
        '<rect x="6" y="5" width="4" height="14" rx="1" fill="{c}"/>'
        '<rect x="14" y="5" width="4" height="14" rx="1" fill="{c}"/>'
    ),
    "volume": (
        '<path d="M11 5L6 9H3v6h3l5 4V5z" stroke="{c}" stroke-width="1.8" stroke-linejoin="round" fill="none"/>'
        '<path d="M15.5 8.5a5 5 0 010 7M18.5 6a8.5 8.5 0 010 12" '
        'stroke="{c}" stroke-width="1.8" stroke-linecap="round" fill="none"/>'
    ),
    "mute": (
        '<path d="M11 5L6 9H3v6h3l5 4V5z" stroke="{c}" stroke-width="1.8" stroke-linejoin="round" fill="none"/>'
        '<path d="M21 9l-6 6m0-6l6 6" stroke="{c}" stroke-width="1.8" stroke-linecap="round" fill="none"/>'
    ),
    "spectrum": (
        '<path d="M4 14v-4M8 18V6M12 16V8M16 20V4M20 14v-4" '
        'stroke="{c}" stroke-width="2" stroke-linecap="round" fill="none"/>'
    ),
    "trash": (
        '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 002 2h6a2 2 0 002-2l1-12M9 7V4h6v3" '
        'stroke="{c}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
    ),
    "refresh": (
        '<path d="M20 12a8 8 0 11-2.34-5.66L20 8.5M20 4v4.5h-4.5" '
        'stroke="{c}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
    ),
    "close": (
        '<path d="M6 6l12 12M18 6L6 18" stroke="{c}" stroke-width="2" stroke-linecap="round" fill="none"/>'
    ),
    "check": (
        '<path d="M5 13l4 4L19 7" stroke="{c}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
    ),
    "upload": (
        '<path d="M12 15V3m0 0l-4 4m4-4l4 4M4 17v2a2 2 0 002 2h12a2 2 0 002-2v-2" '
        'stroke="{c}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
    ),
    "copy": (
        '<rect x="9" y="9" width="11" height="11" rx="2" stroke="{c}" stroke-width="1.8" fill="none"/>'
        '<path d="M5 15H4a2 2 0 01-2-2V4a2 2 0 012-2h9a2 2 0 012 2v1" '
        'stroke="{c}" stroke-width="1.8" stroke-linecap="round" fill="none"/>'
    ),
    "music": (
        '<path d="M9 18V5l12-2v13" stroke="{c}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
        '<circle cx="6" cy="18" r="3" stroke="{c}" stroke-width="1.8" fill="none"/>'
        '<circle cx="18" cy="16" r="3" stroke="{c}" stroke-width="1.8" fill="none"/>'
    ),
    "scissors": (
        '<circle cx="6" cy="6" r="3" stroke="{c}" stroke-width="1.8" fill="none"/>'
        '<circle cx="6" cy="18" r="3" stroke="{c}" stroke-width="1.8" fill="none"/>'
        '<path d="M20 4L8.12 15.88M14.47 14.48L20 20M8.12 8.12L12 12" '
        'stroke="{c}" stroke-width="1.8" stroke-linecap="round" fill="none"/>'
    ),
    "sparkles": (
        '<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8L12 3z" '
        'stroke="{c}" stroke-width="1.8" stroke-linejoin="round" fill="none"/>'
    ),
    "link": (
        '<path d="M10 13a5 5 0 007.54.54l3-3a5 5 0 00-7.07-7.07l-1.72 1.71" '
        'stroke="{c}" stroke-width="1.8" stroke-linecap="round" fill="none"/>'
        '<path d="M14 11a5 5 0 00-7.54-.54l-3 3a5 5 0 007.07 7.07l1.71-1.71" '
        'stroke="{c}" stroke-width="1.8" stroke-linecap="round" fill="none"/>'
    ),
    "stop": '<rect x="6" y="6" width="12" height="12" rx="2" fill="{c}"/>',
    "warning": (
        '<path d="M12 4L3 20h18L12 4z" stroke="{c}" stroke-width="1.9" stroke-linejoin="round" fill="none"/>'
        '<path d="M12 10v4.5M12 17.5h.01" stroke="{c}" stroke-width="2" stroke-linecap="round" fill="none"/>'
    ),
}


def svg_pixmap(name: str, color: str = "#E2E8F0", size: int = 18) -> QPixmap:
    body = _SVG_PATHS.get(name, _SVG_PATHS["music"]).format(c=color)
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="{size}" height="{size}">{body}</svg>'
    scale = 2
    px = QPixmap(size * scale, size * scale)
    px.fill(Qt.GlobalColor.transparent)
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    painter = QPainter(px)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter)
    painter.end()
    px.setDevicePixelRatio(scale)
    return px


def svg_icon(name: str, color: str = "#E2E8F0", size: int = 18) -> QIcon:
    return QIcon(svg_pixmap(name, color=color, size=size))
