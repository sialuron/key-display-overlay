"""OverlayConfig・JsonlInputLogger・InputManager のユニットテスト。"""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from key_overlay.config import (
    OverlayConfig,
    compute_max_rows_for_height,
    compute_row_height_for_font,
)
from key_overlay.history import KeyHistoryEngine
from key_overlay.logger import JsonlInputLogger
from key_overlay.models import DeviceType, InputAction, InputEvent
from key_overlay.providers.base import EventCallback, InputManager, InputProvider


class _DummyProvider(InputProvider):
    def __init__(self, name: str) -> None:
        self._name = name
        self.started = False
        self.stopped = False

    @property
    def name(self) -> str:
        return self._name

    @property
    def device_types(self) -> tuple[DeviceType, ...]:
        return (DeviceType.VIRTUAL,)

    def start(self, callback: EventCallback) -> None:
        self.started = True
        callback(
            InputEvent(
                device_type=DeviceType.VIRTUAL,
                code="KEY_Q",
                label="Q",
                action=InputAction.PRESS,
                timestamp=1.0,
            )
        )

    def stop(self) -> None:
        self.stopped = True


class TestConfigAndUtils(unittest.TestCase):
    def test_config_save_load_and_clamp(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "overlay_config.json"
            cfg = OverlayConfig(
                x=120,
                y=240,
                width=50,  # 下限 260 に丸められる
                opacity=5.0,  # 上限 1.0 に丸められる
                key_aliases={"MOUSE_MB4": "武器PA"},
            )
            cfg.save(cfg_path)

            loaded = OverlayConfig.load(cfg_path)
            self.assertEqual(loaded.x, 120)
            self.assertEqual(loaded.y, 240)
            self.assertEqual(loaded.width, 260)
            self.assertEqual(loaded.opacity, 1.0)
            self.assertEqual(loaded.resolve_label("MOUSE_MB4", "MB4"), "武器PA")

    def test_dynamic_max_rows_and_font_scaling(self) -> None:
        small_rows = compute_max_rows_for_height(300, row_height=30)
        large_rows = compute_max_rows_for_height(900, row_height=30)
        self.assertGreater(large_rows, small_rows)
        self.assertGreaterEqual(large_rows, 25)

        # フォントサイズが大きくなると行高が増え、同じ縦幅なら最大行数が調整される
        row_h_small = compute_row_height_for_font(10)
        row_h_large = compute_row_height_for_font(22)
        self.assertGreater(row_h_large, row_h_small)
        self.assertGreater(
            compute_max_rows_for_height(600, row_h_small),
            compute_max_rows_for_height(600, row_h_large),
        )

        # リサイズに合わせて履歴エンジンの最大保持件数が増えること
        cfg = OverlayConfig(height=900, font_size=13, merge_window_ms=0)
        cfg.sync_metrics_to_layout()
        engine = KeyHistoryEngine(cfg)
        for i in range(cfg.max_rows + 5):
            engine.process_event(
                InputEvent(
                    device_type=DeviceType.KEYBOARD,
                    code=f"KEY_{i}",
                    label=str(i),
                    action=InputAction.PRESS,
                    timestamp=1.0 + i * 0.1,
                )
            )
        self.assertEqual(len(engine.entries), cfg.max_rows)

        # 下部プレイ時間フッター表示時は余白分だけ表示可能行数が調整されること
        rows_without_footer = compute_max_rows_for_height(400, row_height=24, show_footer=False)
        rows_with_footer = compute_max_rows_for_height(400, row_height=24, show_footer=True)
        self.assertLessEqual(rows_with_footer, rows_without_footer)

    def test_v002_fps_animation_and_session_timer_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "v002_config.json"
            cfg = OverlayConfig(
                fps_base=144,
                duration_display_mode="milliseconds",
                enable_animations=False,
                show_session_timer=False,
                idle_auto_clear_seconds=20,
                streamer_mode_enabled=True,
                streamer_target_exe=r"  C:\Games\pso2_bin\pso2.exe  ",
            )
            cfg.save(cfg_path)
            loaded = OverlayConfig.load(cfg_path)
            self.assertEqual(loaded.fps_base, 144)
            self.assertEqual(loaded.duration_display_mode, "milliseconds")
            self.assertFalse(loaded.enable_animations)
            self.assertFalse(loaded.show_session_timer)
            self.assertEqual(loaded.idle_auto_clear_seconds, 20)
            self.assertTrue(loaded.streamer_mode_enabled)
            self.assertEqual(loaded.streamer_target_exe, r"C:\Games\pso2_bin\pso2.exe")

        # 不正な duration_display_mode や FPS / 自動クリア秒数範囲外は安全にクランプされる
        bad = OverlayConfig(fps_base=9999, duration_display_mode="unknown", idle_auto_clear_seconds=999)
        bad.clamp()
        self.assertEqual(bad.fps_base, 240)
        self.assertEqual(bad.duration_display_mode, "frames")
        self.assertEqual(bad.idle_auto_clear_seconds, 300)

        low = OverlayConfig(fps_base=1, duration_display_mode="seconds", idle_auto_clear_seconds=-10)
        low.clamp()
        self.assertEqual(low.fps_base, 30)
        self.assertEqual(low.duration_display_mode, "seconds")
        self.assertEqual(low.idle_auto_clear_seconds, 0)

    def test_big_screen_mode_config_save_load_and_clamp(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "big_screen_cfg.json"
            cfg = OverlayConfig(
                big_screen_mode=True,
                big_screen_log_width=9999,
                big_screen_log_layout="horizontal",
                big_screen_show_keyboard=True,
                big_screen_show_mouse=False,
                big_screen_show_gamepad=True,
                big_screen_show_timer=False,
                big_screen_timer_start_key="  Ctrl+F9  ",
                big_screen_timer_stop_key="  F10  ",
                big_screen_show_info=False,
                big_screen_info_text="  PSO2:NGS 配信中  ",
            )
            cfg.save(cfg_path)
            loaded = OverlayConfig.load(cfg_path)
            self.assertTrue(loaded.big_screen_mode)
            self.assertEqual(loaded.big_screen_log_width, 640)
            self.assertEqual(loaded.big_screen_log_layout, "horizontal")
            self.assertTrue(loaded.big_screen_show_keyboard)
            self.assertFalse(loaded.big_screen_show_mouse)
            self.assertTrue(loaded.big_screen_show_gamepad)
            self.assertFalse(loaded.big_screen_show_timer)
            self.assertEqual(loaded.big_screen_timer_start_key, "Ctrl+F9")
            self.assertEqual(loaded.big_screen_timer_stop_key, "F10")
            self.assertFalse(loaded.big_screen_show_info)
            self.assertEqual(loaded.big_screen_info_text, "PSO2:NGS 配信中")

            both_cfg = OverlayConfig(
                big_screen_log_layout="both",
                big_screen_panel_positions={
                    "keyboard": [0.12, 0.75],
                    "timer": [0.203, 0.9165],
                    "info": [0.207, 0.906],
                    "horizontal_log": [1.5, -0.2],  # [1.0, 0.0] にクランプ
                    "unknown_panel": [0.5, 0.5],  # 不正キーは除外
                    "mouse": [float("nan"), 0.5],  # NaN は除外
                },
                big_screen_panel_sizes={
                    "keyboard": [0.35, 0.20],
                    "timer": [0.09, 0.065],
                    "info": [0.089, 0.077],
                    "mouse": [0.001, 2.0],  # [0.02, 1.0] にクランプ
                    "bad_id": [0.2, 0.2],  # 不正キーは除外
                },
            )
            both_cfg.save(cfg_path)
            reloaded_both = OverlayConfig.load(cfg_path)
            self.assertEqual(reloaded_both.big_screen_log_layout, "both")
            self.assertTrue(reloaded_both.big_screen_show_timer)
            self.assertTrue(reloaded_both.big_screen_show_info)
            self.assertEqual(reloaded_both.big_screen_info_text, "")
            self.assertEqual(
                reloaded_both.big_screen_panel_positions,
                {
                    "keyboard": [0.12, 0.75],
                    "timer": [0.203, 0.9165],
                    "info": [0.207, 0.906],
                    "horizontal_log": [1.0, 0.0],
                },
            )
            self.assertEqual(
                reloaded_both.big_screen_panel_sizes,
                {
                    "keyboard": [0.35, 0.2],
                    "timer": [0.09, 0.065],
                    "info": [0.089, 0.077],
                    "mouse": [0.02, 1.0],
                },
            )

            narrow = OverlayConfig(big_screen_log_width=50, big_screen_log_layout="invalid")
            narrow.clamp()
            self.assertEqual(narrow.big_screen_log_width, 300)
            self.assertEqual(narrow.big_screen_log_layout, "both")

    def test_theme_config_save_load_and_clamp(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "theme_cfg.json"
            cfg = OverlayConfig(theme="Light Blue")
            cfg.save(cfg_path)
            loaded = OverlayConfig.load(cfg_path)
            self.assertEqual(loaded.theme, "light_blue")

            beige_cfg = OverlayConfig(theme="beige")
            beige_cfg.save(cfg_path)
            self.assertEqual(OverlayConfig.load(cfg_path).theme, "beige")

            bad = OverlayConfig(theme="nonexistent")
            bad.clamp()
            self.assertEqual(bad.theme, "black")

    def test_broken_config_falls_back_to_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "broken.json"
            cfg_path.write_text("{invalid json", encoding="utf-8")
            loaded = OverlayConfig.load(cfg_path)
            self.assertEqual(loaded.max_rows, OverlayConfig().max_rows)

    def test_jsonl_logger_writes_valid_jsonl(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "events.jsonl"
            logger = JsonlInputLogger(log_path)
            logger.open()
            logger.write(
                InputEvent(
                    device_type=DeviceType.KEYBOARD,
                    code="KEY_E",
                    label="E",
                    action=InputAction.PRESS,
                    timestamp=100.0,
                )
            )
            logger.write(
                InputEvent(
                    device_type=DeviceType.KEYBOARD,
                    code="KEY_E",
                    label="E",
                    action=InputAction.RELEASE,
                    timestamp=100.25,
                )
            )
            logger.close()

            lines = log_path.read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(lines), 2)
            second = json.loads(lines[1])
            self.assertEqual(second["code"], "KEY_E")
            self.assertEqual(second["rel_sec"], 0.25)

    def test_input_manager_lifecycle(self) -> None:
        received: list[InputEvent] = []
        p1 = _DummyProvider("p1")
        p2 = _DummyProvider("p2")
        mgr = InputManager()
        mgr.register(p1)
        mgr.register(p2)

        mgr.start_all(received.append)
        self.assertTrue(p1.started and p2.started)
        self.assertEqual(len(received), 2)

        mgr.stop_all()
        self.assertTrue(p1.stopped and p2.stopped)


if __name__ == "__main__":
    unittest.main()
