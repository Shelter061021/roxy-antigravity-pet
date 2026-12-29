from __future__ import annotations

import json
import os
import tempfile
import time
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from typing import Any

import psutil


DEFAULT_CONFIG: dict[str, Any] = {
    "schema_version": 5,
    "mode": "wander",
    "size": 0.7,
    "topmost": True,
    "passthrough": False,
    "autostart": False,
    "x": None,
    "y": None,
    "awareness": {
        "enabled": False,
        "read_window_title": False,
        "idle_detection": True,
        "hide_on_fullscreen": False,
        "poll_interval_ms": 1000,
        "min_dwell_seconds": 15,
        "global_cooldown_seconds": 150,
        "context_cooldown_seconds": 900,
    },
    "privacy": {
        "custom_process_names": [],
    },
    "comfort": {
        "activity_level": "calm",
        "walk_speed": 58.0,
        "reduced_motion": False,
        "motion_scale": 0.35,
        "hover_pause": True,
        "follow_cursor": True,
    },
    "updates": {
        "enabled": False,
        "last_checked_at": 0.0,
    },
    "agy": {
        "form": "roxy_hatless",
        "follow_model": False,
        "telemetry_enabled": True,
        "use_language_server": True,
        "reactions": True,
        "progress_bubbles": False,
        "autonomy": True,
        "particles": True,
        "edge_dock": True,
        "hud_enabled": True,
        "hud_hover_only": True,
        "hud_mode": "attached",
        "hud_appearance": "dialog",
        "hud_locked": False,
        "hud_x": None,
        "hud_y": None,
        "pinned_conversation": "",
        "meter_theme": "light",
        "meter_default_tab": "overview",
        "language": "auto",
    },
}


def _merge_defaults(default: Any, value: Any) -> Any:
    if isinstance(default, dict):
        merged = deepcopy(default)
        if not isinstance(value, dict):
            return merged
        for key, default_value in default.items():
            if key in value:
                merged[key] = _merge_defaults(default_value, value[key])
        return merged
    if default is None:
        return value
    if type(value) is type(default):
        return value
    return deepcopy(default)


def _apply_changes(target: dict, previous: dict, current: dict) -> None:
    for key, value in current.items():
        if isinstance(value, dict) and isinstance(previous.get(key), dict):
            if value != previous[key]:
                section = target.get(key)
                if not isinstance(section, dict):
                    section = {}
                    target[key] = section
                _apply_changes(section, previous[key], value)
        elif key not in previous or value != previous[key]:
            target[key] = deepcopy(value)


