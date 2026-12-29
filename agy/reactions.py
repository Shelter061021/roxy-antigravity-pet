"""Turn telemetry changes into rate-limited pet reactions, particles, and seasonal greetings."""

from __future__ import annotations

import random
import time
from dataclasses import dataclass
from datetime import datetime

from app.i18n import get_language, tr
from app.i18n_lines import GREETING_LINES, REACTION_LINES, REACTION_TOOL_STATUS
from .characters import form_by_id, form_for_model_label
from .telemetry import LiveSnapshot, format_reset_countdown, format_tokens, parse_iso_ms


def tool_status_name(category: str, *, lang: str | None = None) -> str:
    code = lang or get_language()
    if code != "zh":
        loc = REACTION_TOOL_STATUS.get(code, {}).get(category)
        if loc:
            return loc
    return TOOL_STATUS_NAMES.get(category, "")

TOOL_STATUS_NAMES: dict[str, str] = {
    "reading": "陪你读代码",
    "writing": "陪你写代码",
    "running": "盯终端跑命令",
    "searching": "一起查资料",
    "drawing": "围观画图中",
    "delegating": "指挥子代理",
    "asking": "等你确认啦",
}

LINES: dict[str, tuple[str, ...]] = {
    "started": (
        "开始了吗？那我也稍微打起精神吧。",
        "正在思考中呢……那我先安静看着。",
    ),
    "finished": (
        "这一轮结束了，一共 {total} tokens。辛苦了。",
        "这一轮用了 {total} tokens，平均 {rate} tok/s。先看看结果吧。",
        "总算告一段落了，先检查一下结果吧。",
    ),
    "turn_error": (
        "出了点问题呢。先看看报错，再慢慢处理。",
        "偶尔出错也没关系，先找到原因吧。",
        "别急，检查一下刚才的步骤。",
    ),
    "waiting": (
        "那边好像在等你确认。",
        "有件事需要你做决定，先看一下吧。",
        "似乎要等你的回复才能继续。",
    ),
    "subagent_start": (
        "又有一位帮手开始忙了呢。",
        "多了个帮手，分头做事也不错。",
    ),
    "subagent_many": (
        "现在有 {count} 位帮手在工作，看来要分头处理。",
        "已经有 {count} 位帮手了，记得最后核对结果。",
    ),
    "fast": (
        "{rate} tok/s……真快啊，文字几乎是一瞬间流出来的。",
        "这次有 {rate} tok/s 呢，比我记笔记快多了。",
    ),
    "quota_low": (
        "提醒一下哦，额度还剩 {quota}%，接下来可以稍微收着点用。",
        "还剩 {quota}% 的额度，先处理要紧的事吧。",
    ),
    "quota_critical": (
        "额度只剩 {quota}%，接下来要谨慎一点。重置时间：{reset}。",
        "只剩 {quota}% 了。先缓一缓吧，重置时间：{reset}。",
    ),
    "quota_reset_soon": (
        "额度快要重置了，{reset}。稍微等等吧。",
        "不用太着急。额度即将重置，{reset}。",
    ),
    "quota_refilled": (
        "额度回升到 {quota}% 了，可以放心一些了。",
        "现在额度有 {quota}% 了。先安排一下接下来的事吧。",
    ),
    "context_high": (
        "上下文已经用了 {ctx}%。先记下要点，再考虑换个新对话吧。",
        "积累的内容已经不少了，上下文用了 {ctx}%。",
    ),
    "form": ("换好了，现在是 {form}。",),
    "offline": ("暂时收不到那边的消息，我先看看书吧。",),
    "update": (
        "有新版本 {version} 了，有空的话可以去看看。",
        "新版本是 {version}，忙完再更新也不迟。",
    ),
    "update_commit": (
        "似乎有新的改动（{sha}）。有空再更新吧。",
        "发现新的提交 {sha}，等方便的时候再看看。",
    ),
}

