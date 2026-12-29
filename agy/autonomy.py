"""Antigravity-aware autonomy: what the pet decides to do on its own.

This layer sits above the original ActivityDirector (stroll / tidy / nap ...)
and only takes over when Antigravity gives it a reason:

* **陪你干活** — while a reply streams, stop wandering and play WORKING.  If the
  Antigravity window is a reachable platform, hop onto its top edge first and
  sit there (PERCH) watching.
* **醒来** — a run that starts while the pet sleeps wakes it with a WAVE.
* **打盹** — Antigravity untouched for a long while and the user away: nap.
* **没精神 / 满血** — low quota makes it yawn now and then (TIRED); a quota
  reset is celebrated.
* **提醒休息** — a long unbroken working session ends with a STRETCH and a nudge.
* **打招呼** — Antigravity coming online after being closed gets a WAVE.

Pure logic: the window feeds observations in and executes commands out.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from app.i18n import get_language
from app.i18n_lines import AUTONOMY_LINES
from .telemetry import LiveSnapshot

# Actions the autonomy layer may override; anything else (being dragged,
# eating, angry, a panel preview ...) is the user's moment and is left alone.
CALM_ACTIONS = frozenset({"IDLE", "BLINK", "GLANCE", "THINKING", "WALKING", "PERCH"})

LINES: dict[str, tuple[str, ...]] = {
    "hop": ("唔，换个顺眼点的角落待着吧。",),
    "wake": ("嗯？又有新事情要忙了吗，我在这里。",),
    "nap": ("暂时没什么事……那我先打个盹了。",),
    "tired": ("额度还剩 {quota}%。稍微休息一下，等会儿再继续吧。",),
    "recharged": ("额度恢复了不少。这下可以放心一些了。",),
    "stretch": ("已经连续忙了 {minutes} 分钟啦，喝口水活动一下脖子吧。",),
    "greet": ("嗯，准备开工了吗？需要的话随时叫我。", "今天也慢慢来吧，别太勉强自己。"),
}


@dataclass
class AutonomyInput:
    now: float
    snapshot: LiveSnapshot | None
    pet_action: str
    busy: bool  # dragging, falling, a panel open ...
    user_idle_seconds: float | None = None


@dataclass
class AutonomyCommand:
    kind: str  # "action" | "say"
    action: str | None = None
    text: str = ""
    force: bool = False
    reason: str = ""


@dataclass
class AutonomySettings:
    nap_after_seconds: float = 25 * 60
    nap_requires_user_idle: float = 5 * 60
    tired_quota_pct: float = 25.0
    recharged_quota_pct: float = 90.0
    tired_interval: tuple[float, float] = (6 * 60, 11 * 60)
    stretch_after_seconds: float = 90 * 60
    session_gap_seconds: float = 10 * 60
    settle_after_busy_seconds: float = 2.5
    greet_after_offline_seconds: float = 60.0


@dataclass
class _State:
    was_running: bool = False
    last_activity_at: float | None = None
    last_tokens: int = -1
    napped_for_activity: float | None = None
    session_start: float | None = None
    last_stretch_at: float = -1e9
    next_tired_at: float = 0.0
    low_quota: bool = False
    last_busy_at: float = -1e9
    offline_since: float | None = None
    seen_online: bool = False


class AgyAutonomy:
    def __init__(self, rng: random.Random | None = None, settings: AutonomySettings | None = None) -> None:
        self.rng = rng or random.Random()
        self.settings = settings or AutonomySettings()
        self.state = _State()
        self._overrides: dict[str, tuple[str, ...]] = {}
        self.lines: dict[str, tuple[str, ...]] = dict(LINES)

    def _default_lines_for_lang(self) -> dict[str, tuple[str, ...]]:
        code = get_language()
        if code != "zh":
            base = dict(LINES)
            base.update(AUTONOMY_LINES.get(code, {}))
            return base
        return dict(LINES)

    def set_lines(self, overrides: dict | None) -> None:
        """Per-form voice; unknown kinds are ignored, missing kinds keep localized defaults."""
        parsed: dict[str, tuple[str, ...]] = {}
        for kind, lines in (overrides or {}).items():
            if kind in LINES and isinstance(lines, list) and lines:
                parsed[kind] = tuple(str(line) for line in lines)
        self._overrides = parsed
        merged = self._default_lines_for_lang()
        merged.update(parsed)
        self.lines = merged

    def _line(self, key: str, **values: object) -> str:
        code = get_language()
        pool = self._overrides.get(key)
        if not pool:
            if code != "zh":
                pool = AUTONOMY_LINES.get(code, {}).get(key)
            if not pool:
                pool = self.lines.get(key) or LINES.get(key)
        try:
            return self.rng.choice(pool).format(**values)
        except (KeyError, IndexError, ValueError, TypeError):
            fallback = AUTONOMY_LINES.get(code, {}).get(key) if code != "zh" else None
            return self.rng.choice(fallback or LINES[key]).format(**values)

    def _say(self, key: str, **values: object) -> AutonomyCommand:
        return AutonomyCommand("say", text=self._line(key, **values), reason=key)

    def update(self, inp: AutonomyInput) -> list[AutonomyCommand]:
        cfg = self.settings
        st = self.state
        now = inp.now
        out: list[AutonomyCommand] = []
        if inp.busy:
            st.last_busy_at = now
        settled = not inp.busy and now - st.last_busy_at >= cfg.settle_after_busy_seconds
        snap = inp.snapshot

        # ----- online / offline ------------------------------------------------
        if snap is None:
            if st.offline_since is None:
                st.offline_since = now
            if st.was_running:
                st.was_running = False
                if inp.pet_action in {"WORKING", "PERCH"}:
                    out.append(AutonomyCommand("action", "IDLE", force=True, reason="agy_offline"))
            return out
        if st.offline_since is not None or not st.seen_online:
            away = now - st.offline_since if st.offline_since is not None else None
            if st.seen_online and away is not None and away >= cfg.greet_after_offline_seconds and settled:
                out.append(AutonomyCommand("action", "WAVE", reason="greet"))
                out.append(self._say("greet"))
            st.offline_since = None
            st.seen_online = True

        # ----- activity bookkeeping -------------------------------------------
        running = snap.running
        tokens = snap.cumulative_total_tokens
        if running or (st.last_tokens >= 0 and tokens != st.last_tokens):
            if st.session_start is None or (
                st.last_activity_at is not None and now - st.last_activity_at > cfg.session_gap_seconds
            ):
                st.session_start = now
            st.last_activity_at = now
        st.last_tokens = tokens
        if st.last_activity_at is None:
            st.last_activity_at = now

        # ----- run start / stop -----------------------------------------------
        if running and not st.was_running:
            if inp.pet_action == "SLEEPING":
                out.append(AutonomyCommand("action", "WAVE", force=True, reason="wake"))
                out.append(self._say("wake"))
        if not running and st.was_running and inp.pet_action == "WORKING":
            out.append(AutonomyCommand("action", "IDLE", force=True, reason="run_done"))
        st.was_running = running

        if running and settled and inp.pet_action in CALM_ACTIONS | {"WORKING"}:
            if inp.pet_action != "WORKING":
                out.append(AutonomyCommand("action", "WORKING", reason="work_along"))
            return out

        # ----- quota mood -------------------------------------------------------
        quota = snap.quota_remaining_pct
        if quota is not None:
            if quota <= cfg.tired_quota_pct:
                if not st.low_quota:
                    st.low_quota = True
                    st.next_tired_at = now + 20.0
                elif settled and now >= st.next_tired_at and inp.pet_action in {"IDLE", "PERCH"}:
                    st.next_tired_at = now + self.rng.uniform(*cfg.tired_interval)
                    out.append(AutonomyCommand("action", "TIRED", reason="tired"))
                    out.append(self._say("tired", quota=f"{quota:.0f}"))
                    return out
            elif quota >= cfg.recharged_quota_pct and st.low_quota:
                st.low_quota = False
                out.append(AutonomyCommand("action", "CELEBRATE", reason="recharged"))
                out.append(self._say("recharged"))
                return out

        # ----- long session -> stretch -----------------------------------------
        if (
            st.session_start is not None
            and settled
            and now - st.session_start >= cfg.stretch_after_seconds
            and now - st.last_stretch_at >= cfg.stretch_after_seconds
            and inp.pet_action in {"IDLE", "PERCH", "WALKING"}
        ):
            minutes = int((now - st.session_start) // 60)
            st.last_stretch_at = now
            st.session_start = now
            out.append(AutonomyCommand("action", "STRETCH", reason="stretch"))
            out.append(self._say("stretch", minutes=minutes))
            return out

        # ----- nap when Antigravity and the user are both quiet -----------------
        quiet = now - st.last_activity_at
        user_away = inp.user_idle_seconds is None or inp.user_idle_seconds >= cfg.nap_requires_user_idle
        if (
            quiet >= cfg.nap_after_seconds
            and user_away
            and settled
            and inp.pet_action == "IDLE"
            and st.napped_for_activity != st.last_activity_at
        ):
            st.napped_for_activity = st.last_activity_at
            out.append(AutonomyCommand("action", "SLEEPING", reason="nap"))
            out.append(self._say("nap"))
        return out