@contextmanager
def config_write_lock(path: Path):
    """Serialize the disk read and replace with the Sidecar's transaction."""
    lock = path.with_suffix(path.suffix + ".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    owner = str(os.getpid())
    candidate = Path(tempfile.mkdtemp(prefix=f"{lock.name}-", dir=lock.parent))
    (candidate / owner).touch()
    deadline = time.monotonic() + 1.0
    try:
        while True:
            try:
                candidate.rename(lock)
                break
            except OSError:
                if not lock.exists() and time.monotonic() >= deadline:
                    raise
            try:
                for marker in lock.iterdir():
                    if marker.name.isdecimal() and not psutil.pid_exists(int(marker.name)):
                        marker.unlink(missing_ok=True)
                lock.rmdir()
            except OSError:
                pass
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Config is locked: {path}")
            time.sleep(0.02)
        try:
            yield
        finally:
            (lock / owner).unlink(missing_ok=True)
            try:
                lock.rmdir()
            except OSError:
                pass
    finally:
        if candidate.exists():
            (candidate / owner).unlink(missing_ok=True)
            candidate.rmdir()


class ConfigManager:
    """Small JSON-backed settings store with schema-safe default merging."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._runtime_overrides: dict[str, Any] = {}
        self._last_mtime_ns: int | None = None
        self.data = self._load()
        self._saved_data = deepcopy(self.data)
        self._last_mtime_ns = self._stat_mtime_ns()

    def _stat_mtime_ns(self) -> int | None:
        try:
            return self.path.stat().st_mtime_ns
        except OSError:
            return None

    def _load(self) -> dict[str, Any]:
        raw = self._read_mapping(self.path)
        if not raw:
            raw = self._read_mapping(self.path.with_suffix(self.path.suffix + ".bak"))
        merged = _merge_defaults(DEFAULT_CONFIG, raw)
        previous_schema = raw.get("schema_version", 1) if isinstance(raw, dict) else 1
        # Version 2 used a permissive fullscreen heuristic. Keep the feature
        # available, but turn it off during migration so ordinary maximized apps
        # cannot make the pet appear to flicker.
        if not isinstance(previous_schema, int) or previous_schema < 3:
            merged["awareness"]["hide_on_fullscreen"] = False
        merged["schema_version"] = DEFAULT_CONFIG["schema_version"]
        return merged

    def reload_if_external_change(self, *, preserve_top_keys: tuple[str, ...] = ("x", "y")) -> bool:
        """Reload config.json from disk when an external process modified it."""
        mtime_ns = self._stat_mtime_ns()
        if mtime_ns is None or mtime_ns == self._last_mtime_ns:
            return False
        raw = self._read_mapping(self.path)
        if not raw:
            return False
        reloaded = _merge_defaults(DEFAULT_CONFIG, raw)
        reloaded["schema_version"] = DEFAULT_CONFIG["schema_version"]
        for key in preserve_top_keys:
            if key in self.data and self.data[key] is not None:
                reloaded[key] = deepcopy(self.data[key])
        self.data = reloaded
        self._saved_data = deepcopy(reloaded)
        self._last_mtime_ns = mtime_ns
        return True

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        backup = self.path.with_suffix(self.path.suffix + ".bak")
        temporary = self.path.with_suffix(f"{self.path.suffix}.tmp")
        with config_write_lock(self.path):
            current_disk = self._read_mapping(self.path)
            if current_disk:
                merged = current_disk
                try:
                    backup.write_bytes(self.path.read_bytes())
                except OSError:
                    pass
            else:
                merged = self._read_mapping(backup) or deepcopy(self.data)
            if merged.get("schema_version", 1) != DEFAULT_CONFIG["schema_version"]:
                normalized = self._load()
                for key, value in normalized.items():
                    if isinstance(value, dict) and isinstance(merged.get(key), dict):
                        merged[key].update(value)
                    else:
                        merged[key] = value
            _apply_changes(merged, self._saved_data, self.data)
            temporary.write_text(
                json.dumps(merged, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            for attempt in range(5):
                try:
                    temporary.replace(self.path)
                    break
                except PermissionError:
                    if attempt == 4:
                        raise
                    time.sleep(0.02 * (attempt + 1))
            self._saved_data = deepcopy(self.data)
            # The next UI poll still needs to apply any external fields we merged.
            self._last_mtime_ns = (
                self._stat_mtime_ns() if _merge_defaults(DEFAULT_CONFIG, merged) == self.data else None
            )

    def get(self, key: str, default: Any = None) -> Any:
        return self._runtime_overrides.get(key, self.data.get(key, default))

    def section(self, key: str) -> dict[str, Any]:
        value = self.data.get(key)
        result = deepcopy(value) if isinstance(value, dict) else {}
        override = self._runtime_overrides.get(key)
        if isinstance(override, dict):
            result.update(deepcopy(override))
        return result

    def apply_runtime_overrides(self, values: dict[str, Any]) -> None:
        """Apply safe-mode values without overwriting the user's settings."""
        self._runtime_overrides = deepcopy(values)

    def set(self, key: str, value: Any, *, save: bool = True) -> None:
        self.data[key] = value
        # Explicit user edits take precedence over safe-mode runtime overrides.
        self._runtime_overrides.pop(key, None)
        if save:
            self.save()

    def set_nested(self, section: str, key: str, value: Any, *, save: bool = True) -> None:
        # Persist only the user's real settings.  Runtime overrides are used by
        # recovery safe mode and must never leak into config.json merely because
        # the user changed an unrelated option while safe mode was active; an
        # explicit edit to a specific overridden key clears only that key's override.
        current = self.data.get(section)
        target = deepcopy(current) if isinstance(current, dict) else {}
        target[key] = value
        self.data[section] = target
        override = self._runtime_overrides.get(section)
        if isinstance(override, dict) and key in override:
            override.pop(key, None)
            if not override:
                self._runtime_overrides.pop(section, None)
        if save:
            self.save()

    @staticmethod
    def _read_mapping(path: Path) -> dict[str, Any]:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            return {}
        return raw if isinstance(raw, dict) else {}