# Solar-calendar fixed holidays: (month, day) -> (id, greeting)
_FIXED_FESTIVALS: dict[tuple[int, int], tuple[str, str]] = {
    (1, 1): ("newyear", "新年快乐。希望今年能学到更多有趣的东西。"),
    (10, 1): ("national", "假日快乐。今天可以给自己一点休息时间。"),
    (10, 31): ("halloween", "万圣节快乐。嗯，今天的糖果似乎格外多呢。"),
    (12, 25): ("christmas", "圣诞快乐。愿今天也能过得温暖一些。"),
}

# Lunar festivals mapped to solar (year, month, day) for 2025-2030.
_LUNAR_FESTIVALS: dict[tuple[int, int, int], tuple[str, str]] = {
    (2025, 1, 29): ("spring", "新年好。祝你和家人平安顺利。"),
    (2025, 2, 12): ("lantern", "元宵节快乐。有机会的话，也想尝尝汤圆。"),
    (2025, 5, 31): ("dragonboat", "端午安康。听说这个节日有很特别的食物呢。"),
    (2025, 10, 6): ("midautumn", "中秋快乐。今晚有空的话，一起看看月亮吧。"),
    (2026, 2, 17): ("spring", "新年好。祝你和家人平安顺利。"),
    (2026, 3, 3): ("lantern", "元宵节快乐。有机会的话，也想尝尝汤圆。"),
    (2026, 6, 19): ("dragonboat", "端午安康。听说这个节日有很特别的食物呢。"),
    (2026, 9, 25): ("midautumn", "中秋快乐。今晚有空的话，一起看看月亮吧。"),
    (2027, 2, 6): ("spring", "新年好。祝你和家人平安顺利。"),
    (2027, 2, 20): ("lantern", "元宵节快乐。有机会的话，也想尝尝汤圆。"),
    (2027, 6, 9): ("dragonboat", "端午安康。听说这个节日有很特别的食物呢。"),
    (2027, 9, 15): ("midautumn", "中秋快乐。今晚有空的话，一起看看月亮吧。"),
    (2028, 1, 26): ("spring", "新年好。祝你和家人平安顺利。"),
    (2028, 2, 9): ("lantern", "元宵节快乐。有机会的话，也想尝尝汤圆。"),
    (2028, 5, 28): ("dragonboat", "端午安康。听说这个节日有很特别的食物呢。"),
    (2028, 10, 3): ("midautumn", "中秋快乐。今晚有空的话，一起看看月亮吧。"),
    (2029, 2, 13): ("spring", "新年好。祝你和家人平安顺利。"),
    (2029, 2, 27): ("lantern", "元宵节快乐。有机会的话，也想尝尝汤圆。"),
    (2029, 6, 16): ("dragonboat", "端午安康。听说这个节日有很特别的食物呢。"),
    (2029, 9, 22): ("midautumn", "中秋快乐。今晚有空的话，一起看看月亮吧。"),
    (2030, 2, 3): ("spring", "新年好。祝你和家人平安顺利。"),
    (2030, 2, 17): ("lantern", "元宵节快乐。有机会的话，也想尝尝汤圆。"),
    (2030, 6, 5): ("dragonboat", "端午安康。听说这个节日有很特别的食物呢。"),
    (2030, 9, 12): ("midautumn", "中秋快乐。今晚有空的话，一起看看月亮吧。"),
}


