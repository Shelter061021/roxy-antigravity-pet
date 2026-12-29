from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from agy.reactions import ReactionTracker
from agy.telemetry import LiveSnapshot
from animation.clip import PetAction
from app.paths import AppPaths
from pet.window import PetWindow
from settings.config import ConfigManager


class SettingsTests(unittest.TestCase):
    def test_local_position_and_hud_edits_merge_with_external_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            desktop = ConfigManager(path)
            desktop.save()
            other = ConfigManager(path)
            other.set_nested("agy", "progress_bubbles", True)
            other.set_nested("agy", "language", "ja")
            desktop.data["agy"]["hud_x"] = 120
            desktop.set("x", 40)
            self.assertTrue(desktop.reload_if_external_change())
            self.assertEqual(desktop.get("x"), 40)
            self.assertEqual(desktop.section("agy")["hud_x"], 120)
            self.assertEqual(desktop.section("agy")["language"], "ja")
            self.assertTrue(desktop.section("agy")["progress_bubbles"])
            self.assertFalse(desktop.reload_if_external_change())

    def test_old_packaged_data_is_migrated_once(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            old = root / "AgyDesktopPet"
            old.mkdir()
            (old / "config.json").write_text('{"x": 15}', encoding="utf-8")
            (old / "pet_state.json").write_text('{"energy": 0.5}', encoding="utf-8")
            paths = AppPaths(app_dir=root / "app", bundle_dir=root / "bundle")
            with patch("sys.frozen", True, create=True), patch.dict(os.environ, {"LOCALAPPDATA": directory}):
                with patch.dict(os.environ, AGY_PET_DATA_DIR=""):
                    paths.migrate_legacy_user_data()
                    self.assertEqual(paths.data_dir.name, "RoxyAntigravityPet")
                    self.assertEqual(json.loads(paths.state_path.read_text())["energy"], 0.5)
                    self.assertEqual(ConfigManager(paths.config_path).get("x"), 15)
                    (old / "config.json").write_text('{"x": 99}', encoding="utf-8")
                    paths.migrate_legacy_user_data()
                    self.assertEqual(ConfigManager(paths.config_path).get("x"), 15)


class ProgressTests(unittest.TestCase):
    def test_turn_and_stage_bubbles_follow_setting(self):
        for enabled in (False, True):
            with self.subTest(enabled=enabled):
                tracker = ReactionTracker()

                def observe(now, status, category="", tokens=0):
                    return tracker.observe(
                        LiveSnapshot(
                            "test", conversation_id="test", status=status,
                            latest_tool_category=category, cumulative_total_tokens=tokens,
                        ),
                        now=now, follow_model=False, current_form="roxy_hatless", progress_bubbles=enabled,
                    )

                self.assertEqual(observe(0, "IDLE"), [])
                start, = observe(1, "RUNNING")
                self.assertEqual(start.action, "WORKING")
                self.assertEqual(bool(start.text), enabled)
                self.assertEqual([r.kind for r in observe(2, "RUNNING", "writing")], ["progress"] if enabled else [])
                self.assertEqual(observe(3, "RUNNING", "writing"), [])
                finish, = observe(10, "IDLE", tokens=50)
                self.assertEqual(finish.action, "CELEBRATE")
                self.assertEqual(bool(finish.text), enabled)


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, AGY_PET_DATA_DIR=directory))
        paths = AppPaths.discover()
        self.config = ConfigManager(paths.config_path)
        self.config.set_nested("agy", "telemetry_enabled", False)
        self.window = PetWindow(paths, self.config)
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.tray.hide)
        self.addCleanup(self.window.hide)

    def test_adaptive_frames_and_fullscreen_keep_background_polling(self):
        window = self.window
        lifecycle = window.lifecycle
        timer = lifecycle.animation_timer
        self.assertTrue(timer.isActive())
        self.assertEqual(timer.interval(), 66)
        for action, interval in [(PetAction.WALKING, 33), (PetAction.WORKING, 16), (PetAction.SLEEPING, 125)]:
            window._request_action(action, reason="test", force=True, immediate=True)
            self.assertEqual(timer.interval(), interval)

        with (
            patch.object(lifecycle._activity, "foreground_handle", return_value=9001),
            patch.object(lifecycle._fullscreen, "is_fullscreen", return_value=True) as fullscreen,
        ):
            window._set_awareness_flag("hide_on_fullscreen", True)
            self.assertFalse(window.isVisible())
            self.assertFalse(timer.isActive())
            self.assertTrue(lifecycle.config_timer.isActive())
            other = ConfigManager(self.config.path)
            other.set_nested("agy", "progress_bubbles", True)
            window._background_tick()
            self.assertTrue(window._tray_progress_action.isChecked())
            fullscreen.return_value = False
            lifecycle.poll_desktop()
            self.assertTrue(window.isVisible())
            self.assertTrue(timer.isActive())

    def test_controls_persist_settings_and_feed_local_activity(self):
        window = self.window
        lifecycle = window.lifecycle
        window.control_panel.progress_bubbles.click()
        self.assertTrue(ConfigManager(self.config.path).section("agy")["progress_bubbles"])
        with (
            patch.object(lifecycle._activity, "foreground_handle", return_value=9001),
            patch.object(lifecycle._activity, "process_name", return_value="Chrome.exe"),
            patch.object(lifecycle._activity, "idle_seconds", return_value=310.0),
            patch.object(lifecycle._activity, "browser_category", return_value="video") as title,
        ):
            window.control_panel.awareness.click()
            self.assertTrue(window.activity_director.context.user_idle)
            title.assert_not_called()
            window.control_panel.read_window_title.click()
            self.assertEqual(window.activity_director.context.category, "video")
            self.config.set_nested("privacy", "custom_process_names", ["chrome.exe"])
            title.reset_mock()
            lifecycle.poll_desktop()
            self.assertTrue(window.activity_director.context.private)
            title.assert_not_called()
            window.control_panel.idle_detection.click()
            self.assertIsNone(lifecycle.user_idle_seconds)
            window.control_panel.awareness.click()
            self.assertFalse(window.activity_director.context.private)
            self.assertFalse(lifecycle.desktop_timer.isActive())

    def test_say_allows_repeating_line_after_bubble_expires_and_privacy_defaults(self):
        from awareness.windows_activity import classify_process

        self.assertEqual(classify_process("1Password.exe", []), ("", True))
        self.assertEqual(classify_process("WeChat.exe", []), ("", True))
        self.assertEqual(classify_process("Code.exe", []), ("coding", False))

        window = self.window
        self.assertTrue(window.say("测试重复单句台词", preserve_action=True))
        self.assertFalse(window.say("测试重复单句台词", preserve_action=True))
        window.bubble.until = 0.0
        self.assertTrue(window.say("测试重复单句台词", preserve_action=True))
        self.assertTrue(hasattr(window, "_tray_passthrough_action"))

    def test_all_three_forms_have_reachable_easter_eggs(self):
        window = self.window
        for fid, expected in (
            ("roxy_hatless", "hatless_heart"),
            ("roxy_hat", "hat_cast"),
            ("roxy_neko", "neko_wiggle"),
        ):
            window.set_form(fid, manual=False, persist=False, announce=False)
            keys = [item[0] for item in window._easter_egg_pool()]
            self.assertIn(expected, keys)
