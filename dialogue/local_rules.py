from __future__ import annotations

import json
import random
from collections import deque
from pathlib import Path
from typing import Any


def load_form_voice(dialogue_dir: Path, form_id: str) -> dict[str, Any]:
    """Load per-form dialogue JSON from ``forms/<form_id>.json``."""
    path = Path(dialogue_dir) / "forms" / f"{form_id}.json"
    try:
        if path.is_file():
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except (OSError, ValueError, TypeError):
        pass
    return {}


class DialogueManager:
    """Choose local lines from the current Roxy form."""

    def __init__(self, rng: random.Random | None = None) -> None:
        self._rng = rng or random.Random()
        self._recent: deque[str] = deque(maxlen=12)
        self._form_lines: dict[str, dict[str, list[str]]] = {}

    def set_form_lines(self, overrides: dict | None) -> None:
        self._form_lines = overrides if isinstance(overrides, dict) else {}
        self._recent.clear()

    def pick_interaction(self, kind: str) -> str | None:
        return self._pick_named("interaction", kind)

    def pick_daily(self) -> str | None:
        return self._pick_named("daily", "lines")

    def pick_inner_voice(self) -> str | None:
        return self._pick_named("inner_voice", "lines")

    def pick_state(self, condition: str) -> str | None:
        return self._pick_named("state", str(condition))

    def pick_routine(self, situation: str) -> str | None:
        return self._pick_named("routine", str(situation))

    def pick_relationship(self, affinity: float) -> str | None:
        try:
            value = float(affinity)
        except (TypeError, ValueError):
            value = 0.0
        tier = "close" if value >= 0.76 else ("familiar" if value >= 0.56 else "new")
        return self._pick_named("relationship", tier)

    def _pick_named(self, filename: str, key: str) -> str | None:
        lines = self._form_lines.get(filename, {}).get(key, [])
        valid_lines = [line for line in lines if isinstance(line, str) and line.strip()]
        if not valid_lines:
            return None
        fresh = [line for line in valid_lines if line not in self._recent]
        if not fresh and self._recent:
            fresh = [line for line in valid_lines if line != self._recent[-1]]
        selected = self._rng.choice(fresh or valid_lines)
        self._recent.append(selected)
        return selected