def greeting_for_moment(dt: datetime | None = None, *, lang: str | None = None) -> tuple[str, str, str | None]:
    """Return ``(kind, greeting_line, particle_effect)`` for the local clock/festival."""
    now = dt.astimezone() if (dt is not None and dt.tzinfo is not None) else (dt or datetime.now())
    code = lang or get_language()

    def _loc(kind: str, zh_text: str) -> str:
        if code != "zh":
            return GREETING_LINES.get(code, {}).get(kind, zh_text)
        return zh_text

    lunar = _LUNAR_FESTIVALS.get((now.year, now.month, now.day))
    if lunar is not None:
        kind = f"fest_{lunar[0]}"
        return kind, _loc(kind, lunar[1]), "confetti"
    fixed = _FIXED_FESTIVALS.get((now.month, now.day))
    if fixed is not None:
        kind = f"fest_{fixed[0]}"
        return kind, _loc(kind, fixed[1]), "confetti"
    hour = now.hour
    if 1 <= hour < 5:
        return "late_night", _loc("late_night", "已经是深夜了，剩下的明天再继续吧。"), "sweat"
    if 5 <= hour < 11:
        return "morning", _loc("morning", "早上好，今天也慢慢开始吧。"), "sparkles"
    if 11 <= hour < 14:
        return "noon", _loc("noon", "差不多到午饭时间了，先把手上的事放一放吧。"), None
    if 14 <= hour < 18:
        return "afternoon", _loc("afternoon", "下午好。这个时候喝杯茶应该很不错。"), None
    if 18 <= hour < 23:
        return "evening", _loc("evening", "晚上好，今天也辛苦了。"), "sparkles"
    return "night", _loc("night", "天色已经很晚了。找个合适的地方收尾吧。"), None


@dataclass
class Reaction:
    kind: str
    text: str
    action: str | None = None  # PetAction name
    form: str | None = None
    particle: str | None = None  # sparkles / confetti / hearts / sweat / fish / alert
    meta: str = ""


