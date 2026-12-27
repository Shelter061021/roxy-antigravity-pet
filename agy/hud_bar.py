"""Qt port of agy-hud-bar: a small always-on-top telemetry card.

A narrow vertical card, one metric per row: ⚡ tok/s, the 5-hour and weekly
quota (each with a bar), cache hit rate, context used.

It either rides along under/above the pet ("attached") or floats freely where
the user drops it ("floating"), e.g. next to Antigravity's composer.
"""

from __future__ import annotations

from collections.abc import Callable
import math

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QAction, QActionGroup, QColor, QLinearGradient, QMouseEvent, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGraphicsDropShadowEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QVBoxLayout,
    QWidget,
)

from app.i18n import tr
from .telemetry import LiveSnapshot, format_reset_countdown, format_tokens

TAIL = 9  # height of the dialog tail that points at the pet
APPEARANCES = {
    "dialog": ("对话框（指向桌宠的漫画卡片）", ""),
    "capsule": ("暗紫星夜胶囊", "background:rgba(32,24,58,238);border:1px solid rgba(167,139,250,145);"),
    "seamless": ("无边框融合（透明底）", "background:rgba(15,23,42,136);border:1px solid rgba(255,255,255,28);"),
    "glass": ("轻透紫雾毛玻璃", "background:rgba(32,24,58,192);border:1px solid rgba(196,181,253,115);"),
}
SOURCE_NAMES = {
    "ls": "语言服务实时",
    "pet_live": "AGY 桌宠插件实时",
    "hud_live": "Token Meter 侧边栏",
    "transcript": "本地会话日志（离线）",
}


def _rgb(hex_color: str) -> str:
    return f"color:{hex_color};"


class QuotaBar(QWidget):
    """A thin rounded bar showing how much of a quota window is left."""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(64, 6)
        self.fraction: float | None = None
        self.color = QColor("#34D399")
        self._seamless = False

    def set_seamless(self, seamless: bool) -> None:
        flag = bool(seamless)
        if flag != self._seamless:
            self._seamless = flag
            self.update()

    def set_value(self, percent: float | None, color: str) -> None:
        self.fraction = None if percent is None else max(0.0, min(1.0, percent / 100.0))
        self.color = QColor(color)
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 54 if self._seamless else 34))
        painter.drawRoundedRect(QRectF(self.rect()), 3, 3)
        if self.fraction:
            fill = QRectF(0, 0, self.width() * self.fraction, self.height())
            painter.setBrush(self.color)
            painter.drawRoundedRect(fill, 3, 3)


