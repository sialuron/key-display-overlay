"""WindowsPollingInputProvider (PollStateTracker / VK テーブル) のユニットテスト。"""

from __future__ import annotations

import unittest

from key_overlay.models import DeviceType, InputAction, KeyCategory
from key_overlay.providers.win_polling_input import PollStateTracker, build_poll_vkey_table


class TestWinPollingInput(unittest.TestCase):
    def test_vkey_table_contains_keyboard_and_mouse_without_generic_modifiers(self) -> None:
        table = build_poll_vkey_table(capture_keyboard=True, capture_mouse=True)
        # マウス 5 ボタン
        self.assertEqual(table[0x01][1], "MOUSE_LMB")
        self.assertEqual(table[0x02][1], "MOUSE_RMB")
        self.assertEqual(table[0x04][1], "MOUSE_MMB")
        self.assertEqual(table[0x05][1], "MOUSE_MB4")
        self.assertEqual(table[0x06][1], "MOUSE_MB5")

        # 左右修飾キーは含み、重複原因となる汎用 VK_SHIFT/CONTROL/MENU は含まない
        self.assertIn(0xA0, table)  # VK_LSHIFT
        self.assertIn(0xA1, table)  # VK_RSHIFT
        self.assertNotIn(0x10, table)
        self.assertNotIn(0x11, table)
        self.assertNotIn(0x12, table)

        # W キーは移動カテゴリ、F13〜F24 も含まれる
        self.assertEqual(table[ord("W")], (DeviceType.KEYBOARD, "KEY_W", "W", KeyCategory.MOVEMENT))
        self.assertEqual(table[0x7C][1], "KEY_F13")
        self.assertEqual(table[0x87][1], "KEY_F24")

    def test_poll_state_tracker_detects_press_hold_and_release(self) -> None:
        table = build_poll_vkey_table()
        tracker = PollStateTracker(table)

        # W と LMB を同時押下
        evs = tracker.update({ord("W"), 0x01}, timestamp=1.0)
        self.assertEqual(
            [(e.code, e.action) for e in evs],
            [("MOUSE_LMB", InputAction.PRESS), ("KEY_W", InputAction.PRESS)],
        )

        # 変化なし（押しっぱなし）→ イベントなし
        self.assertEqual(tracker.update({ord("W"), 0x01}, timestamp=1.01), [])

        # LMB のみ離して Shift 追加
        evs = tracker.update({ord("W"), 0xA0}, timestamp=1.05)
        self.assertEqual(
            [(e.code, e.action) for e in evs],
            [("KEY_LSHIFT", InputAction.PRESS), ("MOUSE_LMB", InputAction.RELEASE)],
        )

        # 全解除
        evs = tracker.update(set(), timestamp=1.2)
        self.assertEqual(
            [(e.code, e.action) for e in evs],
            [("KEY_W", InputAction.RELEASE), ("KEY_LSHIFT", InputAction.RELEASE)],
        )


if __name__ == "__main__":
    unittest.main()
