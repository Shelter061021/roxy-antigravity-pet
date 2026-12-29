from __future__ import annotations

import time
from datetime import datetime
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QObject, QTimer, Qt

from animation.clip import PetAction
from awareness.fullscreen_detector import FullscreenDetector
from awareness.windows_activity import WindowsActivity, classify_process

if TYPE_CHECKING:
    from pet.window import PetWindow


TICK_MS = 16
SLEEP_ACTIONS = frozenset({PetAction.SLEEPING, PetAction.PERCH_SLEEP, PetAction.DOCK_SLEEP})


class PetLifecycle(QObject):
    """Schedule visual frames and desktop polling independently."""

    def __init__(self, window: PetWindow) -> None:
        super().__init__(window)
        self.window = window
        self.hidden_by_fullscreen = False
        self.user_idle_seconds: float | None = None
        self._last_frame_at = time.monotonic()
        self._activity = WindowsActivity()
        self._fullscreen = FullscreenDetector()
        self.animation_timer = QTimer(self)
        self.animation_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.animation_timer.timeout.connect(window.tick)
        self.config_timer = QTimer(self)
        self.config_timer.timeout.connect(window._background_tick)
        self.config_timer.start(1500)
        self.desktop_timer = QTimer(self)
        self.desktop_timer.timeout.connect(self.poll_desktop)
        window.installEventFilter(self)

    def eventFilter(self, watched, event) -> bool:
        if watched is self.window:
            if event.type() == QEvent.Type.Show:
                self._last_frame_at = time.monotonic()
                self.sync_frame_rate()
            elif event.type() == QEvent.Type.Hide:
                self.animation_timer.stop()
                self.window.particles.clear()
        return super().eventFilter(watched, event)

    def sync_frame_rate(self) -> None:
        w = self.window
        if not w.isVisible():
            return
        action = w.action_machine.current
        if w.interaction.active or w.physics.active or w._dock_peeking:
            interval = TICK_MS
        elif action in SLEEP_ACTIONS:
            interval = 125
        elif action == PetAction.WALKING:
            interval = 33
        elif action in {PetAction.IDLE, PetAction.PERCH}:
            interval = 33 if w.particles.active or w.bubble.until > time.monotonic() else 66
        else:
            interval = TICK_MS
        if not self.animation_timer.isActive() or self.animation_timer.interval() != interval:
            self.animation_timer.start(interval)

    def frame_delta(self, now: float) -> float:
        elapsed = now - self._last_frame_at
        self._last_frame_at = now
        return min(max(0.10, self.animation_timer.interval() / 1000), max(0.001, elapsed))

    def sync_desktop_timer(self) -> None:
        settings = self.window.config.section("awareness")
        if settings["enabled"] or settings["hide_on_fullscreen"]:
            self.desktop_timer.start(max(250, settings["poll_interval_ms"]))
        else:
            self.desktop_timer.stop()
        self.poll_desktop()

    def poll_desktop(self) -> None:
        w = self.window
        settings = w.config.section("awareness")
        self.user_idle_seconds = (
            self._activity.idle_seconds() if settings["enabled"] and settings["idle_detection"] else None
        )
        handle = self._activity.foreground_handle() if settings["enabled"] or settings["hide_on_fullscreen"] else 0
        category, private = "", False
        if settings["enabled"]:
            private_names = w.config.section("privacy")["custom_process_names"]
            process = self._activity.process_name(handle)
            category, private = classify_process(process, private_names)
            if settings["read_window_title"] and process and not private and not category:
                category = self._activity.browser_category(handle, process)
        hour = datetime.now().hour
        w.activity_director.observe_context(
            category=category,
            idle_seconds=self.user_idle_seconds or 0.0,
            private=private,
            late_night=settings["enabled"] and (hour >= 23 or hour < 6),
        )
        if not settings["hide_on_fullscreen"]:
            self._restore_from_fullscreen()
            return
        if w._drag_offset is not None or not handle:
            return
        own_handles = {
            int(widget.winId())
            for widget in (
                w,
                getattr(w, "control_panel", None),
                getattr(w, "food_panel", None),
                getattr(w, "hud_bar", None),
                getattr(w, "token_meter", None),
            )
            if widget is not None and widget.isVisible()
        }
        if handle in own_handles:
            return
        if self._fullscreen.is_fullscreen(handle):
            if w.isVisible():
                self.hidden_by_fullscreen = True
                w.control_panel.hide()
                w.food_panel.hide()
                w.hide()
                w._sync_hud_visibility()
        else:
            self._restore_from_fullscreen()

    def _restore_from_fullscreen(self) -> None:
        if self.hidden_by_fullscreen:
            self.hidden_by_fullscreen = False
            self.window.show()
            self.window.raise_()
            self.window._sync_hud_visibility()
