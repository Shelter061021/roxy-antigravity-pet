from __future__ import annotations

import ctypes
import math
import os
import random
import subprocess
import sys
import json
import time
import uuid
from collections import deque
from pathlib import Path

from PySide6.QtCore import QPoint, QRect, QTimer, Qt
from PySide6.QtGui import QColor, QCursor, QIcon, QImage
from PySide6.QtWidgets import (
    QApplication,
    QMenu,
    QMessageBox,
    QSystemTrayIcon,
    QWidget,
)

from app.i18n import (
    get_language,
    get_language_setting,
    normalize_language_setting,
    set_language as set_global_language,
    tr,
)
from app.i18n_lines import pet_state_name, win_msg
from app.paths import AppPaths
from app.recovery import RecoveryStatus
from agy.autonomy import AgyAutonomy, AutonomyCommand, AutonomyInput
from agy.characters import FORMS, FORM_IDS, form_by_id, form_tagline, normalize_form
from agy.hud_bar import HudBar
from agy.reactions import ReactionTracker, TOOL_STATUS_NAMES, greeting_for_moment, tool_status_name
from agy.service import TelemetryService
from agy.telemetry import TelemetryCollector
from agy.token_meter import TokenMeterWindow
from awareness.fullscreen_detector import FullscreenDetector
from animation.asset_registry import BESPOKE_DOCK_ASSETS, DOCK_LEFT_ASSETS, AssetRegistry
from animation.expressions import CALM, ExpressionDirector, ExpressionInput
from animation.clip import PetAction
from animation.player import AnimationPlayer
from animation.soft_rig import SoftRigController
from animation.state_machine import ActionStateMachine, StateChange
from behavior.activity_director import (
    ActivityCommand,
    ActivityCueType,
    ActivityDirector,
    ActivityKind,
    MicroMotionDirector,
)
from dialogue.local_rules import DialogueManager, load_form_voice
from dialogue.personality import normalize_personality
from pet.interaction import FoodPanel, InteractionController, parse_food_menu
from pet.movement import MovementController
from pet.particles import ParticleSystem
from pet.physics import PhysicsBounds, ThrowPhysics
from pet.renderer import Bubble, PetRenderer
from pet.state import PetStateStore
from settings.config import ConfigManager
from settings.panel import PetControlPanel


BUBBLE_HEIGHT = 66
MARGIN = 4
BASE_SPRITE_HEIGHT = 340
SIZE_LEVELS = {"小": 0.55, "中": 0.70, "大": 0.90}
TICK_MS = 16
BASELINE_WALK_SPEED = 82.0
EDGE_SIT_TUCK_PX = 5.0
PURR_HEART_INTERVAL_S = 0.55
DOCK_PEEK_EASE_RATE = 12.5

_DOCK_DIRECTIONAL_ACTIONS = frozenset(DOCK_LEFT_ASSETS) | {PetAction.DOCK_SLEEP}
_BESPOKE_DOCK_ASSET_IDS = frozenset(BESPOKE_DOCK_ASSETS) | {"dock_sleep", "dock_sleep_right"}
_SLEEP_ACTIONS = frozenset({PetAction.SLEEPING, PetAction.PERCH_SLEEP, PetAction.DOCK_SLEEP})
_RETURN_TO_WORKING_AFTER = frozenset({
    PetAction.HAPPY,
    PetAction.CELEBRATE,
    PetAction.TALKING,
    PetAction.WAVE,
})

# Bubble name-tag colour per form (readable on the white bubble).
ACCENTS = {"roxy_hatless": "#4a73d6", "roxy_hat": "#b8860b", "roxy_neko": "#7c5ce6"}
# Agents that bring their own form when they report through the control API.

STATE_NAMES = {
    PetAction.IDLE: "待机",
    PetAction.BLINK: "眨眨眼",
    PetAction.GLANCE: "四处看看",
    PetAction.THINKING: "发呆",
    PetAction.WALKING: "散步",
    PetAction.HAPPY: "开心",
    PetAction.HEAD_PAT: "被摸摸",
    PetAction.TALKING: "说话",
    PetAction.ANGRY: "生气",
    PetAction.POKE_REACT: "被戳",
    PetAction.TAIL_REACT: "尾巴被碰",
    PetAction.EATING: "吃东西",
    PetAction.SWEEPING: "扫地",
    PetAction.SLEEPING: "睡觉",
    PetAction.DRAGGING: "抓取中",
    PetAction.FALLING: "落下",
    PetAction.LANDING: "着陆",
    PetAction.DIZZY: "眩晕",
    PetAction.WORKING: "陪你干活",
    PetAction.CELEBRATE: "庆祝",
    PetAction.TIRED: "没精神",
    PetAction.STRETCH: "伸懒腰",
    PetAction.TRANSFORM: "变身中",
    PetAction.WAVE: "打招呼",
    PetAction.PERCH: "坐在窗口上",
    PetAction.CLIMBING: "爬窗户",
    PetAction.SULK: "闹别扭中",
    PetAction.WAITING_USER: "等你确认啦",
    PetAction.JUMP_UP: "起跳",
    PetAction.PET_PURR: "享受摸头",
    PetAction.PERCH_SLEEP: "窗口打盹",
    PetAction.DOCK_SLEEP: "贴边打盹",
    PetAction.REFUSE_FOOD: "拒绝投喂",
    PetAction.GIFT_TOSS: "彩蛋·礼盒惊喜",
    PetAction.SUMMON_POP: "彩蛋·举起小猫",
    PetAction.QUOTA_GIFT: "彩蛋·举牌加油",
    PetAction.PLAY_DANCE: "彩蛋·开心摇摆",
}


