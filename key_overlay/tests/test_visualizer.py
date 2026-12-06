"""大画面モードの入力ビジュアライザ状態管理・レイアウト計算のユニットテスト。"""

from __future__ import annotations

import unittest

from key_overlay.models import DeviceType, InputAction, InputEvent, KeyCategory
from key_overlay.visualizer_state import (
    KEYBOARD_70_LAYOUT,
    KEYBOARD_GRID_HEIGHT_U,
    KEYBOARD_GRID_WIDTH_U,
    InputVisualizerState,
    compute_big_screen_edit_panel_rect,
    compute_big_screen_horizontal_log_rect,
    compute_big_screen_log_rect,
    compute_visualizer_dock_rects,
)


class TestVisualizerStateAndLayout(unittest.TestCase):
    def test_70_percent_keyboard_layout_valid_and_non_overlapping(self) -> None:
        codes = {k.code for k in KEYBOARD_70_LAYOUT}
        # 70%（71キー）配列の主要キー（メイン＋ナビ＋独立矢印）が揃っていること
        for required in (
            "KEY_ESC",
            "KEY_1",
            "KEY_0",
            "KEY_BACKSPACE",
            "KEY_TAB",
            "KEY_Q",
            "KEY_P",
            "KEY_ENTER",
            "KEY_CAPSLOCK",
            "KEY_A",
            "KEY_L",
            "KEY_LSHIFT",
            "KEY_RSHIFT",
            "KEY_Z",
            "KEY_M",
            "KEY_LCTRL",
            "KEY_RCTRL",
            "KEY_LALT",
            "KEY_RALT",
            "KEY_SPACE",
            "KEY_INS",
            "KEY_DEL",
            "KEY_HOME",
            "KEY_END",
            "KEY_PGUP",
            "KEY_PGDN",
            "KEY_UP",
            "KEY_DOWN",
            "KEY_LEFT",
            "KEY_RIGHT",
        ):
            self.assertIn(required, codes)

        # 70% タイプなのでファンクション行とテンキーは含まないこと
        for excluded_code in ("KEY_F1", "KEY_F12", "KEY_NUM0", "KEY_NUM5", "KEY_NUMLOCK"):
            self.assertNotIn(excluded_code, codes)

        for idx, a in enumerate(KEYBOARD_70_LAYOUT):
            self.assertGreaterEqual(a.x_u, 0.0)
            self.assertGreaterEqual(a.y_u, 0.0)
            self.assertLessEqual(a.x_u + a.w_u, KEYBOARD_GRID_WIDTH_U + 1e-6)
            self.assertLessEqual(a.y_u + a.h_u, KEYBOARD_GRID_HEIGHT_U + 1e-6)
            for b in KEYBOARD_70_LAYOUT[idx + 1 :]:
                overlap_x = (a.x_u < b.x_u + b.w_u - 1e-6) and (b.x_u < a.x_u + a.w_u - 1e-6)
                overlap_y = (a.y_u < b.y_u + b.h_u - 1e-6) and (b.y_u < a.y_u + a.h_u - 1e-6)
                self.assertFalse(
                    overlap_x and overlap_y,
                    f"キー定義が重なっています: {a.code} vs {b.code}",
                )

    def test_visualizer_state_press_release_wheel_and_axes(self) -> None:
        st = InputVisualizerState()
        self.assertFalse(st.gamepad_seen)

        # キー押下・解放と残光減衰
        st.process_event(
            InputEvent(DeviceType.KEYBOARD, "KEY_W", "W", InputAction.PRESS, KeyCategory.MOVEMENT, timestamp=10.0)
        )
        self.assertTrue(st.is_pressed("KEY_W"))
        self.assertEqual(st.glow_for("KEY_W", 10.5), 1.0)

        st.process_event(
            InputEvent(DeviceType.KEYBOARD, "KEY_W", "W", InputAction.RELEASE, KeyCategory.MOVEMENT, timestamp=11.0)
        )
        self.assertFalse(st.is_pressed("KEY_W"))
        self.assertAlmostEqual(st.glow_for("KEY_W", 11.1, fade_sec=0.20), 0.5, places=3)
        self.assertTrue(st.has_active_animation(11.1, fade_sec=0.20))
        self.assertEqual(st.glow_for("KEY_W", 11.25, fade_sec=0.20), 0.0)
        self.assertFalse(st.has_active_animation(11.25, fade_sec=0.20))

        # alt_codes（テンキー Enter で Enter、半/全で Esc が反応）
        st.process_event(
            InputEvent(DeviceType.KEYBOARD, "KEY_NUMENTER", "NumEnter", InputAction.PRESS, KeyCategory.ACTION, timestamp=12.0)
        )
        self.assertTrue(st.is_pressed("KEY_ENTER", alt_codes=("KEY_NUMENTER",)))
        self.assertEqual(st.glow_for("KEY_ENTER", 12.0, alt_codes=("KEY_NUMENTER",)), 1.0)

        # マウスサイドボタン & ホイール瞬間発光
        st.process_event(
            InputEvent(DeviceType.MOUSE, "MOUSE_MB4", "MB4", InputAction.PRESS, KeyCategory.MOUSE, timestamp=12.1)
        )
        self.assertTrue(st.is_pressed("MOUSE_MB4"))
        st.process_event(
            InputEvent(DeviceType.MOUSE, "MOUSE_WHEEL_UP", "Wheel↑", InputAction.WHEEL, KeyCategory.WHEEL, timestamp=12.2)
        )
        self.assertGreater(st.glow_for("MOUSE_WHEEL_UP", 12.3, fade_sec=0.25), 0.5)

        # ゲームパッドアナログ軸と接続検知
        st.process_event(
            InputEvent(DeviceType.GAMEPAD, "GP_AXIS_LX", "LX", InputAction.AXIS, KeyCategory.GAMEPAD, timestamp=12.4, value=0.75)
        )
        self.assertTrue(st.gamepad_seen)
        self.assertAlmostEqual(st.axis_value("GP_AXIS_LX"), 0.75)

        st.release_all()
        self.assertFalse(st.is_pressed("MOUSE_MB4"))
        self.assertEqual(st.axis_value("GP_AXIS_LX"), 0.0)

    def test_big_screen_log_rect_fixed_right_and_lower_left_dock(self) -> None:
        # 1920x1080: 右端に固定幅 420px
        lx, ly, lw, lh = compute_big_screen_log_rect(1920, 1080, 420)
        self.assertEqual((lx, ly, lw, lh), (1500, 0, 420, 1080))

        # 2560x1440: 右端に固定幅 420px
        lx2, ly2, lw2, lh2 = compute_big_screen_log_rect(2560, 1440, 420)
        self.assertEqual((lx2, ly2, lw2, lh2), (2140, 0, 420, 1440))

        # 各種モニター解像度で左下の HP/PP バー直上に左寄せ配置され、重なりやはみ出しがないこと
        for screen_w, screen_h in ((1280, 720), (1920, 1080), (2560, 1440), (3840, 2160)):
            log_x, _, _, _ = compute_big_screen_log_rect(screen_w, screen_h, 420)
            rects = compute_visualizer_dock_rects(
                log_x,
                screen_h,
                show_keyboard=True,
                show_mouse=True,
                show_gamepad=True,
            )
            self.assertEqual(set(rects.keys()), {"keyboard", "mouse", "gamepad"})
            ordered = [rects["keyboard"], rects["mouse"], rects["gamepad"]]
            # 左寄せ配置（左端マージン 10px）
            self.assertEqual(ordered[0][0], 10)
            for x, y, w, h in ordered:
                self.assertGreaterEqual(x, 0)
                self.assertGreaterEqual(y, screen_h // 2)
                self.assertLessEqual(x + w, log_x)
                # 下端の HP/PP ステータス領域（約 9.5%）に被らないこと
                self.assertLessEqual(y + h, int(screen_h * 0.91))
                self.assertGreater(w, 50)
                self.assertGreater(h, 70)
            # 横方向に重なっていないこと
            self.assertLess(ordered[0][0] + ordered[0][2], ordered[1][0])
            self.assertLess(ordered[1][0] + ordered[1][2], ordered[2][0])

        # ロック時（include_hidden=False）は OFF のデバイスを完全に除外する
        self.assertEqual(
            compute_visualizer_dock_rects(
                1500,
                1080,
                show_keyboard=False,
                show_mouse=False,
                show_gamepad=False,
                include_hidden=False,
            ),
            {},
        )

        # ロック解除中（include_hidden=True）は全デバイス OFF でも 3 枚すべてグレーアウト用に配置される
        edit_rects = compute_visualizer_dock_rects(
            1500,
            1080,
            show_keyboard=False,
            show_mouse=False,
            show_gamepad=False,
            include_hidden=True,
        )
        self.assertEqual(set(edit_rects.keys()), {"keyboard", "mouse", "gamepad"})

    def test_mouse_motion_vector_and_decay(self) -> None:
        from key_overlay.config import OverlayConfig
        from key_overlay.history import KeyHistoryEngine

        st = InputVisualizerState()
        engine = KeyHistoryEngine(OverlayConfig())
        self.assertEqual(st.mouse_motion_vector(10.0), (0.0, 0.0))

        # 右上方向 (+X, -Y) の移動イベント
        ev_dx = InputEvent(
            DeviceType.MOUSE, "MOUSE_MOVE_DX", "MX", InputAction.AXIS, KeyCategory.MOUSE, timestamp=10.0, value=36.0
        )
        ev_dy = InputEvent(
            DeviceType.MOUSE, "MOUSE_MOVE_DY", "MY", InputAction.AXIS, KeyCategory.MOUSE, timestamp=10.0, value=-24.0
        )
        self.assertTrue(st.process_event(ev_dx))
        self.assertTrue(st.process_event(ev_dy))
        # コマンド履歴ログには追加されないこと
        self.assertFalse(engine.process_event(ev_dx))
        self.assertFalse(engine.process_event(ev_dy))
        self.assertEqual(engine.entries, [])

        mx, my = st.mouse_motion_vector(10.0)
        self.assertGreater(mx, 0.7)
        self.assertLess(my, -0.5)
        self.assertTrue(st.has_active_animation(10.05))

        # 一定時間静止すると滑らかに減衰し (0.0, 0.0) へ戻る
        mx_mid, my_mid = st.mouse_motion_vector(10.12)
        self.assertGreater(mx, mx_mid)
        self.assertLess(my, my_mid)

        self.assertEqual(st.mouse_motion_vector(10.8), (0.0, 0.0))
        self.assertFalse(st.has_active_animation(10.8))

    def test_big_screen_horizontal_log_rect_and_edit_panel(self) -> None:
        for screen_w, screen_h in ((1280, 720), (1920, 1080), (2560, 1440), (3840, 2160)):
            hx, hy, hw, hh = compute_big_screen_horizontal_log_rect(screen_w, screen_h)
            # 赤枠エリア（下部中央: x≈30.5%〜61.7%, y≈76.5%〜88.3%）に収まること
            self.assertAlmostEqual(hx / screen_w, 0.305, delta=0.01)
            self.assertAlmostEqual((hx + hw) / screen_w, 0.617, delta=0.015)
            self.assertAlmostEqual(hy / screen_h, 0.765, delta=0.015)
            self.assertLessEqual(hy + hh, int(screen_h * 0.90))
            self.assertGreaterEqual(hh, 92)

            # 左下入力ビジュアライザを横読みログの左端までに配置しても重ならないこと
            dock_rects = compute_visualizer_dock_rects(
                hx - 4,
                screen_h,
                show_keyboard=True,
                show_mouse=True,
                show_gamepad=False,
            )
            for dx, _dy, dw, _dh in dock_rects.values():
                self.assertLessEqual(dx + dw, hx)

            # 横読み編集中に右上に出るコンパクト編集パネルが横読みログと重ならないこと
            ex, ey, ew, eh = compute_big_screen_edit_panel_rect(screen_w, screen_h, 420)
            self.assertEqual(ey, 0)
            self.assertEqual(ex + ew, screen_w)
            self.assertLess(ey + eh, hy)

            # 両方表示モード時に右側縦ログと下部中央横ログが重ならないこと
            vx, _vy, _vw, _vh = compute_big_screen_log_rect(screen_w, screen_h, 420)
            self.assertLessEqual(hx + hw, vx)


if __name__ == "__main__":
    unittest.main()
