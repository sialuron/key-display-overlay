"""KeyHistoryEngine のユニットテスト。"""

from __future__ import annotations

import unittest

from key_overlay.config import OverlayConfig
from key_overlay.history import KeyHistoryEngine
from key_overlay.models import (
    DeviceType,
    HistoryEntry,
    InputAction,
    InputEvent,
    KeyCategory,
    format_elapsed_hms,
)


def make_key(
    code: str,
    label: str,
    action: InputAction,
    ts: float,
    category: KeyCategory = KeyCategory.ACTION,
) -> InputEvent:
    return InputEvent(
        device_type=DeviceType.KEYBOARD,
        code=code,
        label=label,
        action=action,
        category=category,
        timestamp=ts,
    )


def make_mouse(
    code: str,
    label: str,
    action: InputAction,
    ts: float,
    category: KeyCategory = KeyCategory.MOUSE,
) -> InputEvent:
    return InputEvent(
        device_type=DeviceType.MOUSE,
        code=code,
        label=label,
        action=action,
        category=category,
        timestamp=ts,
    )


class TestKeyHistoryEngine(unittest.TestCase):
    def test_press_hold_and_release_frame_count(self) -> None:
        cfg = OverlayConfig(fps_base=60)
        engine = KeyHistoryEngine(cfg)

        engine.process_event(make_key("KEY_E", "E", InputAction.PRESS, 1.000))
        self.assertEqual(len(engine.entries), 1)
        entry = engine.entries[0]
        self.assertIsNone(entry.ended_at)
        self.assertEqual(entry.duration_frames(now=1.100, fps=60), 7)

        # キーリピートは無視される
        changed = engine.process_event(make_key("KEY_E", "E", InputAction.PRESS, 1.150))
        self.assertFalse(changed)
        self.assertEqual(len(engine.entries), 1)

        # 離すと終了時刻が確定する
        engine.process_event(make_key("KEY_E", "E", InputAction.RELEASE, 1.250))
        self.assertEqual(entry.ended_at, 1.250)
        self.assertEqual(entry.duration_frames(now=5.000, fps=60), 16)

    def test_chord_merge_within_window_and_split_outside(self) -> None:
        cfg = OverlayConfig(merge_window_ms=40)
        engine = KeyHistoryEngine(cfg)

        # 25ms 以内の Shift + LMB は 1 行にマージされる
        engine.process_event(
            make_key("KEY_LSHIFT", "Shift", InputAction.PRESS, 1.000, KeyCategory.MODIFIER)
        )
        engine.process_event(make_mouse("MOUSE_LMB", "LMB", InputAction.PRESS, 1.025))
        self.assertEqual(len(engine.entries), 1)
        self.assertEqual([b.label for b in engine.entries[0].badges], ["Shift", "LMB"])

        # 窓外 (100ms 後) の別入力は新しい行になる
        engine.process_event(make_key("KEY_F", "F", InputAction.PRESS, 1.125))
        self.assertEqual(len(engine.entries), 2)
        self.assertEqual([b.label for b in engine.entries[0].badges], ["F"])
        self.assertEqual(engine.entries[1].ended_at, 1.125)

    def test_same_key_rapid_tap_creates_new_row(self) -> None:
        cfg = OverlayConfig(merge_window_ms=50)
        engine = KeyHistoryEngine(cfg)

        engine.process_event(make_mouse("MOUSE_LMB", "LMB", InputAction.PRESS, 1.000))
        engine.process_event(make_mouse("MOUSE_LMB", "LMB", InputAction.RELEASE, 1.010))
        engine.process_event(make_mouse("MOUSE_LMB", "LMB", InputAction.PRESS, 1.020))
        self.assertEqual(len(engine.entries), 2)

    def test_wasd_eight_way_direction_diagonal_merge_and_socd(self) -> None:
        cfg = OverlayConfig(wasd_as_direction=True, merge_window_ms=40)
        engine = KeyHistoryEngine(cfg)

        # W -> 15ms 後に D で斜め ↗ にマージされ、ゴミ行が増えない
        engine.process_event(make_key("KEY_W", "W", InputAction.PRESS, 1.000, KeyCategory.MOVEMENT))
        engine.process_event(make_key("KEY_D", "D", InputAction.PRESS, 1.015, KeyCategory.MOVEMENT))
        self.assertEqual(len(engine.entries), 1)
        self.assertEqual(engine.entries[0].direction, "↗")
        self.assertEqual(engine.current_direction(), "↗")

        # 反対キー A を同時押しすると横軸相殺 (SOCD ニュートラル) で ↑ になる
        engine.process_event(make_key("KEY_A", "A", InputAction.PRESS, 1.200, KeyCategory.MOVEMENT))
        self.assertEqual(engine.current_direction(), "↑")
        self.assertEqual(engine.entries[0].direction, "↑")

    def test_wasd_as_plain_keys_when_disabled(self) -> None:
        cfg = OverlayConfig(wasd_as_direction=False, merge_window_ms=40)
        engine = KeyHistoryEngine(cfg)

        engine.process_event(make_key("KEY_W", "W", InputAction.PRESS, 1.000, KeyCategory.MOVEMENT))
        self.assertEqual(len(engine.entries), 1)
        self.assertIsNone(engine.entries[0].direction)
        self.assertEqual([b.label for b in engine.entries[0].badges], ["W"])

    def test_wheel_event_is_instant_single_frame(self) -> None:
        cfg = OverlayConfig()
        engine = KeyHistoryEngine(cfg)

        engine.process_event(
            make_mouse("MOUSE_WHEEL_UP", "Wheel↑", InputAction.WHEEL, 2.000, KeyCategory.WHEEL)
        )
        self.assertEqual(len(engine.entries), 1)
        entry = engine.entries[0]
        self.assertTrue(entry.is_instant_only)
        self.assertEqual(entry.duration_frames(now=10.0), 1)
        self.assertEqual(entry.badges[0].label, "Wheel↑")

    def test_aliases_ignore_and_max_rows(self) -> None:
        cfg = OverlayConfig(
            max_rows=4,
            merge_window_ms=0,
            key_aliases={"MOUSE_MB4": "PA1"},
            ignore_codes=["KEY_LWIN"],
        )
        engine = KeyHistoryEngine(cfg)

        # 無視キーは登録されない
        self.assertFalse(
            engine.process_event(make_key("KEY_LWIN", "Win", InputAction.PRESS, 1.0))
        )
        self.assertEqual(len(engine.entries), 0)

        # 別名解決
        engine.process_event(make_mouse("MOUSE_MB4", "MB4", InputAction.PRESS, 1.1))
        self.assertEqual(engine.entries[0].badges[0].label, "PA1")

        # max_rows 上限
        for i in range(6):
            engine.process_event(make_key(f"KEY_{i}", str(i), InputAction.PRESS, 2.0 + i * 0.2))
        self.assertEqual(len(engine.entries), 4)

    def test_pressed_badges_and_release_all(self) -> None:
        cfg = OverlayConfig(wasd_as_direction=True)
        engine = KeyHistoryEngine(cfg)

        engine.process_event(make_key("KEY_W", "W", InputAction.PRESS, 1.0, KeyCategory.MOVEMENT))
        engine.process_event(make_mouse("MOUSE_RMB", "RMB", InputAction.PRESS, 1.1))
        labels = [b.label for b in engine.get_pressed_badges()]
        self.assertEqual(labels, ["↑", "RMB"])

        engine.release_all(timestamp=1.5)
        self.assertEqual(engine.get_pressed_badges(), [])
        self.assertEqual(engine.entries[0].ended_at, 1.5)

    def test_format_duration_modes_and_fps(self) -> None:
        entry = HistoryEntry(entry_id=1, started_at=10.0, ended_at=10.25)
        self.assertEqual(entry.format_duration(now=20.0, mode="frames", fps=30), "  8f")
        self.assertEqual(entry.format_duration(now=20.0, mode="frames", fps=60), " 16f")
        self.assertEqual(entry.format_duration(now=20.0, mode="frames", fps=120), " 31f")
        self.assertEqual(entry.format_duration(now=20.0, mode="frames", fps=144), " 37f")
        self.assertEqual(entry.format_duration(now=20.0, mode="frames", fps=160), " 41f")
        self.assertEqual(entry.format_duration(now=20.0, mode="seconds", fps=60), "0.25s")
        self.assertEqual(entry.format_duration(now=20.0, mode="milliseconds", fps=60), "250ms")

        instant = HistoryEntry(entry_id=2, started_at=1.0, ended_at=1.0, is_instant_only=True)
        self.assertEqual(instant.format_duration(now=5.0, mode="frames", fps=144), "  1f")
        self.assertEqual(instant.format_duration(now=5.0, mode="seconds", fps=144), "0.00s")
        self.assertEqual(instant.format_duration(now=5.0, mode="milliseconds", fps=144), "0ms")

    def test_format_elapsed_hms(self) -> None:
        self.assertEqual(format_elapsed_hms(-5.0), "00:00:00")
        self.assertEqual(format_elapsed_hms(0.0), "00:00:00")
        self.assertEqual(format_elapsed_hms(65.9), "00:01:05")
        self.assertEqual(format_elapsed_hms(3661.2), "01:01:01")

    def test_clear_resets_stuck_pressed_keys(self) -> None:
        cfg = OverlayConfig(wasd_as_direction=True)
        engine = KeyHistoryEngine(cfg)
        engine.process_event(make_key("KEY_W", "W", InputAction.PRESS, 1.0, KeyCategory.MOVEMENT))
        engine.process_event(make_key("KEY_E", "E", InputAction.PRESS, 1.1))
        self.assertEqual([b.label for b in engine.get_pressed_badges()], ["↑", "E"])

        engine.clear()
        self.assertEqual(engine.entries, [])
        self.assertEqual(engine.get_pressed_badges(), [])
        self.assertEqual(engine.current_direction(), "・")


if __name__ == "__main__":
    unittest.main()
