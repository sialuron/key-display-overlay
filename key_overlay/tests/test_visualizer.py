"""大画面モードの入力ビジュアライザ状態管理・レイアウト計算のユニットテスト。"""

from __future__ import annotations

import unittest

from key_overlay.models import DeviceType, InputAction, InputEvent, KeyCategory
from key_overlay.visualizer_state import (
    BIG_SCREEN_PANEL_MIN_SIZES,
    KEYBOARD_75_LAYOUT,
    KEYBOARD_GRID_HEIGHT_U,
    KEYBOARD_GRID_WIDTH_U,
    InputVisualizerState,
    compute_big_screen_edit_panel_rect,
    compute_big_screen_horizontal_log_rect,
    compute_big_screen_log_rect,
    compute_visualizer_dock_rects,
    resolve_big_screen_panel_rects,
    snap_panel_rect,
    snap_panel_resize,
)


class TestVisualizerStateAndLayout(unittest.TestCase):
    def test_75_percent_keyboard_layout_with_f_keys_valid_and_non_overlapping(self) -> None:
        codes = {k.code for k in KEYBOARD_75_LAYOUT}
        # 75%（86キー）配列の主要キー（F1〜F12＋メイン＋ナビ＋独立矢印）が揃っていること
        for fn in range(1, 13):
            self.assertIn(f"KEY_F{fn}", codes)
        for required in (
            "KEY_ESC",
            "KEY_PRTSC",
            "KEY_PAUSE",
            "KEY_HANKAKU_ZENKAKU",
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

        # テンキーは含まないこと
        for excluded_code in ("KEY_NUM0", "KEY_NUM5", "KEY_NUMLOCK"):
            self.assertNotIn(excluded_code, codes)

        for idx, a in enumerate(KEYBOARD_75_LAYOUT):
            self.assertGreaterEqual(a.x_u, 0.0)
            self.assertGreaterEqual(a.y_u, 0.0)
            self.assertLessEqual(a.x_u + a.w_u, KEYBOARD_GRID_WIDTH_U + 1e-6)
            self.assertLessEqual(a.y_u + a.h_u, KEYBOARD_GRID_HEIGHT_U + 1e-6)
            for b in KEYBOARD_75_LAYOUT[idx + 1 :]:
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
            # 左寄せ配置（左端マージン 8px・3 カードぴったり隣接）
            self.assertEqual(ordered[0][0], 8)
            for x, y, w, h in ordered:
                self.assertGreaterEqual(x, 0)
                self.assertGreaterEqual(y, screen_h // 2)
                self.assertLessEqual(x + w, log_x)
                # 下端の HP/PP ステータス領域に被らないこと（下端 ≈ 88.35%）
                self.assertLessEqual(y + h, int(screen_h * 0.90))
                self.assertGreater(w, 50)
                self.assertGreater(h, 70)
            # 横方向にぴったり吸着して重なっていないこと
            self.assertEqual(ordered[0][0] + ordered[0][2], ordered[1][0])
            self.assertEqual(ordered[1][0] + ordered[1][2], ordered[2][0])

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
            # 中央下部エリア（x≈30.5%〜61.4%, 下端≈88.35% 揃え）に収まること
            self.assertAlmostEqual(hx / screen_w, 0.305, delta=0.01)
            self.assertAlmostEqual((hx + hw) / screen_w, 0.614, delta=0.015)
            self.assertAlmostEqual((hy + hh) / screen_h, 0.8835, delta=0.01)
            self.assertGreaterEqual(hh, 92)

            # 左下入力ビジュアライザ（全3枚）と重ならず、下端が同じベースラインに揃うこと
            dock_rects = compute_visualizer_dock_rects(
                hx - 4,
                screen_h,
                show_keyboard=True,
                show_mouse=True,
                show_gamepad=True,
            )
            for dx, dy, dw, dh in dock_rects.values():
                self.assertLessEqual(dx + dw, hx)
                self.assertEqual(dy + dh, hy + hh)

            # 横読み編集中に右上に出るコンパクト編集パネルが横読みログと重ならないこと
            ex, ey, ew, eh = compute_big_screen_edit_panel_rect(screen_w, screen_h, 420)
            self.assertEqual(ey, 0)
            self.assertEqual(ex + ew, screen_w)
            self.assertLess(ey + eh, hy)

            # 両方表示モード時に右側縦ログと下部中央横ログが重ならないこと
            vx, _vy, _vw, _vh = compute_big_screen_log_rect(screen_w, screen_h, 420)
            self.assertLessEqual(hx + hw, vx)

    def test_panel_magnetic_snapping_and_custom_resolution(self) -> None:
        other = {
            "keyboard": (100, 800, 460, 160),
            "horizontal_log": (600, 820, 600, 128),
        }

        # 1. パネル右辺へのぴったり吸い付き＋上辺揃え（keyboard 右端 560, 上端 800 に最も近い位置へドラッグ）
        sx, sy, guides = snap_panel_rect(
            567,
            801,
            110,
            160,
            screen_w=1920,
            screen_h=1080,
            other_rects=other,
            snap_threshold=14,
        )
        self.assertEqual((sx, sy), (560, 800))
        self.assertEqual({g.orientation for g in guides}, {"v", "h"})

        # 2. パネル上辺へのぴったり吸い付き（horizontal_log の真上に吸い付く）＋左端揃え
        sx2, sy2, guides2 = snap_panel_rect(
            605,
            668,
            150,
            160,
            screen_w=1920,
            screen_h=1080,
            other_rects=other,
            snap_threshold=14,
        )
        self.assertEqual((sx2, sy2), (600, 660))
        self.assertEqual(len(guides2), 2)

        # 3. 吸着範囲外ではそのまま座標を維持し、画面外は安全クランプ
        sx3, sy3, guides3 = snap_panel_rect(
            300,
            300,
            100,
            100,
            screen_w=1920,
            screen_h=1080,
            other_rects=other,
            snap_threshold=14,
        )
        self.assertEqual((sx3, sy3), (300, 300))
        self.assertEqual(guides3, [])

        sx4, sy4, _ = snap_panel_rect(
            -50,
            5000,
            100,
            100,
            screen_w=1920,
            screen_h=1080,
            other_rects={},
            snap_threshold=0,
        )
        self.assertEqual((sx4, sy4), (0, 980))

        # 4. resolve_big_screen_panel_rects: カスタム正規化座標の上書きと安全クランプ
        resolved = resolve_big_screen_panel_rects(
            1920,
            1080,
            preferred_log_width=420,
            log_layout="both",
            show_keyboard=True,
            show_mouse=True,
            show_gamepad=False,
            edit_mode=False,
            custom_positions={
                "mouse": [0.5, 0.25],
                "vertical_log": [0.0, 0.0],
                "horizontal_log": [0.95, 0.95],  # 画面内に収まるようクランプ
            },
        )
        self.assertEqual(set(resolved.keys()), {"keyboard", "mouse", "vertical_log", "horizontal_log"})
        self.assertEqual(resolved["mouse"][:2], (960, 270))
        self.assertEqual(resolved["vertical_log"][:2], (0, 0))
        hx, hy, hw, hh = resolved["horizontal_log"]
        self.assertEqual(hx + hw, 1920)
        self.assertEqual(hy + hh, 1080)

    def test_panel_resize_snapping_min_bounds_and_custom_sizes(self) -> None:
        other = {
            "mouse": (600, 800, 110, 160),
            "vertical_log": (1500, 0, 420, 1080),
        }

        # 1. 右下コーナーリサイズで他パネル左辺 (600) と下辺 (960) にマグネット吸着
        nx, ny, nw, nh, guides = snap_panel_resize(
            (100, 800, 460, 140),
            "rb",
            34,  # 右端 594 → mouse 左辺 600 に吸着
            26,  # 下端 966 → mouse 下辺 960 に吸着
            panel_id="keyboard",
            screen_w=1920,
            screen_h=1080,
            other_rects=other,
            snap_threshold=14,
        )
        self.assertEqual((nx, ny, nw, nh), (100, 800, 500, 160))
        self.assertEqual({g.orientation for g in guides}, {"v", "h"})

        # 2. 左辺リサイズで最小幅 (vertical_log: 260) を下回らないこと
        lx, ly, lw, lh, _ = snap_panel_resize(
            (1500, 0, 420, 1080),
            "l",
            350,
            0,
            panel_id="vertical_log",
            screen_w=1920,
            screen_h=1080,
            other_rects={},
            snap_threshold=0,
        )
        min_vw, _ = BIG_SCREEN_PANEL_MIN_SIZES["vertical_log"]
        self.assertEqual(lw, min_vw)
        self.assertEqual(lx + lw, 1920)
        self.assertEqual((ly, lh), (0, 1080))

        # 3. resolve_big_screen_panel_rects でカスタムサイズ＋最小サイズクランプが反映されること
        resolved = resolve_big_screen_panel_rects(
            1920,
            1080,
            preferred_log_width=420,
            log_layout="both",
            show_keyboard=True,
            show_mouse=True,
            show_gamepad=True,
            edit_mode=True,
            custom_positions={"keyboard": [0.1, 0.5]},
            custom_sizes={
                "keyboard": [0.4, 0.25],
                "mouse": [0.01, 0.01],  # 最小サイズへクランプ
            },
        )
        self.assertEqual(resolved["keyboard"], (192, 540, 768, 270))
        self.assertEqual(resolved["mouse"][2:], BIG_SCREEN_PANEL_MIN_SIZES["mouse"])

    def test_lock_toggle_preserves_panel_sizes_and_positions_when_devices_hidden(self) -> None:
        """一部デバイスを OFF にしてロックしても表示中パネルのサイズ・位置が変わらないこと。"""
        combos = (
            (True, True, False),
            (True, False, True),
            (False, True, True),
            (True, False, False),
            (False, True, False),
            (False, False, True),
        )
        for screen_w, screen_h in ((1280, 720), (1920, 1080), (2560, 1440)):
            for layout in ("vertical", "horizontal", "both"):
                for show_kb, show_ms, show_gp in combos:
                    unlocked = resolve_big_screen_panel_rects(
                        screen_w,
                        screen_h,
                        preferred_log_width=420,
                        log_layout=layout,
                        show_keyboard=show_kb,
                        show_mouse=show_ms,
                        show_gamepad=show_gp,
                        edit_mode=True,
                        custom_positions={"mouse": [0.25, 0.78]},
                    )
                    locked = resolve_big_screen_panel_rects(
                        screen_w,
                        screen_h,
                        preferred_log_width=420,
                        log_layout=layout,
                        show_keyboard=show_kb,
                        show_mouse=show_ms,
                        show_gamepad=show_gp,
                        edit_mode=False,
                        custom_positions={"mouse": [0.25, 0.78]},
                    )
                    for pid, lrect in locked.items():
                        self.assertEqual(
                            lrect,
                            unlocked[pid],
                            f"Mismatch on lock for {pid} ({screen_w}x{screen_h}, {layout}, {(show_kb, show_ms, show_gp)})",
                        )


if __name__ == "__main__":
    unittest.main()
