"""Lightweight spring physics and organic breathing/squish/tilt rig parameters.

Drives zero-copy native C++ QPainter transforms in ``pet/renderer.py``.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass


def _clamp(value: float, lo: float, hi: float) -> float:
    return lo if value < lo else (hi if value > hi else value)


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    if edge0 == edge1:
        return 1.0 if x >= edge1 else 0.0
    t = _clamp((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _gauss(x: float, y: float, cx: float, cy: float, sx: float, sy: float) -> float:
    dx = (x - cx) / max(1e-4, sx)
    dy = (y - cy) / max(1e-4, sy)
    return math.exp(-0.5 * (dx * dx + dy * dy))


@dataclass(slots=True)
class RigParams:
    """Instantaneous anatomical deformation parameters for one frame."""

    time: float = 0.0
    look_x: float = 0.0        # -1..+1 horizontal gaze (screen-right positive)
    look_y: float = 0.0        # -1..+1 vertical gaze (screen-down positive)
    head_rot: float = 0.0      # radians, positive tilts clockwise
    nod_y: float = 0.0         # normalized pixels (scaled by sprite height)
    ear_l: float = 0.0         # radians around left ear root
    ear_r: float = 0.0         # radians around right ear root
    ahoge: float = 0.0         # radians around crown ahoge root
    hair_sway_l: float = 0.0   # pixels (at 238px reference height)
    hair_sway_r: float = 0.0   # pixels
    hair_wave: float = 1.8     # flowing sine amplitude in pixels
    hair_lift: float = 0.0     # upward lift during hops/drags (0..1.2)
    skirt_sway: float = 0.0    # pixels
    tail_sway: float = 0.0     # pixels
    breath: float = 0.0        # 0..1 smooth chest breath phase
    squash: float = 0.0        # -0.10..+0.10 elastic gesture squash/stretch
    quota_sag: float = 0.0     # 0..1 low-quota energy droop


@dataclass(slots=True)
class _ActiveGesture:
    name: str
    elapsed: float
    duration: float


class SoftRigController:
    """Updates 2.5D gaze, 5 harmonic springs, quota droop, and organic micro-fidgets."""

    def __init__(self, rng: random.Random | None = None) -> None:
        self._rng = rng or random.Random()
        self.params = RigParams()
        self.enabled = True
        self.follow_cursor = True
        self._time = self._rng.uniform(0.0, 50.0)
        # Damped harmonic springs: [position, velocity]
        self._sp_hair_l = [0.0, 0.0]
        self._sp_hair_r = [0.0, 0.0]
        self._sp_ahoge = [0.0, 0.0]
        self._sp_skirt = [0.0, 0.0]
        self._sp_tail = [0.0, 0.0]
        self._look_x = 0.0
        self._look_y = 0.0
        self._head_rot = 0.0
        self._quota_sag = 0.0
        self._tail_phase = 0.0
        self._gestures: list[_ActiveGesture] = []
        self._next_fidget = self._rng.uniform(5.5, 11.5)

    @staticmethod
    def _step_spring(state: list[float], goal: float, k: float, damping: float, dt: float) -> float:
        # Substep keeps stiff springs unconditionally stable even on brief timer hiccups.
        steps = 2 if dt > 0.03 else 1
        h = dt / steps
        pos, vel = state[0], state[1]
        for _ in range(steps):
            acc = (goal - pos) * k - vel * damping
            vel += acc * h
            pos += vel * h
        state[0] = pos
        state[1] = vel
        return pos

    def trigger(self, name: str) -> None:
        """Fire a short organic gesture overlaid on the continuous soft rig."""
        durations = {
            "pop": 0.28,
            "squish": 0.44,
            "ear_flick_l": 0.34,
            "ear_flick_r": 0.34,
            "tail_swish": 1.05,
            "look_around": 2.35,
            "gasp": 0.46,
            "nod": 0.42,
        }
        duration = durations.get(name)
        if duration is None:
            return
        self._gestures = [g for g in self._gestures if g.name != name]
        self._gestures.append(_ActiveGesture(name=name, elapsed=0.0, duration=duration))
        # Physical impulses ring the ahoge and tail gently on non-subtle gestures.
        if name in {"squish", "gasp"}:
            self._sp_ahoge[1] += self._rng.uniform(-1.5, 1.5)
            self._sp_tail[1] += self._rng.uniform(-4.0, 4.0)

    def _fire_fidget(self, *, action_name: str, docked: bool) -> None:
        self._next_fidget = self._rng.uniform(7.5, 16.0)
        if docked or action_name in {"SLEEPING", "PERCH_SLEEP", "DOCK_SLEEP", "SULK", "DRAGGING", "FALLING", "DIZZY"}:
            return
        if action_name == "IDLE":
            pool = ("ear_flick_l", "ear_flick_r", "tail_swish", "look_around", "ear_flick_r")
        else:
            pool = ("ear_flick_l", "ear_flick_r", "tail_swish")
        self.trigger(self._rng.choice(pool))

    def step(
        self,
        dt: float,
        *,
        vx: float = 0.0,
        vy: float = 0.0,
        cursor_dx: float = 0.0,
        cursor_dy: float = 0.0,
        cursor_active: bool = True,
        action_name: str = "IDLE",
        quota_pct: float | None = None,
        is_working: bool = False,
        docked: bool = False,
        reduced_motion: bool = False,
    ) -> RigParams:
        if reduced_motion or not self.enabled:
            self.params = RigParams(time=self._time)
            return self.params

        step_dt = _clamp(float(dt), 0.001, 0.06)
        self._time += step_dt

        # 1. Quota energy droop (low <= 25%, critical <= 10%)
        target_sag = 0.0
        if quota_pct is not None and not docked:
            pct = float(quota_pct)
            if pct <= 10.0:
                target_sag = 1.0
            elif pct <= 25.0:
                target_sag = 0.5
        sag_rate = 1.0 - math.exp(-step_dt * 3.5)
        self._quota_sag += (target_sag - self._quota_sag) * sag_rate

        # 2. 2.5D cursor gaze (or gentle downward reading gaze while working)
        gaze_blocked = action_name in {"SLEEPING", "PERCH_SLEEP", "DOCK_SLEEP", "SULK", "DIZZY"}
        goal_lx = 0.0
        goal_ly = 0.0
        if self.follow_cursor and cursor_active and not gaze_blocked:
            weight = 1.0 if action_name in {"IDLE", "PERCH", "WAITING_USER"} else 0.45
            goal_lx = _clamp(cursor_dx / 380.0, -1.0, 1.0) * weight
            goal_ly = _clamp(cursor_dy / 300.0, -1.0, 1.0) * weight
        elif is_working and not gaze_blocked:
            goal_lx = math.sin(self._time * 1.1) * 0.18
            goal_ly = 0.35

        # 3. Organic micro-fidgets & active gestures
        self._next_fidget -= step_dt
        if self._next_fidget <= 0.0:
            self._fire_fidget(action_name=action_name, docked=docked)

        add_ear_l = 0.0
        add_ear_r = 0.0
        add_ahoge = 0.0
        add_head = 0.0
        add_nod = 0.0
        add_look_x = 0.0
        add_look_y = 0.0
        add_tail_amp = 0.0
        add_squash = 0.0

        remaining: list[_ActiveGesture] = []
        for g in self._gestures:
            g.elapsed += step_dt
            p = g.elapsed / max(0.01, g.duration)
            if p >= 1.0:
                continue
            hump = math.sin(math.pi * p)
            if g.name == "ear_flick_l":
                add_ear_l -= 0.28 * hump
            elif g.name == "ear_flick_r":
                add_ear_r += 0.28 * hump
            elif g.name == "tail_swish":
                add_tail_amp += 4.5 * hump
            elif g.name == "look_around":
                env = min(1.0, min(p, 1.0 - p) * 5.0)
                wave = math.sin(p * math.pi * 3.0)
                add_look_x += wave * 0.85 * env
                add_look_y -= 0.15 * env
                add_head += wave * 0.045 * env
            elif g.name == "pop":
                add_squash += 0.032 * math.sin(p * math.pi * 2.0) * (1.0 - p)
            elif g.name == "squish":
                add_squash -= 0.075 * hump
            elif g.name == "gasp":
                add_squash += 0.055 * hump
                add_ahoge -= 0.22 * hump
            elif g.name == "nod":
                add_nod += 3.2 * math.sin(p * math.pi * 2.0) * (1.0 - p * 0.35)
            remaining.append(g)
        self._gestures = remaining

        gaze_rate = 1.0 - math.exp(-step_dt * 8.5)
        self._look_x += (_clamp(goal_lx + add_look_x, -1.0, 1.0) - self._look_x) * gaze_rate
        self._look_y += (_clamp(goal_ly + add_look_y, -1.0, 1.0) - self._look_y) * gaze_rate
        goal_head = self._look_x * 0.055 + add_head
        if action_name in {"THINKING", "WAITING_USER"}:
            goal_head += math.sin(self._time * 1.25) * 0.025
        self._head_rot += (goal_head - self._head_rot) * gaze_rate

        # 4. Five damped harmonic follow-through springs driven by velocity (vx, vy)
        cvx = _clamp(float(vx), -1800.0, 1800.0)
        cvy = _clamp(float(vy), -1800.0, 1800.0)
        hair_l = self._step_spring(self._sp_hair_l, -cvx * 0.011, 62.0, 7.4, step_dt)
        hair_r = self._step_spring(self._sp_hair_r, -cvx * 0.013, 54.0, 6.6, step_dt)
        ahoge_sp = self._step_spring(self._sp_ahoge, -cvx * 0.00028 + cvy * 0.00018, 115.0, 8.2, step_dt)
        skirt_sp = self._step_spring(self._sp_skirt, -cvx * 0.0085, 78.0, 7.2, step_dt)
        tail_sp = self._step_spring(self._sp_tail, -cvx * 0.012 + cvy * 0.005, 34.0, 7.0, step_dt)

        # 5. Continuous wave rhythms (breathing, hair flow, accumulated tail phase)
        tail_freq = 0.42 if action_name == "IDLE" else (0.85 if action_name in {"HAPPY", "CELEBRATE", "PLAY_DANCE", "HIGH_FIVE", "PET_PURR"} else 0.58)
        tail_freq *= 1.0 - 0.35 * self._quota_sag
        self._tail_phase = (self._tail_phase + step_dt * tail_freq * math.tau) % math.tau
        tail_amp = (2.4 + add_tail_amp) * (1.0 - 0.5 * self._quota_sag)
        tail_sway = math.sin(self._tail_phase) * tail_amp + _clamp(tail_sp, -9.0, 9.0)

        hair_wave = (1.75 if action_name != "DRAGGING" else 2.8) * (1.0 - 0.35 * self._quota_sag)
        if docked:
            hair_wave *= 0.55
        hair_lift = 0.0
        if action_name in {"DRAGGING", "FALLING", "JUMP_UP", "RELEASED_AIRBORNE"}:
            hair_lift = 0.65
        elif cvy > 120.0:
            hair_lift = _clamp(cvy / 900.0, 0.0, 0.75)

        breath = 0.5 + 0.5 * math.sin(self._time * (1.2 if action_name in {"SLEEPING", "PERCH_SLEEP", "DOCK_SLEEP"} else 1.75))
        nod_work = math.sin(self._time * 3.4) * 0.65 if is_working and not docked else 0.0

        self.params = RigParams(
            time=self._time,
            look_x=self._look_x,
            look_y=self._look_y,
            head_rot=_clamp(self._head_rot + cvx * 0.000018, -0.18, 0.18),
            nod_y=add_nod + nod_work,
            ear_l=add_ear_l + 0.16 * self._quota_sag,
            ear_r=add_ear_r - 0.16 * self._quota_sag,
            ahoge=_clamp(ahoge_sp + add_ahoge + 0.28 * self._quota_sag + math.sin(self._time * 2.3) * 0.025, -0.45, 0.48),
            hair_sway_l=_clamp(hair_l, -11.0, 11.0),
            hair_sway_r=_clamp(hair_r, -11.0, 11.0),
            hair_wave=hair_wave,
            hair_lift=hair_lift,
            skirt_sway=_clamp(skirt_sp + math.sin(self._time * 1.15) * 0.9, -9.0, 9.0),
            tail_sway=tail_sway,
            breath=breath,
            squash=_clamp(add_squash, -0.10, 0.10),
            quota_sag=self._quota_sag,
        )
        return self.params
