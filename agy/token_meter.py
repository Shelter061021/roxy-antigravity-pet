"""Desktop Token Meter v2: light/dark themed monitoring dashboard with
Token Overview + persistent ledger, Model/Tier Speed Comparison,
Model Cost & Share ranking, and Live Request steps.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.i18n import tr
from . import pricing, speed_stats
from .speed_chart import SpeedComparisonView
from .telemetry import LiveSnapshot, MeterReport, build_model_rows, format_reset_countdown, format_tokens
from .usage_dashboard import UsageDashboard

SOURCE_TEXT = {
    "ls": ("实时 · 本地语言服务", "#10B981"),
    "pet_live": ("实时 · AGY 桌宠插件", "#10B981"),
    "hud_live": ("实时 · 侧边栏桥接", "#0EA5E9"),
    "transcript": ("离线 · 本地会话日志（无配额、速率为估算）", "#D97706"),
}

TAB_ITEMS = (
    ("overview", "Token 统计"),
    ("speed", "速度对比"),
    ("models", "按模型 / 费用"),
    ("steps", "实时请求"),
)

LIGHT_QSS = """
QWidget { background: transparent; color: #0F2038; font-family: 'Microsoft YaHei UI', 'Segoe UI'; font-size: 12px; }
QWidget#meterRoot { background: transparent; }
QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: none; }
QLabel#title { font-size: 19px; font-weight: 800; color: #0C1F3D; background: transparent; }
QLabel#heroSubtitle { font-size: 11px; color: #365985; background: transparent; font-weight: 600; }
QLabel#badge { padding: 3px 11px; border-radius: 10px; background: rgba(255,255,255,210); border: 1px solid rgba(116,174,245,110); font-size: 11px; font-weight: 700; }
QLabel#muted { color: #4A668C; background: transparent; }
QFrame#card { background: rgba(255,255,255,228); border: 1px solid rgba(125,178,248,110); border-radius: 14px; }
QFrame#roxyPortraitCard { background: rgba(244,249,255,236); border: 1px solid rgba(116,174,245,135); border-radius: 14px; }
QWidget#tierDetailBox { background: transparent; }
QLabel#cardTitle { color: #47658E; font-size: 11px; font-weight: 700; background: transparent; }
QLabel#cardValue { font-size: 20px; font-weight: 800; background: transparent; }
QLabel#heroValue { font-size: 26px; font-weight: 800; color: #0B1E3B; background: transparent; }
QLabel#cardDetail { color: #547299; font-size: 11px; background: transparent; }
QLabel#sectionTitle { font-size: 14px; font-weight: 800; color: #0E2342; background: transparent; }
QLabel#tierBannerText { font-size: 13px; font-weight: 700; color: #0369A1; background: transparent; }
QLabel#tierPricePill { background: rgba(56,189,248,36); color: #0369A1; border: 1px solid rgba(56,189,248,125); border-radius: 999px; padding: 3px 10px; font-size: 11px; font-weight: 700; }
QLabel#accentLabel { color: #0284C7; font-size: 12px; font-weight: 700; background: transparent; }
QLabel#tagViolet { color: #0284C7; font-size: 11px; font-weight: 800; background: transparent; }
QLabel#tagTeal { color: #0D9488; font-size: 11px; font-weight: 800; background: transparent; }
QLabel#tagIndigo { color: #2563EB; font-size: 11px; font-weight: 800; background: transparent; }
QLabel#tagSlate { color: #47658E; font-size: 11px; font-weight: 800; background: transparent; }
QLabel#costTotal { font-size: 18px; font-weight: 800; color: #0284C7; background: transparent; }
QLabel#costValue { font-weight: 700; color: #0369A1; background: transparent; }
QFrame#statCell { background: transparent; }
QLabel#statValue { font-size: 19px; font-weight: 800; color: #0E2342; background: transparent; }
QLabel#statCaption { color: #4A668C; font-size: 11px; background: transparent; }
QProgressBar { background: rgba(186,214,248,135); border: none; border-radius: 4px; }
QProgressBar::chunk { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #38BDF8, stop:1 #3B82F6); border-radius: 4px; }
QFrame#pillGroup { background: rgba(232,243,255,215); border: 1px solid rgba(125,178,248,115); border-radius: 10px; }
QPushButton { background: rgba(255,255,255,222); color: #102646; border: 1px solid rgba(116,174,245,130); border-radius: 8px; padding: 5px 13px; font-weight: 700; }
QPushButton:hover { background: rgba(235,245,255,245); border-color: #38BDF8; }
QPushButton#heroBtn { background: rgba(255,255,255,208); color: #0C2346; border: 1px solid rgba(116,174,245,155); border-radius: 9px; padding: 6px 13px; font-weight: 700; }
QPushButton#heroBtn:hover { background: rgba(255,255,255,245); border-color: #0284C7; }
QPushButton#modeButton, QPushButton#navButton { background: transparent; border: none; color: #486790; padding: 5px 13px; border-radius: 7px; font-weight: 700; }
QPushButton#modeButton:hover, QPushButton#navButton:hover { color: #0C2346; background: rgba(255,255,255,145); }
QPushButton#modeButton:checked, QPushButton#navButton:checked { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #38BDF8, stop:1 #4F8CFF); color: #FFFFFF; font-weight: 800; border: 1px solid rgba(56,189,248,180); }
QPushButton#ghostSmall { background: transparent; border: none; color: #4A668C; padding: 3px 8px; }
QPushButton#ghostSmall:hover { color: #0284C7; background: rgba(56,189,248,30); }
QComboBox { background: rgba(255,255,255,228); color: #0F2038; border: 1px solid rgba(116,174,245,135); border-radius: 8px; padding: 4px 10px; min-width: 120px; }
QComboBox QAbstractItemView { background: #F7FBFF; color: #0F2038; border: 1px solid #93C5FD; selection-background-color: #DBEAFE; selection-color: #0C4A6E; }
QTableWidget { background: rgba(255,255,255,215); color: #0F2038; gridline-color: rgba(147,197,253,80); border: none; alternate-background-color: rgba(235,245,255,180); }
QHeaderView::section { background: rgba(232,243,255,220); color: #365985; border: none; border-bottom: 1px solid rgba(125,178,248,120); padding: 6px; font-weight: 700; }
QFrame#statusBar { background: rgba(244,249,255,228); border-top: 1px solid rgba(125,178,248,110); }
QScrollBar:vertical { background: transparent; width: 7px; margin: 2px 0; }
QScrollBar::handle:vertical { background: rgba(96,165,250,145); border-radius: 3px; min-height: 28px; }
QScrollBar::handle:vertical:hover { background: #38BDF8; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { background: transparent; height: 7px; margin: 0 2px; }
QScrollBar::handle:horizontal { background: rgba(96,165,250,145); border-radius: 3px; min-width: 28px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
"""

DARK_QSS = """
QWidget { background: transparent; color: #EAF3FF; font-family: 'Microsoft YaHei UI', 'Segoe UI'; font-size: 12px; }
QWidget#meterRoot { background: transparent; }
QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: none; }
QLabel#title { font-size: 19px; font-weight: 800; color: #F4F9FF; background: transparent; }
QLabel#heroSubtitle { font-size: 11px; color: #A9C8F0; background: transparent; font-weight: 600; }
QLabel#badge { padding: 3px 11px; border-radius: 10px; background: rgba(14,25,46,205); border: 1px solid rgba(125,188,255,105); font-size: 11px; font-weight: 700; }
QLabel#muted { color: #8BA8CE; background: transparent; }
QFrame#card { background: rgba(15,25,45,212); border: 1px solid rgba(130,182,255,66); border-radius: 14px; }
QFrame#roxyPortraitCard { background: rgba(15,25,45,225); border: 1px solid rgba(125,196,255,112); border-radius: 14px; }
QWidget#tierDetailBox { background: transparent; }
QLabel#cardTitle { color: #9BB8DC; font-size: 11px; font-weight: 700; background: transparent; }
QLabel#cardValue { font-size: 20px; font-weight: 800; background: transparent; }
QLabel#heroValue { font-size: 26px; font-weight: 800; color: #F5FAFF; background: transparent; }
QLabel#cardDetail { color: #8BA8CE; font-size: 11px; background: transparent; }
QLabel#sectionTitle { font-size: 14px; font-weight: 800; color: #EFF6FF; background: transparent; }
QLabel#tierBannerText { font-size: 13px; font-weight: 700; color: #7DD3FC; background: transparent; }
QLabel#tierPricePill { background: rgba(56,189,248,38); color: #BAE6FD; border: 1px solid rgba(125,211,252,115); border-radius: 999px; padding: 3px 10px; font-size: 11px; font-weight: 700; }
QLabel#accentLabel { color: #7DD3FC; font-size: 12px; font-weight: 700; background: transparent; }
QLabel#tagViolet { color: #38BDF8; font-size: 11px; font-weight: 800; background: transparent; }
QLabel#tagTeal { color: #34D399; font-size: 11px; font-weight: 800; background: transparent; }
QLabel#tagIndigo { color: #818CF8; font-size: 11px; font-weight: 800; background: transparent; }
QLabel#tagSlate { color: #93B4DA; font-size: 11px; font-weight: 800; background: transparent; }
QLabel#costTotal { font-size: 18px; font-weight: 800; color: #7DD3FC; background: transparent; }
QLabel#costValue { font-weight: 700; color: #7DD3FC; background: transparent; }
QFrame#statCell { background: transparent; }
QLabel#statValue { font-size: 19px; font-weight: 800; color: #F4F9FF; background: transparent; }
QLabel#statCaption { color: #8BA8CE; font-size: 11px; background: transparent; }
QProgressBar { background: rgba(34,52,86,180); border: none; border-radius: 4px; }
QProgressBar::chunk { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #38BDF8, stop:1 #6E9CFF); border-radius: 4px; }
QFrame#pillGroup { background: rgba(16,28,50,210); border: 1px solid rgba(130,182,255,70); border-radius: 10px; }
QPushButton { background: rgba(24,40,70,210); color: #E8F2FF; border: 1px solid rgba(130,182,255,82); border-radius: 8px; padding: 5px 13px; font-weight: 700; }
QPushButton:hover { background: rgba(38,64,110,235); border-color: rgba(125,211,252,185); }
QPushButton#heroBtn { background: rgba(14,26,48,195); color: #EFF7FF; border: 1px solid rgba(135,204,255,130); border-radius: 9px; padding: 6px 13px; font-weight: 700; }
QPushButton#heroBtn:hover { background: rgba(30,56,98,235); border-color: #7DD3FC; }
QPushButton#modeButton, QPushButton#navButton { background: transparent; border: none; color: #8FAED6; padding: 5px 13px; border-radius: 7px; font-weight: 700; }
QPushButton#modeButton:hover, QPushButton#navButton:hover { color: #F4F9FF; background: rgba(130,182,255,34); }
QPushButton#modeButton:checked, QPushButton#navButton:checked { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #38BDF8, stop:1 #5B8CFF); color: #071326; font-weight: 800; border: 1px solid rgba(165,222,255,190); }
QPushButton#ghostSmall { background: transparent; border: none; color: #8FAED6; padding: 3px 8px; }
QPushButton#ghostSmall:hover { color: #F4F9FF; background: rgba(130,182,255,34); }
QComboBox { background: rgba(18,30,54,225); color: #EAF3FF; border: 1px solid rgba(130,182,255,82); border-radius: 8px; padding: 4px 10px; min-width: 120px; }
QComboBox QAbstractItemView { background: #101C34; color: #EAF3FF; border: 1px solid #3B629E; selection-background-color: #1D4ED8; }
QTableWidget { background: rgba(14,24,44,195); color: #EAF3FF; gridline-color: rgba(130,182,255,32); border: none; alternate-background-color: rgba(22,36,64,175); }
QHeaderView::section { background: rgba(20,34,60,225); color: #9BB8DC; border: none; border-bottom: 1px solid rgba(130,182,255,66); padding: 6px; font-weight: 700; }
QFrame#statusBar { background: rgba(11,19,36,225); border-top: 1px solid rgba(130,182,255,58); }
QScrollBar:vertical { background: transparent; width: 7px; margin: 2px 0; }
QScrollBar::handle:vertical { background: rgba(125,182,255,105); border-radius: 3px; min-height: 28px; }
QScrollBar::handle:vertical:hover { background: #7DD3FC; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { background: transparent; height: 7px; margin: 0 2px; }
QScrollBar::handle:horizontal { background: rgba(125,182,255,105); border-radius: 3px; min-width: 28px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
"""


def _assets_dir() -> Path:
    return Path(__file__).resolve().parents[1] / "assets"


class _RoxyAvatar(QWidget):
    """Circular Roxy portrait medallion synced with active gallery/form portrait."""

    FACE_CROPS: dict[str, tuple[float, float, float]] = {
        "roxy_portrait.jpg": (0.52, 0.14, 0.72),
        "roxy_portrait_neko.jpg": (0.50, 0.08, 0.56),
        "roxy_portrait_hatless.jpg": (0.48, 0.06, 0.56),
        "roxy_portrait_wink.jpg": (0.60, 0.04, 0.52),
    }

    def __init__(self, size: int = 56) -> None:
        super().__init__()
        self.setFixedSize(size, size)
        self._dark = True
        self._fname = "roxy_portrait.jpg"
        self._pix = QPixmap()
        self.set_portrait(self._fname)

    def set_portrait(self, filename: str) -> None:
        self._fname = filename
        p = _assets_dir() / filename
        self._pix = QPixmap(str(p)) if p.is_file() else QPixmap()
        self.update()

    def set_theme(self, theme: str) -> None:
        self._dark = theme == "dark"
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rect = QRectF(self.rect()).adjusted(2.0, 2.0, -2.0, -2.0)

        glow = QRadialGradient(rect.center(), rect.width() * 0.56)
        glow.setColorAt(0.75, QColor(56, 189, 248, 120 if self._dark else 95))
        glow.setColorAt(1.0, QColor(56, 189, 248, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(QRectF(self.rect()))

        clip = QPainterPath()
        clip.addEllipse(rect)
        painter.save()
        painter.setClipPath(clip)
        if not self._pix.isNull():
            pw, ph = self._pix.width(), self._pix.height()
            cx_ratio, cy_ratio, h_ratio = self.FACE_CROPS.get(self._fname, (0.50, 0.10, 0.65))
            side = min(pw, int(ph * h_ratio))
            sx = max(0.0, min(pw - side, pw * cx_ratio - side * 0.5))
            sy = max(0.0, min(ph - side, ph * cy_ratio))
            painter.drawPixmap(rect, self._pix, QRectF(sx, sy, side, side))
        else:
            painter.fillRect(rect, QColor("#1D3B68"))
        painter.restore()

        ring = QColor(148, 212, 255, 220) if self._dark else QColor(56, 189, 248, 220)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(ring, 1.8))
        painter.drawEllipse(rect)
        painter.end()


class _RoxyHeroBanner(QFrame):
    """Scenic Roxy Water-Sage top banner supporting two curated widescreen artworks (click to toggle)."""

    BANNERS = (
        ("roxy_banner.jpg", 0.56, 0.14),       # Water-ripple casting (Dark default)
        ("roxy_banner_town.jpg", 0.50, 0.13),  # Magic town barrel (Light default - shows face & hat cleanly!)
    )

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("roxyHeroBanner")
        self.setFixedHeight(88)
        self.setToolTip("点击横幅空白处可切换「水波施法 / 魔法镇清晨」双壁纸")
        self._dark = True
        self._banner_idx = 0
        self._manual_banner = False
        assets = _assets_dir()
        self._pixmaps = [
            QPixmap(str(assets / fname)) if (assets / fname).is_file() else QPixmap()
            for fname, _h_slice, _y_off in self.BANNERS
        ]

    def set_theme(self, theme: str) -> None:
        self._dark = theme == "dark"
        if not self._manual_banner:
            self._banner_idx = 0 if self._dark else 1
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._manual_banner = True
            self._banner_idx = (self._banner_idx + 1) % len(self.BANNERS)
            self.update()
            return
        super().mousePressEvent(event)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rect = QRectF(self.rect()).adjusted(0.6, 0.6, -0.6, -0.6)
        clip = QPainterPath()
        clip.addRoundedRect(rect, 14.0, 14.0)

        painter.save()
        painter.setClipPath(clip)
        pix = self._pixmaps[self._banner_idx] if self._banner_idx < len(self._pixmaps) else QPixmap()
        if not pix.isNull():
            _fname, h_slice, y_off = self.BANNERS[self._banner_idx]
            pw, ph = float(pix.width()), float(pix.height())
            scale = max(rect.width() / pw, rect.height() / (ph * h_slice))
            dw, dh = pw * scale, ph * scale
            dx = rect.right() - dw + rect.width() * 0.04
            dy = rect.top() - dh * y_off
            painter.drawPixmap(QRectF(dx, dy, dw, dh), pix, QRectF(0, 0, pw, ph))

        veil = QLinearGradient(rect.left(), rect.top(), rect.right(), rect.bottom())
        if self._dark:
            veil.setColorAt(0.0, QColor(11, 20, 40, 238))
            veil.setColorAt(0.46, QColor(13, 25, 48, 205))
            veil.setColorAt(0.76, QColor(14, 30, 56, 112))
            veil.setColorAt(1.0, QColor(12, 24, 46, 172))
        else:
            veil.setColorAt(0.0, QColor(240, 247, 255, 242))
            veil.setColorAt(0.46, QColor(235, 245, 255, 208))
            veil.setColorAt(0.76, QColor(225, 238, 255, 96))
            veil.setColorAt(1.0, QColor(235, 245, 255, 178))
        painter.fillRect(rect, veil)

        ripple_c = QColor(125, 211, 252, 34 if self._dark else 58)
        painter.setPen(QPen(ripple_c, 1.1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(rect.left() + 58, rect.bottom() + 10), 74, 32)
        painter.drawEllipse(QPointF(rect.left() + 58, rect.bottom() + 10), 108, 46)
        painter.restore()

        border = QColor(135, 198, 255, 115) if self._dark else QColor(102, 168, 246, 145)
        painter.setPen(QPen(border, 1.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect, 14.0, 14.0)
        painter.end()


def _num(value: float | None, suffix: str = "", digits: int = 1) -> str:
    return f"{value:.{digits}f}{suffix}" if value else "—"


class _Card(QFrame):
    def __init__(self, title: str, accent: str) -> None:
        super().__init__()
        self.setObjectName("card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(2)
        caption = QLabel(title)
        caption.setObjectName("cardTitle")
        self.title_label = caption
        self.value = QLabel("—")
        self.value.setObjectName("cardValue")
        self.value.setStyleSheet(f"color:{accent};")
        self.detail = QLabel("")
        self.detail.setObjectName("cardDetail")
        self.detail.setWordWrap(True)
        layout.addWidget(caption)
        layout.addWidget(self.value)
        layout.addWidget(self.detail)
        self.bar: QProgressBar | None = None

    def add_bar(self) -> QProgressBar:
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(5)
        self.layout().addWidget(self.bar)
        return self.bar


class TokenMeterWindow(QWidget):
    def __init__(
        self,
        *,
        on_request_report: Callable[[], None],
        on_toggle_subagents: Callable[[bool], None],
        icon=None,
        initial_theme: str = "light",
        default_tab: str = "overview",
        on_theme_changed: Callable[[str], None] | None = None,
        on_default_tab_changed: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(None, Qt.WindowType.Window)
        self.setWindowTitle("洛琪希 · 水圣额度观测站")
        if icon is not None:
            self.setWindowIcon(icon)
        self.resize(1100, 790)
        self._on_request_report = on_request_report
        self._on_toggle_subagents = on_toggle_subagents
        self._on_theme_changed = on_theme_changed
        self._on_default_tab_changed = on_default_tab_changed
        self._theme = initial_theme if initial_theme in ("light", "dark") else "dark"
        self._default_tab = default_tab if default_tab in dict(TAB_ITEMS) else "overview"
        self._last_report: MeterReport | None = None
        self._last_snapshot: LiveSnapshot | None = None
        bg_path = _assets_dir() / "roxy_banner.jpg"
        self._bg_pix = QPixmap(str(bg_path)) if bg_path.is_file() else QPixmap()

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Top workspace container
        body = QWidget()
        body.setObjectName("meterRoot")
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(16, 14, 16, 8)
        body_layout.setSpacing(10)

        # Scenic Roxy Water-Sage Hero Banner
        self._hero_banner = _RoxyHeroBanner()
        header = QHBoxLayout(self._hero_banner)
        header.setContentsMargins(16, 10, 16, 10)
        header.setSpacing(12)

        self._avatar = _RoxyAvatar(58)
        header.addWidget(self._avatar, 0, Qt.AlignmentFlag.AlignVCenter)

        title_col = QVBoxLayout()
        title_col.setSpacing(3)
        title_row = QHBoxLayout()
        title_row.setSpacing(10)
        self._title_lbl = QLabel("洛琪希 · 水圣额度观测站")
        self._title_lbl.setObjectName("title")
        title_row.addWidget(self._title_lbl)
        self.source = QLabel(tr("meter.connecting"))
        self.source.setObjectName("badge")
        title_row.addWidget(self.source)
        title_row.addStretch(1)
        title_col.addLayout(title_row)

        sub_row = QHBoxLayout()
        sub_row.setSpacing(10)
        self._hero_sub = QLabel("Roxy Migurdia · Antigravity Token & Quota Telemetry")
        self._hero_sub.setObjectName("heroSubtitle")
        sub_row.addWidget(self._hero_sub)
        self.updated = QLabel("")
        self.updated.setObjectName("heroSubtitle")
        sub_row.addWidget(self.updated)
        sub_row.addStretch(1)
        title_col.addLayout(sub_row)
        header.addLayout(title_col, 1)

        self.theme_btn = QPushButton(tr("meter.theme.dark"))
        self.theme_btn.setObjectName("heroBtn")
        self.theme_btn.clicked.connect(self._toggle_theme)
        header.addWidget(self.theme_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        self._refresh_btn = QPushButton(tr("meter.refresh"))
        self._refresh_btn.setObjectName("heroBtn")
        self._refresh_btn.clicked.connect(on_request_report)
        header.addWidget(self._refresh_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        body_layout.addWidget(self._hero_banner)

        # Sub-navigation pills & "设为默认"
        nav_row = QHBoxLayout()
        nav_row.setSpacing(10)
        nav_pill = QFrame()
        nav_pill.setObjectName("pillGroup")
        np_layout = QHBoxLayout(nav_pill)
        np_layout.setContentsMargins(3, 3, 3, 3)
        np_layout.setSpacing(3)
        self.nav_group = QButtonGroup(self)
        self._tab_buttons: dict[str, QPushButton] = {}
        for index, (tab_key, _tab_label) in enumerate(TAB_ITEMS):
            btn = QPushButton(tr(f"meter.tab.{tab_key}"))
            btn.setCheckable(True)
            btn.setObjectName("navButton")
            btn.setProperty("tabKey", tab_key)
            btn.setProperty("tabIndex", index)
            self.nav_group.addButton(btn)
            np_layout.addWidget(btn)
            self._tab_buttons[tab_key] = btn
        nav_row.addWidget(nav_pill)
        nav_row.addStretch(1)

        self.subagents = QCheckBox(tr("meter.merge_subagents"))
        self.subagents.setChecked(True)
        self.subagents.setVisible(False)  # kept synced for external caller compatibility
        self.subagents.toggled.connect(on_toggle_subagents)

        self.default_btn = QPushButton(tr("meter.set_default"))
        self.default_btn.clicked.connect(self._save_default_tab)
        nav_row.addWidget(self.default_btn)
        body_layout.addLayout(nav_row)

        # Shared source + account scope filter bar (shown on overview & models views)
        self.scope_bar = QWidget()
        sb_layout = QHBoxLayout(self.scope_bar)
        sb_layout.setContentsMargins(0, 2, 0, 2)
        sb_layout.setSpacing(10)
        self._src_lbl = self._muted(tr("meter.scope.source"))
        sb_layout.addWidget(self._src_lbl)
        src_pill = QFrame()
        src_pill.setObjectName("pillGroup")
        sp_layout = QHBoxLayout(src_pill)
        sp_layout.setContentsMargins(3, 3, 3, 3)
        sp_layout.setSpacing(2)
        self.scope_source_group = QButtonGroup(self)
        self._scope_buttons: dict[str, QPushButton] = {}
        for key in ("all", "main", "subagent"):
            btn = QPushButton(tr(f"meter.scope.{key}"))
            btn.setCheckable(True)
            btn.setObjectName("modeButton")
            btn.setProperty("sourceFilter", key)
            self.scope_source_group.addButton(btn)
            sp_layout.addWidget(btn)
            self._scope_buttons[key] = btn
            if key == "all":
                btn.setChecked(True)
        sb_layout.addWidget(src_pill)

        sb_layout.addSpacing(8)
        self._ledger_lbl = self._muted(tr("meter.scope.ledger"))
        sb_layout.addWidget(self._ledger_lbl)
        self.account_box = QComboBox()
        self.account_box.addItem(tr("meter.account.all"), "all")
        self.account_box.setMinimumWidth(210)
        sb_layout.addWidget(self.account_box)
        self.account_meta = self._muted("")
        sb_layout.addWidget(self.account_meta)
        sb_layout.addStretch(1)
        body_layout.addWidget(self.scope_bar)

        # Stacked Views
        self.stack = QStackedWidget()
        self.dashboard = UsageDashboard()
        self.speed_view = SpeedComparisonView()

        # Tab 3: Models breakdown table
        models_page = QWidget()
        mp_layout = QVBoxLayout(models_page)
        mp_layout.setContentsMargins(0, 4, 0, 0)
        models_card = QFrame()
        models_card.setObjectName("card")
        mc_layout = QVBoxLayout(models_card)
        mc_layout.setContentsMargins(12, 10, 12, 10)
        mc_layout.setSpacing(8)
        self._model_header_keys = (
            "meter.col.model", "meter.col.total_tok", "meter.col.share", "meter.col.input",
            "meter.col.cache_read", "meter.col.thinking", "meter.col.response", "meter.col.cache_hit",
            "meter.col.cost", "meter.col.decode_tps", "meter.col.peak", "meter.col.e2e",
            "meter.col.ttft", "meter.col.steps",
        )
        self.models = self._table(tuple(tr(k) for k in self._model_header_keys))
        mc_layout.addWidget(self.models, 1)
        mp_layout.addWidget(models_card, 1)

        # Tab 4: Live conversation + 4 real-time KPI cards + per-step table
        steps_page = QWidget()
        stp_layout = QVBoxLayout(steps_page)
        stp_layout.setContentsMargins(0, 4, 0, 0)
        stp_layout.setSpacing(10)
        self.conversation = QLabel(tr("meter.conv.waiting"))
        self.conversation.setObjectName("muted")
        stp_layout.addWidget(self.conversation)

        cards = QGridLayout()
        cards.setSpacing(10)
        self.card_speed = _Card(tr("meter.card.speed"), "#0EA5E9")
        self.card_quota = _Card(tr("meter.card.quota"), "#10B981")
        self.card_cache = _Card(tr("meter.card.cache"), "#14B8A6")
        self.card_ctx = _Card(tr("meter.card.ctx"), "#8B5CF6")
        self.ctx_bar = self.card_ctx.add_bar()
        self.quota_bar = self.card_quota.add_bar()
        for index, card in enumerate((self.card_speed, self.card_quota, self.card_cache, self.card_ctx)):
            cards.addWidget(card, 0, index)
            cards.setColumnStretch(index, 1)
        stp_layout.addLayout(cards)

        steps_card = QFrame()
        steps_card.setObjectName("card")
        sc_layout = QVBoxLayout(steps_card)
        sc_layout.setContentsMargins(12, 10, 12, 10)
        self._step_header_keys = (
            "meter.col.time", "meter.col.model", "meter.col.input", "meter.col.cache_read",
            "meter.col.output", "meter.col.think_reply", "meter.col.ttft", "meter.col.duration",
            "meter.col.decode_tps", "meter.col.e2e", "meter.col.tools",
        )
        self.steps = self._table(tuple(tr(k) for k in self._step_header_keys))
        sc_layout.addWidget(self.steps, 1)
        stp_layout.addWidget(steps_card, 1)

        self.stack.addWidget(self.dashboard)
        self.stack.addWidget(self.speed_view)
        self.stack.addWidget(models_page)
        self.stack.addWidget(steps_page)
        body_layout.addWidget(self.stack, 1)
        root.addWidget(body, 1)

        # Compact bottom status bar
        status_bar = QFrame()
        status_bar.setObjectName("statusBar")
        sb_bottom = QHBoxLayout(status_bar)
        sb_bottom.setContentsMargins(16, 7, 16, 7)
        self.footer = QLabel(tr("meter.footer.init"))
        self.footer.setObjectName("muted")
        sb_bottom.addWidget(self.footer, 1)
        root.addWidget(status_bar)

        self.nav_group.buttonClicked.connect(self._on_nav_clicked)
        self.scope_source_group.buttonClicked.connect(lambda _b: self._apply_filters(sync_speed=True))
        self.speed_view.source_changed.connect(self._sync_source_from_speed)
        self.account_box.currentIndexChanged.connect(lambda _i: self._apply_filters())
        self.dashboard.portrait_card.portrait_changed.connect(self._avatar.set_portrait)

        self.set_theme(self._theme, notify=False)
        self.switch_tab(self._default_tab)

        self._timer = QTimer(self)
        self._timer.timeout.connect(on_request_report)

    @staticmethod
    def _muted(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("muted")
        return label

    @staticmethod
    def _table(headers: tuple[str, ...]) -> QTableWidget:
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(list(headers))
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setAlternatingRowColors(True)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        return table

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rect = QRectF(self.rect())
        dark = self._theme == "dark"

        # Base twilight / sky-mist gradient
        bg = QLinearGradient(0, 0, rect.width(), rect.height())
        if dark:
            bg.setColorAt(0.0, QColor("#08101E"))
            bg.setColorAt(0.55, QColor("#0D192F"))
            bg.setColorAt(1.0, QColor("#091326"))
        else:
            bg.setColorAt(0.0, QColor("#EAF3FF"))
            bg.setColorAt(0.55, QColor("#F3F8FF"))
            bg.setColorAt(1.0, QColor("#E4F0FF"))
        painter.fillRect(rect, bg)

        # Subtle atmospheric glowing water-ripples & bubbles behind frosted cards (avoids duplicating Roxy below banner)
        if not self._bg_pix.isNull():
            pw, ph = float(self._bg_pix.width()), float(self._bg_pix.height())
            src = QRectF(0.0, ph * 0.32, pw * 0.62, ph * 0.68)
            scale = max(rect.width() / src.width(), rect.height() / src.height())
            dw, dh = src.width() * scale, src.height() * scale
            dx = (rect.width() - dw) * 0.5
            dy = (rect.height() - dh) * 0.5
            painter.save()
            painter.setOpacity(0.18 if dark else 0.15)
            painter.drawPixmap(QRectF(dx, dy, dw, dh), self._bg_pix, src)
            painter.restore()
        painter.end()

    # ----- theme & navigation -----------------------------------------------

    def retranslate(self) -> None:
        self.setWindowTitle("洛琪希 · 水圣额度观测站")
        self._title_lbl.setText("洛琪希 · 水圣额度观测站")
        self.theme_btn.setText(tr("meter.theme.light") if self._theme == "dark" else tr("meter.theme.dark"))
        self._refresh_btn.setText(tr("meter.refresh"))
        for key, btn in self._tab_buttons.items():
            btn.setText(tr(f"meter.tab.{key}"))
        self.subagents.setText(tr("meter.merge_subagents"))
        self.default_btn.setText(tr("meter.is_default") if self.current_tab() == self._default_tab else tr("meter.set_default"))
        self._src_lbl.setText(tr("meter.scope.source"))
        for key, btn in self._scope_buttons.items():
            btn.setText(tr(f"meter.scope.{key}"))
        self._ledger_lbl.setText(tr("meter.scope.ledger"))
        self.models.setHorizontalHeaderLabels([tr(k) for k in self._model_header_keys])
        self.steps.setHorizontalHeaderLabels([tr(k) for k in self._step_header_keys])
        self.card_speed.title_label.setText(tr("meter.card.speed"))
        self.card_quota.title_label.setText(tr("meter.card.quota"))
        self.card_cache.title_label.setText(tr("meter.card.cache"))
        self.card_ctx.title_label.setText(tr("meter.card.ctx"))
        self.dashboard.retranslate()
        self.speed_view.retranslate()
        if self._last_report is not None:
            self.update_report(self._last_report)
        elif self._last_snapshot is not None:
            self.update_live(self._last_snapshot)
        else:
            self.source.setText(tr("meter.connecting"))
            self.conversation.setText(tr("meter.conv.waiting"))
            self.footer.setText(tr("meter.footer.init"))
            self.account_box.blockSignals(True)
            self.account_box.setItemText(0, tr("meter.account.all"))
            self.account_box.blockSignals(False)

    def set_form(self, form_id: str) -> None:
        self.dashboard.set_form(form_id)

    def set_theme(self, theme: str, *, notify: bool = True) -> None:
        self._theme = theme if theme in ("light", "dark") else "dark"
        self.setStyleSheet(DARK_QSS if self._theme == "dark" else LIGHT_QSS)
        self.theme_btn.setText(tr("meter.theme.light") if self._theme == "dark" else tr("meter.theme.dark"))
        self._hero_banner.set_theme(self._theme)
        self._avatar.set_theme(self._theme)
        self.dashboard.set_theme(self._theme)
        self.speed_view.set_theme(self._theme)
        self.update()
        if notify and self._on_theme_changed is not None:
            self._on_theme_changed(self._theme)

    def _toggle_theme(self) -> None:
        self.set_theme("dark" if self._theme == "light" else "light", notify=True)

    def current_tab(self) -> str:
        idx = self.stack.currentIndex()
        if 0 <= idx < len(TAB_ITEMS):
            return TAB_ITEMS[idx][0]
        return "overview"

    def switch_tab(self, tab_key: str) -> None:
        btn = self._tab_buttons.get(tab_key) or self._tab_buttons["overview"]
        btn.setChecked(True)
        idx = int(btn.property("tabIndex"))
        self.stack.setCurrentIndex(idx)
        self.scope_bar.setVisible(tab_key in ("overview", "models"))
        self.default_btn.setText(tr("meter.is_default") if tab_key == self._default_tab else tr("meter.set_default"))

    def _on_nav_clicked(self, button: QPushButton) -> None:
        self.switch_tab(str(button.property("tabKey") or "overview"))

    def _save_default_tab(self) -> None:
        self._default_tab = self.current_tab()
        self.default_btn.setText(tr("meter.is_default"))
        if self._on_default_tab_changed is not None:
            self._on_default_tab_changed(self._default_tab)

    # ----- lifecycle --------------------------------------------------------

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._on_request_report()
        self._timer.start(8_000)

    def hideEvent(self, event) -> None:
        self._timer.stop()
        super().hideEvent(event)

    # ----- rendering --------------------------------------------------------

    def _source_filter(self) -> str:
        btn = self.scope_source_group.checkedButton()
        return str(btn.property("sourceFilter") or "all") if btn else "all"

    def _account_filter(self) -> str:
        return str(self.account_box.currentData() or "all")

    def update_live(self, snap: LiveSnapshot | None) -> None:
        self._last_snapshot = snap
        if snap is None:
            self.source.setText(tr("meter.disconnected"))
            self.source.setStyleSheet("color:#6B7280;")
            return
        color = SOURCE_TEXT.get(snap.source, (snap.source, "#6B7280"))[1]
        text = tr(f"meter.source.{snap.source}") if snap.source in SOURCE_TEXT else snap.source
        self.source.setText(text)
        self.source.setStyleSheet(f"color:{color};")
        state = tr("meter.state.running") if snap.running else tr("meter.state.idle")
        self.conversation.setText(
            tr(
                "meter.conv.line",
                title=snap.title,
                state=state,
                selected=snap.selected_model_label,
                last=snap.last_step_model_label or "—",
            )
        )
        self.card_speed.value.setText(_num(snap.display_rate, " tok/s"))
        ttft = f"{snap.latest_ttft_ms / 1000:.2f}s" if snap.latest_ttft_ms else "—"
        self.card_speed.detail.setText(
            tr("meter.speed_detail", avg=_num(snap.avg_decode_tps), e2e=_num(snap.latest_e2e_tps), ttft=ttft)
        )
        five, five_reset = snap.quota_for("5h")
        week, week_reset = snap.quota_for("week")
        if five is not None or week is not None:
            self.card_quota.value.setText(f"5h {five:.0f}%" if five is not None else "5h —")
            week_text = tr("meter.quota_week_fmt", val=f"{week:.0f}%" if week is not None else "—")
            self.card_quota.detail.setText(f"{week_text} · {format_reset_countdown(five_reset) or tr('meter.quota_5h_win')}")
            self.quota_bar.setValue(int((five if five is not None else 0) * 10))
        else:
            self.card_quota.value.setText("—")
            self.card_quota.detail.setText(tr("meter.quota_offline"))
            self.quota_bar.setValue(0)
        self.dashboard.set_quota(
            (five, format_reset_countdown(five_reset) if five is not None else ""),
            (week, format_reset_countdown(week_reset) if week is not None else ""),
        )
        self.card_cache.value.setText(f"{snap.cache_hit_pct:.1f}%")
        self.card_cache.detail.setText(tr("meter.cache_detail", total=format_tokens(snap.cumulative_total_tokens)))
        self.card_ctx.value.setText(f"{snap.context_pct:.1f}%")
        self.card_ctx.detail.setText(f"{snap.context_used_tokens:,} / {snap.context_limit_tokens:,}")
        self.ctx_bar.setValue(int(min(100.0, snap.context_pct) * 10))
        self._update_status_bar()

    def update_report(self, report: MeterReport) -> None:
        self._last_report = report
        self.update_live(report.live)
        self.updated.setText(tr("meter.updated_at", time=datetime.fromtimestamp(report.generated_at).strftime("%H:%M:%S")))
        self._sync_account_box(report)
        self._apply_filters()

    def _sync_account_box(self, report: MeterReport) -> None:
        current = self.account_box.currentData() or "all"
        accounts = list(getattr(report, "accounts", ()) or ())
        unattr_count = sum(1 for c in report.conversations if not getattr(c, "account_id", ""))
        self.account_box.blockSignals(True)
        self.account_box.clear()
        self.account_box.addItem(tr("meter.account.all"), "all")
        for acct_id, tier in accounts:
            suffix = f" · {tier}" if tier else ""
            self.account_box.addItem(tr("meter.account.item", id=acct_id, suffix=suffix), acct_id)
        if unattr_count > 0:
            self.account_box.addItem(tr("meter.account.unattr", count=unattr_count), "unattributed")
        idx = self.account_box.findData(current)
        self.account_box.setCurrentIndex(idx if idx >= 0 else 0)
        self.account_box.blockSignals(False)

        attr_txt = tr("meter.account.attr_some", count=len(accounts)) if accounts else tr("meter.account.attr_none")
        extra_txt = tr("meter.account.extra_unattr") if unattr_count else ""
        self.account_meta.setText(tr("meter.account.meta", attr=attr_txt, extra=extra_txt, total=len(report.conversations)))

    def _sync_source_from_speed(self, source_key: str) -> None:
        for btn in self.scope_source_group.buttons():
            if str(btn.property("sourceFilter") or "all") == source_key:
                if not btn.isChecked():
                    btn.setChecked(True)
                    self._apply_filters(sync_speed=False)
                break

    def _apply_filters(self, *, sync_speed: bool = False) -> None:
        report = self._last_report
        if report is None:
            return
        src_filter = self._source_filter()
        acct_filter = self._account_filter()
        if sync_speed:
            self.speed_view.set_source_filter(src_filter)
        # Keep compatibility checkbox synced when user switches to main-only vs all
        want_sub = src_filter != "main"
        if self.subagents.isChecked() != want_sub:
            self.subagents.blockSignals(True)
            self.subagents.setChecked(want_sub)
            self.subagents.blockSignals(False)

        filtered = speed_stats.filter_conversations(
            report.conversations,
            source_filter=src_filter,
            account_filter=acct_filter,
        )
        tier_name = report.user_tier_name or (report.live.user_tier_name if report.live else "")
        self.dashboard.set_conversations(
            filtered,
            source=report.source,
            user_tier_name=tier_name,
            updated_at=report.generated_at,
        )
        self.speed_view.set_conversations(speed_stats.filter_conversations(report.conversations, account_filter=acct_filter))

        # Populate "按模型 / 费用" table for the filtered slice
        model_rows = build_model_rows(filtered) if (src_filter != "all" or acct_filter != "all") else report.models
        try:
            table = pricing.load_table()
            cost_map = {r.name: r.total_usd for r in pricing.compute(filtered, table).rows if r.priced}
            rate = table.usd_to_cny
        except (OSError, ValueError, KeyError):
            table = None
            cost_map = {}
            rate = 7.25

        self.models.setRowCount(len(model_rows))
        for row, model in enumerate(model_rows):
            matched = table.find("", model.label) if table else None
            cost_val = cost_map.get(matched.name) if matched else cost_map.get(model.label)
            cost_text = pricing.format_usd_cny(cost_val, rate) if cost_val else "—"
            values = (
                model.label,
                format_tokens(model.total_tokens),
                f"{model.share_pct:.1f}%",
                format_tokens(model.input_tokens),
                format_tokens(model.cache_read_tokens),
                format_tokens(model.thinking_tokens),
                format_tokens(model.response_tokens),
                f"{model.cache_hit_pct:.1f}%",
                cost_text,
                _num(model.avg_decode_tps),
                _num(model.peak_decode_tps),
                _num(model.avg_e2e_tps),
                f"{model.avg_ttft_ms / 1000:.2f}s" if model.avg_ttft_ms else "—",
                str(model.steps),
            )
            self._fill_row(self.models, row, values)

        steps = list(reversed(report.active.steps[-60:])) if report.active else []
        self.steps.setRowCount(len(steps))
        for row, step in enumerate(steps):
            clock = datetime.fromtimestamp(step.created_ms / 1000).strftime("%H:%M:%S") if step.created_ms else "—"
            dur_s = step.duration_ms / 1000.0 if getattr(step, "duration_ms", None) else None
            values = (
                clock,
                step.model_label,
                format_tokens(step.input_tokens),
                format_tokens(step.cache_read_tokens),
                format_tokens(step.output_tokens),
                f"{format_tokens(step.thinking_tokens)} / {format_tokens(step.response_tokens)}",
                f"{step.ttft_ms / 1000:.2f}s" if step.ttft_ms else "—",
                f"{dur_s:.2f}s" if dur_s else "—",
                _num(step.decode_tps),
                _num(step.e2e_tps),
                ", ".join(step.tool_calls[:4]),
            )
            self._fill_row(self.steps, row, values)
        self._update_status_bar(filtered)

    def _update_status_bar(self, filtered: list | None = None) -> None:
        snap = self._last_snapshot
        report = self._last_report
        state = tr("meter.state.running") if (snap and snap.running) else tr("meter.state.ready")
        active_steps = len(report.active.steps) if (report and report.active) else 0
        rate = snap.display_rate if snap else None
        speed_txt = f"{rate:.1f} tok/s" if rate else "— tok/s"
        convs = filtered if filtered is not None else (report.conversations if report else [])
        total_tok = sum(s.total_tokens for c in convs for s in c.steps)
        cache_tok = sum(s.cache_read_tokens for c in convs for s in c.steps)
        fresh_tok = sum(s.input_tokens for c in convs for s in c.steps)
        hit_pct = (cache_tok / (cache_tok + fresh_tok) * 100.0) if (cache_tok + fresh_tok) else (snap.cache_hit_pct if snap else 0.0)
        self.footer.setText(
            tr("meter.footer", state=state, steps=active_steps, speed=speed_txt, total=format_tokens(total_tok), hit=hit_pct)
        )

    @staticmethod
    def _fill_row(table: QTableWidget, row: int, values: tuple[str, ...]) -> None:
        for column, value in enumerate(values):
            item = QTableWidgetItem(value)
            if column > 0:
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            table.setItem(row, column, item)
