"""KeyCaptureState・トークン整形ロジックのユニットテスト。"""

from __future__ import annotations

import unittest

from key_overlay.key_capture_logic import KeyCaptureState, format_captured_tokens


class TestKeyCaptureState(unittest.TestCase):
    def test_format_captured_tokens_orders_modifiers_keys_mouse(self) -> None:
        self.assertEqual(format_captured_tokens(["LMB", "Shift"]), "Shift+LMB")
        self.assertEqual(format_captured_tokens(["E", "Alt", "Ctrl", "Shift"]), "Ctrl+Shift+Alt+E")
        self.assertEqual(format_captured_tokens(["MB4", "MB4", "Ctrl"]), "Ctrl+MB4")

    def test_single_press_and_release_confirms_immediately(self) -> None:
        state = KeyCaptureState(hold_confirm_seconds=0.65)
        self.assertIsNone(state.press("E", now=1.0))
        self.assertEqual(state.preview_text(), "E")
        self.assertEqual(state.release("E", 1.1), "E")

    def test_chord_press_and_release_confirms_full_combo(self) -> None:
        state = KeyCaptureState(hold_confirm_seconds=0.65)
        state.press("Shift", now=1.0)
        state.press("LMB", now=1.05)
        self.assertEqual(state.preview_text(), "Shift+LMB")
        # 片方だけ離してもまだ確定しない
        self.assertIsNone(state.release("LMB", 1.15))
        # 両方離した瞬間に Shift+LMB で確定
        self.assertEqual(state.release("Shift", 1.20), "Shift+LMB")

    def test_hold_confirms_single_and_chord_while_still_held(self) -> None:
        state = KeyCaptureState(hold_confirm_seconds=0.65)
        state.press("Ctrl", now=10.0)
        state.press("RMB", now=10.1)
        self.assertIsNone(state.check_hold_confirm(now=10.5))
        self.assertEqual(state.check_hold_confirm(now=10.75), "Ctrl+RMB")

    def test_wheel_confirms_with_held_modifier(self) -> None:
        state = KeyCaptureState()
        state.press("Shift", now=1.0)
        self.assertEqual(state.wheel("Wheel↑"), "Shift+Wheel↑")


if __name__ == "__main__":
    unittest.main()
