"""Windows XInput ゲームパッドプロバイダの純粋ロジック（スナップショット・差分・正規化）テスト。"""

from __future__ import annotations

import unittest

from key_overlay.config import OverlayConfig
from key_overlay.history import KeyHistoryEngine
from key_overlay.models import DeviceType, InputAction
from key_overlay.providers.win_xinput import (
    XINPUT_GAMEPAD,
    XINPUT_GAMEPAD_A,
    XINPUT_GAMEPAD_DPAD_UP,
    XINPUT_GAMEPAD_LEFT_SHOULDER,
    XINPUT_LEFT_THUMB_DEADZONE,
    XInputSnapshot,
    diff_xinput_snapshots,
    normalize_stick,
    normalize_trigger,
    snapshot_from_gamepad,
)
from key_overlay.visualizer_state import InputVisualizerState


class TestWinXInput(unittest.TestCase):
    def test_normalize_stick_deadzone_and_full_deflection(self) -> None:
        self.assertEqual(normalize_stick(0, 0, XINPUT_LEFT_THUMB_DEADZONE), (0.0, 0.0))
        self.assertEqual(normalize_stick(3000, -3000, XINPUT_LEFT_THUMB_DEADZONE), (0.0, 0.0))

        rx, ry = normalize_stick(32767, 0, XINPUT_LEFT_THUMB_DEADZONE)
        self.assertAlmostEqual(rx, 1.0, places=3)
        self.assertAlmostEqual(ry, 0.0, places=3)

        lx, ly = normalize_stick(-32768, 32767, XINPUT_LEFT_THUMB_DEADZONE)
        self.assertLess(lx, 0.0)
        self.assertGreater(ly, 0.0)
        self.assertLessEqual((lx * lx + ly * ly) ** 0.5, 1.0001)

    def test_normalize_trigger_threshold(self) -> None:
        self.assertEqual(normalize_trigger(0), 0.0)
        self.assertEqual(normalize_trigger(30), 0.0)
        self.assertGreater(normalize_trigger(140), 0.4)
        self.assertAlmostEqual(normalize_trigger(255), 1.0, places=4)

    def test_snapshot_and_diff_buttons_triggers_and_sticks(self) -> None:
        empty = XInputSnapshot()
        gp = XINPUT_GAMEPAD(
            wButtons=XINPUT_GAMEPAD_A | XINPUT_GAMEPAD_LEFT_SHOULDER | XINPUT_GAMEPAD_DPAD_UP,
            bLeftTrigger=200,
            bRightTrigger=0,
            sThumbLX=32767,
            sThumbLY=0,
            sThumbRX=0,
            sThumbRY=-32768,
        )
        snap1 = snapshot_from_gamepad(gp, empty)
        events1 = diff_xinput_snapshots(empty, snap1, timestamp=1.0)

        press_codes = {ev.code for ev in events1 if ev.action == InputAction.PRESS}
        axis_map = {ev.code: ev.value for ev in events1 if ev.action == InputAction.AXIS}

        self.assertEqual(press_codes, {"GP_A", "GP_LB", "GP_DPAD_UP", "GP_LT"})
        self.assertGreater(axis_map["GP_AXIS_LT"], 0.7)
        self.assertAlmostEqual(axis_map["GP_AXIS_LX"], 1.0, places=3)
        self.assertAlmostEqual(axis_map["GP_AXIS_RY"], -1.0, places=3)
        self.assertTrue(all(ev.device_type == DeviceType.GAMEPAD for ev in events1))

        # 履歴エンジンとビジュアライザ両方へ流しても安全に連携できること
        engine = KeyHistoryEngine(OverlayConfig(merge_window_ms=0))
        viz = InputVisualizerState()
        for ev in events1:
            viz.process_event(ev)
            engine.process_event(ev)

        self.assertTrue(viz.is_pressed("GP_A"))
        self.assertTrue(viz.is_pressed("GP_LT"))
        self.assertAlmostEqual(viz.axis_value("GP_AXIS_LX"), 1.0, places=3)
        # アナログ軸イベントはログ行を増やさず、同一フレームのボタン押下 4 件が 1 行の同時押しバッジへ集約される
        self.assertEqual(len(engine.entries), 1)
        self.assertEqual(len(engine.entries[0].badges), 4)

        # すべて解放した差分（切断時相当）
        events2 = diff_xinput_snapshots(snap1, empty, timestamp=2.0)
        release_codes = {ev.code for ev in events2 if ev.action == InputAction.RELEASE}
        self.assertEqual(release_codes, {"GP_A", "GP_LB", "GP_DPAD_UP", "GP_LT"})
        axis_reset = {ev.code: ev.value for ev in events2 if ev.action == InputAction.AXIS}
        self.assertEqual(axis_reset["GP_AXIS_LT"], 0.0)
        self.assertEqual(axis_reset["GP_AXIS_LX"], 0.0)
        self.assertEqual(axis_reset["GP_AXIS_RY"], 0.0)


if __name__ == "__main__":
    unittest.main()
