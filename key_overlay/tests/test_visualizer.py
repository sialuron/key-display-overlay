"""大画面モードの入力ビジュアライザ状態管理・レイアウト計算のユニットテスト。"""

from __future__ import annotations

from datetime import datetime
import unittest

from key_overlay.models import DeviceType, InputAction, InputEvent, KeyCategory
from key_overlay.presets import gamepad_code_to_token, normalize_key_token
from key_overlay.visualizer_state import (
    BIG_SCREEN_PANEL_MIN_SIZES,
    KEYBOARD_75_LAYOUT,
    KEYBOARD_GRID_HEIGHT_U,
    KEYBOARD_GRID_WIDTH_U,
    InputVisualizerState,
    TimerHotkeyMatcher,
    WaitTimerState,
    compute_big_screen_edit_panel_rect,
    compute_big_screen_horizontal_log_rect,
    compute_big_screen_info_rect,
    compute_big_screen_log_rect,
    compute_big_screen_timer_rect,
    compute_floating_bar_geometry,
    compute_floating_bar_layout,
    compute_visualizer_dock_rects,
    evaluate_info_ticker_frame,
    format_hour_minute,
    format_japanese_date,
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
        # 1920x1080: 右側赤枠サイズ感（x≈78.2%, y≈9.1%, w≈19.25%, h≈69.6%, 右余白≈2.5%, 下余白≈21.3%）
        lx, ly, lw, lh = compute_big_screen_log_rect(1920, 1080, 420)
        self.assertEqual((lx, ly, lw, lh), (1502, 98, 370, 752))
        self.assertGreater(ly, 40)  # 右上フローティングバー下に余白
        self.assertLess(ly + lh, int(1080 * 0.82))  # 下部チャット入力欄の上に余白

        # 2560x1440: 同じ画面比率でスケーリングされること
        lx2, ly2, lw2, lh2 = compute_big_screen_log_rect(2560, 1440, 420)
        self.assertAlmostEqual(lx2 / 2560, 0.7825, delta=0.01)
        self.assertAlmostEqual(ly2 / 1440, 0.091, delta=0.01)
        self.assertAlmostEqual(lw2 / 2560, 0.1925, delta=0.01)
        self.assertAlmostEqual(lh2 / 1440, 0.696, delta=0.01)

        # 全画面モードで vertical_log を任意の位置（上下左右）とサイズへ自由に変更できること
        moved = resolve_big_screen_panel_rects(
            1920,
            1080,
            preferred_log_width=420,
            log_layout="vertical",
            show_keyboard=True,
            show_mouse=True,
            show_gamepad=False,
            edit_mode=True,
            custom_positions={"vertical_log": [0.15, 0.20]},
            custom_sizes={"vertical_log": [0.25, 0.45]},
        )
        self.assertEqual(moved["vertical_log"], (288, 216, 480, 486))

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
        self.assertEqual(
            set(resolved.keys()),
            {"keyboard", "mouse", "timer", "info", "vertical_log", "horizontal_log"},
        )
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
            show_timer=True,
            show_info=True,
            edit_mode=True,
            custom_positions={"keyboard": [0.1, 0.5], "timer": [0.25, 0.85], "info": [0.2, 0.9]},
            custom_sizes={
                "keyboard": [0.4, 0.25],
                "mouse": [0.01, 0.01],  # 最小サイズへクランプ
                "timer": [0.01, 0.01],  # 最小サイズへクランプ
                "info": [0.01, 0.01],  # 最小サイズへクランプ
            },
        )
        self.assertEqual(resolved["keyboard"], (192, 540, 768, 270))
        self.assertEqual(resolved["mouse"][2:], BIG_SCREEN_PANEL_MIN_SIZES["mouse"])
        self.assertEqual(resolved["timer"][2:], BIG_SCREEN_PANEL_MIN_SIZES["timer"])
        self.assertEqual(resolved["info"][2:], BIG_SCREEN_PANEL_MIN_SIZES["info"])

    def test_lock_toggle_preserves_panel_sizes_and_positions_when_devices_hidden(self) -> None:
        """一部デバイスやタイマー・情報パネルを OFF にしてロックしても表示中パネルのサイズ・位置が変わらないこと。"""
        combos = (
            (True, True, False, True, False),
            (True, False, True, False, True),
            (False, True, True, True, True),
            (True, False, False, False, False),
            (False, True, False, True, False),
            (False, False, True, False, True),
            (False, False, False, True, True),
        )
        for screen_w, screen_h in ((1280, 720), (1920, 1080), (2560, 1440)):
            for layout in ("vertical", "horizontal", "both"):
                for show_kb, show_ms, show_gp, show_tm, show_in in combos:
                    unlocked = resolve_big_screen_panel_rects(
                        screen_w,
                        screen_h,
                        preferred_log_width=420,
                        log_layout=layout,
                        show_keyboard=show_kb,
                        show_mouse=show_ms,
                        show_gamepad=show_gp,
                        show_timer=show_tm,
                        show_info=show_in,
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
                        show_timer=show_tm,
                        show_info=show_in,
                        edit_mode=False,
                        custom_positions={"mouse": [0.25, 0.78]},
                    )
                    self.assertIn("timer", unlocked)
                    self.assertIn("info", unlocked)
                    if show_tm:
                        self.assertIn("timer", locked)
                    else:
                        self.assertNotIn("timer", locked)
                    if show_in:
                        self.assertIn("info", locked)
                    else:
                        self.assertNotIn("info", locked)
                    for pid, lrect in locked.items():
                        self.assertEqual(
                            lrect,
                            unlocked[pid],
                            f"Mismatch on lock for {pid} ({screen_w}x{screen_h}, {layout}, {(show_kb, show_ms, show_gp, show_tm, show_in)})",
                        )

    def test_wait_timer_state_start_restart_and_stop(self) -> None:
        tm = WaitTimerState()
        self.assertFalse(tm.running)
        self.assertEqual(tm.elapsed(100.0), 0.0)
        self.assertEqual(tm.format_time(100.0), "00:00.0")

        # スタート押下 → 0 からカウント開始
        tm.start_or_restart(100.0)
        self.assertTrue(tm.running)
        self.assertAlmostEqual(tm.elapsed(112.35), 12.35, places=6)
        self.assertEqual(tm.format_time(112.35), "00:12.3")

        # 計測中に再度スタート押下 → 0 にリセットして即再スタート
        tm.start_or_restart(115.0)
        self.assertTrue(tm.running)
        self.assertAlmostEqual(tm.elapsed(115.0), 0.0, places=6)
        self.assertEqual(tm.format_time(115.0), "00:00.0")
        self.assertEqual(tm.format_time(180.42), "01:05.4")

        # ストップ押下 → 経過時間を保持して停止
        tm.stop(180.42)
        self.assertFalse(tm.running)
        self.assertAlmostEqual(tm.elapsed(250.0), 65.42, places=6)
        self.assertEqual(tm.format_time(250.0), "01:05.4")

        # 停止中に再度ストップを押しても保持時間は変わらない
        tm.stop(260.0)
        self.assertAlmostEqual(tm.elapsed(270.0), 65.42, places=6)

        # 停止状態から再度スタート押下 → 0 にリセットして再スタート
        tm.start_or_restart(300.0)
        self.assertTrue(tm.running)
        self.assertEqual(tm.format_time(300.0), "00:00.0")
        # 1時間以上は H:MM:SS 形式で表示
        self.assertEqual(tm.format_time(300.0 + 3665.4), "1:01:05")

        tm.reset()
        self.assertFalse(tm.running)
        self.assertEqual(tm.format_time(400.0), "00:00.0")

    def test_big_screen_timer_rect_fits_gap_without_overlapping_other_panels(self) -> None:
        for screen_w, screen_h in ((1280, 720), (1920, 1080), (2560, 1440), (3840, 2160)):
            # 既定レイアウトで他パネル（keyboard / mouse / gamepad / info / horizontal_log / vertical_log）と重ならないこと
            rects = resolve_big_screen_panel_rects(
                screen_w,
                screen_h,
                preferred_log_width=420,
                log_layout="both",
                show_keyboard=True,
                show_mouse=True,
                show_gamepad=True,
                show_timer=True,
                show_info=True,
                edit_mode=False,
            )
            tx, ty, tw, th = rects["timer"]
            self.assertGreaterEqual(tw, BIG_SCREEN_PANEL_MIN_SIZES["timer"][0])
            self.assertGreaterEqual(th, BIG_SCREEN_PANEL_MIN_SIZES["timer"][1])
            self.assertGreaterEqual(tx, 0)
            self.assertGreaterEqual(ty, 0)
            self.assertLessEqual(tx + tw, screen_w)
            self.assertLessEqual(ty + th, screen_h)
            if screen_w >= 1920:
                self.assertEqual((tx, ty, tw, th), compute_big_screen_timer_rect(screen_w, screen_h))
                self.assertAlmostEqual(tx / screen_w, 0.699, delta=0.005)
                self.assertAlmostEqual((tx + tw) / screen_w, 0.776, delta=0.005)
                self.assertAlmostEqual(ty / screen_h, 0.915, delta=0.005)
            for other_id, (ox, oy, ow, oh) in rects.items():
                if other_id == "timer":
                    continue
                overlap_x = min(tx + tw, ox + ow) - max(tx, ox)
                overlap_y = min(ty + th, oy + oh) - max(ty, oy)
                self.assertFalse(
                    overlap_x > 0 and overlap_y > 0,
                    f"Timer {(tx, ty, tw, th)} overlaps {other_id} {(ox, oy, ow, oh)} on {screen_w}x{screen_h}",
                )

    def test_info_ticker_fade_cycle_with_and_without_free_text(self) -> None:
        # 2026-12-06 は日曜日
        sample_dt = datetime(2026, 12, 6, 7, 56, 30)
        self.assertEqual(format_japanese_date(sample_dt), "2026/12/06 (日)")
        self.assertEqual(format_hour_minute(sample_dt), "07:56")
        # 曜日全 7 パターン確認
        self.assertEqual(format_japanese_date(datetime(2026, 12, 7, 0, 0)), "2026/12/07 (月)")
        self.assertEqual(format_japanese_date(datetime(2026, 12, 12, 0, 0)), "2026/12/12 (土)")

        # 1. 自由記入欄が空欄（または空白のみ）→ 年月日と時分の 2 項目のみ交互表示
        f0 = evaluate_info_ticker_frame(0.0, now_dt=sample_dt, free_text="   ", hold_sec=3.0, fade_out_sec=0.5, fade_in_sec=0.5)
        self.assertEqual((f0.slide_kind, f0.text, f0.slide_count, f0.alpha, f0.animating), ("date", "2026/12/06 (日)", 2, 1.0, False))

        # フェードアウト中 (u=3.25)
        f_out = evaluate_info_ticker_frame(3.25, now_dt=sample_dt, free_text="", hold_sec=3.0, fade_out_sec=0.5, fade_in_sec=0.5)
        self.assertEqual(f_out.slide_kind, "date")
        self.assertTrue(f_out.animating)
        self.assertAlmostEqual(f_out.alpha, 0.5, places=3)

        # フェードイン中 (u=3.75) → 次のスライド（時分）へ切り替わる
        f_in = evaluate_info_ticker_frame(3.75, now_dt=sample_dt, free_text="", hold_sec=3.0, fade_out_sec=0.5, fade_in_sec=0.5)
        self.assertEqual((f_in.slide_kind, f_in.text), ("time", "07:56"))
        self.assertTrue(f_in.animating)
        self.assertAlmostEqual(f_in.alpha, 0.5, places=3)

        # 2 スロット後（t=8.0）は date へループし memo は出現しない
        f_wrap = evaluate_info_ticker_frame(8.0, now_dt=sample_dt, free_text="", hold_sec=3.0, fade_out_sec=0.5, fade_in_sec=0.5)
        self.assertEqual((f_wrap.slide_kind, f_wrap.slide_index, f_wrap.slide_count), ("date", 0, 2))

        # 2. 自由記入欄あり → date → time → memo の 3 項目をフェード交互表示
        m_date = evaluate_info_ticker_frame(0.5, now_dt=sample_dt, free_text="  固定募集  ", hold_sec=3.0, fade_out_sec=0.5, fade_in_sec=0.5)
        m_time = evaluate_info_ticker_frame(4.5, now_dt=sample_dt, free_text="  固定募集  ", hold_sec=3.0, fade_out_sec=0.5, fade_in_sec=0.5)
        m_memo = evaluate_info_ticker_frame(8.5, now_dt=sample_dt, free_text="  固定募集  ", hold_sec=3.0, fade_out_sec=0.5, fade_in_sec=0.5)
        m_loop = evaluate_info_ticker_frame(12.5, now_dt=sample_dt, free_text="  固定募集  ", hold_sec=3.0, fade_out_sec=0.5, fade_in_sec=0.5)
        self.assertEqual((m_date.slide_kind, m_date.slide_count), ("date", 3))
        self.assertEqual((m_time.slide_kind, m_time.slide_count), ("time", 3))
        self.assertEqual((m_memo.slide_kind, m_memo.text, m_memo.slide_index, m_memo.slide_count), ("memo", "固定募集", 2, 3))
        self.assertEqual((m_loop.slide_kind, m_loop.slide_index), ("date", 0))

    def test_big_screen_info_rect_fits_gap_without_overlapping_other_panels(self) -> None:
        for screen_w, screen_h in ((1280, 720), (1920, 1080), (2560, 1440), (3840, 2160)):
            rects = resolve_big_screen_panel_rects(
                screen_w,
                screen_h,
                preferred_log_width=420,
                log_layout="both",
                show_keyboard=True,
                show_mouse=True,
                show_gamepad=True,
                show_timer=True,
                show_info=True,
                edit_mode=False,
            )
            ix, iy, iw, ih = rects["info"]
            self.assertEqual((ix, iy, iw, ih), compute_big_screen_info_rect(screen_w, screen_h))
            self.assertGreaterEqual(iw, BIG_SCREEN_PANEL_MIN_SIZES["info"][0])
            self.assertGreaterEqual(ih, BIG_SCREEN_PANEL_MIN_SIZES["info"][1])
            self.assertAlmostEqual(ix / screen_w, 0.207, delta=0.006)
            self.assertAlmostEqual(iy / screen_h, 0.906, delta=0.006)
            for other_id, (ox, oy, ow, oh) in rects.items():
                if other_id == "info":
                    continue
                overlap_x = min(ix + iw, ox + ow) - max(ix, ox)
                overlap_y = min(iy + ih, oy + oh) - max(iy, oy)
                self.assertFalse(
                    overlap_x > 0 and overlap_y > 0,
                    f"Info {(ix, iy, iw, ih)} overlaps {other_id} {(ox, oy, ow, oh)} on {screen_w}x{screen_h}",
                )

    def test_timer_hotkey_matcher_keys_combos_gamepad_and_repeat_suppression(self) -> None:
        def _ev(dev: DeviceType, code: str, action: InputAction) -> InputEvent:
            return InputEvent(dev, code, code, action, KeyCategory.ACTION, timestamp=1.0)

        # 1. 単押しキー（移動キー W を押しっぱなしでも発火・OS リピートは抑止）
        matcher = TimerHotkeyMatcher(start_key="F9", stop_key="F10")
        self.assertIsNone(matcher.process_event(_ev(DeviceType.KEYBOARD, "KEY_W", InputAction.PRESS)))
        self.assertEqual(
            matcher.process_event(_ev(DeviceType.KEYBOARD, "KEY_F9", InputAction.PRESS)),
            "start",
        )
        # 押しっぱなし中のキーリピートや他キー押下では再発火しない
        self.assertIsNone(matcher.process_event(_ev(DeviceType.KEYBOARD, "KEY_F9", InputAction.PRESS)))
        self.assertIsNone(matcher.process_event(_ev(DeviceType.KEYBOARD, "KEY_D", InputAction.PRESS)))
        # 離してから再度押すと再発火（0リセット再開）
        self.assertIsNone(matcher.process_event(_ev(DeviceType.KEYBOARD, "KEY_F9", InputAction.RELEASE)))
        self.assertEqual(
            matcher.process_event(_ev(DeviceType.KEYBOARD, "KEY_F9", InputAction.PRESS)),
            "start",
        )
        self.assertEqual(
            matcher.process_event(_ev(DeviceType.KEYBOARD, "KEY_F10", InputAction.PRESS)),
            "stop",
        )

        # 2. 同時押し優先（Ctrl+F1 と F1 の競合時は長い同時押しを優先）
        matcher.release_all()
        matcher.set_bindings(start_key="Ctrl+F1", stop_key="F1")
        self.assertIsNone(matcher.process_event(_ev(DeviceType.KEYBOARD, "KEY_LCTRL", InputAction.PRESS)))
        self.assertEqual(
            matcher.process_event(_ev(DeviceType.KEYBOARD, "KEY_F1", InputAction.PRESS)),
            "start",
        )
        matcher.process_event(_ev(DeviceType.KEYBOARD, "KEY_F1", InputAction.RELEASE))
        matcher.process_event(_ev(DeviceType.KEYBOARD, "KEY_LCTRL", InputAction.RELEASE))
        self.assertEqual(
            matcher.process_event(_ev(DeviceType.KEYBOARD, "KEY_F1", InputAction.PRESS)),
            "stop",
        )

        # 3. ゲームパッド同時押し・マウスサイドボタン・ホイール・ナビゲーションキー
        self.assertEqual(normalize_key_token(gamepad_code_to_token("GP_A")), "GP_A")
        self.assertEqual(normalize_key_token(gamepad_code_to_token("GP_LB")), "GP_LB")
        self.assertEqual(normalize_key_token(gamepad_code_to_token("GP_START")), "GP_START")
        self.assertEqual(normalize_key_token("Num+"), "KEY_NUM_ADD")
        self.assertEqual(normalize_key_token("Home"), "KEY_HOME")

        matcher.release_all()
        matcher.set_bindings(start_key="LB+Menu", stop_key="Shift+Wheel↑")
        self.assertIsNone(matcher.process_event(_ev(DeviceType.GAMEPAD, "GP_LB", InputAction.PRESS)))
        self.assertEqual(
            matcher.process_event(_ev(DeviceType.GAMEPAD, "GP_START", InputAction.PRESS)),
            "start",
        )
        matcher.process_event(_ev(DeviceType.KEYBOARD, "KEY_LSHIFT", InputAction.PRESS))
        self.assertEqual(
            matcher.process_event(_ev(DeviceType.MOUSE, "MOUSE_WHEEL_UP", InputAction.PRESS)),
            "stop",
        )
        # ホイールは押下状態に残らないので連続回転でも反応する
        self.assertEqual(
            matcher.process_event(_ev(DeviceType.MOUSE, "MOUSE_WHEEL_UP", InputAction.PRESS)),
            "stop",
        )

        # 4. 未設定時は何も発火しない
        matcher.release_all()
        matcher.set_bindings(start_key="", stop_key="")
        self.assertIsNone(matcher.process_event(_ev(DeviceType.KEYBOARD, "KEY_F9", InputAction.PRESS)))

    def test_floating_bar_minimize_preserves_top_right_anchor(self) -> None:
        for ox, oy, ow in ((0, 0, 1920), (1920, 0, 2560), (120, 80, 400)):
            nx, ny, nw, nh = compute_floating_bar_geometry(
                ox,
                oy,
                ow,
                minimized=False,
                full_width=238,
                minimized_width=68,
                height=28,
                margin=8,
            )
            mx, my, mw, mh = compute_floating_bar_geometry(
                ox,
                oy,
                ow,
                minimized=True,
                full_width=238,
                minimized_width=68,
                height=28,
                margin=8,
            )
            self.assertEqual((nw, nh), (238, 28))
            self.assertEqual((mw, mh), (68, 28))
            # 最小化前後で右端・上端が完全一致し、最小化ボタン位置が最大化ボタン領域内に収まること
            self.assertEqual(nx + nw, mx + mw)
            self.assertEqual(nx + nw, ox + ow - 8)
            self.assertEqual(ny, my)
            self.assertEqual(ny, oy + 8)
            min_btn_left = nx + nw - 30
            self.assertGreaterEqual(min_btn_left, mx)

    def test_floating_bar_layout_big_screen_size_quit_button_and_anchor(self) -> None:
        compact = compute_floating_bar_layout(big_screen=False)
        big = compute_floating_bar_layout(big_screen=True)

        # 大画面モードでは見やすく控えめな中型サイズ（高さ 38px・10pt 太字）＋表裏リセット・終了ボタン付きであること
        self.assertEqual(compact.height, 28)
        self.assertEqual(big.height, 38)
        self.assertGreater(big.height, compact.height)
        self.assertLessEqual(big.height, 44)
        self.assertGreater(big.font_pt, compact.font_pt)
        self.assertGreater(compact.palette_reset_w, 0)
        self.assertGreater(big.palette_reset_w, compact.palette_reset_w)
        self.assertGreater(compact.quit_w, 0)
        self.assertGreater(big.quit_w, compact.quit_w)
        self.assertLessEqual(compact.full_width + 16, 400)

        # 1920x1080 大画面で既定の右側縦ログ上端（y≈98px）と右上ボタンバー（y=8..46）が重ならないこと
        _vx, vy, _vw, _vh = compute_big_screen_log_rect(1920, 1080, 420)
        nx, ny, nw, nh = compute_floating_bar_geometry(
            0,
            0,
            1920,
            minimized=False,
            full_width=big.full_width,
            minimized_width=big.restore_w,
            height=big.height,
            margin=8,
        )
        self.assertLess(ny + nh, vy)

        # 最小化前後も右上アンカーが一致し、最小化ボタン（終了ボタンの左隣）が最大化ボタン領域内に収まること
        for layout in (compact, big):
            fx, fy, fw, fh = compute_floating_bar_geometry(
                0,
                0,
                1920,
                minimized=False,
                full_width=layout.full_width,
                minimized_width=layout.restore_w,
                height=layout.height,
                margin=8,
            )
            mx, my, mw, mh = compute_floating_bar_geometry(
                0,
                0,
                1920,
                minimized=True,
                full_width=layout.full_width,
                minimized_width=layout.restore_w,
                height=layout.height,
                margin=8,
            )
            self.assertEqual((fw, fh), (layout.full_width, layout.height))
            self.assertEqual((mw, mh), (layout.restore_w, layout.height))
            self.assertEqual(fx + fw, mx + mw)
            self.assertEqual(fy, my)
            min_btn_left = fx + fw - (layout.quit_w + layout.inner_gap + layout.minimize_w)
            self.assertGreaterEqual(min_btn_left, mx)

    def test_lock_toggle_overlay_button_renders_opaque_theme_lock_and_quit_buttons(self) -> None:
        try:
            from PySide6.QtCore import Qt
            from PySide6.QtGui import QFont, QFontMetrics, QImage
            from PySide6.QtWidgets import QApplication
        except ImportError:
            self.skipTest("PySide6 not installed in this environment")

        from key_overlay.themes import get_theme
        from key_overlay.ui.overlay_window import LockToggleOverlayButton

        app = QApplication.instance() or QApplication([])
        _ = app

        noop = lambda *args, **kwargs: None  # noqa: E731
        btn = LockToggleOverlayButton(
            font_family="Meiryo UI",
            theme=get_theme("blue"),
            on_reset_back_palette=noop,
            on_toggle=noop,
            on_big_screen_mode=noop,
            on_streamer_mode=noop,
            on_toggle_minimize=noop,
            on_quit=noop,
            on_context_menu=noop,
        )

        # 1. 大画面モード・ロック中（6ボタン）: 全ボタンが完全不透過 (alpha=255) で描画されること
        big = compute_floating_bar_layout(big_screen=True)
        btn.set_state(
            locked=True,
            big_screen=True,
            streamer_enabled=False,
            streamer_paused=False,
            minimized=False,
            theme=get_theme("blue"),
        )
        btn.set_bar_geometry(0, 0, big.full_width, big.height)
        img_blue = QImage(big.full_width, big.height, QImage.Format.Format_ARGB32_Premultiplied)
        img_blue.fill(Qt.GlobalColor.transparent)
        btn.render(img_blue)

        for rect in (
            btn._palette_reset_rect,
            btn._big_screen_rect,
            btn._streamer_rect,
            btn._lock_rect,
            btn._minimize_rect,
            btn._quit_rect,
        ):
            px = img_blue.pixelColor(rect.left() + 6, rect.top() + 6)
            self.assertEqual(px.alpha(), 255)

        # 表裏リセットボタンが鮮やかな赤系（R が高く G/B が低い）であること
        reset_px = img_blue.pixelColor(btn._palette_reset_rect.left() + 8, btn._palette_reset_rect.top() + 8)
        self.assertGreater(reset_px.red(), 195)
        self.assertLess(reset_px.green(), 65)
        self.assertLess(reset_px.blue(), 65)

        # ロックボタンはオレンジ系・終了ボタンは赤系を維持していること
        lock_px = img_blue.pixelColor(btn._lock_rect.left() + 8, btn._lock_rect.top() + 8)
        self.assertGreater(lock_px.red(), 200)
        self.assertLess(lock_px.blue(), 60)

        quit_px = img_blue.pixelColor(btn._quit_rect.left() + 8, btn._quit_rect.top() + 8)
        self.assertGreater(quit_px.red(), 130)
        self.assertLess(quit_px.green(), 50)
        self.assertLess(quit_px.blue(), 50)

        # テーマ切替（blue -> pink）で通常/大画面ボタン等の色がテーマに追従すること
        blue_big_px = img_blue.pixelColor(btn._big_screen_rect.left() + 8, btn._big_screen_rect.top() + 8)
        btn.set_state(
            locked=True,
            big_screen=True,
            streamer_enabled=False,
            streamer_paused=False,
            minimized=False,
            theme=get_theme("pink"),
        )
        img_pink = QImage(big.full_width, big.height, QImage.Format.Format_ARGB32_Premultiplied)
        img_pink.fill(Qt.GlobalColor.transparent)
        btn.render(img_pink)
        pink_big_px = img_pink.pixelColor(btn._big_screen_rect.left() + 8, btn._big_screen_rect.top() + 8)
        self.assertEqual(pink_big_px.alpha(), 255)
        self.assertNotEqual(blue_big_px.rgb(), pink_big_px.rgb())

        # 各ラベルがボタン幅からはみ出さないこと（大画面 10pt & 通常 8pt）
        fm = QFontMetrics(QFont("Meiryo UI", big.font_pt, QFont.Weight.Bold))
        self.assertLess(fm.horizontalAdvance("↻ 表裏リセット"), btn._palette_reset_rect.width() - 4)
        self.assertLess(fm.horizontalAdvance("↩ 通常"), btn._big_screen_rect.width() - 4)
        self.assertLess(fm.horizontalAdvance("🎯 アプリ限定"), btn._streamer_rect.width() - 4)
        self.assertLess(fm.horizontalAdvance("● 限定ON"), btn._streamer_rect.width() - 4)
        self.assertLess(fm.horizontalAdvance("🔒 ロック"), btn._lock_rect.width() - 4)
        self.assertLess(fm.horizontalAdvance("✕ 終了"), btn._quit_rect.width() - 4)

        compact = compute_floating_bar_layout(big_screen=False)
        fm_c = QFontMetrics(QFont("Meiryo UI", compact.font_pt, QFont.Weight.Bold))
        self.assertLess(fm_c.horizontalAdvance("表裏リセット"), compact.palette_reset_w - 4)

        # 2. 最小化中: 最大化ボタンもテーマカラー完全不透過であること
        btn.set_state(
            locked=True,
            big_screen=True,
            streamer_enabled=False,
            streamer_paused=False,
            minimized=True,
            theme=get_theme("pink"),
        )
        btn.set_bar_geometry(0, 0, big.restore_w, big.height)
        img_min = QImage(big.restore_w, big.height, QImage.Format.Format_ARGB32_Premultiplied)
        img_min.fill(Qt.GlobalColor.transparent)
        btn.render(img_min)
        restore_px = img_min.pixelColor(8, 8)
        self.assertEqual(restore_px.alpha(), 255)


if __name__ == "__main__":
    unittest.main()