class ReactionTracker:
    def __init__(self, rng: random.Random | None = None, *, cooldown_seconds: float = 90.0) -> None:
        self.rng = rng or random.Random()
        self.cooldown_seconds = cooldown_seconds
        self._last_running: bool | None = None
        self._last_conversation = ""
        self._last_form: str | None = None
        self._last_at: dict[str, float] = {}
        self._quota_band = 2  # 2 ok, 1 low, 0 critical
        self._last_quota_pct: float | None = None
        self._last_quota_group: str | None = None
        self._reset_soon_active = False
        self._was_waiting = False
        self._last_subagent_count = 0
        self._context_warned_for: set[str] = set()
        self._update_notified_for = ""
        self._last_ai_comment_id = ""
        self._was_offline = False
        self._last_cumulative_tokens: int | None = None
        self._turn_start_tokens: int | None = None
        self._last_tool_category = ""
        self._overrides: dict[str, tuple[str, ...]] = {}
        self.lines: dict[str, tuple[str, ...]] = dict(LINES)

    def _default_lines_for_lang(self) -> dict[str, tuple[str, ...]]:
        code = get_language()
        if code != "zh":
            base = dict(LINES)
            base.update(REACTION_LINES.get(code, {}))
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

    def reset_follow(self) -> None:
        """Forget the last followed form so re-enabling follow switches again."""
        self._last_form = None

    def _ready(self, kind: str, now: float, cooldown: float | None = None) -> bool:
        last = self._last_at.get(kind)
        if last is not None and now - last < (self.cooldown_seconds if cooldown is None else cooldown):
            return False
        self._last_at[kind] = now
        return True

    def _line(self, kind: str, **values: object) -> str:
        code = get_language()
        pool = self._overrides.get(kind)
        if not pool:
            if code != "zh":
                pool = REACTION_LINES.get(code, {}).get(kind)
            if not pool:
                pool = self.lines.get(kind) or LINES.get(kind)
        try:
            return self.rng.choice(pool).format(**values)
        except (KeyError, IndexError, ValueError, TypeError):
            fallback = REACTION_LINES.get(code, {}).get(kind) if code != "zh" else None
            return self.rng.choice(fallback or LINES[kind]).format(**values)

    def _effective_quota(self, snapshot: LiveSnapshot) -> tuple[float | None, str | None]:
        q5, reset5 = snapshot.quota_for("5h")
        if q5 is not None:
            return q5, reset5
        return snapshot.quota_remaining_pct, snapshot.quota_reset_time

    def observe(
        self,
        snapshot: LiveSnapshot | None,
        *,
        now: float,
        follow_model: bool,
        current_form: str,
        progress_bubbles: bool = True,
    ) -> list[Reaction]:
        reactions: list[Reaction] = []
        if snapshot is None:
            if not self._was_offline and self._last_running is not None and self._ready("offline", now, 600):
                reactions.append(Reaction("offline", self._line("offline")))
            self._was_offline = True
            self._last_tool_category = ""
            return reactions
        self._was_offline = False

        if follow_model:
            target = form_for_model_label(snapshot.model_for_form)
            if target and target != current_form and target != self._last_form:
                form_label = form_by_id(target).name
                reactions.append(
                    Reaction(
                        "form",
                        self._line("form", model=snapshot.model_for_form, form=form_label),
                        "HAPPY",
                        form=target,
                        particle="sparkles",
                    )
                )
            self._last_form = target or self._last_form

        cur_tokens = max(0, int(snapshot.cumulative_total_tokens or 0))
        same_conversation = snapshot.conversation_id == self._last_conversation
        if not same_conversation:
            self._turn_start_tokens = cur_tokens if snapshot.running else None
        elif self._last_running is not None:
            if snapshot.running and not self._last_running:
                baseline = (
                    min(self._last_cumulative_tokens, cur_tokens)
                    if self._last_cumulative_tokens is not None
                    else cur_tokens
                )
                self._turn_start_tokens = baseline
                if self._ready("started", now, 45):
                    text = self._line("started") if progress_bubbles else ""
                    reactions.append(Reaction("started", text, "WORKING"))
            elif snapshot.running and self._last_running:
                if self._turn_start_tokens is None:
                    self._turn_start_tokens = cur_tokens
            elif not snapshot.running and self._last_running:
                baseline = self._turn_start_tokens
                self._turn_start_tokens = None
                if snapshot.termination_reason.upper() == "ERROR":
                    if self._ready("turn_error", now, 30):
                        reactions.append(Reaction("turn_error", self._line("turn_error"), "DIZZY", particle="sweat"))
                else:
                    turn_tokens = (
                        cur_tokens - baseline
                        if (baseline is not None and cur_tokens >= baseline)
                        else cur_tokens
                    )
                    rate = snapshot.avg_decode_tps or snapshot.display_rate or 0
                    if (turn_tokens > 0 or baseline is None or cur_tokens == 0) and self._ready("finished", now, 30):
                        text = self._line("finished", total=format_tokens(turn_tokens), rate=f"{rate:.0f}") if progress_bubbles else ""
                        reactions.append(
                            Reaction(
                                "finished",
                                text,
                                "CELEBRATE",
                                particle="confetti",
                            )
                        )
        category = snapshot.latest_tool_category.strip().lower() if snapshot.running else ""
        if (
            progress_bubbles
            and same_conversation
            and snapshot.running
            and self._last_running
            and category != self._last_tool_category
            and category != "asking"
            and not snapshot.waiting_for_user
            and (line := tool_status_name(category))
            and self._ready("progress", now, 20)
        ):
            reactions.append(Reaction("progress", line))
        self._last_tool_category = category
        self._last_running = snapshot.running
        self._last_conversation = snapshot.conversation_id
        self._last_cumulative_tokens = cur_tokens

        # Waiting for user confirmation / answer (e.g. approval prompt or ask_question)
        if snapshot.waiting_for_user and not self._was_waiting and self._ready("waiting", now, 60):
            reactions.append(Reaction("waiting", self._line("waiting"), "WAITING_USER", particle="alert"))
        self._was_waiting = bool(snapshot.waiting_for_user)

        # Active subagents
        sub_count = len(snapshot.active_subagents)
        if sub_count >= 2 and self._last_subagent_count < 2:
            if self._ready("subagent_many", now, 180):
                reactions.append(
                    Reaction("subagent_many", self._line("subagent_many", count=sub_count), "CELEBRATE", particle="sparkles")
                )
        elif sub_count >= 1 and self._last_subagent_count == 0:
            if self._ready("subagent_start", now, 120):
                reactions.append(Reaction("subagent_start", self._line("subagent_start"), "HAPPY", particle="sparkles"))
        self._last_subagent_count = sub_count

        rate = snapshot.latest_decode_tps or 0
        if snapshot.running and rate >= 180 and self._ready("fast", now, 300):
            reactions.append(Reaction("fast", self._line("fast", rate=f"{rate:.0f}"), "HAPPY", particle="sparkles"))

        quota, quota_reset = self._effective_quota(snapshot)
        if quota is not None:
            model_lower = (snapshot.model_for_form or "").lower()
            quota_group = (
                "third_party"
                if any(w in model_lower for w in ("claude", "gpt", "oss", "opus", "sonnet"))
                else ("gemini" if model_lower else "")
            )
            switched_group = (
                self._last_quota_group is not None
                and quota_group != ""
                and self._last_quota_group != ""
                and quota_group != self._last_quota_group
            )
            band = 0 if quota <= 10 else 1 if quota <= 25 else 2
            now_ms = int(time.time() * 1000)
            if switched_group:
                # Model quota group switched (e.g. Gemini <-> Claude): re-baseline without fake refill/alert spam.
                self._last_quota_pct = quota
                self._quota_band = band
            elif band < self._quota_band:
                reset = format_reset_countdown(quota_reset, now_ms=now_ms) or "等待重置"
                kind = "quota_critical" if band == 0 else "quota_low"
                if self._ready(kind, now, 300):
                    reactions.append(
                        Reaction(
                            kind,
                            self._line(kind, quota=f"{quota:.0f}", reset=reset),
                            "TIRED" if band == 0 else None,
                            particle="sweat" if band == 0 else None,
                        )
                    )
            elif (
                self._last_quota_pct is not None
                and quota - self._last_quota_pct >= 12.0
                and self._ready("quota_refilled", now, 1800)
            ):
                reactions.append(
                    Reaction(
                        "quota_refilled",
                        self._line("quota_refilled", quota=f"{quota:.0f}"),
                        "QUOTA_GIFT",
                        particle="sparkles",
                    )
                )

            reset_ms = parse_iso_ms(quota_reset)
            remaining_reset_ms = (reset_ms - now_ms) if reset_ms else None
            reset_soon = remaining_reset_ms is not None and 0 < remaining_reset_ms <= 20 * 60_000 and quota <= 50.0
            if reset_soon and not self._reset_soon_active and self._ready("quota_reset_soon", now, 1800):
                countdown = format_reset_countdown(quota_reset, now_ms=now_ms) or "不到 20 分钟后重置"
                reactions.append(
                    Reaction(
                        "quota_reset_soon",
                        self._line("quota_reset_soon", reset=countdown),
                        "HAPPY",
                        particle="sparkles",
                    )
                )
            self._reset_soon_active = reset_soon
            self._quota_band = band
            self._last_quota_pct = quota
            if quota_group:
                self._last_quota_group = quota_group

        ctx = snapshot.context_pct
        ctx_key = snapshot.conversation_id or "__default__"
        if ctx >= 80 and ctx_key not in self._context_warned_for:
            if len(self._context_warned_for) >= 64:
                self._context_warned_for.clear()
            self._context_warned_for.add(ctx_key)
            reactions.append(
                Reaction("context_high", self._line("context_high", ctx=f"{ctx:.0f}"), "WORK_COMPACTING", particle="sweat")
            )

        latest_ver = str(getattr(snapshot, "available_update_version", "") or "").strip()
        latest_sha = str(getattr(snapshot, "available_update_sha", "") or "").strip()
        update_token = latest_ver or latest_sha
        if update_token and update_token != self._update_notified_for:
            self._update_notified_for = update_token
            if latest_ver:
                reactions.append(Reaction("update", self._line("update", version=latest_ver), "WAVE", particle="sparkles"))
            else:
                reactions.append(Reaction("update", self._line("update_commit", sha=latest_sha[:7]), "WAVE", particle="sparkles"))

        ai_id = str(getattr(snapshot, "ai_comment_id", "") or "").strip()
        ai_text = str(getattr(snapshot, "ai_comment_text", "") or "").strip()
        if ai_id and ai_text and ai_id != self._last_ai_comment_id:
            self._last_ai_comment_id = ai_id
            reactions.append(Reaction("ai_comment", ai_text, None, particle="sparkles"))
        return reactions
