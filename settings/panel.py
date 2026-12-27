"""Modern Roxy Water-Mist Glass minimalist popup control panel."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)


class _WaterMistSurface(QFrame):
    """Clean modern frosted twilight-blue glass surface with crisp ice-blue hairline."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("waterMistSurface")

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.8, 0.8, -0.8, -0.8)

        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        grad.setColorAt(0.0, QColor(24, 34, 56, 240))
        grad.setColorAt(1.0, QColor(16, 23, 40, 244))

        path = QPainterPath()
        path.addRoundedRect(rect, 13.0, 13.0)
        painter.fillPath(path, grad)

        # Subtle cool water-ripple arcs in top-right corner (clean, no tacky clutter)
        painter.save()
        painter.setClipPath(path)
        cx, cy = rect.right() - 18.0, rect.top() + 18.0
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(135, 185, 255, 22), 1.0))
        painter.drawEllipse(QPointF(cx, cy), 22.0, 22.0)
        painter.drawEllipse(QPointF(cx, cy), 38.0, 38.0)
        # Subtle top frost highlight
        top_hl = QLinearGradient(rect.left(), rect.top(), rect.left(), rect.top() + 26.0)
        top_hl.setColorAt(0.0, QColor(175, 210, 255, 22))
        top_hl.setColorAt(1.0, QColor(175, 210, 255, 0))
        painter.fillRect(QRectF(rect.left(), rect.top(), rect.width(), 26.0), top_hl)
        painter.restore()

        # Single crisp cool-ice 1.2px hairline border (no gold!)
        painter.setPen(QPen(QColor(148, 186, 255, 118), 1.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)


class PetControlPanel(QWidget):
    """Minimalist, auto-dismissing Roxy Water-Mist Glass popup menu."""

    def __init__(
        self,
        *,
        on_mode: Callable[[str], None],
        on_size: Callable[[float], None],
        on_feed: Callable[[], None],
        on_say: Callable[[], None],
        on_snap: Callable[[], None],
        on_awareness: Callable[[bool], None],
        on_read_window_title: Callable[[bool], None],
        on_idle_detection: Callable[[bool], None],
        on_topmost: Callable[[bool], None],
        on_fullscreen_hide: Callable[[bool], None],
        on_passthrough: Callable[[bool], None],
        on_autostart: Callable[[bool], None],
        on_activity_level: Callable[[str], None],
        on_walk_speed: Callable[[float], None],
        on_reduced_motion: Callable[[bool], None],
        on_hover_pause: Callable[[bool], None],
        on_desktop_surfaces: Callable[[bool], None],
        on_action: Callable[[str], None],
        on_hide: Callable[[], None],
        on_privacy: Callable[[], None],
        on_quit: Callable[[], None],
        on_form: Callable[[str], None] | None = None,
        on_follow_model: Callable[[bool], None] | None = None,
        on_open_meter: Callable[[], None] | None = None,
        on_hud: Callable[[bool], None] | None = None,
        on_hud_hover_only: Callable[[bool], None] | None = None,
        on_playmates: Callable[[], None] | None = None,
        on_scene: Callable[[str], None] | None = None,
        on_follow_cursor: Callable[[bool], None] | None = None,
        on_autonomy: Callable[[bool], None] | None = None,
        on_dock: Callable[[], None] | None = None,
        on_perch: Callable[[], None] | None = None,
        on_recall_primary: Callable[[], None] | None = None,
        on_language: Callable[[str], None] | None = None,
        on_progress_bubbles: Callable[[bool], None] | None = None,
        forms: tuple[tuple[str, str], ...] = (
            ("roxy_hatless", "脱帽"),
            ("roxy_hat", "法师帽"),
            ("roxy_neko", "猫耳"),
        ),
    ) -> None:
        super().__init__(
            None,
            Qt.WindowType.Popup
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.setObjectName("petControlPanel")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedWidth(256)

        self._mode_buttons: dict[str, QToolButton] = {}
        self._size_buttons: dict[float, QToolButton] = {}
        self._form_buttons: dict[str, QToolButton] = {}
        self._activity_buttons: dict[str, QToolButton] = {}
        self._speed_buttons: dict[float, QToolButton] = {}
        self._lang_buttons: dict[str, QToolButton] = {}
        self._action_buttons: dict[str, QToolButton] = {}
        self.scene_buttons: dict[str, QToolButton] = {}
        self._mode_group = QButtonGroup(self)
        self._size_group = QButtonGroup(self)
        self._form_group = QButtonGroup(self)
        self._expanded = False
        self._pet_rect: QRect | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        self._root_layout = root

        surface = _WaterMistSurface(self)
        self._surface = surface
        root.addWidget(surface)

        layout = QVBoxLayout(surface)
        self._surface_layout = layout
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(7)

        # --- Header: Roxy avatar + Title + Status badge + Close ---
        header = QHBoxLayout()
        header.setSpacing(6)
        self._header_layout = header

        emblem = QLabel()
        logo_path = Path(__file__).resolve().parents[1] / "assets" / "logo.png"
        if logo_path.is_file():
            pix = QPixmap(str(logo_path)).scaled(
                22, 22, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
            emblem.setPixmap(pix)
        emblem.setFixedSize(22, 22)
        header.addWidget(emblem)

        title = QLabel("洛琪希")
        title.setObjectName("panelTitle")
        header.addWidget(title)
        self.title_label = title

        self.state_label = QLabel("待机")
        self.state_label.setObjectName("stateLabel")
        header.addWidget(self.state_label)
        header.addStretch(1)

        close = QToolButton()
        close.setObjectName("closeButton")
        close.setText("×")
        close.clicked.connect(self.hide)
        self._close_button = close
        header.addWidget(close)
        layout.addLayout(header)

        layout.addWidget(self._divider())

        # --- Row 1: 4 reliable quick interactions (all work anywhere on screen!) ---
        quick_row = QHBoxLayout()
        quick_row.setSpacing(5)
        dock_cb = on_dock if on_dock is not None else (lambda: on_action("EDGE_DOCK"))
        self._quick_buttons: dict[str, QToolButton] = {}
        for key, label, callback in (
            ("feed", "投喂", lambda: (self.hide(), on_feed())),
            ("pat", "摸头", lambda: (self.hide(), on_action("HEAD_PAT"))),
            ("rest", "打盹", lambda: (self.hide(), on_action("SLEEPING"))),
            ("dock", "贴边", lambda: (self.hide(), dock_cb())),
        ):
            btn = self._quick_button(label)
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            btn.clicked.connect(callback)
            self._quick_buttons[key] = btn
            quick_row.addWidget(btn)
        self.dock_button = self._quick_buttons["dock"]
        self.climb_button = QToolButton()
        self.climb_button.hide()
        self.perch_button = QToolButton()
        self.perch_button.hide()
        self.recall_button = QToolButton()
        self.recall_button.hide()
        layout.addLayout(quick_row)

        # --- Row 2: Roxy Forms ---
        short_names = {
            "roxy_hatless": "脱帽",
            "roxy_hat": "法师帽",
            "roxy_neko": "猫耳",
        }
        form_row = QHBoxLayout()
        form_row.setSpacing(5)
        self._form_label = QLabel("形态")
        self._form_label.setObjectName("inlineLabel")
        self._form_label.setFixedWidth(28)
        form_row.addWidget(self._form_label)
        for value, label in forms:
            btn = self._choice_button(short_names.get(value, label))
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            if on_form is not None:
                btn.clicked.connect(lambda _c=False, key=value: on_form(key))
            self._form_group.addButton(btn)
            self._form_buttons[value] = btn
            form_row.addWidget(btn, 1)
        layout.addLayout(form_row)

        # --- Row 3: Size ---
        size_row = QHBoxLayout()
        size_row.setSpacing(5)
        self._size_label = QLabel("大小")
        self._size_label.setObjectName("inlineLabel")
        self._size_label.setFixedWidth(28)
        size_row.addWidget(self._size_label)
        self._size_key_map = ((0.55, "小"), (0.70, "中"), (0.90, "大"))
        for value, label in self._size_key_map:
            btn = self._choice_button(label)
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            btn.clicked.connect(lambda _c=False, sz=value: on_size(sz))
            self._size_group.addButton(btn)
            self._size_buttons[value] = btn
            size_row.addWidget(btn, 1)
        layout.addLayout(size_row)

        # --- Row 4: Movement mode ---
        mode_row = QHBoxLayout()
        mode_row.setSpacing(5)
        self._mode_label = QLabel("移动")
        self._mode_label.setObjectName("inlineLabel")
        self._mode_label.setFixedWidth(28)
        mode_row.addWidget(self._mode_label)
        for value, label in (("still", "原地停驻"), ("wander", "自由漫步")):
            btn = self._choice_button(label)
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            btn.clicked.connect(lambda _c=False, key=value: on_mode(key))
            self._mode_group.addButton(btn)
            self._mode_buttons[value] = btn
            mode_row.addWidget(btn, 1)
        layout.addLayout(mode_row)

        layout.addWidget(self._divider())

        # --- Row 5: 4 essential toggles ---
        toggle_grid = QGridLayout()
        toggle_grid.setHorizontalSpacing(10)
        toggle_grid.setVerticalSpacing(4)

        self.hud_hover_only = self._toggle("悬停额度卡", on_hud_hover_only or (lambda _e: None))
        self.topmost = self._toggle("窗口置顶", on_topmost)
        self.fullscreen_hide = self._toggle("全屏隐藏", on_fullscreen_hide)
        self.passthrough = self._toggle("鼠标穿透", on_passthrough)

        toggle_grid.addWidget(self.hud_hover_only, 0, 0)
        toggle_grid.addWidget(self.topmost, 0, 1)
        toggle_grid.addWidget(self.fullscreen_hide, 1, 0)
        toggle_grid.addWidget(self.passthrough, 1, 1)
        layout.addLayout(toggle_grid)

        layout.addWidget(self._divider())

        # --- Footer ---
        footer = QHBoxLayout()
        footer.setSpacing(5)
        recall_cb = on_recall_primary if on_recall_primary is not None else on_snap
        self._meter_button = self._footer_button("额度看板", "utilityButton")
        if on_open_meter is not None:
            self._meter_button.clicked.connect(lambda: (self.hide(), on_open_meter()))
        snap_btn = self._footer_button("回角落", "utilityButton")
        snap_btn.clicked.connect(lambda: (self.hide(), recall_cb()))
        self._hide_button = self._footer_button("隐藏", "utilityButton")
        self._hide_button.clicked.connect(lambda: (self.hide(), on_hide()))
        quit_btn = self._footer_button("退出", "dangerButton")
        quit_btn.clicked.connect(lambda: (self.hide(), on_quit()))
        self._tool_buttons = {"snap": snap_btn, "quit": quit_btn}
        footer.addWidget(self._meter_button, 3)
        footer.addWidget(snap_btn, 2)
        footer.addWidget(self._hide_button, 2)
        footer.addWidget(quit_btn, 2)
        layout.addLayout(footer)

        # Hidden compatibility attributes
        self.hud = QCheckBox()
        self.follow_model = QCheckBox()
        self.autonomy = QCheckBox()
        self.awareness = QCheckBox()
        self.read_window_title = QCheckBox()
        self.idle_detection = QCheckBox()
        self.autostart = QCheckBox()
        self.reduced_motion = QCheckBox()
        self.follow_cursor = QCheckBox()
        self.hover_pause = QCheckBox()
        self.desktop_surfaces = QCheckBox()
        self.progress_bubbles = QCheckBox()
        self.more_button = QToolButton()

        # Sleek Roxy Water-Mist Glass QSS (cool silver-blue + water cyan, ZERO gold)
        self.setStyleSheet(
            "QLabel{font-family:'Segoe UI','Microsoft YaHei UI';background:transparent;border:none;}"
            "#panelTitle{color:#f0f5ff;font-size:13px;font-weight:700;}"
            "#stateLabel{padding:1px 7px;background:rgba(104,212,255,28);border:1px solid rgba(104,212,255,80);"
            "border-radius:7px;color:#8be2ff;font-size:10px;font-weight:600;}"
            "QLabel#inlineLabel{color:#8fa8d1;font-size:11px;font-weight:600;}"
            "QFrame#divider{background:rgba(148,186,255,34);min-height:1px;max-height:1px;}"
            "QToolButton#closeButton{width:20px;height:20px;background:transparent;border:none;border-radius:6px;"
            "color:#8fa8d1;font-size:15px;font-weight:700;}"
            "QToolButton#closeButton:hover{background:rgba(148,186,255,30);color:#ffffff;}"
            "QToolButton#quickButton{min-height:24px;padding:0 4px;background:rgba(42,58,92,165);"
            "border:1px solid rgba(148,186,255,52);border-radius:8px;color:#e6eefc;font-size:11px;font-weight:600;}"
            "QToolButton#quickButton:hover{background:rgba(70,104,168,210);border-color:rgba(135,205,255,160);color:#ffffff;}"
            "QToolButton#choiceButton{min-height:22px;padding:0 4px;background:rgba(32,44,72,165);"
            "border:1px solid rgba(148,186,255,40);border-radius:7px;color:#a9bee0;font-size:11px;font-weight:600;}"
            "QToolButton#choiceButton:hover{border-color:rgba(135,205,255,130);color:#eef4ff;}"
            "QToolButton#choiceButton:checked{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #4b7ce0,stop:1 #5ba8f0);"
            "border-color:rgba(180,224,255,180);color:#ffffff;}"
            "QCheckBox{min-height:22px;padding:1px 0px;color:#d6e3f8;font-size:11.5px;spacing:6px;}"
            "QCheckBox::indicator{width:24px;height:13px;border-radius:6px;"
            "background:rgba(45,60,92,200);border:1px solid rgba(148,186,255,58);}"
            "QCheckBox::indicator:checked{background:#5294eb;border-color:rgba(180,224,255,190);}"
            "QPushButton#utilityButton,QPushButton#dangerButton{min-height:23px;padding:0 5px;border-radius:7px;"
            "font-size:10.5px;font-weight:600;}"
            "QPushButton#utilityButton{background:rgba(42,58,92,165);border:1px solid rgba(148,186,255,55);color:#d7e5fb;}"
            "QPushButton#utilityButton:hover{background:rgba(70,104,168,210);border-color:rgba(155,212,255,165);color:#ffffff;}"
            "QPushButton#dangerButton{background:rgba(125,38,58,150);border:1px solid rgba(244,138,168,85);color:#ffd6e0;}"
            "QPushButton#dangerButton:hover{background:rgba(168,48,74,210);color:#ffffff;}"
        )

    @staticmethod
    def _divider() -> QFrame:
        divider = QFrame()
        divider.setObjectName("divider")
        return divider

    @staticmethod
    def _choice_button(text: str) -> QToolButton:
        button = QToolButton()
        button.setObjectName("choiceButton")
        button.setText(text)
        button.setCheckable(True)
        button.setAutoExclusive(True)
        return button

    @staticmethod
    def _quick_button(text: str) -> QToolButton:
        button = QToolButton()
        button.setObjectName("quickButton")
        button.setText(text)
        return button

    @staticmethod
    def _footer_button(text: str, object_name: str) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName(object_name)
        return button

    @staticmethod
    def _toggle(text: str, callback: Callable[[bool], None]) -> QCheckBox:
        checkbox = QCheckBox(text)
        checkbox.clicked.connect(callback)
        return checkbox

    def retranslate(self) -> None:
        pass

    def _fit_to_content(self) -> None:
        self._root_layout.invalidate()
        self._root_layout.activate()
        self.setMinimumHeight(0)
        self.resize(self.width(), self.sizeHint().height())
        if self._pet_rect is not None:
            self._move_near_pet(self._pet_rect)

    def sync(
        self,
        *,
        mode: str,
        size: float,
        awareness: bool,
        read_window_title: bool,
        idle_detection: bool,
        topmost: bool,
        fullscreen_hide: bool,
        passthrough: bool,
        autostart: bool,
        activity_level: str,
        walk_speed: float,
        reduced_motion: bool,
        hover_pause: bool,
        desktop_surfaces: bool,
        state_name: str,
        form: str | None = None,
        follow_model: bool | None = None,
        hud_enabled: bool | None = None,
        hud_hover_only: bool | None = None,
        follow_cursor: bool | None = None,
        autonomy: bool | None = None,
        language: str | None = None,
        progress_bubbles: bool | None = None,
    ) -> None:
        if form in self._form_buttons:
            self._form_buttons[form].setChecked(True)
        if hud_hover_only is not None:
            self.hud_hover_only.setChecked(hud_hover_only)
        if mode in self._mode_buttons:
            self._mode_buttons[mode].setChecked(True)
        elif "still" in self._mode_buttons:
            self._mode_buttons["still"].setChecked(True)
        closest_size = min(self._size_buttons, key=lambda value: abs(value - size))
        self._size_buttons[closest_size].setChecked(True)
        self.topmost.setChecked(topmost)
        self.fullscreen_hide.setChecked(fullscreen_hide)
        self.passthrough.setChecked(passthrough)
        if self.state_label.text() != state_name:
            self.state_label.setText(state_name)
            self._refresh_header_paint()

    def set_title(self, text: str) -> None:
        if self.title_label.text() == text:
            return
        self.title_label.setText(text)
        self._refresh_header_paint()

    def _refresh_header_paint(self) -> None:
        self.title_label.adjustSize()
        self.state_label.adjustSize()
        self._header_layout.invalidate()
        self._surface_layout.activate()
        self._surface.update()
        self.update()

    def popup_near_pet(self, pet_rect: QRect) -> None:
        self._pet_rect = QRect(pet_rect)
        self.adjustSize()
        self._move_near_pet(self._pet_rect)
        self.show()
        self.raise_()
        self.activateWindow()

    def popup_at(self, point: QPoint) -> None:
        self._pet_rect = None
        self.adjustSize()
        screen = QApplication.screenAt(point) or QApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            self.move(self._clamp(QPoint(point.x() + 12, point.y() + 12), area))
        else:
            self.move(point + QPoint(12, 12))
        self.show()
        self.raise_()
        self.activateWindow()

    def _move_near_pet(self, pet_rect: QRect) -> None:
        screen = QApplication.screenAt(pet_rect.center()) or QApplication.primaryScreen()
        if screen is None:
            self.move(pet_rect.topRight() + QPoint(12, 8))
            return
        area = screen.availableGeometry()
        gap = 10
        aligned_y = pet_rect.top() + max(0, min(20, pet_rect.height() - self.height()))
        centered_x = pet_rect.center().x() - self.width() // 2
        candidates = (
            QPoint(pet_rect.right() + gap, aligned_y),
            QPoint(pet_rect.left() - self.width() - gap, aligned_y),
            QPoint(centered_x, pet_rect.top() - self.height() - gap),
            QPoint(centered_x, pet_rect.bottom() + gap),
        )
        for candidate in candidates:
            rect = QRect(candidate, self.size())
            if area.contains(rect):
                self.move(candidate)
                return

        def overlap(candidate: QPoint) -> int:
            rect = QRect(self._clamp(candidate, area), self.size())
            intersection = rect.intersected(pet_rect)
            return intersection.width() * intersection.height()

        self.move(self._clamp(min(candidates, key=overlap), area))

    def changeEvent(self, event) -> None:
        if event.type() == QEvent.Type.ActivationChange and not self.isActiveWindow():
            self.hide()
        super().changeEvent(event)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            event.accept()
            return
        super().keyPressEvent(event)

    def _clamp(self, point: QPoint, area: QRect) -> QPoint:
        return QPoint(
            min(max(area.left(), point.x()), area.right() - self.width() + 1),
            min(max(area.top(), point.y()), area.bottom() - self.height() + 1),
        )