class PetWindow(QWidget):
    """The transparent desktop pet window and the wiring between its modules."""

    def __init__(
        self,
        paths: AppPaths,
        config: ConfigManager,
        *,
        recovery_status: RecoveryStatus | None = None,
    ) -> None:
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if config.get("topmost", True):
            flags |= Qt.WindowType.WindowStaysOnTopHint
        super().__init__(None, flags)
        self.paths = paths
        self.config = config
        set_global_language(self._agy().get("language", "auto"))
        self.recovery_status = recovery_status or RecoveryStatus()
        self.rng = random.Random()
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle(tr("tray.tooltip", name=form_by_id(self._agy().get("form")).name))
        self.setMouseTracking(True)

        self.current_height = self._height_for_size(
            self._normalized_size(config.get("size", 0.7))
        )
        self.form_id = normalize_form(self._agy().get("form"))
        self._pending_form: str | None = None
        self.asset_registry = self._load_registry(self.form_id)
        self.action_machine = ActionStateMachine(self.asset_registry.specs)
        self.player = AnimationPlayer()
        self._resize_window()

        comfort = config.section("comfort")
        self.movement = MovementController(
            config.get("mode", "wander"),
            speed=float(comfort.get("walk_speed", 82.0)),
            rng=self.rng,
        )
        self.physics = ThrowPhysics()
        self._gentle_landing = False
        self._intentional_jump = False
        self.interaction = InteractionController()
        self.renderer = PetRenderer(BUBBLE_HEIGHT, MARGIN)
        self.renderer.set_reduced_motion(bool(comfort.get("reduced_motion", False)))
        self.renderer.set_motion_scale(float(comfort.get("motion_scale", 0.4)))
        self.soft_rig = SoftRigController(rng=self.rng)
        self.soft_rig.follow_cursor = bool(comfort.get("follow_cursor", True))
        self._rig_last_pos: tuple[float, float] | None = None
        self.particles = ParticleSystem(self.rng)
        self.particles.enabled = bool(self._agy().get("particles", True))
        self.particles.reduced_motion = bool(comfort.get("reduced_motion", False))
        self._dock_side: str | None = None
        self._dock_screen = None
        self._dock_peeking = False
        self._dock_peek_progress = 0.0
        self._dock_leave_at = 0.0
        self._sulk_until = 0.0
        self._purring = False
        self._next_purr_heart_at = 0.0
        self._panel_open_pet_pos: QPoint | None = None
        self.expressions = ExpressionDirector()
        self.bubble = Bubble()
        self._last_line = ""
        self._last_tick_at = time.monotonic()
        self._last_state_update = self._last_tick_at
        self._drag_offset: QPoint | None = None
        self._drag_last_pos: QPoint | None = None
        self._caught_throw = False
        self._pending_click_region = "body"
        self._hovered = False
        self._hovered_since = 0.0
        self._next_sleep_z_at = 0.0
        self._rub_distance = 0.0
        self._rub_last_pos: QPoint | None = None
        self._rub_last_at = 0.0
        self._rub_cooldown_until = 0.0
        self._shake_flips = 0
        self._shake_sign = 0
        self._shake_clock = 0.0
        self._last_tool_category = ""
        self._recent_pokes: deque[float] = deque(maxlen=8)
        self._recent_feedings: deque[float] = deque(maxlen=6)

        self.dialogue = DialogueManager(paths.assets_dir / "dialogue", self.rng)
        self._apply_form_voice(self.form_id)
        self.state_store = PetStateStore(paths.state_path)
        self.pet_state = self.state_store.load()
        self._first_session_today = self.pet_state.begin_session()
        activity_level = str(comfort.get("activity_level", "balanced"))
        self.activity_director = ActivityDirector(self.rng, activity_level=activity_level)
        self.micro_motion_director = MicroMotionDirector(
            self.rng,
            activity_level=activity_level,
        )

        self._hold_timer = QTimer(self)
        self._hold_timer.setSingleShot(True)
        self._hold_timer.timeout.connect(self._do_long_press_reaction)
        self._long_press_handled = False
        self.food_panel = FoodPanel(self.on_food)
        self.food_panel.set_menu(
            parse_food_menu(self._form_voice.get("food_menu")), ACCENTS.get(self.form_id, "#339ad5")
        )
        self.control_panel = PetControlPanel(
            on_mode=self.set_mode,
            on_size=self.set_size,
            on_feed=self._open_food_panel,
            on_say=self._say_daily_line,
            on_snap=self.snap_into_screen,
            on_awareness=self.set_awareness_enabled,
            on_read_window_title=lambda enabled: self._set_awareness_flag("read_window_title", enabled),
            on_idle_detection=lambda enabled: self._set_awareness_flag("idle_detection", enabled),
            on_topmost=self.set_topmost,
            on_fullscreen_hide=lambda enabled: self._set_awareness_flag("hide_on_fullscreen", enabled),
            on_passthrough=self.set_passthrough,
            on_autostart=self.set_autostart,
            on_activity_level=self.set_activity_level,
            on_walk_speed=self.set_walk_speed,
            on_reduced_motion=self.set_reduced_motion,
            on_hover_pause=self.set_hover_pause,
            on_desktop_surfaces=self.set_desktop_surfaces,
            on_action=self._preview_action,
            on_hide=self._hide_from_panel,
            on_privacy=self._show_privacy_notice,
            on_quit=self.quit_app,
            on_form=lambda form: self.set_form(form, manual=True),
            on_follow_model=self.set_follow_model,
            on_open_meter=self.open_token_meter,
            on_hud=self.set_hud_enabled,
            on_hud_hover_only=self.set_hud_hover_only,
            on_follow_cursor=self.set_follow_cursor,
            on_autonomy=self.set_autonomy,
            on_dock=self._toggle_edge_dock,
            on_recall_primary=self.recall_to_primary_screen,
            on_language=self.set_language,
            on_progress_bubbles=self.set_progress_bubbles,
            forms=tuple((form.id, form.name) for form in FORMS),
        )
        self._create_tray()
        self._create_agy()

        self._create_fullscreen_watcher()
        self._sync_animation_clip(crossfade=False)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(TICK_MS)

        self.persistence_timer = QTimer(self)
        self.persistence_timer.timeout.connect(self.save_snapshot)
        self.persistence_timer.start(30_000)

        self._restore_position()
        self.show()
        self.snap_into_screen()
        self._sync_fullscreen_timer()
        QTimer.singleShot(1_600, self._show_startup_recovery_line)
        self._sync_hud_visibility()

    # ----- window and rendering -------------------------------------------------

    @staticmethod
    def _height_for_size(multiplier: float) -> int:
        return round(BASE_SPRITE_HEIGHT * float(multiplier))

    @staticmethod
    def _normalized_size(value: object) -> float:
        try:
            candidate = float(value)
        except (TypeError, ValueError):
            return 0.70
        for multiplier in SIZE_LEVELS.values():
            if abs(candidate - multiplier) < 0.01:
                return multiplier
        return 0.70

    def _resize_window(self) -> None:
        widths = []
        for direction in ("left", "right", "up", "down"):
            # Special poses such as sleeping and being held can legitimately be
            # wider than the standing sprite.  Reserve their width up front so
            # switching action never crops arms, tail or the lower body.
            for action in PetAction:
                clip = self.asset_registry.clip_for(
                    action,
                    height=self.current_height,
                    direction=direction,
                )
                widths.extend(frame.pixmap.width() for frame in clip.frames)
        if not widths:
            raise RuntimeError("当前桌宠尺寸没有可用的精灵图。")
        horizontal_margin = int(self.current_height * 0.062) + 6
        self.setFixedSize(
            max(widths) + horizontal_margin * 2,
            self.current_height + BUBBLE_HEIGHT + MARGIN * 2 + 10,
        )

    def _restore_position(self) -> None:
        x, y = self.config.get("x"), self.config.get("y")
        if isinstance(x, int) and isinstance(y, int):
            self.move(x, y)
            return
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        geometry = screen.availableGeometry()
        self.move(
            geometry.right() - self.width() + 1 - 80,
            geometry.bottom() - self.height() + 1 - 60,
        )

    def _ceiling_at(self, x: float, y: float) -> float:
        screen = QApplication.screenAt(QPoint(round(x), round(y))) or self.screen() or QApplication.primaryScreen()
        if screen is None:
            return 0.0
        upper = QApplication.screenAt(QPoint(round(x), screen.geometry().top() - 2))
        if upper is not None and upper is not screen:
            return float(upper.availableGeometry().top())
        return float(screen.availableGeometry().top())

    def _physics_bounds(self, lookahead_seconds: float = 0.0) -> PhysicsBounds:
        if self.physics.active:
            center_x, center_y = self.physics.projected_center(
                lookahead_seconds,
                self.width(),
                self.height(),
            )
            probe = QPoint(round(center_x), round(center_y))
        else:
            probe = self.frameGeometry().center()
        screen = QApplication.screenAt(probe) or self.screen() or QApplication.primaryScreen()
        if screen is None:
            return PhysicsBounds(0.0, 0.0, float(self.width()), float(self.height()))
        geometry = screen.availableGeometry()
        work_areas = [candidate.availableGeometry() for candidate in QApplication.screens()]
        left = min((area.left() for area in work_areas), default=geometry.left())
        right = max((area.right() for area in work_areas), default=geometry.right())
        top = self._ceiling_at(float(probe.x()), float(probe.y()))
        return PhysicsBounds(
            float(left),
            float(top),
            float(right),
            float(geometry.bottom()),
            platforms=(),
        )

    def _launch_throw(
        self,
        velocity_x: float,
        velocity_y: float,
        *,
        reason: str,
        intentional_jump: bool = False,
    ) -> None:
        self.movement.rest_after_drag()
        self.physics.launch(
            self.x(),
            self.y(),
            velocity_x,
            velocity_y,
            planned_jump=intentional_jump,
        )
        self._intentional_jump = bool(intentional_jump and velocity_y < 0.0)
        action = PetAction.JUMP_UP if self._intentional_jump else PetAction.FALLING
        self._request_action(
            action,
            reason=reason,
            force=True,
            immediate=True,
        )

    def emit_particles(self, effect: str | None) -> int:
        if not effect or not hasattr(self, "particles"):
            return 0
        self.particles.enabled = bool(self._agy().get("particles", True))
        self.particles.reduced_motion = self.renderer.reduced_motion
        body_left, body_top, body_width, body_height = self._local_sprite_bounds()
        origin_x = body_left + body_width / 2.0
        origin_y = max(float(BUBBLE_HEIGHT + 12), body_top + body_height * 0.24)
        spread_w = max(84.0, body_width * 0.78)
        count = self.particles.emit(
            effect,
            origin_x=origin_x,
            origin_y=origin_y,
            spread_w=spread_w,
        )
        if count:
            self.update()
        return count

    def emit_relay_particles(self, *, from_side: int, accent: str = "#c084fc") -> int:
        if not hasattr(self, "particles"):
            return 0
        count = self.particles.emit_relay(
            from_side=from_side,
            target_x=self.width() / 2.0,
            target_y=float(BUBBLE_HEIGHT + MARGIN) + self.current_height * 0.42,
            spread_w=max(92.0, self.width() * 0.72),
            accent=accent,
        )
        if count:
            self.update()
        return count

    def paintEvent(self, _event) -> None:
        self._update_expression()
        dock_pose = (self._dock_side, self._dock_peek_progress) if self._dock_side is not None else None
        vis_x: tuple[float, float] | None = None
        clip_rect: QRect | None = None
        if self._dock_side is not None:
            area = self._screen_area_for_pet()
            if area is not None:
                vis_x = (
                    max(0.0, float(area.left() - self.x())),
                    min(float(self.width()), float(area.right() + 1 - self.x())),
                )
                local_area = QRect(
                    area.left() - self.x(),
                    area.top() - self.y(),
                    area.width(),
                    area.height(),
                )
                clip_rect = local_area.intersected(self.rect())
        self.renderer.paint(
            self,
            snapshot=self.player.snapshot(),
            bubble=self.bubble,
            particles=getattr(self, "particles", None),
            dock_pose=dock_pose,
            visible_x_range=vis_x,
            clip_rect=clip_rect,
            rig_params=self.soft_rig.params if hasattr(self, "soft_rig") else None,
            form_id=self.form_id,
        )

    _EXPRESSION_CUES = {
        PetAction.HAPPY: "happy",
        PetAction.CELEBRATE: "happy",
        PetAction.PET_PURR: "happy",
        PetAction.HIGH_FIVE: "happy",
        PetAction.PLAY_DANCE: "happy",
        PetAction.GIFT_TOSS: "happy",
        PetAction.SUMMON_POP: "happy",
        PetAction.DEPART_POOF: "happy",
        PetAction.QUOTA_GIFT: "happy",
        PetAction.WORK_DRAWING: "happy",
        PetAction.ANGRY: "pout",
        PetAction.SULK: "pout",
        PetAction.DIZZY: "worried",
    }

    def _update_expression(self) -> None:
        """Pick the idle face and hand it to the renderer (idle frame only)."""
        registry = getattr(self, "asset_registry", None)
        if not bool(self.config.section("comfort").get("expressions", True)) or registry is None:
            self.renderer.expression = None
            return
        if not registry.expression_names():
            self.renderer.expression = None
            return
        now = time.monotonic()
        telemetry = getattr(self, "telemetry", None)
        snapshot = telemetry.last_snapshot if telemetry is not None else None
        state = self.pet_state
        sulking = now < self._sulk_until or self.action_machine.current == PetAction.SULK
        self.expressions.update(
            ExpressionInput(
                now=now,
                hovered=False if sulking else self._hovered,
                running=bool(snapshot is not None and snapshot.running),
                quota_pct=getattr(snapshot, "quota_remaining_pct", None),
                mood=state.mood,
                energy=state.energy,
                annoyance=max(state.annoyance, 0.5) if sulking else state.annoyance,
                user_idle_seconds=getattr(self, "_last_user_idle", None),
            )
        )
        idle_asset = registry.resolve_asset_id(registry.specs[PetAction.IDLE].asset_id)
        layer = self.player.snapshot().current
        height = layer.frame.pixmap.height() if layer is not None and layer.asset_id == idle_asset else 238

        def face(name: str):
            return None if name == CALM else registry.expression_pixmap(name, height)

        director = self.expressions
        self.renderer.expression = (
            idle_asset,
            face(director.current),
            face(director.previous),
            director.fade(now),
        )

    def _set_direction(self, direction: str, facing: int | None = None) -> None:
        if self.movement.set_direction(direction, facing):
            self._sync_animation_clip()

    def _resolve_sleep_action(self, action: PetAction) -> PetAction:
        if action != PetAction.SLEEPING:
            return action
        if self._dock_side is not None:
            return PetAction.DOCK_SLEEP
        return action

    def _is_agy_actively_working(self) -> bool:
        if not bool(self._agy().get("autonomy", True)):
            return False
        telemetry = getattr(self, "telemetry", None)
        snap = telemetry.last_snapshot if telemetry is not None else None
        return bool(snap is not None and getattr(snap, "running", False))

    def _sync_animation_clip(
        self,
        *,
        crossfade: bool = True,
        immediate: bool = False,
    ) -> None:
        current = self.action_machine.current
        direction = self.movement.direction
        if self._dock_side is not None and current in _DOCK_DIRECTIONAL_ACTIONS:
            direction = f"dock_{self._dock_side}"
        elif current == PetAction.WORKING and self._dock_side is None:
            snap = getattr(getattr(self, "telemetry", None), "last_snapshot", None)
            tool_cat = str(getattr(snap, "latest_tool_category", "") or "").strip().lower()
            if tool_cat in {"reading", "searching", "drawing", "compacting"}:
                direction = f"tool_{tool_cat}"
        program = self.asset_registry.program_for(
            current,
            height=self.current_height,
            direction=direction,
        )
        prev_clip = self.player.clip
        prev_src = prev_clip.frames[0].source if (prev_clip is not None and prev_clip.frames) else None
        new_src = program.body.frames[0].source if program.body.frames else None
        self.player.play(program, crossfade=crossfade, immediate=immediate)
        if hasattr(self, "soft_rig") and not immediate and new_src != prev_src:
            self.soft_rig.trigger("pop")
        if self._dock_side is not None:
            target_x = self._dock_target_x(self._dock_side, peek=self._dock_peek_progress)
            if target_x != self.x():
                self.move(target_x, self.y())
        if hasattr(self, "control_panel") and self.control_panel.isVisible():
            self._refresh_control_panel()

    def _request_action(
        self,
        action: PetAction,
        *,
        now: float | None = None,
        reason: str,
        force: bool = False,
        immediate: bool = False,
    ) -> bool:
        now = time.monotonic() if now is None else now
        action = self._resolve_sleep_action(action)
        change = self.action_machine.request(action, now=now, reason=reason, force=force)
        if change is None:
            return False
        cue = self._EXPRESSION_CUES.get(action)
        if cue and hasattr(self, "expressions"):
            self.expressions.cue(cue, now)
        self._sync_animation_clip(immediate=immediate)
        return True

    def _refresh_control_panel(self) -> None:
        awareness = self.config.section("awareness")
        comfort = self.config.section("comfort")
        self.control_panel.sync(
            mode=self.movement.mode,
            size=self._normalized_size(self.config.get("size", 0.70)),
            awareness=bool(awareness.get("enabled", True)),
            read_window_title=bool(awareness.get("read_window_title", True)),
            idle_detection=bool(awareness.get("idle_detection", True)),
            topmost=bool(self.config.get("topmost", True)),
            fullscreen_hide=bool(awareness.get("hide_on_fullscreen", False)),
            passthrough=bool(self.config.get("passthrough", False)),
            autostart=bool(self.config.get("autostart", False)),
            activity_level=str(comfort.get("activity_level", "balanced")),
            walk_speed=float(comfort.get("walk_speed", 82.0)),
            reduced_motion=bool(comfort.get("reduced_motion", False)),
            hover_pause=bool(comfort.get("hover_pause", True)),
            desktop_surfaces=bool(comfort.get("desktop_surfaces", True)),
            state_name=self._display_state_name(),
            form=self.form_id,
            follow_model=bool(self._agy().get("follow_model", False)),
            hud_enabled=bool(self._agy().get("hud_enabled", True)),
            hud_hover_only=bool(self._agy().get("hud_hover_only", False)),
            follow_cursor=bool(comfort.get("follow_cursor", True)),
            autonomy=bool(self._agy().get("autonomy", True)),
            language=normalize_language_setting(self._agy().get("language", "auto")),
            progress_bubbles=bool(self._agy().get("progress_bubbles", True)),
        )

    def _display_state_name(self) -> str:
        if self._dock_side is not None:
            return pet_state_name("_dock_peek" if self._dock_peeking else "_dock_hide")
        if time.monotonic() < self._sulk_until:
            return pet_state_name("_sulk")
        telemetry = getattr(self, "telemetry", None)
        snap = telemetry.last_snapshot if telemetry is not None else None
        if snap is not None and getattr(snap, "waiting_for_user", False):
            return tool_status_name("asking")
        tool_category = getattr(snap, "latest_tool_category", "") if snap is not None else ""
        if (
            self.action_machine.current == PetAction.WORKING
            and tool_category in TOOL_STATUS_NAMES
        ):
            return tool_status_name(tool_category)
        if self.action_machine.current != PetAction.IDLE:
            return pet_state_name(self.action_machine.current.name)
        cond = self.pet_state.visible_condition()
        return pet_state_name(f"_cond_{cond}")

    def _open_food_panel(self) -> None:
        self._interrupt_activity()
        if self._dock_side is not None:
            self.undock_from_edge(fall_if_airborne=False)
        self.food_panel.popup_at(
            self.x() + self.width() / 2,
            self.y() + BUBBLE_HEIGHT,
        )

    def _say_daily_line(self) -> None:
        self.say(self.dialogue.pick_daily(personality=self._personality()))

    def _preview_action(self, raw_action: str) -> None:
        if raw_action == "EDGE_DOCK":
            self._toggle_edge_dock()
            return
        try:
            action = PetAction.coerce(raw_action)
        except ValueError:
            return
        if action == PetAction.HEAD_PAT:
            self._perform_headpat(time.monotonic(), source="menu")
            return
        self._interrupt_activity()
        if self._dock_side is not None and action != PetAction.DOCK_SLEEP:
            self.undock_from_edge(fall_if_airborne=False)
        if action in _SLEEP_ACTIONS:
            self.movement.rest_after_drag()
        self._intentional_jump = False
        self.physics.cancel()
        self._request_action(action, reason="panel_preview", force=True, immediate=True)

    def _hide_from_panel(self) -> None:
        self.control_panel.hide()
        self.hide()

    # ----- main animation loop --------------------------------------------------

    def tick(self) -> None:
        now = time.monotonic()
        if self._drag_offset is not None:
            if getattr(self, "_drag_pending_pos", None) is not None:
                self.move(self._drag_pending_pos)
                self._drag_pending_pos = None
            self._last_tick_at = now
            return
        delta_seconds = min(0.10, max(0.001, now - self._last_tick_at))
        self._last_tick_at = now
        frame_rate_scale = 1.0
        if self.action_machine.current == PetAction.WALKING:
            actual_speed = (
                self.movement.current_speed
                if self.movement.current_speed > 1.0
                else self.movement.speed
            )
            frame_rate_scale = max(0.55, min(1.8, actual_speed / BASELINE_WALK_SPEED))
        self.player.tick(delta_seconds, frame_rate_scale=frame_rate_scale)
        self.particles.update(delta_seconds)
        self.renderer.tick_visuals(delta_seconds)
        self._tick_soft_rig(delta_seconds)
        if (
            self.action_machine.current in _SLEEP_ACTIONS
            and not self.renderer.reduced_motion
            and now >= self._next_sleep_z_at
        ):
            self.emit_particles("sleep_z")
            self._next_sleep_z_at = now + 1.45
        change = self.action_machine.update(
            now=now,
            hold_duration=self.player.in_exit_transition,
        )
        if change is not None:
            if (
                change.current == PetAction.IDLE
                and change.previous in _RETURN_TO_WORKING_AFTER
                and self._is_agy_actively_working()
                and now >= self._sulk_until
            ):
                working_change = self.action_machine.request(
                    PetAction.WORKING,
                    now=now,
                    reason="resume_working",
                    force=True,
                )
                if working_change is not None:
                    change = StateChange(
                        change.previous,
                        working_change.current,
                        working_change.reason,
                    )
            self._sync_animation_clip()
        if (
            self._purring
            and self.interaction.active
            and not self.interaction.dragging
            and self.action_machine.current == PetAction.PET_PURR
            and now >= self._next_purr_heart_at
        ):
            self.emit_particles("hearts")
            self._next_purr_heart_at = now + PURR_HEART_INTERVAL_S
        sulking = now < self._sulk_until
        if sulking:
            if self.activity_director.active:
                self.activity_director.interrupt(
                    now=now,
                    delay_seconds=max(1.0, self._sulk_until - now),
                )
            if (
                self._dock_side is None
                and not self.physics.active
                and not self.interaction.active
                and self.action_machine.current == PetAction.IDLE
            ):
                self._request_action(PetAction.SULK, now=now, reason="sulk_hold", force=True)
        elif (
            self.action_machine.current == PetAction.SULK
            and not self.activity_director.active
        ):
            self._request_action(PetAction.IDLE, now=now, reason="sulk_expired", force=True)
        if self._dock_side is not None and not self.interaction.active:
            self._tick_edge_dock(now, delta_seconds=delta_seconds)
        walking = False
        movable_actions = {PetAction.IDLE, PetAction.THINKING, PetAction.WALKING}
        cue = self.activity_director.current_cue
        activity_allows_movement = (
            not self.activity_director.active
            or (cue is not None and cue.kind == ActivityCueType.WALK)
        )
        hover_paused = self._hovered and bool(
            self.config.section("comfort").get("hover_pause", True)
        )
        if self.physics.active:
            self._tick_throw(delta_seconds, now)
        elif (
            not self.interaction.active
            and self._dock_side is None
            and not sulking
            and not self._purring
            and not hover_paused
            and activity_allows_movement
            and self.action_machine.current in movable_actions
        ):
            walking = self.movement.update(
                self,
                now=now,
                delta_seconds=delta_seconds,
                set_direction=self._set_direction,
                energy=self.pet_state.energy,
                horizontal_bounds=None,
            )
        if walking:
            self._request_action(PetAction.WALKING, now=now, reason="movement")
        elif not self.interaction.dragging and self.action_machine.current == PetAction.WALKING:
            self._request_action(PetAction.IDLE, now=now, reason="movement_stop", force=True)
        self._tick_activity(now)
        self._tick_micro_motion(now)
        if self._pending_form and not self.physics.active and not self.interaction.active:
            pending, self._pending_form = self._pending_form, None
            self.set_form(pending, announce=False)
        self._follow_hud()
        self._maybe_auto_hide_control_panel()
        if now >= getattr(self, "_next_config_poll", 0.0):
            self._next_config_poll = now + 1.5
            self._sync_external_config()
        self._tick_autonomy(now)
        self._tick_easter_egg(now)
        if now - self._last_state_update >= 5.0:
            self.pet_state.advance(
                now - self._last_state_update,
                activity=self.action_machine.current.value.lower(),
            )
            self._last_state_update = now
        self.update()

    def _tick_throw(self, delta_seconds: float, now: float) -> None:
        step = self.physics.step(
            delta_seconds,
            width=self.width(),
            height=self.height(),
            bounds=self._physics_bounds(delta_seconds),
        )
        self.move(round(step.x), round(step.y))
        if step.wall_bounce_speed >= 320.0:
            self.emit_particles("dust")
            if hasattr(self, "soft_rig"):
                self.soft_rig.trigger("squish")
            if step.wall_bounce_speed >= 520.0:
                self.emit_particles("sweat")
        if not step.settled:
            if (
                self._intentional_jump
                and step.velocity_y >= 0.0
                and self.action_machine.current == PetAction.JUMP_UP
            ):
                self._intentional_jump = False
                self._request_action(
                    PetAction.FALLING,
                    now=now,
                    reason="jump_apex",
                    force=True,
                    immediate=True,
                )
            return

        self._intentional_jump = False
        self._settle_landing(step.landed_surface_id, hard=step.hard_landing, now=now)

    def _settle_landing(self, surface_id: str | None, *, hard: bool, now: float, quiet: bool = False) -> None:
        """Feet down after a throw."""
        self.movement.rest_after_drag(now)
        self._set_direction("down")
        hard = hard and not self._gentle_landing
        self._gentle_landing = False
        if self._request_action(
            PetAction.LANDING,
            now=now,
            reason="hard_landing" if hard else "landing",
            force=True,
            immediate=True,
        ) and hard:
            self.action_machine.queue_after_current(PetAction.DIZZY)
        if hasattr(self, "soft_rig"):
            self.soft_rig.trigger("squish")
        if quiet:
            return
        if hard:
            self._schedule_routine_line("hard_landing", delay_ms=2_200)
        else:
            self._schedule_routine_line("soft_landing", delay_ms=1_000)

    def _tick_activity(self, now: float) -> None:
        hover_paused = self._hovered and bool(
            self.config.section("comfort").get("hover_pause", True)
        )
        command = self.activity_director.update(
            now=now,
            state=self.pet_state,
            can_start=(
                self.action_machine.current == PetAction.IDLE
                and self._dock_side is None
                and now >= self._sulk_until
                and not self._purring
                and not self.interaction.active
                and not self.movement.is_walking
                and not self.control_panel.isVisible()
                and not self.food_panel.isVisible()
                and not hover_paused
            ),
            is_walking=self.movement.is_walking,
            allow_movement=self.movement.mode == "wander",
        )
        if command is not None:
            self._execute_activity_command(command, now)

    def _tick_micro_motion(self, now: float) -> None:
        comfort = self.config.section("comfort")
        hover_paused = self._hovered and bool(comfort.get("hover_pause", True))
        action = self.micro_motion_director.update(
            now=now,
            state=self.pet_state,
            can_start=(
                self.action_machine.current == PetAction.IDLE
                and self._dock_side is None
                and now >= self._sulk_until
                and not self._purring
                and not self.activity_director.active
                and not self.interaction.active
                and not self.movement.is_walking
                and not self.physics.active
                and not self.control_panel.isVisible()
                and not self.food_panel.isVisible()
                and not hover_paused
            ),
            reduced_motion=bool(comfort.get("reduced_motion", False)),
        )
        if action is not None:
            self._request_action(action, now=now, reason="idle_micro_motion")

    def _execute_activity_command(self, command: ActivityCommand, now: float) -> None:
        reason = f"activity_{command.activity.value}"
        if command.cue_type == ActivityCueType.COMPLETE:
            self.pet_state.finish_activity(command.activity.value)
            if (
                command.activity == ActivityKind.WITHDRAW
                and now >= self._sulk_until
                and self.action_machine.current == PetAction.SULK
            ):
                self._request_action(PetAction.IDLE, now=now, reason="withdraw_complete", force=True)
            return
        if command.cue_type == ActivityCueType.WALK:
            started = self.movement.request_short_wander(
                self,
                body_widths=command.distance_body_widths,
                now=now,
                away_from_cursor=command.away_from_cursor,
                horizontal_bounds=None,
            )
            if not started:
                self.activity_director.skip_walk(now=now)
            return
        if command.cue_type == ActivityCueType.SPEAK:
            personality = self._personality()
            condition = self.pet_state.visible_condition()
            line = None
            if condition != "steady" and self.rng.random() < 0.72:
                line = self.dialogue.pick_state(condition, personality=personality)
            if line is None:
                line = (
                    self.dialogue.pick_inner_voice(personality=personality)
                    if command.inner
                    else self.dialogue.pick_daily(personality=personality)
                )
            self.say(line, inner=command.inner, from_activity=True)
            return
        if command.action is None:
            self.activity_director.interrupt(now=now)
            return
        requested_action = (
            PetAction.SULK
            if command.activity == ActivityKind.WITHDRAW and command.action == PetAction.THINKING
            else command.action
        )
        effective_action = self._resolve_sleep_action(requested_action)
        changed = self._request_action(requested_action, now=now, reason=reason)
        if not changed and self.action_machine.current != effective_action:
            self.activity_director.interrupt(now=now)

    def _interrupt_activity(self, *, delay_seconds: float | None = None) -> None:
        now = time.monotonic()
        interrupted = self.activity_director.interrupt(
            now=now,
            delay_seconds=delay_seconds,
        )
        self.micro_motion_director.defer(now, minimum_seconds=3.0)
        self.movement.cancel_target()
        if interrupted is not None and self.action_machine.current in _SLEEP_ACTIONS:
            self._request_action(PetAction.IDLE, reason="activity_interrupted", force=True)

    def say(
        self,
        text: str | None,
        *,
        inner: bool = False,
        from_activity: bool = False,
        preserve_action: bool = False,
    ) -> bool:
        if not from_activity:
            self._interrupt_activity()
        if not text or text == self._last_line:
            return False
        self._last_line = text
        if not preserve_action:
            action = PetAction.THINKING if inner else PetAction.TALKING
            self._request_action(action, reason="inner_voice" if inner else "speech")
        now = time.monotonic()
        display_seconds = min(5.4, max(2.9, 1.9 + len(text) * 0.18))
        self.bubble = Bubble(
            text=f"（{text}）" if inner else text,
            until=now + display_seconds,
            appeared_at=now,
            inner=inner,
            state_name=STATE_NAMES.get(self.action_machine.current, ""),
            is_ai=(not inner and text.lstrip().startswith("✦")),
        )
        if hasattr(self, "soft_rig"):
            self.soft_rig.trigger("nod")
        self.update()
        return True

    def _schedule_routine_line(self, situation: str, *, delay_ms: int) -> None:
        def speak() -> None:
            line = self.dialogue.pick_routine(
                situation,
                personality=self._personality(),
            )
            self.say(line)

        QTimer.singleShot(max(0, int(delay_ms)), speak)

    def _show_startup_recovery_line(self) -> None:
        if self.recovery_status.safe_mode:
            situation = "safe_mode"
        elif self.recovery_status.unclean_exit:
            situation = "recovered"
        elif self._first_session_today:
            kind, greeting, particle = greeting_for_moment()
            if kind.startswith("fest_") or kind == "late_night":
                if particle:
                    self.emit_particles(particle)
                self.say(greeting)
                return
            if particle:
                self.emit_particles(particle)
            self.say(greeting)
            return
        else:
            line = self.dialogue.pick_relationship(
                self.pet_state.affinity,
                personality=self._personality(),
            )
            self.say(line)
            return
        self.say(self.dialogue.pick_routine(situation, personality=self._personality()))

    def save_snapshot(self) -> None:
        """Atomically persist the small recoverable state during long sessions."""
        if self._drag_offset is not None:
            return
        self._sync_external_config()
        self.config.set("x", self.x(), save=False)
        self.config.set("y", self.y(), save=False)
        self.config.save()
        self.state_store.save(self.pet_state)

    # ----- user interaction -----------------------------------------------------

    def _visible_alpha_bbox(self, pixmap) -> tuple[int, int, int, int]:
        """Tight non-transparent pixel bbox (x, y, w, h) inside pixmap, cached by cacheKey."""
        cache = getattr(self, "_alpha_bbox_cache", None)
        if cache is None:
            cache = {}
            self._alpha_bbox_cache = cache
        key = pixmap.cacheKey()
        hit = cache.get(key)
        if hit is not None:
            return hit
        w, h = pixmap.width(), pixmap.height()
        if w <= 0 or h <= 0:
            return (0, 0, w, h)
        # Fast alpha scan via mask (Qt C++ native speed, <0.2ms, cached once per frame)
        img = pixmap.toImage()
        mask_img = img.convertToFormat(img.Format.Format_Alpha8)
        stride = mask_img.bytesPerLine()
        buf = mask_img.constBits().tobytes()
        top = h
        bottom = -1
        left = w
        right = -1
        for y in range(h):
            row_start = y * stride
            row = buf[row_start : row_start + w]
            if any(b > 24 for b in row):
                if y < top:
                    top = y
                bottom = y
                for x, b in enumerate(row):
                    if b > 24:
                        if x < left:
                            left = x
                        break
                for x in range(w - 1, -1, -1):
                    if row[x] > 24:
                        if x > right:
                            right = x
                        break
        if bottom < top or right < left:
            result = (0, 0, w, h)
        else:
            result = (left, top, right - left + 1, bottom - top + 1)
        cache[key] = result
        return result

    def _local_sprite_bounds(self) -> tuple[float, float, float, float]:
        """Actual tight visible sprite rect (left, top, width, height) in widget-local coords."""
        snap = self.player.snapshot()
        layer = snap.current
        slot_bottom = float(self.height() - MARGIN - 7)
        if layer is None or layer.frame.pixmap.isNull():
            body_w = float(self.current_height) * 0.6
            body_h = float(self.current_height)
            return (self.width() - body_w) / 2.0, slot_bottom - body_h, body_w, body_h
        pixmap = layer.frame.pixmap
        body_w = float(pixmap.width())
        body_h = float(pixmap.height())
        anchor_pos = self.renderer._render_anchor(self, layer)
        body_left = anchor_pos.x() - body_w * layer.anchor.x
        body_top = anchor_pos.y() - body_h * layer.anchor.y
        if self._dock_side is not None and layer.asset_id in _BESPOKE_DOCK_ASSET_IDS:
            body_top -= 18.0
        vx, vy, vw, vh = self._visible_alpha_bbox(pixmap)
        return body_left + float(vx), body_top + float(vy), float(vw), float(vh)

    def _maybe_auto_hide_control_panel(self) -> None:
        if not hasattr(self, "control_panel") or not self.control_panel.isVisible():
            self._panel_open_pet_pos = None
            return
        anchor = self._panel_open_pet_pos
        if anchor is None:
            self._panel_open_pet_pos = QPoint(self.x(), self.y())
            return
        dx = self.x() - anchor.x()
        dy = self.y() - anchor.y()
        if dx * dx + dy * dy > 24 * 24:
            self.control_panel.hide()
            self._panel_open_pet_pos = None

    def moveEvent(self, event) -> None:
        if hasattr(self, "control_panel") and self.control_panel.isVisible():
            if self._panel_open_pet_pos is None:
                self._panel_open_pet_pos = QPoint(event.oldPos())
            self._maybe_auto_hide_control_panel()
        super().moveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self._interrupt_activity()
        position = event.globalPosition().toPoint()
        self._caught_throw = self.physics.active
        if self._caught_throw:
            self._intentional_jump = False
            self.physics.cancel()
            self.movement.cancel_target()
            self._request_action(
                PetAction.DRAGGING,
                reason="midair_catch",
                force=True,
                immediate=True,
            )
        self._drag_last_pos = position
        self._drag_offset = None
        self._drag_last_move_at = 0.0
        self._drag_pending_pos = None
        self._long_press_handled = False
        self._purring = False
        self._shake_flips = 0
        self._shake_sign = 0
        self._shake_clock = 0.0
        body_left, body_top, body_width, body_height = self._local_sprite_bounds()
        self.interaction.press(
            position,
            event.position().x(),
            event.position().y(),
            body_left,
            body_top,
            body_width,
            body_height,
        )
        if self.interaction.body_region in {"head", "face"}:
            self._hold_timer.start(620)

    def _perform_headpat(
        self,
        now: float,
        *,
        source: str = "click",
        long_press: bool = False,
        only_if_silent: bool = False,
    ) -> None:
        """Posture-aware headpat: adapts to EVERY pose without jarring posture jumps."""
        current = self.action_machine.current
        if self.physics.active or current in {
            PetAction.DRAGGING,
            PetAction.FALLING,
            PetAction.DIZZY,
        }:
            return

        form_id = self.form_id
        is_neko = form_id == "roxy_neko"
        is_sulking = now < self._sulk_until or current == PetAction.SULK
        was_angry = current == PetAction.ANGRY and not is_sulking

        self.pet_state.pet_head()
        self.pet_state.annoyance = max(0.0, self.pet_state.annoyance - 0.12)
        if hasattr(self, "expressions"):
            self.expressions.cue("happy", now)
        self.emit_particles("hearts")

        # Gentle organic reaction layered on top of whatever pose Roxy is currently in
        if hasattr(self, "soft_rig"):
            self.soft_rig.trigger("squish")
            if is_neko:
                self.soft_rig.trigger("tail_swish")
                self.soft_rig.trigger("ear_flick_r")
            else:
                self.soft_rig.trigger("nod")

        # 1. Sulking -> needs random 3-4 gentle headpats to coax & forgive!
        if is_sulking:
            needed = getattr(self, "_sulk_pats_needed", 0)
            if needed < 3:
                needed = self.rng.randint(3, 4)
                self._sulk_pats_needed = needed
                self._sulk_pats_done = 0
            step = 2 if long_press else 1
            done = getattr(self, "_sulk_pats_done", 0) + step
            self._sulk_pats_done = done
            remaining = needed - done
            if remaining > 0:
                # Keep sulking gently while softening her mood; extend sulk window slightly so she doesn't time out mid-coax.
                self._sulk_until = max(self._sulk_until, now + 15.0)
                if current != PetAction.SULK:
                    self._request_action(PetAction.SULK, now=now, reason="sulk_coaxing", force=True)
                if long_press:
                    self._purring = True
                    self._purr_keep_pose = True
                    self._next_purr_heart_at = now + PURR_HEART_INTERVAL_S
                if remaining == 1:
                    coax_line = self.rng.choice(
                        (
                            "呼噜…尾巴才没有偷偷摇呢…再顺最后一下毛就原谅你喵…",
                            "唔喵…好像没那么生气了…再摸一下下就好…",
                        )
                        if is_neko
                        else (
                            "唔…好像、好像没那么生气了…再摸最后一下就原谅你啦…",
                            "哼…看在你这么认真哄我的份上，再摸一下就和好吧…",
                        )
                    )
                else:
                    coax_line = self.rng.choice(
                        (
                            "呜喵…别以为只摸这一下猫耳就能糊弄过去哦…",
                            "哼喵…飞机耳还没收起来呢，再多哄哄我嘛…",
                        )
                        if is_neko
                        else (
                            "哼…只摸这一下才不会轻易原谅你呢…",
                            "唔…还在生闷气呢，要再多温柔摸摸头才行…",
                        )
                    )
                self.say(coax_line, preserve_action=True)
                return

            # Enough pats (3 or 4) reached -> finally forgiven!
            self._sulk_until = 0.0
            self._sulk_pats_done = 0
            self._sulk_pats_needed = 0
            self._recent_pokes.clear()
            self.pet_state.annoyance = max(0.0, self.pet_state.annoyance - 0.25)
            target = PetAction.PET_PURR if long_press else PetAction.HAPPY
            self._request_action(target, now=now, reason=f"sulk_forgiven_{source}", force=True, immediate=True)
            if long_press:
                self._purring = True
                self._purr_keep_pose = False
                self._next_purr_heart_at = now + PURR_HEART_INTERVAL_S
            msg_key = "forgive_gentle" if long_press else ("forgive_pat_1" if source == "rub" else "forgive_pat_2")
            self.say(win_msg(msg_key), preserve_action=True)
            return

        if was_angry:
            self._recent_pokes.clear()
            target = PetAction.PET_PURR if long_press else PetAction.HAPPY
            self._request_action(target, now=now, reason=f"angry_calmed_{source}", force=True, immediate=True)
            self.say(win_msg("forgive_pat_2"), preserve_action=True)
            return

        # 2. Posture-preserving states: keep her exact pose & never jolt her upright!
        stay_line: str | None = None
        keep_pose = False

        if self._dock_side is not None:
            keep_pose = True
            stay_line = self.rng.choice(
                (
                    "喵呜！藏在屏边只露一只猫耳也被你摸到了~",
                    "贴在屏幕边偷偷看你都被摸头啦…呼噜呼噜~",
                )
                if is_neko
                else (
                    "贴在屏幕边偷偷看你都被摸头啦…嘿嘿~",
                    "呜哇，在边缘偷看被发现了还被顺毛了…",
                )
            )
        elif current in {PetAction.SLEEPING, PetAction.PERCH_SLEEP, PetAction.DOCK_SLEEP}:
            keep_pose = True
            stay_line = self.rng.choice(
                (
                    "呼噜…睡着被摸猫耳好舒服喵…Zzz",
                    "唔喵…再睡五分钟…尾巴摇摇…Zzz",
                )
                if is_neko
                else (
                    "唔嗯…在梦里也被温柔摸头了…Zzz",
                    "呼呼…好暖和，让我再小眯一会儿…Zzz",
                )
            )
        elif current in {
            PetAction.WORKING,
            PetAction.WORK_READING,
            PetAction.WORK_SEARCHING,
            PetAction.WORK_DRAWING,
            PetAction.WORK_COMPACTING,
            PetAction.THINKING,
        }:
            keep_pose = True
            stay_line = self.rng.choice(
                (
                    "喵呜…别趁我读魔导书时摸猫耳啦，会害羞分心的~",
                    "呼噜…一边陪你干活一边被顺毛，效率翻倍喵！",
                )
                if is_neko
                else (
                    "唔哇，正在认真翻魔导书呢…谢谢你摸头加油！",
                    "被摸头充能完毕！继续专心陪你写代码~",
                )
            )
        elif current == PetAction.EATING:
            keep_pose = True
            stay_line = (
                "嚼嚼…一边啃鲷鱼烧一边被摸耳朵，猫生圆满喵♪"
                if is_neko
                else "嚼嚼…一边吃点心一边被摸头，双倍幸福♪"
            )
        elif current in {
            PetAction.PERCH,
            PetAction.TIRED,
            PetAction.GIFT_TOSS,
            PetAction.SUMMON_POP,
            PetAction.QUOTA_GIFT,
        }:
            keep_pose = True

        if keep_pose:
            if long_press:
                self._purring = True
                self._purr_keep_pose = True
                self._next_purr_heart_at = now + PURR_HEART_INTERVAL_S
            if not (only_if_silent and self.bubble.visible):
                line = stay_line or (
                    self.dialogue.pick_interaction("head_hold" if long_press else "head_pat", personality=self._personality())
                    or self.dialogue.pick_interaction("head", personality=self._personality())
                )
                if line:
                    self.say(line, preserve_action=True)
            return

        # 3. Normal idle / walking -> seamless same-posture headpat (lying->lying for Neko, stand->stand for Hat/Hatless)
        if long_press:
            self._purring = True
            self._purr_keep_pose = False
            self._next_purr_heart_at = now + PURR_HEART_INTERVAL_S
            self._request_action(PetAction.PET_PURR, now=now, reason=f"long_head_purr_{source}", force=True)
        elif source == "rub":
            self._request_action(PetAction.PET_PURR, now=now, reason="head_rub", force=True, immediate=True)
        else:
            self._request_action(PetAction.HEAD_PAT, now=now, reason=f"head_pat_{source}", force=True)

        if not (only_if_silent and self.bubble.visible):
            key = "head_hold" if long_press else ("head_pat" if source in {"rub", "menu"} else "head")
            line = self.dialogue.pick_interaction(key, personality=self._personality()) or self.dialogue.pick_interaction(
                "head", personality=self._personality()
            )
            if line:
                self.say(line, preserve_action=True)

    def _on_head_rub(self, now: float) -> None:
        """Gentle mouse back-and-forth rub over the head triggers posture-aware purring."""
        if (
            self.physics.active
            or self.action_machine.current in {PetAction.DRAGGING, PetAction.FALLING, PetAction.DIZZY}
        ):
            return
        self._rub_cooldown_until = now + 2.2
        self._perform_headpat(now, source="rub", long_press=False, only_if_silent=True)

    def mouseMoveEvent(self, event) -> None:
        position = event.globalPosition().toPoint()
        if not event.buttons() & Qt.MouseButton.LeftButton:
            # Mouse-rub petting over head/face without needing to hold click.
            body_left, body_top, body_width, body_height = self._local_sprite_bounds()
            lx, ly = float(event.position().x()), float(event.position().y())
            in_head = (
                body_left <= lx <= body_left + body_width
                and body_top <= ly <= body_top + body_height * 0.46
            )
            now = time.monotonic()
            if in_head and not self.interaction.active:
                if self._rub_last_pos is None or now - self._rub_last_at > 0.45:
                    self._rub_distance = 0.0
                else:
                    dx = float(position.x() - self._rub_last_pos.x())
                    dy = float(position.y() - self._rub_last_pos.y())
                    self._rub_distance += math.hypot(dx, dy)
                self._rub_last_pos = position
                self._rub_last_at = now
                if self._rub_distance >= 220.0 and now >= self._rub_cooldown_until:
                    self._rub_distance = 0.0
                    self._on_head_rub(now)
            else:
                self._rub_distance = 0.0
                self._rub_last_pos = None
            return
        if not self.interaction.move(position):
            return
        if self._drag_offset is None:
            self._hold_timer.stop()
            self._purring = False
            self._intentional_jump = False
            self._dock_side = None
            self._dock_screen = None
            self._dock_peeking = False
            self._dock_peek_progress = 0.0
            if self.control_panel.isVisible():
                self.control_panel.hide()
                self._panel_open_pet_pos = None
            if self.food_panel.isVisible():
                self.food_panel.hide()
            if hasattr(self, "hud_bar") and self.hud_bar.isVisible():
                self.hud_bar.hide()
            self._drag_offset = position - QPoint(self.x(), self.y())
            self._drag_last_move_at = 0.0
            self._drag_pending_pos = None
            self.physics.cancel()
            self._request_action(
                PetAction.DRAGGING,
                reason="drag_start",
                force=True,
                immediate=True,
            )
            self.update()
        now = time.monotonic()
        target_pos = position - self._drag_offset
        if target_pos.x() != self.x() or target_pos.y() != self.y():
            self.move(target_pos)
        self._drag_last_move_at = now
        self._drag_pending_pos = None
        if self._drag_last_pos is not None:
            delta = position - self._drag_last_pos
            if abs(delta.x()) >= 14:
                sign = -1 if delta.x() < 0 else 1
                if now - self._shake_clock > 0.55:
                    self._shake_flips = 0
                if self._shake_sign and sign != self._shake_sign:
                    self._shake_flips += 1
                    self._shake_clock = now
                elif not self._shake_sign:
                    self._shake_clock = now
                self._shake_sign = sign
        self._drag_last_pos = position

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if getattr(self, "_drag_pending_pos", None) is not None and self._drag_offset is not None:
            self.move(self._drag_pending_pos)
        self._drag_pending_pos = None
        outcome = self.interaction.release(event.globalPosition().toPoint())
        self._hold_timer.stop()
        was_purring = self._purring
        self._purring = False
        caught_throw = self._caught_throw
        self._caught_throw = False
        self._drag_offset = None
        self._drag_last_pos = None
        if outcome is None:
            return
        if outcome.kind == "drag":
            shaken = self._shake_flips >= 4
            self._shake_flips = 0
            self._shake_sign = 0
            self.pet_state.drag()
            throw_speed = (
                outcome.velocity_x * outcome.velocity_x + outcome.velocity_y * outcome.velocity_y
            ) ** 0.5
            if shaken:
                self._launch_throw(outcome.velocity_x * 0.25, outcome.velocity_y * 0.25, reason="shaken_release")
                self._request_action(PetAction.DIZZY, reason="shaken_dizzy", force=True, immediate=True)
                self.emit_particles("sweat")
                self.say(win_msg("dizzy_shake"), preserve_action=True)
                return
            if bool(self._agy().get("edge_dock", True)):
                edge = self._near_screen_edge(threshold=12)
                if edge is not None and throw_speed < 650.0:
                    self.dock_to_edge(edge)
                    return
                wide_edge = self._near_screen_edge(threshold=36)
                moving_toward_edge = (
                    (wide_edge == "left" and outcome.velocity_x < 0.0)
                    or (wide_edge == "right" and outcome.velocity_x > 0.0)
                )
                if wide_edge is not None and moving_toward_edge and throw_speed <= 1400.0:
                    self.dock_to_edge(wide_edge)
                    return
            # Gentle drop: stay right where the user placed Roxy anywhere on screen!
            # Only a deliberate fast flick (>= 620 px/s) launches throw/gravity physics.
            if throw_speed < 620.0:
                screen = self._screen_for_pet() or QApplication.primaryScreen()
                if screen is not None:
                    area = screen.availableGeometry()
                    clamped_x = max(area.left(), min(self.x(), area.right() - self.width() + 1))
                    clamped_y = max(area.top(), min(self.y(), area.bottom() - self.height() + 1))
                    if (clamped_x, clamped_y) != (self.x(), self.y()):
                        self.move(clamped_x, clamped_y)
                self.movement.rest_after_drag()
                self.config.set("x", self.x(), save=False)
                self.config.set("y", self.y(), save=True)
                self._request_action(
                    PetAction.IDLE,
                    reason="gentle_place",
                    force=True,
                    immediate=True,
                )
                self._hud_anchor = None
                self._follow_hud()
                self.update()
                return
            self._launch_throw(
                outcome.velocity_x,
                outcome.velocity_y,
                reason="fast_release" if throw_speed >= 900.0 else "drag_release",
            )
            drag_key = "drag_fast" if throw_speed >= 900.0 else "drag_gentle"
            self.say(
                self.dialogue.pick_interaction(drag_key, personality=self._personality())
                or self.dialogue.pick_interaction("drag", personality=self._personality()),
                preserve_action=True,
            )
            return
        if caught_throw:
            self.pet_state.drag()
            self._launch_throw(0.0, 0.0, reason="caught_release")
            return
        if was_purring:
            self._long_press_handled = False
            keep_pose = getattr(self, "_purr_keep_pose", False)
            self._purr_keep_pose = False
            now = time.monotonic()
            if hasattr(self, "expressions"):
                self.expressions.cue("happy", now)
            if not keep_pose and self.action_machine.current == PetAction.PET_PURR:
                self._request_action(PetAction.IDLE, now=now, reason="pet_purr_release", force=True)
            return
        if self._long_press_handled:
            self._long_press_handled = False
            return
        self._pending_click_region = outcome.body_region
        self._do_click_reaction()

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self._hold_timer.stop()
        self._purring = False
        body_left, body_top, body_width, body_height = self._local_sprite_bounds()
        region = self.interaction.classify_region(
            event.position().x(),
            event.position().y(),
            body_left,
            body_top,
            body_width,
            body_height,
        )
        now = time.monotonic()
        recent_count = sum(1 for ts in self._recent_pokes if now - ts <= 8.0)
        if region != "body" or now < self._sulk_until or recent_count >= 2:
            # Rapid-poking head/face/tail or already on a poke streak:
            # treat the second click as a poke/pat rather than opening FoodPanel.
            self._pending_click_region = region
            self._do_click_reaction()
            return
        self._open_food_panel()

    def _do_click_reaction(self) -> None:
        region = self._pending_click_region
        personality = self._personality()
        now = time.monotonic()
        is_sulking = now < self._sulk_until or self.action_machine.current in {PetAction.SULK, PetAction.ANGRY}
        if region == "head" or (is_sulking and region == "face"):
            self._perform_headpat(now, source="click", long_press=False)
            return

        if now < self._sulk_until:
            self.pet_state.tap(0.6)
            self.emit_particles("sweat")
            self._request_action(PetAction.ANGRY, reason="sulking_ignore", force=True)
            self.action_machine.queue_after_current(PetAction.SULK)
            self.say(win_msg("still_sulking"), preserve_action=True)
            return

        self._recent_pokes.append(now)
        recent_count = sum(1 for timestamp in self._recent_pokes if now - timestamp <= 8.0)
        intensity = {"face": 1.15, "body": 1.0, "tail": 2.0}.get(region, 1.0)
        self.pet_state.tap(intensity)
        if recent_count >= 4:
            self._sulk_until = now + 30.0
            self._sulk_pats_needed = self.rng.randint(3, 4)
            self._sulk_pats_done = 0
            self._interrupt_activity(delay_seconds=30.0)
            self.emit_particles("sweat")
            self._request_action(PetAction.SULK, reason="poke_sulk", force=True)
            self.say(win_msg("sulk_start"), preserve_action=True)
            return
        if recent_count == 3:
            self.emit_particles("sweat")
            self._request_action(PetAction.ANGRY, reason="repeated_poke")
            self.say(
                self.dialogue.pick_routine("repeated_poke", personality=personality),
                preserve_action=True,
            )
            return
        if region == "tail":
            self.emit_particles("sweat")
            self._request_action(PetAction.TAIL_REACT, reason="tail_touch")
            self.say(
                self.dialogue.pick_routine("tail_touch", personality=personality),
                preserve_action=True,
            )
            return
        if recent_count == 2:
            self.emit_particles("sweat")
        reaction = PetAction.ANGRY if self.pet_state.annoyance >= 0.26 else PetAction.POKE_REACT
        self._request_action(reaction, reason=f"poke_{region}")
        self.say(
            self.dialogue.pick_interaction(region, personality=personality)
            or self.dialogue.pick_interaction("tap", personality=personality),
            preserve_action=True,
        )

    def _do_long_press_reaction(self) -> None:
        if not self.interaction.active or self.interaction.dragging:
            return
        region = self.interaction.body_region
        if region not in {"head", "face"}:
            return
        self._long_press_handled = True
        self._perform_headpat(time.monotonic(), source="hold", long_press=(region == "head"))

    def on_food(self, food: str) -> None:
        """Feed her ``food`` (an id from the current form's menu)."""
        self._interrupt_activity()
        self.food_panel.hide()
        self._recent_pokes.clear()
        if self._dock_side is not None:
            self.undock_from_edge(fall_if_airborne=False)
        item = self.food_panel.item(food)
        taste = item.taste if item is not None else "normal"
        self.pet_state.feed(taste)
        own_lines = self._personality() == "standard" and item is not None and bool(item.lines)
        if taste == "dislike":
            # Not her thing: she waves it away instead of eating it.
            self._request_action(PetAction.REFUSE_FOOD, reason="feed_dislike", force=True)
            if own_lines:
                line = self.rng.choice(item.lines)
            else:
                line = self.dialogue.pick_routine("repeated_feed", personality=self._personality())
            self.say(line, preserve_action=True)
            return
        now = time.monotonic()
        self._recent_feedings.append(now)
        if taste == "favorite" and self._maybe_interaction_easter_egg(now):
            return
        self._request_action(PetAction.EATING, reason="feed")
        recent_count = sum(1 for timestamp in self._recent_feedings if now - timestamp <= 20.0)
        if recent_count >= 3:
            line = self.dialogue.pick_routine("repeated_feed", personality=self._personality())
        else:
            if taste == "favorite":
                self._sulk_until = 0.0
                self.emit_particles("hearts")
                self.action_machine.queue_after_current(PetAction.HAPPY)
            else:
                self.emit_particles("sparkles")
            generic = self.dialogue.pick_interaction("food", personality=self._personality())
            if own_lines and (taste == "favorite" or self.rng.random() < 0.6 or not generic):
                line = self.rng.choice(item.lines)
            else:
                line = generic
        self.say(line, preserve_action=True)

    # ----- local environment awareness -----------------------------------------

    def _create_fullscreen_watcher(self) -> None:
        self.fullscreen_detector = FullscreenDetector()
        self._fullscreen_timer = QTimer(self)
        self._fullscreen_timer.timeout.connect(self._poll_fullscreen)
        self._hidden_by_fullscreen = False

    def _sync_fullscreen_timer(self) -> None:
        if bool(self.config.section("awareness").get("hide_on_fullscreen", True)):
            self._fullscreen_timer.start(1200)
        else:
            self._fullscreen_timer.stop()
            if self._hidden_by_fullscreen:
                self._hidden_by_fullscreen = False
                self.show()
                self.raise_()

    def _poll_fullscreen(self) -> None:
        if self._drag_offset is not None:
            return
        if not bool(self.config.section("awareness").get("hide_on_fullscreen", True)):
            return
        try:
            hwnd = int(ctypes.windll.user32.GetForegroundWindow())
        except Exception:
            return
        own = {int(self.winId()), int(self.control_panel.winId()), int(self.food_panel.winId())}
        if hasattr(self, "hud_bar"):
            own.add(int(self.hud_bar.winId()))
        if hwnd in own:
            return
        is_fs = self.fullscreen_detector.is_fullscreen(hwnd)
        if is_fs and self.isVisible():
            self._hidden_by_fullscreen = True
            self.control_panel.hide()
            self.hide()
            self._sync_hud_visibility()
        elif not is_fs and self._hidden_by_fullscreen:
            self._hidden_by_fullscreen = False
            self.show()
            self.raise_()
            self._sync_hud_visibility()

    def set_awareness_enabled(self, enabled: bool) -> None:
        self.config.set_nested("awareness", "enabled", bool(enabled))
        self._refresh_control_panel()

    def _set_awareness_flag(self, key: str, enabled: bool) -> None:
        self.config.set_nested("awareness", key, bool(enabled))
        if key == "hide_on_fullscreen":
            self._sync_fullscreen_timer()
        self._refresh_control_panel()

    # ----- menus, tray, and persistence ----------------------------------------

    def contextMenuEvent(self, event) -> None:
        self._interrupt_activity()
        if self._dock_side is not None:
            self._dock_peeking = True
            self._dock_leave_at = 0.0
        self._refresh_control_panel()
        self._panel_open_pet_pos = QPoint(self.x(), self.y())
        self.control_panel.popup_near_pet(self.frameGeometry())
        event.accept()

    def _create_tray(self) -> None:
        icon = QIcon(str(self.paths.icon_path))
        self.tray = QSystemTrayIcon(icon, self)
        tray_menu = QMenu()
        self._tray_menu = tray_menu
        self._tray_toggle_action = tray_menu.addAction(tr("tray.toggle_visible"), self.toggle_visible)
        self._tray_panel_action = tray_menu.addAction(tr("tray.open_panel"), self._open_control_panel_from_tray)
        self._tray_awareness_action = tray_menu.addAction(
            win_msg("tray_awareness"),
            lambda: self.set_awareness_enabled(
                not bool(self.config.section("awareness").get("enabled", True))
            ),
        )
        self._tray_form_menu = tray_menu.addMenu(tr("tray.switch_form"))
        self._tray_form_actions = {}
        for form in FORMS:
            action = self._tray_form_menu.addAction(f"{form.name} · {form_tagline(form.id)}")
            action.setCheckable(True)
            action.triggered.connect(lambda _checked=False, key=form.id: self.set_form(key, manual=True))
            self._tray_form_actions[form.id] = action
        self._tray_form_menu.addSeparator()
        self._tray_follow_action = self._tray_form_menu.addAction(tr("tray.follow_model"))
        self._tray_follow_action.setCheckable(True)
        self._tray_follow_action.triggered.connect(self.set_follow_model)
        self._tray_form_menu.aboutToShow.connect(self._sync_tray_forms)

        self._tray_lang_menu = tray_menu.addMenu(tr("tray.language"))
        self._tray_lang_actions = {}
        for code in ("auto", "zh", "en", "ja"):
            act = self._tray_lang_menu.addAction(tr(f"lang.{code}"))
            act.setCheckable(True)
            act.triggered.connect(lambda _checked=False, lang_code=code: self.set_language(lang_code))
            self._tray_lang_actions[code] = act
        self._tray_lang_menu.aboutToShow.connect(self._sync_tray_forms)

        self._tray_meter_action = tray_menu.addAction(tr("tray.open_meter"), self.open_token_meter)
        self._tray_hud_action = tray_menu.addAction(
            tr("tray.toggle_hud"),
            lambda: self.set_hud_enabled(not bool(self._agy().get("hud_enabled", True))),
        )
        self._tray_progress_action = tray_menu.addAction(tr("tray.progress_bubbles"))
        self._tray_progress_action.setCheckable(True)
        self._tray_progress_action.setChecked(bool(self._agy().get("progress_bubbles", True)))
        self._tray_progress_action.triggered.connect(self.set_progress_bubbles)
        tray_menu.aboutToShow.connect(self._sync_tray_forms)
        tray_menu.addSeparator()
        self._tray_quit_action = tray_menu.addAction(tr("tray.quit"), self.quit_app)
        self.tray.setContextMenu(tray_menu)
        self.tray.setToolTip(tr("tray.tooltip", name=form_by_id(self.form_id).name))
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _retranslate_tray(self) -> None:
        if not hasattr(self, "_tray_toggle_action"):
            return
        self._tray_toggle_action.setText(tr("tray.toggle_visible"))
        self._tray_panel_action.setText(tr("tray.open_panel"))
        self._tray_awareness_action.setText(win_msg("tray_awareness"))
        self._tray_form_menu.setTitle(tr("tray.switch_form"))
        for form in FORMS:
            act = self._tray_form_actions.get(form.id)
            if act is not None:
                act.setText(f"{form.name} · {form_tagline(form.id)}")
        self._tray_follow_action.setText(tr("tray.follow_model"))
        self._tray_lang_menu.setTitle(tr("tray.language"))
        for code, act in self._tray_lang_actions.items():
            act.setText(tr(f"lang.{code}"))
        self._tray_meter_action.setText(tr("tray.open_meter"))
        self._tray_hud_action.setText(tr("tray.toggle_hud"))
        if hasattr(self, "_tray_progress_action"):
            self._tray_progress_action.setText(tr("tray.progress_bubbles"))
        self._tray_quit_action.setText(tr("tray.quit"))
        self.tray.setToolTip(tr("tray.tooltip", name=form_by_id(self.form_id).name))
        self._sync_tray_forms()

    def _on_tray_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.toggle_visible()

    def _open_control_panel_from_tray(self) -> None:
        self._interrupt_activity()
        self._refresh_control_panel()
        self._panel_open_pet_pos = QPoint(self.x(), self.y())
        self.control_panel.popup_at(self.pos())

    def set_mode(self, mode: str) -> None:
        self._interrupt_activity(delay_seconds=1.5)
        self.movement.set_mode(mode)
        self.config.set("mode", self.movement.mode)
        if self.movement.mode == "wander" and self._dock_side is not None:
            self.undock_from_edge(fall_if_airborne=False)
        self._refresh_control_panel()

    def set_activity_level(self, level: str) -> None:
        level = ActivityDirector._normalized_activity_level(level)
        now = time.monotonic()
        self.activity_director.set_activity_level(level, now=now)
        self.micro_motion_director.set_activity_level(level, now=now)
        self.config.set_nested("comfort", "activity_level", level)
        self._refresh_control_panel()

    def set_walk_speed(self, speed: float) -> None:
        speed = min((64.0, 82.0, 104.0), key=lambda value: abs(value - float(speed)))
        self.movement.set_speed(speed)
        self.config.set_nested("comfort", "walk_speed", speed)
        self._refresh_control_panel()

    def set_reduced_motion(self, enabled: bool) -> None:
        enabled = bool(enabled)
        self.renderer.set_reduced_motion(enabled)
        self.particles.reduced_motion = enabled
        if enabled:
            self.particles.clear()
        self.config.set_nested("comfort", "reduced_motion", enabled)
        self._refresh_control_panel()
        self.update()

    def set_hover_pause(self, enabled: bool) -> None:
        self.config.set_nested("comfort", "hover_pause", bool(enabled))
        self._refresh_control_panel()

    def set_follow_cursor(self, enabled: bool) -> None:
        flag = bool(enabled)
        self.config.set_nested("comfort", "follow_cursor", flag)
        if hasattr(self, "soft_rig"):
            self.soft_rig.follow_cursor = flag
        self._refresh_control_panel()

    def _tick_soft_rig(self, delta_seconds: float) -> None:
        if not hasattr(self, "soft_rig"):
            return
        cur_x, cur_y = float(self.x()), float(self.y())
        if self._rig_last_pos is None:
            vx, vy = 0.0, 0.0
        else:
            vx = (cur_x - self._rig_last_pos[0]) / max(0.004, delta_seconds)
            vy = (cur_y - self._rig_last_pos[1]) / max(0.004, delta_seconds)
        self._rig_last_pos = (cur_x, cur_y)

        head_x = cur_x + self.width() * 0.5
        head_y = cur_y + BUBBLE_HEIGHT + MARGIN + self.current_height * 0.28
        cursor = QCursor.pos()
        snap = self.telemetry.last_snapshot if hasattr(self, "telemetry") else None
        pct = getattr(snap, "quota_remaining_pct", None) if snap is not None else None
        self.soft_rig.step(
            delta_seconds,
            vx=vx,
            vy=vy,
            cursor_dx=float(cursor.x()) - head_x,
            cursor_dy=float(cursor.y()) - head_y,
            cursor_active=True,
            action_name=self.action_machine.current.value,
            quota_pct=pct,
            is_working=self._is_agy_actively_working(),
            docked=self._dock_side is not None,
            reduced_motion=self.renderer.reduced_motion,
        )

    def set_desktop_surfaces(self, enabled: bool) -> None:
        self.config.set_nested("comfort", "desktop_surfaces", False)
        self._refresh_control_panel()

    def set_size(self, multiplier: float) -> None:
        self._intentional_jump = False
        self.physics.cancel()
        multiplier = self._normalized_size(multiplier)
        self.current_height = self._height_for_size(multiplier)
        self.config.set("size", multiplier)
        self._resize_window()
        self._sync_animation_clip(crossfade=False, immediate=True)
        if self._dock_side is not None:
            area = self._screen_area_for_pet()
            target_x = self._dock_target_x(self._dock_side, peek=self._dock_peek_progress)
            target_y = self.y()
            if area is not None:
                target_y = max(area.top(), min(area.bottom() - self.height() + 1, target_y))
            self.move(target_x, target_y)
        else:
            self.snap_into_screen()

    def snap_into_screen(self) -> None:
        was_docked = self._dock_side is not None
        self._dock_side = None
        self._dock_screen = None
        self._dock_peeking = False
        self._dock_peek_progress = 0.0
        self._intentional_jump = False
        if was_docked:
            self._sync_animation_clip(crossfade=False, immediate=True)
        self.physics.cancel()
        self.movement.cancel_target()
        screen = (
            QApplication.screenAt(self.frameGeometry().center())
            or self.screen()
            or QApplication.primaryScreen()
        )
        if screen is None:
            return
        geometry = screen.availableGeometry()
        max_x = geometry.right() - self.width() + 1
        max_y = geometry.bottom() - self.height() + 1
        self.move(max(geometry.left(), min(max_x, self.x())), max_y)

    def recall_to_primary_screen(self) -> None:
        """Undock/detach and move the pet cleanly to the primary screen bottom-right."""
        self._interrupt_activity()
        was_docked = self._dock_side is not None
        self._dock_side = None
        self._dock_screen = None
        self._dock_peeking = False
        self._dock_peek_progress = 0.0
        self._dock_leave_at = 0.0
        self._intentional_jump = False
        self._purring = False
        self.physics.cancel()
        self.movement.cancel_target()
        self.movement.rest_after_drag()
        self._set_direction("down")
        screen = QApplication.primaryScreen() or self.screen()
        if screen is not None:
            geometry = screen.availableGeometry()
            target_x = max(geometry.left(), geometry.right() - self.width() + 1 - 80)
            target_y = max(geometry.top(), geometry.bottom() - self.height() + 1)
            self.move(target_x, target_y)
        if was_docked:
            self._sync_animation_clip(crossfade=False, immediate=True)
        self._gentle_landing = False
        self._request_action(PetAction.WAVE, reason="recall_primary", force=True, immediate=True)
        self.emit_particles("sparkles")
        self.say(win_msg("recall_done"), preserve_action=True)
        self._refresh_control_panel()

    def _toggle_edge_dock(self) -> None:
        if self._dock_side is not None:
            self.undock_from_edge()
        else:
            self.dock_to_edge("right")

    # ----- edge dock & peek ----------------------------------------------------

    @property
    def _dock_edge(self) -> str | None:
        return self._dock_side

    def _resolve_screen_for_pet(self):
        return (
            QApplication.screenAt(self.frameGeometry().center())
            or self.screen()
            or QApplication.primaryScreen()
        )

    def _screen_for_pet(self):
        if self._dock_side is not None and self._dock_screen is not None:
            return self._dock_screen
        return self._resolve_screen_for_pet()

    def _screen_area_for_pet(self) -> QRect | None:
        screen = self._screen_for_pet()
        return screen.availableGeometry() if screen is not None else None

    def _near_screen_edge(self, threshold: int = 12) -> str | None:
        area = self._screen_area_for_pet()
        if area is None:
            return None
        sprite_w = max(80.0, float(self._frame_size()[0]))
        body_left = self.x() + (self.width() - sprite_w) / 2.0
        body_right = self.x() + (self.width() + sprite_w) / 2.0
        if body_left <= area.left() + threshold:
            return "left"
        if body_right >= area.right() - threshold:
            return "right"
        return None

    def _current_asset_is_bespoke_dock(self) -> bool:
        snap = self.player.snapshot()
        return snap.current is not None and snap.current.asset_id in _BESPOKE_DOCK_ASSET_IDS

    def _dock_target_x(self, side: str, *, peeking: bool = False, peek: float | None = None) -> int:
        area = self._screen_area_for_pet()
        if area is None:
            return self.x()
        p = max(0.0, min(1.0, (1.0 if peeking else 0.0) if peek is None else float(peek)))
        cx = self.width() / 2.0
        raw_w, raw_h = self._frame_size()
        sprite_w = max(72.0, float(raw_w))
        sprite_h = max(100.0, float(raw_h))
        if self._current_asset_is_bespoke_dock():
            # Bespoke dock_peek / dock_work / dock_sleep sprites have a clean vertical bezel cut.
            # Keep the cut tucked behind the bezel when idle and reveal ~36-42px on hover peek.
            effective_p = max(p, 0.92) if self.action_machine.current == PetAction.WORKING else p
            flush_inset = max(2.0, sprite_w * 0.025)
            reveal_px = max(36.0, min(42.0, sprite_w * 0.34))
            tuck_inset = min(sprite_w * 0.48, flush_inset + reveal_px)
            edge_inset = tuck_inset * (1.0 - effective_p) + flush_inset * effective_p
            if side == "right":
                cut_x = cx + sprite_w / 2.0 - edge_inset
                return round(area.right() + 1 - cut_x)
            cut_x = cx - sprite_w / 2.0 + edge_inset
            return round(area.left() - cut_x)
        # Fallback for forms without bespoke dock art: tilted peek-a-boo around the bezel.
        head_shift = math.sin(math.radians(27.0)) * sprite_h * 0.72
        tuck_offset = max(sprite_w * 0.22, head_shift - sprite_w * 0.22)
        hover_offset = sprite_w * 0.48
        if side == "right":
            cut_x = (cx - tuck_offset) * (1.0 - p) + (cx + hover_offset) * p
            return round(area.right() + 1 - cut_x)
        cut_x = (cx + tuck_offset) * (1.0 - p) + (cx - hover_offset) * p
        return round(area.left() - cut_x)

    def dock_to_edge(self, side: str = "right") -> None:
        side = "left" if side == "left" else "right"
        screen = (
            self._dock_screen
            if self._dock_side is not None and self._dock_screen is not None
            else self._resolve_screen_for_pet()
        )
        self._dock_screen = screen
        area = screen.availableGeometry() if screen is not None else None
        self._intentional_jump = False
        self.physics.cancel()
        self.movement.cancel_target()
        self._dock_side = side
        self._dock_peeking = False
        self._dock_peek_progress = 0.0
        self._dock_leave_at = 0.0
        self._set_direction("down")
        telemetry = getattr(self, "telemetry", None)
        snap = telemetry.last_snapshot if telemetry is not None else None
        dock_action = PetAction.WORKING if (snap is not None and getattr(snap, "running", False)) else PetAction.IDLE
        changed = self._request_action(dock_action, reason="edge_dock", force=True, immediate=True)
        if not changed:
            self._sync_animation_clip(crossfade=False, immediate=True)
        target_x = self._dock_target_x(side, peek=0.0)
        target_y = self.y()
        if area is not None:
            target_y = max(area.top(), min(area.bottom() - self.height() + 1, target_y))
        self.move(target_x, target_y)
        self.say(win_msg("dock_hide"), preserve_action=True)
        self._refresh_control_panel()

    def undock_from_edge(self, *, fall_if_airborne: bool = True) -> None:
        if self._dock_side is None:
            return
        area = self._screen_area_for_pet()
        self._dock_side = None
        self._dock_screen = None
        self._dock_peeking = False
        self._dock_peek_progress = 0.0
        self._dock_leave_at = 0.0
        self._set_direction("down")
        if self.action_machine.current == PetAction.DOCK_SLEEP:
            self._request_action(PetAction.IDLE, reason="undock_wake", force=True, immediate=True)
        else:
            self._sync_animation_clip(crossfade=False, immediate=True)
        if area is not None:
            clamped_x = max(area.left() + 8, min(area.right() - self.width() - 8, self.x()))
            self.move(clamped_x, self.y())
            floor_y = area.bottom() - self.height() + 1
            if fall_if_airborne and self.y() < floor_y - 4:
                self._gentle_landing = True
                self._launch_throw(0.0, 0.0, reason="undock_fall")
        self.emit_particles("sparkles")
        self._refresh_control_panel()

    def _tick_edge_dock(self, now: float, *, delta_seconds: float | None = None) -> None:
        if self._dock_side is None:
            return
        panel_open = hasattr(self, "control_panel") and self.control_panel.isVisible()
        if panel_open:
            # Keep her peeking out while the user interacts with the control panel,
            # so moving the cursor from the pet onto the panel never retracts & closes it.
            self._dock_peeking = True
            self._dock_leave_at = 0.0
        elif not self._hovered and self._dock_peeking and self._dock_leave_at > 0 and now >= self._dock_leave_at:
            self._dock_peeking = False
            self._dock_leave_at = 0.0
            self._refresh_control_panel()
        goal = 1.0 if self._dock_peeking else 0.0
        dt = (TICK_MS / 1000.0) if delta_seconds is None else max(0.001, min(0.10, float(delta_seconds)))
        if self.renderer.reduced_motion or abs(goal - self._dock_peek_progress) <= 0.02:
            self._dock_peek_progress = goal
        else:
            alpha = 1.0 - math.exp(-DOCK_PEEK_EASE_RATE * dt)
            self._dock_peek_progress += (goal - self._dock_peek_progress) * alpha
        target_x = self._dock_target_x(self._dock_side, peek=self._dock_peek_progress)
        if target_x != self.x():
            if panel_open:
                self._panel_open_pet_pos = QPoint(target_x, self.y())
            self.move(target_x, self.y())

    def enterEvent(self, event) -> None:
        self._hovered = True
        self._hovered_since = time.monotonic()
        if hasattr(self, "_hud_leave_timer"):
            self._hud_leave_timer.stop()
        if self._dock_side is not None:
            self._dock_peeking = True
            self._dock_leave_at = 0.0
            self._refresh_control_panel()
        elif bool(self.config.section("comfort").get("hover_pause", True)):
            self._interrupt_activity(delay_seconds=5.0)
        self._sync_hud_visibility()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self._hovered_since = 0.0
        self._rub_distance = 0.0
        self._rub_last_pos = None
        if self._dock_side is not None:
            self._dock_leave_at = time.monotonic() + 0.55
        if (
            hasattr(self, "_hud_leave_timer")
            and self._hud_leave_grace_ms > 0
            and bool(self._agy().get("hud_hover_only", False))
            and hasattr(self, "hud_bar")
            and self.hud_bar.isVisible()
        ):
            self._hud_leave_timer.start(self._hud_leave_grace_ms)
        else:
            self._sync_hud_visibility()
        super().leaveEvent(event)

    def set_passthrough(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if sys.platform != "win32":
            QMessageBox.information(self, "鼠标穿透", "鼠标穿透目前仅在 Windows 上可用。")
            return
        try:
            user32 = ctypes.windll.user32
            handle = int(self.winId())
            get_style = user32.GetWindowLongPtrW
            set_style = user32.SetWindowLongPtrW
            style = get_style(handle, -20)
            layered = 0x80000
            transparent = 0x20
            new_style = style | layered | (transparent if enabled else 0)
            if not enabled:
                new_style &= ~transparent
            set_style(handle, -20, new_style)
            self.config.set("passthrough", enabled)
            self._refresh_control_panel()
            if enabled:
                self.say(win_msg("passthrough_on"))
        except OSError as error:
            QMessageBox.warning(self, tr("panel.passthrough"), f"{error}")

    def set_topmost(self, enabled: bool) -> None:
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, bool(enabled))
        self.config.set("topmost", bool(enabled))
        self.show()
        self._refresh_control_panel()

    def set_autostart(self, enabled: bool) -> None:
        enabled = bool(enabled)
        startup_dir = Path(
            os.environ.get(
                "APPDATA",
                str(Path.home() / "AppData" / "Roaming"),
            )
        ) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
        link = startup_dir / "AGY 桌宠.lnk"
        try:
            if enabled:
                pythonw = self.paths.app_dir / ".venv" / "Scripts" / "pythonw.exe"
                interpreter = Path(sys.executable)
                system_pythonw = interpreter.with_name("pythonw.exe")
                target = str(
                    interpreter
                    if getattr(sys, "frozen", False)
                    else (pythonw if pythonw.exists() else system_pythonw if system_pythonw.exists() else interpreter)
                )
                arguments = "" if getattr(sys, "frozen", False) else f'"{self.paths.app_dir / "main.py"}"'
                quote = lambda value: value.replace("'", "''")
                script = (
                    "$shortcut=(New-Object -ComObject WScript.Shell).CreateShortcut('"
                    + quote(str(link))
                    + "');$shortcut.TargetPath='"
                    + quote(target)
                    + "';$shortcut.Arguments='"
                    + quote(arguments)
                    + "';$shortcut.WorkingDirectory='"
                    + quote(str(self.paths.app_dir))
                    + "';$shortcut.Save()"
                )
                subprocess.run(
                    ["powershell", "-NoProfile", "-Command", script],
                    check=True,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                self.say(win_msg("autostart_on"))
            elif link.exists():
                link.unlink()
                self.say(win_msg("autostart_off"))
            self.config.set("autostart", enabled)
            self._refresh_control_panel()
        except (OSError, subprocess.CalledProcessError) as error:
            QMessageBox.warning(self, tr("panel.autostart"), f"{error}")

    def toggle_visible(self) -> None:
        if self.isVisible():
            self._hidden_by_fullscreen = False
            self.control_panel.hide()
            self.hide()
        else:
            self.show()
            self.raise_()
        self._sync_hud_visibility()

    def activate_from_shortcut(self) -> None:
        """Bring the existing pet back when its shortcut is clicked again."""
        self._hidden_by_fullscreen = False
        self.show()
        self.raise_()
        self.activateWindow()

    def _show_privacy_notice(self) -> None:
        QMessageBox.information(
            self,
            win_msg("privacy_title"),
            win_msg("privacy_body"),
        )

    # ----- Antigravity: forms, telemetry, HUD and Token Meter -------------------

    def _agy(self) -> dict:
        """Live (mutable) agy settings; HudBar edits the same dict."""
        section = self.config.data.get("agy")
        if not isinstance(section, dict):
            section = {}
            self.config.data["agy"] = section
        return section

    def _agy_set(self, key: str, value: object) -> None:
        agy = self._agy()
        agy[key] = value
        if hasattr(self, "hud_bar"):
            self.hud_bar.settings = agy
        self.config.save()

    def _load_registry(self, form_id: str) -> AssetRegistry:
        return AssetRegistry(
            self.paths.characters_root / form_id,
            base_manifest=self.paths.base_manifest_path,
        )

    def set_form(self, form_id: str, *, manual: bool = False, announce: bool = True, persist: bool = True) -> None:
        form_id = normalize_form(form_id)
        if manual and self._agy().get("follow_model"):
            self._agy_set("follow_model", False)
        if form_id == self.form_id:
            self._refresh_control_panel()
            return
        if self.physics.active or self.interaction.active:
            self._pending_form = form_id
            return
        registry = self._load_registry(form_id)
        bottom = self.y() + self.height()
        center_x = self.x() + self.width() // 2
        self.asset_registry = registry
        self.form_id = form_id
        self._apply_form_voice(form_id)
        if hasattr(self, "token_meter"):
            self.token_meter.set_form(form_id)
        if persist:
            self._agy_set("form", form_id)
        self._resize_window()
        if self._dock_side is not None:
            # Stay cleanly locked to `_dock_screen` and skip TRANSFORM while docked.
            area = self._screen_area_for_pet()
            target_y = bottom - self.height()
            if area is not None:
                target_y = max(area.top(), min(area.bottom() - self.height() + 1, target_y))
            self.move(self.x(), target_y)
        else:
            self.move(center_x - self.width() // 2, bottom - self.height())
            self._request_action(PetAction.TRANSFORM, reason="form_switch", force=True, immediate=True)
        self._sync_animation_clip(crossfade=False, immediate=True)
        if announce:
            lines = self._form_voice.get("announce") if isinstance(self._form_voice.get("announce"), list) else []
            form = form_by_id(form_id)
            text = (
                self.rng.choice(lines)
                if lines
                else win_msg("form_announce_fallback", name=form.name, tagline=form_tagline(form.id))
            )
            self.say(str(text), preserve_action=True)

    def _apply_form_voice(self, form_id: str) -> None:
        """Load locale-aware dialogue/forms/<form>.json: each form talks differently."""
        voice = load_form_voice(self.paths.assets_dir / "dialogue", form_id)
        self._form_voice = voice
        form = form_by_id(form_id)
        speaker = str(voice.get("speaker") or form.name)
        if hasattr(self, "renderer"):
            self.renderer.speaker_name = speaker
            self.renderer.speaker_accent = QColor(ACCENTS.get(form_id, "#339ad5"))
        if hasattr(self, "control_panel"):
            self.control_panel.set_title(speaker)
        if hasattr(self, "dialogue"):
            self.dialogue.set_language(get_language())
            self.dialogue.set_form_lines(voice.get("dialogue"))
        if hasattr(self, "food_panel"):
            self.food_panel.hide()
            self.food_panel.retranslate()
            self.food_panel.set_menu(parse_food_menu(voice.get("food_menu")), ACCENTS.get(form_id, "#339ad5"))
        agy_lines = voice.get("agy") if isinstance(voice.get("agy"), dict) else {}
        for target in (getattr(self, "reactions", None), getattr(self, "autonomy", None)):
            if target is not None:
                target.set_lines(agy_lines)

    def set_language(self, setting: str, *, persist: bool = True) -> str:
        """Switch UI & dialogue language live (auto / zh / en / ja) without restarting."""
        norm = normalize_language_setting(setting)
        resolved = set_global_language(norm)
        if persist:
            self._agy_set("language", norm)
        self.setWindowTitle(tr("tray.tooltip", name=form_by_id(self.form_id).name))
        self._apply_form_voice(self.form_id)
        if hasattr(self, "control_panel"):
            self.control_panel.retranslate()
        if hasattr(self, "hud_bar"):
            self.hud_bar.retranslate()
        if hasattr(self, "token_meter"):
            self.token_meter.retranslate()
        self._retranslate_tray()
        self._refresh_control_panel()
        return resolved

    def set_progress_bubbles(self, enabled: bool) -> None:
        self._agy_set("progress_bubbles", False)
        self._refresh_control_panel()
        self._sync_tray_forms()

    def set_follow_model(self, enabled: bool) -> None:
        self._agy_set("follow_model", bool(enabled))
        self._refresh_control_panel()
        if enabled:
            self.reactions.reset_follow()
            self.say(win_msg("follow_model_on"))
            snapshot = self.telemetry.last_snapshot
            if snapshot is not None:
                self._on_live_snapshot(snapshot)

    def _sync_tray_forms(self) -> None:
        for form_id, action in self._tray_form_actions.items():
            action.setChecked(form_id == self.form_id)
        self._tray_follow_action.setChecked(bool(self._agy().get("follow_model", False)))
        if hasattr(self, "_tray_progress_action"):
            self._tray_progress_action.setChecked(bool(self._agy().get("progress_bubbles", True)))
        cur_lang = normalize_language_setting(self._agy().get("language", "auto"))
        for code, act in getattr(self, "_tray_lang_actions", {}).items():
            act.setChecked(code == cur_lang)

    def _create_agy(self) -> None:
        settings = self._agy()
        self.reactions = ReactionTracker(self.rng)
        self.autonomy = AgyAutonomy(self.rng)
        self._apply_form_voice(self.form_id)
        self._autonomy_next = 0.0
        self._next_config_poll = 0.0
        self._easter_egg_next = time.monotonic() + self.rng.uniform(120.0, 210.0)
        self._easter_egg_last_key = ""
        self._easter_egg_interact_cd = 0.0
        self._last_user_idle: float | None = None
        self.telemetry = TelemetryService(
            TelemetryCollector(
                use_language_server=bool(settings.get("use_language_server", True)),
                ledger_path=self.paths.ledger_path,
            ),
            parent=self,
        )
        self.telemetry.pinned_conversation = str(settings.get("pinned_conversation") or "")
        self.hud_bar = HudBar(
            settings=settings,
            on_open_meter=self.open_token_meter,
            on_refresh=self.telemetry.refresh_now,
            on_pin=self._pin_conversation,
            on_hide=lambda: self.set_hud_enabled(False),
        )
        self._hud_leave_grace_ms = 320
        self._hud_leave_timer = QTimer(self)
        self._hud_leave_timer.setSingleShot(True)
        self._hud_leave_timer.timeout.connect(self._sync_hud_visibility)
        self.hud_bar.settings_changed.connect(self._on_hud_settings_changed)
        self.hud_bar.hover_changed.connect(self._on_hud_hover_changed)
        self.token_meter = TokenMeterWindow(
            on_request_report=self.telemetry.request_report,
            on_toggle_subagents=self._set_include_subagents,
            icon=QIcon(str(self.paths.icon_path)),
            initial_theme=str(settings.get("meter_theme") or "light"),
            default_tab=str(settings.get("meter_default_tab") or "overview"),
            on_theme_changed=lambda t: self._agy_set("meter_theme", t),
            on_default_tab_changed=lambda tab: self._agy_set("meter_default_tab", tab),
        )
        self.token_meter.set_form(self.form_id)
        self.telemetry.live_updated.connect(self._on_live_snapshot)
        self.telemetry.report_ready.connect(self.token_meter.update_report)
        self._hud_anchor: tuple[int, int, int, int] | None = None
        if settings.get("telemetry_enabled", True):
            self.telemetry.start()
        if settings.get("hud_mode") == "floating":
            self.hud_bar.restore_floating_position()

    def _set_include_subagents(self, enabled: bool) -> None:
        self.telemetry.include_subagents = bool(enabled)
        self.telemetry.request_report()

    def _pin_conversation(self, conversation_id: str) -> None:
        self._agy_set("pinned_conversation", conversation_id)
        self.telemetry.pinned_conversation = conversation_id
        self.telemetry.refresh_now()

    def _sync_external_config(self) -> None:
        if not hasattr(self, "telemetry") or not self.config.reload_if_external_change():
            return
        settings = self._agy()
        ext_lang = normalize_language_setting(settings.get("language", "auto"))
        if ext_lang != get_language_setting():
            self.set_language(ext_lang, persist=False)
        pinned = str(settings.get("pinned_conversation") or "")
        if pinned != self.telemetry.pinned_conversation:
            self.telemetry.pinned_conversation = pinned
            self.telemetry.refresh_now()
        follow = bool(settings.get("follow_model", False))
        if follow:
            self.reactions.reset_follow()
            snapshot = self.telemetry.last_snapshot
            if snapshot is not None:
                self._on_live_snapshot(snapshot)
        else:
            target_form = normalize_form(settings.get("form"))
            if target_form != self.form_id:
                self.set_form(target_form, manual=False, persist=False)
        was_attached = self.hud_bar.attached
        was_hover_only = bool(self.hud_bar.settings.get("hud_hover_only", False))
        self.hud_bar.settings = settings
        if not was_hover_only and bool(settings.get("hud_hover_only", False)):
            self._hud_leave_timer.stop()
            self.hud_bar.hovered = False
        if was_attached and not self.hud_bar.attached:
            self.hud_bar.restore_floating_position()
        self.hud_bar.apply_appearance()
        self._sync_hud_visibility()
        self._hud_anchor = None
        self._follow_hud()
        if self.telemetry.last_snapshot is not None:
            self.hud_bar.update_snapshot(self.telemetry.last_snapshot)
        if not settings.get("autonomy", True) and self.action_machine.current in {PetAction.WORKING, PetAction.PERCH}:
            self._request_action(PetAction.IDLE, reason="autonomy_off", force=True)
        self.particles.enabled = bool(settings.get("particles", True))
        if not self.particles.enabled:
            self.particles.clear()
        if not bool(settings.get("edge_dock", True)) and self._dock_side is not None:
            self.undock_from_edge()
        self._refresh_control_panel()
        self._sync_tray_forms()

    def open_token_meter(self) -> None:
        self.token_meter.update_live(self.telemetry.last_snapshot)
        self.token_meter.show()
        self.token_meter.raise_()
        self.token_meter.activateWindow()

    def _on_hud_hover_changed(self, hovered: bool) -> None:
        if hovered or getattr(self.hud_bar, "menu_open", False):
            self._hud_leave_timer.stop()
            self._sync_hud_visibility()
        elif (
            self._hud_leave_grace_ms > 0
            and bool(self._agy().get("hud_hover_only", False))
            and not self._hovered
            and self.hud_bar.isVisible()
        ):
            self._hud_leave_timer.start(self._hud_leave_grace_ms)
        else:
            self._sync_hud_visibility()

    def _on_hud_settings_changed(self) -> None:
        if hasattr(self, "hud_bar") and self.hud_bar.settings is not self._agy():
            self._agy().update(self.hud_bar.settings)
            self.hud_bar.settings = self._agy()
        self._hud_leave_timer.stop()
        self.config.save()
        self._sync_hud_visibility()
        self._refresh_control_panel()

    def set_hud_enabled(self, enabled: bool) -> None:
        self._hud_leave_timer.stop()
        self._agy_set("hud_enabled", bool(enabled))
        self._sync_hud_visibility()
        self._refresh_control_panel()

    def set_hud_hover_only(self, enabled: bool) -> None:
        flag = bool(enabled)
        if hasattr(self, "_hud_leave_timer"):
            self._hud_leave_timer.stop()
        agy = self._agy()
        agy["hud_hover_only"] = flag
        if flag:
            # Make turning hover-only HUD on immediately effective even if HUD was off or floating.
            agy["hud_enabled"] = True
            if agy.get("hud_mode") == "floating":
                agy["hud_mode"] = "attached"
            if hasattr(self, "hud_bar"):
                self.hud_bar.hovered = False
                self.hud_bar.settings = agy
                self.hud_bar.apply_appearance()
        elif hasattr(self, "hud_bar"):
            self.hud_bar.settings = agy
        self.config.save()
        self._hud_anchor = None
        self._sync_hud_visibility()
        self._refresh_control_panel()

    def _want_hud_visible(self) -> bool:
        settings = self._agy()
        if not bool(settings.get("hud_enabled", True)):
            return False
        if settings.get("hud_mode") == "floating":
            return True
        if not self.isVisible() or self._drag_offset is not None:
            return False
        if bool(settings.get("hud_hover_only", False)):
            grace_active = hasattr(self, "_hud_leave_timer") and self._hud_leave_timer.isActive()
            return bool(
                self._hovered
                or getattr(self.hud_bar, "hovered", False)
                or getattr(self.hud_bar, "menu_open", False)
                or grace_active
            )
        return True

    def _sync_hud_visibility(self) -> None:
        want = self._want_hud_visible()
        if want and not self.hud_bar.isVisible():
            self.hud_bar.show()
            self._hud_anchor = None
            self._follow_hud()
        elif not want and self.hud_bar.isVisible():
            self.hud_bar.hide()

    # ----- rare easter eggs -------------------------------------------------------

    def _easter_egg_pool(self) -> list[tuple[str, PetAction, str, tuple[str, ...]]]:
        form_id = getattr(self, "_form", "roxy_hatless")
        pool: list[tuple[str, PetAction, str, tuple[str, ...]]] = [
            (
                "gift_box",
                PetAction.GIFT_TOSS,
                "sparkles",
                (
                    "叮咚！红礼盒里藏了一只水圣级魔术师，要签收吗？",
                    "嘿嘿，偷偷躲进红礼盒给你一个小惊喜~",
                ),
            ),
            (
                "hold_cat",
                PetAction.SUMMON_POP,
                "hearts",
                (
                    "你看！我在桌面角落捡到一只圆滚滚的三花小猫…",
                    "举高高！这只小猫比我还乖呢~",
                ),
            ),
            (
                "sign_board",
                PetAction.QUOTA_GIFT,
                "sparkles",
                (
                    "（悄悄举牌）洛琪希一直在屏幕角落为你加油，记得喝口水哦！",
                    "举牌提醒：写代码辛苦啦，眨眨眼活动一下肩膀吧~",
                ),
            ),
        ]
        if form_id == "roxy_neko":
            pool.append(
                (
                    "neko_wiggle",
                    PetAction.PLAY_DANCE,
                    "hearts",
                    (
                        "喵呜♪ 难得心情超好，给你甩个小尾巴彩蛋~",
                        "猫耳洛琪希隐藏福利：贴贴加油喵！",
                    ),
                )
            )
        elif form_id == "roxy_hat":
            pool.append(
                (
                    "hat_cast",
                    PetAction.WORK_COMPACTING,
                    "sparkles",
                    (
                        "无咏唱小水球练习成功！亮晶晶的吧~",
                        "水圣级魔术师隐藏施法彩蛋：祝你今天零 Bug！",
                    ),
                )
            )
        else:
            pool.append(
                (
                    "hatless_heart",
                    PetAction.CELEBRATE,
                    "hearts",
                    (
                        "偷偷给你比个大大的爱心♪",
                        "稀有彩蛋触发！洛琪希为你送上双倍好运~",
                    ),
                )
            )
        return pool

    def _trigger_easter_egg(self, now: float, *, reason: str) -> bool:
        pool = self._easter_egg_pool()
        last_key = getattr(self, "_easter_egg_last_key", "")
        candidates = [item for item in pool if item[0] != last_key] or pool
        key, action, particle, lines = self.rng.choice(candidates)
        self._easter_egg_last_key = key
        changed = self._request_action(action, now=now, reason=f"easter_egg_{reason}", force=True, immediate=True)
        if not changed:
            return False
        self.emit_particles(particle)
        self.say(self.rng.choice(lines), preserve_action=True)
        return True

    def _maybe_interaction_easter_egg(self, now: float) -> bool:
        if now < getattr(self, "_easter_egg_interact_cd", 0.0):
            return False
        if self._dock_side is not None or self.physics.active:
            return False
        if self.rng.random() >= 0.12:
            return False
        if self._trigger_easter_egg(now, reason="interact"):
            self._easter_egg_interact_cd = now + 60.0
            self._easter_egg_next = max(getattr(self, "_easter_egg_next", 0.0), now + self.rng.uniform(180.0, 300.0))
            return True
        return False

    def _tick_easter_egg(self, now: float) -> None:
        next_at = getattr(self, "_easter_egg_next", 0.0)
        if next_at <= 0.0:
            self._easter_egg_next = now + self.rng.uniform(120.0, 210.0)
            return
        if now < next_at:
            return
        # Roll every 2.5 - 4.5 minutes; ~22% chance -> ~1 surprise every 15-20 min.
        self._easter_egg_next = now + self.rng.uniform(150.0, 270.0)
        if (
            self.action_machine.current != PetAction.IDLE
            or self._dock_side is not None
            or now < self._sulk_until
            or self._purring
            or self._hovered
            or self.interaction.active
            or self.movement.is_walking
            or self.physics.active
            or self.control_panel.isVisible()
            or self.food_panel.isVisible()
        ):
            return
        if self.rng.random() < 0.22:
            self._trigger_easter_egg(now, reason="idle")

    # ----- autonomy ---------------------------------------------------------------

    def set_autonomy(self, enabled: bool) -> None:
        self._agy_set("autonomy", bool(enabled))
        self._refresh_control_panel()
        if not enabled and self.action_machine.current in {PetAction.WORKING, PetAction.PERCH}:
            self._request_action(PetAction.IDLE, reason="autonomy_off", force=True)

    def _tick_autonomy(self, now: float) -> None:
        if not hasattr(self, "autonomy") or now < self._autonomy_next:
            return
        self._autonomy_next = now + 0.5
        settings = self._agy()
        if not settings.get("autonomy", True):
            return
        snapshot = self.telemetry.last_snapshot
        busy = (
            self.interaction.active
            or self.physics.active
            or self.control_panel.isVisible()
            or self.food_panel.isVisible()
            or now < self._sulk_until
            or self._purring
        )
        current_action_name = (
            PetAction.SLEEPING.value
            if self.action_machine.current in _SLEEP_ACTIONS
            else self.action_machine.current.value
        )
        commands = self.autonomy.update(
            AutonomyInput(
                now=now,
                snapshot=snapshot,
                pet_action=current_action_name,
                busy=busy,
                perched=False,
                user_idle_seconds=self._last_user_idle,
                window=None,
                can_hop=False,
            )
        )
        for command in commands:
            if command.kind == "say":
                self.say(command.text, preserve_action=True)
            elif command.kind == "action" and command.action:
                self._autonomy_action(command, now)

    def _autonomy_action(self, command: AutonomyCommand, now: float) -> None:
        try:
            action = PetAction.coerce(command.action)
        except ValueError:
            return
        if action == self.action_machine.current:
            return
        if self._dock_side is not None:
            if command.reason == "wake" and self.action_machine.current == PetAction.DOCK_SLEEP:
                action = PetAction.WORKING if self._is_agy_actively_working() else PetAction.IDLE
            elif action not in {PetAction.IDLE, PetAction.WORKING, PetAction.SLEEPING, PetAction.DOCK_SLEEP}:
                return
        if action not in {PetAction.IDLE, PetAction.PERCH}:
            self.activity_director.interrupt(now=now)
            self.micro_motion_director.defer(now, minimum_seconds=3.0)
            self.movement.cancel_target()
        self._request_action(action, now=now, reason=f"autonomy_{command.reason}", force=command.force)

    def _frame_size(self) -> tuple[float, float]:
        snap = self.player.snapshot()
        if snap.current is not None and not snap.current.frame.pixmap.isNull():
            pm = snap.current.frame.pixmap
            return float(pm.width()), float(pm.height())
        return float(self.current_height) * 0.6, float(self.current_height)

    def _sprite_rect(self) -> QRect:
        """Global rectangle of the sprite area (window minus bubble strip)."""
        top = self.y() + BUBBLE_HEIGHT + MARGIN
        return QRect(self.x(), top, self.width(), self.y() + self.height() - top)

    def _follow_hud(self) -> None:
        if not hasattr(self, "hud_bar"):
            return
        if self.hud_bar.isVisible() != self._want_hud_visible():
            self._sync_hud_visibility()
        if not self.hud_bar.isVisible() or not self.hud_bar.attached:
            return
        bubble_visible = self.bubble.visible
        anchor = (self.x(), self.y(), self.width(), self.height(), bubble_visible, False)
        if anchor == self._hud_anchor:
            return
        self._hud_anchor = anchor
        self.hud_bar.follow_pet(
            self._sprite_rect(),
            sprite_top=self._hud_ceiling(bubble_visible),
            prefer_above=False,
        )

    def _hud_ceiling(self, bubble_visible: bool) -> int:
        """Lowest y the HUD may reach when it has to sit above the pet.

        The bubble strip fills the window's top ``BUBBLE_HEIGHT`` pixels and the
        sprite's head starts right under it, so a HUD squeezed between them
        covers either the text or the head.  Without a bubble it rests on the
        head; with one it moves above the window.
        """
        if bubble_visible:
            return self.y() - 2
        # Renderer floor is ``height - MARGIN - 7``; sprites are current_height tall.
        head_top = self.y() + self.height() - MARGIN - 7 - self.current_height
        return max(self.y() + BUBBLE_HEIGHT, head_top) - 2

    def _on_live_snapshot(self, snapshot) -> None:
        self.hud_bar.update_snapshot(snapshot)
        self._hud_anchor = None
        if self.token_meter.isVisible():
            self.token_meter.update_live(snapshot)
        tool_cat = str(getattr(snapshot, "latest_tool_category", "") or "").strip().lower() if snapshot is not None else ""
        if tool_cat != self._last_tool_category:
            self._last_tool_category = tool_cat
            if self.action_machine.current == PetAction.WORKING and self._dock_side is None:
                self._sync_animation_clip(crossfade=True)
        self._refresh_control_panel()
        settings = self._agy()
        allow_reactions = bool(settings.get("reactions", True))
        if not allow_reactions and not settings.get("follow_model"):
            return
        reactions = self.reactions.observe(
            snapshot,
            now=time.monotonic(),
            follow_model=bool(settings.get("follow_model", False)),
            current_form=self.form_id,
            progress_bubbles=False,
        )
        for reaction in reactions:
            if reaction.form:
                self.set_form(reaction.form, announce=False)
            if not allow_reactions:
                continue
            busy = (
                self.interaction.active
                or self.physics.active
                or self.action_machine.current in _SLEEP_ACTIONS
                or time.monotonic() < self._sulk_until
                or self._purring
            )
            action_name = reaction.action
            if action_name == "WORKING" and not settings.get("autonomy", True):
                action_name = "THINKING"  # WORKING loops; only autonomy ends it
            if self._dock_side is not None and action_name not in {"WORKING", "IDLE"}:
                action_name = None
            if action_name and not busy:
                try:
                    self._request_action(PetAction.coerce(action_name), reason=f"agy_{reaction.kind}")
                except ValueError:
                    pass
            particle = getattr(reaction, "particle", None)
            if particle:
                self.emit_particles(particle)
            self.say(reaction.text, preserve_action=True)

    def _personality(self) -> str:
        return normalize_personality(self.config.get("personality", "standard"))

    def quit_app(self) -> None:
        self.save_snapshot()
        self.telemetry.stop()
        self.hud_bar.hide()
        self.token_meter.hide()
        self.tray.hide()
        QApplication.quit()

    def closeEvent(self, event) -> None:
        self.quit_app()
        event.accept()