class HudBar(QWidget):
    settings_changed = Signal()
    hover_changed = Signal(bool)

    def __init__(
        self,
        *,
        settings: dict,
        on_open_meter: Callable[[], None],
        on_refresh: Callable[[], None],
        on_pin: Callable[[str], None],
        on_hide: Callable[[], None],
    ) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle("AGY HUD")
        self.settings = settings
        self._on_open_meter = on_open_meter
        self._on_refresh = on_refresh
        self._on_pin = on_pin
        self._on_hide = on_hide
        self._drag_from: QPoint | None = None
        self._conversations: list[tuple[str, str]] = []
        self._pet_rect: QRect | None = None
        self.hovered: bool = False
        self.menu_open: bool = False

        self._tail_dir: str | None = None  # "down" (HUD above pet), "up" (below) or None
        self._outer = QVBoxLayout(self)
        self._outer.setContentsMargins(0, 0, 0, 0)
        outer = self._outer
        self.pill = QFrame()
        self.pill.setObjectName("pill")
        outer.addWidget(self.pill)
        self.card = self._build_card()
        outer.addWidget(self.card)
        # One metric per row; the quota is two rows (5-hour, weekly) with bars.
        grid = QGridLayout(self.pill)
        grid.setContentsMargins(10, 6, 10, 7)
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(3)

        self.dot = QLabel("●")
        self.speed = QLabel("— tok/s")
        self.quota_5h = QLabel("—")
        self.quota_week = QLabel("—")
        self.quota_5h_bar = QuotaBar()
        self.quota_week_bar = QuotaBar()
        self.cache = QLabel("—%")
        self.context = QLabel("—")
        self._last_snapshot: LiveSnapshot | None = None
        self._pill_muted_labels: list[QLabel] = []
        self._pill_shadow_labels: list[QLabel] = [self.speed, self.quota_5h, self.quota_week, self.cache, self.context]
        head = QHBoxLayout()
        head.setSpacing(4)
        head.addWidget(self.dot)
        bolt = self._muted("⚡", "#38BDF8")
        self._pill_shadow_labels.append(bolt)
        head.addWidget(bolt)
        head.addWidget(self.speed)
        head.addStretch(1)
        grid.addLayout(head, 0, 0, 1, 3)
        self._pill_week_cap = self._muted(tr("hud.cap.week"))
        self._pill_5h_cap = self._muted("5h")
        for row, (cap, bar, value) in enumerate(
            ((self._pill_5h_cap, self.quota_5h_bar, self.quota_5h), (self._pill_week_cap, self.quota_week_bar, self.quota_week)),
            start=1,
        ):
            self._pill_muted_labels.append(cap)
            self._pill_shadow_labels.append(cap)
            grid.addWidget(cap, row, 0)
            grid.addWidget(bar, row, 1, Qt.AlignmentFlag.AlignVCenter)
            grid.addWidget(value, row, 2, Qt.AlignmentFlag.AlignRight)
            value.setStyleSheet(_rgb("#9CA3AF") + "font-weight:600;")
        self._pill_cache_cap = self._muted(tr("hud.cap.cache"))
        self._pill_ctx_cap = self._muted(tr("hud.cap.context"))
        for row, (cap, value) in enumerate(((self._pill_cache_cap, self.cache), (self._pill_ctx_cap, self.context)), start=3):
            self._pill_muted_labels.append(cap)
            self._pill_shadow_labels.append(cap)
            grid.addWidget(cap, row, 0)
            grid.addWidget(value, row, 1, 1, 2, Qt.AlignmentFlag.AlignRight)
        for label, color in ((self.speed, "#E5E7EB"), (self.cache, "#2DD4BF"), (self.context, "#C4B5FD")):
            label.setStyleSheet(_rgb(color) + "font-weight:600;")
        self.dot.setStyleSheet("color:#6B7280;font-size:8px;")
        self.setStyleSheet("QLabel{font-family:'Segoe UI','Microsoft YaHei UI';font-size:12px;background:transparent;border:none;}")
        self.apply_appearance()
        self.pill.setToolTip(tr("hud.loading"))

    # ----- construction helpers ---------------------------------------------

    @staticmethod
    def _muted(text: str, color: str = "#9CA3AF") -> QLabel:
        label = QLabel(text)
        label.setStyleSheet(_rgb(color))
        return label

    def _build_card(self) -> QFrame:
        # Mushoku Tensei · Roxy Water-Saint Grimoire minimalist quota badge:
        # Row 1: ✦ 5h 66%  ·  周 71%
        # Row 2: [aqua mana bar] [gold-aqua bar]
        # Row 3: 魔力 68%          2h53m重置 / ⚡207/s
        card = QFrame()
        card.setObjectName("card")
        card.setMinimumWidth(208)
        card.setMaximumWidth(248)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 9, 12, 9)
        layout.setSpacing(5)

        self.card_values: dict[str, QLabel] = {}
        self._card_captions: dict[str, QLabel] = {}

        row1 = QHBoxLayout()
        row1.setSpacing(5)
        self.card_dot = QLabel("●")
        self.card_dot.setStyleSheet("color:#68d4ff;font-size:8px;")
        cap_5h = QLabel("5h")
        cap_5h.setStyleSheet("color:#93add6;font-size:11px;font-weight:600;")
        val_5h = QLabel("—")
        val_5h.setStyleSheet("color:#eef5ff;font-size:13px;font-weight:700;")
        sep = QLabel("·")
        sep.setStyleSheet("color:rgba(148,186,255,110);font-size:12px;font-weight:700;")
        cap_wk = QLabel("周")
        cap_wk.setStyleSheet("color:#93add6;font-size:11px;font-weight:600;")
        val_wk = QLabel("—")
        val_wk.setStyleSheet("color:#eef5ff;font-size:13px;font-weight:700;")
        row1.addWidget(self.card_dot)
        row1.addWidget(cap_5h)
        row1.addWidget(val_5h)
        row1.addWidget(sep)
        row1.addWidget(cap_wk)
        row1.addWidget(val_wk)
        row1.addStretch(1)
        layout.addLayout(row1)

        # Ultra-slim twin glowing water-mana bars
        bars = QHBoxLayout()
        bars.setSpacing(6)
        self._card_5h_bar = QuotaBar()
        self._card_5h_bar.setFixedSize(78, 4)
        self._card_wk_bar = QuotaBar()
        self._card_wk_bar.setFixedSize(78, 4)
        bars.addWidget(self._card_5h_bar, 1)
        bars.addWidget(self._card_wk_bar, 1)
        layout.addLayout(bars)

        row2 = QHBoxLayout()
        row2.setSpacing(6)
        self.card_title = QLabel("上下文 —")
        self.card_title.setStyleSheet("color:#b6cae8;font-size:11px;font-weight:600;")
        self.card_model = QLabel("")
        self.card_model.setStyleSheet("color:#8ca6cf;font-size:11px;font-weight:600;")
        row2.addWidget(self.card_title)
        row2.addStretch(1)
        row2.addWidget(self.card_model)
        layout.addLayout(row2)

        self._card_captions["quota_5h"] = cap_5h
        self._card_captions["quota_week"] = cap_wk
        self.card_values["quota_5h"] = val_5h
        self.card_values["quota_week"] = val_wk
        for extra in ("speed", "cache", "context", "quota_5h_reset", "quota_week_reset"):
            self.card_values[extra] = QLabel("")
        return card

    def retranslate(self) -> None:
        self._pill_week_cap.setText(tr("hud.cap.week"))
        self._pill_cache_cap.setText(tr("hud.cap.cache"))
        self._pill_ctx_cap.setText(tr("hud.cap.context"))
        self._card_captions["quota_5h"].setText("5h")
        self._card_captions["quota_week"].setText(tr("hud.cap.week"))
        if self._last_snapshot is not None:
            self.update_snapshot(self._last_snapshot)
        else:
            self.card_title.setText(tr("hud.waiting"))
            self.pill.setToolTip(tr("hud.loading"))
            self.card.setToolTip(self.pill.toolTip())
            self.adjustSize()

    @property
    def dialog(self) -> bool:
        return self.settings.get("hud_appearance", "capsule") == "dialog"

    def _sync_tail_margins(self) -> None:
        top = TAIL if self.dialog and self._tail_dir == "up" else 0
        bottom = TAIL if self.dialog and self._tail_dir == "down" else 0
        self._outer.setContentsMargins(0, top, 0, bottom)

    def paintEvent(self, _event) -> None:
        if not self.dialog:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        body = QRectF(self.card.geometry()).adjusted(1.0, 1.0, -1.0, -1.0)
        path = QPainterPath()
        path.addRoundedRect(body, 11, 11)
        if self._tail_dir in {"up", "down"} and self._pet_rect is not None:
            tip_x = min(max(self._pet_rect.center().x() - self.x(), body.left() + 18), body.right() - 18)
            if self._tail_dir == "down":
                base_y, tip_y = body.bottom() - 1, body.bottom() + TAIL - 1
            else:
                base_y, tip_y = body.top() + 1, body.top() - TAIL + 1
            tail = QPainterPath()
            tail.addPolygon(QPolygonF([QPointF(tip_x - 6.5, base_y), QPointF(tip_x + 6.5, base_y), QPointF(tip_x, tip_y)]))
            path = path.united(tail)

        # Unified Roxy Water-Mist Glass fill (matching menu & speech bubble, zero gold)
        grad = QLinearGradient(body.topLeft(), body.bottomRight())
        grad.setColorAt(0.0, QColor(24, 34, 56, 238))
        grad.setColorAt(1.0, QColor(16, 23, 40, 242))
        painter.fillPath(path, grad)

        # Subtle cool water-ripple watermark inside right edge
        painter.save()
        painter.setClipPath(path)
        cx, cy = body.right() - 16.0, body.center().y()
        painter.setPen(QPen(QColor(135, 185, 255, 24), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(cx, cy), 18.0, 18.0)
        painter.drawEllipse(QPointF(cx, cy), 30.0, 30.0)
        painter.restore()

        # Single crisp cool ice-blue 1.2px hairline border
        painter.setPen(QPen(QColor(148, 186, 255, 125), 1.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)

    def apply_appearance(self) -> None:
        key = self.settings.get("hud_appearance", "capsule")
        style = APPEARANCES.get(key, APPEARANCES["capsule"])[1]
        is_seamless = key == "seamless"
        self.pill.setVisible(not self.dialog)
        self.card.setVisible(self.dialog)
        self.card.setStyleSheet("QFrame#card{background:transparent;border:none;}")
        self._sync_tail_margins()
        self.pill.setStyleSheet(f"QFrame#pill{{{style}border-radius:9px;}}")
        self.quota_5h_bar.set_seamless(is_seamless)
        self.quota_week_bar.set_seamless(is_seamless)
        caption_color = "#E2E8F0" if is_seamless else "#9CA3AF"
        for label in self._pill_muted_labels:
            label.setStyleSheet(_rgb(caption_color))
        self.speed.setStyleSheet(_rgb("#F8FAFC" if is_seamless else "#E5E7EB") + "font-weight:600;")
        for label in self._pill_shadow_labels:
            if is_seamless:
                shadow = QGraphicsDropShadowEffect(label)
                shadow.setBlurRadius(4)
                shadow.setOffset(0, 1)
                shadow.setColor(QColor(0, 0, 0, 190))
                label.setGraphicsEffect(shadow)
            else:
                label.setGraphicsEffect(None)
        locked = self.settings.get("hud_mode") == "floating" and self.settings.get("hud_locked", False)
        self.setCursor(Qt.CursorShape.ArrowCursor if locked else Qt.CursorShape.SizeAllCursor)
        self.adjustSize()

    # ----- data ---------------------------------------------------------------

    def update_snapshot(self, snap: LiveSnapshot | None) -> None:
        self._last_snapshot = snap
        if snap is None:
            self.dot.setStyleSheet("color:#6B7280;font-size:8px;")
            self.card_dot.setStyleSheet("color:#9ca3af;font-size:8px;")
            self.card_title.setText(tr("hud.not_running"))
            self.pill.setToolTip(tr("hud.waiting_tip"))
            self.card.setToolTip(self.pill.toolTip())
            return
        self._conversations = snap.conversations
        self.dot.setStyleSheet(f"color:{'#22D3EE' if snap.running else '#34D399'};font-size:8px;")
        rate = snap.display_rate
        self.speed.setText(f"{rate:.1f} tok/s" if rate else "— tok/s")

        is_seamless = self.settings.get("hud_appearance", "capsule") == "seamless"
        none_color = "#CBD5E1" if is_seamless else "#9CA3AF"
        for label, bar, kind in ((self.quota_5h, self.quota_5h_bar, "5h"), (self.quota_week, self.quota_week_bar, "week")):
            q, _reset = snap.quota_for(kind)
            label.setText(f"{q:.0f}%" if q is not None else "—")
            color = none_color if q is None else "#F87171" if q <= 15 else "#FBBF24" if q <= 35 else "#34D399"
            label.setStyleSheet(_rgb(color) + "font-weight:600;")
            bar.set_value(q, color)
        self.cache.setText(f"{snap.cache_hit_pct:.1f}%")
        pct = snap.context_pct
        self.context.setText(f"{format_tokens(snap.context_used_tokens)} · {pct:.0f}%")
        ctx_color = "#F87171" if pct >= 80 else "#FBBF24" if pct >= 55 else "#C4B5FD"
        self.context.setStyleSheet(_rgb(ctx_color) + "font-weight:600;")

        self._update_card(snap)

        def fmt_rate(value: float | None) -> str:
            return f"{value:.1f} tok/s" if value else "—"

        ttft = f"{snap.latest_ttft_ms / 1000:.2f}s" if snap.latest_ttft_ms else "—"
        quota_lines = []
        for kind, caption in (("5h", tr("hud.quota_5h_name")), ("week", tr("hud.quota_week_name"))):
            q, reset = snap.quota_for(kind)
            if q is None:
                quota_lines.append(f"{caption} —")
            else:
                countdown = format_reset_countdown(reset)
                quota_lines.append(f"{caption} {q:.1f}%" + (f" ({countdown})" if countdown else ""))
        quota_detail = " | ".join(quota_lines)
        mode = tr("hud.mode.pinned") if self.settings.get("pinned_conversation") else tr("hud.mode.auto")
        source_label = tr(f"hud.source.{snap.source}") if snap.source in SOURCE_NAMES else snap.source
        self.pill.setToolTip(
            "\n".join(
                (
                    tr("hud.tip.session", title=snap.title, mode=mode),
                    tr("hud.tip.model", selected=snap.selected_model_label, last=snap.last_step_model_label),
                    "────────────────────────────",
                    tr("hud.tip.speed", latest=self.speed.text(), avg=fmt_rate(snap.avg_decode_tps), e2e=fmt_rate(snap.latest_e2e_tps), ttft=ttft),
                    tr("hud.tip.quota", detail=quota_detail),
                    tr("hud.tip.cache", pct=snap.cache_hit_pct),
                    tr("hud.tip.context", used=snap.context_used_tokens, limit=snap.context_limit_tokens, pct=pct),
                    tr("hud.tip.total", total=format_tokens(snap.cumulative_total_tokens)),
                    tr("hud.tip.source", source=source_label),
                    "────────────────────────────",
                    tr("hud.tip.footer"),
                )
            )
        )
        self.card.setToolTip(self.pill.toolTip())
        self.adjustSize()
        if self._pet_rect is not None:
            self.follow_pet(
                self._pet_rect,
                getattr(self, "_sprite_top", None),
                prefer_above=getattr(self, "_prefer_above", False),
            )

    def _update_card(self, snap: LiveSnapshot) -> None:
        self.card_dot.setStyleSheet(f"color:{'#5ce1ff' if snap.running else '#7ea6f6'};font-size:8px;")
        q5, reset5 = snap.quota_for("5h")
        qw, _resetw = snap.quota_for("week")
        for key, bar, quota in (("quota_5h", self._card_5h_bar, q5), ("quota_week", self._card_wk_bar, qw)):
            self.card_values[key].setText(f"{quota:.0f}%" if quota is not None else "—")
            if quota is None:
                c = "#8b9ec0"
            elif quota <= 15:
                c = "#f87171"
            elif quota <= 35:
                c = "#fbbf24"
            else:
                c = "#6ad4ff" if key == "quota_5h" else "#8eb4ff"
            self.card_values[key].setStyleSheet(f"color:{c};font-weight:700;font-size:13px;")
            bar.set_value(quota, c)
        pct = snap.context_pct
        ctx_color = "#f87171" if pct >= 80 else "#fbbf24" if pct >= 55 else "#b6cae8"
        self.card_title.setText(f"上下文 {pct:.0f}%")
        self.card_title.setStyleSheet(f"color:{ctx_color};font-size:11px;font-weight:600;")
        rate = snap.display_rate
        if snap.running and rate:
            self.card_model.setText(f"⚡{rate:.0f}/s")
            self.card_model.setStyleSheet("color:#6ad4ff;font-size:11px;font-weight:700;")
        else:
            cd = format_reset_countdown(reset5) if q5 is not None else ""
            short_cd = cd.replace(" 后重置", "重置").replace(" ", "") if cd else ""
            if "(" in short_cd:
                short_cd = short_cd.split("(", 1)[0]
            self.card_model.setText(short_cd or f"缓存 {snap.cache_hit_pct:.0f}%")
            self.card_model.setStyleSheet("color:#8ca6cf;font-size:11px;font-weight:600;")

    # ----- positioning ------------------------------------------------------

    @property
    def attached(self) -> bool:
        return self.settings.get("hud_mode", "attached") != "floating"

    def follow_pet(self, pet_rect: QRect, sprite_top: int | None = None, *, prefer_above: bool = False) -> None:
        """Sit just below the pet; if the pet stands on the screen edge, sit
        above ``sprite_top`` (the caller moves it above the speech bubble while
        one is showing)."""
        self._pet_rect = QRect(pet_rect)
        self._sprite_top = sprite_top
        self._prefer_above = prefer_above
        if not self.attached:
            if self._tail_dir is not None:
                self._tail_dir = None
                self._sync_tail_margins()
                self.adjustSize()
                self.update()
            return
        screen = QApplication.screenAt(pet_rect.center()) or QApplication.primaryScreen()
        area = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)
        below = pet_rect.bottom() + 2
        # Decide the side first so the size includes the tail on that side.
        place_below = not prefer_above and below + self.height() + TAIL <= area.bottom()
        tail_dir = "up" if place_below else "down"
        if tail_dir != self._tail_dir:
            self._tail_dir = tail_dir
            self._sync_tail_margins()
            self.adjustSize()
        x = pet_rect.center().x() - self.width() // 2
        if place_below:
            y = below
        else:
            top = sprite_top if sprite_top is not None else pet_rect.top()
            y = top - self.height() - 2
            would_overlap = QRect(x, y, self.width(), self.height()).intersects(pet_rect)
            if y < area.top() or would_overlap:
                side_left = pet_rect.left() - self.width() - 8
                side_right = pet_rect.right() + 8
                if side_left >= area.left() or side_right + self.width() - 1 <= area.right():
                    self._tail_dir = None
                    self._sync_tail_margins()
                    self.adjustSize()
                    x = side_left if side_left >= area.left() else side_right
                    y = max(area.top() + 4, min(pet_rect.top(), area.bottom() - self.height() + 1))
        x = max(area.left(), min(x, area.right() - self.width() + 1))
        y = max(area.top(), min(y, area.bottom() - self.height() + 1))
        if (x, y) != (self.x(), self.y()):
            self.move(x, y)
        if self.dialog:
            self.update()  # the tail tracks the pet's centre

    def restore_floating_position(self) -> None:
        x, y = self.settings.get("hud_x"), self.settings.get("hud_y")
        screen = QApplication.primaryScreen()
        area = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)
        if isinstance(x, int) and isinstance(y, int) and area.adjusted(-60, -10, 0, 0).contains(QPoint(x, y)):
            self.move(x, y)
        else:
            self.move(area.center().x() - self.width() // 2, area.bottom() - 78)

    # ----- mouse ------------------------------------------------------------

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and not self.attached and not self.settings.get("hud_locked"):
            self._drag_from = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_from is not None:
            self.move(event.globalPosition().toPoint() - self._drag_from)

    def mouseReleaseEvent(self, _event: QMouseEvent) -> None:
        if self._drag_from is not None:
            self._drag_from = None
            self.settings["hud_x"], self.settings["hud_y"] = self.x(), self.y()
            self.settings_changed.emit()

    def enterEvent(self, event) -> None:
        self.hovered = True
        self.hover_changed.emit(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.hovered = False
        self.hover_changed.emit(False)
        super().leaveEvent(event)

    def hideEvent(self, event) -> None:
        self.hovered = False
        super().hideEvent(event)

    def mouseDoubleClickEvent(self, _event: QMouseEvent) -> None:
        self._on_open_meter()

    def contextMenuEvent(self, event) -> None:
        menu = QMenu(self)

        def toggle(text: str, checked: bool, callback: Callable[[], None]) -> QAction:
            action = menu.addAction(text)
            action.setCheckable(True)
            action.setChecked(checked)
            action.triggered.connect(callback)
            return action

        toggle(tr("hud.menu.attached"), self.attached, lambda: self._set_mode("attached"))
        toggle(tr("hud.menu.floating"), not self.attached, lambda: self._set_mode("floating"))
        if self.attached:
            toggle(tr("hud.menu.hover_only"), bool(self.settings.get("hud_hover_only", False)), self._toggle_hover_only)
        menu.addSeparator()
        pinned = self.settings.get("pinned_conversation", "")
        toggle(tr("hud.menu.auto_follow"), not pinned, lambda: self._on_pin(""))
        if self._conversations:
            sub = menu.addMenu(tr("hud.menu.pin_session"))
            for cid, title in self._conversations:
                act = sub.addAction(title or cid[:8])
                act.setCheckable(True)
                act.setChecked(cid == pinned)
                act.triggered.connect(lambda _c=False, value=cid: self._on_pin(value))
        menu.addSeparator()
        style = menu.addMenu(tr("hud.menu.appearance"))
        group = QActionGroup(style)
        for key in APPEARANCES:
            act = style.addAction(tr(f"hud.appearance.{key}"))
            act.setCheckable(True)
            act.setChecked(self.settings.get("hud_appearance", "capsule") == key)
            group.addAction(act)
            act.triggered.connect(lambda _c=False, value=key: self._set_appearance(value))
        if not self.attached:
            toggle(tr("hud.menu.lock_pos"), bool(self.settings.get("hud_locked")), self._toggle_lock)
        menu.addAction(tr("hud.menu.open_meter"), self._on_open_meter)
        menu.addAction(tr("hud.menu.refresh"), self._on_refresh)
        menu.addSeparator()
        menu.addAction(tr("hud.menu.hide"), self._on_hide)
        self.menu_open = True
        try:
            menu.exec(event.globalPos())
        finally:
            self.menu_open = False
            self.hover_changed.emit(self.hovered)

    def _set_mode(self, mode: str) -> None:
        self.settings["hud_mode"] = mode
        if mode == "floating":
            if not isinstance(self.settings.get("hud_x"), int):
                self.settings["hud_x"], self.settings["hud_y"] = self.x(), self.y()
            self.restore_floating_position()
        elif self._pet_rect is not None:
            self.follow_pet(self._pet_rect)
        self.apply_appearance()
        self.settings_changed.emit()

    def _set_appearance(self, key: str) -> None:
        self.settings["hud_appearance"] = key
        self.apply_appearance()
        self.settings_changed.emit()

    def _toggle_lock(self) -> None:
        self.settings["hud_locked"] = not bool(self.settings.get("hud_locked"))
        self.apply_appearance()
        self.settings_changed.emit()

    def _toggle_hover_only(self) -> None:
        new_val = not bool(self.settings.get("hud_hover_only", False))
        self.settings["hud_hover_only"] = new_val
        if new_val:
            self.settings["hud_enabled"] = True
            self.hovered = False
        self.settings_changed.emit()
